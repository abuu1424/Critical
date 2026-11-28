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
