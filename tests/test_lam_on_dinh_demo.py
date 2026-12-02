"""Kiểm tra độ ổn định giao diện cho buổi demo: chạy app.py thật với dữ liệu thật, KHÔNG có mạng.

conftest.py chặn mọi kết nối ra ngoài, nên đây chính là tình huống wifi hội trường hỏng. Yêu cầu:
- cả 4 tab vẽ hết trang, không có traceback đỏ;
- lớp bảo vệ `render_safely` không phải che lỗi nào (`ui_render_errors` rỗng);
- luồng demo chính (nút "Thử nhanh") tìm ra tuyến.
"""

import shutil
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src.ui import safe_render
from src.ui.safe_render import ERRORS_KEY, render_safely

ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "app.py"
PROCESSED = ROOT / "data" / "processed"
PAGES = ("PAGE_MAP", "PAGE_AI_REPORT", "PAGE_HYDROLOGY", "PAGE_WEATHER")
DISCLAIMER = "không đảm bảo 100%"

pytestmark = pytest.mark.skipif(
    not (PROCESSED / "flood_route.db").exists(), reason="cần data/processed/flood_route.db của repo"
)


@pytest.fixture(scope="module")
def demo_data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Bản sao data/processed trong thư mục tạm (conftest chỉ cho mở SQLite ở thư mục tạm)."""
    root = tmp_path_factory.mktemp("demo-data")
    dest = root / "data" / "processed"
    dest.mkdir(parents=True)
    for name in ("flood_route.db", "road_graph_q7.graphml", "road_graph_q7_subdivided.graphml"):
        if (PROCESSED / name).exists():
            shutil.copy2(PROCESSED / name, dest / name)
    return root


@pytest.fixture
def demo_app(demo_data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    monkeypatch.chdir(demo_data_dir)
    app = AppTest.from_file(str(APP_PATH), default_timeout=240)
    app.run()
    return app


def _assert_clean(app: AppTest) -> None:
    assert not app.exception, [e.value for e in app.exception]
    errors = app.session_state[ERRORS_KEY] if ERRORS_KEY in app.session_state else []
    assert not errors, errors
    assert any(DISCLAIMER in m.value for m in app.markdown), "trang dừng vẽ giữa chừng"


@pytest.mark.parametrize("page", PAGES)
def test_moi_tab_mo_duoc_khi_mat_mang(demo_app: AppTest, page: str) -> None:
    _assert_clean(demo_app)
    if page != "PAGE_MAP":
        demo_app.radio(key="ui_top_page_nav").set_value(page).run()
    _assert_clean(demo_app)


def test_nut_thu_nhanh_tim_ra_tuyen_khi_mat_mang(demo_app: AppTest) -> None:
    demo_app.button(key="btn_quick_demo").click().run()
    _assert_clean(demo_app)
    trace = demo_app.session_state["last_trace"]
    assert trace is not None and trace.computation is not None


def test_doi_sang_tieng_anh_khong_loi(demo_app: AppTest) -> None:
    demo_app.selectbox(key="ui_lang").select("en").run()
    assert not demo_app.exception, [e.value for e in demo_app.exception]


# ---------------------------------------------------------------- lớp bảo vệ render_safely
class _FakeSt:
    def __init__(self) -> None:
        self.session_state: dict = {}
        self.warnings: list = []

    def warning(self, body: str, **_kwargs: object) -> None:
        self.warnings.append(body)


def test_render_safely_hien_thong_bao_va_ghi_loi() -> None:
    fake = _FakeSt()

    def boom() -> None:
        raise RuntimeError("tile server down")

    assert render_safely("Khung bản đồ", boom, st_module=fake) is None
    assert fake.warnings == [safe_render.FRIENDLY_MESSAGE]
    assert fake.session_state[ERRORS_KEY] == ["Khung bản đồ: RuntimeError: tile server down"]


def test_render_safely_tra_ket_qua_va_khong_chan_rerun() -> None:
    from streamlit.runtime.scriptrunner_utils.exceptions import RerunException

    fake = _FakeSt()
    assert render_safely("x", lambda a, b=0: a + b, 1, b=2, st_module=fake) == 3
    assert not fake.warnings

    def rerun() -> None:
        raise RerunException(None)

    with pytest.raises(RerunException):  # st.rerun() phải đi xuyên qua lớp bảo vệ
        render_safely("x", rerun, st_module=fake)


# ---------------------------------------------------------------- cảnh báo router có dấu, nút mẫu không bị cắt
def test_canh_bao_router_hien_co_dau_va_giu_so_lieu() -> None:
    from src.ui.router_text import accent_router_text

    raw = ("⚠️ [CẢNH BÁO RỦI RO CAO] Mua rat to co the gay ngap cuc bo tren hau het cac tuyen duong. "
           "Trieu cuong dang o muc cao (1.78m >= Bao dong II), nguy co ngap sau tai cac doan duong ven kenh.\n\nTuyến")
    out = accent_router_text(raw)
    assert "Mưa rất to có thể gây ngập cục bộ" in out
    assert "Triều cường đang ở mức cao (1.78 m, từ báo động II trở lên)" in out
    assert "Mua rat" not in out and "Trieu cuong" not in out
    assert out.endswith("\n\nTuyến")  # phần còn lại giữ nguyên
    assert accent_router_text("Câu lạ không đổi") == "Câu lạ không đổi"


def test_canh_bao_co_dau_co_ban_dich_tieng_anh() -> None:
    from src.ui import i18n

    vi = "Triều cường đang ở mức cao (1.62 m, từ báo động II trở lên), nguy cơ ngập sâu tại các đoạn đường ven kênh."
    assert "1.62 m" in i18n.t(vi, lang="en") and "tide" in i18n.t(vi, lang="en").lower()


def test_chat_hien_canh_bao_router_co_dau(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui.chat_assistant import ChatMessage
    from src.ui import liquid_glass_theme

    rendered: list = []
    monkeypatch.setattr(liquid_glass_theme.st, "markdown", lambda body, **_: rendered.append(body))
    message = ChatMessage(role="assistant", content="Mua rat to co the gay ngap cuc bo tren hau het cac tuyen duong.",
                          timestamp="09:00")
    liquid_glass_theme.render_chat_history([message], show_typing_indicator=False)
    assert "Mưa rất to" in "".join(rendered)
    assert message.content.startswith("Mua rat")  # tin nhắn đã lưu không bị đổi


def test_nut_tuyen_mau_xuong_dong_thay_vi_bi_cat() -> None:
    import inspect

    from src.ui import map_page

    src = inspect.getsource(map_page._render_presets_and_directory)
    assert 'key="btn_preset_lotte"' in src and 'key="btn_preset_kenhte"' in src
    assert 'key=f"btn_preset_scenario_{idx}"' in src
    css = (ROOT / "assets" / "ui_v2.css").read_text(encoding="utf-8")
    assert '[class*="st-key-btn_preset_"] button p' in css and "white-space: normal" in css


# ---------------------------------------------------------------- lượt sửa 29/11 (sau khi duyệt Chrome)
def test_the_it_ngap_khong_goi_la_de_xuat_khi_van_vuot_muc_xe() -> None:
    from unittest import mock

    from src.schemas.pipeline_schemas import VehicleType
    from src.ui import liquid_glass_theme as lgt
    from tests.test_lam_de_doc import _comp

    def cards(safe_cm: float) -> str:
        with mock.patch.object(lgt.st, "markdown") as md:
            lgt.render_route_results_cards(_comp(same=False), VehicleType.SCOOTER, short_water_cm=82.0,
                                           safe_water_cm=safe_cm)
        return " ".join(str(a) for call in md.call_args_list for a in call.args)

    over = cards(26.0)  # xe ga chịu ~15 cm
    assert "route-recommend-badge" not in over and "Chỉ tham khảo" in over
    ok = cards(5.0)
    assert 'class="route-recommend-badge">Đề xuất<' in ok and "Chỉ tham khảo" not in ok


def test_dai_ket_qua_tren_ban_do() -> None:
    from types import SimpleNamespace

    from src.schemas.pipeline_schemas import VehicleType
    from src.ui import map_page

    comp = SimpleNamespace(
        shortest_path=SimpleNamespace(total_length_m=850.0), flood_aware_path=SimpleNamespace(total_length_m=1250.0),
        risk_reduction_percent=94.1,
    )
    trace = SimpleNamespace(computation=comp, intent=SimpleNamespace(rain_level=None, tide_level=None))
    html = map_page.route_summary_html(trace, SimpleNamespace(pathfinder=None), VehicleType.SCOOTER)
    assert "Tuyến ít ngập:" in html and "1,25 km" in html and "+400 m" in html and "giảm 94%" in html
    assert "Tuyến ngắn nhất:" in html and "850 m" in html
    same = SimpleNamespace(shortest_path=comp.shortest_path, flood_aware_path=comp.shortest_path,
                           risk_reduction_percent=0.0)
    assert "cũng là tuyến ít ngập nhất" in map_page.route_summary_html(
        SimpleNamespace(computation=same, intent=trace.intent), SimpleNamespace(pathfinder=None), VehicleType.SCOOTER)


def test_bieu_do_trieu_dung_bang_lich_trieu() -> None:
    from datetime import datetime

    from src.ui.charts import build_tide_schedule_chart

    rows = [{"thoi_diem": f"2026-11-29 {h:02d}:00:00", "muc_nuoc_hon_dau": round(1.0 + h * 0.04, 2)} for h in range(24)]
    fig = build_tide_schedule_chart(rows, datetime(2026, 11, 29, 9, 30))
    # 09:30 nằm giữa 1.36 m (09:00) và 1.40 m (10:00): nội suy như thẻ "Mực triều", không làm tròn về giờ chẵn
    assert any("Bây giờ: 1.38 m" in (a.text or "") for a in fig.layout.annotations)
    assert {t.name for t in fig.data} >= {"Đã qua", "Sắp tới"}
    assert build_tide_schedule_chart([], datetime(2026, 11, 29)) is None


def test_nhan_nut_mo_nhanh_khong_emoji() -> None:
    from src.ui.ai_report_page import plain_action_label

    assert plain_action_label("🗺️ Xem lộ trình trên Bản đồ 3D") == "Xem tuyến trên bản đồ 3D"
    assert plain_action_label("🌦️ Xem Dự báo 7 ngày · Toàn khu") == "Dự báo 7 ngày · Toàn khu"


def test_chu_giao_dien_khong_con_giong_may() -> None:
    srcs = "".join((ROOT / f).read_text(encoding="utf-8") for f in (
        "src/ui/map_page.py", "src/ui/session_actions.py", "src/ui/liquid_glass_theme.py", "app.py"))
    for phrase in ("✨", "thông minh (nhấn", "🤖", "AI trực tuyến", "Trợ lý AI Tìm Đường"):
        assert phrase not in srcs, phrase


def test_bieu_tuong_khong_phu_thuoc_google_fonts() -> None:
    # Font Material tải từ Google Fonts đè lên bản Streamlit đóng gói sẵn; mất mạng thì biểu tượng thành chữ "map", "bolt".
    for css in ("assets/theme.css", "assets/ui_v2.css"):
        text = (ROOT / css).read_text(encoding="utf-8")
        assert "fonts.googleapis.com" not in text and "@import" not in text.replace("Không @import", ""), css


def test_nhan_gio_ke_hoach_chot_ngon_ngu_luc_ve() -> None:
    from datetime import datetime

    from src.ui import trip_plan_panel as panel

    now = datetime(2026, 11, 25, 9, 0)
    assert panel._hour_label("2026-11-25 14:00", now, "en") == "14:00 today"
    assert panel._hour_label("2026-11-25 14:00", now, "vi") == "14:00 hôm nay"


def test_muc_mua_tu_dong_lay_theo_mua_thuc_te(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from src.schemas.pipeline_schemas import RainLevel
    from src.ui.session_actions import resolve_auto_rain_level

    calls = []

    def fetch_light(lat: float, lon: float) -> SimpleNamespace:
        calls.append((lat, lon))
        return SimpleNamespace(rain_level=RainLevel.LIGHT)

    def fetch_fail(lat: float, lon: float) -> SimpleNamespace:
        calls.append((lat, lon))
        raise TimeoutError("mất mạng")

    fake_st = SimpleNamespace(session_state={})
    orch = SimpleNamespace(rain_service=SimpleNamespace(fetch=fetch_light))
    monkeypatch.setenv("RAIN_LIVE_ENABLED", "0")
    assert resolve_auto_rain_level(orch, st_module=fake_st) == RainLevel.MEDIUM and not calls

    monkeypatch.setenv("RAIN_LIVE_ENABLED", "1")
    assert resolve_auto_rain_level(orch, st_module=fake_st) == RainLevel.LIGHT
    assert resolve_auto_rain_level(orch, st_module=fake_st) == RainLevel.LIGHT and len(calls) == 1  # dùng cache

    fake_st.session_state.clear()
    calls.clear()
    orch = SimpleNamespace(rain_service=SimpleNamespace(fetch=fetch_fail))
    assert resolve_auto_rain_level(orch, st_module=fake_st) == RainLevel.MEDIUM
    assert resolve_auto_rain_level(orch, st_module=fake_st) == RainLevel.MEDIUM and len(calls) == 1  # không thử lại liền
