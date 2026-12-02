# app.py: แอปพลิเคชันติดตามและคาดการณ์กลุ่มฝนบริเวณท่าอากาศยานนครราชสีมา (VTUQ)
# อัปเดต: ซ้อนทับภาพเรดาร์ทั้ง 5 สถานี (ภาพนิ่ง / ภาพ Loop) ลงบนแผนที่ขอบเขตเฝ้าระวัง VTUQ (8 กม. / 16 กม.)

import streamlit as st
import streamlit.components.v1 as components
import folium
from streamlit_folium import st_folium
import math
import time
import base64
import io
import requests
import urllib3
from datetime import datetime, timezone, timedelta

# ตรวจสอบไลบรารีประมวลผลภาพสำหรับตัดพื้นหลังสีดำให้โปร่งใส
try:
    from PIL import Image
    import numpy as np
    HAS_IMAGE_TOOLS = True
except ImportError:
    HAS_IMAGE_TOOLS = False

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==============================================================================
# ส่วนที่ 1: ตั้งค่าหน้าจอและฐานข้อมูลพิกัด VTUQ เชื่อมโยงกับสถานีเรดาร์ทั้ง 5 แห่ง
# ==============================================================================
st.set_page_config(
    page_title="VTUQ Radar Map Overlay & Nowcast",
    page_icon="🌧️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# พิกัดจุดอ้างอิงท่าอากาศยานนครราชสีมา (VTUQ ARP) ตาม AIP Thailand
VTUQ_LAT = 14.94944
VTUQ_LON = 102.31306

# ฐานข้อมูลพิกัดและข้อมูลเชื่อมโยงของสถานีเรดาร์ทั้ง 5 แห่ง (รัศมีภาพ 240 กม.)
RADAR_STATIONS_META = {
    "ขอนแก่น": {
        "full_name": "สถานีเรดาร์ขอนแก่น (กรมอุตุนิยมวิทยา - 15 นาที)",
        "role": "สถานีหลัก (ทิศเหนือ)",
        "lat": 16.4625,
        "lon": 102.7858,
        "range_km": 240.0,
        "color": "blue",
        "static_url": "https://weather.tmd.go.th/kkn/kkn240_HQ_latest.jpg",
        "loop_url": "https://weather.tmd.go.th/kkn240_HQ_Loop_edit2.php",
        "overlay_loop_url": "https://weather.tmd.go.th/kkn/kkn240_HQ_latest.jpg"
    },
    "สุรินทร์": {
        "full_name": "สถานีเรดาร์สุรินทร์ (กรมอุตุนิยมวิทยา - 15 นาที)",
        "role": "สถานีหลัก (ทิศตะวันออก)",
        "lat": 14.8878,
        "lon": 103.4936,
        "range_km": 240.0,
        "color": "blue",
        "static_url": "https://weather.tmd.go.th/srn/srn240_HQ_latest.jpg",
        "loop_url": "https://weather.tmd.go.th/srn/srnHQloop.gif",
        "overlay_loop_url": "https://weather.tmd.go.th/srn/srnHQloop.gif"
    },
    "นครนายก": {
        "full_name": "สถานีเรดาร์นครนายก / เขาเขียว (กรมอุตุนิยมวิทยา - 15 นาที)",
        "role": "สถานีหลัก (ทิศตะวันตกเฉียงใต้)",
        "lat": 14.3650,
        "lon": 101.3710,
        "range_km": 240.0,
        "color": "blue",
        "static_url": "https://weather.tmd.go.th/kkw/kkw240_HQ_latest.jpg",
        "loop_url": "https://weather.tmd.go.th/kkw/kkwHQLoop.gif",
        "overlay_loop_url": "https://weather.tmd.go.th/kkw/kkwHQLoop.gif"
    },
    "ชัยนาท": {
        "full_name": "สถานีเรดาร์ชัยนาท (กรมอุตุนิยมวิทยา - 15 นาที)",
        "role": "สถานีหลัก (ทิศตะวันตก)",
        "lat": 15.1567,
        "lon": 100.1914,
        "range_km": 240.0,
        "color": "blue",
        "static_url": "https://weather.tmd.go.th/chn/chn240_HQ_latest.jpg",
        "loop_url": "https://weather.tmd.go.th/chn/chnHQloop.gif",
        "overlay_loop_url": "https://weather.tmd.go.th/chn/chnHQloop.gif"
    },
    "พิมาย": {
        "full_name": "สถานีเรดาร์ฝนหลวงพิมาย (กรมฝนหลวงฯ - 6 นาที)",
        "role": "สถานีสำรอง (ระยะประชิด)",
        "lat": 15.1820,
        "lon": 102.4980,
        "range_km": 240.0,
        "color": "green",
        "static_url": "https://weather.tmd.go.th/pmi/pmi240_latest.png",
        "loop_url": "https://weather.tmd.go.th/pmi/pmi240_latest.png",
        "overlay_loop_url": "https://weather.tmd.go.th/pmi/pmi240_latest.png"
    }
}

# ==============================================================================
# ส่วนที่ 2: ฟังก์ชันคำนวณพิกัดภูมิศาสตร์ ระยะทาง มุมทิศทาง และการซ้อนทับภาพเรดาร์
# ==============================================================================
def calculate_distance_and_bearing(lat1, lon1, lat2, lon2):
    """คำนวณระยะทาง (กม.) และมุม Azimuth (องศา) จากจุดที่ 1 ไปยังจุดที่ 2"""
    mean_lat_rad = math.radians((lat1 + lat2) / 2.0)
    dx_km = (lon2 - lon1) * 111.32 * math.cos(mean_lat_rad)
    dy_km = (lat2 - lat1) * 111.32
    dist_km = math.sqrt(dx_km**2 + dy_km**2)
    bearing_deg = (math.degrees(math.atan2(dx_km, dy_km)) + 360.0) % 360.0
    return dist_km, bearing_deg

def compute_radar_overlay_bounds(radar_lat, radar_lon, effective_range_km, shift_ns_km=0.0, shift_ew_km=0.0):
    """คำนวณขอบเขต [[lat_min, lon_min], [lat_max, lon_max]] สำหรับวางภาพเรดาร์บนแผนที่ Folium"""
    center_lat = radar_lat + (shift_ns_km / 111.32)
    center_lon = radar_lon + (shift_ew_km / (111.32 * math.cos(math.radians(radar_lat))))

    lat_offset = effective_range_km / 111.32
    lon_offset = effective_range_km / (111.32 * math.cos(math.radians(center_lat)))

    south_lat = center_lat - lat_offset
    north_lat = center_lat + lat_offset
    west_lon = center_lon - lon_offset
    east_lon = center_lon + lon_offset
    return [[south_lat, west_lon], [north_lat, east_lon]]

def offset_km_to_latlon(dx_km, dy_km):
    lat = VTUQ_LAT + (dy_km / 111.32)
    lon = VTUQ_LON + (dx_km / (111.32 * math.cos(math.radians(VTUQ_LAT))))
    return lat, lon

def fetch_and_prepare_overlay_image(url, transparent_bg=True, crop_margins=(0.0, 0.0, 0.0, 0.0)):
    """ดึงภาพเรดาร์และตัดพื้นหลังสีดำให้โปร่งใส (RGBA Base64) เพื่อไม่ให้บังแผนที่ VTUQ"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
    }
    try:
        resp = requests.get(url.strip(), headers=headers, timeout=12, verify=False)
        if resp.status_code != 200:
            return url, None, f"HTTP_{resp.status_code}"

        raw_bytes = resp.content
        if not transparent_bg or not HAS_IMAGE_TOOLS or url.lower().endswith(".gif"):
            return url, raw_bytes, "DIRECT_OK"

        # แปลงเป็น RGBA และตัดขอบภาพ (ซ้าย, บน, ขวา, ล่าง) ตามสัดส่วนที่ปรับจูน
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
        w, h = img.size
        left = int(w * crop_margins[0])
        top = int(h * crop_margins[1])
        right = int(w * (1.0 - crop_margins[2]))
        bottom = int(h * (1.0 - crop_margins[3]))
        if right > left + 20 and bottom > top + 20:
            img = img.crop((left, top, right, bottom))

        arr = np.array(img)
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

        # ตัดพื้นหลังสีดำ/เทาเข้ม (R, G, B ต่ำกว่า 38) ให้โปร่งใส (Alpha = 0)
        dark_bg_mask = (r < 38) & (g < 38) & (b < 38)
        arr[dark_bg_mask, 3] = 0

        # บันทึกเป็น Base64 PNG เพื่อส่งให้ Folium ImageOverlay แสดงผลทันที
        out_img = Image.fromarray(arr, mode="RGBA")
        buf = io.BytesIO()
        out_img.save(buf, format="PNG")
        b64_str = base64.b64encode(buf.getvalue()).decode("utf-8")
        data_uri = f"data:image/png;base64,{b64_str}"
        return data_uri, raw_bytes, "TRANSPARENT_OK"

    except Exception:
        return url, None, "BROWSER_URL_ONLY"

def calculate_vtuq_impact(x_km, y_km, radius_cell_km, speed_kmh, direction_deg, current_dt):
    dist_center = math.sqrt(x_km**2 + y_km**2)
    dist_to_16km = max(0.0, dist_center - radius_cell_km - 16.0)
    dist_to_8km = max(0.0, dist_center - radius_cell_km - 8.0)

    angle_to_airport = (math.degrees(math.atan2(-x_km, -y_km)) + 360) % 360
    angle_diff = abs((direction_deg - angle_to_airport + 180) % 360 - 180)
    is_approaching = (angle_diff <= 45.0) or (dist_center <= 16.0 + radius_cell_km)

    if not is_approaching or speed_kmh <= 0:
        return {
            "dist_center": dist_center, "in_16km": dist_center <= (16.0 + radius_cell_km),
            "in_8km": dist_center <= (8.0 + radius_cell_km),
            "eta_16_str": "ไม่ได้มุ่งหน้าเข้าพื้นที่", "eta_8_str": "ไม่ได้มุ่งหน้าเข้าพื้นที่",
            "etd_8_str": "-", "passage_duration_min": 0.0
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
        "dist_center": dist_center, "in_16km": in_16, "in_8km": in_8,
        "eta_16_str": "อยู่ในเขต 16 กม. แล้ว" if in_16 else f"{eta_16_time.strftime('%H:%M')} UTC (อีก {eta_16_min:.0f} นาที)",
        "eta_8_str": "อยู่ในเขต 8 กม. แล้ว" if in_8 else f"{eta_8_time.strftime('%H:%M')} UTC (อีก {eta_8_min:.0f} นาที)",
        "etd_8_str": f"{etd_8_time.strftime('%H:%M')} UTC",
        "passage_duration_min": passage_duration_min
    }

# ==============================================================================
# ส่วนที่ 3: แถบเมนูควบคุมด้านข้าง (Sidebar)
# ==============================================================================
st.sidebar.title("⚙️ ตั้งค่าระบบเฝ้าระวัง VTUQ")

app_mode = st.sidebar.radio(
    "เลือกโหมดการทำงาน:",
    ["2. โหมดเรียลไทม์ 24 ชั่วโมง (Live 24-Hr)", "1. โหมดทดสอบข้อมูลย้อนหลัง / จำลอง (Replay)"]
)

show_radar_markers = st.sidebar.checkbox("แสดงหมุดและเส้นเชื่อมโยงสถานีเรดาร์ทั้ง 5 แห่ง", value=True)
map_zoom = st.sidebar.slider("ระดับการซูมแผนที่รอบ VTUQ:", min_value=7, max_value=11, value=8)

# ตัวแปรควบคุมหลัก
selected_station_key = "พิมาย"
image_view_type = "1. ภาพนิ่ง"
overlay_mode = "ซ้อนทับเฉพาะสถานีที่เลือก"
overlay_opacity = 0.65
transparent_bg = True
effective_range_km = 265.0
shift_ns_km = 0.0
shift_ew_km = 0.0
crop_margins = (0.0, 0.0, 0.14, 0.0)  # ค่าเริ่มต้นตัดแถบสเกลสีด้านขวาของภาพเรดาร์ TMD ออก
show_side_preview = True
auto_refresh = False

if "Live" in app_mode:
    st.sidebar.markdown("---")
    st.sidebar.subheader("🌐 ตั้งค่าภาพเรดาร์และการซ้อนทับแผนที่")

    image_view_type = st.sidebar.radio(
        "1) รูปแบบภาพเรดาร์:",
        ["1. ภาพนิ่ง", "2. ภาพ Loop"]
    )

    station_options = {
        "1. เรดาร์ขอนแก่น (15 นาที)": "ขอนแก่น",
        "2. เรดาร์สุรินทร์ (15 นาที)": "สุรินทร์",
        "3. เรดาร์นครนายก (15 นาที)": "นครนายก",
        "4. เรดาร์ชัยนาท (15 นาที)": "ชัยนาท",
        "5. เรดาร์พิมาย กรมฝนหลวง (6 นาที)": "พิมาย",
    }
    if image_view_type == "2. ภาพ Loop":
        # ภาพ Loop มี 4 สถานีหลักตามรายการ
        loop_options = {k: v for k, v in station_options.items() if v != "พิมาย"}
        chosen_label = st.sidebar.selectbox("2) เลือกสถานีเรดาร์ (ภาพ Loop):", list(loop_options.keys()))
        selected_station_key = loop_options[chosen_label]
    else:
        chosen_label = st.sidebar.selectbox("2) เลือกสถานีเรดาร์ (ภาพนิ่ง):", list(station_options.keys()), index=4)
        selected_station_key = station_options[chosen_label]

    overlay_mode = st.sidebar.radio(
        "3) รูปแบบการซ้อนทับบนแผนที่ VTUQ:",
        [
            "ซ้อนทับเฉพาะสถานีที่เลือก",
            "ซ้อนทับรวมหลายสถานีพร้อมกัน (เลือกได้)",
            "ไม่ซ้อนทับภาพเรดาร์ (ดูเฉพาะแผนที่)"
        ]
    )

    multi_selected_keys = []
    if overlay_mode == "ซ้อนทับรวมหลายสถานีพร้อมกัน (เลือกได้)":
        multi_selected_keys = st.sidebar.multiselect(
            "เลือกสถานีที่ต้องการซ้อนทับพร้อมกัน:",
            list(RADAR_STATIONS_META.keys()),
            default=["พิมาย", "ขอนแก่น", "นครนายก"]
        )

    overlay_opacity = st.sidebar.slider("ความเข้มของการซ้อนทับ (Opacity):", 0.15, 1.0, 0.65, 0.05)
    transparent_bg = st.sidebar.checkbox("ตัดพื้นหลังสีดำออกให้โปร่งใส (เห็นแผนที่ด้านล่างชัด)", value=True)
    show_side_preview = st.sidebar.checkbox("แสดงหน้าต่างภาพเรดาร์ต้นฉบับคู่กันด้านข้าง", value=True)

    # เมนูย่อยสำหรับปรับจูนพิกัดภาพเรดาร์ให้ตรงกับขอบเขตจังหวัดบนแผนที่จริง
    with st.sidebar.expander("🎯 ปรับจูนพิกัดและขอบภาพเรดาร์ (Calibration)"):
        st.caption("ปรับค่าด้านล่างเพื่อให้วงเรดาร์และแนวฝนตรงกับพิกัด VTUQ บนแผนที่:")
        effective_range_km = st.slider("รัศมีขอบภาพรวม (กม.):", 220.0, 320.0, 265.0, 5.0)
        crop_right_pct = st.slider("ตัดแถบสเกลสีด้านขวาออก (%):", 0, 25, 14, 1)
        shift_ns_km = st.slider("เลื่อนเหนือ (+) / ใต้ (-) [กม.]:", -30.0, 30.0, 0.0, 1.0)
        shift_ew_km = st.slider("เลื่อนตะวันออก (+) / ตก (-) [กม.]:", -30.0, 30.0, 0.0, 1.0)
        crop_margins = (0.0, 0.0, crop_right_pct / 100.0, 0.0)

    is_backup_active = (selected_station_key == "พิมาย")
    refresh_seconds = 360 if is_backup_active else 900
    refresh_label = "6 นาที" if is_backup_active else "15 นาที"

    auto_refresh = st.sidebar.checkbox(f"เปิดอัปเดตอัตโนมัติทุก {refresh_label} (24-Hr Mode)", value=False)
    if st.sidebar.button("🔄 ดึงข้อมูลเรดาร์ล่าสุดเดี๋ยวนี้"):
        st.rerun()

    now_utc = datetime.now(timezone.utc)
    obs_time_str = now_utc.strftime("%Y-%m-%d %H:%M UTC (เรียลไทม์)")
    base_dt = now_utc
    has_rain_cell = False
    cell_x, cell_y, cell_r_km, max_dbz, speed_kmh, direction_deg = 0.0, 0.0, 0.0, 0, 0.0, 0.0

else:
    st.sidebar.markdown("---")
    st.sidebar.subheader("⏪ ควบคุมเวลาเหตุการณ์จำลอง")
    replay_source = st.sidebar.radio(
        "เลือกชุดข้อมูลจำลอง:",
        ["สถานีหลัก: กรมอุตุนิยมวิทยา (รอบ 15 นาที)", "สถานีสำรอง: เรดาร์ฝนหลวงพิมาย (รอบ 6 นาที)"]
    )
    is_backup_active = ("พิมาย" in replay_source)
    selected_station_key = "พิมาย" if is_backup_active else "ขอนแก่น"
    step_minutes = 6 if is_backup_active else 15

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
# ส่วนที่ 4: ส่วนหัวของหน้าจอและแถบสถานะโครงข่ายเรดาร์
# ==============================================================================
st.title("🌧️ ระบบซ้อนทับภาพเรดาร์และเฝ้าระวังกลุ่มฝนรอบท่าอากาศยานนครราชสีมา (VTUQ)")
st.caption(
    f"ศูนย์กลางแผนที่: **ท่าอากาศยานนครราชสีมา (VTUQ: {VTUQ_LAT:.5f}° N, {VTUQ_LON:.5f}° E)** | "
    f"เวลาข้อมูล: **{obs_time_str}**"
)

net_col1, net_col2 = st.columns(2)
with net_col1:
    if not is_backup_active:
        st.info(f"📡 **สถานีหลัก (กำลังใช้งาน):** กรมอุตุนิยมวิทยา 15 นาที — **สถานีเรดาร์{selected_station_key}**")
    else:
        st.warning("📡 **สถานีหลัก (สแตนด์บาย):** กรมอุตุนิยมวิทยา 15 นาที (ขอนแก่น / สุรินทร์ / นครนายก / ชัยนาท)")

with net_col2:
    if is_backup_active:
        st.success("🛰️ **สถานีเรดาร์สำรอง (กำลังใช้งาน):** **พิมาย กรมฝนหลวงฯ (อัปเดตทุก 6 นาที)**")
    else:
        st.info("🛰️ **สถานีเรดาร์สำรอง (พร้อมสแตนด์บาย):** **พิมาย กรมฝนหลวงฯ (อัปเดตทุก 6 นาที)**")

if has_rain_cell:
    impact = calculate_vtuq_impact(cell_x, cell_y, cell_r_km, speed_kmh, direction_deg, base_dt)
    cell_color = "#d90429" if max_dbz >= 45 else ("#f77f00" if max_dbz >= 35 else "#2b9348")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("ระดับความเข้มกลุ่มฝน", f"{max_dbz} dBZ")
    c2.metric("ความเร็วและทิศทาง", f"{speed_kmh:.1f} กม./ชม.", f"ทิศ {direction_deg:.0f}°")
    c3.metric("คาดการณ์เข้าเขต 8 กม. (ETA)", impact["eta_8_str"], f"เข้าเขต 16 กม.: {impact['eta_16_str']}")
    c4.metric("ระยะเวลาปกคลุมจากเรดาร์", f"{impact['passage_duration_min']:.0f} นาที", f"พ้น 8 กม.: {impact['etd_8_str']}")

# ==============================================================================
# ส่วนที่ 5: สร้างแผนที่ Folium ศูนย์กลาง VTUQ + ซ้อนทับภาพเรดาร์ + เส้นเชื่อมโยง 5 สถานี
# ==============================================================================
m = folium.Map(location=[VTUQ_LAT, VTUQ_LON], zoom_start=map_zoom, tiles="OpenStreetMap")

# 5.1 ซ้อนทับชั้นภาพเรดาร์ (Image Overlay) ในโหมดเรียลไทม์ 24 ชั่วโมง
preview_image_bytes = None
preview_url = ""
preview_status = ""

if "Live" in app_mode and overlay_mode != "ไม่ซ้อนทับภาพเรดาร์ (ดูเฉพาะแผนที่)":
    stations_to_overlay = [selected_station_key] if overlay_mode == "ซ้อนทับเฉพาะสถานีที่เลือก" else multi_selected_keys

    for st_key in stations_to_overlay:
        st_meta = RADAR_STATIONS_META[st_key]
        target_url = st_meta["static_url"] if image_view_type == "1. ภาพนิ่ง" else st_meta["overlay_loop_url"]

        # ปรับสเกลรัศมีรวมขอบภาพให้ตรงกับตำแหน่งจานสายอากาศของสถานีนั้น
        station_range = effective_range_km * (st_meta["range_km"] / 240.0)
        bounds = compute_radar_overlay_bounds(
            st_meta["lat"], st_meta["lon"], station_range, shift_ns_km, shift_ew_km
        )

        # ดึงภาพและทำพื้นหลังโปร่งใส (หากเปิดโหมดตัดพื้นหลัง)
        overlay_img_src, raw_bytes, status = fetch_and_prepare_overlay_image(
            target_url, transparent_bg=transparent_bg, crop_margins=crop_margins
        )

        if st_key == selected_station_key:
            preview_image_bytes = raw_bytes
            preview_url = st_meta["static_url"] if image_view_type == "1. ภาพนิ่ง" else st_meta["loop_url"]
            preview_status = status

        # วางชั้นภาพเรดาร์ซ้อนทับลงบนแผนที่ Folium
        folium.raster_layers.ImageOverlay(
            image=overlay_img_src,
            bounds=bounds,
            opacity=overlay_opacity,
            interactive=True,
            cross_origin=False,
            zindex=2,
            name=f"เรดาร์{st_key} ({image_view_type})"
        ).add_to(m)

# 5.2 ปักหมุดศูนย์กลางท่าอากาศยานนครราชสีมา (VTUQ ARP) และวงรัศมีเฝ้าระวัง 8 กม. / 16 กม.
folium.Marker(
    location=[VTUQ_LAT, VTUQ_LON],
    popup="<b>ท่าอากาศยานนครราชสีมา (VTUQ) — ศูนย์กลางแผนที่</b><br>ARP: 14.94944° N, 102.31306° E",
    tooltip="ศูนย์กลาง: ท่าอากาศยานนครราชสีมา (VTUQ)",
    icon=folium.Icon(color="red", icon="plane", prefix="fa")
).add_to(m)

folium.Circle(
    location=[VTUQ_LAT, VTUQ_LON],
    radius=8000,
    color="#d90429",
    weight=3.0,
    fill=True,
    fill_color="#d90429",
    fill_opacity=0.06,
    tooltip="พื้นที่เฝ้าระวังชั้นใน รัศมี 8 กม. (At the Aerodrome)"
).add_to(m)

folium.Circle(
    location=[VTUQ_LAT, VTUQ_LON],
    radius=16000,
    color="#f77f00",
    weight=2.5,
    dash_array="8, 6",
    fill=False,
    tooltip="พื้นที่เฝ้าระวังชั้นนอก รัศมี 16 กม. (Vicinity Early Warning)"
).add_to(m)

# 5.3 ปักหมุดสถานีเรดาร์ทั้ง 5 แห่ง และลากเส้นเชื่อมโยงระยะทาง-มุมทิศทางเข้าสู่ VTUQ
linkage_rows = []
for st_key, st_meta in RADAR_STATIONS_META.items():
    dist_km, bearing_from_radar = calculate_distance_and_bearing(
        st_meta["lat"], st_meta["lon"], VTUQ_LAT, VTUQ_LON
    )
    _, bearing_from_vtuq = calculate_distance_and_bearing(
        VTUQ_LAT, VTUQ_LON, st_meta["lat"], st_meta["lon"]
    )
    linkage_rows.append({
        "สถานีเรดาร์": f"เรดาร์{st_key}",
        "บทบาท": st_meta["role"],
        "พิกัดสถานี": f"{st_meta['lat']:.4f}° N, {st_meta['lon']:.4f}° E",
        "ระยะห่างถึง VTUQ (กม.)": f"{dist_km:.1f}",
        "ทิศจาก VTUQ ไปเรดาร์": f"{bearing_from_vtuq:.1f}°",
        "ทิศจากเรดาร์มา VTUQ": f"{bearing_from_radar:.1f}°"
    })

    if show_radar_markers:
        is_active_st = (st_key == selected_station_key)
        # ลากเส้นเชื่อมโยงจากสถานีเรดาร์แต่ละแห่งมายัง VTUQ
        folium.PolyLine(
            locations=[[st_meta["lat"], st_meta["lon"]], [VTUQ_LAT, VTUQ_LON]],
            color="#2b9348" if st_key == "พิมาย" else "#1d3557",
            weight=2.5 if is_active_st else 1.2,
            opacity=0.85 if is_active_st else 0.45,
            dash_array="4, 6",
            tooltip=f"เชื่อมโยง เรดาร์{st_key} ↔ VTUQ: ระยะ {dist_km:.1f} กม. (ทิศเข้า VTUQ {bearing_from_radar:.1f}°)"
        ).add_to(m)

        folium.Marker(
            location=[st_meta["lat"], st_meta["lon"]],
            popup=(
                f"<b>{st_meta['full_name']}</b><br>"
                f"พิกัด: {st_meta['lat']:.4f}° N, {st_meta['lon']:.4f}° E<br>"
                f"ระยะห่างถึง VTUQ: <b>{dist_km:.1f} กม.</b> (มุมทิศ {bearing_from_radar:.1f}°)"
            ),
            tooltip=f"{st_meta['full_name']} (ห่าง VTUQ {dist_km:.1f} กม.)",
            icon=folium.Icon(
                color="green" if st_key == "พิมาย" else "blue",
                icon="broadcast-tower" if st_key == "พิมาย" else "wifi",
                prefix="fa"
            )
        ).add_to(m)

# 5.4 แสดงกลุ่มฝนจำลอง (เฉพาะในโหมด Replay)
if has_rain_cell:
    cell_lat, cell_lon = offset_km_to_latlon(cell_x, cell_y)
    folium.Circle(
        location=[cell_lat, cell_lon], radius=cell_r_km * 1000,
        color=cell_color, weight=2, fill=True, fill_color=cell_color, fill_opacity=0.45
    ).add_to(m)

# เพิ่มตัวควบคุมเปิด/ปิด Layer บนมุมขวาบนของแผนที่
folium.LayerControl(collapsed=True).add_to(m)

# ==============================================================================
# ส่วนที่ 6: จัดวางหน้าจอแสดงผล (แผนที่ซ้อนทับเรดาร์ + ภาพต้นฉบับ + ตารางเชื่อมโยงพิกัด)
# ==============================================================================
if "Live" in app_mode and show_side_preview:
    col_map, col_raw = st.columns([3, 2])
    with col_map:
        st.subheader(f"🗺️ แผนที่ซ้อนทับเรดาร์ (ศูนย์กลาง VTUQ) — กำลังซ้อนทับ: เรดาร์{selected_station_key}")
        st_folium(m, width=None, height=580, returned_objects=[])
    with col_raw:
        st.subheader(f"🖼️ ภาพต้นฉบับ: เรดาร์{selected_station_key} ({image_view_type})")
        if preview_image_bytes is not None:
            st.image(preview_image_bytes, use_container_width=True)
        elif preview_url.lower().endswith(".php"):
            components.iframe(preview_url, height=540, scrolling=True)
        else:
            st.markdown(
                f'<img src="{preview_url}" style="width:100%; border-radius:8px; border:1px solid #ccc;" />',
                unsafe_allow_html=True
            )
        st.link_button("🔗 เปิดภาพเรดาร์ต้นฉบับเต็มจอ", preview_url)
else:
    st.subheader("🗺️ แผนที่ซ้อนทับภาพเรดาร์ตรวจอากาศรอบท่าอากาศยานนครราชสีมา (VTUQ)")
    st_folium(m, width=None, height=620, returned_objects=[])

# แสดงตารางเชื่อมโยงพิกัดระหว่าง VTUQ กับเรดาร์ทั้ง 5 แห่ง
st.markdown("### 📐 ตารางเชื่อมโยงพิกัดท่าอากาศยานนครราชสีมา (VTUQ) กับสถานีเรดาร์ทั้ง 5 แห่ง")
st.dataframe(linkage_rows, use_container_width=True, hide_index=True)

# ==============================================================================
# ส่วนที่ 7: ระบบอัปเดตอัตโนมัติตามรอบเวลาของสถานี (15 นาที หรือ 6 นาที)
# ==============================================================================
if "Live" in app_mode and auto_refresh:
    st.info(f"🔄 ระบบกำลังเปิดโหมดเฝ้าระวังอัตโนมัติ 24 ชั่วโมง (อัปเดตทุก {refresh_label})")
    time.sleep(refresh_seconds)
    st.rerun()
