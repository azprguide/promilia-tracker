@echo off
rem Promilia Maps Tracker - Image (screen-based) - portable exe build. No admin rights needed.
cd /d "%~dp0"
rem Shared files (gui.py, diag.py, updater.py, relay.py) must match promilia-tracker-common (2026-11-27)
if exist "..\promilia-tracker-sync.py" (python "..\promilia-tracker-sync.py" --check || (echo Shared files differ - run promilia-tracker-sync.py first. & pause & exit /b 1))
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name PromiliaTracker_image --icon assets\tracker.ico ^
  --add-data "assets\tracker.ico;assets" ^
  --add-data "assets\PretendardVariable.ttf;assets" --add-data "assets\OFL.txt;assets" ^
  --exclude-module matplotlib --exclude-module pandas ^
  tracker2.py
if errorlevel 1 goto :end
rem SHA-256 for the GitHub release (2026-12-05: same as the memory tracker)
powershell -NoProfile -Command "$h=(Get-FileHash 'dist\PromiliaTracker_image.exe' -Algorithm SHA256).Hash.ToLower(); Set-Content -Path 'dist\PromiliaTracker_image.exe.sha256' -Value ($h+'  PromiliaTracker_image.exe') -NoNewline -Encoding ascii; Write-Host ('SHA-256: '+$h)"
echo.
echo Done: dist\PromiliaTracker_image.exe  +  dist\PromiliaTracker_image.exe.sha256
echo Upload BOTH files to a new GitHub release (tag = VER in tracker2.py, repo azprguide/promilia-tracker).
:end
pause