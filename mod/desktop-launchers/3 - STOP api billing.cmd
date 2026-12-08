@echo off
title Stop API billing proxy
powershell -NoProfile -Command "$c = Get-NetTCPConnection -LocalPort 443 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; if (-not $c) { 'Proxy is not running.'; exit 0 }; $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue; if ($p -and $p.ProcessName -like 'python*') { Stop-Process -Id $p.Id -Force; 'Proxy stopped.' } else { 'Port 443 is held by ' + $p.ProcessName + ' - not touched. Close the proxy window by hand.' }"
echo.
pause
