@echo off
REM Lumen -- one-click start (Windows). Double-click this file, or run it from PowerShell/cmd.
REM Full walkthrough: TEAM_HANDOVER.md in this same folder.

cd /d "%~dp0"

echo === Checking Docker Desktop is running ===
docker version >nul 2>&1
if errorlevel 1 (
    echo.
    echo Docker Desktop does not seem to be running.
    echo Start Docker Desktop from the Start menu, wait for the whale icon in the
    echo system tray to stop animating, then run this file again.
    echo.
    pause
    exit /b 1
)

echo === Starting Lumen (api + web) ===
docker compose up -d
if errorlevel 1 (
    echo.
    echo "docker compose up" failed. Common causes:
    echo   - No internet and the images were never pulled/loaded: run
    echo       docker load -i lumen-s9-amd64.tar
    echo     in this folder first, then re-run start.bat.
    echo   - Port 8000 or 3000 already in use: close whatever is using it, or see
    echo     TEAM_HANDOVER.md "if X fails" section.
    echo.
    pause
    exit /b 1
)

echo === Waiting for the API to become healthy ===
set /a tries=0
:waitloop
for /f "delims=" %%i in ('docker compose ps -q api') do set API_CID=%%i
docker inspect -f "{{.State.Health.Status}}" %API_CID% 2>nul | findstr /c:"healthy" >nul
if not errorlevel 1 goto healthy
set /a tries+=1
if %tries% geq 60 (
    echo.
    echo The API did not become healthy within 2 minutes. Run:
    echo   docker compose logs api
    echo and check TEAM_HANDOVER.md's troubleshooting table.
    pause
    exit /b 1
)
timeout /t 2 >nul
goto waitloop

:healthy
echo.
echo === Lumen is up ===
echo   Console:   http://localhost:3000/console
echo   Replay:    http://localhost:3000/replay
echo   Citizen:   http://localhost:3000/citizen/start
echo.
start "" "http://localhost:3000/console"
pause
