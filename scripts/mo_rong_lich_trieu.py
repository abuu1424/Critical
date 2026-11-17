"""Nối thêm lịch triều MÔ PHỎNG vào bảng tide_schedule để ứng dụng có dữ liệu triều vào ngày demo.

Bảng hiện có 768 giờ (20/10–20/11/2026), sinh bởi TideScheduleManager.generate_synthetic_phuan_tide_records().
Sau ngày cuối của bảng, ứng dụng báo "chưa có dữ liệu triều" và chỉ tính theo mưa. Script này dùng ĐÚNG hàm
sinh đó để nối tiếp từ giờ sau bản ghi cuối cùng tới ngày chỉ định; không đổi các bản ghi cũ, nên các
kết quả đo trong báo cáo (đo với triều cố định 1,00 m hoặc trong khoảng 20/10–20/11) không thay đổi.

Dữ liệu nối thêm vẫn là MÔ PHỎNG, không phải số dự báo chính thức của trạm Phú An.

Chạy:  python scripts/mo_rong_lich_trieu.py --den 2027-01-31
"""
import argparse
import math
import os
import sqlite3
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.database.db_manager import DatabaseManager  # noqa: E402
from src.database.tide_lookup import TideScheduleManager  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--den", default="2027-01-31", help="Ngày cuối cần có dữ liệu (YYYY-MM-DD)")
    parser.add_argument("--db", default=os.path.join(ROOT, "data", "processed", "flood_route.db"))
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    last = conn.execute("SELECT MAX(thoi_diem) FROM tide_schedule").fetchone()[0]
    conn.close()
    if not last:
        raise SystemExit("Bảng tide_schedule đang trống: chạy src/database/pipeline_data_builder.py trước.")
    start = datetime.strptime(last, "%Y-%m-%d %H:%M:%S") + timedelta(hours=1)
    end = datetime.strptime(args.den, "%Y-%m-%d") + timedelta(hours=23)
    if start > end:
        print(f"Bảng đã có dữ liệu tới {last}, không cần nối thêm.")
        return
    days = math.ceil(((end - start).total_seconds() / 3600 + 1) / 24)
    records = TideScheduleManager.generate_synthetic_phuan_tide_records(start.strftime("%Y-%m-%d %H:%M:%S"), days)
    rows = [
        {
            "thoi_diem": r.thoi_diem,
            "muc_nuoc_hon_dau": r.muc_nuoc_hon_dau,
            "muc_nuoc_egm2008": r.muc_nuoc_egm2008,
            "canh_bao_muc": r.canh_bao_muc,
        }
        for r in records
        if r.thoi_diem <= end.strftime("%Y-%m-%d %H:%M:%S")
    ]
    n = DatabaseManager(db_path=args.db).insert_tide_schedule_batch(rows)
    print(f"Đã nối {n} giờ triều mô phỏng: {rows[0]['thoi_diem']} → {rows[-1]['thoi_diem']}.")


if __name__ == "__main__":
    main()
