@echo off
rem Speak to the computer. Close its small bar to end it. Which model: start.cmd --brain NAME (names in voice\brains.py)
cd /d "%~dp0voice"
"%USERPROFILE%\anaconda3\python.exe" -X utf8 mini_voice.py %*
pause
