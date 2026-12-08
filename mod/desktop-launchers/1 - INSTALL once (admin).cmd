@echo off
title Install api.mistral.ai interception
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for administrator rights...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
call "%USERPROFILE%\.vibe\apikey-mitm\apply.cmd"
echo.
pause
