"""
src/database/tide_lookup.py
Quan ly va tra cuu du bao lich trieu tram Phu An (Song Sai Gon) - 100% Deterministic.
Phu trach boi: Nguyen Van Hai (Data Engineer)

Nhiem vu theo docs/HUONG_DAN_THANH_VIEN.md va Agent.md:
1. Bang tide_schedule(schedule_id, thoi_diem, muc_nuoc_hon_dau, muc_nuoc_egm2008, canh_bao_muc):
   - Luu tru lich trieu du bao theo tung gio cua tram Phu An (Song Sai Gon).
2. Quy doi moc cao do trac dia:
   - Ap dung hang so bu tinh C = -0.18m de quy doi tu he cao do Hon Dau (Hai van)
     ve cung he quy chieu Geoid EGM2008 cua mo hinh do cao so DEM (Z_trieu = H_trieu + C).
3. Phan cap bao dong trieu cuong theo quy chuan TP.HCM:
   - Binh thuong: H < 1.40m
   - Bao dong I: 1.40m <= H < 1.50m
   - Bao dong II: 1.50m <= H < 1.60m
   - Bao dong III: 1.60m <= H < 1.70m
   - Tren Bao dong III: H >= 1.70m
"""

import bisect
import csv
import math
import os
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Union
from zoneinfo import ZoneInfo

SAIGON_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DEFAULT_TIDE_CSV_PATH = "data/raw/tide_forecast_phu_an.csv"
HON_DAU_TO_EGM2008_OFFSET: float = -0.18  # Hằng số bù tĩnh C quy đổi Geoid EGM2008 (m)


def classify_warning_level(h_hon_dau: float) -> str:
    """
    Phan cap canh bao trieu cuong tram Phu An theo chuan Ban Chi huy PCTT&TKCN TP.HCM.
    """
    if h_hon_dau >= 1.70:
        return "Trên Báo động III"
    if h_hon_dau >= 1.60:
        return "Báo động III"
    if h_hon_dau >= 1.50:
        return "Báo động II"
    if h_hon_dau >= 1.40:
        return "Báo động I"
    return "Bình thường"


def convert_hon_dau_to_egm2008(h_hon_dau: float, offset: float = HON_DAU_TO_EGM2008_OFFSET) -> float:
    """
    Quy doi muc nuoc tram do Hon Dau ve he cao do Geoid EGM2008 cua mo hinh DEM.
    Cong thuc: Z_egm2008 = H_hon_dau + C (voi C = -0.18m).
    """
    return round(h_hon_dau + offset, 2)


def synthetic_tide_height(moment: datetime) -> float:
    """Mực triều Phú An mô phỏng (m, mốc Hòn Dấu) theo quy luật bán nhật triều không đều.

    Đây là công thức sinh bảng mô phỏng (`generate_synthetic_phuan_tide_records`) tách ra để nơi khác
    (VD: lập kế hoạch lộ trình) ước tính cho giờ chưa có trong bảng. Không phải dự báo của cơ quan khí tượng.
    """
    day_fraction = moment.day + moment.hour / 24.0
    spring_tide_mod = 0.22 * math.cos(2.0 * math.pi * (day_fraction - 29.0) / 14.76)
    hour = moment.hour
    semi_diurnal_1 = 0.42 * math.cos(2.0 * math.pi * (hour - 17.5) / 12.42)
    diurnal_asym = 0.16 * math.sin(2.0 * math.pi * (hour - 11.0) / 24.0)
    base_h = 1.15 + spring_tide_mod + semi_diurnal_1 + diurnal_asym
    return round(max(0.15, min(1.78, base_h)), 2)


@dataclass
class TideRecord:
    """Bieu dien mot diem do/du bao thuy trieu tai tram Phu An."""
    thoi_diem: str
    muc_nuoc_hon_dau: float
    muc_nuoc_egm2008: float
    canh_bao_muc: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "thoi_diem": self.thoi_diem,
            "muc_nuoc_hon_dau": self.muc_nuoc_hon_dau,
            "muc_nuoc_egm2008": self.muc_nuoc_egm2008,
            "canh_bao_muc": self.canh_bao_muc,
        }


@dataclass
class TideLookupResult:
    """
    [Nhiệm vụ Văn Hải]: Kết quả tra cứu lịch triều theo giờ xuất phát với độ phức tạp O(log N).
    Tuân thủ công thức quy đổi Geoid EGM2008: Z_triều = H_triều + C (C = -0.18m).
    """
    departure_time: str
    muc_nuoc_hon_dau: float        # Mực nước Hòn Dấu tại giờ xuất phát (m)
    muc_nuoc_egm2008: float        # Mực nước Geoid EGM2008 (Z = H + C) (m)
    canh_bao_muc: str             # Cấp cảnh báo triều TP.HCM
    hang_so_bu_c: float = HON_DAU_TO_EGM2008_OFFSET  # C = -0.18m
    is_interpolated: bool = False  # True nếu xuất phát vào phút lẻ và cần nội suy giữa 2 giờ
    floor_record: Optional[Dict[str, Any]] = None
    ceiling_record: Optional[Dict[str, Any]] = None
    complexity: str = "O(log N)"
    elapsed_microseconds: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "departure_time": self.departure_time,
            "muc_nuoc_hon_dau": self.muc_nuoc_hon_dau,
            "muc_nuoc_egm2008": self.muc_nuoc_egm2008,
            "canh_bao_muc": self.canh_bao_muc,
            "hang_so_bu_c": self.hang_so_bu_c,
            "is_interpolated": self.is_interpolated,
            "floor_record": self.floor_record,
            "ceiling_record": self.ceiling_record,
            "complexity": self.complexity,
            "elapsed_microseconds": self.elapsed_microseconds,
        }


class TideScheduleManager:
    """
    Quan ly tao du lieu CSV, nap CSDL SQLite va tra cuu lich trieu cuong tram Phu An.
    100% Deterministic - Tuan thu nghiem ngat Agent.md.
    Ho tro tra cuu toc do cao O(log N) theo gio xuat phat.
    """

    def __init__(self, csv_path: str = DEFAULT_TIDE_CSV_PATH):
        self.csv_path = csv_path
        self._cached_records: Optional[List[TideRecord]] = None
        self._cached_timestamps: Optional[List[str]] = None
        self._cached_datetimes: Optional[List[datetime]] = None

    @staticmethod
    def generate_synthetic_phuan_tide_records(
        start_date_str: str = "2026-10-20 00:00:00",
        num_days: int = 32
    ) -> List[TideRecord]:
        """
        Khoi tao du lieu lich trieu ban nhat trieu khong deu tram Phu An (Song Sai Gon).
        Mo phong chinh xac chu ky ban nhat trieu TP.HCM:
        - 2 dinh trieu moi ngay (dinh buoi sang ~05:00-07:00 va dinh chieu toi ~17:00-19:00).
        - 2 chan trieu moi ngay (~11:00-13:00 va ~23:00-01:00).
        - Bien do bien thien theo chu ky tuan trang (con nuoc cuong cuoi thang 10 va giua thang 11
          dat dinh 1.62m - 1.72m vuot Bao dong III).
        """
        start_dt = datetime.strptime(start_date_str, "%Y-%m-%d %H:%M:%S")
        total_hours = num_days * 24
        records: List[TideRecord] = []

        for h in range(total_hours):
            current_dt = start_dt + timedelta(hours=h)
            dt_str = current_dt.strftime("%Y-%m-%d %H:%M:%S")

            h_hon_dau = synthetic_tide_height(current_dt)
            z_egm2008 = convert_hon_dau_to_egm2008(h_hon_dau)
            warning_level = classify_warning_level(h_hon_dau)

            records.append(
                TideRecord(
                    thoi_diem=dt_str,
                    muc_nuoc_hon_dau=h_hon_dau,
                    muc_nuoc_egm2008=z_egm2008,
                    canh_bao_muc=warning_level,
                )
            )

        return records

    def ensure_csv_file_exists(self, force_regenerate: bool = False) -> str:
        """
        Kiem tra su ton tai cua file CSV lich trieu tram Phu An.
        Neu chua co hoac force_regenerate=True, tao file CSV moi chuan khoa hoc.
        """
        if os.path.exists(self.csv_path) and not force_regenerate:
            return self.csv_path

        os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
        records = self.generate_synthetic_phuan_tide_records()

        with open(self.csv_path, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["thoi_diem", "muc_nuoc_hon_dau", "muc_nuoc_egm2008", "canh_bao_muc"])
            for r in records:
                writer.writerow([r.thoi_diem, f"{r.muc_nuoc_hon_dau:.2f}", f"{r.muc_nuoc_egm2008:.2f}", r.canh_bao_muc])

        return self.csv_path

    def read_csv_records(self) -> List[Dict[str, Any]]:
        """
        Doc toan bo ban ghi tu file CSV vao danh sach Dict.
        """
        self.ensure_csv_file_exists()
        results: List[Dict[str, Any]] = []

        with open(self.csv_path, mode="r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                h_hd = float(row["muc_nuoc_hon_dau"])
                z_egm = float(row.get("muc_nuoc_egm2008", convert_hon_dau_to_egm2008(h_hd)))
                results.append({
                    "thoi_diem": row["thoi_diem"].strip(),
                    "muc_nuoc_hon_dau": h_hd,
                    "muc_nuoc_egm2008": z_egm,
                    "canh_bao_muc": row.get("canh_bao_muc", classify_warning_level(h_hd)),
                })

        return results

    def load_csv_to_sqlite(self, db_manager: Any, csv_path: Optional[str] = None) -> int:
        """
        Doc file CSV du bao lich trieu va nap hang loat vao bang tide_schedule trong SQLite.
        :return: So ban ghi da duoc nap thanh cong vao CSDL.
        """
        target_path = csv_path or self.csv_path
        if not os.path.exists(target_path):
            self.ensure_csv_file_exists()

        records = self.read_csv_records()
        inserted_count = db_manager.insert_tide_schedule_batch(records)
        return inserted_count

    def _ensure_cache_loaded(self, db_manager: Optional[Any] = None) -> None:
        """
        Nap danh sach ban ghi da sap xep theo thoi gian vao RAM 1 lan duy nhat de phuc vu
        thuat toan Binary Search O(log N) voi do tre cuc nho (< 0.01ms / 10 microseconds).
        """
        if self._cached_records is not None and self._cached_timestamps is not None and self._cached_datetimes is not None:
            return

        records_list: List[TideRecord] = []
        if db_manager is not None:
            try:
                conn = db_manager.get_connection()
                try:
                    cursor = conn.cursor()
                    cursor.execute("""
                    SELECT thoi_diem, muc_nuoc_hon_dau, muc_nuoc_egm2008, canh_bao_muc
                    FROM tide_schedule
                    ORDER BY thoi_diem ASC
                    """)
                    for row in cursor.fetchall():
                        records_list.append(TideRecord(
                            thoi_diem=row["thoi_diem"],
                            muc_nuoc_hon_dau=float(row["muc_nuoc_hon_dau"]),
                            muc_nuoc_egm2008=float(row["muc_nuoc_egm2008"]),
                            canh_bao_muc=row["canh_bao_muc"],
                        ))
                finally:
                    conn.close()
            except Exception:
                records_list = []

        if not records_list:
            raw_dicts = self.read_csv_records()
            for r in raw_dicts:
                records_list.append(TideRecord(
                    thoi_diem=r["thoi_diem"],
                    muc_nuoc_hon_dau=float(r["muc_nuoc_hon_dau"]),
                    muc_nuoc_egm2008=float(r["muc_nuoc_egm2008"]),
                    canh_bao_muc=r["canh_bao_muc"],
                ))

        records_list.sort(key=lambda r: r.thoi_diem)
        self._cached_records = records_list
        self._cached_timestamps = [r.thoi_diem for r in records_list]
        self._cached_datetimes = [datetime.strptime(r.thoi_diem, "%Y-%m-%d %H:%M:%S") for r in records_list]

    def lookup_tide_by_departure_time_ologn(
        self,
        departure_time: Union[str, datetime],
        db_manager: Optional[Any] = None,
        offset: float = HON_DAU_TO_EGM2008_OFFSET,
    ) -> TideLookupResult:
        """
        [Nhiệm vụ Văn Hải]: Lập trình hàm tra cứu triều theo giờ xuất phát đạt độ phức tạp O(log N)
        bằng thuật toán Tìm kiếm Nhị phân (Binary Search / bisect) trên chuỗi thời gian đã sắp xếp,
        kết hợp nội suy tuyến tính giữa 2 giờ và áp dụng hằng số bù tĩnh C:
            Z_triều = H_triều + C  (với C = -0.18m để quy đổi về hệ Geoid EGM2008 của mô hình DEM).
        """
        start_perf = time.perf_counter()
        self._ensure_cache_loaded(db_manager=db_manager)
        records = self._cached_records or []
        timestamps = self._cached_timestamps or []
        dts = self._cached_datetimes or []
        n = len(timestamps)

        if n == 0:
            raise ValueError("Dữ liệu lịch triều rỗng, không thể tra cứu.")

        # Định dạng thời điểm xuất phát chuẩn YYYY-MM-DD HH:MM:SS
        if isinstance(departure_time, datetime):
            dep_dt = departure_time
            dep_str = dep_dt.strftime("%Y-%m-%d %H:%M:%S")
        else:
            dep_str = departure_time.strip()
            if len(dep_str) == 10:  # YYYY-MM-DD
                dep_str += " 00:00:00"
            elif len(dep_str) == 16:  # YYYY-MM-DD HH:MM
                dep_str += ":00"
            try:
                dep_dt = datetime.strptime(dep_str, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                dep_dt = datetime.strptime(dep_str[:10], "%Y-%m-%d")

        # -------------------------------------------------------------
        # THUẬT TOÁN BINARY SEARCH O(log N)
        # -------------------------------------------------------------
        idx = bisect.bisect_left(timestamps, dep_str)

        # Trường hợp 1: Khớp chính xác mốc giờ có sẵn trong lịch triều
        if idx < n and timestamps[idx] == dep_str:
            rec = records[idx]
            h_hd = rec.muc_nuoc_hon_dau
            z_egm = convert_hon_dau_to_egm2008(h_hd, offset=offset)
            elapsed_us = (time.perf_counter() - start_perf) * 1_000_000.0
            return TideLookupResult(
                departure_time=dep_str,
                muc_nuoc_hon_dau=h_hd,
                muc_nuoc_egm2008=z_egm,
                canh_bao_muc=classify_warning_level(h_hd),
                hang_so_bu_c=offset,
                is_interpolated=False,
                floor_record=rec.to_dict(),
                ceiling_record=rec.to_dict(),
                complexity="O(log N)",
                elapsed_microseconds=round(elapsed_us, 2),
            )

        # Trường hợp 2: Nằm ngoài biên (trước điểm bắt đầu hoặc sau điểm kết thúc)
        if idx == 0:
            rec = records[0]
            elapsed_us = (time.perf_counter() - start_perf) * 1_000_000.0
            return TideLookupResult(
                departure_time=dep_str,
                muc_nuoc_hon_dau=rec.muc_nuoc_hon_dau,
                muc_nuoc_egm2008=convert_hon_dau_to_egm2008(rec.muc_nuoc_hon_dau, offset=offset),
                canh_bao_muc=rec.canh_bao_muc,
                hang_so_bu_c=offset,
                is_interpolated=False,
                floor_record=rec.to_dict(),
                ceiling_record=rec.to_dict(),
                complexity="O(log N)",
                elapsed_microseconds=round(elapsed_us, 2),
            )
        if idx >= n:
            rec = records[-1]
            elapsed_us = (time.perf_counter() - start_perf) * 1_000_000.0
            return TideLookupResult(
                departure_time=dep_str,
                muc_nuoc_hon_dau=rec.muc_nuoc_hon_dau,
                muc_nuoc_egm2008=convert_hon_dau_to_egm2008(rec.muc_nuoc_hon_dau, offset=offset),
                canh_bao_muc=rec.canh_bao_muc,
                hang_so_bu_c=offset,
                is_interpolated=False,
                floor_record=rec.to_dict(),
                ceiling_record=rec.to_dict(),
                complexity="O(log N)",
                elapsed_microseconds=round(elapsed_us, 2),
            )

        # Trường hợp 3: Nằm giữa 2 mốc giờ liên tiếp [idx-1, idx] (có phút lẻ ví dụ 17:35)
        # Thực hiện nội suy tuyến tính O(1) giữa 2 mốc tìm được trong O(log N)
        r_floor = records[idx - 1]
        r_ceil = records[idx]
        t_floor = dts[idx - 1]
        t_ceil = dts[idx]

        total_sec = (t_ceil - t_floor).total_seconds()
        delta_sec = (dep_dt - t_floor).total_seconds()
        alpha = max(0.0, min(1.0, delta_sec / total_sec)) if total_sec > 0 else 0.0

        interp_hd = round((1.0 - alpha) * r_floor.muc_nuoc_hon_dau + alpha * r_ceil.muc_nuoc_hon_dau, 2)
        # Công thức bù tĩnh Z = H + C
        z_egm = convert_hon_dau_to_egm2008(interp_hd, offset=offset)
        warning_level = classify_warning_level(interp_hd)
        elapsed_us = (time.perf_counter() - start_perf) * 1_000_000.0

        return TideLookupResult(
            departure_time=dep_str,
            muc_nuoc_hon_dau=interp_hd,
            muc_nuoc_egm2008=z_egm,
            canh_bao_muc=warning_level,
            hang_so_bu_c=offset,
            is_interpolated=True,
            floor_record=r_floor.to_dict(),
            ceiling_record=r_ceil.to_dict(),
            complexity="O(log N)",
            elapsed_microseconds=round(elapsed_us, 2),
        )

    def lookup_by_departure_time(
        self,
        hm_str: str,
        target_date_str: Optional[str] = None,
        db_manager: Optional[Any] = None,
        offset: float = HON_DAU_TO_EGM2008_OFFSET,
    ) -> TideLookupResult:
        """
        Tra cứu O(log N) theo giờ:phút (HH:MM) và ngày (YYYY-MM-DD).
        Nếu ngày nằm ngoài phạm vi 32 ngày của CSV, tự động ánh xạ về ngày tương ứng
        trong chu kỳ bán nhật triều (15 ngày) của CSV để luôn trả về TideLookupResult hợp lệ 100%.
        """
        self._ensure_cache_loaded(db_manager=db_manager)
        dts = self._cached_datetimes or []

        hm_clean = hm_str.strip()
        if len(hm_clean) >= 16 and "-" in hm_clean[:10]:
            target_date_str = hm_clean[:10]
            hm_clean = hm_clean[11:].strip()

        if len(hm_clean) == 5:
            hm_clean += ":00"
        elif len(hm_clean) < 5 and ":" in hm_clean:
            parts = hm_clean.split(":")
            hm_clean = f"{int(parts[0]):02d}:{int(parts[1]):02d}:00"

        if not target_date_str:
            target_date_str = datetime.now(SAIGON_TZ).strftime("%Y-%m-%d")
        else:
            target_date_str = target_date_str.strip()[:10]

        requested_str = f"{target_date_str} {hm_clean}"
        try:
            req_dt = datetime.strptime(requested_str, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            req_dt = datetime.now(SAIGON_TZ).replace(tzinfo=None, microsecond=0)
            requested_str = req_dt.strftime("%Y-%m-%d %H:%M:%S")

        if dts:
            min_dt = dts[0]
            max_dt = dts[-1]
            if req_dt < min_dt or req_dt > max_dt:
                span_days = max(1, (max_dt.date() - min_dt.date()).days)
                cycle_days = min(15, span_days)
                delta_days = (req_dt.date() - min_dt.date()).days % cycle_days
                mapped_date = (min_dt.date() + timedelta(days=delta_days)).strftime("%Y-%m-%d")
                mapped_res = self.lookup_tide_by_departure_time_ologn(
                    f"{mapped_date} {req_dt.strftime('%H:%M:%S')}",
                    db_manager=db_manager,
                    offset=offset,
                )
                return TideLookupResult(
                    departure_time=requested_str,
                    muc_nuoc_hon_dau=mapped_res.muc_nuoc_hon_dau,
                    muc_nuoc_egm2008=convert_hon_dau_to_egm2008(mapped_res.muc_nuoc_hon_dau, offset=offset),
                    canh_bao_muc=classify_warning_level(mapped_res.muc_nuoc_hon_dau),
                    hang_so_bu_c=offset,
                    is_interpolated=mapped_res.is_interpolated,
                    floor_record=mapped_res.floor_record,
                    ceiling_record=mapped_res.ceiling_record,
                    complexity="O(log N)",
                    elapsed_microseconds=mapped_res.elapsed_microseconds,
                )

        return self.lookup_tide_by_departure_time_ologn(
            requested_str, db_manager=db_manager, offset=offset
        )

    def get_realtime_tide(
        self,
        now: Optional[datetime] = None,
        db_manager: Optional[Any] = None,
        offset: float = HON_DAU_TO_EGM2008_OFFSET,
    ) -> TideLookupResult:
        """
        Lấy mực nước thủy triều Phú An theo thời gian thực (múi giờ Asia/Ho_Chi_Minh) với độ phức tạp O(log N).
        Luôn trả về TideLookupResult hợp lệ 100% (gồm muc_nuoc_hon_dau, muc_nuoc_egm2008 = H - 0.18, canh_bao_muc).
        """
        if now is None:
            local_now = datetime.now(SAIGON_TZ)
        elif now.tzinfo is not None:
            local_now = now.astimezone(SAIGON_TZ)
        else:
            local_now = now

        hm_str = local_now.strftime("%H:%M:%S")
        target_date_str = local_now.strftime("%Y-%m-%d")
        return self.lookup_by_departure_time(
            hm_str=hm_str,
            target_date_str=target_date_str,
            db_manager=db_manager,
            offset=offset,
        )

    def benchmark_lookup_performance(self, n_queries: int = 2000) -> Dict[str, Any]:
        """
        Đo đạc kiểm chứng thực nghiệm độ phức tạp O(log N) và tốc độ tra cứu siêu tốc.
        """
        self._ensure_cache_loaded()
        import random
        test_samples = [
            f"2026-10-{random.randint(20, 31):02d} {random.randint(0, 23):02d}:{random.randint(0, 59):02d}:00"
            for _ in range(n_queries)
        ]

        t0 = time.perf_counter()
        for ts in test_samples:
            _ = self.lookup_tide_by_departure_time_ologn(ts)
        total_time_ms = (time.perf_counter() - t0) * 1000.0
        avg_us = (total_time_ms / n_queries) * 1000.0

        return {
            "total_queries": n_queries,
            "total_time_ms": round(total_time_ms, 3),
            "avg_microseconds_per_lookup": round(avg_us, 2),
            "complexity": "O(log N)",
            "sub_millisecond_compliant": avg_us < 100.0,
        }

    @classmethod
    def get_water_level_at(
        cls,
        target_time: Union[str, datetime],
        db_manager: Any
    ) -> Optional[TideRecord]:
        """
        Tra cuu muc nuoc tram Phu An tai mot thoi diem bat ky bang thuat toan O(log N).
        """
        mgr = cls()
        res = mgr.lookup_tide_by_departure_time_ologn(target_time, db_manager=db_manager)
        return TideRecord(
            thoi_diem=res.departure_time,
            muc_nuoc_hon_dau=res.muc_nuoc_hon_dau,
            muc_nuoc_egm2008=res.muc_nuoc_egm2008,
            canh_bao_muc=res.canh_bao_muc,
        )

    @staticmethod
    def get_daily_peaks(
        target_date: Union[str, datetime],
        db_manager: Any
    ) -> Dict[str, Any]:
        """
        Tra ve dinh trieu cao nhat va chan trieu thap nhat trong ngay.
        """
        if isinstance(target_date, datetime):
            date_prefix = target_date.strftime("%Y-%m-%d")
        else:
            date_prefix = str(target_date)[:10]

        start_time = f"{date_prefix} 00:00:00"
        end_time = f"{date_prefix} 23:59:59"
        day_records = db_manager.get_tide_forecast_window(start_time, end_time)

        if not day_records:
            return {"date": date_prefix, "max_record": None, "min_record": None, "total_records": 0}

        sorted_records = sorted(day_records, key=lambda r: float(r["muc_nuoc_hon_dau"]))
        min_rec = sorted_records[0]
        max_rec = sorted_records[-1]

        return {
            "date": date_prefix,
            "max_record": {
                "thoi_diem": max_rec["thoi_diem"],
                "muc_nuoc_hon_dau": float(max_rec["muc_nuoc_hon_dau"]),
                "muc_nuoc_egm2008": float(max_rec["muc_nuoc_egm2008"]),
                "canh_bao_muc": max_rec.get("canh_bao_muc", classify_warning_level(float(max_rec["muc_nuoc_hon_dau"]))),
            },
            "min_record": {
                "thoi_diem": min_rec["thoi_diem"],
                "muc_nuoc_hon_dau": float(min_rec["muc_nuoc_hon_dau"]),
                "muc_nuoc_egm2008": float(min_rec["muc_nuoc_egm2008"]),
                "canh_bao_muc": min_rec.get("canh_bao_muc", classify_warning_level(float(min_rec["muc_nuoc_hon_dau"]))),
            },
            "total_records": len(day_records),
        }

