"""
src/api_or_ui/liquid_glass_theme.py
Hệ thống Giao diện Apple OS Liquid Glass (visionOS / iOS 26 / macOS Tahoe Design System).
Bao gồm:
- CSS Glassmorphism đa tầng (blur 28px, saturate 190%, specular rim highlight, spring animation).
- Hero Header kính nổi kèm trạng thái hệ thống.
- Khung Chat iMessage / Apple Intelligence đa lượt.
- Thanh tiến trình Pipeline 7 Bước (7-Step Glass Stepper).
- Thẻ KPI & So sánh Lộ trình phong cách Apple Weather Widget.
"""

import html
from typing import List, Optional
import streamlit as st

from src.api_or_ui.chat_assistant import ChatMessage
from src.api_or_ui.pipeline_orchestrator import PipelineExecutionTrace
from src.schemas.pipeline_schemas import ComputationResult, RouteBranch, VehicleType


def inject_liquid_glass_css() -> None:
    """Nhúng toàn bộ hệ thống CSS Apple OS Liquid Glass & Spring Animations vào trang Streamlit."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap');

        :root {
            --glass-bg: rgba(255, 255, 255, 0.065);
            --glass-bg-hover: rgba(255, 255, 255, 0.105);
            --glass-bg-strong: rgba(15, 23, 42, 0.62);
            --glass-border: rgba(255, 255, 255, 0.18);
            --glass-border-bright: rgba(255, 255, 255, 0.36);
            --glass-shadow: 0 20px 45px -12px rgba(2, 6, 23, 0.65),
                            inset 0 1px 1px 0 rgba(255, 255, 255, 0.38),
                            inset 0 -1px 1px 0 rgba(255, 255, 255, 0.06);
            --apple-spring: cubic-bezier(0.16, 1, 0.3, 1);
            --accent-blue: #38bdf8;
            --accent-emerald: #34d399;
            --accent-rose: #fb7185;
            --accent-amber: #fbbf24;
            --text-primary: #f8fafc;
            --text-secondary: #cbd5e1;
            --text-muted: #94a3b8;
        }

        /* 1. Nền tổng thể Apple Deep Ocean Aurora Mesh */
        .stApp {
            background:
                radial-gradient(circle at 12% 14%, rgba(56, 189, 248, 0.22) 0%, transparent 42%),
                radial-gradient(circle at 86% 18%, rgba(16, 185, 129, 0.18) 0%, transparent 45%),
                radial-gradient(circle at 52% 85%, rgba(99, 102, 241, 0.18) 0%, transparent 50%),
                linear-gradient(145deg, #040914 0%, #0a1428 48%, #07192b 100%) !important;
            background-attachment: fixed !important;
            color: var(--text-primary) !important;
            font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Inter', sans-serif !important;
        }

        .block-container {
            padding-top: 1.4rem !important;
            padding-bottom: 2.5rem !important;
            max-width: 1460px !important;
        }

        header[data-testid="stHeader"] {
            background: rgba(4, 9, 20, 0.45) !important;
            backdrop-filter: blur(18px) saturate(180%) !important;
            -webkit-backdrop-filter: blur(18px) saturate(180%) !important;
            border-bottom: 1px solid rgba(255, 255, 255, 0.08);
        }

        /* 2. Keyframe Animations chuẩn Apple Spring */
        @keyframes glassFadeInUp {
            0% {
                opacity: 0;
                transform: translateY(18px) scale(0.985);
            }
            100% {
                opacity: 1;
                transform: translateY(0) scale(1);
            }
        }

        @keyframes pulseGlow {
            0%, 100% {
                box-shadow: 0 0 0 0 rgba(52, 211, 153, 0.45);
            }
            50% {
                box-shadow: 0 0 0 7px rgba(52, 211, 153, 0);
            }
        }

        @keyframes shimmerSweep {
            0% { transform: translateX(-120%) skewX(-18deg); }
            100% { transform: translateX(220%) skewX(-18deg); }
        }

        /* 3. Lớp Kính Lỏng Chủ Đạo (Liquid Glass Surface) */
        .liquid-glass-card {
            position: relative;
            overflow: hidden;
            background: linear-gradient(135deg, rgba(255, 255, 255, 0.095) 0%, rgba(255, 255, 255, 0.035) 100%);
            backdrop-filter: blur(28px) saturate(190%);
            -webkit-backdrop-filter: blur(28px) saturate(190%);
            border-radius: 24px;
            border: 1px solid var(--glass-border);
            box-shadow: var(--glass-shadow);
            padding: 1.25rem 1.45rem;
            margin-bottom: 1rem;
            animation: glassFadeInUp 0.55s var(--apple-spring) both;
            transition: transform 0.35s var(--apple-spring),
                        border-color 0.35s var(--apple-spring),
                        background 0.35s var(--apple-spring),
                        box-shadow 0.35s var(--apple-spring);
        }

        .liquid-glass-card::before {
            content: "";
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 1px;
            background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.65), transparent);
            pointer-events: none;
        }

        .liquid-glass-card:hover {
            transform: translateY(-3px) scale(1.004);
            border-color: var(--glass-border-bright);
            background: linear-gradient(135deg, rgba(255, 255, 255, 0.125) 0%, rgba(255, 255, 255, 0.05) 100%);
            box-shadow: 0 26px 55px -12px rgba(2, 6, 23, 0.8),
                        inset 0 1px 1.5px 0 rgba(255, 255, 255, 0.52);
        }

        /* 4. Hero Header Kính Nổi */
        .hero-glass-banner {
            position: relative;
            overflow: hidden;
            background: linear-gradient(125deg, rgba(56, 189, 248, 0.15) 0%, rgba(16, 185, 129, 0.11) 55%, rgba(99, 102, 241, 0.14) 100%);
            backdrop-filter: blur(32px) saturate(200%);
            -webkit-backdrop-filter: blur(32px) saturate(200%);
            border-radius: 28px;
            border: 1px solid rgba(255, 255, 255, 0.24);
            box-shadow: var(--glass-shadow);
            padding: 1.4rem 1.8rem;
            margin-bottom: 1.25rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 1rem;
            animation: glassFadeInUp 0.5s var(--apple-spring) both;
        }

        .hero-title-group h1 {
            margin: 0 !important;
            padding: 0 !important;
            font-size: 1.82rem !important;
            font-weight: 800 !important;
            letter-spacing: -0.025em;
            background: linear-gradient(95deg, #ffffff 0%, #bae6fd 52%, #6ee7b7 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }

        .hero-subtitle {
            margin-top: 0.32rem;
            font-size: 0.92rem;
            color: var(--text-secondary);
            font-weight: 400;
        }

        .status-pills-row {
            display: flex;
            flex-wrap: wrap;
            gap: 0.55rem;
            align-items: center;
        }

        .glass-status-pill {
            display: inline-flex;
            align-items: center;
            gap: 0.42rem;
            padding: 0.38rem 0.85rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            color: #f1f5f9;
            background: rgba(255, 255, 255, 0.09);
            border: 1px solid rgba(255, 255, 255, 0.22);
            box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.35);
            backdrop-filter: blur(16px);
        }

        .live-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #34d399;
            display: inline-block;
            animation: pulseGlow 2s infinite;
        }

        /* 5. Thanh Tiến Trình Pipeline 7 Bước (Glass Stepper) */
        .stepper-container {
            display: grid;
            grid-template-columns: repeat(7, minmax(0, 1fr));
            gap: 0.45rem;
            margin: 0.65rem 0 1.05rem 0;
        }

        .step-pill {
            background: rgba(255, 255, 255, 0.055);
            border: 1px solid rgba(255, 255, 255, 0.14);
            border-radius: 16px;
            padding: 0.52rem 0.45rem;
            text-align: center;
            transition: all 0.3s var(--apple-spring);
        }

        .step-pill.active-step {
            background: linear-gradient(145deg, rgba(56, 189, 248, 0.22), rgba(16, 185, 129, 0.18));
            border-color: rgba(56, 189, 248, 0.55);
            box-shadow: 0 8px 20px -6px rgba(56, 189, 248, 0.35),
                        inset 0 1px 0 rgba(255, 255, 255, 0.45);
        }

        .step-num {
            font-size: 0.68rem;
            font-weight: 700;
            text-transform: uppercase;
            color: #7dd3fc;
            letter-spacing: 0.04em;
        }

        .step-name {
            font-size: 0.76rem;
            font-weight: 700;
            color: #f8fafc;
            margin-top: 2px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }

        .step-time {
            font-size: 0.68rem;
            color: #94a3b8;
            margin-top: 2px;
        }

        /* 6. Khung Chat Apple iMessage / Apple Intelligence Liquid Glass */
        .chat-viewport {
            max-height: 410px;
            overflow-y: auto;
            padding: 0.85rem 0.95rem;
            border-radius: 22px;
            background: rgba(7, 13, 28, 0.48);
            border: 1px solid rgba(255, 255, 255, 0.14);
            box-shadow: inset 0 2px 12px rgba(0, 0, 0, 0.35);
            margin-bottom: 0.75rem;
            scroll-behavior: smooth;
        }

        .chat-row {
            display: flex;
            margin-bottom: 0.82rem;
            animation: glassFadeInUp 0.4s var(--apple-spring) both;
        }

        .chat-row.user {
            justify-content: flex-end;
        }

        .chat-row.assistant {
            justify-content: flex-start;
        }

        .chat-bubble {
            max-width: 86%;
            padding: 0.82rem 1.08rem;
            border-radius: 20px;
            font-size: 0.92rem;
            line-height: 1.52;
            position: relative;
            backdrop-filter: blur(22px) saturate(180%);
            -webkit-backdrop-filter: blur(22px) saturate(180%);
        }

        .chat-bubble.user {
            background: linear-gradient(135deg, rgba(14, 165, 233, 0.85) 0%, rgba(37, 99, 235, 0.85) 100%);
            color: #ffffff;
            border: 1px solid rgba(186, 230, 253, 0.45);
            border-bottom-right-radius: 6px;
            box-shadow: 0 10px 24px -6px rgba(14, 165, 233, 0.45),
                        inset 0 1px 1px rgba(255, 255, 255, 0.45);
        }

        .chat-bubble.assistant {
            background: linear-gradient(135deg, rgba(255, 255, 255, 0.11) 0%, rgba(255, 255, 255, 0.05) 100%);
            color: #f1f5f9;
            border: 1px solid rgba(255, 255, 255, 0.22);
            border-bottom-left-radius: 6px;
            box-shadow: 0 10px 25px -8px rgba(0, 0, 0, 0.5),
                        inset 0 1px 1px rgba(255, 255, 255, 0.32);
        }

        .chat-meta {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.5rem;
            margin-bottom: 0.35rem;
            font-size: 0.73rem;
            font-weight: 600;
            color: #93c5fd;
        }

        .chat-route-pill {
            margin-top: 0.55rem;
            padding: 0.38rem 0.72rem;
            border-radius: 12px;
            background: rgba(16, 185, 129, 0.16);
            border: 1px solid rgba(52, 211, 153, 0.38);
            font-size: 0.79rem;
            font-weight: 600;
            color: #a7f3d0;
        }

        /* 7. Thẻ KPI & Thẻ So sánh Lộ trình kiểu Apple Weather */
        .kpi-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 0.85rem;
            margin-bottom: 0.95rem;
        }

        .kpi-glass-box {
            background: linear-gradient(145deg, rgba(255, 255, 255, 0.095), rgba(255, 255, 255, 0.035));
            backdrop-filter: blur(26px) saturate(190%);
            border: 1px solid rgba(255, 255, 255, 0.20);
            border-radius: 22px;
            padding: 1.0rem 1.15rem;
            box-shadow: var(--glass-shadow);
            transition: transform 0.3s var(--apple-spring), border-color 0.3s ease;
        }

        .kpi-glass-box:hover {
            transform: translateY(-4px);
            border-color: rgba(255, 255, 255, 0.42);
        }

        .kpi-label {
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: var(--text-secondary);
        }

        .kpi-value {
            font-size: 1.75rem;
            font-weight: 800;
            color: #ffffff;
            margin: 0.2rem 0;
            letter-spacing: -0.02em;
        }

        .kpi-sub {
            font-size: 0.8rem;
            font-weight: 600;
        }

        .route-compare-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.9rem;
            margin-bottom: 1.05rem;
        }

        .route-card-danger {
            background: linear-gradient(135deg, rgba(239, 68, 68, 0.16) 0%, rgba(15, 23, 42, 0.55) 100%);
            border: 1px solid rgba(248, 113, 113, 0.38);
            border-radius: 22px;
            padding: 1.0rem 1.2rem;
            backdrop-filter: blur(24px);
            box-shadow: inset 0 1px 1px rgba(255, 255, 255, 0.25);
        }

        .route-card-safe {
            background: linear-gradient(135deg, rgba(16, 185, 129, 0.18) 0%, rgba(15, 23, 42, 0.55) 100%);
            border: 1px solid rgba(52, 211, 153, 0.45);
            border-radius: 22px;
            padding: 1.0rem 1.2rem;
            backdrop-filter: blur(24px);
            box-shadow: inset 0 1px 1px rgba(255, 255, 255, 0.30);
        }

        /* 8. Tùy biến Nút bấm, Input & Tabs của Streamlit theo phong cách Kính Lỏng */
        .stButton > button {
            border-radius: 16px !important;
            border: 1px solid rgba(255, 255, 255, 0.24) !important;
            background: linear-gradient(135deg, rgba(255, 255, 255, 0.11) 0%, rgba(255, 255, 255, 0.04) 100%) !important;
            color: #f8fafc !important;
            font-weight: 600 !important;
            font-size: 0.84rem !important;
            backdrop-filter: blur(18px) !important;
            box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.32), 0 6px 16px -4px rgba(0, 0, 0, 0.35) !important;
            transition: all 0.28s var(--apple-spring) !important;
        }

        .stButton > button:hover {
            transform: translateY(-2px) scale(1.015) !important;
            border-color: rgba(56, 189, 248, 0.65) !important;
            background: linear-gradient(135deg, rgba(56, 189, 248, 0.25) 0%, rgba(16, 185, 129, 0.18) 100%) !important;
            box-shadow: 0 12px 24px -6px rgba(56, 189, 248, 0.35),
                        inset 0 1px 1px rgba(255, 255, 255, 0.5) !important;
        }

        .stButton > button[kind="primary"] {
            background: linear-gradient(135deg, #0ea5e9 0%, #10b981 100%) !important;
            border: 1px solid rgba(186, 230, 253, 0.55) !important;
            color: #ffffff !important;
            font-weight: 700 !important;
        }

        div[data-testid="stChatInput"] {
            background: rgba(15, 23, 42, 0.68) !important;
            border: 1px solid rgba(255, 255, 255, 0.25) !important;
            border-radius: 20px !important;
            backdrop-filter: blur(24px) saturate(190%) !important;
            box-shadow: var(--glass-shadow) !important;
        }

        div[data-baseweb="select"] > div,
        div[data-baseweb="input"] > div,
        textarea {
            background-color: rgba(15, 23, 42, 0.58) !important;
            border: 1px solid rgba(255, 255, 255, 0.20) !important;
            border-radius: 14px !important;
            color: #f8fafc !important;
            backdrop-filter: blur(18px) !important;
        }

        button[data-baseweb="tab"] {
            border-radius: 14px !important;
            padding: 0.45rem 1.0rem !important;
            margin-right: 0.4rem !important;
            font-weight: 600 !important;
            color: #cbd5e1 !important;
            background: rgba(255, 255, 255, 0.05) !important;
            border: 1px solid rgba(255, 255, 255, 0.12) !important;
            transition: all 0.25s var(--apple-spring) !important;
        }

        button[data-baseweb="tab"][aria-selected="true"] {
            background: linear-gradient(135deg, rgba(56, 189, 248, 0.28), rgba(16, 185, 129, 0.22)) !important;
            color: #ffffff !important;
            border-color: rgba(56, 189, 248, 0.6) !important;
            box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.4) !important;
        }

        iframe {
            border-radius: 20px !important;
            border: 1px solid rgba(255, 255, 255, 0.20) !important;
            box-shadow: 0 14px 32px -10px rgba(0, 0, 0, 0.55) !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_hero_header() -> None:
    """Hiển thị thanh tiêu đề kính nổi (Floating Liquid Glass Hero Banner)."""
    st.markdown(
        """
        <div class="hero-glass-banner">
            <div class="hero-title-group">
                <h1>🌊 Flood-Aware Route Assistant</h1>
                <div class="hero-subtitle">
                    Trợ Lý AI Tìm Đường Tránh Ngập 3D &bull; CSC10014 Tư Duy Tính Toán &bull; Khu vực Quận 7, Quận 8 &amp; Nhà Bè
                </div>
            </div>
            <div class="status-pills-row">
                <span class="glass-status-pill"><span class="live-dot"></span> Gemini 3.8 Flash Live</span>
                <span class="glass-status-pill">🗄️ SQLite 1-N: 8,620 Tuyến đường</span>
                <span class="glass-status-pill">📐 16,625 Đoạn cắt 50–100m</span>
                <span class="glass-status-pill">🌊 Trạm Phú An: Bán nhật triều</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_pipeline_stepper(trace: Optional[PipelineExecutionTrace]) -> None:
    """Hiển thị Thanh Tiến Trình Pipeline 7 Bước (7-Step Glass Pill Stepper)."""
    t = trace.final_response.execution_time_ms if trace else {}
    has_trace = trace is not None
    has_compute = bool(trace and trace.computation is not None)

    steps = [
        ("Bước 1", "REQUEST", f"{t.get('1_request_ms', 0):.1f}ms" if has_trace else "Sẵn sàng", has_trace),
        ("Bước 2", "UNDERSTAND", f"{t.get('2_understand_ms', 0):.0f}ms" if has_trace else "Gemini AI", has_trace),
        ("Bước 3", "ROUTE", trace.decision.branch.value.upper() if has_trace else "5 Nhánh", has_trace),
        ("Bước 4", "COMPUTE", f"{t.get('4_5_compute_reason_ms', 0):.1f}ms" if has_compute else "Dijkstra", has_compute),
        ("Bước 5", "REASON", f"-{trace.computation.risk_reduction_percent:.0f}% rủi ro" if has_compute else "Đánh đổi", has_compute),
        ("Bước 6", "VERIFY", "An toàn" if (trace and trace.verification and trace.verification.is_valid) else ("Cảnh báo" if has_compute else "Kiểm chứng"), has_compute),
        ("Bước 7", "RESPOND", f"{t.get('7_respond_ms', 0):.0f}ms" if has_trace else "Trả lời", has_trace),
    ]

    pills_html = []
    for num_label, name_label, sub_label, is_active in steps:
        cls = "step-pill active-step" if is_active else "step-pill"
        pills_html.append(
            f'<div class="{cls}">'
            f'<div class="step-num">{num_label}</div>'
            f'<div class="step-name">{name_label}</div>'
            f'<div class="step-time">{sub_label}</div>'
            f"</div>"
        )

    st.markdown(
        f'<div class="stepper-container">{"".join(pills_html)}</div>',
        unsafe_allow_html=True,
    )


def render_chat_history(messages: List[ChatMessage]) -> None:
    """Hiển thị danh sách tin nhắn hội thoại trong khung kính lỏng Apple iMessage / Apple Intelligence."""
    bubbles_html = []
    for msg in messages:
        safe_text = html.escape(msg.content).replace("\n", "<br>")
        # Cho phép in đậm kiểu markdown **text**
        while "**" in safe_text:
            safe_text = safe_text.replace("**", "<b>", 1).replace("**", "</b>", 1)

        if msg.role == "user":
            bubbles_html.append(
                f'<div class="chat-row user">'
                f'<div class="chat-bubble user">'
                f'<div class="chat-meta" style="color: rgba(255,255,255,0.82);">'
                f'<span>👤 Bạn</span><span>{msg.timestamp}</span>'
                f"</div>"
                f"<div>{safe_text}</div>"
                f"</div>"
                f"</div>"
            )
        else:
            badge_html = html.escape(msg.badge or "🌊 Flood-Aware Assistant")
            summary_html = (
                f'<div class="chat-route-pill">{html.escape(msg.route_summary)}</div>'
                if msg.route_summary
                else ""
            )
            bubbles_html.append(
                f'<div class="chat-row assistant">'
                f'<div class="chat-bubble assistant">'
                f'<div class="chat-meta">'
                f'<span>🤖 {badge_html}</span><span>{msg.timestamp}</span>'
                f"</div>"
                f"<div>{safe_text}</div>"
                f"{summary_html}"
                f"</div>"
                f"</div>"
            )

    st.markdown(
        f'<div class="chat-viewport">{"".join(bubbles_html)}</div>',
        unsafe_allow_html=True,
    )


def render_glass_kpi_and_comparison(
    computation: ComputationResult,
    active_vehicle: VehicleType,
) -> None:
    """Hiển thị 3 Thẻ KPI Kính Lỏng và 2 Thẻ So sánh Lộ trình phong cách Apple Weather Widget."""
    c = computation
    short_len = c.shortest_path.total_length_m
    safe_len = c.flood_aware_path.total_length_m
    short_risk = c.shortest_path.average_risk_score * 100.0
    safe_risk = c.flood_aware_path.average_risk_score * 100.0
    overhead_min = max(1.0, round(c.distance_overhead_m / 350.0, 1))
    clearance_cm = active_vehicle.safe_clearance_m * 100.0
    max_sink_cm = c.shortest_path.max_sink_depth_m * 100.0

    st.markdown(
        f"""
        <div class="kpi-grid">
            <div class="kpi-glass-box">
                <div class="kpi-label">🔴 Tuyến Ngắn Nhất (P_short)</div>
                <div class="kpi-value">{short_len:.0f} m</div>
                <div class="kpi-sub" style="color: #fda4af;">⚠️ Rủi ro ngập TB: {short_risk:.0f}% (Trũng {max_sink_cm:.0f}cm)</div>
            </div>
            <div class="kpi-glass-box">
                <div class="kpi-label">🟢 Tuyến Tránh Ngập (P_safe)</div>
                <div class="kpi-value">{safe_len:.0f} m</div>
                <div class="kpi-sub" style="color: #93c5fd;">↗️ Đi vòng +{c.distance_overhead_m:.0f}m (+{c.distance_overhead_percent:.1f}%)</div>
            </div>
            <div class="kpi-glass-box">
                <div class="kpi-label">🛡️ Hiệu Quả Giảm Rủi Ro</div>
                <div class="kpi-value" style="color: #34d399;">-{c.risk_reduction_percent:.1f}%</div>
                <div class="kpi-sub" style="color: #6ee7b7;">✅ Rủi ro chỉ còn {safe_risk:.0f}% (An toàn gầm xe {clearance_cm:.0f}cm)</div>
            </div>
        </div>

        <div class="route-compare-grid">
            <div class="route-card-danger">
                <div style="font-weight: 700; font-size: 0.96rem; color: #fecdd3; margin-bottom: 0.35rem;">
                    🔴 Tuyến ngắn nhất ({short_len:.0f}m) — Không khuyến nghị khi mưa lớn
                </div>
                <div style="font-size: 0.85rem; color: #e2e8f0; line-height: 1.48;">
                    &bull; <b>Điểm rốn ngập:</b> Đi qua vùng lòng chảo trũng sâu ~<b>{max_sink_cm:.0f}cm</b>.<br>
                    &bull; <b>Đánh giá phương tiện:</b> Vượt ngưỡng chịu ngập an toàn (<b>{clearance_cm:.0f}cm</b>), nguy cơ ngập ống xả / thủy kích rất cao.
                </div>
            </div>
            <div class="route-card-safe">
                <div style="font-weight: 700; font-size: 0.96rem; color: #a7f3d0; margin-bottom: 0.35rem;">
                    🟢 Tuyến tránh ngập ({safe_len:.0f}m) — Khuyên chọn ⭐
                </div>
                <div style="font-size: 0.85rem; color: #e2e8f0; line-height: 1.48;">
                    &bull; <b>Chi phí đánh đổi:</b> Đi xa hơn <b>+{c.distance_overhead_m:.0f}m</b> (chỉ mất thêm ~<b>{overhead_min:.0f} phút</b> di chuyển).<br>
                    &bull; <b>An toàn phương tiện:</b> Giảm <b>{c.risk_reduction_percent:.1f}% rủi ro</b>, giữ xe trên các đại lộ cốt nền cao ráo.
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

