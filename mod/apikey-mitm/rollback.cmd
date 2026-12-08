@echo off
setlocal
rem Removes the interception. Run as Administrator.
set "CA=%USERPROFILE%\.vibe\apikey-mitm\certs\ca.crt"
set "HOSTS=%SystemRoot%\System32\drivers\etc\hosts"
set "BACKUP=%USERPROFILE%\.vibe\apikey-mitm\hosts.bak"

net session >nul 2>&1
if errorlevel 1 (
  echo This script must run elevated: right-click, Run as administrator.
  exit /b 1
)

certutil -delstore Root "%CA%" >nul 2>&1 && echo CA removed from the machine root store

if not exist "%BACKUP%" copy /y "%HOSTS%" "%BACKUP%" >nul

findstr /V /C:"127.0.0.1 api.mistral.ai" "%HOSTS%" > "%HOSTS%.new"
if exist "%HOSTS%.new" (
  copy /y "%HOSTS%.new" "%HOSTS%" >nul
  del /q "%HOSTS%.new"
  echo hosts entry removed
) else (
  echo could not rewrite hosts, restore "%BACKUP%" by hand
)

ipconfig /flushdns >nul
echo.
echo Reverted. api.mistral.ai resolves normally again. Remove the api-* models
echo and the mistral-apikey provider from %%USERPROFILE%%\.vibe\config.toml.
exit /b 0
