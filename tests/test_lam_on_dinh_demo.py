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
