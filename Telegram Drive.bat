@echo off
cd /d "%~dp0" || exit /b 1
python -c "import sys; sys.exit(sys.version_info < (3, 8))" || (echo Install Python 3.8 or newer first. & pause & exit /b 1)

set "AUTO=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Telegram Drive.bat"
if exist data\autostart-asked goto :run
choice /c YN /m "Start the drive automatically when you sign in to Windows"
set "ANSWER=%errorlevel%"
if not exist data mkdir data
echo asked> data\autostart-asked
if "%ANSWER%"=="1" > "%AUTO%" echo @start "Telegram Drive" /min "%~f0" --no-open
if "%ANSWER%"=="1" echo To turn this off later, delete: "%AUTO%"

:run
python -B start.py %*
if errorlevel 1 pause
