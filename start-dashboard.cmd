@echo off
rem FinGuard has its own port (see .streamlit\config.toml), so it cannot be confused with other Streamlit apps.
cd /d "%~dp0"
set URL=http://localhost:8511
curl -s -o nul %URL%/_stcore/health && (start "" %URL% & exit /b)
echo Starting FinGuard. The browser opens when it is ready. Close this window to stop it.
start "" /b cmd /c "for /l %%i in (1,1,90) do @(curl -s -o nul %URL%/_stcore/health && (start "" %URL% & exit) || ping -n 2 127.0.0.1 >nul)"
.venv\Scripts\python.exe -m finguard dashboard %*
pause
