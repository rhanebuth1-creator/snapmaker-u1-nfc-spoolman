#!/usr/bin/env python3
"""
nfc_spool_reader.py
Reads OpenSpool data from openrfid.log and automatically sets the spool ID
via SET_GCODE_VARIABLE in the T0/T1/T2/T3 macro.
"""

import json
import logging
import os
import re
import time
from typing import Dict, Optional

import requests

# ===========================================================
OPENRFID_LOG        = "/home/lava/printer_data/logs/openrfid.log"
MOONRAKER_GCODE_URL = "http://127.0.0.1:7125/printer/gcode/script"
SPOOLMAN_API_BASE   = "http://192.168.178.47:32771/api/v1"  # adjust port as needed

SLOT_TO_TOOL = {
    "slot_0_reader": "T0",
    "slot_1_reader": "T1",
    "slot_2_reader": "T2",
    "slot_3_reader": "T3",
}

POLL_INTERVAL             = 0.25
REQUEST_TIMEOUT           = 30
DEDUP_SECONDS             = 10.0
START_AT_END              = True
ASSIGNMENT_RETRY_INTERVAL = 5.0
# ===========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("nfc_spool_reader")

JSON_RE = re.compile(r"OpenSpool JSON payload:\s*(\{.*\})")
SLOT_RE = re.compile(r"Successfully read tag with UID \S+ on reader (\S+)")


class Deduper:
    def __init__(self, ttl: float):
        self.ttl = ttl
        self._seen: Dict[str, float] = {}

    def is_duplicate(self, key: str) -> bool:
        now = time.time()
        self._seen = {k: v for k, v in self._seen.items() if now - v <= self.ttl}
        if key in self._seen:
            return True
        self._seen[key] = now
        return False


class LogWatcher:
    def __init__(self, path: str):
        self.path = path
        self.fp = None
        self.pending_json: Optional[str] = None

    def open(self):
        self.fp = open(self.path, "r", encoding="utf-8", errors="replace")
        self.fp.seek(0, os.SEEK_END)
        logger.info("Watching: %s", self.path)

    def poll(self):
        if self.fp is None:
            return []
        try:
            if os.stat(self.path).st_ino != os.fstat(self.fp.fileno()).st_ino:
                self.fp.close()
                self.open()
        except FileNotFoundError:
            time.sleep(1)
            return []

        results = []
        while True:
            line = self.fp.readline()
            if not line:
                break
            line = line.strip()

            m = JSON_RE.search(line)
            if m:
                self.pending_json = m.group(1)
                continue

            m = SLOT_RE.search(line)
            if m and self.pending_json:
                slot = m.group(1)
                tool = SLOT_TO_TOOL.get(slot)
                if tool:
                    try:
                        payload = json.loads(self.pending_json)
                        spool_id = payload.get("spool_id")
                        if spool_id is not None:
                            results.append((tool, int(spool_id)))
                            logger.info("Tag detected: %s -> spool_id=%s", tool, spool_id)
                    except Exception:
                        logger.exception("JSON parse error")
                self.pending_json = None

        return results


class SpoolmanClient:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()

    def spool_exists(self, spool_id: int) -> bool:
        try:
            r = self.session.get(f"{self.base_url}/spool/{spool_id}", timeout=REQUEST_TIMEOUT)
            return r.status_code == 200
        except Exception:
            return False


class MoonrakerClient:
    def __init__(self, url: str):
        self.url = url
        self.session = requests.Session()

    def send(self, script: str) -> bool:
        try:
            r = self.session.post(self.url, json={"script": script}, timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            return True
        except Exception:
            logger.warning("GCode failed: %s", script)
            return False

    def set_tool_spool(self, tool: str, spool_id: int) -> bool:
        ok = True
        ok &= self.send(f'SET_GCODE_VARIABLE MACRO={tool} VARIABLE=spool_id VALUE="{spool_id}"')
        ok &= self.send(f"SET_ACTIVE_SPOOL ID={spool_id}")
        ok &= self.send("UPDATE_DELAYED_GCODE ID=SAVE_SELECTED_SPOOLS DURATION=0.01")
        if ok:
            logger.info("Set: %s -> spool_id %s", tool, spool_id)
        return ok


class App:
    def __init__(self):
        self.watcher  = LogWatcher(OPENRFID_LOG)
        self.spoolman = SpoolmanClient(SPOOLMAN_API_BASE)
        self.moon     = MoonrakerClient(MOONRAKER_GCODE_URL)
        self.deduper  = Deduper(DEDUP_SECONDS)
        self.pending: Dict[str, int] = {}
        self.last_attempt: Dict[str, float] = {}

    def run(self):
        while not os.path.exists(OPENRFID_LOG):
            logger.warning("Waiting for %s", OPENRFID_LOG)
            time.sleep(1)
        self.watcher.open()
        logger.info("NFC Spool Reader started (openrfid.log)")
        while True:
            try:
                for tool, spool_id in self.watcher.poll():
                    key = f"{tool}:{spool_id}"
                    if self.deduper.is_duplicate(key):
                        continue
                    if not self.spoolman.spool_exists(spool_id):
                        logger.warning("spool_id=%s not found in Spoolman", spool_id)
                        continue
                    self.pending[tool] = spool_id
                    self.last_attempt[tool] = 0.0

                now = time.monotonic()
                for tool, spool_id in list(self.pending.items()):
                    if now - self.last_attempt.get(tool, 0) >= ASSIGNMENT_RETRY_INTERVAL:
                        self.last_attempt[tool] = now
                        if self.moon.set_tool_spool(tool, spool_id):
                            del self.pending[tool]
            except Exception:
                logger.exception("Error")
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    App().run()
