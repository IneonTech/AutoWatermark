@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>nul
if %errorlevel%==0 (
    uv venv --python 3.12 .venv
    uv pip install --python ".venv\Scripts\python.exe" -r requirements.txt
) else (
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)
if errorlevel 1 (
    echo Installation failed. Please check network or Python installation.
) else (
    echo Installation finished. Double-click run.bat to start.
)
pause
