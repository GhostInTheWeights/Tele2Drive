@echo off
cd /d "%~dp0" || exit /b 1
python -c "import sys; sys.exit(sys.version_info < (3, 8))" || goto :nopython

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
exit /b

:nopython
echo Python 3.8 or newer is needed.
where winget >nul 2>&1 || goto :pythonlink
choice /c YN /m "Install Python now"
if errorlevel 2 goto :pythonlink
call winget install --id Python.Python.3.12 -e --source winget --override "/passive PrependPath=1" || goto :pythonlink
echo Python is installed. Close this window and run this file again.
pause
exit /b 0

:pythonlink
echo Get Python here:
echo   https://www.python.org/downloads/windows/
echo During setup, tick "Add python.exe to PATH". Then run this file again.
pause
exit /b 1
