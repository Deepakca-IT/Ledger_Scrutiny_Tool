@echo off
cd /d "%~dp0"
rem Install an update downloaded by the app, before Python starts.
if exist update_ready.txt (
  %SystemRoot%\System32\xcopy.exe /e /y /q "update_staging\*" "." >nul && (
    rd /s /q update_staging
    del /q update_ready.txt
  )
)
rem Audit Lite: a small Python server that shows the screen in the browser.
rem The old screen is in run_old_ui.bat.
title Audit Lite
python\python.exe web_server.py %*
pause
