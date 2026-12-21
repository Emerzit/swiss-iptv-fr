@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    where py.exe >nul 2>nul
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info < (3,11))"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install . imageio-ffmpeg
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "from swiss_iptv.web import AppServer; from swiss_iptv.verify import ffmpeg_path; print(ffmpeg_path())"
if errorlevel 1 goto failed
echo Installation terminee. Ouvrez Ouvrir_Swiss_IPTV.cmd.
if /I not "%~1"=="--no-pause" pause
exit /b 0
:failed
echo Installation interrompue. Verifiez Python 3.11 ou plus recent et la connexion Internet.
if /I not "%~1"=="--no-pause" pause
exit /b 1
