@echo off
title Install api.mistral.ai interception
setlocal
set "DIR=%USERPROFILE%\.vibe\apikey-mitm"
if not exist "%DIR%\apply.cmd" (
  echo Missing "%DIR%\apply.cmd".
  echo Run "python tools\install.py" from the vibe-custom-setup repo first.
  echo.
  pause
  exit /b 1
)
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for administrator rights...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
call "%DIR%\apply.cmd"
if errorlevel 1 (
  echo.
  echo apply.cmd failed. Nothing else was changed.
  pause
  exit /b 1
)
echo.
echo Next: run "2 - START api billing", then restart Vibe Desktop.
pause
