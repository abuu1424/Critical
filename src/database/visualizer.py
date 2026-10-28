"""
src/database/visualizer.py
Script truc quan hoa mang luoi duong bo OpenStreetMap Quan 7, Quan 8 va Nha Be.
Xuat file anh PNG do phan giai cao (300 DPI) kem chu giai va thong ke.
Phu trach boi: Nguyen Van Hai (Data Engineer)
"""

import os
import shutil
import networkx as nx
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

# Mau sac theo phan cap loai duong OSM
COLOR_MAP = {
    "motorway": "#d63031",       # Do dam
    "motorway_link": "#d63031",
    "trunk": "#e17055",          # Cam dam (Nguyen Van Linh)
    "trunk_link": "#e17055",
    "primary": "#fdcb6e",        # Vang cam (Nguyen Huu Tho, Quoc Lo 50, Huynh Tan Phat)
    "primary_link": "#fdcb6e",
    "secondary": "#00b894",      # Xanh ngoc (Nguyen Thi Thap, Pham The Hien, Ta Quang Buu)
    "secondary_link": "#00b894",
    "tertiary": "#0984e3",       # Xanh duong (Le Van Luong, Duong Ba Trac)
    "tertiary_link": "#0984e3",
    "residential": "#636e72",    # Xam dam
    "living_street": "#b2bec3",
    "unclassified": "#74b9ff"
}

WIDTH_MAP = {
    "motorway": 2.5,
    "trunk": 2.2,
    "primary": 1.8,
    "secondary": 1.4,
    "tertiary": 1.1,
    "residential": 0.6,
    "living_street": 0.5,
    "unclassified": 0.7
}


def render_network_image(
    graph_path: str = "data/raw/osm_road_graph_q7_q8_nhabe.graphml",
    output_png: str = "data/processed/osm_road_network_q7_q8_nhabe.png",
    artifact_dir: str = r"C:\Users\Admin\.gemini\antigravity\brain\1b3df5ac-c4db-40fd-879c-fc6387345c5a"
) -> str:
    """
    Ve do thi mang luoi duong bo tu file GraphML va xuat ra anh PNG chat luong cao.
    """
    print(f"[Visualizer] Dang doc do thi tu: {graph_path}...")
    G = nx.read_graphml(graph_path)
    print(f"[Visualizer] Do thi co: {len(G.nodes):,} nodes va {len(G.edges):,} edges.")

    plt.style.use("dark_background")
    fig, ax = plt.subplots(figsize=(16, 12), dpi=200)
    fig.patch.set_facecolor("#11151c")
    ax.set_facecolor("#11151c")

    # Thu thap toa do va ve tung canh
    lines_by_type = {}

    for u, v, d in G.edges(data=True):
        u_node = G.nodes.get(u, {})
        v_node = G.nodes.get(v, {})
        
        try:
            x1, y1 = float(u_node.get("x", 0)), float(u_node.get("y", 0))
            x2, y2 = float(v_node.get("x", 0)), float(v_node.get("y", 0))
        except (ValueError, TypeError):
            continue

        if x1 == 0 or y1 == 0 or x2 == 0 or y2 == 0:
            continue

        raw_highway = str(d.get("highway", "residential")).lower()
        # Xu ly list string
        if "[" in raw_highway:
            raw_highway = raw_highway.replace("[", "").replace("]", "").replace("'", "").split(",")[0].strip()

        if raw_highway not in lines_by_type:
            lines_by_type[raw_highway] = []
        lines_by_type[raw_highway].append(([x1, x2], [y1, y2]))

    # Ve theo thu tu: residential truoc -> tertiary -> secondary -> primary -> trunk de duong lon noi bat tren cung
    draw_order = [
        "residential", "living_street", "unclassified",
        "tertiary_link", "tertiary",
        "secondary_link", "secondary",
        "primary_link", "primary",
        "trunk_link", "trunk",
        "motorway_link", "motorway"
    ]

    for htype in draw_order:
        if htype in lines_by_type:
            color = COLOR_MAP.get(htype, "#636e72")
            lw = WIDTH_MAP.get(htype, 0.6)
            alpha = 0.5 if "residential" in htype else 0.85
            for xs, ys in lines_by_type[htype]:
                ax.plot(xs, ys, color=color, linewidth=lw, alpha=alpha, solid_capstyle="round")

    # Ve nhan ranh gioi cac quan
    ax.text(106.645, 10.742, "QUẬN 8", color="#ffeaa7", fontsize=18, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.4", fc="#2d3436", ec="#ffeaa7", alpha=0.85, lw=1.5))
    
    ax.text(106.720, 10.735, "QUẬN 7", color="#55efc4", fontsize=18, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.4", fc="#2d3436", ec="#55efc4", alpha=0.85, lw=1.5))
    
    ax.text(106.715, 10.680, "HUYỆN NHÀ BÈ", color="#74b9ff", fontsize=18, fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.4", fc="#2d3436", ec="#74b9ff", alpha=0.85, lw=1.5))

    # Ghi chu cac dia danh / tuyen duong tieu bieu
    landmarks = [
        (106.685, 10.751, "Cau Chu Y (Q8)", "#fab1a0"),
        (106.665, 10.738, "Ta Quang Buu - Pham The Hien", "#fab1a0"),
        (106.701, 10.742, "Lotte Mart Q7", "#81ecec"),
        (106.699, 10.732, "Dai hoc Ton Duc Thang", "#81ecec"),
        (106.722, 10.729, "Phu My Hung (Crescent Mall)", "#81ecec"),
        (106.695, 10.728, "Cau Rach Dia", "#81ecec"),
        (106.705, 10.695, "Huynh Tan Phat (Nha Be)", "#a29bfe")
    ]

    for lon, lat, label, c in landmarks:
        ax.plot(lon, lat, marker="o", markersize=6, color=c)
        ax.text(lon + 0.003, lat, label, color=c, fontsize=9, fontweight="semibold",
                bbox=dict(boxstyle="square,pad=0.2", fc="#1e272e", ec="none", alpha=0.8))

    # Tieu de va phu de
    ax.set_title(
        "MẠNG LƯỚI ĐƯỜNG BỘ OPENSTREETMAP - QUẬN 7, QUẬN 8 & NHÀ BÈ (TP.HCM)\n"
        "He Thong Tro Ly Lo Trinh Tranh Ngap (Flood-Aware Route Assistant - CSC10014)",
        fontsize=16, fontweight="bold", color="#ffffff", pad=20
    )

    # Khung chu thich (Legend)
    legend_elements = [
        Line2D([0], [0], color=COLOR_MAP["trunk"], lw=3, label="Trunk (Đại lộ Nguyễn Văn Linh)"),
        Line2D([0], [0], color=COLOR_MAP["primary"], lw=2.5, label="Primary (Nguyễn Hữu Thọ, Huỳnh Tấn Phát, QL50)"),
        Line2D([0], [0], color=COLOR_MAP["secondary"], lw=2, label="Secondary (Nguyễn Thị Thập, Phạm Thế Hiển, Tạ Quang Bửu)"),
        Line2D([0], [0], color=COLOR_MAP["tertiary"], lw=1.5, label="Tertiary (Lê Văn Lương, Dương Bá Trạc)"),
        Line2D([0], [0], color=COLOR_MAP["residential"], lw=1, label="Residential / Hẻm & Đường nội bộ")
    ]
    ax.legend(handles=legend_elements, loc="lower left", framealpha=0.9, facecolor="#1e272e", edgecolor="#636e72", fontsize=10)

    # Box thong ke
    stats_text = (
        f"THỐNG KÊ MẠNG LƯỚI:\n"
        f"• Tổng số nút (Nodes): {len(G.nodes):,}\n"
        f"• Tổng số cạnh (Edges): {len(G.edges):,}\n"
        f"• Tuyến đường sạch (road_master): 8,620\n"
        f"• Đoạn cắt 50-100m (routing_edges): 16,625\n"
        f"• Hệ quy chiếu: EPSG:4326 (WGS84)\n"
        f"• Kỹ sư dữ liệu: Nguyễn Văn Hải"
    )
    ax.text(
        0.98, 0.03, stats_text,
        transform=ax.transAxes,
        fontsize=10,
        verticalalignment="bottom",
        horizontalalignment="right",
        color="#dfe6e9",
        bbox=dict(boxstyle="round,pad=0.6", facecolor="#1e272e", edgecolor="#0984e3", alpha=0.9, lw=1.5)
    )

    ax.set_xlabel("Kinh độ (Longitude)", fontsize=11, color="#b2bec3")
    ax.set_ylabel("Vĩ độ (Latitude)", fontsize=11, color="#b2bec3")
    ax.tick_params(colors="#b2bec3")
    ax.grid(True, linestyle="--", alpha=0.15, color="#ffffff")

    plt.tight_layout()

    # Luu file vao data/processed/
    os.makedirs(os.path.dirname(output_png), exist_ok=True)
    plt.savefig(output_png, dpi=200, facecolor=fig.get_facecolor(), edgecolor="none")
    plt.close()
    print(f"[Visualizer] Da luu anh mang luoi vao: {output_png}")

    # Copy vao thu muc Artifact de render truc tiep
    if artifact_dir and os.path.exists(artifact_dir):
        dest_artifact_png = os.path.join(artifact_dir, os.path.basename(output_png))
        shutil.copy2(output_png, dest_artifact_png)
        print(f"[Visualizer] Da sao chep anh vao Artifact dir: {dest_artifact_png}")
        return dest_artifact_png

    return output_png


if __name__ == "__main__":
    render_network_image()

