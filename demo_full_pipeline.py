"""
demo_full_pipeline.py
Kich ban chay thu toan dien Pipeline voi du lieu OpenStreetMap thuc te va Gemini AI!
"""

import os
import json
import folium
import google.generativeai as genai

from src.deterministic.spatial_utils import SpatialService
from src.deterministic.pathfinder import FloodAwarePathfinder
from src.schemas.pipeline_schemas import RainLevel

# 1. Khoi tao API Key
env_path = ".env"
api_key = None
if os.path.exists(env_path):
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("GEMINI_API_KEY="):
                api_key = line.split("=", 1)[1].strip()

if api_key:
    genai.configure(api_key=api_key)

print("=" * 65)
print("FLOOD-AWARE ROUTE ASSISTANT - DEMO TOAN DIEN PIPELINE")
print("=" * 65)

# BƯỚC 1: REQUEST
cau_hoi = "Mưa to quá, từ Lotte Mart Q7 về ĐH Tôn Đức Thắng đi đường nào đỡ ngập?"
print(f"\n[BƯỚC 1: REQUEST] Nguoi dung hoi: '{cau_hoi}'")

# BƯỚC 2: UNDERSTAND (Goi Gemini 3.8 Flash)
print("\n[BƯỚC 2: UNDERSTAND] AI Gemini 3.8 Flash dang boc tach thuc the...")
model = genai.GenerativeModel("gemini-3.8-flash", generation_config={"response_mime_type": "application/json"})
prompt = f"""
Trich xuat thong tin tu: '{cau_hoi}'
Tra ve JSON:
- origin: diem di
- destination: diem den
- rain_level: 'none', 'light', 'medium', hoac 'heavy'
"""
res = model.generate_content(prompt)
intent = json.loads(res.text)
print(f" -> Diem xuat phat: {intent.get('origin')}")
print(f" -> Diem den:       {intent.get('destination')}")
print(f" -> Muc do mua:     {intent.get('rain_level')}")

# BƯỚC 3: ROUTE & GEOCODING
origin_coords = SpatialService.geocode(intent.get("origin"))
dest_coords = SpatialService.geocode(intent.get("destination"))
print(f"\n[BƯỚC 3: ROUTE] Dinh vi toa do GPS tren OpenStreetMap:")
print(f" -> {intent.get('origin')}: {origin_coords}")
print(f" -> {intent.get('destination')}: {dest_coords}")

# BƯỚC 4: RETRIEVE / COMPUTE (Dijkstra tren OpenStreetMap)
print("\n[BƯỚC 4: COMPUTE] Chay thuat toan Dijkstra tren Do thi duong bo Quan 7...")
pathfinder = FloodAwarePathfinder("data/processed/road_graph_q7.graphml")
result = pathfinder.compute_routes(origin_coords, dest_coords, rain_level=RainLevel.HEAVY)

print(f" -> Tuyen ngan nhat: {result.shortest_path.total_length_m}m (Rui ro ngap: {result.shortest_path.average_risk_score*100:.0f}%)")
print(f" -> Tuyen tranh ngap: {result.flood_aware_path.total_length_m}m (Rui ro ngap: {result.flood_aware_path.average_risk_score*100:.0f}%)")
print(f" -> Giam rui ro: -{result.risk_reduction_percent}% | Duong xa hon: +{result.distance_overhead_m}m")

# BƯỚC 7: RESPOND (Gemini dien dat ket qua tinh toan da kiem chung)
print("\n[BƯỚC 7: RESPOND] AI Gemini dien dat ket qua tinh toan thanh tieng Viet de hieu:")
explain_prompt = f"""
Ban la tro ly giao thong. Hay giai thich ngan gon (khoang 2-3 cau) cho nguoi dung dua tren cac con so xac thuc sau:
- Tuyen ngan nhat: {result.shortest_path.total_length_m}m nhung co rui ro ngap {result.shortest_path.average_risk_score*100:.0f}% qua doan Nguyen Huu Tho.
- Tuyen khuyen nghi tranh ngap: {result.flood_aware_path.total_length_m}m qua Nguyen Thi Thap va Le Van Luong (xa hon {result.distance_overhead_m}m nhung rui ro ngap chi co {result.flood_aware_path.average_risk_score*100:.0f}%, giam {result.risk_reduction_percent}% rui ro).
Luu y: Nhac nho can than vi duong co the tron truot.
"""
explain_model = genai.GenerativeModel("gemini-3.8-flash")
ai_answer = explain_model.generate_content(explain_prompt).text.strip()
print(f"\n{ai_answer}\n")

# BƯỚC 8: XUAT BAN DO FOLIUM
m = folium.Map(location=[10.738, 106.702], zoom_start=14, tiles="https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}", attr="Google Maps")
folium.PolyLine(locations=result.shortest_path.coordinates, color="#e74c3c", weight=6, opacity=0.8, dash_array="8, 8", tooltip="Tuyen ngan nhat (Rui ro cao)").add_to(m)
folium.PolyLine(locations=result.flood_aware_path.coordinates, color="#27ae60", weight=7, opacity=0.9, tooltip="Tuyen tranh ngap (An toan)").add_to(m)
folium.Marker(location=origin_coords, popup=f"<b>Xuat phat: {intent.get('origin')}</b>", icon=folium.Icon(color="blue", icon="play")).add_to(m)
folium.Marker(location=dest_coords, popup=f"<b>Dich den: {intent.get('destination')}</b>", icon=folium.Icon(color="green", icon="flag")).add_to(m)

out_map = "data/processed/route_comparison.html"
m.save(out_map)
print(f"-> Da luu ban do so sanh truc quan vao: {out_map}")
print("=" * 65)
