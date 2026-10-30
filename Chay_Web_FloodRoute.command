#!/bin/zsh
# File chạy nhanh 1-click trên macOS (Chỉ cần Double-Click trong Finder)
cd "$(dirname "$0")"
echo "🌊 Đang khởi động Flood-Aware Route Assistant..."
if [ -x "/opt/anaconda3/bin/streamlit" ]; then
    /opt/anaconda3/bin/streamlit run app.py
else
    python3 -m streamlit run app.py
fi

