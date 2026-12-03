@echo off
cd /d "%~dp0"
"C:\Python314\pythonw.exe" drumbeat_app.py
if errorlevel 1 pause
