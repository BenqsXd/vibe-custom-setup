@echo off
setlocal
rem Machine-wide interception for the API-key route. Run as Administrator.
set "CA=%USERPROFILE%\.vibe\apikey-mitm\certs\ca.crt"
set "HOSTS=%SystemRoot%\System32\drivers\etc\hosts"

net session >nul 2>&1
if errorlevel 1 (
  echo This script must run elevated: right-click, Run as administrator.
  exit /b 1
)

certutil -addstore -f Root "%CA%" || goto :fail

findstr /C:"api.mistral.ai" "%HOSTS%" >nul 2>&1
if errorlevel 1 (
  >>"%HOSTS%" echo 127.0.0.1 api.mistral.ai
) else (
  echo hosts already names api.mistral.ai, left unchanged
)

echo.
echo Applied. Start the proxy, then restart Vibe Desktop:
echo   python "%USERPROFILE%\.vibe\apikey-mitm\proxy.py"
ipconfig /flushdns >nul
exit /b 0

:fail
echo Failed to install the CA. Nothing else was changed.
exit /b 1
