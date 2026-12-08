@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo First run: setting up...
  py -3.12 -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)
start "" .venv\Scripts\pythonw.exe scanner_app.py

