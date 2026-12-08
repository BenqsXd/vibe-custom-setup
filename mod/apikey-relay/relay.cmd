@echo off
setlocal
python "%~dp0relay.py" %*
if errorlevel 1 pause
