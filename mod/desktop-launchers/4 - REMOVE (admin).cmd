@echo off
title Remove api.mistral.ai interception
setlocal
set "DIR=%USERPROFILE%\.vibe\apikey-mitm"
if not exist "%DIR%\rollback.cmd" (
  echo Missing "%DIR%\rollback.cmd".
  echo Nothing to remove.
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
call "%DIR%\rollback.cmd"
echo.
echo The proxy may still be running; run "3 - STOP api billing" if its window is open.
echo Delete "%DIR%\certs\ca.key" and "%DIR%\certs\leaf.key" if you are done with this route.
echo And remove the mistral-apikey provider and api-* models from .vibe\config.toml.
echo.
pause
