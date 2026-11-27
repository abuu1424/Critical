"""Kiểm thử khung giải thích dữ liệu ngập."""

import shutil
from datetime import datetime
from pathlib import Path

from src.ui.flood_data_explainer import (
    build_explainer_html,
    departure_datetime,
    flood_data_summary,
    tide_coverage_warning,
    water_formula_text,
)

ROOT = Path(__file__).resolve().parents[1]


def _summary(tmp_path):
    db = tmp_path / "flood_route.db"
    shutil.copy(ROOT / "data" / "processed" / "flood_route.db", db)
    return flood_data_summary(str(db))


def test_summary_counts_come_from_database(tmp_path):
    s = _summary(tmp_path)
    assert s["segments"] and s["segments"] > 1000
    assert s["segments_with_history"] is not None and 0 < s["segments_with_history"] < s["segments"]
    assert s["flood_points"] == 100
    assert s["risk_segments"] == 23230
    assert s["roads_with_history"] and s["roads_with_history"] > 0
    assert s["reports"] is not None
    assert s["tide_start"] and s["tide_end"]


def test_summary_missing_db_does_not_crash(tmp_path):
    s = flood_data_summary(str(tmp_path / "khong_co.db"))
    assert s["segments"] is None


def test_formula_text_matches_core_model():
    txt = water_formula_text("heavy", 1.85)
    assert "× 0,25 × 2" in txt
    assert "25 cm" in txt  # (1,85 − 1,35) × 0,5 = 0,25 m
    assert "chưa cộng nước triều" in water_formula_text("none", 1.20)
    assert "chưa cộng nước triều" in water_formula_text("medium", None)


def test_explainer_says_numbers_are_estimates(tmp_path):
    out = build_explainer_html(_summary(tmp_path), "heavy", 1.85, 15.0, 60.0, 5.0)
    assert "ước tính" in out
    assert "không phải số đo" in out
    assert "~60 cm" in out and "~5 cm" in out
    assert "không phải xác suất" in out
    assert "3 báo cáo" in out
    assert "100" in out and "23.230" in out


def test_flood_history_svg_coverage():
    from src.ai.flood_history_service import FloodHistoryService

    svc = FloodHistoryService()
    records = svc.all_records()
    unique_imgs = {r.image_file for r in records if r.image_file}
    assert len(unique_imgs) == 28
    assert all((ROOT / p).exists() for p in unique_imgs)


def test_tide_warning_after_table_end():
    assert tide_coverage_warning("2026-11-20 23:00:00", datetime(2026, 11, 21, 8, 0))
    assert tide_coverage_warning("2026-11-20 23:00:00", datetime(2026, 11, 20, 17, 0)) is None
    assert tide_coverage_warning(None, datetime(2026, 11, 21)) is None


def test_departure_time_parsing():
    now = datetime(2026, 11, 20, 9, 0)
    assert departure_datetime("17:30", now) == datetime(2026, 11, 20, 17, 30)
    assert departure_datetime("2026-11-22 06:00", now) == datetime(2026, 11, 22, 6, 0)
    assert departure_datetime("now", now) == now
    assert departure_datetime(None, now) == now
