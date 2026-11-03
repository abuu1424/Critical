"""
src/api_or_ui/liquid_glass_theme.py
Hệ thống Giao diện Modern GIS SaaS / Smart City Platform cho FloodAware.
Tuân thủ thiết kế tối giản, sáng sủa, tập trung vào Bản đồ & Trải nghiệm Tìm đường tránh ngập:
- Bảng màu chuẩn: Primary Teal (#0F766E), Hover (#115E59), Heading (#102A43), Body (#486581),
  Background (#F3F6FA), Surface (#FFFFFF), Border (#E2E8F0), Safe (#10B981), Danger (#EF4444).
- Đảm bảo độ tương phản chữ sắc nét (#102A43) trên mọi chế độ Sáng/Tối của trình duyệt.
"""

import html
from typing import List, Optional
import streamlit as st

from src.api_or_ui.chat_assistant import ChatMessage
from src.api_or_ui.pipeline_orchestrator import PipelineExecutionTrace
from src.schemas.pipeline_schemas import ComputationResult, RainLevel, VehicleType


def inject_liquid_glass_css() -> None:
    """Nhúng hệ thống CSS Modern GIS SaaS / Smart City (Light Theme, chống chữ trắng trên nền sáng)."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&family=Inter:wght@400;500;600;700&family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,100..700,0..1,-50..200&display=swap');

        :root {
            --primary: #0F766E;
            --primary-hover: #115E59;
            --primary-light: #F0FDFA;
            --heading: #102A43;
            --body-text: #486581;
            --muted-text: #627D98;
            --bg-main: #F3F6FA;
            --surface: #FFFFFF;
            --border-color: #E2E8F0;
            --safe: #10B981;
            --safe-bg: #ECFDF5;
            --safe-border: #A7F3D0;
            --danger: #EF4444;
            --danger-bg: #FEF2F2;
            --danger-border: #FECACA;
            --warning: #F59E0B;
            --info: #3B82F6;
            --radius-card: 12px;
            --radius-input: 10px;
            --shadow-card: 0 1px 3px rgba(16, 42, 67, 0.06), 0 1px 2px rgba(16, 42, 67, 0.04);
            --font-sans: 'Be Vietnam Pro', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            color-scheme: light !important;
        }

        /* 1. Tổng thể nền sáng & Ép màu chữ tối rõ nét ngay cả khi trình duyệt bật Dark Mode */
        .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
            background-color: var(--bg-main) !important;
            color: var(--heading) !important;
            font-family: var(--font-sans) !important;
        }

        .block-container {
            padding-top: 0.65rem !important;
            padding-bottom: 1.5rem !important;
            padding-left: 1.25rem !important;
            padding-right: 1.25rem !important;
            max-width: 1600px !important;
        }

        header[data-testid="stHeader"] {
            height: 0px !important;
            min-height: 0px !important;
            background: transparent !important;
            visibility: hidden !important;
        }

        /* Ép toàn bộ văn bản mặc định của Streamlit dùng màu đậm #102A43 / #486581 */
        .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6 {
            color: var(--heading) !important;
            font-family: var(--font-sans) !important;
        }

        div[data-testid="stMarkdownContainer"] p,
        div[data-testid="stMarkdownContainer"] li,
        div[data-testid="stWidgetLabel"] p,
        div[data-testid="stWidgetLabel"] label,
        div[data-testid="stCaptionContainer"] p,
        div[data-testid="stExpander"] summary p {
            color: var(--heading) !important;
            font-family: var(--font-sans) !important;
        }

        /* Bảo vệ biểu tượng Material Icons của Streamlit (chevron expander, nút điều hướng) */
        [data-testid="stIconMaterial"],
        .material-symbols-rounded,
        .material-symbols-outlined,
        .material-icons,
        [data-testid="stExpanderToggleIcon"],
        div[data-testid="stExpander"] summary [data-testid="stIconMaterial"],
        div[data-testid="stExpander"] summary > span:first-child {
            font-family: 'Material Symbols Rounded', 'Material Symbols Outlined', 'Material Icons' !important;
            font-weight: normal !important;
            font-style: normal !important;
            font-size: 1.25rem !important;
            line-height: 1 !important;
            letter-spacing: normal !important;
            text-transform: none !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            white-space: nowrap !important;
            word-wrap: normal !important;
            direction: ltr !important;
            font-feature-settings: 'liga' 1 !important;
            -webkit-font-feature-settings: 'liga' 1 !important;
            -webkit-font-smoothing: antialiased !important;
            color: var(--heading) !important;
        }

        /* Định dạng Expander Streamlit hiện đại, căn lề flex tránh đè chữ */
        div[data-testid="stExpander"] {
            border: 1px solid var(--border-color) !important;
            border-radius: var(--radius-input) !important;
            background: #FAFCFE !important;
            margin-bottom: 0.5rem !important;
            overflow: hidden !important;
        }

        div[data-testid="stExpander"] summary {
            padding: 0.45rem 0.75rem !important;
            cursor: pointer !important;
        }

        div[data-testid="stExpander"] summary p {
            color: var(--heading) !important;
            font-family: var(--font-sans) !important;
            font-weight: 600 !important;
            font-size: 0.82rem !important;
            margin: 0 !important;
        }

        div[data-testid="stCaptionContainer"] p {
            color: var(--body-text) !important;
            font-size: 0.78rem !important;
        }

        /* 2. Card Container thực sự bao bọc các Widget của Streamlit (st.container(border=True)) */
        div[data-testid="stVerticalBlockBorderWrapper"] {
            background-color: var(--surface) !important;
            border: 1px solid var(--border-color) !important;
            border-radius: var(--radius-card) !important;
            box-shadow: var(--shadow-card) !important;
            padding: 0.95rem 1.05rem !important;
            margin-bottom: 0.55rem !important;
        }

        /* 3. Radio Group (Bản đồ 3D | Bản đồ 2D | Mặt cắt Ngập) dạng Segmented Pill hiện đại, chữ đậm rõ ràng */
        div[role="radiogroup"] {
            display: flex !important;
            flex-wrap: wrap !important;
            gap: 0.38rem !important;
            background: #F1F5F9 !important;
            padding: 0.28rem !important;
            border-radius: 10px !important;
            border: 1px solid var(--border-color) !important;
        }

        div[role="radiogroup"] > label {
            background: #FFFFFF !important;
            border: 1px solid #E2E8F0 !important;
            border-radius: 8px !important;
            padding: 0.32rem 0.68rem !important;
            margin: 0 !important;
            cursor: pointer !important;
            transition: all 0.15s ease !important;
            display: inline-flex !important;
            align-items: center !important;
        }

        div[role="radiogroup"] > label:hover {
            border-color: var(--primary) !important;
            background: var(--primary-light) !important;
        }

        /* Chữ bên trong từng nút Radio luôn màu đậm #102A43 */
        div[role="radiogroup"] > label p,
        div[role="radiogroup"] > label span,
        div[role="radiogroup"] > label div {
            color: var(--heading) !important;
            font-weight: 600 !important;
            font-size: 0.8rem !important;
        }

        /* Khi nút Radio được chọn: nền Teal #0F766E hoặc viền Teal nổi bật */
        div[role="radiogroup"] > label:has(input:checked) {
            background: var(--primary) !important;
            border-color: var(--primary) !important;
            box-shadow: 0 1px 3px rgba(15, 118, 110, 0.25) !important;
        }

        div[role="radiogroup"] > label:has(input:checked) p,
        div[role="radiogroup"] > label:has(input:checked) span,
        div[role="radiogroup"] > label:has(input:checked) div {
            color: #FFFFFF !important;
            font-weight: 700 !important;
        }

        /* Ẩn chấm tròn đỏ mặc định của Streamlit trong Radio pill để giao diện giống Segmented Control chuẩn SaaS */
        div[role="radiogroup"] > label > div:first-child {
            display: none !important;
        }

        /* 4. Checkbox Lớp bản đồ (Mực nước, Tòa nhà, Tuyến đường) — Chữ đậm #102A43 trên nền pill sáng */
        div[data-testid="stCheckbox"] {
            background: #F8FAFC !important;
            border: 1px solid var(--border-color) !important;
            border-radius: 8px !important;
            padding: 0.28rem 0.6rem !important;
        }

        div[data-testid="stCheckbox"] label,
        div[data-testid="stCheckbox"] label p,
        div[data-testid="stCheckbox"] label span {
            color: var(--heading) !important;
            font-weight: 600 !important;
            font-size: 0.8rem !important;
        }

        /* Đổi màu ô tích Checkbox từ đỏ sang Teal #0F766E */
        div[data-testid="stCheckbox"] span[data-baseweb="checkbox"] > div {
            border-color: #94A3B8 !important;
        }

        div[data-testid="stCheckbox"]:has(input:checked) {
            background: var(--primary-light) !important;
            border-color: #99F6E4 !important;
        }

        div[data-testid="stCheckbox"]:has(input:checked) label p {
            color: var(--primary) !important;
            font-weight: 700 !important;
        }

        /* 5. Top Navigation Header (64-72px) */
        .fa-header {
            background: var(--surface);
            border: 1px solid var(--border-color);
            border-radius: var(--radius-card);
            padding: 0.7rem 1.25rem;
            margin-bottom: 0.85rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            box-shadow: var(--shadow-card);
            min-height: 64px;
        }

        .fa-brand-group {
            display: flex;
            align-items: center;
            gap: 0.85rem;
            flex-wrap: wrap;
        }

        .fa-logo-box {
            width: 38px;
            height: 38px;
            border-radius: 10px;
            background: linear-gradient(135deg, #0F766E 0%, #14B8A6 100%);
            display: inline-flex;
            align-items: center;
            justify-content: center;
            color: #FFFFFF;
            font-size: 1.2rem;
            font-weight: 700;
            box-shadow: 0 2px 6px rgba(15, 118, 110, 0.25);
        }

        .fa-brand-name {
            font-size: 1.35rem;
            font-weight: 700;
            color: #0F766E;
            letter-spacing: -0.02em;
            line-height: 1.1;
        }

        .fa-brand-divider {
            width: 1px;
            height: 22px;
            background: var(--border-color);
            margin: 0 0.15rem;
        }

        .fa-brand-subtitle {
            font-size: 0.86rem;
            font-weight: 500;
            color: var(--body-text);
        }

        .fa-location-badge {
            display: inline-flex;
            align-items: center;
            gap: 0.35rem;
            font-size: 0.84rem;
            font-weight: 600;
            color: var(--heading);
            background: #F8FAFC;
            border: 1px solid var(--border-color);
            padding: 0.3rem 0.7rem;
            border-radius: 8px;
        }

        .fa-header-right {
            display: flex;
            align-items: center;
            gap: 0.5rem;
            flex-wrap: wrap;
        }

        .fa-nav-item {
            display: inline-flex;
            align-items: center;
            gap: 0.38rem;
            padding: 0.42rem 0.8rem;
            border-radius: 8px;
            font-size: 0.82rem;
            font-weight: 600;
            color: var(--body-text);
            background: transparent;
            border: 1px solid transparent;
        }

        .fa-nav-item.active {
            color: var(--primary);
            background: var(--primary-light);
            border-color: #CCFBF1;
        }

        .fa-weather-pill {
            display: inline-flex;
            align-items: center;
            gap: 0.38rem;
            padding: 0.38rem 0.78rem;
            border-radius: 8px;
            font-size: 0.81rem;
            font-weight: 600;
            color: var(--heading);
            background: #F8FAFC;
            border: 1px solid var(--border-color);
        }

        .saas-section-title {
            font-size: 1.02rem;
            font-weight: 700;
            color: var(--heading);
            margin: 0 0 0.18rem 0;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.4rem;
        }

        .saas-section-subtitle {
            font-size: 0.78rem;
            color: var(--body-text);
            margin-bottom: 0.65rem;
        }

        /* 6. Route Suggestion Cards (Ngắn nhất & An toàn) */
        .route-result-card {
            border-radius: 11px;
            padding: 0.85rem 1.0rem;
            margin-bottom: 0.65rem;
            transition: all 0.18s ease;
            position: relative;
        }

        .route-result-card.shortest {
            background: #FFFFFF;
            border: 1px solid #FECACA;
            border-left: 4px solid var(--danger);
        }

        .route-result-card.shortest.selected {
            background: #FEF2F2;
            border: 1.5px solid var(--danger);
            border-left: 5px solid var(--danger);
            box-shadow: 0 2px 8px rgba(239, 68, 68, 0.12);
        }

        .route-result-card.safe {
            background: #F0FDF4;
            border: 1.5px solid var(--safe);
            border-left: 5px solid var(--safe);
            box-shadow: 0 2px 8px rgba(16, 185, 129, 0.10);
        }

        .route-card-top {
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-bottom: 0.3rem;
        }

        .route-card-label {
            display: inline-flex;
            align-items: center;
            gap: 0.4rem;
            font-size: 0.84rem;
            font-weight: 700;
        }

        .route-recommend-badge {
            display: inline-flex;
            align-items: center;
            gap: 0.22rem;
            background: var(--primary);
            color: #FFFFFF;
            font-size: 0.68rem;
            font-weight: 600;
            padding: 0.14rem 0.5rem;
            border-radius: 999px;
            margin-left: 0.3rem;
        }

        .route-time-meta {
            font-size: 0.8rem;
            font-weight: 600;
            color: var(--body-text);
        }

        .route-distance-big {
            font-size: 1.45rem;
            font-weight: 700;
            color: var(--heading);
            line-height: 1.2;
            margin-bottom: 0.4rem;
        }

        .route-badge-danger {
            display: inline-flex;
            align-items: center;
            gap: 0.3rem;
            background: #FEE2E2;
            color: #B91C1C;
            border: 1px solid #FECACA;
            font-size: 0.76rem;
            font-weight: 600;
            padding: 0.22rem 0.6rem;
            border-radius: 6px;
            margin-bottom: 0.35rem;
        }

        .route-badge-safe {
            display: inline-flex;
            align-items: center;
            gap: 0.3rem;
            background: #D1FAE5;
            color: #047857;
            border: 1px solid #A7F3D0;
            font-size: 0.76rem;
            font-weight: 600;
            padding: 0.22rem 0.6rem;
            border-radius: 6px;
            margin-bottom: 0.35rem;
        }

        .route-meta-detail {
            font-size: 0.77rem;
            color: var(--body-text);
            line-height: 1.45;
        }

        .route-detour-footer {
            display: flex;
            align-items: center;
            justify-content: space-between;
            font-size: 0.76rem;
            font-weight: 500;
            color: var(--body-text);
            background: #F8FAFC;
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 0.42rem 0.75rem;
            margin-top: 0.2rem;
            margin-bottom: 0.45rem;
        }

        /* 7. Khung Trợ lý AI nhỏ gọn (Compact AI Assistant Card) */
        .ai-panel-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding-bottom: 0.55rem;
            margin-bottom: 0.55rem;
            border-bottom: 1px solid var(--border-color);
        }

        .ai-title-left {
            display: flex;
            align-items: center;
            gap: 0.45rem;
            font-size: 0.95rem;
            font-weight: 700;
            color: var(--heading);
        }

        .ai-icon-badge {
            width: 24px;
            height: 24px;
            border-radius: 6px;
            background: var(--safe);
            color: #FFFFFF;
            display: inline-flex;
            align-items: center;
            justify-content: center;
            font-size: 0.78rem;
        }

        .ai-model-tag {
            font-size: 0.71rem;
            font-weight: 600;
            color: #4F46E5;
            background: #EEF2FF;
            border: 1px solid #E0E7FF;
            padding: 0.15rem 0.5rem;
            border-radius: 999px;
        }

        .chat-badge-pill {
            font-size: 0.65rem;
            font-weight: 600;
            color: #0F766E;
            background: #E6FFFA;
            border: 1px solid #B2F5EA;
            padding: 0.1rem 0.4rem;
            border-radius: 999px;
            margin-left: 0.35rem;
            display: inline-block;
        }

        .chat-viewport {
            max-height: 210px;
            overflow-y: auto;
            padding: 0.55rem 0.65rem;
            border-radius: 10px;
            background: #F8FAFC;
            border: 1px solid var(--border-color);
            margin-bottom: 0.55rem;
        }

        .chat-row {
            display: flex;
            margin-bottom: 0.55rem;
        }

        .chat-row.user {
            justify-content: flex-end;
        }

        .chat-row.assistant {
            justify-content: flex-start;
        }

        .chat-bubble {
            max-width: 90%;
            padding: 0.6rem 0.82rem;
            border-radius: 10px;
            font-size: 0.81rem;
            line-height: 1.48;
        }

        .chat-bubble.user {
            background: var(--primary);
            color: #FFFFFF;
            border-bottom-right-radius: 3px;
        }

        .chat-bubble.assistant {
            background: #FFFFFF;
            color: var(--heading);
            border: 1px solid var(--border-color);
            border-bottom-left-radius: 3px;
            box-shadow: 0 1px 2px rgba(16, 42, 67, 0.03);
        }

        .chat-meta {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 0.4rem;
            margin-bottom: 0.22rem;
            font-size: 0.68rem;
            font-weight: 600;
            color: var(--muted-text);
        }

        .chat-route-pill {
            margin-top: 0.4rem;
            padding: 0.28rem 0.55rem;
            border-radius: 6px;
            background: var(--safe-bg);
            border: 1px solid var(--safe-border);
            font-size: 0.72rem;
            font-weight: 600;
            color: #065F46;
        }

        /* 8. Map Legend Bar & Flood Risk Legend Card */
        .depth-scale-bar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            background: #F8FAFC;
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 0.42rem 0.85rem;
            margin-top: 0.45rem;
            font-size: 0.76rem;
            color: var(--heading);
            flex-wrap: wrap;
            gap: 0.5rem;
        }

        .depth-swatches {
            display: inline-flex;
            align-items: center;
            gap: 0.35rem;
            flex-wrap: wrap;
        }

        .depth-chip {
            display: inline-flex;
            align-items: center;
            gap: 0.25rem;
            font-size: 0.72rem;
            font-weight: 600;
            padding: 0.14rem 0.48rem;
            border-radius: 5px;
        }

        .risk-tier-list {
            display: flex;
            flex-direction: column;
            gap: 0.52rem;
            margin-top: 0.4rem;
        }

        .risk-tier-item {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 0.5rem;
            padding: 0.42rem 0.55rem;
            border-radius: 8px;
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
        }

        .risk-tier-left {
            display: flex;
            align-items: flex-start;
            gap: 0.5rem;
        }

        .risk-dot {
            width: 10px;
            height: 10px;
            border-radius: 50%;
            margin-top: 0.26rem;
            flex-shrink: 0;
        }

        .risk-tier-name {
            font-size: 0.8rem;
            font-weight: 700;
            color: var(--heading);
            line-height: 1.2;
        }

        .risk-tier-desc {
            font-size: 0.71rem;
            color: var(--body-text);
            margin-top: 0.1rem;
        }

        .risk-tier-threshold {
            font-size: 0.72rem;
            font-weight: 600;
            color: var(--heading);
            white-space: nowrap;
        }

        /* 9. Tinh chỉnh Streamlit Form Controls (Inputs, Selectboxes, Buttons, Expander) */
        .stTextInput > label, .stSelectbox > label {
            font-size: 0.78rem !important;
            font-weight: 600 !important;
            color: var(--heading) !important;
            margin-bottom: 0.15rem !important;
        }

        div[data-baseweb="input"] > div,
        div[data-baseweb="select"] > div {
            background-color: #FFFFFF !important;
            border: 1px solid #CBD5E1 !important;
            border-radius: var(--radius-input) !important;
            color: var(--heading) !important;
            font-size: 0.85rem !important;
            box-shadow: none !important;
        }

        div[data-baseweb="select"] span,
        div[data-baseweb="select"] div {
            color: var(--heading) !important;
        }

        div[data-baseweb="input"] > div:focus-within,
        div[data-baseweb="select"] > div:focus-within {
            border-color: var(--primary) !important;
            box-shadow: 0 0 0 2px rgba(15, 118, 110, 0.15) !important;
        }

        input, textarea {
            color: var(--heading) !important;
            background-color: transparent !important;
        }

        input::placeholder, textarea::placeholder {
            color: #94A3B8 !important;
        }

        .stButton > button {
            border-radius: var(--radius-input) !important;
            border: 1px solid #CBD5E1 !important;
            background: #FFFFFF !important;
            color: var(--heading) !important;
            font-weight: 600 !important;
            font-size: 0.81rem !important;
            padding: 0.4rem 0.7rem !important;
            transition: all 0.15s ease !important;
            box-shadow: 0 1px 2px rgba(16, 42, 67, 0.04) !important;
        }

        .stButton > button p, .stButton > button span {
            color: var(--heading) !important;
        }

        .stButton > button:hover {
            border-color: var(--primary) !important;
            color: var(--primary) !important;
            background: var(--primary-light) !important;
        }

        .stButton > button:hover p, .stButton > button:hover span {
            color: var(--primary) !important;
        }

        .stButton > button[kind="primary"] {
            background: var(--primary) !important;
            border-color: var(--primary) !important;
            color: #FFFFFF !important;
            font-weight: 600 !important;
            font-size: 0.88rem !important;
            padding: 0.52rem 1rem !important;
            box-shadow: 0 2px 5px rgba(15, 118, 110, 0.22) !important;
        }

        .stButton > button[kind="primary"] p,
        .stButton > button[kind="primary"] span {
            color: #FFFFFF !important;
        }

        .stButton > button[kind="primary"]:hover {
            background: var(--primary-hover) !important;
            border-color: var(--primary-hover) !important;
            color: #FFFFFF !important;
        }

        div[data-testid="stExpander"] {
            background: #FFFFFF !important;
            border: 1px solid var(--border-color) !important;
            border-radius: var(--radius-card) !important;
        }

        div[data-testid="stChatInput"],
        div[data-testid="stChatInput"] > div {
            background: #F8FAFC !important;
            border: 1px solid #CBD5E1 !important;
            border-radius: 10px !important;
            color: var(--heading) !important;
        }

        /* 10. Stepper kỹ thuật (nằm gọn trong mục Thông tin kỹ thuật) */
        .stepper-container {
            display: grid;
            grid-template-columns: repeat(7, minmax(0, 1fr));
            gap: 0.4rem;
            margin: 0.4rem 0 0.75rem 0;
        }

        .step-pill {
            background: #F8FAFC;
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 0.4rem 0.35rem;
            text-align: center;
        }

        .step-pill.active-step {
            background: var(--primary-light);
            border-color: #99F6E4;
        }

        .step-num {
            font-size: 0.65rem;
            font-weight: 700;
            color: var(--primary);
            text-transform: uppercase;
        }

        .step-name {
            font-size: 0.73rem;
            font-weight: 700;
            color: var(--heading);
        }

        .step-time {
            font-size: 0.66rem;
            color: var(--body-text);
        }

        iframe {
            border-radius: 10px !important;
            border: 1px solid var(--border-color) !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_hero_header(active_rain: RainLevel = RainLevel.HEAVY) -> None:
    """
    Hiển thị Header chuẩn SaaS (Chiều cao 64-72px, nền trắng, border-bottom nhẹ):
    - Bên trái: Logo FloodAware + Tên thương hiệu + Địa điểm TP. Hồ Chí Minh.
    - Bên phải: Trạng thái thời tiết + Điều hướng Bản đồ, Dự báo thủy triều, Hướng dẫn.
    """
    rain_badge_map = {
        RainLevel.NONE: ("☀️", "Bình thường (Không mưa)"),
        RainLevel.LIGHT: ("🌤️", "Mưa nhỏ"),
        RainLevel.MEDIUM: ("🌦️", "Mưa vừa"),
        RainLevel.HEAVY: ("🌧️", "Mưa lớn"),
    }
    w_icon, w_text = rain_badge_map.get(active_rain, ("🌧️", "Mưa lớn"))

    st.markdown(
        f"""
        <div class="fa-header">
            <div class="fa-brand-group">
                <div class="fa-logo-box">🌊</div>
                <div>
                    <span class="fa-brand-name">FloodAware</span>
                </div>
                <div class="fa-brand-divider"></div>
                <div class="fa-brand-subtitle">Trợ lý AI Tìm Đường Tránh Ngập 3D</div>
                <div class="fa-location-badge">📍 TP. Hồ Chí Minh (Quận 7, Quận 8 &amp; Nhà Bè)</div>
            </div>
            <div class="fa-header-right">
                <span class="fa-weather-pill">{w_icon} {w_text}</span>
                <span class="fa-nav-item active">🗺️ Bản đồ</span>
                <span class="fa-nav-item">📊 Dự báo thủy triều</span>
                <span class="fa-nav-item">📖 Hướng dẫn</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _format_distance(length_m: float) -> str:
    """Định dạng khoảng cách sang m hoặc km thân thiện với người dùng phổ thông."""
    if length_m < 1000:
        return f"{length_m:.0f} m"
    return f"{length_m / 1000.0:.2f} km".replace(".", ",")


def _estimate_travel_minutes(length_m: float, vehicle: VehicleType) -> int:
    """Ước tính thời gian di chuyển thực tế (phút) trong nội đô TP.HCM."""
    speed_m_per_min = {
        VehicleType.SCOOTER: 330.0,
        VehicleType.MOTORBIKE: 350.0,
        VehicleType.CAR: 300.0,
    }.get(vehicle, 330.0)
    return max(2, round(length_m / speed_m_per_min))


def render_route_results_cards(
    computation: Optional[ComputationResult],
    active_vehicle: VehicleType = VehicleType.SCOOTER,
    selected_route: str = "safe",
) -> None:
    """
    Hiển thị khu vực 5.2 — KẾT QUẢ GỢI Ý TUYẾN ĐƯỜNG gồm 2 Card chuẩn thiết kế:
    - Card 1: Tuyến ngắn nhất (Màu nhận diện Đỏ, cảnh báo độ sâu ngập & rủi ro cao).
    - Card 2: Tuyến an toàn (Màu nhận diện Xanh lá, nhãn Khuyến nghị, khoảng cách tăng thêm & mức giảm rủi ro).
    """
    if computation is None:
        st.markdown(
            """
            <div style="background:#F8FAFC; border:1px dashed #CBD5E1; border-radius:10px; padding:0.9rem; text-align:center; color:#486581; font-size:0.82rem;">
                Nhập <b>Điểm đi</b> và <b>Điểm đến</b> rồi nhấn <b>Tìm đường</b> để xem so sánh giữa <b>Tuyến ngắn nhất</b> và <b>Tuyến an toàn</b>.
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    c = computation
    short_len = c.shortest_path.total_length_m
    safe_len = c.flood_aware_path.total_length_m
    short_min = _estimate_travel_minutes(short_len, active_vehicle)
    safe_min = _estimate_travel_minutes(safe_len, active_vehicle)
    diff_min = max(1, safe_min - short_min)

    short_risk = c.shortest_path.average_risk_score * 100.0
    safe_risk = c.flood_aware_path.average_risk_score * 100.0
    max_sink_cm = max(15.0, c.shortest_path.max_sink_depth_m * 100.0)
    clearance_cm = active_vehicle.safe_clearance_m * 100.0

    veh_label = {
        VehicleType.SCOOTER: "xe máy",
        VehicleType.MOTORBIKE: "xe số",
        VehicleType.CAR: "ô tô",
    }.get(active_vehicle, "xe máy")

    short_cls = "route-result-card shortest selected" if selected_route == "shortest" else "route-result-card shortest"
    safe_cls = "route-result-card safe"

    detour_str = _format_distance(c.distance_overhead_m)

    st.markdown(
        f"""
        <div class="{short_cls}">
            <div class="route-card-top">
                <span class="route-card-label" style="color: #DC2626;">
                    🔴 Ngắn nhất <span style="font-weight:500; color:#64748B; font-size:0.75rem;">(P_SHORT)</span>
                </span>
                <span class="route-time-meta">🕒 ~{short_min} phút ({veh_label})</span>
            </div>
            <div class="route-distance-big">{_format_distance(short_len)}</div>
            <div>
                <span class="route-badge-danger">⚠️ Ngập sâu ~{max_sink_cm:.0f} cm</span>
            </div>
            <div class="route-meta-detail">
                Rủi ro ngập TB: <b>{short_risk:.0f}%</b> (Đi qua vùng trũng ~{max_sink_cm:.0f}cm, vượt gầm xe {clearance_cm:.0f}cm)
            </div>
        </div>

        <div class="{safe_cls}">
            <div class="route-card-top">
                <span class="route-card-label" style="color: #059669;">
                    🟢 An toàn <span style="font-weight:500; color:#64748B; font-size:0.75rem;">(P_SAFE)</span>
                    <span class="route-recommend-badge">★ Khuyến nghị</span>
                </span>
                <span class="route-time-meta">🕒 ~{safe_min} phút ({veh_label})</span>
            </div>
            <div class="route-distance-big">{_format_distance(safe_len)}</div>
            <div>
                <span class="route-badge-safe">🛡️ Rủi ro thấp</span>
            </div>
            <div class="route-meta-detail">
                Đi vòng <b>+{detour_str}</b> (+{diff_min} phút) &bull; Giảm <b>{c.risk_reduction_percent:.1f}% rủi ro</b>, chỉ còn {safe_risk:.0f}% (An toàn gầm xe {clearance_cm:.0f}cm)
            </div>
        </div>

        <div class="route-detour-footer">
            <span>↔️ Chênh lệch lộ trình: <b>+{detour_str}</b></span>
            <span>⏱️ Khoảng <b>+{diff_min} phút</b></span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_glass_kpi_and_comparison(
    computation: ComputationResult,
    active_vehicle: VehicleType,
) -> None:
    """Hàm tương thích ngược: gọi render_route_results_cards."""
    render_route_results_cards(computation, active_vehicle)


def render_chat_history(messages: List[ChatMessage]) -> None:
    """Hiển thị lịch sử hội thoại trong khung Trợ lý AI nhỏ gọn, nền sáng hiện đại."""
    bubbles_html = []
    for msg in messages:
        safe_text = html.escape(msg.content).replace("\n", "<br>")
        while "**" in safe_text:
            safe_text = safe_text.replace("**", "<b>", 1).replace("**", "</b>", 1)

        if msg.role == "user":
            bubbles_html.append(
                f'<div class="chat-row user">'
                f'<div class="chat-bubble user">'
                f'<div class="chat-meta" style="color: rgba(255,255,255,0.85);">'
                f'<span>Bạn</span><span>{msg.timestamp}</span>'
                f"</div>"
                f"<div>{safe_text}</div>"
                f"</div>"
                f"</div>"
            )
        else:
            summary_html = (
                f'<div class="chat-route-pill">{html.escape(msg.route_summary)}</div>'
                if msg.route_summary
                else ""
            )
            badge_html = (
                f'<span class="chat-badge-pill">{html.escape(msg.badge)}</span>'
                if msg.badge
                else ""
            )
            bubbles_html.append(
                f'<div class="chat-row assistant">'
                f'<div class="chat-bubble assistant">'
                f'<div class="chat-meta">'
                f'<span>🤖 FloodAware AI</span>{badge_html}<span>{msg.timestamp}</span>'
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


def render_flood_risk_legend_card() -> None:
    """
    Hiển thị Bảng phân loại Mức độ rủi ro ngập / Dự báo ngập khu vực (bên phải biểu đồ thủy triều).
    """
    st.markdown(
        """
        <div style="padding: 0.1rem 0.05rem;">
            <div class="saas-section-title" style="font-size:0.94rem; margin-bottom:0.45rem;">
                <span>🌊 Dự báo ngập khu vực (Mức độ rủi ro)</span>
            </div>
            <div class="risk-tier-list">
                <div class="risk-tier-item">
                    <div class="risk-tier-left">
                        <span class="risk-dot" style="background:#EF4444;"></span>
                        <div>
                            <div class="risk-tier-name">Nguy cơ cao (Ngập sâu)</div>
                            <div class="risk-tier-desc">Ngập sâu, không khuyến nghị di chuyển</div>
                        </div>
                    </div>
                    <span class="risk-tier-threshold">&gt; 100 cm</span>
                </div>
                <div class="risk-tier-item">
                    <div class="risk-tier-left">
                        <span class="risk-dot" style="background:#F59E0B;"></span>
                        <div>
                            <div class="risk-tier-name">Nguy cơ trung bình</div>
                            <div class="risk-tier-desc">Cần cân nhắc, có thể ngập gầm xe</div>
                        </div>
                    </div>
                    <span class="risk-tier-threshold">30 – 100 cm</span>
                </div>
                <div class="risk-tier-item">
                    <div class="risk-tier-left">
                        <span class="risk-dot" style="background:#EAB308;"></span>
                        <div>
                            <div class="risk-tier-name">Nguy cơ thấp (Ngập nhẹ)</div>
                            <div class="risk-tier-desc">Có thể di chuyển, chú ý quan sát</div>
                        </div>
                    </div>
                    <span class="risk-tier-threshold">10 – 30 cm</span>
                </div>
                <div class="risk-tier-item">
                    <div class="risk-tier-left">
                        <span class="risk-dot" style="background:#3B82F6;"></span>
                        <div>
                            <div class="risk-tier-name">An toàn</div>
                            <div class="risk-tier-desc">Bình thường, cốt nền đường cao ráo</div>
                        </div>
                    </div>
                    <span class="risk-tier-threshold">&lt; 10 cm</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_pipeline_stepper(trace: Optional[PipelineExecutionTrace]) -> None:
    """Hiển thị Thanh Tiến Trình Pipeline 7 Bước (đặt trong khu vực Thông tin kỹ thuật)."""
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
