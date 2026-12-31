@echo off
cd /d "%~dp0"
start "" /b cmd /c "timeout /t 6 >nul & start http://localhost:8501"
.venv\Scripts\python.exe -m finguard dashboard
pause
