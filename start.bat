@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Python is not installed. Get it from https://www.python.org/downloads/ & pause & exit /b 1)
if not exist .venv ( echo First run: setting things up... & python -m venv .venv )
call .venv\Scripts\activate.bat
python -m pip install --quiet --upgrade -r requirements.txt
python server.py
pause
