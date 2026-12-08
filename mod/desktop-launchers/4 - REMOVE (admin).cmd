@echo off
title Remove api.mistral.ai interception
net session >nul 2>&1
if errorlevel 1 (
  echo Asking for administrator rights...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
call "%USERPROFILE%\.vibe\apikey-mitm\rollback.cmd"
echo.
echo Also delete certs\ca.key and certs\leaf.key if you are done with this route.
echo And remove the mistral-apikey provider and api-* models from .vibe\config.toml.
echo.
pause
