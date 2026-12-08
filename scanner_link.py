"""Serial link to a Uniden UBC125XLT (also BC125AT) over USB (CDC serial).

Protocol notes (checked on the real UBC125XLT, firmware 1.01.00, Dec 2026):
  * ASCII commands ending in CR, reply echoes the command name, ends in CR.
  * MDL, VER, STS, GLG, PWR, VOL, SQL all answer outside program mode.
  * KEY,<code>,P presses a key. Verified codes: H (hold), S (scan),
    < and > (scroll left/right). Unknown codes answer KEY,ERR (M = ERR).
  * VOL,n / SQL,n (0-15) set volume / squelch without program mode.

Deliberately NOT used: PRG/EPG (program mode), any memory write command,
KEY,P (power key), POF (power off), WIN (streams and locks the scanner up).
"""

from __future__ import annotations

import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field

import serial
from serial.tools import list_ports

# --- Glyphs in STS display text --------------------------------------------
# The LCD uses bytes >= 0x80 for icons. Only the ones marked "seen" have been
# observed; their meanings are GUESSES from when they appear.
GLYPHS = {
    0x81: "◂",          # seen at end of SCAN line (guess: scan direction)
    0x87: "", 0x88: "",  # Close Call Pri icon, top half (verified)
    0x89: "", 0x8A: "",  # Close Call Pri icon, bottom half (verified)
    0xB5: "", 0xB6: "",  # Close Call DND icon, top half (verified)
    0xB7: "", 0xB8: "",  # Close Call DND icon, bottom half (verified)
    0x8B: "F",           # shows after pressing Func
    0x8D: "H", 0x8E: "O", 0x8F: "L", 0x90: "D",  # seen only while held (guess: HOLD)
    0x92: "C",           # Close Call Hits bank enabled (verified)
    0x98: "", 0x99: "", 0x9A: "",  # seen line 4 while held (guess: mode/icon)
    0xCD: "B", 0xCE: "N", 0xCF: "K",  # seen before the bank digits: "BNK"
    0xD7: "D",           # "BND" (bands) in Close Call Only mode
}


# --- Banks ----------------------------------------------------------------
# While SCANNING, STS line 6 is "<BNK glyphs>1234567890<glyph>": the digit
# for bank n sits at column 2+n (bank 10 shows as "0") and is a space when
# that bank is switched off. Pressing a digit key while scanning toggles that
# bank (verified Dec 2026 with bank 10, then restored). This is the normal
# front-panel action, so no program mode is needed.
# While HELD, line 6 only shows the current bank, so it says nothing about
# the others, and digit keys mean "go to channel" instead.
BANK_COL0 = 3
BANK_WINDOW = 8  # polls (~2 s) to ride out the current bank's blinking
HOLD_GLYPH = "\x8d"  # first glyph of the icon seen on line 1 only when held


# USB ID of Uniden's scanner serial port (seen on Scot's UBC125XLT: 1965:0018).
UNIDEN_VID = 0x1965

SCAN_FORM = "011000"  # STS display layout used in normal scan/hold screens
CC_HITS_GLYPH = "\x92"  # at column 13 of line 6 when the Close Call Hits bank is on
CC_PRI_GLYPH = "\x87"   # Close Call icon variants on line 4 (verified Dec 2026)
CC_DND_GLYPH = "\xb5"
CC_ONLY_GLYPH = "\xd7"  # "BND" label on line 6 in Close Call Only mode
CC_MODES = ("Off", "DND", "Pri", "Only")


def bank_digits(line6_raw: str) -> list[bool]:
    """Banks 1-10 plus the Close Call Hits bank as item 11."""
    row = line6_raw.ljust(BANK_COL0 + 11)
    banks = [row[BANK_COL0 + i] == str((i + 1) % 10) for i in range(10)]
    return banks + [row[BANK_COL0 + 10] == CC_HITS_GLYPH]


def close_call_mode(raw_lines: list[str]) -> str | None:
    """Work out the Close Call mode from the icons on the scan screen."""
    # Close Call Only: line 6 shows "BND" (glyph 0xD7 replaces the K of BNK)
    # and the band numbers 1-5; lines 2-3 show "Close Call"/"CC SEARCH" or
    # "CC Found!"/"Press Any Key". Leaving it with Scan turns Close Call Off.
    if CC_ONLY_GLYPH in raw_lines[5] or "CC SEARCH" in raw_lines[2] \
            or "CC Found" in raw_lines[1]:
        return "Only"
    if CC_PRI_GLYPH in raw_lines[3]:
        return "Pri"
    if CC_DND_GLYPH in raw_lines[3]:
        return "DND"
    return "Off"


def decode_lcd(text: str) -> str:
    """Turn a raw STS display line (latin-1) into printable text."""
    out = []
    for ch in text:
        code = ord(ch)
        if code < 0x80:
            out.append(ch)
        else:
            out.append(GLYPHS.get(code, "·"))
    return "".join(out)


# Order of keys the app offers. code -> (label, verified on device?)
KEYS = {
    "S": ("Scan", True),
    "H": ("Hold", True),
    "<": ("◀", True),
    ">": ("▶", True),
    "^": ("Push", False),
    "F": ("Func", False),
    "R": ("Srch", False),
    "L": ("L/O", False),
    "E": ("E / Yes", False),
    ".": (". / No / Pri", False),
}


@dataclass
class Status:
    connected: bool = False
    model: str = ""
    firmware: str = ""
    lines: list[str] = field(default_factory=lambda: [""] * 6)
    squelch_open: bool = False
    muted: bool = False
    frequency_mhz: float | None = None
    modulation: str = ""
    channel: str = ""
    name: str = ""
    rssi: int = 0
    volume: int | None = None
    squelch: int | None = None
    sts_tail: list[str] = field(default_factory=list)
    error: str = ""
    held: bool = False
    # Banks 1-10 (index 0-9) and Close Call Hits (index 10).
    # None until first seen while scanning.
    banks_enabled: list[bool] | None = None
    cc_mode: str | None = None       # Off / DND / Pri / Only
    in_menu: bool = False
    busy: str = ""                   # set while a menu macro is running
    current_bank: int | None = None  # 1-10, the one that blinks on the LCD


class ScannerLink:
    """Owns the serial port in one worker thread.

    The GUI never touches the port: it queues commands with send() and reads
    the latest Status snapshot. One thread means replies can't get mixed up.
    """

    POLL_INTERVAL = 0.25  # seconds between STS/GLG/PWR polls

    def __init__(self, on_traffic=None):
        self._port: serial.Serial | None = None
        self._cmds: "queue.Queue[str]" = queue.Queue()
        self._lock = threading.Lock()
        self._status = Status()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._on_traffic = on_traffic  # callback(direction, text) for the log
        self._slow_tick = 0
        self._error_until = 0.0
        # Recent bank rows from STS. The current bank's digit blinks, so a
        # bank counts as enabled if its digit showed in any recent poll.
        self._bank_history: deque[list[bool]] = deque(maxlen=BANK_WINDOW)

    # ---- public API (called from GUI thread) -------------------------------
    @staticmethod
    def ports() -> list[str]:
        return [p.device for p in list_ports.comports()]

    @staticmethod
    def port_list() -> list[tuple[str, str, bool]]:
        """(device, description, looks like the scanner) for every COM port,
        scanner first, then in COM-number order."""
        out = []
        for p in list_ports.comports():
            is_scanner = p.vid == UNIDEN_VID
            desc = "UBC125XLT scanner" if is_scanner else (p.description or "")
            desc = desc.replace(f" ({p.device})", "")
            out.append((p.device, desc, is_scanner))

        def order(item):
            num = "".join(ch for ch in item[0] if ch.isdigit())
            return (not item[2], int(num) if num else 999)
        return sorted(out, key=order)

    @staticmethod
    def probe(port: str) -> str | None:
        """Ask a port 'MDL' and return the model if a Uniden scanner answers.
        Only used as a fallback when no port has Uniden's USB ID."""
        try:
            with serial.Serial(port, 115200, timeout=0.5, write_timeout=0.5) as s:
                s.reset_input_buffer()
                s.write(b"MDL\r")
                reply = s.read_until(b"\r").decode("latin-1").strip()
        except (serial.SerialException, OSError):
            return None
        if reply.startswith("MDL,") and len(reply) > 4:
            return reply[4:]
        return None

    def connect(self, port: str) -> None:
        self.disconnect()
        self._port = serial.Serial(port, 115200, timeout=0.4, write_timeout=1)
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def disconnect(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None
        if self._port:
            try:
                self._port.close()
            except serial.SerialException:
                pass
        self._port = None
        with self._lock:
            self._status = Status()

    def send(self, command: str) -> None:
        self._cmds.put(command)

    def press(self, code: str) -> None:
        if code == "P":  # power key: never sent from this app
            raise ValueError("Power key is disabled")
        self.send(f"KEY,{code},P")

    def toggle_bank(self, bank: int) -> bool:
        """Flip bank 1-10 on/off. Only works while scanning; returns False
        (and sends nothing) when held, where a digit would change channel."""
        with self._lock:
            if self._status.held or not self._status.connected:
                return False
            self._bank_history.clear()  # start fresh so the change shows fast
        self.press(str(bank % 10))
        return True

    # ---- Close Call (driven through the scanner's own menu) ----------------
    # Verified Dec 2026: Func then Hold opens the Close Call menu while
    # scanning. STS then shows the menu lines, and the highlighted line has
    # "****************" in its mode field. ▶/◀ move, E selects (and returns
    # to the Close Call menu), "." backs out one level. The cursor opens on
    # the current setting. No program mode involved.
    def set_close_call_mode(self, mode: str) -> bool:
        if mode not in CC_MODES:
            raise ValueError(mode)
        return self._start_macro(f"Close Call {mode}",
                                 lambda: self._cc_menu("Close Call Mode", f"Close Call {mode}"))

    def set_close_call_hits(self, on: bool) -> bool:
        opt = "Scan Hits On" if on else "Scan Hits Off"
        return self._start_macro(opt, lambda: self._cc_menu("Scan Hits", opt))

    def _start_macro(self, label: str, fn) -> bool:
        with self._lock:
            st = self._status
            if not st.connected or st.busy or st.held or st.in_menu:
                return False
            st.busy = label
            self._bank_history.clear()
        self._cmds.put(fn)
        return True

    def _menu_screen(self) -> list[tuple[str, bool]]:
        r = self._query("STS")
        n = len(r[1]) if len(r) > 1 else 0
        return [(r[i].strip(), r[i + 1].startswith("*"))
                for i in range(2, 2 + 2 * n, 2) if i + 1 < len(r)]

    def _menu_key(self, code: str, wait: float = 0.35) -> None:
        reply = self._query(f"KEY,{code},P")
        if reply != ["KEY", "OK"]:
            raise RuntimeError(f"Scanner refused key {code}: {','.join(reply)}")
        time.sleep(wait)

    def _menu_goto(self, target: str) -> None:
        for _ in range(16):
            lit = [t for t, hl in self._menu_screen() if hl]
            if lit and lit[0] == target:
                return
            self._menu_key(">")
        raise RuntimeError(f"Couldn't find '{target}' in the Close Call menu")

    def _cc_menu(self, item: str, option: str) -> None:
        try:
            if self._status.cc_mode == "Only":
                self._menu_key("S", 0.8)  # leave Close Call Only first
            self._menu_key("F", 0.3)
            self._menu_key("H", 0.6)
            self._menu_goto(item)
            self._menu_key("E", 0.5)
            self._menu_goto(option)
            self._menu_key("E", 0.6)
        finally:
            # Back out to the scan screen whatever happened (max 3 levels).
            # Choosing "Close Call Only" leaves the menu by itself.
            for _ in range(3):
                if not any(hl for _, hl in self._menu_screen()):
                    break  # no highlighted line: we're out of the menu
                self._query("KEY,.,P")
                time.sleep(0.5)
            with self._lock:
                self._status.busy = ""
                self._bank_history.clear()

    def _update_banks(self, st: Status, line6_raw: str) -> None:
        # Called with the lock held.
        if st.held:
            self._bank_history.clear()  # keep last known state; don't learn
            return
        self._bank_history.append(bank_digits(line6_raw))
        seen = [any(h[i] for h in self._bank_history) for i in range(11)]
        always = [all(h[i] for h in self._bank_history) for i in range(11)]
        if len(self._bank_history) >= 3:
            st.banks_enabled = seen
            # current_bank 11 means the Close Call Hits bank
            blinking = [i + 1 for i in range(11) if seen[i] and not always[i]]
            st.current_bank = blinking[0] if len(blinking) == 1 else st.current_bank

    def set_level(self, which: str, value: int) -> None:
        """which is 'VOL' or 'SQL'; value is clamped to 0-15."""
        value = max(0, min(15, int(value)))
        self.send(f"{which},{value}")
        with self._lock:
            if which == "VOL":
                self._status.volume = value
            else:
                self._status.squelch = value

    def snapshot(self) -> Status:
        with self._lock:
            d = dict(self._status.__dict__)
            d["lines"] = list(d["lines"])
            d["sts_tail"] = list(d["sts_tail"])
            if d["banks_enabled"] is not None:
                d["banks_enabled"] = list(d["banks_enabled"])
            return Status(**d)

    # ---- worker thread ----------------------------------------------------
    def _query(self, cmd: str) -> list[str]:
        assert self._port is not None
        self._port.reset_input_buffer()
        self._port.write((cmd + "\r").encode("ascii"))
        raw = self._port.read_until(b"\r")
        text = raw.decode("latin-1").rstrip("\r")
        if self._on_traffic and not cmd.startswith(("STS", "GLG", "PWR")):
            self._on_traffic(">", cmd)
            self._on_traffic("<", text)
        if not text:
            raise TimeoutError(f"No reply to {cmd}")
        return text.split(",")

    def _run(self) -> None:
        try:
            model = self._query("MDL")
            ver = self._query("VER")
            with self._lock:
                self._status.connected = True
                self._status.model = model[1] if len(model) > 1 else "?"
                self._status.firmware = ver[1] if len(ver) > 1 else "?"
        except Exception as exc:  # noqa: BLE001 - shown to the user
            with self._lock:
                self._status.error = f"Connect failed: {exc}"
            return

        while not self._stop.is_set():
            try:
                # Queued user commands first, so buttons feel instant.
                while not self._cmds.empty():
                    job = self._cmds.get_nowait()
                    if callable(job):  # a menu macro
                        try:
                            job()
                        except Exception as exc:  # noqa: BLE001
                            with self._lock:  # keep it on screen for a while
                                self._status.error = f"Close Call change failed: {exc}"
                            self._error_until = time.monotonic() + 8
                    else:
                        self._query(job)
                self._poll()
                if time.monotonic() > self._error_until:
                    with self._lock:
                        self._status.error = ""
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self._status.error = str(exc)
                time.sleep(1)
            self._stop.wait(self.POLL_INTERVAL)

    def _poll(self) -> None:
        sts = self._query("STS")
        glg = self._query("GLG")
        pwr = self._query("PWR")
        # VOL/SQL change rarely: read them every ~2 s.
        self._slow_tick = (self._slow_tick + 1) % 8
        vol = sql = None
        if self._slow_tick == 0:
            vol = self._query("VOL")
            sql = self._query("SQL")

        with self._lock:
            st = self._status
            form = sts[1] if len(sts) > 1 and sts[0] == "STS" else ""
            n = len(form)
            if form and len(sts) >= 2 + 2 * n:
                raw = [sts[i] for i in range(2, 2 + 2 * n, 2)]
                st.lines = [decode_lcd(t) for t in raw] + [""] * (6 - n)
                st.sts_tail = sts[2 + 2 * n:]
                st.in_menu = form != SCAN_FORM
                if not st.in_menu:
                    st.held = HOLD_GLYPH in raw[0]
                    st.cc_mode = close_call_mode(raw)
                    if st.cc_mode != "Only":  # line 6 shows CC bands then
                        self._update_banks(st, raw[5])
            # GLG: freq, mod, att, ctcss, name1, name2, name3, sql, mute, sys, chan
            if len(glg) >= 12 and glg[0] == "GLG":
                st.frequency_mhz = int(glg[1]) / 10000 if glg[1].isdigit() else None
                st.modulation = glg[2]
                st.name = glg[7]
                st.squelch_open = glg[8] == "1"
                st.muted = glg[9] == "1"
                st.channel = glg[11]
            if len(pwr) >= 2 and pwr[0] == "PWR" and pwr[1].isdigit():
                st.rssi = int(pwr[1])
            if vol and len(vol) > 1 and vol[1].isdigit():
                st.volume = int(vol[1])
            if sql and len(sql) > 1 and sql[1].isdigit():
                st.squelch = int(sql[1])
