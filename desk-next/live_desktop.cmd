@echo off
rem The lean voice shell. Close the bar at the bottom of the screen to end it.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
"%USERPROFILE%\anaconda3\python.exe" live_desktop.py %*
pause
