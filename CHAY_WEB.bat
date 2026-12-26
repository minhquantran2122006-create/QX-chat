@echo off
title QX Chat
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (py cap_nhat.py --chay & pause & exit /b) else (python cap_nhat.py --chay & pause & exit /b)
