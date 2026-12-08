@echo off
title API billing proxy - leave this window open
set "DIR=%USERPROFILE%\.vibe\apikey-mitm"
findstr /C:"127.0.0.1 api.mistral.ai" "%SystemRoot%\System32\drivers\etc\hosts" >nul 2>&1
if errorlevel 1 (
  echo Interception is not installed yet. Run "1 - INSTALL once (admin)" first.
  echo.
  pause
  exit /b 1
)
cd /d "%DIR%"
echo Starting proxy. Leave this window open while you use api-* models.
echo Close it, or run "3 - STOP api billing", to stop.
echo.
python proxy.py
echo.
echo Proxy stopped. api.mistral.ai works normally again.
pause
