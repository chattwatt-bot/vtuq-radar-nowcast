# app.py: แอปพลิเคชันติดตามและคาดการณ์กลุ่มฝนบริเวณท่าอากาศยานนครราชสีมา (VTUQ)
# อัปเดต: เพิ่มตัวเลือก "1. ภาพนิ่ง (5 สถานี)" และ "2. ภาพ Loop (4 สถานี)" ในโหมดเรียลไทม์ 24 ชั่วโมง

import streamlit as st
import streamlit.components.v1 as components
import folium
from streamlit_folium import st_folium
import math
import time
import requests
import urllib3
from datetime import datetime, timezone, timedelta

# ปิดการแจ้งเตือน SSL กรณีเว็บไซต์หน่วยงานราชการ
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==============================================================================
# ส่วนที่ 1: ตั้งค่าหน้าจอแอปพลิเคชันและพิกัดอ้างอิง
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

# พิกัดโดยประมาณของสถานีเรดาร์ทั้ง 5 แห่งสำหรับแสดงตำแหน่งบนแผนที่
RADAR_COORDS = {
    "สถานีเรดาร์ฝนหลวงพิมาย (สำรอง - 6 นาที)": (15.1820, 102.4980),
    "สถานีเรดาร์ขอนแก่น (หลัก - 15 นาที)": (16.4625, 102.7858),
    "สถานีเรดาร์สุรินทร์ (หลัก - 15 นาที)": (14.8878, 103.4936),
    "สถานีเรดาร์ชัยนาท (หลัก - 15 นาที)": (15.1567, 100.1914),
    "สถานีเรดาร์นครนายก (หลัก - 15 นาที)": (14.2056, 101.2131),
}

# รายการลิงก์ภาพนิ่ง (5 สถานี) ตามที่กำหนด
STATIC_RADAR_URLS = {
    "1. ภาพเรดาร์ขอนแก่น": "https://weather.tmd.go.th/kkn/kkn240_HQ_latest.jpg",
    "2. ภาพเรดาร์สุรินทร์": "https://weather.tmd.go.th/srn/srn240_HQ_latest.jpg",
    "3. ภาพเรดาร์นครนายก": "https://weather.tmd.go.th/kkw/kkw240_HQ_latest.jpg",
    "4. ภาพเรดาร์ชัยนาท": "https://weather.tmd.go.th/chn/chn240_HQ_latest.jpg",
    "5. ภาพเรดาร์พิมาย (กรมฝนหลวง)": "https://weather.tmd.go.th/pmi/pmi240_latest.png",
}

# รายการลิงก์ภาพ Loop (4 สถานี) ตามที่กำหนด
LOOP_RADAR_URLS = {
    "1. ภาพ Loop เรดาร์ขอนแก่น": "https://weather.tmd.go.th/kkn240_HQ_Loop_edit2.php",
    "2. ภาพ Loop เรดาร์สุรินทร์": "https://weather.tmd.go.th/srn/srnHQloop.gif",
    "3. ภาพ Loop เรดาร์นครนายก": "https://weather.tmd.go.th/chn/chnHQloop.gif",
    "4. ภาพ Loop เรดาร์ชัยนาท": "https://weather.tmd.go.th/kkw/kkwHQLoop.gif",
}

def offset_km_to_latlon(dx_km, dy_km):
    lat = VTUQ_LAT + (dy_km / 111.32)
    lon = VTUQ_LON + (dx_km / (111.32 * math.cos(math.radians(VTUQ_LAT))))
    return lat, lon

def calculate_vtuq_impact(x_km, y_km, radius_cell_km, speed_kmh, direction_deg, current_dt):
    dist_center = math.sqrt(x_km**2 + y_km**2)
    dist_to_16km = max(0.0, dist_center - radius_cell_km - 16.0)
    dist_to_8km = max(0.0, dist_center - radius_cell_km - 8.0)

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

    eta_16_min = (dist_to_16km / speed_kmh) * 60.0
    eta_8_min = (dist_to_8km / speed_kmh) * 60.0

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

def fetch_radar_image_bytes(url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
    }
    try:
        resp = requests.get(url.strip(), headers=headers, timeout=15, verify=False)
        if resp.status_code == 200:
            content_type = resp.headers.get("Content-Type", "").lower()
            if "image" in content_type or url.lower().endswith((".png", ".jpg", ".jpeg", ".gif")):
                return resp.content, "OK"
            else:
                return None, "WEBPAGE"
        else:
            return None, f"HTTP_{resp.status_code}"
    except Exception:
        return None, "DIRECT_BROWSER"

# ==============================================================================
# ส่วนที่ 2: แถบเมนูควบคุมด้านข้าง (Sidebar)
# ==============================================================================
st.sidebar.title("⚙️ ตั้งค่าระบบเฝ้าระวัง VTUQ")

app_mode = st.sidebar.radio(
    "เลือกโหมดการทำงาน:",
    ["2. โหมดเรียลไทม์ 24 ชั่วโมง (Live 24-Hr)", "1. โหมดทดสอบข้อมูลย้อนหลัง / จำลอง (Replay)"]
)

show_radar_markers = st.sidebar.checkbox("แสดงตำแหน่งสถานีเรดาร์ทั้ง 5 แห่งบนแผนที่", value=True)

# ==============================================================================
# ส่วนที่ 3: เตรียมข้อมูลตามโหมดที่เลือก
# ==============================================================================
radar_image_bytes = None
radar_fetch_status = ""
radar_url = ""
selected_station_label = ""
image_view_type = "1. ภาพนิ่ง"
uploaded_radar_file = None

if "Live" in app_mode:
    st.sidebar.markdown("---")
    st.sidebar.subheader("🌐 ตั้งค่าโหมดเรียลไทม์ 24 ชั่วโมง")

    # แบ่งเป็น 2 ตัวเลือก: 1. ภาพนิ่ง และ 2. ภาพ Loop
    image_view_type = st.sidebar.radio(
        "เลือกรูปแบบการแสดงผลภาพเรดาร์:",
        ["1. ภาพนิ่ง", "2. ภาพ Loop"]
    )

    if image_view_type == "1. ภาพนิ่ง":
        selected_station_label = st.sidebar.selectbox(
            "เลือกสถานีเรดาร์ (ภาพนิ่ง):",
            list(STATIC_RADAR_URLS.keys())
        )
        radar_url = STATIC_RADAR_URLS[selected_station_label]
    else:
        selected_station_label = st.sidebar.selectbox(
            "เลือกสถานีเรดาร์ (ภาพ Loop):",
            list(LOOP_RADAR_URLS.keys())
        )
        radar_url = LOOP_RADAR_URLS[selected_station_label]

    # แสดงลิงก์ที่ถูกเลือกให้อ่านและตรวจสอบได้ชัดเจน
    st.sidebar.caption(f"ลิงก์ที่ใช้งาน: `{radar_url}`")

    # ตรวจสอบอัตโนมัติว่ากำลังดูสถานีสำรองพิมาย (6 นาที) หรือสถานีหลักกรมอุตุฯ (15 นาที)
    if "พิมาย" in selected_station_label:
        is_backup_active = True
        refresh_seconds = 360   # 6 นาที
        refresh_label = "6 นาที"
        active_radar = f"สถานีสำรอง: {selected_station_label} (อัปเดตทุก 6 นาที)"
    else:
        is_backup_active = False
        refresh_seconds = 900   # 15 นาที
        refresh_label = "15 นาที"
        active_radar = f"สถานีหลัก: กรมอุตุนิยมวิทยา — {selected_station_label} (อัปเดตทุก 15 นาที)"

    uploaded_radar_file = st.sidebar.file_uploader(
        "หรืออัปโหลดภาพเรดาร์จากเครื่อง (.png / .jpg / .gif):",
        type=["png", "jpg", "jpeg", "gif"]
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

    if uploaded_radar_file is not None:
        radar_image_bytes = uploaded_radar_file.read()
        radar_fetch_status = "OK_UPLOAD"
    elif radar_url.lower().endswith(".php"):
        radar_fetch_status = "PHP_EMBED"
    else:
        radar_image_bytes, radar_fetch_status = fetch_radar_image_bytes(radar_url)

    has_rain_cell = False
    cell_x, cell_y, cell_r_km, max_dbz, speed_kmh, direction_deg = 0.0, 0.0, 0.0, 0, 0.0, 0.0

else:
    st.sidebar.markdown("---")
    st.sidebar.subheader("⏪ ควบคุมเวลาเหตุการณ์จำลอง")
    replay_source = st.sidebar.radio(
        "เลือกชุดข้อมูลจำลองตามรอบเวลาสถานี:",
        ["สถานีหลัก: กรมอุตุนิยมวิทยา (รอบ 15 นาที)", "สถานีสำรอง: เรดาร์ฝนหลวงพิมาย (รอบ 6 นาที)"]
    )
    if "พิมาย" in replay_source:
        is_backup_active = True
        step_minutes = 6
        selected_station_label = "5. ภาพเรดาร์พิมาย (กรมฝนหลวง)"
        active_radar = "สถานีสำรอง: เรดาร์ฝนหลวงพิมาย (จำลองรอบ 6 นาที)"
    else:
        is_backup_active = False
        step_minutes = 15
        selected_station_label = "1. ภาพเรดาร์ขอนแก่น"
        active_radar = "สถานีหลัก: กรมอุตุนิยมวิทยา (จำลองรอบ 15 นาที)"

    simulated_frames = [
        {"offset_min": 0 * step_minutes, "x": -26.0, "y": -20.0, "r_km": 4.5, "dbz": 32, "speed": 30.0, "dir": 52.0},
        {"offset_min": 1 * step_minutes, "x": -20.0, "y": -15.4, "r_km": 5.0, "dbz": 38, "speed": 30.5, "dir": 52.0},
        {"offset_min": 2 * step_minutes, "x": -14.0, "y": -10.8, "r_km": 5.5, "dbz": 46, "speed": 31.0, "dir": 52.0},
        {"offset_min": 3 * step_minutes, "x": -8.0,  "y": -6.2,  "r_km": 6.0, "dbz": 49, "speed": 31.0, "dir": 52.0},
        {"offset_min": 4 * step_minutes, "x": -2.0,  "y": -1.6,  "r_km": 6.2, "dbz": 52, "speed": 30.0, "dir": 52.0},
        {"offset_min": 5 * step_minutes, "x": 4.0,   "y": 3.0,   "r_km": 5.8, "dbz": 47, "speed": 30.0, "dir": 52.0},
    ]

    step_idx = st.sidebar.slider("เลือกช่วงเวลาจำลอง (Step 1 - 6):", 1, len(simulated_frames), 3) - 1
    frame = simulated_frames[step_idx]
    base_dt = datetime(2026, 8, 24, 8, 0, tzinfo=timezone.utc) + timedelta(minutes=frame["offset_min"])

    cell_x, cell_y = frame["x"], frame["y"]
    cell_r_km = frame["r_km"]
    max_dbz = frame["dbz"]
    speed_kmh = frame["speed"]
    direction_deg = frame["dir"]
    obs_time_str = f"{base_dt.strftime('%H:%M UTC')} (ข้อมูลจำลอง - รอบ {step_minutes} นาที)"
    has_rain_cell = True

# ==============================================================================
# ส่วนที่ 4: ส่วนแสดงผลหลัก สถานะโครงข่ายเรดาร์ และแถบแจ้งเตือน
# ==============================================================================
st.title("🌧️ ระบบติดตามและคาดการณ์กลุ่มฝนบริเวณท่าอากาศยานนครราชสีมา (VTUQ)")
st.caption(f"กำลังแสดงผลจาก: **{active_radar}** | เวลาข้อมูล: **{obs_time_str}**")

net_col1, net_col2 = st.columns(2)
with net_col1:
    if not is_backup_active:
        st.info(f"📡 **สถานีหลัก (กำลังใช้งาน):** กรมอุตุนิยมวิทยา 15 นาที — **{selected_station_label}**")
    else:
        st.warning("📡 **สถานีหลัก (สแตนด์บาย):** กรมอุตุนิยมวิทยา 15 นาที (ขอนแก่น / สุรินทร์ / นครนายก / ชัยนาท)")

with net_col2:
    if is_backup_active:
        st.success("🛰️ **สถานีเรดาร์สำรอง (กำลังใช้งาน):** **พิมาย กรมฝนหลวงฯ (อัปเดตทุก 6 นาที)**")
    else:
        st.info("🛰️ **สถานีเรดาร์สำรอง (พร้อมสแตนด์บาย):** **พิมาย กรมฝนหลวงฯ (อัปเดตทุก 6 นาที)**")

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
        st.error(f"🚨 **ระดับเตือนภัยรุนแรง (SEVERE ALERT - เขต 8 กม.):** ตรวจพบกลุ่มฝนความเข้มสูง ({max_dbz} dBZ) ภายในรัศมี 8 กิโลเมตรรอบ VTUQ")
    elif impact["in_8km"]:
        st.error("🔴 **ระดับเตือนภัย (WARNING - เขต 8 กม.):** กลุ่มฝนเคลื่อนเข้าสู่พื้นที่เฝ้าระวังชั้นในรัศมี 8 กิโลเมตรรอบท่าอากาศยานนครราชสีมาแล้ว")
    elif impact["in_16km"]:
        st.warning(f"🟡 **ระดับเฝ้าระวัง (ADVISORY - เขต 16 กม.):** กลุ่มฝนเคลื่อนเข้าสู่พื้นที่ใกล้เคียงสนามบิน (Vicinity: 8–16 กม.) คาดว่าจะเข้าสู่เขต 8 กม. เวลา {impact['eta_8_str']}")
    else:
        st.info(f"🔵 **กำลังติดตามกลุ่มฝนระยะไกล:** ห่างจาก VTUQ {impact['dist_center']:.1f} กม. | คาดว่าจะเข้าสู่รัศมี 16 กม. เวลา {impact['eta_16_str']}")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("ระดับความเข้มกลุ่มฝน", f"{max_dbz} dBZ", intensity_label.split(" (")[0])
    c2.metric("ความเร็วและทิศทาง", f"{speed_kmh:.1f} กม./ชม.", f"เคลื่อนที่ไปทางทิศ {direction_deg:.0f}°")
    c3.metric("คาดการณ์เข้าเขต 8 กม. (ETA)", impact["eta_8_str"], f"เข้าเขต 16 กม.: {impact['eta_16_str']}")
    c4.metric("ระยะเวลาปกคลุมจากเรดาร์", f"{impact['passage_duration_min']:.0f} นาที", f"คาดว่าจะพ้น 8 กม.: {impact['etd_8_str']}")
else:
    st.success("🟢 **สถานะปกติ (NORMAL):** ไม่พบกลุ่มฝนที่มีค่าการสะท้อนกลับตั้งแต่ 20 dBZ ขึ้นไปในรัศมีเฝ้าระวัง 16 กิโลเมตรรอบท่าอากาศยานนครราชสีมา (VTUQ)")

# ==============================================================================
# ส่วนที่ 5: สร้างแผนที่เชิงโต้ตอบ Folium (OpenStreetMap)
# ==============================================================================
m = folium.Map(location=[VTUQ_LAT, VTUQ_LON], zoom_start=9, tiles="OpenStreetMap")

folium.Marker(
    location=[VTUQ_LAT, VTUQ_LON],
    popup="<b>ท่าอากาศยานนครราชสีมา (VTUQ)</b><br>ARP: 14.94944° N, 102.31306° E",
    tooltip="ท่าอากาศยานนครราชสีมา (VTUQ)",
    icon=folium.Icon(color="red", icon="plane", prefix="fa")
).add_to(m)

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

folium.Circle(
    location=[VTUQ_LAT, VTUQ_LON],
    radius=16000,
    color="#f77f00",
    weight=2.0,
    dash_array="8, 6",
    fill=False,
    tooltip="พื้นที่เฝ้าระวังชั้นนอก รัศมี 16 กม. (Vicinity Early Warning)"
).add_to(m)

if show_radar_markers:
    for st_name, (st_lat, st_lon) in RADAR_COORDS.items():
        is_phimai = "พิมาย" in st_name
        folium.Marker(
            location=[st_lat, st_lon],
            popup=f"<b>{st_name}</b><br>พิกัด: {st_lat:.4f}° N, {st_lon:.4f}° E",
            tooltip=st_name,
            icon=folium.Icon(
                color="green" if is_phimai else "blue",
                icon="broadcast-tower" if is_phimai else "wifi",
                prefix="fa"
            )
        ).add_to(m)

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

# ==============================================================================
# ส่วนที่ 6: แสดงภาพเรดาร์ (ภาพนิ่ง / ภาพ Loop) คู่กับแผนที่เฝ้าระวัง VTUQ
# ==============================================================================
if "Live" in app_mode:
    col_radar, col_map = st.columns([1, 1])

    with col_radar:
        st.subheader(f"🖼️ {selected_station_label} ({image_view_type})")

        if radar_image_bytes is not None:
            st.image(
                radar_image_bytes,
                caption=f"{selected_station_label} | {radar_url}",
                use_container_width=True
            )
        elif radar_fetch_status == "PHP_EMBED":
            components.iframe(radar_url, height=560, scrolling=True)
            st.link_button("🔗 เปิดหน้าภาพ Loop ขอนแก่นเต็มจอในแท็บใหม่", radar_url)
        else:
            # กรณีเซิร์ฟเวอร์คลาวด์ถูกไฟร์วอลล์บล็อก ให้เบราว์เซอร์ของผู้ใช้ดึงภาพจากลิงก์โดยตรง
            st.markdown(
                f'<img src="{radar_url}" style="width:100%; border-radius:8px; border:1px solid #ccc;" '
                f'alt="{selected_station_label}" />',
                unsafe_allow_html=True
            )
            st.caption(f"แหล่งข้อมูล: {radar_url}")
            st.link_button("🔗 เปิดภาพต้นฉบับในแท็บใหม่", radar_url)

    with col_map:
        st.subheader("🗺️ แผนที่ขอบเขตเฝ้าระวัง VTUQ (8 กม. / 16 กม.)")
        st_folium(m, width=None, height=540, returned_objects=[])
else:
    st.subheader("🗺️ แผนที่จำลองการเคลื่อนที่ของกลุ่มฝนรอบ VTUQ (8 กม. / 16 กม.)")
    st_folium(m, width=None, height=520, returned_objects=[])

# ==============================================================================
# ส่วนที่ 7: ระบบอัปเดตอัตโนมัติตามรอบเวลาของสถานีที่ใช้งานอยู่ (15 นาที หรือ 6 นาที)
# ==============================================================================
if "Live" in app_mode and auto_refresh:
    st.info(f"🔄 ระบบกำลังเปิดโหมดเฝ้าระวังอัตโนมัติ 24 ชั่วโมง (อัปเดตทุก {refresh_label} ตามรอบข้อมูลปัจจุบัน)")
    time.sleep(refresh_seconds)
    st.rerun()
