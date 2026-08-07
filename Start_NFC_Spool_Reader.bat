@echo off
title Snapmaker U1 - NFC Spool Reader
ssh -i "%USERPROFILE%\.ssh\snapmaker_u1" -o StrictHostKeyChecking=no lava@192.168.178.136 "/home/lava/printer_data/config/extended/start_nfc.sh"
if %errorlevel% == 0 (
    echo Done!
) else (
    echo Error - is U1 reachable?
    pause
)
timeout /t 2 >nul
