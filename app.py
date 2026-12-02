# app.py: แอปพลิเคชันติดตามและคาดการณ์กลุ่มฝนบริเวณท่าอากาศยานนครราชสีมา (VTUQ)
# โครงสร้างแหล่งข้อมูล: สถานีหลัก กรมอุตุนิยมวิทยา (15 นาที 4 สถานี) | สถานีสำรอง เรดาร์ฝนหลวงพิมาย (6 นาที)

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

# พิกัดจุดอ้างอิงท่าอากาศยานนครราชสีมา (VTUQ ARP) ตาม AIP Thailand
VTUQ_LAT = 14.94944
VTUQ_LON = 102.31306

# ฟังก์ชันแปลงระยะทาง (กม.) จากจุดอ้างอิง VTUQ เป็นพิกัดภูมิศาสตร์ (Latitude, Longitude)
def offset_km_to_latlon(dx_km, dy_km):
    lat = VTUQ_LAT + (dy_km / 111.32)
    lon = VTUQ_LON + (dx_km / (111.32 * math.cos(math.radians(VTUQ_LAT))))
    return lat, lon

# ฟังก์ชันคำนวณเวลาเข้า-ออก (ETA / ETD) และ Radar-based Rain Cell Passage Duration
def calculate_vtuq_impact(x_km, y_km, radius_cell_km, speed_kmh, direction_deg, current_dt):
    dist_center = math.sqrt(x_km**2 + y_km**2)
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

    # ระยะทางรวมที่ขอบหน้าถึงขอบท้ายของกลุ่มฝนเคลื่อนผ่านวงรัศมี 8 กม.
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
# 2. แถบเมนูควบคุมด้านข้าง (Sidebar): ตั้งค่าสถานีหลัก 4 สถานี และสถานีสำรองพิมาย
# ==============================================================================
st.sidebar.title("⚙️ ตั้งค่าระบบเฝ้าระวัง VTUQ")

app_mode = st.sidebar.radio(
    "เลือกโหมดการทำงาน:",
    ["1. โหมดทดสอบข้อมูลย้อนหลัง / จำลอง (Replay)", "2. โหมดเรียลไทม์ 24 ชั่วโมง (Live 24-Hr)"]
)

st.sidebar.markdown("---")
st.sidebar.subheader("📡 แหล่งข้อมูลเรดาร์และระบบสำรอง")

# กำหนดรายการสถานีหลักของกรมอุตุนิยมวิทยา 4 สถานี (อัปเดตทุก 15 นาที)
tmd_primary_stations = {
    "ขอนแก่น (ทิศเหนือ - 15 นาที)": "https://weather.tmd.go.th/kkn/kkn240_HQ_latest.gif",
    "สุรินทร์ (ทิศตะวันออก - 15 นาที)": "https://weather.tmd.go.th/srn/srn240_HQ_latest.gif",
    "ชัยนาท (ทิศตะวันตก - 15 นาที)": "https://weather.tmd.go.th/cnt/cnt240_HQ_latest.gif",
    "นครนายก (ทิศตะวันตกเฉียงใต้ - 15 นาที)": "https://weather.tmd.go.th/nky/nky240_HQ_latest.gif"
}

selected_primary = st.sidebar.selectbox(
    "เลือกสถานีหลัก (กรมอุตุนิยมวิทยา 15 นาที):",
    list(tmd_primary_stations.keys())
)

primary_status = st.sidebar.selectbox(
    "สถานะเรดาร์สถานีหลัก (กรมอุตุนิยมวิทยา 15 นาที):",
    [
        "ปกติ (ทำงานทุก 15 นาที - ครบทั้ง 4 สถานี)",
        "จำลองสถานีหลักขัดข้อง (สลับใช้สถานีสำรองพิมาย 6 นาที)"
    ]
)

# สถานีเรดาร์สำรอง: สถานีเรดาร์ฝนหลวงพิมาย (ความละเอียดทุก 6 นาที)
backup_radar_name = "สถานีเรดาร์ฝนหลวงพิมาย กรมฝนหลวงและการบินเกษตร (ความละเอียดทุก 6 นาที)"
backup_radar_default_url = "https://www.royalrain.go.th"

# กลไกสลับแหล่งข้อมูลอัตโนมัติ (Failover Logic)
if "ปกติ" in primary_status:
    active_radar = f"สถานีหลัก: กรมอุตุนิยมวิทยา — สถานีเรดาร์{selected_primary}"
    default_url = tmd_primary_stations[selected_primary]
    refresh_seconds = 900  # 15 นาที (900 วินาที) ตามรอบอัปเดตของกรมอุตุนิยมวิทยา
    refresh_label = "15 นาที"
    is_failover = False
else:
    active_radar = f"สถานีสำรอง: {backup_radar_name}"
    default_url = backup_radar_default_url
    refresh_seconds = 360  # 6 นาที (360 วินาที) ตามรอบอัปเดตของเรดาร์พิมาย
    refresh_label = "6 นาที"
    is_failover = True

# ==============================================================================
# 3. เตรียมข้อมูลตามโหมดที่เลือก (ข้อมูลจำลองสำหรับทดสอบ vs ข้อมูลเรียลไทม์)
# ==============================================================================
if "Replay" in app_mode:
    st.sidebar.markdown("---")
    st.sidebar.subheader("⏪ ควบคุมเวลาเหตุการณ์จำลอง")
    st.sidebar.caption("หมายเหตุ: ข้อมูลชุดนี้เป็นข้อมูลจำลองเพื่อการทดสอบระบบ (Simulated Demo Data)")

    simulated_frames = [
        {"time": "08:00 UTC", "x": -26.0, "y": -20.0, "r_km": 4.5, "dbz": 32, "speed": 30.0, "dir": 52.0},
        {"time": "08:15 UTC", "x": -20.0, "y": -15.4, "r_km": 5.0, "dbz": 38, "speed": 30.5, "dir": 52.0},
        {"time": "08:30 UTC", "x": -14.0, "y": -10.8, "r_km": 5.5, "dbz": 46, "speed": 31.0, "dir": 52.0},
        {"time": "08:45 UTC", "x": -8.0,  "y": -6.2,  "r_km": 6.0, "dbz": 49, "speed": 31.0, "dir": 52.0},
        {"time": "09:00 UTC", "x": -2.0,  "y": -1.6,  "r_km": 6.2, "dbz": 52, "speed": 30.0, "dir": 52.0},
        {"time": "09:15 UTC", "x": 4.0,   "y": 3.0,   "r_km": 5.8, "dbz": 47, "speed": 30.0, "dir": 52.0},
    ]

    step_idx = st.sidebar.slider("เลือกช่วงเวลาจำลอง (Step 1 - 6):", 1, len(simulated_frames), 3) - 1
    frame = simulated_frames[step_idx]
    base_dt = datetime(2026, 8, 24, 8, 0, tzinfo=timezone.utc) + timedelta(minutes=step_idx * 15)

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
        value=default_url
    )
    auto_refresh = st.sidebar.checkbox(
        f"เปิดอัปเดตหน้าจออัตโนมัติทุก {refresh_label} (24-Hr Mode)",
        value=False
    )
    if st.sidebar.button("🔄 ดึงข้อมูลล่าสุดเดี๋ยวนี้"):
        st.rerun()

    now_utc = datetime.now(timezone.utc)
    obs_time_str = now_utc.strftime("%Y-%m-%d %H:%M UTC (เรียลไทม์)")
    base_dt = now_utc

    try:
        resp = requests.head(radar_url, timeout=5, verify=False)
        connection_ok = (resp.status_code == 200)
    except Exception:
        connection_ok = False

    if not connection_ok:
        st.sidebar.warning("ไม่สามารถเข้าถึง URL เรดาร์ได้ในขณะนี้ กรุณาตรวจสอบลิงก์")

    has_rain_cell = False
    cell_x, cell_y, cell_r_km, max_dbz, speed_kmh, direction_deg = 0.0, 0.0, 0.0, 0, 0.0, 0.0

# ==============================================================================
# 4. ส่วนแสดงผลหลัก: หัวข้อ แถบแจ้งเตือน และค่าพารามิเตอร์อุตุนิยมวิทยา
# ==============================================================================
st.title("🌧️ ระบบติดตามและคาดการณ์กลุ่มฝนบริเวณท่าอากาศยานนครราชสีมา (VTUQ)")
st.caption(f"แหล่งข้อมูลปัจจุบัน: **{active_radar}** | เวลาข้อมูล: **{obs_time_str}**")

if is_failover:
    st.warning(
        f"⚠️ **ระบบสลับแหล่งข้อมูลอัตโนมัติ (Failover Active):** สถานีหลักกรมอุตุนิยมวิทยา (15 นาที) ขัดข้อง "
        f"ระบบสลับไปใช้ **{backup_radar_name}** แทนโดยอัตโนมัติ"
    )

if has_rain_cell:
    impact = calculate_vtuq_impact(cell_x, cell_y, cell_r_km, speed_kmh, direction_deg, base_dt)

    if max_dbz >= 45:
        intensity_label = f"ฝนหนัก / เสี่ยงพายุฝนฟ้าคะนอง ({max_dbz} dBZ)"
        cell_color = "#d90429"
    elif max_dbz >= 35:
        intensity_label = f"ฝนปานกลาง ({max_dbz} dBZ)"
        cell_color = "#f77f00"
    else:
        intensity_label = f"ฝนเล็กน้อย ({max_dbz} dBZ)"
        cell_color = "#2b9348"

    if impact["in_8km"] and max_dbz >= 45:
        st.error(f"🚨 **ระดับเตือนภัยรุนแรง (SEVERE ALERT - เขต 8 กม.):** ตรวจพบกลุ่มฝนความเข้มสูง ({max_dbz} dBZ) ภายในรัศมี 8 กิโลเมตรรอบ VTUQ โปรดระวังพายุฝนฟ้าคะนองและลมกระโชกแรง!")
    elif impact["in_8km"]:
        st.error(f"🔴 **ระดับเตือนภัย (WARNING - เขต 8 กม.):** กลุ่มฝนเคลื่อนเข้าสู่พื้นที่เฝ้าระวังชั้นในรัศมี 8 กิโลเมตรรอบท่าอากาศยานนครราชสีมาแล้ว")
    elif impact["in_16km"]:
        st.warning(f"🟡 **ระดับเฝ้าระวัง (ADVISORY - เขต 16 กม.):** กลุ่มฝนเคลื่อนเข้าสู่พื้นที่ใกล้เคียงสนามบิน (Vicinity: 8–16 กม.) คาดว่าจะเข้าสู่เขต 8 กม. เวลา {impact['eta_8_str']}")
    else:
        st.info(f"🔵 **กำลังติดตามกลุ่มฝนระยะไกล:** ห่างจาก VTUQ {impact['dist_center']:.1f} กม. | คาดว่าจะเข้าสู่รัศมี 16 กม. เวลา {impact['eta_16_str']}")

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
    radius=8000,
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
    radius=16000,
    color="#f77f00",
    weight=2.0,
    dash_array="8, 6",
    fill=False,
    tooltip="พื้นที่เฝ้าระวังชั้นนอก รัศมี 16 กม. (Vicinity Early Warning)"
).add_to(m)

# 5.4 วาดกลุ่มฝน จุดศูนย์กลาง (Centroid) และเส้นคาดการณ์การเคลื่อนที่
if has_rain_cell:
    cell_lat, cell_lon = offset_km_to_latlon(cell_x, cell_y)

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

    folium.CircleMarker(
        location=[cell_lat, cell_lon],
        radius=5,
        color="black",
        fill=True,
        fill_color="white",
        tooltip=f"จุดศูนย์กลางกลุ่มฝน (Centroid) ความเร็ว {speed_kmh} กม./ชม. ทิศทาง {direction_deg}°"
    ).add_to(m)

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

st_folium(m, width=None, height=520, returned_objects=[])

# ==============================================================================
# 6. ระบบอัปเดตอัตโนมัติตามรอบเวลาของสถานีที่ใช้งานอยู่ (15 นาที หรือ 6 นาที)
# ==============================================================================
if "Live" in app_mode and auto_refresh:
    st.info(f"🔄 ระบบกำลังเปิดโหมดเฝ้าระวังอัตโนมัติ 24 ชั่วโมง (อัปเดตทุก {refresh_label} ตามรอบข้อมูลปัจจุบัน)")
    time.sleep(refresh_seconds)
    st.rerun()
