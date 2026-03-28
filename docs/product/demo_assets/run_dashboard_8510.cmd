@echo off
cd /d C:\Users\VINAYAK\narrative-os\narrative-os
call venv\Scripts\streamlit.exe run dashboard.py --server.headless true --server.port 8510
