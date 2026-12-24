@echo off
cd /d "%~dp0"
py native_eti_analyzer.py
if errorlevel 1 pause
