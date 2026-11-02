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

import csv
import math
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple, Union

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


class TideScheduleManager:
    """
    Quan ly tao du lieu CSV, nap CSDL SQLite va tra cuu lich trieu cuong tram Phu An.
    100% Deterministic - Tuan thu nghiem ngat Agent.md.
    """

    def __init__(self, csv_path: str = DEFAULT_TIDE_CSV_PATH):
        self.csv_path = csv_path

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

            day_fraction = current_dt.day + current_dt.hour / 24.0
            spring_tide_mod = 0.22 * math.cos(2.0 * math.pi * (day_fraction - 29.0) / 14.76)

            hour = current_dt.hour
            semi_diurnal_1 = 0.42 * math.cos(2.0 * math.pi * (hour - 17.5) / 12.42)
            diurnal_asym = 0.16 * math.sin(2.0 * math.pi * (hour - 11.0) / 24.0)

            base_h = 1.15 + spring_tide_mod + semi_diurnal_1 + diurnal_asym
            h_hon_dau = round(max(0.15, min(1.78, base_h)), 2)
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

    @staticmethod
    def get_water_level_at(
        target_time: Union[str, datetime],
        db_manager: Any
    ) -> Optional[TideRecord]:
        """
        Tra cuu muc nuoc tram Phu An tai mot thoi diem bat ky.
        Neu thoi diem co phut le (vi du 17:35), tu dong tim moc gio gan nhat hoac noi suy giua 2 gio.
        """
        if isinstance(target_time, datetime):
            target_dt = target_time
            time_str = target_dt.strftime("%Y-%m-%d %H:%M:%S")
        else:
            time_str = target_time.strip()
            # Xu ly cac dinh dang gio pho bien
            if len(time_str) == 16:  # YYYY-MM-DD HH:MM
                time_str += ":00"
            try:
                target_dt = datetime.strptime(time_str, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                target_dt = datetime.strptime(time_str[:10], "%Y-%m-%d")

        # 1. Thu tim moc gio chinh xac
        row = db_manager.get_tide_at_time(time_str)
        if row:
            return TideRecord(
                thoi_diem=row["thoi_diem"],
                muc_nuoc_hon_dau=float(row["muc_nuoc_hon_dau"]),
                muc_nuoc_egm2008=float(row["muc_nuoc_egm2008"]),
                canh_bao_muc=row.get("canh_bao_muc", classify_warning_level(float(row["muc_nuoc_hon_dau"]))),
            )

        # 2. Neu khong co gio chinh xac (phut le), lam tron ve moc gio gan nhat
        hour_start = target_dt.replace(minute=0, second=0)
        hour_next = hour_start + timedelta(hours=1)
        r_start = db_manager.get_tide_at_time(hour_start.strftime("%Y-%m-%d %H:%M:%S"))
        r_next = db_manager.get_tide_at_time(hour_next.strftime("%Y-%m-%d %H:%M:%S"))

        if r_start and r_next:
            frac = target_dt.minute / 60.0
            interp_hd = round(float(r_start["muc_nuoc_hon_dau"]) * (1.0 - frac) + float(r_next["muc_nuoc_hon_dau"]) * frac, 2)
            interp_egm = convert_hon_dau_to_egm2008(interp_hd)
            return TideRecord(
                thoi_diem=time_str,
                muc_nuoc_hon_dau=interp_hd,
                muc_nuoc_egm2008=interp_egm,
                canh_bao_muc=classify_warning_level(interp_hd),
            )
        elif r_start:
            return TideRecord(
                thoi_diem=r_start["thoi_diem"],
                muc_nuoc_hon_dau=float(r_start["muc_nuoc_hon_dau"]),
                muc_nuoc_egm2008=float(r_start["muc_nuoc_egm2008"]),
                canh_bao_muc=r_start.get("canh_bao_muc", classify_warning_level(float(r_start["muc_nuoc_hon_dau"]))),
            )
        elif r_next:
            return TideRecord(
                thoi_diem=r_next["thoi_diem"],
                muc_nuoc_hon_dau=float(r_next["muc_nuoc_hon_dau"]),
                muc_nuoc_egm2008=float(r_next["muc_nuoc_egm2008"]),
                canh_bao_muc=r_next.get("canh_bao_muc", classify_warning_level(float(r_next["muc_nuoc_hon_dau"]))),
            )

        return None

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
