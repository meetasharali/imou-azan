@echo off
rem Run Azan for IMOU cameras in this window (for testing). Close the window to stop it.
title Azan for IMOU cameras
cd /d "%~dp0"
where py >nul 2>nul && (py -m imou_azan) || (python -m imou_azan)
pause
