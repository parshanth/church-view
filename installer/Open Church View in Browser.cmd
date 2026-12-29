@echo off
cd /d "%~dp0runtime"
.\python.exe -m backend.browser_desktop
if errorlevel 1 pause
