#!/bin/bash
# Starts the NFC spool reader in the background
nohup python3 /home/lava/printer_data/config/extended/nfc_spool_reader.py \
    >> /home/lava/printer_data/logs/nfc_spool_reader.log 2>&1 &
