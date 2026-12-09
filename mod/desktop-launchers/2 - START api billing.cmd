@echo off
title API billing proxy - leave this window open
setlocal
set "DIR=%USERPROFILE%\.vibe\apikey-mitm"

if not exist "%DIR%\proxy.py" (
  echo Missing "%DIR%\proxy.py".
  echo Run "python tools\install.py" from the vibe-custom-setup repo first.
  echo.
  pause
  exit /b 1
)

findstr /C:"127.0.0.1 api.mistral.ai" "%SystemRoot%\System32\drivers\etc\hosts" >nul 2>&1
if errorlevel 1 (
  echo Interception is not installed yet. Run "1 - INSTALL once (admin)" first.
  echo.
  pause
  exit /b 1
)

rem Python lookup: explicit copy, scoop, per-user installs, then PATH.
set "PY="
if exist "%DIR%\python\python.exe" set "PY=%DIR%\python\python.exe"
if not defined PY if exist "%USERPROFILE%\scoop\apps\python\current\python.exe" set "PY=%USERPROFILE%\scoop\apps\python\current\python.exe"
if not defined PY if exist "%USERPROFILE%\scoop\shims\python.exe" set "PY=%USERPROFILE%\scoop\shims\python.exe"
if not defined PY if exist "%USERPROFILE%\.local\bin\python.exe" set "PY=%USERPROFILE%\.local\bin\python.exe"
if not defined PY for /d %%d in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if not defined PY if exist "%%d\python.exe" set "PY=%%d\python.exe"
if not defined PY for /f "delims=" %%i in ('where python 2^>nul') do if not defined PY set "PY=%%i"
if not defined PY (
  echo No python.exe found. Install Python, or drop a copy in "%DIR%\python\python.exe".
  echo.
  pause
  exit /b 1
)
echo %PY% | findstr /I /C:"WindowsApps" >nul
if not errorlevel 1 (
  echo Only the Microsoft Store python stub was found at %PY%.
  echo Install real Python, or put python.exe in "%DIR%\python\python.exe".
  echo.
  pause
  exit /b 1
)

set "PORTSTATE="
for /f "delims=" %%s in ('powershell -NoProfile -Command "$c = Get-NetTCPConnection -LocalPort 443 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; if (-not $c) { 'free' } else { $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue; if ($p -and $p.ProcessName -like 'python*') { 'proxy' } else { 'other' } }" 2^>nul') do set "PORTSTATE=%%s"
if /I "%PORTSTATE%"=="proxy" (
  echo The proxy is already running on port 443. Nothing to do.
  echo.
  pause
  exit /b 0
)
if /I "%PORTSTATE%"=="other" (
  echo Port 443 is held by a program that is not python. Close it first.
  echo.
  pause
  exit /b 1
)

cd /d "%DIR%"
echo Starting proxy with %PY%
echo Leave this window open while you use api-* models.
echo Close it, or run "3 - STOP api billing", to stop.
echo.
"%PY%" proxy.py
echo.
echo Proxy stopped. api.mistral.ai works normally again.
pause
