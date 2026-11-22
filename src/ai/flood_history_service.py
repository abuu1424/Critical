"""Dịch vụ truy xuất dữ liệu điểm ngập lịch sử, bài báo dẫn chứng và tư liệu hình ảnh."""

from __future__ import annotations

import base64
import csv
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.deterministic.spatial_utils import strip_vietnamese_accents

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FLOOD_CSV_PATH = _PROJECT_ROOT / "data" / "raw" / "flood_observations.csv"
DEFAULT_ARTICLES_CSV_PATH = _PROJECT_ROOT / "data" / "raw" / "flood_articles.csv"

_CAUSE_LABELS = {
    "RAIN": "Mưa lớn cục bộ",
    "TIDE": "Triều cường tràn bờ",
    "COMPOUND": "Ngập kép (Mưa lớn + Triều cường)",
}

_MIME_BY_EXT = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


@dataclass(frozen=True)
class FloodHistoryRecord:
    """Một điểm/đoạn ngập lịch sử có trích dẫn nguồn và tư liệu hình ảnh."""

    obs_id: str
    road_name: str
    segment_desc: str
    district: str
    lat: float
    lon: float
    impact_radius_m: float
    typical_depth_cm: float
    max_depth_cm: float
    cause_type: str
    active_time_window: str
    recorded_period: str
    source_name: str
    source_url: str
    image_file: str
    image_caption: str

    def cause_label_vn(self) -> str:
        """Diễn giải nguyên nhân ngập sang tiếng Việt dễ hiểu."""
        return _CAUSE_LABELS.get(self.cause_type.upper(), self.cause_type)

    def to_dict(self) -> Dict[str, Any]:
        """Chuyển sang dict để truyền cho UI/Agent."""
        data = asdict(self)
        data["cause_label"] = self.cause_label_vn()
        return data


@dataclass(frozen=True)
class FloodArticle:
    """Một bài báo hoặc báo cáo chính thống kèm ảnh hiện trường ngập thực tế."""

    article_id: str
    road_name: str
    district: str
    evidence_type: str
    article_title: str
    publisher: str
    published_date: str
    article_url: str
    article_summary: str
    real_image_file: str
    photo_credit: str

    def to_dict(self) -> Dict[str, Any]:
        """Chuyển sang dict để truyền cho Agent và UI Card."""
        return asdict(self)


@lru_cache(maxsize=4)
def _load_records_cached(csv_path_str: str) -> tuple[FloodHistoryRecord, ...]:
    """Đọc và cache dữ liệu điểm ngập lịch sử từ CSV."""
    path = Path(csv_path_str)
    if not path.exists():
        return ()
    records: List[FloodHistoryRecord] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                records.append(
                    FloodHistoryRecord(
                        obs_id=str(row.get("obs_id", "")).strip(),
                        road_name=str(row.get("road_name", "")).strip(),
                        segment_desc=str(row.get("segment_desc", "")).strip(),
                        district=str(row.get("district", "")).strip(),
                        lat=float(row.get("lat") or 0.0),
                        lon=float(row.get("lon") or 0.0),
                        impact_radius_m=float(row.get("impact_radius_m") or 150.0),
                        typical_depth_cm=float(row.get("typical_depth_cm") or 0.0),
                        max_depth_cm=float(row.get("max_depth_cm") or 0.0),
                        cause_type=str(row.get("cause_type", "RAIN")).strip().upper(),
                        active_time_window=str(row.get("active_time_window", "")).strip(),
                        recorded_period=str(row.get("recorded_period", "2022-2026")).strip(),
                        source_name=str(row.get("source_name", "")).strip(),
                        source_url=str(row.get("source_url", "")).strip(),
                        image_file=str(row.get("image_file", "")).strip(),
                        image_caption=str(row.get("image_caption", "")).strip(),
                    )
                )
            except (TypeError, ValueError):
                continue
    return tuple(records)


@lru_cache(maxsize=4)
def _load_articles_cached(csv_path_str: str) -> tuple[FloodArticle, ...]:
    """Đọc và cache danh sách bài báo, báo cáo thủy văn & ảnh hiện trường."""
    path = Path(csv_path_str)
    if not path.exists():
        return ()
    articles: List[FloodArticle] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            art_id = str(row.get("article_id", "")).strip()
            if not art_id:
                continue
            articles.append(
                FloodArticle(
                    article_id=art_id,
                    road_name=str(row.get("road_name", "")).strip(),
                    district=str(row.get("district", "")).strip(),
                    evidence_type=str(row.get("evidence_type", "press")).strip() or "press",
                    article_title=str(row.get("article_title", "")).strip(),
                    publisher=str(row.get("publisher", "")).strip(),
                    published_date=str(row.get("published_date", "")).strip(),
                    article_url=str(row.get("article_url", "")).strip(),
                    article_summary=str(row.get("article_summary", "")).strip(),
                    real_image_file=str(row.get("real_image_file", "")).strip(),
                    photo_credit=str(row.get("photo_credit", "")).strip(),
                )
            )
    return tuple(articles)


def _detect_district_filter(norm_query: str) -> Optional[str]:
    """Nhận diện quận/huyện nếu người dùng chỉ định trong câu hỏi."""
    if any(k in norm_query for k in ("quan 7", "q7", "q 7")):
        return "Quận 7"
    if any(k in norm_query for k in ("quan 8", "q8", "q 8")):
        return "Quận 8"
    if "nha be" in norm_query:
        return "Huyện Nhà Bè"
    return None


def _encode_image_data_uri(relative_file: str) -> Optional[str]:
    """Đọc tệp ảnh trong repo và mã hóa thành base64 data URI an toàn."""
    if not relative_file:
        return None
    img_path = _PROJECT_ROOT / relative_file
    if not img_path.exists():
        return None
    mime = _MIME_BY_EXT.get(img_path.suffix.lower())
    if not mime:
        return None
    try:
        encoded = base64.b64encode(img_path.read_bytes()).decode("ascii")
    except OSError:
        return None
    return f"data:{mime};base64,{encoded}"


class FloodHistoryService:
    """Truy vấn điểm ngập lịch sử, bài báo dẫn chứng và hình ảnh tư liệu."""

    def __init__(
        self,
        csv_path: Optional[Path] = None,
        articles_csv_path: Optional[Path] = None,
    ) -> None:
        self.csv_path = Path(csv_path) if csv_path else DEFAULT_FLOOD_CSV_PATH
        self.articles_csv_path = Path(articles_csv_path) if articles_csv_path else DEFAULT_ARTICLES_CSV_PATH

    def all_records(self) -> List[FloodHistoryRecord]:
        """Trả về toàn bộ các điểm ngập đã nạp."""
        return list(_load_records_cached(str(self.csv_path.resolve())))

    def all_articles(self) -> List[FloodArticle]:
        """Trả về toàn bộ các bài báo / báo cáo ngập đã kiểm duyệt."""
        return list(_load_articles_cached(str(self.articles_csv_path.resolve())))

    def get_summary_stats(self) -> Dict[str, Any]:
        """Thống kê số lượng điểm ngập theo quận/huyện và nguyên nhân."""
        records = self.all_records()
        by_district: Dict[str, int] = {}
        by_cause: Dict[str, int] = {}
        periods = set()
        sources = set()
        for r in records:
            by_district[r.district] = by_district.get(r.district, 0) + 1
            label = r.cause_label_vn()
            by_cause[label] = by_cause.get(label, 0) + 1
            if r.recorded_period:
                periods.add(r.recorded_period)
            if r.source_name:
                sources.add(r.source_name)
        return {
            "total_points": len(records),
            "by_district": by_district,
            "by_cause": by_cause,
            "recorded_periods": sorted(periods) or ["2022-2026"],
            "sources": sorted(sources),
        }

    def query(
        self,
        raw_query: str,
        district: Optional[str] = None,
        limit: int = 5,
    ) -> List[FloodHistoryRecord]:
        """Tìm các điểm ngập lịch sử phù hợp nhất với tên đường, khu vực hoặc nguyên nhân."""
        records = self.all_records()
        if not records:
            return []

        norm_q = strip_vietnamese_accents(raw_query)
        target_district = district or _detect_district_filter(norm_q)

        scored: List[tuple[int, float, FloodHistoryRecord]] = []
        for rec in records:
            road_norm = strip_vietnamese_accents(rec.road_name)
            road_core = road_norm.removeprefix("duong ").removeprefix("dai lo ").strip()
            seg_norm = strip_vietnamese_accents(rec.segment_desc)
            dist_norm = strip_vietnamese_accents(rec.district)

            score = 0
            if road_core and road_core in norm_q:
                score += 100
            else:
                road_tokens = [t for t in road_core.split() if len(t) >= 3]
                if road_tokens and all(t in norm_q for t in road_tokens):
                    score += 75
                elif any(tok in norm_q for tok in seg_norm.split() if len(tok) >= 5):
                    score += 20

            if target_district and strip_vietnamese_accents(target_district) == dist_norm:
                score += 35

            if "trieu" in norm_q and rec.cause_type in ("TIDE", "COMPOUND"):
                score += 15
            if "mua" in norm_q and rec.cause_type in ("RAIN", "COMPOUND"):
                score += 15

            if score > 0:
                scored.append((score, rec.max_depth_cm, rec))

        if scored:
            scored.sort(key=lambda item: (-item[0], -item[1]))
            high_matches = [item[2] for item in scored if item[0] >= 75]
            if high_matches:
                return high_matches[:limit]
            return [item[2] for item in scored[:limit]]

        by_dist: Dict[str, List[FloodHistoryRecord]] = {}
        for rec in sorted(records, key=lambda r: -r.max_depth_cm):
            by_dist.setdefault(rec.district, []).append(rec)

        representatives: List[FloodHistoryRecord] = []
        round_idx = 0
        while len(representatives) < limit:
            added = False
            for dist_name in ("Quận 7", "Quận 8", "Huyện Nhà Bè"):
                bucket = by_dist.get(dist_name, [])
                if round_idx < len(bucket):
                    representatives.append(bucket[round_idx])
                    added = True
                    if len(representatives) >= limit:
                        break
            if not added:
                break
            round_idx += 1
        return representatives

    def query_by_road_names(self, road_names: List[str], limit: int = 3) -> List[FloodHistoryRecord]:
        """Tìm nhanh điểm ngập lịch sử ứng với danh sách tên đường trên một lộ trình."""
        if not road_names:
            return []
        joined = " ".join(road_names)
        records = self.all_records()
        matched: List[FloodHistoryRecord] = []
        norm_joined = strip_vietnamese_accents(joined)
        for rec in sorted(records, key=lambda r: -r.max_depth_cm):
            road_core = strip_vietnamese_accents(rec.road_name).removeprefix("duong ").removeprefix("dai lo ").strip()
            if road_core and road_core in norm_joined:
                matched.append(rec)
                if len(matched) >= limit:
                    break
        return matched

    def query_articles(
        self,
        raw_query: str,
        road_names: Optional[List[str]] = None,
        district: Optional[str] = None,
        limit: int = 3,
    ) -> List[FloodArticle]:
        """Tìm các bài báo / báo cáo thực tế khớp tên đường, khu vực hoặc chủ đề."""
        articles = self.all_articles()
        if not articles:
            return []

        norm_q = strip_vietnamese_accents(raw_query)
        norm_roads = strip_vietnamese_accents(" ".join(road_names or ()))
        target_district = district or _detect_district_filter(norm_q)

        scored: List[tuple[int, str, FloodArticle]] = []
        for art in articles:
            road_norm = strip_vietnamese_accents(art.road_name)
            road_core = road_norm.removeprefix("duong ").removeprefix("dai lo ").strip()
            dist_norm = strip_vietnamese_accents(art.district)
            summary_norm = strip_vietnamese_accents(art.article_summary)
            title_norm = strip_vietnamese_accents(art.article_title)

            score = 0
            if road_core and (road_core in norm_q or road_core in norm_roads):
                score += 100
            else:
                tokens = [t for t in road_core.split() if len(t) >= 3]
                if tokens and (all(t in norm_q for t in tokens) or all(t in norm_roads for t in tokens)):
                    score += 75
                elif any(tok in norm_q for tok in title_norm.split() if len(tok) >= 5):
                    score += 15

            if target_district and strip_vietnamese_accents(target_district) == dist_norm:
                score += 35

            if "trieu" in norm_q and ("trieu" in summary_norm or "trieu" in title_norm):
                score += 15
            if "mua" in norm_q and ("mua" in summary_norm or "mua" in title_norm):
                score += 15
            if any(k in norm_q for k in ("bao cao", "udi", "thoat nuoc")) and art.evidence_type == "official_report":
                score += 25

            if score > 0:
                scored.append((score, art.published_date, art))

        if scored:
            scored.sort(key=lambda item: (-item[0], -int(item[1].replace("-", "") or "0")))
            return [item[2] for item in scored[:limit]]

        # Câu hỏi tổng quan về báo chí/ảnh thực tế -> lấy đại diện từng quận
        reps: List[FloodArticle] = []
        seen_dist = set()
        for art in articles:
            if art.district not in seen_dist:
                reps.append(art)
                seen_dist.add(art.district)
                if len(reps) >= limit:
                    break
        return reps[:limit]

    def get_media_for_records(
        self,
        records: List[FloodHistoryRecord],
        max_items: int = 3,
    ) -> List[Dict[str, str]]:
        """Đọc và mã hóa base64 danh sách sơ đồ mặt cắt SVG lịch sử (không trùng lặp file)."""
        media: List[Dict[str, str]] = []
        seen_paths = set()
        for rec in records:
            if not rec.image_file or rec.image_file in seen_paths:
                continue
            data_uri = _encode_image_data_uri(rec.image_file)
            if not data_uri:
                continue
            seen_paths.add(rec.image_file)
            media.append(
                {
                    "media_kind": "diagram_svg",
                    "title": f"{rec.road_name} ({rec.district})",
                    "caption": rec.image_caption,
                    "source": rec.source_name,
                    "recorded_period": rec.recorded_period,
                    "path": rec.image_file,
                    "data_uri": data_uri,
                }
            )
            if len(media) >= max_items:
                break
        return media

    def get_real_photo_media(
        self,
        articles: List[FloodArticle],
        max_items: int = 2,
    ) -> List[Dict[str, str]]:
        """Đọc và mã hóa base64 ảnh hiện trường (.jpg/.webp) gắn với bài báo/báo cáo."""
        photos: List[Dict[str, str]] = []
        seen_paths = set()
        for art in articles:
            if not art.real_image_file or art.real_image_file in seen_paths:
                continue
            data_uri = _encode_image_data_uri(art.real_image_file)
            if not data_uri:
                continue
            seen_paths.add(art.real_image_file)
            photos.append(
                {
                    "media_kind": "real_photo",
                    "title": f"📸 Hiện trường: {art.road_name} ({art.district})",
                    "caption": art.article_summary,
                    "source": f"{art.publisher} ({art.published_date})",
                    "recorded_period": art.published_date,
                    "article_url": art.article_url,
                    "photo_credit": art.photo_credit,
                    "path": art.real_image_file,
                    "data_uri": data_uri,
                }
            )
            if len(photos) >= max_items:
                break
        return photos
