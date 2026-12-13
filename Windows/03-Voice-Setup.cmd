@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -m pip install -r voice-requirements.txt || goto fail
".venv\Scripts\python.exe" "voice.py" --setup || goto fail
echo ready>voice.ready
echo Voice setup complete. Open Voice in Desk.
pause
exit /b 0
:fail
echo Voice setup failed. Run 01-Setup.cmd and check internet access.
pause
exit /b 1
