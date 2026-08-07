# Snapmaker U1 – NFC Spool Reader for Spoolman

Automatic NFC/RFID spool tracking for the Snapmaker U1 with [paxx12 Extended Firmware](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware) and [Spoolman](https://github.com/Donkie/Spoolman).

## What it does

- Reads OpenSpool-formatted NFC tags via OpenRFID (`openrfid.log`)
- Automatically maps each tag slot (slot_0–slot_3) to Klipper toolheads T0–T3
- Sets the active spool in Spoolman via Moonraker API
- Fully automatic start on every boot — no PC required

## How it works

The script watches `openrfid.log` for new tag reads. When a tag is detected, it reads the `spool_id` from the OpenSpool JSON payload and calls:
1. `SET_GCODE_VARIABLE MACRO=Tx VARIABLE=spool_id VALUE="<id>"`
2. `SET_ACTIVE_SPOOL ID=<id>`
3. `UPDATE_DELAYED_GCODE ID=SAVE_SELECTED_SPOOLS DURATION=0.01`

This integrates with the existing `spoolman_multi_tool.cfg` setup.

## Requirements

- Snapmaker U1 with [paxx12 Extended Firmware](https://github.com/paxx12-snapmaker-u1/SnapmakerU1-Extended-Firmware)
- OpenRFID enabled (set to `OpenRFID (force generic vendor)` or similar in Firmware Config)
- [Spoolman](https://github.com/Donkie/Spoolman) running on your network
- NFC tags written with OpenSpool format containing `spool_id`
- `spoolman_multi_tool.cfg` with T0–T3 macros and `variable_spool_id`

> **Note:** This solution uses the OpenSpool `spool_id` field embedded directly on the NFC tag. This is an alternative to the `card_uids` approach introduced in paxx12 firmware v1.5.2, which caused issues with Orca Slicer filament selection. Use this if you want reliable printing without slicer interference.

## Installation

### 1. Copy files to printer

Via Fluidd or SSH, copy these files to `/home/lava/printer_data/config/extended/`:

```
nfc_spool_reader.py
start_nfc.sh
```

Make `start_nfc.sh` executable:

```bash
chmod +x ~/printer_data/config/extended/start_nfc.sh
```

### 2. Configure Spoolman URL

Edit `nfc_spool_reader.py` and set your Spoolman URL:

```python
SPOOLMAN_API_BASE = "http://192.168.178.47:32771/api/v1"
```

### 3. Set up autostart (requires root SSH access)

Enable root access on the U1 touchscreen: Settings → Root Access → Agree → Open

Then via SSH as root (`ssh root@<printer-ip>`, password: `snapmaker`):

```bash
touch /oem/.debug
mkdir -p /oem/overlay/upper/etc/init.d
```

Copy `S99_nfc` to the overlay:

```bash
cat > /oem/overlay/upper/etc/init.d/S99_nfc << 'EOF'
#!/bin/sh
SCRIPT=/home/lava/printer_data/config/extended/nfc_spool_reader.py
LOG=/home/lava/printer_data/logs/nfc_spool_reader.log
PIDFILE=/var/run/nfc_spool_reader.pid
case "$1" in
  start)
    start-stop-daemon -S -b -m -p $PIDFILE -c lava \
      --exec /usr/bin/python3 -- $SCRIPT >> $LOG 2>&1
    ;;
  stop)
    start-stop-daemon -K -p $PIDFILE
    ;;
esac
EOF
chmod +x /oem/overlay/upper/etc/init.d/S99_nfc
```

Add boot hook to `S05async-commit.sh`:

```bash
cp /etc/init.d/S05async-commit.sh /oem/overlay/upper/etc/init.d/S05async-commit.sh
sed -i 's|exit \$?|/etc/init.d/S99_nfc start 2>/oem/nfc_start.log \&\nexit $?|' \
    /oem/overlay/upper/etc/init.d/S05async-commit.sh
reboot
```

### 4. Verify autostart

After reboot:

```bash
ps aux | grep nfc_spool
```

You should see a `python3 .../nfc_spool_reader.py` process running as user `lava` with a low PID.

## After firmware updates

Firmware updates reset `/oem/overlay/upper/`. Repeat step 3 after every update. The script files in `printer_data` survive updates.

Also check/update `SPOOLMAN_API_BASE` if the Spoolman port changed, and verify the `[spoolman]` block in `moonraker.conf` (it gets removed by updates).

## Fallback (Windows)

If autostart fails, use `Start_NFC_Spool_Reader.bat` on your Windows desktop. It connects via SSH key and starts the script with a double-click. Requires SSH key at `%USERPROFILE%\.ssh\snapmaker_u1`.

Set up the SSH key:

```powershell
ssh-keygen -t ed25519 -f "$env:USERPROFILE\.ssh\snapmaker_u1"
```

Copy the public key to the printer:

```bash
# On the printer via SSH
mkdir -p ~/.ssh
echo "<your-public-key>" >> ~/.ssh/authorized_keys
chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys
```

## NFC Tag format

Tags must be written in OpenSpool JSON format with a `spool_id` field matching the Spoolman spool ID:

```json
{
  "spool_id": 27,
  "material": "PETG",
  "color_hex": "00A3E0"
}
```

Use the [OpenSpool app](https://github.com/OpenSpool/OpenSpool) or NFC Tools to write tags.

## Technical notes

- The paxx12 firmware uses BusyBox init — no systemd available
- `/oem/overlay/upper` is cleared on every reboot unless `/oem/.debug` exists
- `rcS` runs as sysinit before `pivot_root`, so overlay scripts are only called with `stop` at shutdown
- The reliable hook is `S05async-commit.sh` which runs post-`pivot_root`
- The hook must be placed **before** `exit $?` in the file

## License

MIT
