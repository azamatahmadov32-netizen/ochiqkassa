@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" http://localhost:8080
python -m ochiqkassa --data data
pause
