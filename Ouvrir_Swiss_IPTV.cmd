@echo off
cd /d "%~dp0"
if exist "%~dp0.venv\Scripts\pythonw.exe" (
    start "" /b "%~dp0.venv\Scripts\pythonw.exe" "%~dp0tools\app.py"
    exit /b 0
)
where pythonw.exe >nul 2>nul
if errorlevel 1 (
    echo Python 3.11 ou plus recent est requis. Installez Python puis executez Installer_Swiss_IPTV.cmd.
    pause
    exit /b 1
)
start "" /b pythonw.exe "%~dp0tools\app.py"
