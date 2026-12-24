@echo off
rem Speak to the computer (local Qwen4). Close its small bar to end it.
cd /d "%~dp0"
"%USERPROFILE%\anaconda3\python.exe" -X utf8 mini_voice.py %*
pause
