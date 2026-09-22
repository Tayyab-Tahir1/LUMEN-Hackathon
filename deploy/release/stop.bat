@echo off
REM Lumen -- stop (Windows). Keeps run history / profiles. Double-click, or run from a shell.
cd /d "%~dp0"
echo === Stopping Lumen ===
docker compose down
echo.
echo Stopped. Run start.bat to bring it back up.
echo (To also wipe run history and start fresh: docker compose down -v)
pause
