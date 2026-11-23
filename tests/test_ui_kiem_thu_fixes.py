"""Hồi quy cho các lỗi tìm thấy khi kiểm thử 300 ca (23/11/2026)."""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
from types import SimpleNamespace
from unittest import mock

import streamlit as st

from src.schemas.pipeline_schemas import ComputationResult, PathSegmentProfile, VehicleType
from src.ui.address_autocomplete import _infer_district_label
from src.ui.liquid_glass_theme import render_route_results_cards
from src.ui.maps import _routes_identical, _safe_route_label, _short_route_label
from src.ui.route_warnings import snap_gap_warnings

A = [(10.7300, 106.7000), (10.7310, 106.7010), (10.7320, 106.7020)]
B = [(10.7300, 106.7000), (10.7290, 106.7030), (10.7320, 106.7020)]


def _path(kind, coords, length, risk, nodes):
    return PathSegmentProfile(
        path_type=kind, node_ids=nodes, coordinates=coords, total_length_m=length,
        average_risk_score=risk, max_sink_depth_m=0.05,
    )


def _comp(same: bool) -> ComputationResult:
    sp = _path("shortest", A, 300.0, 0.4, [1, 2, 3])
    fp = _path("flood_aware", A if same else B, 300.0 if same else 390.0, 0.4 if same else 0.1, [1, 2, 3] if same else [1, 4, 3])
    return ComputationResult(
        shortest_path=sp, flood_aware_path=fp,
        distance_overhead_m=0.0 if same else 90.0,
        distance_overhead_percent=0.0 if same else 30.0,
        risk_reduction_percent=0.0 if same else 75.0,
    )


def _card_text(comp) -> str:
    with mock.patch.object(st, "markdown") as md:
        render_route_results_cards(computation=comp, active_vehicle=VehicleType.SCOOTER, short_water_cm=5.0, safe_water_cm=5.0)
    html = " ".join(str(a) for call in md.call_args_list for a in call.args)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_card_same_route_has_no_fake_detour():
    txt = _card_text(_comp(same=True))
    assert "+1 phút" not in txt and "Giảm 0.0%" not in txt and "Đi vòng thực tế" not in txt
    assert "không cần đi vòng" in txt


def test_card_different_route_keeps_detour_details():
    txt = _card_text(_comp(same=False))
    assert "Đi vòng thực tế" in txt and "Giảm" in txt and "+90 m" in txt


def test_map_labels_for_identical_routes():
    assert _routes_identical(_comp(True)) and not _routes_identical(_comp(False))
    assert "Không cần đi vòng" in _safe_route_label(_comp(True))
    assert "Nguy hiểm" not in _short_route_label(_comp(True))  # 5 cm trũng không phải "nguy hiểm"


def test_snap_gap_warning_only_when_far():
    comp = _comp(False)
    assert snap_gap_warnings(comp, A[0], A[-1]) == []
    far = (A[0][0] + 0.0064, A[0][1])  # ~710 m
    msgs = snap_gap_warnings(comp, far, A[-1], origin_name="Bến phà Bình Khánh")
    assert len(msgs) == 1 and "Bến phà Bình Khánh" in msgs[0] and re.search(r"7\d\d m", msgs[0])
    assert snap_gap_warnings(None, far, far) == []


def test_district_label_west_quan8():
    assert _infer_district_label(10.7115, 106.6385).startswith("Quận 8")  # KDC Phú Lợi
    assert _infer_district_label(10.6950, 106.7380).startswith("Huyện Nhà Bè")  # UBND Huyện Nhà Bè
    assert _infer_district_label(10.7330, 106.6999).startswith("Quận 7")
    assert _infer_district_label(10.7450, 106.6500).startswith("Quận 8")


def test_css_mobile_header_wraps_and_dark_cta_hover():
    theme = open(os.path.join(ROOT, "assets/theme.css"), encoding="utf-8").read()
    dark = open(os.path.join(ROOT, "assets/theme_dark.css"), encoding="utf-8").read()
    assert "flex-wrap: wrap !important;   /* chip xuống dòng" in theme
    assert 'button[kind="primary"]:hover:not(:disabled)' in dark
