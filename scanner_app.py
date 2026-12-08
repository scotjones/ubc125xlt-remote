"""UBC125XLT remote control - desktop GUI (Python + tkinter).

Run with run.bat (uses the local .venv), or:  .venv\\Scripts\\python scanner_app.py
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

from scanner_link import ScannerLink

SUPPORT_URL = "https://www.paypal.me/ScotJones"
SETTINGS_FILE =Path(os.environ.get("APPDATA", Path.home())) / "UBC125XLT Remote" / "settings.json"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(data: dict) -> None:
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass  # not being able to remember the port is never fatal
UPDATE_MS = 150

BG = "#1e1f24"
PANEL = "#2a2c33"
LCD_BG = "#2d3b1f"
LCD_FG = "#d9f2a0"
LCD_DIM = "#6f8a4a"
TEXT = "#e6e6e6"
MUTED = "#8a8f99"
GREEN = "#38d36b"
RED = "#e0524a"
AMBER = "#f2b33d"


def _enable_sharp_text() -> None:
    """Tell Windows we handle DPI ourselves, so text isn't blurry when scaled."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def _icon_path() -> Path:
    """app.ico sits next to the .exe when installed, next to this script in development."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
    return base / "app.ico"


class ScannerApp(tk.Tk):
    def _set_icon(self) -> None:
        try:
            self.iconbitmap(default=str(_icon_path()))
        except tk.TclError:
            pass  # no icon file (e.g. not built yet): keep the default

    def __init__(self) -> None:
        _enable_sharp_text()
        super().__init__()
        self.title("UBC125XLT Remote")
        self._set_icon()
        self.configure(bg=BG)
        self.resizable(False, False)

        self._traffic: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self.link = ScannerLink(on_traffic=lambda d, t: self._traffic.put((d, t)))

        self._key_bodies: dict[str, tuple[int, str]] = {}
        self._notice_text, self._notice_until = "", 0.0
        self._build_styles()
        self._build_scanner()      # left: the scanner itself, drawn
        self.side = ttk.Frame(self, padding=(4, 10, 14, 10))
        self.side.grid(row=0, column=1, sticky="nsew")
        self._build_header()
        self._build_display()
        self._build_banks()
        self._build_controls()
        self._build_levels()
        self._build_log()
        self._bind_keys()

        self.geometry("+20+10")  # top of the screen, so the tall window fits
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._saved_port = True
        self.after(200, self._auto_connect)
        self.after(UPDATE_MS, self._refresh)

    # ---------------------------------------------------------------- layout
    def _build_styles(self) -> None:
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("TFrame", background=BG)
        st.configure("Panel.TFrame", background=PANEL)
        st.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        st.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
        st.configure("Small.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        st.configure("Big.TLabel", background=PANEL, foreground=TEXT,
                     font=("Segoe UI Semibold", 26))
        st.configure("Name.TLabel", background=PANEL, foreground=AMBER,
                     font=("Segoe UI Semibold", 14))
        st.configure("TButton", font=("Segoe UI", 10), padding=(10, 6),
                     background="#3a3d46", foreground=TEXT, borderwidth=0)
        st.map("TButton", background=[("active", "#4a4e59"), ("pressed", "#5a5f6b")])
        st.configure("Main.TButton", font=("Segoe UI Semibold", 12), padding=(16, 10),
                     background="#3b5b8c")
        st.map("Main.TButton", background=[("active", "#4a6fa8")])
        st.configure("Warn.TButton", background="#6b3a3a")
        st.map("Warn.TButton", background=[("active", "#844646")])
        st.configure("TCombobox", fieldbackground="#3a3d46", background="#3a3d46",
                     foreground=TEXT, arrowcolor=TEXT)
        st.map("TCombobox", fieldbackground=[("readonly", "#3a3d46")],
               foreground=[("readonly", TEXT)])
        st.configure("CC.TMenubutton", font=("Segoe UI Semibold", 10), padding=(10, 6),
                     background="#5a4a2a", foreground=TEXT, arrowcolor=TEXT)
        st.map("CC.TMenubutton", background=[("active", "#735f36")])
        st.configure("TCheckbutton", background=BG, foreground=TEXT)
        st.map("TCheckbutton", background=[("active", BG)])

    # ------------------------------------------------ the scanner, drawn
    # Modelled on the photo of the UBC125XLT in the project folder: charcoal
    # body, orange LCD, top-right knob, 4 x 5 key grid. Coordinates below are
    # at 96 dpi and scaled by self.k for the screen's real DPI.
    def _build_scanner(self) -> None:
        # Grow with the DPI, but shrink if the screen is too short for it.
        self.k = min(self.winfo_fpixels("1i") / 96, (self.winfo_screenheight() - 320) / 940)
        W, H = 400, 940
        c = tk.Canvas(self, width=self._s(W), height=self._s(H), bg=BG,
                      highlightthickness=0)
        c.grid(row=0, column=0, padx=(10, 6), pady=6)
        self.cv = c

        # Antenna + connector
        self._rrect(68, 0, 100, 150, 12, fill="#141414", outline="")
        self._rrect(60, 128, 108, 176, 6, fill="#b9bcc0", outline="#8d9095")
        for y in range(134, 172, 6):
            c.create_line(self._s(62), self._s(y), self._s(106), self._s(y), fill="#9a9da2")
        # Knob (scroll control): click left half ◀, right half ▶, centre = push
        self._rrect(298, 120, 350, 190, 10, fill="#161616", outline="")
        for x in range(304, 348, 6):
            c.create_line(self._s(x), self._s(124), self._s(x), self._s(186), fill="#2c2c2c")
        knob = [c.create_rectangle(self._s(292), self._s(115), self._s(356),
                                   self._s(195), fill="", outline="")]
        c.tag_bind(knob[0], "<Button-1>", self._knob_click)
        c.create_text(self._s(324), self._s(206), text="◀ turn ▶   push",
                      fill=MUTED, font=("Segoe UI", self._f(7)))

        # Body and face
        self._rrect(20, 190, 380, 930, 46, fill="#0f0f10", outline="#2a2a2c", width=2)
        self._rrect(32, 214, 368, 918, 38, fill="#3b3c40", outline="")
        # Screen bezel and orange LCD
        self._rrect(52, 228, 348, 470, 28, fill="#0b0b0b", outline="")
        self._rrect(72, 262, 328, 428, 8, fill="#ff8a3d", outline="#c85f1b", width=2)
        self.lcd_items = []
        for i in range(6):
            big = i in (1, 2)
            t = c.create_text(self._s(84), self._s(272 + i * 26), anchor="nw", text="",
                              fill="#3b1503",
                              font=("Consolas", self._f(15 if big else 12), "bold"))
            self.lcd_items.append(t)
        c.create_text(self._s(200), self._s(450), text="UBC125XLT", fill="#e9e9e9",
                      font=("Arial", self._f(13), "bold italic"))

        # Keys: (code, main label, red sub-label, sub side, style, col, row)
        # style: d = dark key, w = white key, f = orange Func key, p = power
        keys = [
            ("H", "Hold", "⌖", "r", "d", 0, 0), ("1", "1", "Pri", "l", "w", 1, 0),
            ("2", "2", "", "", "w", 2, 0), ("3", "3", "Step", "r", "w", 3, 0),
            ("S", "Scan", "", "", "d", 0, 1), ("4", "‹ 4", "", "", "w", 1, 1),
            ("5", "5", "", "", "w", 2, 1), ("6", "6 ›", "", "", "w", 3, 1),
            ("R", "Srch", "Svc", "b", "d", 0, 2), ("7", "7", "Beep", "l", "w", 1, 2),
            ("8", "8", "", "", "w", 2, 2), ("9", "9", "Mod", "r", "w", 3, 2),
            ("L", "L/O", "🔒", "r", "d", 0, 3), ("E", "E", "Pgm", "l", "d", 1, 3),
            ("0", "0", "", "", "w", 2, 3), (".", "● Clr", "", "", "w", 3, 3),
            ("P", "⏻", "", "", "p", 0, 4), ("F", "Func", "", "", "f", 3, 4),
        ]
        for code, main, sub, side, style, col, row in keys:
            self._draw_key(code, main, sub, side, style, 78 + col * 81, 512 + row * 62)

        # Speaker grille
        for r in range(7):
            for col in range(13):
                x = 96 + col * 18 + (9 if r % 2 else 0)
                y = 822 + r * 12
                if x < 318:
                    c.create_oval(self._s(x - 3), self._s(y - 3), self._s(x + 3),
                                  self._s(y + 3), fill="#141414", outline="")
        c.bind("<MouseWheel>", lambda e: self._press(">" if e.delta < 0 else "<"))

    def _f(self, pt: float) -> int:
        """Canvas font size in pixels (negative = pixels in tk), scaled like the drawing."""
        return -int(round(pt * 4 / 3 * self.k))

    def _s(self, v: float) -> int:
        return int(round(v * self.k))

    def _rrect(self, x1, y1, x2, y2, r, **kw):
        s = self._s
        x1, y1, x2, y2, r = s(x1), s(y1), s(x2), s(y2), s(r)
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
               x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.cv.create_polygon(pts, smooth=True, **kw)

    def _draw_key(self, code, main, sub, side, style, cx, cy) -> None:
        c = self.cv
        w, h = 68, 44
        colours = {"d": ("#121212", "#f2f2f2"), "w": ("#f4f4f2", "#111111"),
                   "f": ("#ff6a1a", "#ffffff"), "p": ("#121212", "#f2f2f2")}
        bg, fg = colours[style]
        tag = f"key_{code}"
        self._rrect(cx - w / 2 + 2, cy - h / 2 + 3, cx + w / 2 + 2, cy + h / 2 + 3, 10,
                    fill="#1c1c1e", outline="", tags=tag)  # shadow
        body = self._rrect(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, 10,
                           fill=bg, outline="#000000", tags=tag)
        mx, sx = cx, cx
        if side == "l":
            mx, sx = cx + 14, cx - 16
        elif side == "r":
            mx, sx = cx - 10, cx + 22
        big = style == "w" and len(main) <= 3
        if side == "b":
            c.create_text(self._s(cx - 6), self._s(cy - 7), text=main, fill=fg,
                          font=("Arial", self._f(10), "bold"), tags=tag)
            c.create_text(self._s(cx + 14), self._s(cy + 9), text=sub, fill="#e8392a",
                          font=("Arial", self._f(8), "bold"), tags=tag)
        else:
            c.create_text(self._s(mx), self._s(cy), text=main, fill=fg,
                          font=("Arial", self._f(15 if big else 10), "bold"), tags=tag)
            if sub:
                c.create_text(self._s(sx), self._s(cy), text=sub, fill="#e8392a",
                              font=("Arial", self._f(8), "bold"), tags=tag)
        self._key_bodies[code] = (body, bg)
        c.tag_bind(tag, "<Button-1>", lambda e, k=code: self._key_click(k))
        c.tag_bind(tag, "<Enter>", lambda e: c.config(cursor="hand2"))
        c.tag_bind(tag, "<Leave>", lambda e: c.config(cursor=""))

    def _key_click(self, code: str) -> None:
        body, bg = self._key_bodies[code]
        self.cv.itemconfig(body, fill="#7a7a7a")
        self.after(140, lambda: self.cv.itemconfig(body, fill=bg))
        if code == "P":
            self._notice("The power key is switched off in this app, so "
                         "the scanner can't be turned off by mistake.")
        elif code == "L":
            self._lockout()
        elif code.isdigit() and self._digit_is_bank():
            self._click_bank(10 if code == "0" else int(code))  # same as the box
        else:
            self._press(code)

    def _digit_is_bank(self) -> bool:
        st = self.link.snapshot()
        return (st.connected and not st.held and not st.in_menu
                and st.cc_mode != "Only" and st.banks_enabled is not None)

    def _knob_click(self, event) -> None:
        x = event.x / self.k
        if x < 312:
            self._press("<")
        elif x > 336:
            self._press(">")
        else:
            self._press("^")

    # ------------------------------------------------ side panel
    def _build_header(self) -> None:
        bar = ttk.Frame(self.side, padding=(0, 0, 0, 8))
        bar.grid(row=0, column=0, sticky="ew")
        ttk.Label(bar, text="Port").pack(side="left")
        self.port_var = tk.StringVar(value="")
        self._port_labels: dict[str, str] = {}
        self.port_box = ttk.Combobox(bar, textvariable=self.port_var, width=26,
                                     state="readonly")
        self.port_box.pack(side="left", padx=6)
        self.port_box.bind("<<ComboboxSelected>>", lambda e: self._connect())
        ttk.Button(bar, text="Search", command=self._search).pack(side="left")
        self.conn_label = ttk.Label(bar, text="Not connected", foreground=MUTED)
        self.conn_label.pack(side="left", padx=12)

    # ---- choosing the COM port -----------------------------------------
    # Start-up order: the port used last time (if it's still there and is a
    # Uniden port, or nothing better exists), else whichever port carries
    # Uniden's USB ID. "Search" rescans, and if no port has that ID it asks
    # each non-Bluetooth port "MDL" to find the scanner the slow way.
    def _fill_ports(self) -> list[tuple[str, str, bool]]:
        ports = ScannerLink.port_list()
        self._port_labels = {f"{dev}  ·  {desc}": dev for dev, desc, _ in ports}
        self.port_box["values"] = list(self._port_labels)
        return ports

    def _select_port(self, dev: str) -> None:
        for label, d in self._port_labels.items():
            if d == dev:
                self.port_var.set(label)
                return
        self.port_var.set(dev)

    def _current_port(self) -> str:
        label = self.port_var.get()
        return self._port_labels.get(label, label.split()[0] if label else "")

    def _auto_connect(self) -> None:
        ports = self._fill_ports()
        saved = load_settings().get("port")
        scanners = [dev for dev, _, is_sc in ports if is_sc]
        devices = [dev for dev, _, _ in ports]
        if saved in scanners or (saved in devices and not scanners):
            choice = saved
        elif scanners:
            choice = scanners[0]
        else:
            self.conn_label.config(text="Scanner not found: plug it in, then press "
                                        "Search", foreground=RED)
            return
        self._select_port(choice)
        self._connect()

    def _search(self) -> None:
        self.link.disconnect()  # frees the port so it can be probed too
        ports = self._fill_ports()
        scanners = [dev for dev, _, is_sc in ports if is_sc]
        if scanners:
            self._select_port(scanners[0])
            self._connect()
            return
        candidates = [dev for dev, desc, _ in ports if "bluetooth" not in desc.lower()]
        if not candidates:
            self.conn_label.config(text="No COM ports found: is the scanner plugged "
                                        "in and switched on?", foreground=RED)
            return
        self.conn_label.config(text=f"Asking {len(candidates)} port(s)…", foreground=MUTED)

        def worker():
            found = next((d for d in candidates if ScannerLink.probe(d)), None)
            self.after(0, lambda: self._search_done(found))
        threading.Thread(target=worker, daemon=True).start()

    def _search_done(self, found: str | None) -> None:
        if found:
            self._select_port(found)
            self._connect()
        else:
            self.conn_label.config(text="No scanner answered: check the USB cable, "
                                        "or pick the port yourself", foreground=RED)

    def _build_display(self) -> None:
        # Decoded reception status (from GLG + PWR).
        info = ttk.Frame(self.side, style="Panel.TFrame", padding=14)
        info.grid(row=1, column=0, sticky="ew")
        self.freq_label = ttk.Label(info, text="---.---- MHz", style="Big.TLabel")
        self.freq_label.grid(row=0, column=0, columnspan=3, sticky="w")
        self.name_label = ttk.Label(info, text="", style="Name.TLabel", width=22)
        self.name_label.grid(row=1, column=0, columnspan=3, sticky="w")
        self.detail_label = ttk.Label(info, text="", style="Panel.TLabel")
        self.detail_label.grid(row=2, column=0, columnspan=3, sticky="w", pady=(2, 10))

        self.sq_led = tk.Canvas(info, width=16, height=16, bg=PANEL, highlightthickness=0)
        self.sq_led.grid(row=3, column=0, sticky="w")
        self.sq_dot = self.sq_led.create_oval(2, 2, 14, 14, fill="#444", outline="")
        self.sq_label = ttk.Label(info, text="Squelch closed", style="Panel.TLabel")
        self.sq_label.grid(row=3, column=1, sticky="w", padx=(4, 16))
        self.mute_label = ttk.Label(info, text="", style="Small.TLabel")
        self.mute_label.grid(row=3, column=2, sticky="w")

        ttk.Label(info, text="Signal", style="Small.TLabel").grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(10, 2))
        self.meter = tk.Canvas(info, width=260, height=16, bg="#1a1b1f",
                               highlightthickness=0)
        self.meter.grid(row=5, column=0, columnspan=3, sticky="w")
        self.meter_bar = self.meter.create_rectangle(0, 0, 0, 16, fill=GREEN, outline="")
        self.rssi_label = ttk.Label(info, text="", style="Small.TLabel")
        self.rssi_label.grid(row=6, column=0, columnspan=3, sticky="w")

    def _build_banks(self) -> None:
        ttk.Label(self.side, text="Banks in the scan",
                  font=("Segoe UI Semibold", 10)).grid(row=2, column=0, sticky="w",
                                                      pady=(14, 4))
        box = ttk.Frame(self.side)
        box.grid(row=3, column=0, sticky="w")
        self.bank_boxes = []
        self._bank_pending: dict[int, tuple[bool, float]] = {}
        for n in range(1, 12):  # 1-9, 0 (bank 10), then C (Close Call Hits)
            text = "C" if n == 11 else str(n % 10)
            b = tk.Label(box, text=text, width=3, font=("Segoe UI Semibold", 11),
                         bd=0, padx=4, pady=6, cursor="hand2",
                         highlightthickness=2)
            b.pack(side="left", padx=(14 if n == 11 else (0 if n == 1 else 3), 3))
            b.bind("<Button-1>", lambda e, k=n: self._click_bank(k))
            self.bank_boxes.append(b)
        self.bank_hint = ttk.Label(self.side, text="", foreground=MUTED,
                                   font=("Segoe UI", 9))
        self.bank_hint.grid(row=4, column=0, sticky="w", pady=(4, 0))

    def _click_bank(self, bank: int) -> None:
        st = self.link.snapshot()
        if st.banks_enabled is None:
            return
        if bank == 11:  # Close Call Hits: switched in the Close Call menu
            ok = self.link.set_close_call_hits(not st.banks_enabled[10])
        else:
            ok = self.link.toggle_bank(bank)
        if not ok:
            self.bell()  # held or busy: the hint says why
            return
        # Show the change straight away; polling confirms it within ~2 s.
        now_on = not st.banks_enabled[bank - 1]
        self._bank_pending[bank] = (now_on, time.monotonic() + 2.5)

    def _draw_banks(self, st) -> None:
        now = time.monotonic()
        for n, box in enumerate(self.bank_boxes, start=1):
            on = None if st.banks_enabled is None else st.banks_enabled[n - 1]
            pending = self._bank_pending.get(n)
            if pending and pending[1] > now:
                on = pending[0]
            elif pending:
                del self._bank_pending[n]
            current = st.current_bank == n and not st.held
            if on is None:
                bg, fg = "#2a2c33", MUTED
            elif on:
                bg, fg = ("#2f7d4a" if not st.held else "#3d5545"), TEXT
            else:
                bg, fg = "#2a2c33", "#5d616b"
            box.config(bg=bg, fg=fg,
                       highlightbackground=AMBER if current else BG,
                       highlightcolor=AMBER if current else BG)
        if st.busy:
            hint = f"Setting {st.busy}…"
        elif st.cc_mode == "Only":
            hint = "Close Call Only: press Scan to go back to the banks"
        elif st.banks_enabled is None:
            hint = "Waiting for the scanner to scan, to read the banks…"
        elif st.held:
            hint = "Held: press Scan to change banks"
        else:
            hint = "Click a bank to switch it on or off"
        self.bank_hint.config(text=hint)

    def _build_controls(self) -> None:
        ttk.Label(self.side, text="Close Call",
                  font=("Segoe UI Semibold", 10)).grid(row=5, column=0, sticky="w",
                                                      pady=(14, 4))
        side = ttk.Frame(self.side)
        side.grid(row=6, column=0, sticky="w")
        # Close Call mode picker (drives the scanner's Close Call menu).
        self.cc_button = ttk.Menubutton(side, text="Close Call: ?", style="CC.TMenubutton",
                                        width=24)
        cc_menu = tk.Menu(self.cc_button, tearoff=False, bg=PANEL, fg=TEXT,
                          activebackground="#4a6fa8", font=("Segoe UI", 10))
        for mode, desc in (("Off", "Off"),
                           ("DND", "DND (checks between transmissions)"),
                           ("Pri", "Priority (checks every 2 s)"),
                           ("Only", "Close Call Only (no normal scanning)")):
            cc_menu.add_command(label=desc, command=lambda m=mode: self._set_cc(m))
        self.cc_button["menu"] = cc_menu
        self.cc_button.grid(row=0, column=0, sticky="w")

        ttk.Label(self.side, text="Tip: click the keys on the scanner picture. Not yet "
                                  "confirmed on your scanner: Srch, L/O, E, Clr, Func\n"
                                  "and Push (they do nothing if the scanner refuses). "
                                  "While scanning, number keys switch banks.",
                  foreground=MUTED, font=("Segoe UI", 8), justify="left").grid(
            row=9, column=0, sticky="w", pady=(16, 0))

        # Small support link, pinned to the bottom-left of the side panel.
        # Opens PayPal in the browser; never pops up or blocks anything.
        self.side.grid_rowconfigure(11, weight=1)
        support = ttk.Frame(self.side)
        support.grid(row=11, column=0, sticky="sw", pady=(16, 0))
        ttk.Label(support, text="Free forever. If it's useful, you can",
                  foreground=MUTED, font=("Segoe UI", 8)).pack(side="left")
        link = ttk.Label(support, text="buy me a coffee ☕", foreground=AMBER,
                         font=("Segoe UI", 8, "underline"), cursor="hand2")
        link.pack(side="left", padx=(3, 0))
        link.bind("<Button-1>", lambda e: webbrowser.open(SUPPORT_URL))

    def _build_levels(self) -> None:
        box = ttk.Frame(self.side, padding=(0, 14, 0, 0))
        box.grid(row=7, column=0, sticky="ew")
        self.level_vals = {}
        for col, (which, title) in enumerate((("VOL", "Volume"), ("SQL", "Squelch"))):
            f = ttk.Frame(box)
            f.grid(row=0, column=col, padx=(0, 30))
            ttk.Label(f, text=title).pack(side="left", padx=(0, 6))
            ttk.Button(f, text="−", width=3,
                       command=lambda w=which: self._step_level(w, -1)).pack(side="left")
            val = ttk.Label(f, text="?", width=3, anchor="center",
                            font=("Segoe UI Semibold", 12))
            val.pack(side="left", padx=4)
            ttk.Button(f, text="+", width=3,
                       command=lambda w=which: self._step_level(w, +1)).pack(side="left")
            self.level_vals[which] = val
        self.show_log = tk.BooleanVar(value=False)
        ttk.Checkbutton(box, text="Show command log", variable=self.show_log,
                        command=self._toggle_log).grid(row=1, column=0, columnspan=2,
                                                       sticky="w", pady=(10, 0))
        self.err_label = ttk.Label(self.side, text="", foreground=RED, wraplength=420,
                                   justify="left")
        self.err_label.grid(row=8, column=0, sticky="w", pady=(6, 0))

    def _build_log(self) -> None:
        self.log = tk.Text(self.side, height=10, width=52, bg="#141518", fg=MUTED,
                           font=("Consolas", 9), bd=0, state="disabled")

    def _bind_keys(self) -> None:
        self.bind("<space>", lambda e: self._press("H"))
        self.bind("s", lambda e: self._press("S"))
        self.bind("<Left>", lambda e: self._press("<"))
        self.bind("<Right>", lambda e: self._press(">"))
        self.bind("<Up>", lambda e: self._step_level("VOL", +1))
        self.bind("<Down>", lambda e: self._step_level("VOL", -1))

    # ---------------------------------------------------------------- actions
    def _connect(self) -> None:
        port = self._current_port()
        if not port:
            return
        self._saved_port = False
        try:
            self.link.connect(port)
            self.conn_label.config(text=f"Connecting to {port}…", foreground=MUTED)
        except Exception as exc:  # noqa: BLE001
            busy = "in use by another program?" if "denied" in str(exc) else str(exc)[:60]
            self.conn_label.config(text=f"Can't open {port} ({busy})", foreground=RED)

    def _press(self, code: str) -> None:
        self.link.press(code)

    def _lockout(self) -> None:
        if messagebox.askyesno("Lock out?", "Lock out the current channel/frequency "
                               "so the scanner skips it?\n\n(You can unlock it again on "
                               "the scanner.)"):
            self._press("L")

    def _set_cc(self, mode: str) -> None:
        if not self.link.set_close_call_mode(mode):
            self._notice("Close Call can only be changed while "
                         "scanning: press Scan first")

    def _notice(self, text: str) -> None:
        """Show a message under the controls for a few seconds."""
        self.bell()
        self._notice_text, self._notice_until = text, time.monotonic() + 5

    def _step_level(self, which: str, delta: int) -> None:
        cur = getattr(self.link.snapshot(), "volume" if which == "VOL" else "squelch")
        if cur is None:
            return
        self.link.set_level(which, cur + delta)

    def _toggle_log(self) -> None:
        if self.show_log.get():
            self.log.grid(row=10, column=0, sticky="ew", pady=(10, 0))
        else:
            self.log.grid_remove()

    def _on_close(self) -> None:
        self.link.disconnect()
        self.destroy()

    # ---------------------------------------------------------------- refresh
    def _refresh(self) -> None:
        st = self.link.snapshot()

        if st.connected:
            self.conn_label.config(text=f"{st.model}  ·  {st.firmware}", foreground=GREEN)
            if not self._saved_port:  # remember the port that worked
                save_settings({**load_settings(), "port": self._current_port()})
                self._saved_port = True
        if st.error:
            self.err_label.config(text=st.error)
            if not st.connected:
                self.conn_label.config(text="Not connected", foreground=RED)
        elif time.monotonic() < self._notice_until:
            self.err_label.config(text=self._notice_text)
        else:
            self.err_label.config(text="")

        for item, text in zip(self.lcd_items, st.lines):
            self.cv.itemconfig(item, text=text.ljust(16)[:16])

        if st.frequency_mhz:
            self.freq_label.config(text=f"{st.frequency_mhz:.4f} MHz")
        else:
            self.freq_label.config(text="---.---- MHz")
        self.name_label.config(text=st.name or "")
        bits = []
        if st.channel:
            bits.append(f"Channel {st.channel}")
        if st.modulation:
            bits.append(st.modulation)
        self.detail_label.config(text="   ".join(bits))

        self.sq_led.itemconfig(self.sq_dot, fill=GREEN if st.squelch_open else "#444")
        self.sq_label.config(text="Receiving" if st.squelch_open else "Squelch closed")
        self.mute_label.config(text="Muted" if st.muted else "")

        # PWR RSSI is a raw 0-1023 A/D value. Display scale is a GUESS.
        frac = max(0.0, min(1.0, st.rssi / 1023))
        self.meter.coords(self.meter_bar, 0, 0, 260 * frac, 16)
        self.meter.itemconfig(self.meter_bar, fill=GREEN if st.squelch_open else "#4d6b57")
        self.rssi_label.config(text=f"RSSI {st.rssi}" if st.connected else "")

        for which, val in (("VOL", st.volume), ("SQL", st.squelch)):
            self.level_vals[which].config(text="?" if val is None else str(val))

        self._draw_banks(st)
        cc_names = {"Off": "Off", "DND": "DND", "Pri": "Priority", "Only": "Only"}
        cc_text = "setting…" if st.busy else cc_names.get(st.cc_mode or "", "?")
        self.cc_button.config(text=f"Close Call: {cc_text}")
        self._drain_log()
        self.after(UPDATE_MS, self._refresh)

    def _drain_log(self) -> None:
        lines = []
        while not self._traffic.empty():
            d, t = self._traffic.get_nowait()
            lines.append(f"{d} {t}\n")
        if lines:
            self.log.config(state="normal")
            self.log.insert("end", "".join(lines))
            self.log.see("end")
            self.log.config(state="disabled")


if __name__ == "__main__":
    ScannerApp().mainloop()
