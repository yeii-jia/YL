@echo off
rem EchoWay one-click launcher for Windows (same as: powershell -ExecutionPolicy Bypass -File start.ps1)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
