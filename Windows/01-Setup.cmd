@echo off
setlocal
cd /d "%~dp0"
py -3.12 -m venv .venv || goto fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
".venv\Scripts\python.exe" -c "import telethon,qrcode,tkinter;from PIL import ImageTk" || goto fail
echo Setup complete. Open 02-Desk.cmd.
pause
exit /b 0
:fail
echo Setup failed. Check Python 3.12 x64, py launcher and internet.
pause
exit /b 1
