# app.py: แอปพลิเคชันติดตามและคาดการณ์กลุ่มฝนบริเวณท่าอากาศยานนครราชสีมา (VTUQ)
# อัปเดต: วาดพิกัดท่าอากาศยานนครราชสีมา (VTUQ) และวงรัศมี 8, 16, 32, 64 กม. ลงบนภาพเรดาร์โดยตรง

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

try:
    from PIL import Image, ImageDraw, ImageFont, ImageSequence
    import numpy as np
    HAS_IMAGE_TOOLS = True
except ImportError:
    HAS_IMAGE_TOOLS = False

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ==============================================================================
# ส่วนที่ 1: ตั้งค่าหน้าจอและฐานข้อมูลพิกัด VTUQ เชื่อมโยงกับสถานีเรดาร์ทั้ง 5 แห่ง
# ==============================================================================
st.set_page_config(
    page_title="VTUQ Radar Overlay & Airport Range Rings",
    page_icon="🌧️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# พิกัดจุดอ้างอิงท่าอากาศยานนครราชสีมา (VTUQ ARP) ตาม AIP Thailand
VTUQ_LAT = 14.94944
VTUQ_LON = 102.31306

# ฐานข้อมูลพิกัดและลิงก์ของสถานีเรดาร์ทั้ง 5 แห่ง (รัศมีภาพ 240 กม.)
RADAR_STATIONS_META = {
    "ขอนแก่น": {
        "full_name": "สถานีเรดาร์ขอนแก่น (กรมอุตุนิยมวิทยา - 15 นาที)",
        "role": "สถานีหลัก (ทิศเหนือ)",
        "lat": 16.4625,
        "lon": 102.7858,
        "range_km": 240.0,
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
        "static_url": "https://weather.tmd.go.th/pmi/pmi240_latest.png",
        "loop_url": "https://weather.tmd.go.th/pmi/pmi240_latest.png",
        "overlay_loop_url": "https://weather.tmd.go.th/pmi/pmi240_latest.png"
    }
}

# ==============================================================================
# ส่วนที่ 2: ฟังก์ชันคำนวณพิกัดและวาดหมุด VTUQ + วงรัศมี 8, 16, 32, 64 กม. ลงบนภาพเรดาร์
# ==============================================================================
def calculate_distance_and_bearing(lat1, lon1, lat2, lon2):
    """คำนวณระยะทาง (กม.) และมุม Azimuth (องศา) จากจุดที่ 1 ไปยังจุดที่ 2"""
    mean_lat_rad = math.radians((lat1 + lat2) / 2.0)
    dx_km = (lon2 - lon1) * 111.32 * math.cos(mean_lat_rad)
    dy_km = (lat2 - lat1) * 111.32
    dist_km = math.sqrt(dx_km**2 + dy_km**2)
    bearing_deg = (math.degrees(math.atan2(dx_km, dy_km)) + 360.0) % 360.0
    return dist_km, bearing_deg

def draw_text_with_outline(draw, pos, text, fill_color, font):
    """วาดข้อความพร้อมขอบเงาสีดำ เพื่อให้อ่านตัวเลขระยะรัศมีได้ชัดเจนบนทุกสีฝน"""
    x, y = pos
    for ox, oy in [(-1, -1), (1, -1), (-1, 1), (1, 1), (0, 1), (1, 0)]:
        draw.text((x + ox, y + oy), text, fill=(0, 0, 0, 255), font=font)
    draw.text((x, y), text, fill=fill_color, font=font)

def draw_dashed_circle(draw, cx, cy, r_px, color, width=2, dash_deg=6, gap_deg=4):
    """วาดวงกลมเส้นประลงบนภาพด้วย Pillow"""
    if r_px <= 2:
        return
    bbox = [cx - r_px, cy - r_px, cx + r_px, cy + r_px]
    angle = 0
    while angle < 360:
        draw.arc(bbox, start=angle, end=min(360, angle + dash_deg), fill=color, width=width)
        angle += (dash_deg + gap_deg)

def annotate_vtuq_on_radar_frame(pil_img, radar_lat, radar_lon, range_km,
                                 cx_pct, cy_pct, r240_pct, show_cal_240=True):
    """วาดตำแหน่ง VTUQ และวงรัศมี 8, 16, 32, 64 กม. ลงบนภาพเรดาร์ 1 เฟรม"""
    frame = pil_img.convert("RGBA")
    w, h = frame.size
    draw = ImageDraw.Draw(frame, "RGBA")
    font = ImageFont.load_default()

    # 1. พิกัดศูนย์กลางจานสายอากาศเรดาร์และมาตราส่วนพิกเซลต่อกิโลเมตร
    radar_cx = w * (cx_pct / 100.0)
    radar_cy = h * (cy_pct / 100.0)
    r_max_px = h * (r240_pct / 100.0)
    px_per_km = r_max_px / range_km

    # (ทางเลือก) วาดเส้นอ้างอิงวงขอบนอก 240 กม. ของเรดาร์เพื่อช่วยปรับจูนให้ตรงขอบวงจริง
    if show_cal_240:
        draw_dashed_circle(
            draw, radar_cx, radar_cy, r_max_px,
            color=(180, 180, 180, 170), width=1, dash_deg=4, gap_deg=6
        )

    # 2. คำนวณตำแหน่งพิกเซลของท่าอากาศยานนครราชสีมา (VTUQ) เทียบกับสถานีเรดาร์
    mean_lat_rad = math.radians((radar_lat + VTUQ_LAT) / 2.0)
    dx_km = (VTUQ_LON - radar_lon) * 111.32 * math.cos(mean_lat_rad)
    dy_km = (VTUQ_LAT - radar_lat) * 111.32

    vtuq_x = radar_cx + (dx_km * px_per_km)
    vtuq_y = radar_cy - (dy_km * px_per_km)  # แกน Y ภาพเรียงจากบนลงล่าง

    # 3. วาดวงกลมรัศมี 8, 16, 32 และ 64 กิโลเมตร รอบ VTUQ
    rings_spec = [
        {"km": 8,  "color": (255, 45, 45, 255),   "width": 2, "dashed": False, "label": "8 km"},
        {"km": 16, "color": (255, 175, 0, 255),   "width": 2, "dashed": True,  "label": "16 km"},
        {"km": 32, "color": (0, 230, 255, 245),   "width": 2, "dashed": True,  "label": "32 km"},
        {"km": 64, "color": (255, 255, 255, 235), "width": 2, "dashed": True,  "label": "64 km"},
    ]

    for ring in rings_spec:
        r_px = ring["km"] * px_per_km
        if ring["dashed"]:
            draw_dashed_circle(draw, vtuq_x, vtuq_y, r_px, color=ring["color"], width=ring["width"])
        else:
            draw.ellipse(
                [vtuq_x - r_px, vtuq_y - r_px, vtuq_x + r_px, vtuq_y + r_px],
                outline=ring["color"], width=ring["width"]
            )
        # วางป้ายตัวเลขระยะรัศมีที่ด้านบนสุดของวงกลมแต่ละวง
        label_x = vtuq_x - 14
        label_y = vtuq_y - r_px - 12
        if 0 <= label_x < w - 30 and 0 <= label_y < h - 15:
            draw_text_with_outline(draw, (label_x, label_y), ring["label"], ring["color"], font)

    # 4. วาดสัญลักษณ์หมุดสนามบิน VTUQ (สามเหลี่ยมสีแดงขอบขาว + กากบาท + ชื่อ VTUQ)
    tri_size = 7
    triangle_pts = [
        (vtuq_x, vtuq_y - tri_size),
        (vtuq_x - tri_size, vtuq_y + tri_size),
        (vtuq_x + tri_size, vtuq_y + tri_size)
    ]
    draw.polygon(triangle_pts, fill=(255, 30, 30, 255), outline=(255, 255, 255, 255))
    draw_text_with_outline(
        draw, (vtuq_x + 10, vtuq_y - 6),
        "VTUQ", (255, 255, 100, 255), font
    )

    return frame

def fetch_and_annotate_radar_image(url, st_meta, cx_pct, cy_pct, r240_pct, show_cal_240=True):
    """ดึงภาพเรดาร์จาก URL และวาดพิกัด VTUQ + วงรัศมี 8, 16, 32, 64 กม. ลงบนภาพ (รองรับทั้งภาพนิ่งและ GIF)"""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
    }
    try:
        resp = requests.get(url.strip(), headers=headers, timeout=15, verify=False)
        if resp.status_code != 200:
            return None, f"HTTP_{resp.status_code}"

        raw_bytes = resp.content
        if not HAS_IMAGE_TOOLS:
            return raw_bytes, "RAW_ONLY"

        img = Image.open(io.BytesIO(raw_bytes))

        # กรณีเป็นภาพเคลื่อนไหว GIF Loop: วาดพิกัด VTUQ และวงรัศมีลงบนทุกเฟรม
        if getattr(img, "is_animated", False) and img.n_frames > 1:
            annotated_frames = []
            durations = []
            for frame in ImageSequence.Iterator(img):
                dur = frame.info.get("duration", 500)
                durations.append(dur)
                drawn = annotate_vtuq_on_radar_frame(
                    frame, st_meta["lat"], st_meta["lon"], st_meta["range_km"],
                    cx_pct, cy_pct, r240_pct, show_cal_240
                ).convert("RGB")
                annotated_frames.append(drawn)

            out_buf = io.BytesIO()
            annotated_frames[0].save(
                out_buf,
                format="GIF",
                save_all=True,
                append_images=annotated_frames[1:],
                duration=durations,
                loop=0
            )
            return out_buf.getvalue(), "ANNOTATED_GIF"

        # กรณีเป็นภาพนิ่ง (JPG / PNG)
        drawn_single = annotate_vtuq_on_radar_frame(
            img, st_meta["lat"], st_meta["lon"], st_meta["range_km"],
            cx_pct, cy_pct, r240_pct, show_cal_240
        )
        out_buf = io.BytesIO()
        drawn_single.save(out_buf, format="PNG")
        return out_buf.getvalue(), "ANNOTATED_PNG"

    except Exception:
        return None, "FETCH_ERROR"

def compute_radar_overlay_bounds(radar_lat, radar_lon, effective_range_km, shift_ns_km=0.0, shift_ew_km=0.0):
    center_lat = radar_lat + (shift_ns_km / 111.32)
    center_lon = radar_lon + (shift_ew_km / (111.32 * math.cos(math.radians(radar_lat))))
    lat_offset = effective_range_km / 111.32
    lon_offset = effective_range_km / (111.32 * math.cos(math.radians(center_lat)))
    return [[center_lat - lat_offset, center_lon - lon_offset], [center_lat + lat_offset, center_lon + lon_offset]]

def prepare_map_overlay_transparent(raw_bytes, crop_right_pct=14):
    """ตัดพื้นหลังสีดำของภาพเรดาร์ออกให้โปร่งใสสำหรับวางซ้อนทับบนแผนที่ Folium"""
    if raw_bytes is None or not HAS_IMAGE_TOOLS:
        return None
    try:
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
        if getattr(img, "is_animated", False):
            # หากเป็น GIF ให้ใช้ Base64 โดยตรงเพื่อรักษาภาพเคลื่อนไหว
            b64 = base64.b64encode(raw_bytes).decode("utf-8")
            return f"data:image/gif;base64,{b64}"

        w, h = img.size
        right = int(w * (1.0 - crop_right_pct / 100.0))
        if right > 50:
            img = img.crop((0, 0, right, h))
        arr = np.array(img)
        dark_mask = (arr[:, :, 0] < 38) & (arr[:, :, 1] < 38) & (arr[:, :, 2] < 38)
        arr[dark_mask, 3] = 0
        out_buf = io.BytesIO()
        Image.fromarray(arr, mode="RGBA").save(out_buf, format="PNG")
        b64 = base64.b64encode(out_buf.getvalue()).decode("utf-8")
        return f"data:image/png;base64,{b64}"
    except Exception:
        return None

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
show_outer_rings_map = st.sidebar.checkbox("แสดงวงรัศมี 32 กม. และ 64 กม. บนแผนที่ด้วย", value=True)
map_zoom = st.sidebar.slider("ระดับการซูมแผนที่รอบ VTUQ:", min_value=7, max_value=11, value=8)

selected_station_key = "พิมาย"
image_view_type = "1. ภาพนิ่ง"
overlay_mode = "ซ้อนทับเฉพาะสถานีที่เลือก"
overlay_opacity = 0.65
effective_range_km = 265.0
crop_right_pct = 14
shift_ns_km = 0.0
shift_ew_km = 0.0
cx_pct = 42.5
cy_pct = 50.0
r240_pct = 46.5
show_cal_240 = True
auto_refresh = False

if "Live" in app_mode:
    st.sidebar.markdown("---")
    st.sidebar.subheader("🌐 ตั้งค่าภาพเรดาร์และการซ้อนทับ")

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
        loop_options = {k: v for k, v in station_options.items() if v != "พิมาย"}
        chosen_label = st.sidebar.selectbox("2) เลือกสถานีเรดาร์ (ภาพ Loop):", list(loop_options.keys()), index=1)
        selected_station_key = loop_options[chosen_label]
    else:
        chosen_label = st.sidebar.selectbox("2) เลือกสถานีเรดาร์ (ภาพนิ่ง):", list(station_options.keys()), index=4)
        selected_station_key = station_options[chosen_label]

    # เมนูปรับจูนตำแหน่งจุดศูนย์กลางจานเรดาร์และวง 240 กม. บนภาพเรดาร์ให้ตรงเป๊ะ
    with st.sidebar.expander("🎯 ปรับจูนพิกัด VTUQ บนภาพเรดาร์ (Image Calibration)", expanded=True):
        st.caption("ปรับให้วงเส้นประสีเทา (240 กม.) ตรงกับวงขอบนอกสุดของภาพเรดาร์:")
        cx_pct = st.slider("จุดศูนย์กลางเรดาร์แนวนอน X (%):", 30.0, 60.0, 42.5, 0.5)
        cy_pct = st.slider("จุดศูนย์กลางเรดาร์แนวตั้ง Y (%):", 35.0, 65.0, 50.0, 0.5)
        r240_pct = st.slider("รัศมีวง 240 กม. เทียบความสูงภาพ (%):", 35.0, 55.0, 46.5, 0.5)
        show_cal_240 = st.checkbox("แสดงวงเทียบ 240 กม. (ช่วยปรับจูน)", value=True)

    overlay_mode = st.sidebar.radio(
        "3) รูปแบบการซ้อนทับบนแผนที่ Folium:",
        [
            "ซ้อนทับเฉพาะสถานีที่เลือก",
            "ไม่ซ้อนทับภาพเรดาร์ (ดูเฉพาะแผนที่)"
        ]
    )
    overlay_opacity = st.sidebar.slider("ความเข้มการซ้อนทับบนแผนที่:", 0.15, 1.0, 0.65, 0.05)

    with st.sidebar.expander("🗺️ ปรับจูนการซ้อนทับบนแผนที่ Folium"):
        effective_range_km = st.slider("รัศมีขอบภาพบนแผนที่ (กม.):", 220.0, 320.0, 265.0, 5.0)
        crop_right_pct = st.slider("ตัดแถบสเกลสีด้านขวาออก (%):", 0, 25, 14, 1)
        shift_ns_km = st.slider("เลื่อนเหนือ (+) / ใต้ (-) [กม.]:", -30.0, 30.0, 0.0, 1.0)
        shift_ew_km = st.slider("เลื่อนตะวันออก (+) / ตก (-) [กม.]:", -30.0, 30.0, 0.0, 1.0)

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
st.title("🌧️ ระบบเฝ้าระวังกลุ่มฝนบริเวณท่าอากาศยานนครราชสีมา (VTUQ)")
st.caption(
    f"พิกัดสนามบิน VTUQ: **{VTUQ_LAT:.5f}° N, {VTUQ_LON:.5f}° E** | "
    f"วงรัศมีเฝ้าระวัง: **8 กม. / 16 กม. / 32 กม. / 64 กม.** | เวลา: **{obs_time_str}**"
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
# ส่วนที่ 5: ดึงภาพเรดาร์ วาดพิกัด VTUQ + รัศมี 8, 16, 32, 64 กม. และสร้างแผนที่ Folium
# ==============================================================================
st_meta = RADAR_STATIONS_META[selected_station_key]
target_url = st_meta["static_url"] if image_view_type == "1. ภาพนิ่ง" else st_meta["loop_url"]
overlay_url = st_meta["static_url"] if image_view_type == "1. ภาพนิ่ง" else st_meta["overlay_loop_url"]

annotated_radar_bytes = None
fetch_status = ""
if "Live" in app_mode:
    annotated_radar_bytes, fetch_status = fetch_and_annotate_radar_image(
        overlay_url, st_meta, cx_pct, cy_pct, r240_pct, show_cal_240
    )

# สร้างแผนที่ Folium ศูนย์กลาง VTUQ
m = folium.Map(location=[VTUQ_LAT, VTUQ_LON], zoom_start=map_zoom, tiles="OpenStreetMap")

if "Live" in app_mode and overlay_mode == "ซ้อนทับเฉพาะสถานีที่เลือก":
    bounds = compute_radar_overlay_bounds(
        st_meta["lat"], st_meta["lon"], effective_range_km, shift_ns_km, shift_ew_km
    )
    map_img_src = prepare_map_overlay_transparent(annotated_radar_bytes, crop_right_pct=crop_right_pct)
    if map_img_src is None:
        map_img_src = overlay_url

    folium.raster_layers.ImageOverlay(
        image=map_img_src,
        bounds=bounds,
        opacity=overlay_opacity,
        interactive=True,
        cross_origin=False,
        zindex=2,
        name=f"เรดาร์{selected_station_key} ({image_view_type})"
    ).add_to(m)

# ปักหมุด VTUQ บนแผนที่ Folium
folium.Marker(
    location=[VTUQ_LAT, VTUQ_LON],
    popup="<b>ท่าอากาศยานนครราชสีมา (VTUQ)</b><br>ARP: 14.94944° N, 102.31306° E",
    tooltip="ท่าอากาศยานนครราชสีมา (VTUQ)",
    icon=folium.Icon(color="red", icon="plane", prefix="fa")
).add_to(m)

# วาดวงรัศมี 8 กม. และ 16 กม. บนแผนที่ Folium
folium.Circle(
    location=[VTUQ_LAT, VTUQ_LON], radius=8000,
    color="#d90429", weight=2.5, fill=True, fill_color="#d90429", fill_opacity=0.06,
    tooltip="รัศมี 8 กม. (At the Aerodrome)"
).add_to(m)

folium.Circle(
    location=[VTUQ_LAT, VTUQ_LON], radius=16000,
    color="#f77f00", weight=2.0, dash_array="8, 6", fill=False,
    tooltip="รัศมี 16 กม. (Vicinity Zone)"
).add_to(m)

# วาดวงรัศมี 32 กม. และ 64 กม. บนแผนที่ Folium (ให้สอดคล้องกับภาพเรดาร์)
if show_outer_rings_map:
    folium.Circle(
        location=[VTUQ_LAT, VTUQ_LON], radius=32000,
        color="#0096c7", weight=1.8, dash_array="6, 6", fill=False,
        tooltip="รัศมี 32 กม. (เฝ้าระวังล่วงหน้า ~30-60 นาที)"
    ).add_to(m)

    folium.Circle(
        location=[VTUQ_LAT, VTUQ_LON], radius=64000,
        color="#495057", weight=1.5, dash_array="4, 8", fill=False,
        tooltip="รัศมี 64 กม. (เฝ้าระวังล่วงหน้า ~1-2 ชั่วโมง)"
    ).add_to(m)

# ปักหมุดสถานีเรดาร์ทั้ง 5 แห่งและเส้นเชื่อมโยง
linkage_rows = []
for st_key, meta in RADAR_STATIONS_META.items():
    dist_km, bearing_from_radar = calculate_distance_and_bearing(
        meta["lat"], meta["lon"], VTUQ_LAT, VTUQ_LON
    )
    linkage_rows.append({
        "สถานีเรดาร์": f"เรดาร์{st_key}",
        "บทบาท": meta["role"],
        "พิกัดสถานี": f"{meta['lat']:.4f}° N, {meta['lon']:.4f}° E",
        "ระยะห่างถึง VTUQ (กม.)": f"{dist_km:.1f}",
        "มุมทิศเข้าสู่ VTUQ": f"{bearing_from_radar:.1f}°"
    })

    if show_radar_markers:
        is_active_st = (st_key == selected_station_key)
        folium.PolyLine(
            locations=[[meta["lat"], meta["lon"]], [VTUQ_LAT, VTUQ_LON]],
            color="#2b9348" if st_key == "พิมาย" else "#1d3557",
            weight=2.5 if is_active_st else 1.2,
            opacity=0.85 if is_active_st else 0.4,
            dash_array="4, 6",
            tooltip=f"เรดาร์{st_key} ↔ VTUQ: ระยะ {dist_km:.1f} กม."
        ).add_to(m)

        folium.Marker(
            location=[meta["lat"], meta["lon"]],
            popup=f"<b>{meta['full_name']}</b><br>ห่างจาก VTUQ: {dist_km:.1f} กม.",
            tooltip=f"{meta['full_name']} (ห่าง VTUQ {dist_km:.1f} กม.)",
            icon=folium.Icon(
                color="green" if st_key == "พิมาย" else "blue",
                icon="broadcast-tower" if st_key == "พิมาย" else "wifi",
                prefix="fa"
            )
        ).add_to(m)

if has_rain_cell:
    cell_lat, cell_lon = offset_km_to_latlon(cell_x, cell_y)
    folium.Circle(
        location=[cell_lat, cell_lon], radius=cell_r_km * 1000,
        color=cell_color, weight=2, fill=True, fill_color=cell_color, fill_opacity=0.45
    ).add_to(m)

folium.LayerControl(collapsed=True).add_to(m)

# ==============================================================================
# ส่วนที่ 6: แสดงภาพเรดาร์ (พร้อมพิกัด VTUQ + 8, 16, 32, 64 กม.) คู่กับแผนที่ Folium
# ==============================================================================
if "Live" in app_mode:
    col_radar, col_map = st.columns([1, 1])

    with col_radar:
        st.subheader(f"🖼️ ภาพเรดาร์{selected_station_key} + พิกัด VTUQ (8, 16, 32, 64 กม.)")
        if annotated_radar_bytes is not None:
            st.image(
                annotated_radar_bytes,
                caption="สัญลักษณ์ ▲ VTUQ | วงกลม: 8 กม. (แดง), 16 กม. (ส้ม), 32 กม. (ฟ้า), 64 กม. (ขาว)",
                use_container_width=True
            )
            if image_view_type == "2. ภาพ Loop" and selected_station_key == "ขอนแก่น":
                st.caption("หมายเหตุ: ขอนแก่นแบบ Loop ต้นฉบับเป็นหน้าเว็บ (.php) ภาพด้านบนแสดงเฟรมล่าสุดพร้อมวงรัศมี VTUQ")
        elif target_url.lower().endswith(".php"):
            components.iframe(target_url, height=540, scrolling=True)
        else:
            st.markdown(
                f'<img src="{target_url}" style="width:100%; border-radius:8px; border:1px solid #ccc;" />',
                unsafe_allow_html=True
            )
        st.link_button("🔗 เปิดภาพต้นฉบับจากกรมอุตุนิยมวิทยา", target_url)

    with col_map:
        st.subheader("🗺️ แผนที่ซ้อนทับเรดาร์ (ศูนย์กลาง VTUQ: 8, 16, 32, 64 กม.)")
        st_folium(m, width=None, height=540, returned_objects=[])
else:
    st.subheader("🗺️ แผนที่จำลองการเคลื่อนที่ของกลุ่มฝนรอบ VTUQ (8, 16, 32, 64 กม.)")
    st_folium(m, width=None, height=540, returned_objects=[])

st.markdown("### 📐 ตารางเชื่อมโยงพิกัดท่าอากาศยานนครราชสีมา (VTUQ) กับสถานีเรดาร์ทั้ง 5 แห่ง")
st.dataframe(linkage_rows, use_container_width=True, hide_index=True)

# ==============================================================================
# ส่วนที่ 7: ระบบอัปเดตอัตโนมัติตามรอบเวลาของสถานี (15 นาที หรือ 6 นาที)
# ==============================================================================
if "Live" in app_mode and auto_refresh:
    st.info(f"🔄 ระบบกำลังเปิดโหมดเฝ้าระวังอัตโนมัติ 24 ชั่วโมง (อัปเดตทุก {refresh_label})")
    time.sleep(refresh_seconds)
    st.rerun()
