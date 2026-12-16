"""
src/ui/i18n.py
Đa ngôn ngữ cho toàn bộ giao diện FloodAware.

Trước đây chỉ 4 tab trên cùng được dịch vì mỗi nhãn phải gọi `tr()` bằng tay. Module này dịch ở một chỗ:
`install_ui_translation()` bọc các hàm hiển thị của Streamlit (markdown, button, selectbox, expander, biểu đồ
Plotly…) để mọi chữ tiếng Việt đi qua `t()` trước khi vẽ, nên trang nào, nhãn nào cũng được dịch.

Nguồn bản dịch, theo thứ tự:
1. `STATIC_TRANSLATIONS`: bản dịch viết sẵn cho các nhãn chính (dùng được cả khi không có mạng).
2. Bộ nhớ đệm (RAM + file `data/cache/ui_i18n.json`) của các lần dịch trước.
3. Google Translate (`translate_service.translate_bulk`) cho phần còn lại: chữ chưa có bản dịch được gom lại,
   dịch một lượt ở cuối lượt chạy rồi vẽ lại trang một lần. Không có mạng thì giữ nguyên tiếng Việt.

Khi ngôn ngữ là Tiếng Việt, các hàm bọc gọi thẳng hàm gốc, giao diện không đổi gì.
Không dịch: giá trị người dùng nhập, danh sách địa chỉ, ô chọn ngôn ngữ, đường dẫn, mã.
"""

from __future__ import annotations

import concurrent.futures
import copy
import functools
import html as _html
import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

DEFAULT_LANG = "vi"
LANG_ORDER = ("en", "ko", "ja", "zh-cn", "fr")

# Bản dịch viết sẵn. Khóa là câu tiếng Việt đã bỏ biểu tượng đầu câu và thay số bằng {0}, {1}…
# Giá trị theo thứ tự LANG_ORDER: English, 한국어, 日本語, 中文, Français.
_S: Dict[str, Tuple[str, str, str, str, str]] = {
    # Thanh tab
    "Bản đồ & Tìm đường": ("Map & Routes", "지도 및 경로", "地図とルート", "地图与路线", "Carte et itinéraires"),
    "Trợ lý & Báo ngập": ("Assistant & Reports", "도우미 및 침수 제보", "アシスタントと浸水報告", "助手与积水上报", "Assistant et signalements"),
    "Thủy văn & Địa hình": ("Hydrology & Terrain", "수문 및 지형", "水文と地形", "水文与地形", "Hydrologie et relief"),
    "Dự báo thời tiết": ("Weather forecast", "날씨 예보", "天気予報", "天气预报", "Prévisions météo"),
    "Điều hướng trang chức năng:": ("Page navigation:", "페이지 이동:", "ページ移動:", "页面导航：", "Navigation :"),
    # Đầu trang
    "Tìm đường tránh ngập · Quận {0}, Quận {1}, Nhà Bè": (
        "Flood-aware routing · District {0}, District {1}, Nha Be",
        "침수 회피 경로 · {0}군, {1}군, 냐베",
        "浸水回避ルート · {0}区・{1}区・ニャーベー",
        "避水导航 · 第{0}郡、第{1}郡、芽皮县",
        "Itinéraires sans inondation · District {0}, District {1}, Nhà Bè",
    ),
    "Quận {0}, Quận {1} & Nhà Bè ({2} tuyến)": (
        "District {0}, District {1} & Nha Be ({2} roads)",
        "{0}군, {1}군 및 냐베 (도로 {2}개)",
        "{0}区・{1}区・ニャーベー（{2}路線）",
        "第{0}郡、第{1}郡及芽皮县（{2}条道路）",
        "District {0}, District {1} et Nhà Bè ({2} rues)",
    ),
    "{0} đoạn có ghi nhận ngập · {1} đường": (
        "{0} flooded segments recorded · {1} roads",
        "침수 기록 구간 {0}개 · 도로 {1}개",
        "浸水記録区間 {0} · 道路 {1}",
        "{0} 个有积水记录的路段 · {1} 条道路",
        "{0} tronçons inondés recensés · {1} rues",
    ),
    "Chế độ tối": ("Dark mode", "다크 모드", "ダークモード", "深色模式", "Mode sombre"),
    "Chuyển giao diện sáng / tối": ("Switch light / dark theme", "라이트/다크 테마 전환", "ライト/ダーク切り替え", "切换浅色/深色", "Basculer clair / sombre"),
    # Mưa và phương tiện
    "Tự động": ("Auto", "자동", "自動", "自动", "Auto"),
    "Mưa lớn": ("Heavy rain", "폭우", "大雨", "大雨", "Forte pluie"),
    "Mưa vừa": ("Moderate rain", "보통 비", "中程度の雨", "中雨", "Pluie modérée"),
    "Mưa nhỏ": ("Light rain", "약한 비", "小雨", "小雨", "Pluie faible"),
    "Khô ráo": ("Dry", "맑음", "乾燥", "干燥", "Sec"),
    "Mưa+Triều": ("Rain + tide", "비+조수", "雨+潮位", "降雨+潮汐", "Pluie + marée"),
    "Xe ga": ("Scooter", "스쿠터", "スクーター", "踏板车", "Scooter"),
    "Xe số": ("Motorbike", "오토바이", "バイク", "摩托车", "Moto"),
    "Ô tô": ("Car", "자동차", "自動車", "汽车", "Voiture"),
    # Cột tìm đường
    "Tìm đường tránh ngập": ("Flood-safe routing", "침수 회피 경로 찾기", "浸水回避ルート検索", "避水路线规划", "Itinéraire sans inondation"),
    "Điểm xuất phát": ("Starting point", "출발지", "出発地", "起点", "Point de départ"),
    "Điểm đến": ("Destination", "목적지", "目的地", "终点", "Destination"),
    "Số nhà, tên đường hoặc địa điểm": ("House number, street or place", "번지, 도로명 또는 장소", "番地・通り名・場所", "门牌号、街道或地点", "Numéro, rue ou lieu"),
    "VD: ĐH Tôn Đức Thắng": ("e.g. Ton Duc Thang University", "예: 똔득탕 대학교", "例：トンドゥックタン大学", "例如：孙德胜大学", "ex. : Université Tôn Đức Thắng"),
    "Xóa điểm đi": ("Clear starting point", "출발지 지우기", "出発地を消去", "清除起点", "Effacer le départ"),
    "Xóa điểm đến": ("Clear destination", "목적지 지우기", "目的地を消去", "清除终点", "Effacer la destination"),
    "Đổi chiều Điểm đi và Điểm đến": ("Swap start and destination", "출발지와 목적지 바꾸기", "出発地と目的地を入れ替え", "交换起点和终点", "Inverser départ et destination"),
    "Phương tiện": ("Vehicle", "이동 수단", "車両", "交通工具", "Véhicule"),
    "Thời tiết": ("Weather", "날씨", "天気", "天气", "Météo"),
    "Chấp nhận đi vòng tối đa (%)": ("Max acceptable detour (%)", "최대 우회 허용 (%)", "許容する最大迂回 (%)", "可接受最大绕行 (%)", "Détour maximal accepté (%)"),
    "Tìm đường an toàn": ("Find safe route", "안전 경로 찾기", "安全なルートを検索", "查找安全路线", "Trouver un itinéraire sûr"),
    "Đang tính lộ trình an toàn...": ("Calculating safe route...", "안전 경로 계산 중...", "安全なルートを計算中...", "正在计算安全路线...", "Calcul de l'itinéraire sûr..."),
    "Tuyến mẫu & danh bạ {0} đường": (
        "Sample routes & {0}-street directory",
        "예시 경로 및 도로 {0}개 목록",
        "サンプルルートと{0}路線の一覧",
        "示例路线与 {0} 条道路目录",
        "Itinéraires types et annuaire de {0} rues",
    ),
    "Tra cứu danh bạ đường:": ("Street directory lookup:", "도로 목록 검색:", "通り一覧を検索:", "查询道路目录：", "Annuaire des rues :"),
    "Đặt Điểm đi": ("Set as start", "출발지로 설정", "出発地に設定", "设为起点", "Définir comme départ"),
    "Đặt Điểm đến": ("Set as destination", "목적지로 설정", "目的地に設定", "设为终点", "Définir comme destination"),
    "Nhập điểm đi, điểm đến rồi bấm Tìm đường an toàn.": (
        "Enter a start and a destination, then press Find safe route.",
        "출발지와 목적지를 입력한 뒤 안전 경로 찾기를 누르세요.",
        "出発地と目的地を入力し、「安全なルートを検索」を押してください。",
        "输入起点和终点，然后点击“查找安全路线”。",
        "Saisissez un départ et une destination, puis appuyez sur Trouver un itinéraire sûr.",
    ),
    "Tuyến hiển thị trên bản đồ": ("Routes shown on map", "지도에 표시할 경로", "地図に表示するルート", "地图上显示的路线", "Itinéraires affichés"),
    "Cả {0} tuyến": ("All {0} routes", "경로 {0}개 모두", "{0}ルートすべて", "全部 {0} 条路线", "Les {0} itinéraires"),
    "Chỉ tuyến an toàn": ("Safe route only", "안전 경로만", "安全ルートのみ", "仅安全路线", "Itinéraire sûr uniquement"),
    "Chỉ tuyến ngắn nhất": ("Shortest route only", "최단 경로만", "最短ルートのみ", "仅最短路线", "Le plus court uniquement"),
    # Bản đồ
    "Chế độ bản đồ": ("Map mode", "지도 모드", "地図モード", "地图模式", "Mode carte"),
    "Bản đồ 3D đô thị": ("3D city map", "3D 도시 지도", "3D都市地図", "3D 城市地图", "Carte 3D urbaine"),
    "Bản đồ 2D lộ trình": ("2D route map", "2D 경로 지도", "2Dルート地図", "2D 路线图", "Carte 2D de l'itinéraire"),
    "Mặt cắt cao độ": ("Elevation profile", "고도 단면", "標高断面", "高程剖面", "Profil altimétrique"),
    "Địa hình 3D": ("3D terrain", "3D 지형", "3D地形", "3D 地形", "Relief 3D"),
    "Lớp hiển thị · {0}/{1}": ("Layers · {0}/{1}", "표시 레이어 · {0}/{1}", "表示レイヤー · {0}/{1}", "图层 · {0}/{1}", "Calques · {0}/{1}"),
    "Lớp trên bản đồ": ("Map layers", "지도 레이어", "地図レイヤー", "地图图层", "Calques de la carte"),
    "Vùng nước ngập": ("Flood water", "침수 구역", "浸水域", "积水区域", "Zones inondées"),
    "Nhà & công trình 3D": ("3D buildings", "3D 건물", "3D建物", "3D 建筑", "Bâtiments 3D"),
    "Tuyến đường gợi ý": ("Suggested routes", "추천 경로", "推奨ルート", "推荐路线", "Itinéraires suggérés"),
    "Toàn màn hình": ("Full screen", "전체 화면", "全画面", "全屏", "Plein écran"),
    "Thu gọn": ("Collapse", "축소", "縮小", "收起", "Réduire"),
    "Độ sâu ngập (ước tính):": ("Flood depth (estimated):", "침수 깊이(추정):", "浸水深（推定）:", "积水深度（估算）：", "Profondeur d'eau (estimée) :"),
    "Chỉ đường từng chặng": ("Turn-by-turn directions", "구간별 길 안내", "ターンバイターン案内", "逐段导航", "Itinéraire étape par étape"),
    "Mở trong Google Maps": ("Open in Google Maps", "Google 지도에서 열기", "Google マップで開く", "在 Google 地图中打开", "Ouvrir dans Google Maps"),
    "Sao chép link": ("Copy link", "링크 복사", "リンクをコピー", "复制链接", "Copier le lien"),
    # Trợ lý
    "Hỏi trợ lý": ("Ask the assistant", "도우미에게 묻기", "アシスタントに質問", "询问助手", "Demander à l'assistant"),
    "Hỏi trợ lý FloodAware": ("Ask the FloodAware assistant", "FloodAware 도우미에게 묻기", "FloodAware アシスタントに質問", "询问 FloodAware 助手", "Demander à l'assistant FloodAware"),
    "Hỏi ngay": ("Ask now", "바로 묻기", "今すぐ質問", "立即提问", "Demander"),
    "Mở trong Trợ lý AI": ("Open in AI assistant", "AI 도우미에서 열기", "AIアシスタントで開く", "在 AI 助手中打开", "Ouvrir dans l'assistant IA"),
    "Trợ lý AI Hội thoại Đa Lượt": ("Multi-turn AI assistant", "멀티턴 AI 도우미", "マルチターンAIアシスタント", "多轮对话 AI 助手", "Assistant IA conversationnel"),
    "Chế độ trợ lý": ("Assistant mode", "도우미 모드", "アシスタントモード", "助手模式", "Mode de l'assistant"),
    "Mô hình AI:": ("AI model:", "AI 모델:", "AIモデル:", "AI 模型：", "Modèle IA :"),
    "Dùng chế độ offline": ("Use offline mode", "오프라인 모드 사용", "オフラインモードを使用", "使用离线模式", "Utiliser le mode hors ligne"),
    "Xóa tuyến đã nhớ": ("Clear saved route", "저장된 경로 삭제", "保存したルートを削除", "清除已保存路线", "Effacer l'itinéraire mémorisé"),
    "Tìm đường": ("Find a route", "경로 찾기", "ルート検索", "查找路线", "Itinéraire"),
    "Kiểm tra mưa": ("Check rain", "비 확인", "雨を確認", "查看降雨", "Vérifier la pluie"),
    "Cách báo ngập": ("How to report", "침수 제보 방법", "浸水の報告方法", "如何上报积水", "Comment signaler"),
    "Xin chào! Mình giúp tìm đường, xem mưa và báo ngập.": (
        "Hello! I can help you find routes, check the rain and report flooding.",
        "안녕하세요! 경로 찾기, 비 확인, 침수 제보를 도와드려요.",
        "こんにちは！ルート検索、雨の確認、浸水報告をお手伝いします。",
        "你好！我可以帮你查找路线、查看降雨和上报积水。",
        "Bonjour ! Je vous aide à trouver un itinéraire, vérifier la pluie et signaler une inondation.",
    ),
    "Báo ngập Cộng đồng (Crowdsourcing)": (
        "Community flood reports (crowdsourcing)",
        "커뮤니티 침수 제보 (크라우드소싱)",
        "コミュニティ浸水報告（クラウドソーシング）",
        "社区积水上报（众包）",
        "Signalements communautaires (crowdsourcing)",
    ),
    "Mức ngập bạn thấy": ("Flood level you see", "목격한 침수 수준", "確認した浸水レベル", "你看到的积水程度", "Niveau d'eau observé"),
    "Nhật ký Báo cáo Cộng đồng (Timeline Mới nhất)": (
        "Community report log (latest first)",
        "커뮤니티 제보 기록 (최신순)",
        "コミュニティ報告ログ（新しい順）",
        "社区上报记录（最新）",
        "Journal des signalements (plus récents)",
    ),
    "Vừa xong": ("Just now", "방금", "たった今", "刚刚", "À l'instant"),
    "{0} phút trước": ("{0} min ago", "{0}분 전", "{0}分前", "{0} 分钟前", "il y a {0} min"),
    "{0} giờ trước": ("{0} h ago", "{0}시간 전", "{0}時間前", "{0} 小时前", "il y a {0} h"),
    "{0} ngày trước": ("{0} days ago", "{0}일 전", "{0}日前", "{0} 天前", "il y a {0} jours"),
    # Mức ngập
    "An toàn": ("Safe", "안전", "安全", "安全", "Sûr"),
    "Nhẹ": ("Light", "약함", "軽度", "轻度", "Faible"),
    "Cảnh báo": ("Warning", "경고", "警告", "警告", "Alerte"),
    "Nguy hiểm": ("Danger", "위험", "危険", "危险", "Danger"),
    "Ngập sâu": ("Deep flooding", "깊은 침수", "深い浸水", "严重积水", "Inondation profonde"),
    "Ngập nhẹ": ("Shallow flooding", "얕은 침수", "軽い浸水", "轻微积水", "Inondation légère"),
    "Làm mới": ("Refresh", "새로 고침", "更新", "刷新", "Actualiser"),
    "Khu vực": ("Area", "지역", "地域", "区域", "Zone"),
    "Nguồn dữ liệu": ("Data source", "데이터 출처", "データソース", "数据来源", "Source des données"),
}

_VI_CHARS = re.compile(r"[À-ÃÈ-ÊÌÍÒ-ÕÙÚÝà-ãè-êìíò-õùúýĂăĐđĨĩŨũƠơƯưẠ-ỹ]")
_NUM = re.compile(r"(?<![{\d])\d+(?:[.,]\d+)*(?![\d}])")
_LEAD = re.compile(r"^(?:\s|:[a-z_]+/[a-z_0-9]+:|[^\w(\[{«\"“'*_~`])+", re.UNICODE)
_TRAIL = re.compile(r"(?:\s|[^\w)\]}»\"”'.:!?…%*_~`])+$", re.UNICODE)
_TAG_SPLIT = re.compile(r"(<[^>]*>)")
_INLINE_TAG = re.compile(r"^<\s*/?\s*(b|strong|i|em|u|small)\s*>$", re.IGNORECASE)
_SKIP_TAGS = ("style", "script", "code", "pre")

_CACHE_PATH = Path(os.environ.get(
    "FLOODAWARE_I18N_CACHE",
    str(Path(__file__).resolve().parents[2] / "data" / "cache" / "ui_i18n.json"),
))
_LOCK = threading.Lock()
_CACHE: Dict[str, Dict[str, str]] = {}
_CACHE_LOADED = False
_PENDING: Dict[str, Dict[str, str]] = {}  # lang -> {câu mẫu: một câu thật có số}
_FAILED: Dict[str, Set[str]] = {}
_BULK_TIMEOUT_S = 25.0
_BULK_CHUNK = 40


# ------------------------------------------------------------------ bộ nhớ đệm
def _load_cache() -> None:
    global _CACHE_LOADED
    if _CACHE_LOADED:
        return
    _CACHE_LOADED = True
    try:
        data = json.loads(_CACHE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for lang, table in data.items():
                if isinstance(table, dict):
                    _CACHE.setdefault(lang, {}).update({str(k): str(v) for k, v in table.items()})
    except Exception:
        pass


def _save_cache() -> None:
    try:
        _CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _CACHE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(_CACHE, ensure_ascii=False, indent=0), encoding="utf-8")
        tmp.replace(_CACHE_PATH)
    except Exception:
        pass


# ------------------------------------------------------------------ ngôn ngữ đang chọn
def current_lang() -> str:
    try:
        import streamlit as st

        return str(st.session_state.get("ui_lang", DEFAULT_LANG) or DEFAULT_LANG).strip().lower()
    except Exception:
        return DEFAULT_LANG


def _norm_lang(lang: Optional[str]) -> str:
    return (lang or current_lang() or DEFAULT_LANG).strip().lower()


# ------------------------------------------------------------------ dịch một chuỗi
def _split(text: str) -> Tuple[str, str, str]:
    lead = _LEAD.match(text)
    start = lead.end() if lead else 0
    trail = _TRAIL.search(text, start)
    end = trail.start() if trail else len(text)
    return text[:start], text[start:end], text[end:]


def _template(core: str) -> Tuple[str, List[str]]:
    nums: List[str] = []

    def _sub(m: "re.Match[str]") -> str:
        nums.append(m.group(0))
        return "{%d}" % (len(nums) - 1)

    return _NUM.sub(_sub, core), nums


def _fill(template: str, nums: List[str]) -> Optional[str]:
    out = template
    for i, n in enumerate(nums):
        ph = "{%d}" % i
        if ph not in out:
            return None
        out = out.replace(ph, n)
    return out


def _to_template(translated: str, nums: List[str]) -> Optional[str]:
    """Đổi các số trong bản dịch về {0}, {1}… theo đúng thứ tự xuất hiện trong câu gốc."""
    out = translated.strip()
    if not out:
        return None
    pos = 0
    for i, n in enumerate(nums):
        idx = out.find(n, pos)
        if idx < 0:
            idx = out.find(n)
            if idx < 0:
                return None
        ph = "{%d}" % i
        out = out[:idx] + ph + out[idx + len(n):]
        pos = idx + len(ph)
    return out


def _build_static() -> Dict[str, Dict[str, str]]:
    """Khóa có số (VD "Bản đồ 3D đô thị") được đổi về dạng mẫu "Bản đồ {0}D đô thị" như khi tra cứu."""
    table: Dict[str, Dict[str, str]] = {}
    for vi, values in _S.items():
        template, nums = _template(vi)
        row = {}
        for lang, value in zip(LANG_ORDER, values):
            for i, n in enumerate(nums):
                pass
            row[lang] = _to_template(value, nums) or value
        table[template] = row
    return table


STATIC_TRANSLATIONS: Dict[str, Dict[str, str]] = _build_static()


def _merge_english() -> None:
    """Gộp bản dịch tiếng Anh viết sẵn (i18n_en.py): tiếng Anh chạy ngoại tuyến, không phụ thuộc Google."""
    from src.ui.i18n_en import EN, EN_REAL

    for vi, en in EN.items():  # khóa đã ở dạng mẫu {i}, dùng nguyên
        STATIC_TRANSLATIONS.setdefault(vi, {})["en"] = en
    for vi, en in EN_REAL.items():  # câu viết dạng thật: đổi số về {i} như _build_static
        core = _split(vi)[1]
        template, nums = _template(core)
        STATIC_TRANSLATIONS.setdefault(template, {})["en"] = _to_template(_split(en)[1], nums) or en


_merge_english()

# Câu dài viết tự do (VD câu trả lời của trợ lý AI) mới cần máy dịch; nhãn ngắn, tên đường, địa danh thì giữ nguyên
# thay vì đưa Google dịch (dịch tên riêng làm sai nghĩa và gây độ trễ khi đổi ngôn ngữ).
_FREE_TEXT_WORDS = frozenset(
    "và là có của không được đến từ trong khi cho với các một này bị nên hoặc để tại ở đang sẽ nhưng nếu thì rất".split()
)


def _is_free_text(core: str) -> bool:
    words = core.lower().split()
    return len(words) >= 5 and any(w.strip(".,;:!?()") in _FREE_TEXT_WORDS for w in words)


def needs_translation(text: Any) -> bool:
    return isinstance(text, str) and bool(_VI_CHARS.search(text)) and "://" not in text


def lookup(template: str, lang: str) -> Optional[str]:
    """Bản dịch của một câu mẫu (đã thay số bằng {i}); None nếu chưa có."""
    static = STATIC_TRANSLATIONS.get(template)
    if static and lang in static:
        return static[lang]
    _load_cache()
    return _CACHE.get(lang, {}).get(template)


_EN_VEHICLE_PHRASES = {
    "xe tay ga": "scooter",
    "xe ga": "scooter",
    "xe số": "motorbike",
    "ô tô": "car",
}
_EN_RAIN_PHRASES = {
    "mưa tự động theo open-meteo": "auto rain via Open-Meteo",
    "mưa lớn": "heavy rain",
    "mưa rất to": "very heavy rain",
    "mưa vừa": "moderate rain",
    "mưa nhỏ": "light rain",
    "khô ráo": "dry",
    "không mưa": "no rain",
}
_EN_TURN_VERBS = {
    "đi thẳng theo": "go straight on",
    "rẽ trái vào": "turn left onto",
    "rẽ phải vào": "turn right onto",
    "tiếp tục theo": "continue along",
    "quay đầu tại": "make a U-turn at",
}


def _translate_en_dynamic(core: str) -> Optional[str]:
    """Dịch ngoại tuyến các mẫu câu động có chứa tên đường/địa điểm/nhãn ngôn ngữ sang tiếng Anh."""
    if "**" in core:
        plain = core.replace("**", "")
        if plain != core:
            translated_plain = t(plain, "en")
            if translated_plain != plain:
                return translated_plain

    m = re.match(r"^Tuyến đã nhớ:\s*(.+)$", core)
    if m:
        return f"Saved route: {m.group(1)}"

    m = re.match(r"^Bản dịch\s*\((.+)\)$", core)
    if m:
        return f"Translation ({m.group(1)})"

    m = re.match(r"^Xem Dự báo (\d+) ngày\s*·\s*(.+)$", core)
    if m:
        area = m.group(2).strip()
        area_en = "Whole area" if area == "Toàn khu" else area
        return f"View {m.group(1)}-day forecast · {area_en}"

    m = re.match(r"^(.+?)\s*·\s*(theo tên đường|đúng đoạn đường|từ tài khoản đồng bộ)$", core)
    if m:
        left_en = t(m.group(1).strip(), "en")
        right_en = t(m.group(2).strip(), "en")
        return f"{left_en} · {right_en}"

    m = re.match(
        r"^(⚠️\s*Chỉ để tham khảo:[^.]+\.\s*)?Từ (.+?) đến (.+?):\s*"
        r"tuyến ngắn nhất (\d+(?:[.,]\d+)?)\s*m cũng là tuyến ít rủi ro nhất, không cần đi vòng\.\s*"
        r"Đây là ước lượng, không đảm bảo không ngập\.?$",
        core,
    )
    if m:
        lead_vi, orig, dest, dist = m.group(1), m.group(2), m.group(3), m.group(4)
        lead_en = ""
        if lead_vi:
            lead_en = (
                "⚠️ Reference only: route has segments above the model threshold. "
                if "vượt ngưỡng" in lead_vi
                else "⚠️ Reference only: route threshold not confirmed. "
            )
        return (
            f"{lead_en}From {orig} to {dest}: the shortest route ({dist} m) is also the lowest-risk route, "
            "no detour needed. This is an estimate and does not guarantee flood-free travel."
        )

    m = re.match(r"^Từ (.+?) đến (.+?)([:.])$", core)
    if m:
        return f"From {m.group(1)} to {m.group(2)}{m.group(3)}"

    m = re.match(r"^Tìm đường:\s*(.+?)\s*[→➔]\s*(.+?)\s*\((.+)\)$", core)
    if m:
        orig, dest, meta = m.group(1), m.group(2), m.group(3)
        parts_en = []
        for chunk in meta.split(","):
            c_strip = chunk.strip()
            tide_tail = ""
            m_tide = re.search(r"\(\s*kèm triều cường Phú An\s+([^)]+)\)\s*$", c_strip, re.I)
            if m_tide:
                tide_val = re.sub(r"(\d)m$", r"\1 m", m_tide.group(1).strip())
                tide_tail = f" (with Phu An high tide {tide_val})"
                c_strip = c_strip[:m_tide.start()].strip()
            c_low = c_strip.lower()
            if c_low.startswith("trời "):
                c_low = c_low[5:].strip()
            translated_part = _EN_VEHICLE_PHRASES.get(c_low) or _EN_RAIN_PHRASES.get(c_low) or c_strip
            parts_en.append(f"{translated_part}{tide_tail}")
        return f"Find route: {orig} → {dest} ({', '.join(parts_en)})"

    m = re.match(r"^Đường (.+?) có những điểm ngập lịch sử nào và nguyên nhân gì\??$", core)
    if m:
        return f"What historical flood spots and causes are on {m.group(1)}?"

    m = re.match(r"^(.+?) có những điểm ngập lịch sử nào và hình ảnh quá khứ ra sao\??$", core)
    if m:
        return f"What historical flood spots and past photos exist in {m.group(1)}?"

    m = re.match(
        r"^((?:\d+\.\s*)?(?:[^\w\s]+\s*)?)Chặng (\d+):\s*Từ (.+?),\s*(đi thẳng theo|rẽ trái vào|rẽ phải vào|tiếp tục theo|quay đầu tại)\s+"
        r"(.+?)\s*\((\d+(?:[.,]\d+)?\s*m)(?:\s*[–-]\s*([^)]+))?\)\s*→\s*Đến (.+?)\.?$",
        core,
    )
    if m:
        prefix, step_n, start_lbl, verb_vi, road_lbl, dist_lbl, note_vi, end_lbl = m.groups()
        verb_en = _EN_TURN_VERBS.get(verb_vi, verb_vi)
        if note_vi:
            note_en = t(note_vi.strip(), "en")
            paren = f"({dist_lbl} – {note_en})"
        else:
            paren = f"({dist_lbl})"
        return f"{prefix}Step {step_n}: From {start_lbl}, {verb_en} {road_lbl} {paren} → Arrive at {end_lbl}."

    m = re.match(
        r"^Mưa (\d+(?:[.,]\d+)?)\s*mm/giờ\s*\(([^)]+)\)\s*lúc\s+(.+?)\s+tại điểm giữa tuyến\.\s*(.*)$",
        core,
    )
    if m:
        mm_val, rain_lbl, time_lbl, rest = m.groups()
        rain_en = _EN_RAIN_PHRASES.get(rain_lbl.strip().lower(), rain_lbl.strip())
        rest_en = rest.strip()
        if "không ghi nhận mưa tại điểm mẫu" in rest_en:
            rest_en = "Open-Meteo estimate/forecast: no rain recorded at the sample point, not a street-level sensor reading. Source: Open-Meteo."
        elif rest_en:
            rest_en = t(rest_en, "en")
        tail = f" {rest_en}" if rest_en else ""
        return f"Rain {mm_val} mm/h ({rain_en}) at {time_lbl} at the route midpoint.{tail}"

    m = re.match(
        r"^(Không mưa|Mưa nhỏ|Mưa vừa|Mưa lớn)\s*\(hệ số ([^)]+)\):\s*"
        r"mỗi đoạn lấy độ trũng của mặt đường × ([^×]+) × ([^;]+);\s*(.+)\.$",
        core,
    )
    if m:
        rain_lbl, g1, mult_val, g2, tide_clause = m.groups()
        rain_en_map = {
            "Không mưa": "No rain",
            "Mưa nhỏ": "Light rain",
            "Mưa vừa": "Moderate rain",
            "Mưa lớn": "Heavy rain",
        }
        rain_en = rain_en_map.get(rain_lbl, rain_lbl)
        m_high = re.match(
            r"^triều Phú An ([^ ]+) m,\s*cao hơn mức ([^ ]+) m nên cộng thêm khoảng (\d+(?:[.,]\d+)?) cm nước$",
            tide_clause,
        )
        m_low = re.match(
            r"^triều Phú An ([^ ]+) m,\s*chưa tới ([^ ]+) m nên chưa cộng nước triều$",
            tide_clause,
        )
        if m_high:
            tide_en = (
                f"Phu An tide {m_high.group(1)} m, above {m_high.group(2)} m so about "
                f"{m_high.group(3)} cm of tidal water is added"
            )
        elif m_low:
            tide_en = f"Phu An tide {m_low.group(1)} m, below {m_low.group(2)} m so no tidal water is added"
        elif "không có số triều cho giờ đi" in tide_clause:
            tide_en = "no tide figure for the departure time, so tidal water is not added"
        else:
            tide_en = tide_clause
        return (
            f"{rain_en} (factor {g1}): each segment uses road depression × {mult_val.strip()} × {g2.strip()}; "
            f"{tide_en}."
        )

    return None


def t(text: Any, lang: Optional[str] = None) -> Any:
    """Dịch một nhãn giao diện. Giữ nguyên biểu tượng đầu câu, số, và chữ không phải tiếng Việt."""
    lang = _norm_lang(lang)
    if lang == DEFAULT_LANG or not isinstance(text, str) or not text.strip():
        return text
    lead, core, trail = _split(text)
    template, nums = _template(core)
    if template not in STATIC_TRANSLATIONS and not needs_translation(core):
        return text
    found = lookup(template, lang)
    if found is not None:
        filled = _fill(found, nums)
        if filled is not None:
            return f"{lead}{filled}{trail}"
    if lang == "en":
        dyn = _translate_en_dynamic(core)
        if dyn is not None:
            return f"{lead}{dyn}{trail}"
    if lang == "en" and not _is_free_text(core):
        return text  # tiếng Anh: chỉ dịch tự động câu dài, còn lại đã có bản dịch viết sẵn
    with _LOCK:
        if template not in _FAILED.get(lang, set()):
            _PENDING.setdefault(lang, {}).setdefault(template, core)
    return text


def t_html(markup: Any, lang: Optional[str] = None) -> Any:
    """Dịch phần chữ giữa các thẻ HTML/Markdown, không đụng vào thẻ, CSS, script, mã."""
    lang = _norm_lang(lang)
    # Không dùng needs_translation ở đây: nó loại cả khối có "://" — một đường dẫn trong bài báo dẫn chứng của khung chat
    # làm cả đoạn hội thoại giữ nguyên tiếng Việt. Từng đoạn chữ bên dưới tự được kiểm tra riêng.
    if lang == DEFAULT_LANG or not isinstance(markup, str) or not _VI_CHARS.search(markup):
        return markup
    if "<" not in markup:
        return _t_block(markup, lang)
    parts = _merge_inline_runs(_TAG_SPLIT.split(markup), lang)
    skip_depth = 0
    for i, part in enumerate(parts):
        if i % 2 == 1:  # thẻ
            m = re.match(r"<\s*(/)?\s*([a-zA-Z0-9]+)", part)
            if m and m.group(2).lower() in _SKIP_TAGS and not part.rstrip().endswith("/>"):
                skip_depth += -1 if m.group(1) else 1
                skip_depth = max(skip_depth, 0)
            elif m and not m.group(1):
                parts[i] = _t_attrs(part, lang)
            continue
        if skip_depth or not _VI_CHARS.search(part):
            continue
        raw = _html.unescape(part)
        translated = _t_block(raw, lang)
        if translated != raw:
            parts[i] = _html.escape(translated, quote=False)
    return "".join(parts)


def _merge_inline_runs(parts: List[str], lang: str) -> List[str]:
    """Câu bị cắt bởi <b>, <i>… được dịch nguyên câu (bỏ định dạng đậm/nghiêng trong câu đó)
    thay vì dịch rời từng mảnh, để bản dịch đúng ngữ pháp."""
    out: List[str] = []
    i = 0
    n = len(parts)
    while i < n:
        if i % 2 == 1 or not _has_inline_after(parts, i):
            out.append(parts[i])
            i += 1
            continue
        j = i
        while j + 2 < n and _INLINE_TAG.match(parts[j + 1].strip()):
            j += 2
        run = parts[i:j + 1]
        plain = _html.unescape("".join(run[0::2]))
        if j > i and needs_translation(plain) and "\n" not in plain.strip():
            lead_ws = plain[: len(plain) - len(plain.lstrip())]
            trail_ws = plain[len(plain.rstrip()):]
            translated = t(plain.strip(), lang)
            if translated != plain.strip():
                merged = lead_ws + _html.escape(translated, quote=False) + trail_ws
                out.append(merged)
                out.extend(["", ""] * ((j - i) // 2))  # giữ chẵn/lẻ: phần tử lẻ vẫn là thẻ
                i = j + 1
                continue
            out.extend(run)
            i = j + 1
            continue
        out.append(parts[i])
        i += 1
    return out


def _has_inline_after(parts: List[str], i: int) -> bool:
    return i + 1 < len(parts) and bool(_INLINE_TAG.match(parts[i + 1].strip()))


def _t_attrs(tag: str, lang: str) -> str:
    def _sub(m: "re.Match[str]") -> str:
        value = _html.unescape(m.group(3))
        new = t(value, lang)
        return m.group(0) if new == value else f'{m.group(1)}={m.group(2)}{_html.escape(new)}{m.group(2)}'

    return re.sub(r'\b(title|aria-label|placeholder|alt)=(["\'])(.*?)\2', _sub, tag)


_URL = re.compile(r"(https?://[^\s)\]>\"']+)")


def _t_line(line: str, lang: str) -> str:
    if "://" not in line:
        return t(line, lang)
    if "](" in line:  # liên kết Markdown: giữ nguyên để không phá cú pháp
        return line
    return "".join(piece if i % 2 else t(piece, lang) for i, piece in enumerate(_URL.split(line)))


def _t_block(text: str, lang: str) -> str:
    """Dịch từng dòng (giữ xuống dòng và dấu đầu dòng Markdown, giữ nguyên đường dẫn)."""
    if "\n" not in text:
        return _t_line(text, lang)
    return "\n".join(_t_line(line, lang) for line in text.split("\n"))


# ------------------------------------------------------------------ dịch hàng loạt các chữ còn thiếu
def pending_count(lang: Optional[str] = None) -> int:
    return len(_PENDING.get(_norm_lang(lang), ()))


def flush_pending(lang: Optional[str] = None, translate_fn: Optional[Callable[[List[str], str], List[str]]] = None) -> int:
    """Dịch một lượt các chữ chưa có bản dịch; trả về số bản dịch mới thu được."""
    lang = _norm_lang(lang)
    if lang == DEFAULT_LANG:
        return 0
    with _LOCK:
        pending = _PENDING.pop(lang, {})
    todo = sorted(pending)
    if not todo:
        return 0
    # Gửi câu thật (có số) cho máy dịch rồi đổi số về {i}: số giữ nguyên qua bản dịch tốt hơn "{0}".
    samples = [pending[k] for k in todo]
    if translate_fn is None:
        from src.ui.translate_service import translate_bulk

        def translate_fn(items: List[str], dest: str) -> List[str]:
            return translate_bulk(items, dest_lang=dest, src_lang="vi")

    done: List[str] = []  # giữ các phần đã dịch xong nếu mạng chậm, hết giờ chờ
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    try:
        def _run() -> None:
            for i in range(0, len(samples), _BULK_CHUNK):
                done.extend(translate_fn(samples[i:i + _BULK_CHUNK], lang))

        pool.submit(_run).result(timeout=_BULK_TIMEOUT_S)
    except Exception:
        pass
    finally:
        pool.shutdown(wait=False)
    results = list(done)

    new = 0
    _load_cache()
    with _LOCK:
        table = _CACHE.setdefault(lang, {})
        for src, sample, dst in zip(todo, samples, results):
            translated = _to_template(dst, _template(sample)[1]) if isinstance(dst, str) and dst != sample else None
            if translated:
                table[src] = translated
                new += 1
            else:
                _FAILED.setdefault(lang, set()).add(src)
        for src in todo[len(results):]:  # chưa kịp dịch: thử lại ở lượt sau
            _PENDING.setdefault(lang, {}).setdefault(src, pending[src])
    if new:
        _save_cache()
    return new


# ------------------------------------------------------------------ bọc hàm Streamlit
_TEXT_FUNCS = ("markdown", "caption", "title", "header", "subheader", "text", "info", "warning", "error", "success", "toast")
_LABEL_FUNCS = (
    "button", "link_button", "download_button", "form_submit_button", "checkbox", "toggle", "text_input",
    "text_area", "number_input", "slider", "select_slider", "date_input", "time_input", "selectbox", "radio",
    "multiselect", "expander", "popover", "file_uploader", "color_picker", "pills", "segmented_control",
)
_NO_TRANSLATE_KEYS = {"ui_lang"}
_MAX_TRANSLATED_OPTIONS = 60
_CHOICE_FUNCS = ("selectbox", "radio", "multiselect", "pills", "segmented_control", "select_slider")


def _split_self(args: tuple, has_self: bool) -> Tuple[tuple, tuple]:
    return (args[:1], args[1:]) if has_self else ((), args)


def _wrap_text(fn: Callable, has_self: bool = False) -> Callable:
    @functools.wraps(fn)
    def wrapper(*all_args: Any, **kwargs: Any) -> Any:
        lang = current_lang()
        if lang == DEFAULT_LANG:
            return fn(*all_args, **kwargs)
        self_arg, args = _split_self(all_args, has_self)
        if args and isinstance(args[0], str):
            args = (t_html(args[0], lang),) + tuple(args[1:])
        elif isinstance(kwargs.get("body"), str):
            kwargs["body"] = t_html(kwargs["body"], lang)
        if isinstance(kwargs.get("help"), str):
            kwargs["help"] = t(kwargs["help"], lang)
        return fn(*self_arg, *args, **kwargs)

    wrapper._fa_i18n = True  # type: ignore[attr-defined]
    return wrapper


def _keep_choice_after_language_change(kwargs: Dict[str, Any], args: tuple, lang: str, fn_name: str = "radio") -> None:
    """Nút chọn dạng radio nhớ lựa chọn theo chữ hiển thị; khi đổi ngôn ngữ chữ đổi nên trình duyệt bỏ chọn
    (thanh tab không còn tab nào sáng). Xóa trạng thái cũ và chọn lại đúng mục để radio vẽ lại theo ngôn ngữ mới."""
    key = kwargs.get("key")
    if not key:
        return
    try:
        import streamlit as st

        ss = st.session_state
        marker = f"_i18n_lang_of_{key}"
        previous = ss.get(marker)
        ss[marker] = lang
        if previous is None or previous == lang:
            return
        if key not in ss:
            # Ô chọn chưa được người dùng đụng tới thì Streamlit chưa lưu giá trị vào session_state: gán giá trị
            # mặc định (mục đang được chọn theo `index`) để trình duyệt vẽ lại chữ theo ngôn ngữ mới.
            options = kwargs.get("options", args[1] if len(args) > 1 else None)
            index = kwargs.get("index", args[2] if len(args) > 2 else 0)
            if fn_name in ("selectbox", "radio") and isinstance(options, (list, tuple)) and isinstance(index, int) and 0 <= index < len(options):
                ss[key] = options[index]
                kwargs.pop("index", None)
            return
        saved = ss[key]
        del ss[key]
        ss[key] = saved  # gán lại qua Session State để trình duyệt nhận lựa chọn mới
        kwargs.pop("index", None)  # tránh cảnh báo vừa có index vừa có giá trị gán sẵn
    except Exception:
        pass


def _wrap_label(fn: Callable, has_self: bool = False) -> Callable:
    # Mọi ô chọn (sổ xuống, radio, pills...) nhớ chữ đang hiển thị: đổi ngôn ngữ phải ép vẽ lại chữ của mục đã chọn.
    is_radio = getattr(fn, "__name__", "") in _CHOICE_FUNCS

    @functools.wraps(fn)
    def wrapper(*all_args: Any, **kwargs: Any) -> Any:
        lang = current_lang()
        if is_radio and kwargs.get("key") not in _NO_TRANSLATE_KEYS:
            _keep_choice_after_language_change(kwargs, _split_self(all_args, has_self)[1], lang, getattr(fn, "__name__", "radio"))
        if lang == DEFAULT_LANG or kwargs.get("key") in _NO_TRANSLATE_KEYS:
            return fn(*all_args, **kwargs)
        self_arg, args = _split_self(all_args, has_self)
        if args and isinstance(args[0], str):
            args = (t(args[0], lang),) + tuple(args[1:])
        elif isinstance(kwargs.get("label"), str):
            kwargs["label"] = t(kwargs["label"], lang)
        for name in ("help", "placeholder"):
            if isinstance(kwargs.get(name), str):
                kwargs[name] = t(kwargs[name], lang)
        fmt = kwargs.get("format_func")
        options = kwargs.get("options", args[1] if len(args) > 1 else None)
        if fmt is None and len(args) < 4 and getattr(fn, "__name__", "") in _CHOICE_FUNCS and isinstance(options, (list, tuple)) \
                and len(options) <= _MAX_TRANSLATED_OPTIONS and any(isinstance(o, str) for o in options):
            # lựa chọn dạng chữ không có format_func: chỉ đổi chữ hiển thị, giá trị trả về vẫn là bản gốc tiếng Việt
            kwargs["format_func"] = lambda opt: t(opt, lang) if isinstance(opt, str) else opt
        elif callable(fmt):
            try:
                n_opts = len(options) if options is not None else 0
            except TypeError:
                n_opts = 0
            if n_opts <= _MAX_TRANSLATED_OPTIONS:
                kwargs["format_func"] = lambda opt, _f=fmt: t(_f(opt), lang)
        return fn(*self_arg, *args, **kwargs)

    wrapper._fa_i18n = True  # type: ignore[attr-defined]
    return wrapper


def _wrap_tabs(fn: Callable, has_self: bool = False) -> Callable:
    @functools.wraps(fn)
    def wrapper(*all_args: Any, **kwargs: Any) -> Any:
        self_arg, args = _split_self(all_args, has_self)
        lang = current_lang()
        if lang != DEFAULT_LANG and args and isinstance(args[0], (list, tuple)):
            args = ([t(x, lang) for x in args[0]],) + tuple(args[1:])
        return fn(*self_arg, *args, **kwargs)

    wrapper._fa_i18n = True  # type: ignore[attr-defined]
    return wrapper


def _wrap_chat_input(fn: Callable, has_self: bool = False) -> Callable:
    @functools.wraps(fn)
    def wrapper(*all_args: Any, **kwargs: Any) -> Any:
        self_arg, args = _split_self(all_args, has_self)
        lang = current_lang()
        if lang != DEFAULT_LANG:
            if args and isinstance(args[0], str):
                args = (t(args[0], lang),) + tuple(args[1:])
            elif isinstance(kwargs.get("placeholder"), str):
                kwargs["placeholder"] = t(kwargs["placeholder"], lang)
        return fn(*self_arg, *args, **kwargs)

    wrapper._fa_i18n = True  # type: ignore[attr-defined]
    return wrapper


def translate_figure(fig: Any, lang: Optional[str] = None) -> Any:
    """Bản sao biểu đồ Plotly với tiêu đề, trục, chú giải, ghi chú đã dịch (không sửa hình gốc)."""
    lang = _norm_lang(lang)
    if lang == DEFAULT_LANG or fig is None:
        return fig
    try:
        new_fig = copy.deepcopy(fig)
        layout = new_fig.layout

        def _title(obj: Any) -> None:
            title = getattr(obj, "title", None)
            if title is not None and isinstance(getattr(title, "text", None), str):
                title.text = t_html(title.text, lang)

        _title(layout)
        for name in dir(layout):
            if name.startswith(("xaxis", "yaxis")) or name == "legend":
                try:
                    _title(getattr(layout, name))
                except Exception:
                    pass
        scene = getattr(layout, "scene", None)
        if scene is not None:
            for ax in ("xaxis", "yaxis", "zaxis"):
                try:
                    _title(getattr(scene, ax))
                except Exception:
                    pass
        for ann in getattr(layout, "annotations", ()) or ():
            if isinstance(getattr(ann, "text", None), str):
                ann.text = t_html(ann.text, lang)
        for shape in getattr(layout, "shapes", ()) or ():
            label = getattr(shape, "label", None)
            if label is not None and isinstance(getattr(label, "text", None), str):
                label.text = t_html(label.text, lang)
        for trace in new_fig.data:
            if isinstance(getattr(trace, "name", None), str):
                trace.name = t_html(trace.name, lang)
            marker = getattr(trace, "marker", None)
            colorbar = getattr(marker, "colorbar", None) if marker is not None else None
            if colorbar is not None:
                _title(colorbar)
            if isinstance(getattr(trace, "text", None), str):
                trace.text = t_html(trace.text, lang)
        return new_fig
    except Exception:
        return fig


def _wrap_plotly(fn: Callable, has_self: bool = False) -> Callable:
    @functools.wraps(fn)
    def wrapper(*all_args: Any, **kwargs: Any) -> Any:
        self_arg, args = _split_self(all_args, has_self)
        lang = current_lang()
        if lang != DEFAULT_LANG:
            if args:
                args = (translate_figure(args[0], lang),) + tuple(args[1:])
            elif "figure_or_data" in kwargs:
                kwargs["figure_or_data"] = translate_figure(kwargs["figure_or_data"], lang)
        return fn(*self_arg, *args, **kwargs)

    wrapper._fa_i18n = True  # type: ignore[attr-defined]
    return wrapper


_WRAPPERS = (
    [(name, _wrap_text) for name in _TEXT_FUNCS]
    + [(name, _wrap_label) for name in _LABEL_FUNCS]
    + [("tabs", _wrap_tabs), ("chat_input", _wrap_chat_input), ("plotly_chart", _wrap_plotly)]
)


def install_ui_translation(st_module: Any = None) -> None:
    """Bọc các hàm hiển thị của Streamlit (gọi nhiều lần vẫn chỉ bọc một lần)."""
    if st_module is None:
        import streamlit as st_module  # type: ignore[no-redef]
    from streamlit.delta_generator import DeltaGenerator

    for name, make in _WRAPPERS:
        for owner in (st_module, DeltaGenerator):
            fn = getattr(owner, name, None)
            if fn is None or getattr(fn, "_fa_i18n", False):
                continue
            setattr(owner, name, make(fn, owner is DeltaGenerator))


def finish_run(st_module: Any = None, max_reruns: int = 2) -> None:
    """Cuối mỗi lượt chạy: dịch các chữ còn thiếu rồi vẽ lại trang một lần để hiện bản dịch."""
    lang = current_lang()
    if lang == DEFAULT_LANG:
        return
    if st_module is None:
        import streamlit as st_module  # type: ignore[no-redef]
    if not pending_count(lang):
        st_module.session_state["_i18n_reruns"] = 0
        return
    new = flush_pending(lang)
    reruns = int(st_module.session_state.get("_i18n_reruns", 0))
    if new and reruns < max_reruns:
        st_module.session_state["_i18n_reruns"] = reruns + 1
        st_module.rerun()
    st_module.session_state["_i18n_reruns"] = 0
