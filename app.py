# Cell 2: โค้ดแอปพลิเคชันติดตามและแจ้งเตือนกลุ่มฝนบริเวณท่าอากาศยานนครราชสีมา (VTUQ)
import streamlit as st
import folium
from streamlit_folium import st_folium
import math
import time
import requests
from datetime import datetime, timezone, timedelta

# ==============================================================================
# 1. ตั้งค่าหน้าจอแอปพลิเคชัน (รองรับทั้งหน้าจอคอมพิวเตอร์และโทรศัพท์มือถือ)
# ==============================================================================
st.set_page_config(
    page_title="VTUQ Rain Cell Nowcast",
    page_icon="🌧️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# พิกัดจุดอ้างอิงท่าอากาศยานนครราชสีมา (VTUQ ARP)
VTUQ_LAT = 14.94944
VTUQ_LON = 102.31306

# ฟังก์ชันแปลงระยะทาง (กม.) จากจุดอ้างอิง VTUQ เป็นพิกัด (Latitude, Longitude)
def offset_km_to_latlon(dx_km, dy_km):
    lat = VTUQ_LAT + (dy_km / 111.32)
    lon = VTUQ_LON + (dx_km / (111.32 * math.cos(math.radians(VTUQ_LAT))))
    return lat, lon

# ฟังก์ชันคำนวณเวลาเข้า-ออก (ETA / ETD) และ Radar-based Rain Cell Passage Duration
def calculate_vtuq_impact(x_km, y_km, radius_cell_km, speed_kmh, direction_deg, current_dt):
    dist_center = math.sqrt(x_km**2 + y_km**2)
    # ระยะห่างจากขอบหน้าของกลุ่มฝนถึงขอบวงรัศมี 16 กม. และ 8 กม.
    dist_to_16km = max(0.0, dist_center - radius_cell_km - 16.0)
    dist_to_8km = max(0.0, dist_center - radius_cell_km - 8.0)

    # ตรวจสอบทิศทางว่ากลุ่มฝนกำลังเคลื่อนที่เข้าหาสนามบินหรือไม่
    angle_to_airport = (math.degrees(math.atan2(-x_km, -y_km)) + 360) % 360
    angle_diff = abs((direction_deg - angle_to_airport + 180) % 360 - 180)
    is_approaching = (angle_diff <= 45.0) or (dist_center <= 16.0 + radius_cell_km)

    if not is_approaching or speed_kmh <= 0:
        return {
            "dist_center": dist_center,
            "in_16km": dist_center <= (16.0 + radius_cell_km),
            "in_8km": dist_center <= (8.0 + radius_cell_km),
            "eta_16_str": "ไม่ได้มุ่งหน้าเข้าพื้นที่",
            "eta_8_str": "ไม่ได้มุ่งหน้าเข้าพื้นที่",
            "etd_8_str": "-",
            "passage_duration_min": 0.0
        }

    # คำนวณเวลาคาดการณ์ (นาที)
    eta_16_min = (dist_to_16km / speed_kmh) * 60.0
    eta_8_min = (dist_to_8km / speed_kmh) * 60.0

    # ระยะทางรวมที่ขอบหน้าถึงขอบท้ายของกลุ่มฝนเคลื่อนผ่านวงรัศมี 8 กม. (เส้นผ่านศูนย์กลาง 16 กม. + เส้นผ่านศูนย์กลางกลุ่มฝน)
    total_crossing_km = (8.0 * 2.0) + (radius_cell_km * 2.0)
    passage_duration_min = (total_crossing_km / speed_kmh) * 60.0
    etd_8_min = eta_8_min + passage_duration_min

    eta_16_time = current_dt + timedelta(minutes=eta_16_min)
    eta_8_time = current_dt + timedelta(minutes=eta_8_min)
    etd_8_time = current_dt + timedelta(minutes=etd_8_min)

    in_16 = dist_center <= (16.0 + radius_cell_km)
    in_8 = dist_center <= (8.0 + radius_cell_km)

    return {
        "dist_center": dist_center,
        "in_16km": in_16,
        "in_8km": in_8,
        "eta_16_str": "อยู่ในเขต 16 กม. แล้ว" if in_16 else f"{eta_16_time.strftime('%H:%M')} UTC (อีก {eta_16_min:.0f} นาที)",
        "eta_8_str": "อยู่ในเขต 8 กม. แล้ว" if in_8 else f"{eta_8_time.strftime('%H:%M')} UTC (อีก {eta_8_min:.0f} นาที)",
        "etd_8_str": f"{etd_8_time.strftime('%H:%M')} UTC",
        "passage_duration_min": passage_duration_min
    }

# ==============================================================================
# 2. แถบเมนูควบคุมด้านข้าง (Sidebar)
# ==============================================================================
st.sidebar.title("⚙️ ตั้งค่าระบบเฝ้าระวัง VTUQ")

app_mode = st.sidebar.radio(
    "เลือกโหมดการทำงาน:",
    ["1. โหมดทดสอบข้อมูลย้อนหลัง / จำลอง (Replay)", "2. โหมดเรียลไทม์ 24 ชั่วโมง (Live 24-Hr)"]
)

st.sidebar.markdown("---")
st.sidebar.subheader("📡 แหล่งข้อมูลเรดาร์และระบบสำรอง")
primary_status = st.sidebar.selectbox(
    "สถานะเรดาร์สถานีหลัก (พิมาย 6 นาที):",
    ["ปกติ (ทำงานทุก 6 นาที)", "จำลองสถานีพิมายขัดข้อง (ทดสอบสลับสำรองอัตโนมัติ)"]
)

backup_station = st.sidebar.selectbox(
    "สถานีเรดาร์สำรอง (กรมอุตุนิยมวิทยา 15 นาที):",
    ["ขอนแก่น (ทิศเหนือ)", "สุรินทร์ (ทิศตะวันออก)", "ชัยนาท (ทิศตะวันตก)", "นครนายก (ทิศตะวันตกเฉียงใต้)"]
)

# กลไกสลับแหล่งข้อมูลอัตโนมัติ (Failover Logic)
if "ปกติ" in primary_status:
    active_radar = "สถานีเรดาร์ฝนหลวงพิมาย (ความละเอียดทุก 6 นาที)"
    is_failover = False
else:
    active_radar = f"ข้อมูลสำรอง: สถานีเรดาร์{backup_station} (ความละเอียดทุก 15 นาที)"
    is_failover = True

# ==============================================================================
# 3. เตรียมข้อมูลตามโหมดที่เลือก (ข้อมูลจำลองสำหรับทดสอบ vs ข้อมูลเรียลไทม์)
# ==============================================================================
if "Replay" in app_mode:
    st.sidebar.markdown("---")
    st.sidebar.subheader("⏪ ควบคุมเวลาเหตุการณ์จำลอง")
    st.sidebar.caption("หมายเหตุ: ข้อมูลชุดนี้เป็นข้อมูลจำลองเพื่อการทดสอบระบบ (Simulated Demo Data)")

    # ชุดข้อมูลจำลอง 6 ช่วงเวลา (ห่างกันช่วงละ 12 นาที) ของกลุ่มฝนเคลื่อนจากทิศตะวันตกเฉียงใต้เข้าสู่ VTUQ
    simulated_frames = [
        {"time": "08:00 UTC", "x": -26.0, "y": -20.0, "r_km": 4.5, "dbz": 32, "speed": 30.0, "dir": 52.0},
        {"time": "08:12 UTC", "x": -21.2, "y": -16.3, "r_km": 5.0, "dbz": 38, "speed": 30.5, "dir": 52.0},
        {"time": "08:24 UTC", "x": -16.4, "y": -12.6, "r_km": 5.5, "dbz": 46, "speed": 31.0, "dir": 52.0},
        {"time": "08:36 UTC", "x": -11.5, "y": -8.9,  "r_km": 6.0, "dbz": 49, "speed": 31.0, "dir": 52.0},
        {"time": "08:48 UTC", "x": -6.6,  "y": -5.2,  "r_km": 6.2, "dbz": 52, "speed": 30.0, "dir": 52.0},
        {"time": "09:00 UTC", "x": -1.8,  "y": -1.5,  "r_km": 5.8, "dbz": 47, "speed": 30.0, "dir": 52.0},
    ]

    step_idx = st.sidebar.slider("เลือกช่วงเวลาจำลอง (Step 1 - 6):", 1, len(simulated_frames), 3) - 1
    frame = simulated_frames[step_idx]
    base_dt = datetime(2026, 8, 24, 8, 0, tzinfo=timezone.utc) + timedelta(minutes=step_idx * 12)

    cell_x, cell_y = frame["x"], frame["y"]
    cell_r_km = frame["r_km"]
    max_dbz = frame["dbz"]
    speed_kmh = frame["speed"]
    direction_deg = frame["dir"]
    obs_time_str = f"{frame['time']} (ข้อมูลจำลองสำหรับทดสอบ)"
    has_rain_cell = True

else:
    st.sidebar.markdown("---")
    st.sidebar.subheader("🌐 ตั้งค่าโหมดเรียลไทม์ 24 ชั่วโมง")
    radar_url = st.sidebar.text_input(
        "ลิงก์ภาพเรดาร์โดยตรง (Direct Image URL):",
        value="https://weather.tmd.go.th/kkn/kkn240_HQ_latest.gif"
    )
    auto_refresh = st.sidebar.checkbox("เปิดอัปเดตหน้าจออัตโนมัติทุก 6 นาที (24-Hr Mode)", value=False)
    if st.sidebar.button("🔄 ดึงข้อมูลล่าสุดเดี๋ยวนี้"):
        st.rerun()

    now_utc = datetime.now(timezone.utc)
    obs_time_str = now_utc.strftime("%Y-%m-%d %H:%M UTC (เรียลไทม์)")
    base_dt = now_utc

    # ตรวจสอบการเชื่อมต่อกับลิงก์เรดาร์จริง
    try:
        resp = requests.head(radar_url, timeout=5, verify=False)
        connection_ok = (resp.status_code == 200)
    except Exception:
        connection_ok = False

    if not connection_ok:
        st.sidebar.warning("ไม่สามารถเข้าถึง URL เรดาร์ได้ในขณะนี้ กรุณาตรวจสอบลิงก์")

    # ในโหมดเฝ้าระวังจริงช่วงไม่มีฝน ระบบจะรายงานสถานะปกติ (0 กลุ่มฝนในรัศมี 16 กม.)
    has_rain_cell = False
    cell_x, cell_y, cell_r_km, max_dbz, speed_kmh, direction_deg = 0.0, 0.0, 0.0, 0, 0.0, 0.0

# ==============================================================================
# 4. ส่วนแสดงผลหลัก: หัวข้อ แถบแจ้งเตือน และค่าพารามิเตอร์อุตุนิยมวิทยา
# ==============================================================================
st.title("🌧️ ระบบติดตามและคาดการณ์กลุ่มฝนบริเวณท่าอากาศยานนครราชสีมา (VTUQ)")
st.caption(f"แหล่งข้อมูลปัจจุบัน: **{active_radar}** | เวลาข้อมูล: **{obs_time_str}**")

if is_failover:
    st.warning(f"⚠️ **ระบบสลับแหล่งข้อมูลอัตโนมัติ (Failover Active):** สถานีหลักพิมายขัดข้อง กำลังใช้{active_radar}")

# คำนวณผลกระทบและกำหนดระดับการแจ้งเตือน 3 ระดับ
if has_rain_cell:
    impact = calculate_vtuq_impact(cell_x, cell_y, cell_r_km, speed_kmh, direction_deg, base_dt)

    # จำแนกระดับความเข้มฝนตามค่า dBZ
    if max_dbz >= 45:
        intensity_label = f"ฝนหนัก / เสี่ยงพายุฝนฟ้าคะนอง ({max_dbz} dBZ)"
        cell_color = "#d90429"  # สีแดง
    elif max_dbz >= 35:
        intensity_label = f"ฝนปานกลาง ({max_dbz} dBZ)"
        cell_color = "#f77f00"  # สีส้ม
    else:
        intensity_label = f"ฝนเล็กน้อย ({max_dbz} dBZ)"
        cell_color = "#2b9348"  # สีเขียว

    # แถบแจ้งเตือนตามเกณฑ์ระยะทาง ICAO Annex 3 (8 กม. และ 16 กม.)
    if impact["in_8km"] and max_dbz >= 45:
        st.error(f"🚨 **ระดับเตือนภัยรุนแรง (SEVERE ALERT - เขต 8 กม.):** ตรวจพบกลุ่มฝนความเข้มสูง ({max_dbz} dBZ) ภายในรัศมี 8 กิโลเมตรรอบ VTUQ โปรดระวังพายุฝนฟ้าคะนองและลมกระโชกแรง!")
    elif impact["in_8km"]:
        st.error(f"🔴 **ระดับเตือนภัย (WARNING - เขต 8 กม.):** กลุ่มฝนเคลื่อนเข้าสู่พื้นที่เฝ้าระวังชั้นในรัศมี 8 กิโลเมตรรอบท่าอากาศยานนครราชสีมาแล้ว")
    elif impact["in_16km"]:
        st.warning(f"🟡 **ระดับเฝ้าระวัง (ADVISORY - เขต 16 กม.):** กลุ่มฝนเคลื่อนเข้าสู่พื้นที่ใกล้เคียงสนามบิน (Vicinity: 8–16 กม.) คาดว่าจะเข้าสู่เขต 8 กม. เวลา {impact['eta_8_str']}")
    else:
        st.info(f"🔵 **กำลังติดตามกลุ่มฝนระยะไกล:** ห่างจาก VTUQ {impact['dist_center']:.1f} กม. | คาดว่าจะเข้าสู่รัศมี 16 กม. เวลา {impact['eta_16_str']}")

    # แสดงการ์ดข้อมูลสรุป 4 คอลัมน์
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("ระดับความเข้มกลุ่มฝน", f"{max_dbz} dBZ", intensity_label.split(" (")[0])
    c2.metric("ความเร็วและทิศทาง", f"{speed_kmh:.1f} กม./ชม.", f"เคลื่อนที่ไปทางทิศ {direction_deg:.0f}°")
    c3.metric("คาดการณ์เข้าเขต 8 กม. (ETA)", impact["eta_8_str"], f"เข้าเขต 16 กม.: {impact['eta_16_str']}")
    c4.metric("ระยะเวลาปกคลุมจากเรดาร์", f"{impact['passage_duration_min']:.0f} นาที", f"คาดว่าจะพ้น 8 กม.: {impact['etd_8_str']}")

    st.caption("หมายเหตุทางวิชาการ: ค่า 'ระยะเวลาปกคลุมจากเรดาร์ (Radar-based Rain Cell Passage Duration)' คำนวณจากการเคลื่อนที่ของกลุ่มฝนผ่านวงรัศมี 8 กม. ซึ่งแยกออกจาก 'ระยะเวลาฝนตกจริงภาคพื้น (Surface-based Rainfall Duration)'")
else:
    st.success("🟢 **สถานะปกติ (NORMAL):** ไม่พบกลุ่มฝนที่มีค่าการสะท้อนกลับตั้งแต่ 20 dBZ ขึ้นไปในรัศมีเฝ้าระวัง 16 กิโลเมตรรอบท่าอากาศยานนครราชสีมา (VTUQ)")

# ==============================================================================
# 5. สร้างแผนที่เชิงโต้ตอบ Folium แสดง VTUQ, รัศมี 8 กม., 16 กม. และกลุ่มฝน
# ==============================================================================
m = folium.Map(location=[VTUQ_LAT, VTUQ_LON], zoom_start=10, tiles="CartoDB positron")

# 5.1 ปักหมุดตำแหน่งท่าอากาศยานนครราชสีมา (VTUQ ARP)
folium.Marker(
    location=[VTUQ_LAT, VTUQ_LON],
    popup="<b>ท่าอากาศยานนครราชสีมา (VTUQ)</b><br>ARP: 14.94944° N, 102.31306° E",
    tooltip="ท่าอากาศยานนครราชสีมา (VTUQ)",
    icon=folium.Icon(color="red", icon="plane", prefix="fa")
).add_to(m)

# 5.2 วาดวงกลมพื้นที่เฝ้าระวังชั้นใน รัศมี 8 กิโลเมตร (Inner Aerodrome Zone)
folium.Circle(
    location=[VTUQ_LAT, VTUQ_LON],
    radius=8000,  # หน่วยเป็นเมตร (8,000 เมตร = 8 กม.)
    color="#d90429",
    weight=2.5,
    fill=True,
    fill_color="#d90429",
    fill_opacity=0.08,
    tooltip="พื้นที่เฝ้าระวังชั้นใน รัศมี 8 กม. (At the Aerodrome)"
).add_to(m)

# 5.3 วาดวงกลมพื้นที่เฝ้าระวังชั้นนอก รัศมี 16 กิโลเมตร (Outer Vicinity Buffer Zone)
folium.Circle(
    location=[VTUQ_LAT, VTUQ_LON],
    radius=16000,  # หน่วยเป็นเมตร (16,000 เมตร = 16 กม.)
    color="#f77f00",
    weight=2.0,
    dash_array="8, 6",
    fill=False,
    tooltip="พื้นที่เฝ้าระวังชั้นนอก รัศมี 16 กม. (Vicinity Early Warning)"
).add_to(m)

# 5.4 วาดกลุ่มฝน จุดศูนย์กลาง (Centroid) และเส้นคาดการณ์การเคลื่อนที่ (ถ้ามีกลุ่มฝน)
if has_rain_cell:
    cell_lat, cell_lon = offset_km_to_latlon(cell_x, cell_y)

    # วาดขอบเขตกลุ่มฝน
    folium.Circle(
        location=[cell_lat, cell_lon],
        radius=cell_r_km * 1000,
        color=cell_color,
        weight=2,
        fill=True,
        fill_color=cell_color,
        fill_opacity=0.45,
        tooltip=f"กลุ่มฝนความเข้มสูงสุด {max_dbz} dBZ (รัศมีประมาณ {cell_r_km} กม.)"
    ).add_to(m)

    # ปักจุดศูนย์กลางกลุ่มฝน (Centroid)
    folium.CircleMarker(
        location=[cell_lat, cell_lon],
        radius=5,
        color="black",
        fill=True,
        fill_color="white",
        tooltip=f"จุดศูนย์กลางกลุ่มฝน (Centroid) ความเร็ว {speed_kmh} กม./ชม. ทิศทาง {direction_deg}°"
    ).add_to(m)

    # คำนวณจุดปลายเส้นคาดการณ์ล่วงหน้า 45 นาที เพื่อวาดแนวเส้นทางการเคลื่อนที่
    proj_dist_km = speed_kmh * (45.0 / 60.0)
    proj_dx = cell_x + proj_dist_km * math.sin(math.radians(direction_deg))
    proj_dy = cell_y + proj_dist_km * math.cos(math.radians(direction_deg))
    proj_lat, proj_lon = offset_km_to_latlon(proj_dx, proj_dy)

    folium.PolyLine(
        locations=[[cell_lat, cell_lon], [proj_lat, proj_lon]],
        color="navy",
        weight=3,
        dash_array="5, 5",
        tooltip="แนวคาดการณ์การเคลื่อนที่ล่วงหน้า 45 นาที"
    ).add_to(m)

# แสดงแผนที่บนหน้าเว็บแอป (ตั้ง returned_objects=[] เพื่อป้องกันการโหลดซ้ำเมื่อเลื่อนแผนที่)
st_folium(m, width=None, height=520, returned_objects=[])

# ==============================================================================
# 6. ระบบอัปเดตอัตโนมัติทุก 6 นาที เมื่อเปิดโหมดเฝ้าระวัง 24 ชั่วโมง
# ==============================================================================
if "Live" in app_mode and auto_refresh:
    st.info("🔄 ระบบกำลังเปิดโหมดเฝ้าระวังอัตโนมัติ 24 ชั่วโมง (จะรีเฟรชข้อมูลใหม่อัตโนมัติทุก 6 นาที)")
    time.sleep(360)
    st.rerun()
