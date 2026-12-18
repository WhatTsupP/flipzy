"""Flipzy — zero-click offline file converter for Windows (personal use).

Drag a file in Explorer / on the Desktop, then tap a key:
    Shift  -> Convert formats       Ctrl -> File tools       Alt -> File actions
The wheel stays open until you drop. Or select files in Explorer and press Shift+Enter.
"""
from __future__ import annotations

import ctypes
import logging
import math
import os
import queue
import shutil
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkf
import subprocess
import traceback
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from pathlib import Path
from tkinter import filedialog, ttk

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    ctypes.windll.user32.SetProcessDPIAware()

from PIL import Image, ImageDraw, ImageFilter, ImageGrab, ImageTk
from tkinterdnd2 import DND_FILES, TkinterDnD

import core
import wheel as W
import ui

HERE = Path(__file__).resolve().parent
APPDIR = core.Settings.path.parent
APPDIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(filename=APPDIR / "som.log", level=logging.INFO, encoding="utf-8",
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("som")

S = core.SETTINGS
Q: queue.Queue = queue.Queue()     # everything other threads want the UI thread to do
user32 = ctypes.windll.user32
THEMES = {
    "dark": dict(label="มืด", icon="moon", CARD="#151517", CARD_LINE="#25252a", FIELD="#3a3a41", BG="#111113", PANEL="#1c1c1f", LINE="#2e2e33", TEXT="#f2f2f3",
                 MUTED="#8e8e93", SEL="#3a3a40", HOV="#2a2a2f", PRESS="#34343a", OK="#5bd68f", ERR="#ff6b6b",
                 key=((30, 30, 33), (62, 62, 68), (46, 46, 51), (236, 236, 238), (150, 150, 156), 200)),
    "light": dict(label="สว่าง", icon="sun", CARD="#ffffff", CARD_LINE="#e3e3e8", FIELD="#d2d2d8", BG="#f5f5f7", PANEL="#ffffff", LINE="#dcdce1", TEXT="#1d1d1f",
                  MUTED="#6e6e73", SEL="#e2e2e8", HOV="#ececf0", PRESS="#dedee4", OK="#1f8f4e", ERR="#d93636",
                  key=((226, 226, 231), (206, 206, 212), (255, 255, 255), (29, 29, 31), (120, 120, 126), 70)),
    "glass": dict(label="Liquid Glass", icon="drop", CARD="#101013", CARD_LINE="#34343c", FIELD="#4a4a54",
                  BG="#000000", PANEL="#1e1e23", LINE="#2c2c32", TEXT="#ffffff",
                  MUTED="#a9a9b0", SEL="#3a3a42", HOV="#2a2a30", PRESS="#34343a", OK="#7be0a4", ERR="#ff8a8a",
                  key=((26, 26, 30), (70, 70, 80), (40, 40, 46), (255, 255, 255), (170, 170, 178), 120)),
}
THEME = S.get("theme") if S.get("theme") in THEMES else "dark"
TH = THEMES[THEME]
BG, PANEL, LINE, TEXT, MUTED = TH["BG"], TH["PANEL"], TH["LINE"], TH["TEXT"], TH["MUTED"]
OK_C, ERR_C = TH["OK"], TH["ERR"]
W.set_theme(THEME)
ui.set_theme(THEME)
W.set_intensity(S.get("intensity", 80))
ui.set_intensity(S.get("intensity", 80))
ui.set_palette(BG=BG, CARD=TH["CARD"], CARD_LINE=TH["CARD_LINE"], LINE=LINE, TEXT=TEXT, MUTED=MUTED,
               FIELD_LINE=TH["FIELD"], ACC=TEXT, ACC_TEXT=BG, MENU=PANEL, SEL=TH["SEL"])
ORANGE = TEXT  # accent is monochrome in the Flipzy look

# Thai-friendly UI fonts (Thai + Latin in one family). First one installed wins.
UI_FONTS = {
    "Prompt": dict(regular="Prompt", semibold="Prompt SemiBold", light="Prompt Light", wheel="Prompt-SemiBold.ttf"),
    "Noto Sans Thai": dict(regular="Noto Sans Thai", semibold="Noto Sans Thai SemiBold", light="Noto Sans Thai Light",
                           wheel="NotoSansThai-SemiBold.ttf"),
    "SF Thonburi": dict(regular="SF Thonburi", semibold="SF Thonburi", light="SF Thonburi", bold=True,
                        wheel="SF Thonburi.ttf"),
    "Leelawadee UI": dict(regular="Leelawadee UI", semibold="Leelawadee UI", light="Leelawadee UI Semilight",
                          bold=True, wheel="LeelaUIb.ttf"),
}
_FONT = {"name": "Leelawadee UI"}


def installed_fonts(root) -> list[str]:
    fams = set(tkf.families(root))
    return [n for n, spec in UI_FONTS.items() if spec["regular"] in fams]


def resolve_font(root):
    have = installed_fonts(root)
    for name in (S.get("font"), "Prompt", "Noto Sans Thai", "Leelawadee UI"):
        if name in have:
            _FONT["name"] = name
            break
    W.set_label_font(UI_FONTS[_FONT["name"]]["wheel"])
    # dropdowns, entries, list boxes and menus use Tk's named fonts
    for named in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont",
                  "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont"):
        try:
            tkf.nametofont(named, root=root).configure(family=UI_FONTS[_FONT["name"]]["regular"], size=10)
        except tk.TclError:
            pass


def HF(size, root=None):
    """Latin display font for the wordmark and section titles (open a/e); falls back to the UI font."""
    if "Montserrat" in set(tkf.families(root)):
        return ("Montserrat", size, "bold")
    return F(size, "semibold")


def F(size, weight="regular"):
    spec = UI_FONTS[_FONT["name"]]
    if weight != "regular" and spec.get("bold") and weight == "semibold":
        return (spec["semibold"], size, "bold")
    return (spec[weight], size)

VK = {"shift": 0x10, "ctrl": 0x11, "alt": 0x12}
KEY_NAMES = {"shift": "Shift", "ctrl": "Ctrl", "alt": "Alt"}
KEY_SYMBOL = {"shift": "⇧", "ctrl": "Ctrl", "alt": "Alt"}
KINDS = ["convert", "tools", "actions"]
KIND_TITLE = {"convert": "Convert formats", "tools": "File tools", "actions": "File actions"}
EXPLORER_CLASSES = {"CabinetWClass", "ExploreWClass", "Progman", "WorkerW"}


# ------------------------------------------------------------------ win32 helpers
class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def cursor():
    p = POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


user32.WindowFromPoint.restype = wintypes.HWND
user32.WindowFromPoint.argtypes = [POINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND


def class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def root_class_at(x, y):
    h = user32.WindowFromPoint(POINT(x, y))
    return class_name(user32.GetAncestor(h, 2)) if h else ""


def window_pid(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def monitor_scale_and_area(x, y):
    mon = user32.MonitorFromPoint(POINT(x, y), 2)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(mi)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    dx, dy = ctypes.c_uint(), ctypes.c_uint()
    try:
        ctypes.windll.shcore.GetDpiForMonitor(mon, 0, ctypes.byref(dx), ctypes.byref(dy))
        dpi = dx.value or 96
    except Exception:
        dpi = 96
    r = mi.rcWork
    return dpi / 96, (r.left, r.top, r.right, r.bottom)


def force_foreground(hwnd):
    fg = user32.GetForegroundWindow()
    a = user32.GetWindowThreadProcessId(fg, None)
    b = ctypes.windll.kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(a, b, True)
    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    user32.AttachThreadInput(a, b, False)


class MARGINS(ctypes.Structure):
    _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]


def dark_titlebar(widget):
    """Style the window frame for the theme; Liquid Glass gets the Windows 11 acrylic backdrop."""
    try:
        hwnd = toplevel_hwnd(widget)
        dwm = ctypes.windll.dwmapi
        v = ctypes.c_int(0 if THEME == "light" else 1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(v), ctypes.sizeof(v))
        v = ctypes.c_int(2)  # rounded corners
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(v), ctypes.sizeof(v))
        if THEME == "glass":
            m = MARGINS(-1, -1, -1, -1)
            dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(m))
            v = ctypes.c_int(3)  # DWMSBT_TRANSIENTWINDOW = acrylic
            dwm.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass


def logo_image():
    p = HERE / "flipzy_logo.png"
    if not p.exists():
        return None
    im = Image.open(p).convert("RGBA")
    if THEME == "light":  # white mark -> near-black mark
        dark = Image.new("RGBA", im.size, (29, 29, 31, 0))
        dark.putalpha(im.getchannel("A"))
        im = dark
    return im


def toplevel_hwnd(widget):
    widget.update_idletasks()
    return user32.GetParent(widget.winfo_id()) or widget.winfo_id()


# ------------------------------------------------------------------ explorer selection (keyboard mode)
def explorer_selection() -> list[Path]:
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        shell = win32com.client.Dispatch("Shell.Application")
        fg = user32.GetForegroundWindow()
        cls = class_name(fg)
        if cls in ("Progman", "WorkerW"):
            try:
                desk = shell.Windows().FindWindowSW(0, 0, 8, 0, 1)
                return [Path(i.Path) for i in desk.Document.SelectedItems()]
            except Exception:
                return []
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(fg, title, 512)
        cands = []
        for w in shell.Windows():
            try:
                if int(w.HWND) == int(fg):
                    cands.append(w)
            except Exception:
                pass
        # several tabs share one window: prefer the one named like the window title
        cands.sort(key=lambda w: 0 if (w.LocationName or "") and title.value.startswith(w.LocationName) else 1)
        for w in cands:
            sel = [Path(i.Path) for i in w.Document.SelectedItems()]
            if sel:
                return sel
    except Exception:
        log.exception("selection")
    return []


# ------------------------------------------------------------------ low-level keyboard hook
class KeyHook(threading.Thread):
    WH_KEYBOARD_LL, HC_ACTION = 13, 0
    NAV = {0x25, 0x26, 0x27, 0x28, 0x0D, 0x1B, 0x09}

    class KBD(ctypes.Structure):
        _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    def __init__(self):
        super().__init__(daemon=True)
        self.wheel_keys = False   # set by UI while the wheel is open in keyboard/click mode
        self.swallowed = set()

    def run(self):
        HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = wintypes.HHOOK

        def proc(n, wp, lp):
            try:
                if n == self.HC_ACTION:
                    k = ctypes.cast(lp, ctypes.POINTER(self.KBD)).contents
                    vk, is_down = k.vkCode, wp in (0x100, 0x104)
                    if not is_down and vk in self.swallowed:
                        self.swallowed.discard(vk)
                        return 1
                    if self.wheel_keys:
                        if vk in self.NAV:
                            if is_down:
                                Q.put(("wheel_key", vk))
                                self.swallowed.add(vk)
                            return 1
                        if is_down and vk in (0x10, 0xA0, 0xA1, 0x11, 0xA2, 0xA3, 0x12, 0xA4, 0xA5):
                            Q.put(("wheel_mod", vk))
                            if vk in (0x12, 0xA4, 0xA5):
                                self.swallowed.add(vk)
                                return 1
                    elif (is_down and vk == 0x0D and S.get("keyboard") and down(0x10) and not down(0x11)
                          and not down(0x12)):
                        if class_name(user32.GetForegroundWindow()) in EXPLORER_CLASSES:
                            Q.put(("open_keyboard",))
                            self.swallowed.add(vk)
                            return 1
            except Exception:
                pass
            return user32.CallNextHookEx(None, n, wp, lp)

        self._proc = HOOKPROC(proc)
        self.hook = user32.SetWindowsHookExW(self.WH_KEYBOARD_LL, self._proc, None, 0)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))


# ------------------------------------------------------------------ items for each wheel
def wheel_items(kind: str, files: list[Path]) -> list[dict]:
    first = files[0]
    cat = core.category(first)
    if kind == "convert":
        targets = core.convert_targets(cat, first) or ["zip"]
        return [{"key": t, "label": "EXTRACT" if t == "extract" else t.upper()} for t in targets[:10]]
    if kind == "tools":
        out = []
        for t in core.tool_list(cat)[:10]:
            lab, sub = core.TOOL_LABEL[t]
            out.append({"key": t, "label": lab, "icon": W.ICONS.get(t), "sub": sub,
                        "disabled": t in core.TOOL_NEEDS_MULTI and len(files) < 2})
        return out
    return [{"key": a, "label": core.ACTION_LABEL[a][0], "icon": W.ICONS.get(a)} for a in core.ACTIONS]


def hub_caption(kind, files, items, hover):
    if isinstance(hover, int) and not items[hover].get("disabled"):
        return items[hover]["label"].upper()
    if len(files) > 1:
        return f"{len(files)} FILES"
    return {"convert": "CONVERT", "tools": "TOOLS", "actions": "ACTIONS"}[kind]


# ------------------------------------------------------------------ the wheel window
class Wheel:
    def __init__(self, app):
        self.app = app
        self.top = tk.Toplevel(app.root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.geometry("10x10+-2000+-2000")
        self.top.update_idletasks()
        self.hwnd = toplevel_hwnd(self.top)
        W.make_layered(self.hwnd)
        W.blank_layered(self.hwnd)   # mapped once, transparent; never withdrawn again (no opaque flash)
        self.shown = False
        self.top.drop_target_register(DND_FILES)
        self.top.dnd_bind("<<DropEnter>>", self.on_enter)
        self.top.dnd_bind("<<DropPosition>>", self.on_pos)
        self.top.dnd_bind("<<DropLeave>>", self.on_leave)
        self.top.dnd_bind("<<Drop>>", self.on_drop)
        self.top.bind("<Motion>", self.on_motion)
        self.top.bind("<Button-1>", self.on_click)
        self.top.deiconify()
        self.mode = None          # None | "catch" | "drag" | "click"
        self.kind = "convert"
        self.files: list[Path] = []
        self.hover = None
        self.arts = {}
        self.pos = (0, 0)
        self.scale = 1.0
        self.dropped = False

    # --- showing
    def _place(self, x, y):
        sc, (l, t, r, b) = monitor_scale_and_area(x, y)
        self.scale = sc * S.get("wheel_size", 420) / 420
        size = W.Geo(1, self.scale).size
        wx = min(max(x - size // 2, l), r - size)
        wy = min(max(y - size // 2, t), b - size)
        self.pos = (wx, wy)   # UpdateLayeredWindow moves/sizes the window together with its pixels

    def _blit(self, img):
        if W.needs_backdrop() and self.mode != "catch":
            img = self._glassify(img)
        W.update_layered(self.hwnd, img, *self.pos)

    def _glassify(self, img):
        if getattr(self, "_bd", None) is None or self._bd[0] != (self.pos, img.size):
            x, y = self.pos
            vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
            try:
                grab = ImageGrab.grab((x - vx, y - vy, x - vx + img.width, y - vy + img.height), all_screens=True)
                bd = W.glass_backdrop(grab, self.scale)
            except Exception:
                bd = Image.new("RGBA", img.size, (30, 30, 36, 255))
            disc = Image.new("L", img.size, 0)
            g = W.Geo(1, self.scale)
            ImageDraw.Draw(disc).ellipse([g.c - g.R, g.c - g.R, g.c + g.R, g.c + g.R], 255)
            bd.putalpha(disc)
            self._bd = ((self.pos, img.size), bd)
        out = self._bd[1].copy()
        out.alpha_composite(img)
        return out

    def show_catch(self, x, y, kind):
        self.kind, self.mode, self.files, self.hover, self.arts, self.dropped = kind, "catch", [], None, {}, False
        self._bd = None
        self._place(x, y)
        self._blit(W.catch_image(self.scale))
        self.shown = True

    def show_files(self, files, kind, mode, at=None):
        self.files, self.kind, self.mode, self.arts, self.dropped = files, kind, mode, {}, False
        self.hover = 0 if mode == "click" and at is None else None
        if at is not None or not self.shown:
            self._place(*(at or cursor()))
        self.app.hook.wheel_keys = mode == "click"
        self.render()
        self.shown = True

    def art(self):
        if self.kind not in self.arts:
            self.arts[self.kind] = W.WheelArt(wheel_items(self.kind, self.files), self.scale, self.kind)
        return self.arts[self.kind]

    def render(self):
        if not self.files:
            return
        a = self.art()
        self._blit(a.frame(self.hover, hub_caption(self.kind, self.files, a.items, self.hover)))

    def set_kind(self, kind):
        if kind != self.kind and self.mode in ("drag", "click", "catch"):
            self.kind = kind
            if self.hover is not None and self.files:
                self.hover = min(self.hover, len(self.art().items) - 1) if self.mode == "click" else None
            self.render()

    def hide(self):
        self.mode, self.files, self.hover = None, [], None
        self.app.hook.wheel_keys = False
        self.shown = False
        self._bd = None
        W.blank_layered(self.hwnd)

    @property
    def visible(self):
        return self.mode is not None

    def hit(self, xr, yr):
        if not self.files:
            return None
        return self.art().g.hit(xr - self.pos[0], yr - self.pos[1])

    # --- drag & drop
    def on_enter(self, e):
        try:
            files = [Path(p) for p in self.top.tk.splitlist(e.data)]
        except Exception:
            files = []
        if not files:
            return "refuse_drop"
        if self.mode in ("catch", "drag", None):
            if self.mode is None:      # dragged onto the hidden-but-mapped wheel somehow
                return "refuse_drop"
            self.show_files(files, self.kind, "drag")
        return self.on_pos(e)

    def on_pos(self, e):
        h = self.hit(int(e.x_root), int(e.y_root))
        h = h if isinstance(h, int) else None
        if h != self.hover:
            self.hover = h
            self.render()
        ok = h is not None and not self.art().items[h].get("disabled")
        return "copy" if ok else "refuse_drop"

    def on_leave(self, e):
        if self.hover is not None:
            self.hover = None
            self.render()

    def on_drop(self, e):
        h = self.hit(int(e.x_root), int(e.y_root))
        files = [Path(p) for p in self.top.tk.splitlist(e.data)] or self.files
        kind = self.kind
        items = self.art().items if self.files else []
        self.dropped = True
        self.hide()
        if isinstance(h, int) and h < len(items) and not items[h].get("disabled"):
            self.app.root.after(10, lambda: self.app.run(kind, items[h]["key"], files))
            return "copy"
        return "refuse_drop"

    # --- keyboard / click mode
    def on_motion(self, e):
        if self.mode != "click":
            return
        h = self.hit(e.x_root, e.y_root)
        if isinstance(h, int) and h != self.hover:
            self.hover = h
            self.render()

    def on_click(self, e):
        if self.mode != "click":
            return
        h = self.hit(e.x_root, e.y_root)
        if h == "hub" or h is None:
            return self.hide()
        self.choose(h)

    def choose(self, h):
        items = self.art().items
        if h is None or items[h].get("disabled"):
            return
        kind, files = self.kind, self.files
        self.hide()
        self.app.run(kind, items[h]["key"], files)

    def key(self, vk):
        if self.mode != "click":
            return
        n = len(self.art().items)
        h = self.hover if self.hover is not None else -1
        if vk in (0x27, 0x28):     # right / down
            self.hover = (h + 1) % n
        elif vk in (0x25, 0x26):   # left / up
            self.hover = (h - 1) % n
        elif vk == 0x09:           # tab: next wheel
            self.kind = KINDS[(KINDS.index(self.kind) + 1) % 3]
            self.hover = 0
        elif vk == 0x0D:
            return self.choose(self.hover)
        elif vk == 0x1B:
            return self.hide()
        self.render()


# ------------------------------------------------------------------ progress panel
class Progress:
    def __init__(self, app):
        self.app = app
        self.top = tk.Toplevel(app.root, bg=LINE)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.withdraw()
        self.body = tk.Frame(self.top, bg=BG)
        self.body.pack(fill="both", expand=True, padx=1, pady=1)
        self.rows = {}
        self.hide_at = None
        self.top.bind("<Enter>", lambda e: setattr(self, "hide_at", None))
        self.top.bind("<Leave>", lambda e: self._arm())

    def add(self, jid, title):
        f = tk.Frame(self.body, bg=BG, padx=14, pady=9, cursor="hand2")
        f.pack(fill="x")
        top = tk.Frame(f, bg=BG)
        top.pack(fill="x")
        dot = tk.Label(top, text="●", fg=ORANGE, bg=BG, font=F(9))
        dot.pack(side="left")
        lab = tk.Label(top, text=title, bg=BG, fg=TEXT, font=F(10, "semibold"), anchor="w")
        lab.pack(side="left", padx=(6, 0))
        st = tk.Label(f, text="กำลังทำ…", bg=BG, fg=MUTED, font=F(9), anchor="w")
        st.pack(fill="x")
        bar = ttk.Progressbar(f, mode="indeterminate", length=300, style="Flipzy.Horizontal.TProgressbar")
        bar.pack(fill="x", pady=(5, 0))
        bar.start(12)
        self.rows[jid] = dict(frame=f, dot=dot, status=st, bar=bar, outs=[])
        for w in (f, top, dot, lab, st):
            w.bind("<Button-1>", lambda e, j=jid: self.open(j))
        while len(self.rows) > 6:
            old = next(iter(self.rows))
            self.rows.pop(old)["frame"].destroy()
        self.hide_at = None
        self.show()

    def progress(self, jid, f):
        r = self.rows.get(jid)
        if not r:
            return
        if str(r["bar"]["mode"]) == "indeterminate":
            r["bar"].stop()
            r["bar"].configure(mode="determinate", maximum=100)
        r["bar"]["value"] = f * 100
        r["status"]["text"] = f"{int(f * 100)}%"

    def done(self, jid, outs, err=None):
        r = self.rows.get(jid)
        if not r:
            return
        r["bar"].stop()
        r["bar"].pack_forget()
        if err:
            r["dot"]["fg"] = ERR_C
            r["status"].configure(text=err[:140], fg=ERR_C, wraplength=300, justify="left")
        else:
            r["outs"] = outs
            r["dot"]["fg"] = OK_C
            names = ", ".join(p.name for p in outs[:2]) + (f" +{len(outs) - 2}" if len(outs) > 2 else "")
            size = sum(p.stat().st_size for p in outs if p.is_file())
            extra = f" · {human(size)}" if size else ""
            r["status"].configure(text=f"✓ {names}{extra}   — คลิกเพื่อดูไฟล์", fg=OK_C)
        self.show()
        self._arm()

    def _arm(self):
        if not any(x["bar"].winfo_ismapped() for x in self.rows.values()):
            self.hide_at = time.time() + 6

    def tick(self):
        if self.hide_at and time.time() > self.hide_at:
            self.hide_at = None
            self.top.withdraw()
            for r in self.rows.values():
                r["frame"].destroy()
            self.rows.clear()

    def open(self, jid):
        r = self.rows.get(jid)
        if r and r["outs"]:
            core.reveal(r["outs"][0])

    def show(self):
        self.top.update_idletasks()
        w = 340
        h = self.body.winfo_reqheight() + 2
        _, (l, t, rr, b) = monitor_scale_and_area(*cursor())
        self.top.geometry(f"{w}x{h}+{rr - w - 16}+{b - h - 16}")
        self.top.deiconify()
        self.top.lift()


def human(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


# ------------------------------------------------------------------ small dialogs
class Ask(tk.Toplevel):
    """Compact dialog near the cursor, returns dict via callback."""

    def __init__(self, app, title, fields, on_ok):
        super().__init__(app.root, bg=BG, padx=18, pady=14)
        self.title(title)
        self.after(10, lambda: dark_titlebar(self))
        self.attributes("-topmost", True)
        self.resizable(False, False)
        tk.Label(self, text=title, bg=BG, fg=TEXT, font=F(12, "semibold")).grid(row=0, column=0, columnspan=2,
                                                                                    sticky="w", pady=(0, 8))
        self.vars = {}
        for i, (key, label, default) in enumerate(fields, 1):
            tk.Label(self, text=label, bg=BG, fg=MUTED, font=F(10)).grid(row=i, column=0, sticky="w",
                                                                                         pady=3)
            v = tk.StringVar(value=default)
            e = ttk.Entry(self, textvariable=v, width=14, font=F(10))
            e.grid(row=i, column=1, padx=(10, 0), pady=3)
            if i == 1:
                e.focus_set()
                e.select_range(0, "end")
            self.vars[key] = v
        b = tk.Frame(self, bg=BG)
        b.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ui.RoundButton(b, "ยกเลิก", self.destroy, font=F(10)).pack(side="right")
        ui.RoundButton(b, "ตกลง", self.ok, kind="accent", font=F(10, "semibold")).pack(side="right", padx=6)
        self.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.on_ok = on_ok
        x, y = cursor()
        self.geometry(f"+{x - 120}+{y - 60}")
        self.after(30, lambda: force_foreground(toplevel_hwnd(self)))

    def ok(self):
        vals = {k: v.get() for k, v in self.vars.items()}
        self.destroy()
        self.on_ok(vals)


# ------------------------------------------------------------------ floating file
class Float(tk.Toplevel):
    def __init__(self, app, path: Path):
        super().__init__(app.root, bg=LINE)
        self.path = path
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        bar = tk.Frame(self, bg=PANEL, height=26, cursor="fleur")
        bar.pack(fill="x", padx=1, pady=(1, 0))
        tk.Label(bar, text=path.name[:40], bg=PANEL, fg=TEXT, font=F(9)).pack(side="left", padx=8)
        x = tk.Label(bar, text="✕", bg=PANEL, fg=MUTED, font=F(10), cursor="hand2")
        x.pack(side="right", padx=8)
        x.bind("<Button-1>", lambda e: self.destroy())
        for w in bar.winfo_children()[:1] + [bar]:
            w.bind("<Button-1>", self._start)
            w.bind("<B1-Motion>", self._move)
        body = tk.Label(self, bg=BG, cursor="hand2")
        body.pack(padx=1, pady=1)
        self.photo = None
        if core.category(path) == "image":
            try:
                im = core._pil_open(path)
                im.thumbnail((360, 360))
                self.photo = ImageTk.PhotoImage(im)
                body.configure(image=self.photo)
            except Exception:
                pass
        if not self.photo:
            body.configure(text=f"\n{core.CAT_LABEL[core.category(path)]}\n{path.name}\n", font=F(11),
                           width=28, fg=TEXT)
        # drag the file back out of the float window
        body.drag_source_register(1, DND_FILES)
        body.dnd_bind("<<DragInitCmd>>", lambda e: (("copy", "move", "link"), DND_FILES, (str(path),)))
        body.bind("<Double-Button-1>", lambda e: os.startfile(path))
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="เปิด", command=lambda: os.startfile(path))
        menu.add_command(label="แสดงในโฟลเดอร์", command=lambda: core.reveal(path))
        menu.add_command(label="คัดลอกไฟล์", command=lambda: core.copy_files_to_clipboard([path]))
        menu.add_separator()
        menu.add_command(label="ปิด", command=self.destroy)
        for w in (self, body, bar):
            w.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
        cx, cy = cursor()
        self.geometry(f"+{cx + 20}+{cy - 40}")

    def _start(self, e):
        self._dx, self._dy = e.x_root - self.winfo_x(), e.y_root - self.winfo_y()

    def _move(self, e):
        self.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")


# ------------------------------------------------------------------ home window (the app)
CAT_TABS = [("image", "Image", "photo.png"), ("video", "Video", "clip.mp4"), ("audio", "Audio", "song.wav"),
            ("pdf", "PDF", "doc.pdf"), ("word", "Documents", "report.docx"), ("slides", "Slides", "deck.pptx"),
            ("sheet", "Spreadsheets", "data.xlsx"), ("subtitle", "Subtitles", "movie.srt"),
            ("archive", "Archives", "files.zip")]


def keycap(sym: str, name: str, scale=1.0) -> Image.Image:
    s = scale
    w, h = int(80 * s), int(72 * s)
    pad = int(10 * s)
    im = Image.new("RGBA", (w + pad * 2, h + pad * 2), (255, 255, 255, 0))
    sh = Image.new("L", im.size, 0)
    ImageDraw.Draw(sh).rounded_rectangle([pad, pad + 4 * s, pad + w, pad + h + 4 * s], 10 * s, fill=110)
    sh = sh.filter(ImageFilter.GaussianBlur(4 * s))
    shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
    base, edge, top, ink, sub, shade = TH["key"]
    shadow.putalpha(sh.point(lambda v: v * shade // 255))
    im.alpha_composite(shadow)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([pad, pad, pad + w, pad + h], 10 * s, fill=base, outline=edge)
    d.rounded_rectangle([pad + 2 * s, pad + 1 * s, pad + w - 2 * s, pad + h - 7 * s], 9 * s, fill=top)
    d.text((pad + 12 * s, pad + 10 * s), sym, font=W.font("seguisym.ttf" if len(sym) == 1 else "segoeui.ttf",
                                                       int((24 if len(sym) == 1 else 15) * s)), fill=ink)
    d.text((pad + 12 * s, pad + h - 26 * s), name.lower(), font=W.font("segoeui.ttf", int(10 * s)), fill=sub)
    return im


class Home:
    def __init__(self, app):
        self.app = app
        r = self.win = tk.Toplevel(app.root, bg=BG)
        r.title("Flipzy")
        r.protocol("WM_DELETE_WINDOW", r.withdraw)
        try:
            r.iconphoto(True, ImageTk.PhotoImage(app.icon_image.resize((64, 64))))
        except Exception:
            pass
        self.sc = monitor_scale_and_area(*cursor())[0]
        sc = self.sc
        r.geometry(f"{int(1040 * sc)}x{int(760 * sc)}")
        r.after(10, lambda: dark_titlebar(r))
        r.minsize(int(900 * sc), int(700 * sc))

        head = tk.Frame(r, bg=BG)
        head.pack(fill="x", padx=int(28 * sc), pady=(int(18 * sc), 0))
        mark = logo_image() or app.icon_image.copy()
        mark.thumbnail((int(34 * sc), int(34 * sc)), Image.LANCZOS)
        self.logo = ImageTk.PhotoImage(mark)
        tk.Label(head, image=self.logo, bg=BG).pack(side="left", padx=(0, 10))
        tk.Label(head, text="Flipzy", bg=BG, fg=TEXT, font=HF(19, r)).pack(side="left")
        tk.Label(head, text="ลากไฟล์ แตะปุ่ม เปลี่ยนนามสกุล — ทำงานในเครื่อง", bg=BG, fg=MUTED,
                 font=F(10)).pack(side="left", padx=12)
        ui.RoundButton(head, "ตั้งค่า", app.open_settings, font=F(10), padx=22).pack(side="right")

        self.title = tk.Label(r, text="Image tools", bg=BG, fg=TEXT, font=HF(24, r))
        self.title.pack(pady=(int(10 * sc), int(6 * sc)))

        tabs = tk.Frame(r, bg=BG)
        tabs.pack()
        self.tab_btns = {}
        for key, lab, _ in CAT_TABS:
            b = ui.RoundButton(tabs, lab, lambda k=key: self.set_cat(k), kind="ghost", font=F(10), padx=14, pady=4)
            b.pack(side="left", padx=2)
            self.tab_btns[key] = b

        self.canvas = tk.Canvas(r, bg=BG, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=int(20 * sc))
        self.hint = tk.Label(r, bg=BG, fg=MUTED, font=F(10), justify="center")
        self.hint.pack(pady=(0, int(18 * sc)))
        self.canvas.bind("<Configure>", lambda e: self.draw())
        self.canvas.bind("<Motion>", self.on_motion)
        self.canvas.bind("<Leave>", lambda e: self.on_motion(None))
        self.canvas.bind("<Button-1>", self.on_click)

        r.drop_target_register(DND_FILES)
        r.dnd_bind("<<Drop>>", self.on_drop)
        self.cat = "image"
        self.hover = {"convert": 0, "tools": 1}
        self.user_hover = None
        self.panels = {}
        self.photos = []
        self.set_cat("image")
        self.demo()

    def set_cat(self, cat):
        self.cat = cat
        for k, b in self.tab_btns.items():
            b.set_kind("accent" if k == cat else "ghost")
        name = dict((k, l) for k, l, _ in CAT_TABS)[cat]
        self.title["text"] = f"{name} tools"
        sample = Path(dict((k, f) for k, _, f in CAT_TABS)[cat])
        self.items = {"convert": wheel_items("convert", [sample]), "tools": wheel_items("tools", [sample, sample])}
        self.arts = {k: W.WheelArt(v, 0.78 * self.sc, k) for k, v in self.items.items()}
        self.hover = {"convert": 0, "tools": min(1, len(self.items["tools"]) - 1)}
        self.update_hint()
        self.draw()

    def update_hint(self):
        k = {kind: KEY_NAMES[S[f"key_{kind}"]] for kind in KINDS}
        self.hint["text"] = (f"เริ่มลากไฟล์ แล้วแตะปุ่ม — {k['convert']} แปลงไฟล์ · {k['tools']} เครื่องมือ · "
                             f"{k['actions']} จัดการไฟล์   วงล้อจะค้างไว้จนกว่าจะปล่อยไฟล์\n"
                             f"หรือเลือกไฟล์ใน Explorer แล้วกด Shift+Enter · ลากไฟล์มาวางในหน้านี้ก็ได้ · "
                             f"เปลี่ยนปุ่มได้ในการตั้งค่า")

    def draw(self):
        c = self.canvas
        c.delete("all")
        self.photos = []
        W_, H_ = c.winfo_width(), c.winfo_height()
        if W_ < 50:
            return
        sc = self.sc
        c.create_line(W_ / 2, 10 * sc, W_ / 2, H_ - 10 * sc, fill=LINE)
        self.panels = {}
        for i, kind in enumerate(("convert", "tools")):
            cx = W_ / 4 + i * W_ / 2
            key = S[f"key_{kind}"]
            cap = ImageTk.PhotoImage(keycap(KEY_SYMBOL[key], KEY_NAMES[key], sc))
            self.photos.append(cap)
            c.create_image(cx, 55 * sc, image=cap)
            c.create_text(cx, 112 * sc, text=KIND_TITLE[kind], fill=MUTED, font=F(10))
            a = self.arts[kind]
            h = self.hover[kind]
            items = self.items[kind]
            img = Image.new("RGBA", (a.g.size, a.g.size), tuple(int(BG[i:i + 2], 16) for i in (1, 3, 5)) + (255,))
            img.alpha_composite(a.frame(h, hub_caption(kind, [Path("x")], items, h)))
            ph = ImageTk.PhotoImage(img)
            self.photos.append(ph)
            wy = 130 * sc + a.g.size / 2
            c.create_image(cx, wy, image=ph)
            self.panels[kind] = (cx - a.g.size / 2, wy - a.g.size / 2)
            sub = ""
            if isinstance(h, int):
                it = items[h]
                sub = f"Convert to {it['label'].upper()}" if kind == "convert" else it.get("sub", "").capitalize()
                if kind == "tools":
                    sub = f"{it['label']} — {it.get('sub', '')}"
            c.create_text(cx, wy + a.g.size / 2 + 8 * sc, text=sub, fill=MUTED, font=F(10))

    def on_motion(self, e):
        if e is None:
            self.user_hover = None
            return
        for kind, (x0, y0) in self.panels.items():
            h = self.arts[kind].g.hit(e.x - x0, e.y - y0)
            if isinstance(h, int):
                self.user_hover = time.time()
                if self.hover[kind] != h:
                    self.hover[kind] = h
                    self.draw()
                return

    def on_click(self, e):
        f = filedialog.askopenfilenames(parent=self.win, title="เลือกไฟล์ที่จะแปลง")
        if f:
            self.app.wheel.show_files([Path(p) for p in f], "convert", "click", at=cursor())

    def on_drop(self, e):
        files = [Path(p) for p in self.win.tk.splitlist(e.data)]
        if files:
            self.app.root.after(50, lambda: self.app.wheel.show_files(files, "convert", "click", at=cursor()))
        return "copy"

    def demo(self):
        # gently cycle the highlighted slice like a live demo, unless the user is pointing at a wheel
        if self.win.state() != "withdrawn" and not (self.user_hover and time.time() - self.user_hover < 4):
            for kind in ("convert", "tools"):
                n = len(self.items[kind])
                self.hover[kind] = ((self.hover[kind] or 0) + 1) % n
            self.draw()
        self.win.after(1400, self.demo)

    def show(self):
        self.win.deiconify()
        self.win.lift()
        force_foreground(toplevel_hwnd(self.win))


# ------------------------------------------------------------------ settings window
class SettingsWin(tk.Toplevel):
    def __init__(self, app):
        sc = monitor_scale_and_area(*cursor())[0]
        P = lambda v: int(v * sc)  # noqa: E731
        super().__init__(app.root, bg=BG, padx=P(16), pady=P(14))
        self.app = app
        self.title("Flipzy — ตั้งค่า")
        self.after(10, lambda: dark_titlebar(self))
        self.resizable(False, False)
        CARD = TH["CARD"]
        body_f, row_f, head_f, sub_f = F(9), F(10), F(12, "semibold"), F(10, "semibold")
        field_w, field_h = P(190), P(30)
        card_w = P(540)

        def card():
            c = ui.Card(self, pad=P(16), radius=P(16), width=card_w)
            c.pack(fill="x", pady=(0, P(8)))
            c.body.columnconfigure(0, weight=1)
            return c.body

        def text(parent, t, font=body_f, fg=TEXT, **grid):
            w = tk.Label(parent, text=t, bg=CARD, fg=fg, font=font, anchor="w", justify="left")
            w.grid(sticky="w", **grid)
            return w

        # ---- appearance
        c1 = card()
        text(c1, "รูปลักษณ์", head_f, row=0, column=0, columnspan=2)
        text(c1, "ธีม", sub_f, row=1, column=0, columnspan=2, pady=(P(2), P(5)))
        self.theme = tk.StringVar(value=THEME)
        opts = [(k, t["label"], ui.GLYPH[t["icon"]]) for k, t in THEMES.items()]
        ui.Segmented(c1, opts, self.theme, F(10), height=P(36)).grid(row=2, column=0, columnspan=2, sticky="ew")
        text(c1, "ความเข้ม", sub_f, row=3, column=0, pady=(P(12), 0))
        self.intensity = tk.IntVar(value=int(S.get("intensity", 80)))
        pct = ui.PillBox(c1, P(58), P(26))
        pct.grid(row=3, column=1, sticky="e", pady=(P(12), 0))
        pct_txt = pct.create_text(P(29), P(13), text="", fill=TEXT, font=F(9))
        self.intensity.trace_add("write", lambda *a: pct.itemconfigure(pct_txt, text=f"{self.intensity.get()}%"))
        pct.itemconfigure(pct_txt, text=f"{self.intensity.get()}%")
        sl = tk.Frame(c1, bg=CARD)
        sl.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(P(2), 0))
        sl.columnconfigure(1, weight=1)
        tk.Label(sl, text=ui.GLYPH["sun"], bg=CARD, fg=TEXT, font=(ui.ICON_FONT, 14)).grid(row=0, column=0)
        ui.Slider(sl, self.intensity, height=P(28)).grid(row=0, column=1, sticky="ew", padx=P(12))
        tk.Label(sl, text=ui.GLYPH["moon"], bg=CARD, fg=TEXT, font=(ui.ICON_FONT, 14)).grid(row=0, column=2)
        text(c1, "ความทึบของวงล้อและแจ้งเตือน — ยิ่งน้อยยิ่งโปร่งใส", F(9), MUTED, row=5, column=0, columnspan=2,
             pady=(P(2), 0))
        text(c1, "ฟอนต์", sub_f, row=6, column=0, pady=(P(10), 0))
        self.font = tk.StringVar(value=_FONT["name"])
        ui.PillSelect(c1, self.font, installed_fonts(self), row_f, field_w, field_h).grid(
            row=6, column=1, sticky="e", pady=(P(10), 0))

        # ---- keys
        c2 = card()
        hd = tk.Frame(c2, bg=CARD)
        hd.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, P(2)))
        tk.Label(hd, text="ปุ่มเปิดวงล้อ", bg=CARD, fg=TEXT, font=head_f).pack(side="left")
        tk.Label(hd, text="กดระหว่างลากไฟล์", bg=CARD, fg=MUTED, font=body_f).pack(side="left", padx=P(12),
                                                                                   pady=(P(4), 0))
        self.keys = {}
        for i, (kind, th) in enumerate((("convert", "แปลงไฟล์"), ("tools", "เครื่องมือ"), ("actions", "จัดการไฟล์"))):
            text(c2, th, row_f, row=i + 1, column=0, pady=P(3))
            v = tk.StringVar(value=KEY_NAMES[S[f"key_{kind}"]])
            ui.PillSelect(c2, v, ["Shift", "Ctrl", "Alt"], row_f, field_w, field_h).grid(
                row=i + 1, column=1, sticky="e", pady=P(3))
            self.keys[kind] = v

        # ---- conversion
        c3 = card()
        text(c3, "การแปลงไฟล์", head_f, row=0, column=0, columnspan=2, pady=(0, P(4)))
        text(c3, "คุณภาพ", sub_f, row=1, column=0)
        self.quality = tk.StringVar(value={"high": "สูง (ไฟล์ใหญ่)", "balanced": "สมดุล", "small": "ไฟล์เล็ก"}[
            S["quality"]])
        ui.PillSelect(c3, self.quality, ["สูง (ไฟล์ใหญ่)", "สมดุล", "ไฟล์เล็ก"], row_f, field_w, field_h).grid(
            row=1, column=1, sticky="e")
        text(c3, "บันทึกไฟล์ที่แปลงแล้ว", sub_f, row=2, column=0, columnspan=2, pady=(P(8), P(2)))
        self.save_mode = tk.StringVar(value="folder" if S.get("save_to") else "same")
        self.save_dir = tk.StringVar(value=S.get("save_to") or str(Path.home() / "Downloads"))
        ui.Dot(c3, "ข้างไฟล์ต้นฉบับ", self.save_mode, row_f, value="same", size=P(18)).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=P(3))
        fr = tk.Frame(c3, bg=CARD)
        fr.grid(row=4, column=0, columnspan=2, sticky="ew", pady=P(3))
        ui.Dot(fr, "โฟลเดอร์:", self.save_mode, row_f, value="folder", size=P(18)).pack(side="left")
        ui.RoundButton(fr, "เลือก…", self.pick, font=F(9), padx=P(14), pady=P(5)).pack(side="right")
        ui.PillEntry(fr, self.save_dir, row_f, P(290), field_h).pack(side="right", padx=P(8))

        # ---- other + uninstall
        c4 = card()
        text(c4, "อื่น ๆ", head_f, row=0, column=0, columnspan=2, pady=(0, P(4)))
        self.kb = tk.BooleanVar(value=S["keyboard"])
        self.any = tk.BooleanVar(value=S["all_apps"])
        self.boot = tk.BooleanVar(value=startup_link().exists())
        for i, (var, t) in enumerate(((self.kb, "เลือกไฟล์ใน Explorer แล้วกด Shift+Enter เพื่อเปิดวงล้อ"),
                                      (self.any, "ลากไฟล์จากโปรแกรมอื่นได้ด้วย (ไม่ใช่แค่ Explorer/Desktop)"),
                                      (self.boot, "รันโปรแกรมให้ตลอด (เปิดเองทุกครั้งที่เปิดเครื่อง)"))):
            ui.Dot(c4, t, var, row_f, size=P(20)).grid(row=i + 1, column=0, columnspan=2, sticky="w", pady=P(2))
        tk.Frame(c4, bg=TH["CARD_LINE"], height=1).grid(row=4, column=0, columnspan=2, sticky="ew", pady=P(10))
        text(c4, "ถอนการติดตั้ง", head_f, row=5, column=0)
        text(c4, "ลบ Flipzy ออกจากเครื่อง (ไฟล์ที่แปลงไว้แล้วจะไม่ถูกลบ)", body_f, row=6, column=0)
        self.installed = ((HERE / "uninstall.ps1").exists() or (HERE / "Uninstall Flipzy.exe").exists()) \
            and HERE.parent.name.lower() == "programs"
        ub = ui.RoundButton(c4, "ถอนการติดตั้ง…", self.uninstall, kind="danger", font=F(10), padx=P(20), pady=P(6))
        ub.grid(row=5, column=1, rowspan=2, sticky="e")
        if not self.installed:
            ub.state(["disabled"])

        # ---- buttons
        b = tk.Frame(self, bg=BG)
        b.pack(fill="x", pady=(P(4), 0))
        ui.RoundButton(b, "ยกเลิก", self.destroy, font=F(10), padx=P(28), pady=P(6)).pack(side="right")
        ui.RoundButton(b, "บันทึก", self.save, kind="accent", font=F(10, "semibold"), padx=P(36),
                       pady=P(6)).pack(side="right", padx=P(10))
        ui.RoundButton(b, "ปิดโปรแกรมตอนนี้", self.quit_app, kind="ghost", font=F(10)).pack(side="left")
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(30, lambda: force_foreground(toplevel_hwnd(self)))

    def quit_app(self):
        from tkinter import messagebox
        msg = "ปิดโปรแกรมตอนนี้ไหม?\n\nวงล้อจะไม่ขึ้นจนกว่าจะเปิดโปรแกรมใหม่"
        if startup_link().exists():
            msg += "\n(ถ้าไม่อยากให้เปิดเองตอนเปิดเครื่อง ให้เอาติ๊ก \"รันโปรแกรมให้ตลอด\" ออกแล้วกดบันทึกก่อน)"
        if messagebox.askyesno("Flipzy", msg, parent=self):
            self.app.quit()

    def uninstall(self):
        from tkinter import messagebox
        exe = HERE / "Uninstall Flipzy.exe"
        if exe.exists():   # the setup program's own uninstall window (asks, shows progress)
            subprocess.Popen([str(exe), "/uninstall"], cwd=str(Path.home()))
            self.destroy()
            return
        if not messagebox.askyesno(
                "ถอนการติดตั้ง Flipzy",
                "ถอนการติดตั้ง Flipzy ออกจากเครื่องใช่ไหม?\n\n"
                "• ลบโปรแกรม ทางลัดบน Desktop / Start Menu และการเปิดเองตอนเปิดเครื่อง\n"
                "• ไฟล์ที่แปลงไว้แล้วจะไม่ถูกลบ", icon="warning", parent=self):
            return
        ps = Path(os.environ.get("WINDIR", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        flags = 0x00000008 | 0x00000200 | 0x08000000  # detached, new group, no window
        subprocess.Popen([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                          "-File", str(HERE / "uninstall.ps1"), "-Quiet"], creationflags=flags, cwd=str(Path.home()))
        self.app.quit()

    def pick(self):
        d = filedialog.askdirectory(parent=self, initialdir=self.save_dir.get())
        if d:
            self.save_dir.set(d)
            self.save_mode.set("folder")

    def save(self):
        rev = {v: k for k, v in KEY_NAMES.items()}
        chosen = [rev[self.keys[k].get()] for k in KINDS]
        if len(set(chosen)) < 3:
            from tkinter import messagebox
            messagebox.showwarning("Flipzy", "แต่ละวงล้อต้องใช้ปุ่มไม่ซ้ำกัน", parent=self)
            return
        for k, v in zip(KINDS, chosen):
            S[f"key_{k}"] = v
        S["save_to"] = self.save_dir.get() if self.save_mode.get() == "folder" else ""
        S["quality"] = {"สูง (ไฟล์ใหญ่)": "high", "สมดุล": "balanced", "ไฟล์เล็ก": "small"}[self.quality.get()]
        S["keyboard"], S["all_apps"] = self.kb.get(), self.any.get()
        font_changed = self.font.get() != _FONT["name"]
        S["font"] = self.font.get()
        new_theme = self.theme.get()
        theme_changed = new_theme != THEME
        S["theme"] = new_theme
        intensity_changed = int(self.intensity.get()) != int(S.get("intensity", 80))
        S["intensity"] = int(self.intensity.get())
        S.save()
        if intensity_changed and not (font_changed or theme_changed):
            W.set_intensity(S["intensity"])
            ui.set_intensity(S["intensity"])
            self.app.home.set_cat(self.app.home.cat)
        if font_changed or theme_changed:
            set_startup(self.boot.get())
            restart_app(self.app)
            return
        set_startup(self.boot.get())
        self.app.home.update_hint()
        self.app.home.draw()
        self.destroy()


def startup_link() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Flipzy.lnk"


def set_startup(on: bool):
    lnk = startup_link()
    if not on:
        lnk.unlink(missing_ok=True)
        return
    import win32com.client
    pyw = Path(sys.executable).with_name("pythonw.exe")
    sc = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(lnk))
    sc.TargetPath = str(pyw if pyw.exists() else sys.executable)
    sc.Arguments = f'"{HERE / "Flipzy.pyw"}" --tray'
    sc.WorkingDirectory = str(HERE)
    if (HERE / "icon.ico").exists():
        sc.IconLocation = str(HERE / "icon.ico")
    sc.Save()


# ------------------------------------------------------------------ the app
def dark_theme(root, st):
    st.theme_use("clam")
    st.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL, bordercolor=LINE, lightcolor=PANEL,
                 darkcolor=PANEL, troughcolor=PANEL, selectbackground=TH["SEL"], selectforeground=TEXT,
                 insertcolor=TEXT, arrowcolor=TEXT, focuscolor=LINE, font=F(10))
    st.configure("TButton", background=PANEL, foreground=TEXT, padding=(14, 6), relief="flat", borderwidth=1)
    st.map("TButton", background=[("pressed", TH["PRESS"]), ("active", TH["HOV"])])
    st.configure("Accent.TButton", background=TEXT, foreground=BG, bordercolor=TEXT)
    st.configure("Danger.TButton", foreground=ERR_C)
    st.map("Danger.TButton", foreground=[("disabled", MUTED)])
    st.map("Accent.TButton", background=[("pressed", TEXT), ("active", TEXT)], foreground=[("active", BG)])
    for w in ("TCheckbutton", "TRadiobutton"):
        st.configure(w, background=BG, foreground=TEXT, indicatorbackground=PANEL, indicatorforeground=TEXT,
                     upperbordercolor=LINE, lowerbordercolor=LINE)
        st.map(w, background=[("active", BG)], indicatorbackground=[("selected", TH["SEL"]), ("active", TH["HOV"])])
    st.configure("TCombobox", fieldbackground=PANEL, background=PANEL, foreground=TEXT, arrowcolor=TEXT)
    st.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", TEXT)],
           background=[("active", TH["HOV"])])
    st.configure("TEntry", fieldbackground=PANEL, foreground=TEXT)
    st.configure("Flipzy.Horizontal.TProgressbar", thickness=4, background=TEXT, troughcolor=LINE,
                 bordercolor=BG, lightcolor=TEXT, darkcolor=TEXT)
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", TH["SEL"])
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    root.option_add("*Menu.background", PANEL)
    root.option_add("*Menu.foreground", TEXT)
    root.option_add("*Menu.activeBackground", TH["SEL"])


def make_icon() -> Image.Image:
    if (HERE / "flipzy_icon.png").exists():
        return Image.open(HERE / "flipzy_icon.png").convert("RGBA")
    s = 256
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([20, 40, 236, 250], fill=(255, 122, 26))
    d.ellipse([60, 70, 120, 120], fill=(255, 170, 90))
    d.polygon([(128, 46), (150, 6), (200, 18), (160, 52)], fill=(60, 170, 80))
    return im


class App:
    def __init__(self, start_hidden=False):
        self.root = TkinterDnD.Tk()
        self.root.withdraw()
        self.root.title("Flipzy")
        st = ttk.Style(self.root)
        resolve_font(self.root)
        dark_theme(self.root, st)
        self.icon_image = make_icon()
        self.hook = KeyHook()
        self.hook.start()
        self.wheel = Wheel(self)
        spec = UI_FONTS[_FONT["name"]]
        self.progress = ui.GlassToast(self, spec["regular"], spec["semibold"],
                                      700 if spec.get("bold") else 400, on_open=core.reveal)
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.jid = 0
        self.floats = []
        self.home = Home(self)
        if start_hidden:
            self.home.win.withdraw()
        self.tray()
        # drag watcher state
        self.was_down = False
        self.armed = False
        self.start = (0, 0)
        self.root.after(15, self.watch)
        self.root.after(30, self.pump)

    # --- tray
    def tray(self):
        try:
            import pystray
        except ImportError:
            return
        def act(name):
            return lambda icon, item: Q.put((name,))
        menu = pystray.Menu(
            pystray.MenuItem("เปิด Flipzy", act("home"), default=True),
            pystray.MenuItem("ตั้งค่า…", act("settings")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("ออก", act("quit")))
        self.icon = pystray.Icon("Flipzy", self.icon_image.resize((64, 64)), "Flipzy — แปลงไฟล์", menu)
        self.icon.run_detached()

    def open_settings(self):
        SettingsWin(self)

    # --- watcher: start dragging, then tap a key
    def current_kind(self):
        for kind in ("tools", "actions", "convert"):
            if down(VK[S[f"key_{kind}"]]):
                return kind
        return None

    def watch(self):
        try:
            is_down = down(0x01)
            x, y = cursor()
            w = self.wheel
            if is_down and not self.was_down:
                self.start = (x, y)
                h = user32.WindowFromPoint(POINT(x, y))
                root = user32.GetAncestor(h, 2) if h else None
                ours = root and window_pid(root) == os.getpid()
                cls = class_name(root) if root else ""
                self.armed = not ours and (cls in EXPLORER_CLASSES or S.get("all_apps"))
                if w.mode == "click" and not ours:
                    w.hide()
            if is_down and self.armed and not w.visible:
                kind = self.current_kind()
                if kind and math.hypot(x - self.start[0], y - self.start[1]) > 8:
                    w.show_catch(x, y, kind)
            if w.visible and w.mode in ("catch", "drag"):
                kind = self.current_kind()
                if kind:
                    w.set_kind(kind)
                if down(0x1B):
                    w.hide()
            if not is_down and self.was_down:
                self.armed = False
                if w.mode in ("catch", "drag"):
                    self.root.after(250, lambda: w.mode in ("catch", "drag") and w.hide())
            self.was_down = is_down
        except Exception:
            log.exception("watch")
        self.root.after(15, self.watch)

    # --- queue pump
    def pump(self):
        try:
            while True:
                msg = Q.get_nowait()
                kind = msg[0]
                if kind == "wheel_key":
                    self.wheel.key(msg[1])
                elif kind == "wheel_mod":
                    vk = {0xA0: 0x10, 0xA1: 0x10, 0xA2: 0x11, 0xA3: 0x11, 0xA4: 0x12, 0xA5: 0x12}.get(msg[1], msg[1])
                    for k in KINDS:
                        if VK[S[f"key_{k}"]] == vk:
                            self.wheel.kind = k
                            self.wheel.hover = 0
                            self.wheel.render()
                elif kind == "open_keyboard":
                    files = explorer_selection()
                    if files:
                        self.wheel.show_files(files, "convert", "click", at=cursor())
                elif kind == "job_prog":
                    self.progress.progress(msg[1], msg[2])
                elif kind == "job_done":
                    self.progress.done(msg[1], msg[2], human=human)
                elif kind == "job_err":
                    self.progress.done(msg[1], [], msg[2])
                elif kind == "home":
                    self.home.show()
                elif kind == "settings":
                    self.open_settings()
                elif kind == "quit":
                    self.quit()
                    return
        except queue.Empty:
            pass
        except Exception:
            log.exception("pump")
        self.progress.tick()
        self.root.after(30, self.pump)

    def quit(self):
        try:
            self.icon.stop()
        except Exception:
            pass
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()

    # --- running things
    def job(self, title, fn):
        self.jid += 1
        jid = self.jid
        self.progress.add(jid, title)
        last = [0.0]

        def prog(f):
            now = time.time()
            if now - last[0] > 0.15 or f >= 0.99:
                last[0] = now
                Q.put(("job_prog", jid, f))

        def work():
            try:
                outs = fn(core.Ctx(prog))
                outs = [o for o in (outs if isinstance(outs, list) else [outs]) if o]
                Q.put(("job_done", jid, outs))
            except Exception as e:
                log.error("job %s failed: %s", title, traceback.format_exc())
                Q.put(("job_err", jid, str(e) or e.__class__.__name__))
        self.pool.submit(work)

    def run(self, kind, key, files: list[Path]):
        log.info("run %s %s %s", kind, key, files)
        if kind == "convert":
            for f in files:
                label = "แตกไฟล์" if key == "extract" else key.upper()
                self.job(f"{f.name}  →  {label}", lambda ctx, f=f: core.convert(f, key, ctx))
        elif kind == "tools":
            label = core.TOOL_LABEL[key][0]
            title = f"{label}: {files[0].name}" + (f" +{len(files) - 1}" if len(files) > 1 else "")
            if key == "trim":
                d = core.media_duration(files[0])
                Ask(self, "ตัดช่วงเวลา", [("start", "เริ่ม (นาที:วินาที)", "0:00"),
                                         ("end", f"ถึง (ยาว {fmt_time(d)})", fmt_time(d))],
                    lambda o: self.job(title, lambda ctx: core.run_tool(key, files, ctx, o)))
            elif key == "split":
                Ask(self, "แบ่งไฟล์", [("parts", "จำนวนส่วน", "2")],
                    lambda o: self.job(title, lambda ctx: core.run_tool(key, files, ctx, o)))
            else:
                self.job(title, lambda ctx: core.run_tool(key, files, ctx))
        else:
            self.action(key, files)

    def action(self, key, files):
        try:
            if key == "copy":
                core.copy_files_to_clipboard(files)
                self.note(f"คัดลอก {len(files)} ไฟล์แล้ว — วาง (Ctrl+V) ที่ไหนก็ได้")
            elif key == "path":
                core.copy_text_to_clipboard("\n".join(str(f) for f in files))
                self.note("คัดลอก path แล้ว")
            elif key == "terminal":
                core.open_terminal(files[0] if files[0].is_dir() else files[0].parent)
            elif key == "openwith":
                core.open_with(files[0])
            elif key == "float":
                for f in files[:6]:
                    self.floats.append(Float(self, f))
            elif key == "move":
                holder = tk.Toplevel(self.root)
                holder.withdraw()
                force_foreground(toplevel_hwnd(holder))
                d = filedialog.askdirectory(parent=holder, title=f"ย้าย {len(files)} ไฟล์ไปที่…",
                                            initialdir=str(files[0].parent))
                holder.destroy()
                if d:
                    moved = []
                    for f in files:
                        dest = core.unique(Path(d), f.stem if f.is_file() else f.name, f.suffix.lstrip("."))
                        moved.append(Path(shutil.move(str(f), str(dest))))
                    self.note(f"ย้าย {len(moved)} ไฟล์ไปที่ {d} แล้ว", moved)
        except Exception as e:
            log.exception("action")
            self.note(f"ทำไม่สำเร็จ: {e}", err=True)

    def note(self, text, outs=None, err=False):
        self.jid += 1
        self.progress.add(self.jid, text)
        self.progress.done(self.jid, outs or [], text if err else None, human=human)
        if not err and not outs:
            self.progress.set_status(self.jid, "เรียบร้อย")


def fmt_time(sec: float) -> str:
    sec = max(0, int(round(sec)))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def single_instance(wait: float = 0) -> bool:
    k = ctypes.windll.kernel32
    end = time.time() + wait
    while True:
        h = k.CreateMutexW(None, False, "Flipzy-file-converter-mutex")
        if k.GetLastError() != 183:
            return True
        k.CloseHandle(h)
        if time.time() >= end:
            return False
        time.sleep(0.2)


def restart_app(app):
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else sys.executable)
    subprocess.Popen([exe, str(HERE / "Flipzy.pyw"), "--restarted"], cwd=str(HERE),
                     creationflags=0x00000008 | 0x00000200)
    app.quit()


SHOW_EVENT = "Local\\Flipzy-show-window"


def ask_running_copy_to_show():
    k = ctypes.windll.kernel32
    k.OpenEventW.restype = wintypes.HANDLE
    h = k.OpenEventW(0x0002, False, SHOW_EVENT)  # EVENT_MODIFY_STATE
    if h:
        k.SetEvent(wintypes.HANDLE(h))
        k.CloseHandle(wintypes.HANDLE(h))


def listen_for_show():
    k = ctypes.windll.kernel32
    k.CreateEventW.restype = wintypes.HANDLE
    h = k.CreateEventW(None, False, False, SHOW_EVENT)  # auto-reset

    def wait():
        while True:
            if k.WaitForSingleObject(wintypes.HANDLE(h), 0xFFFFFFFF) == 0:
                Q.put(("home",))

    threading.Thread(target=wait, daemon=True).start()


def main():
    if not single_instance(wait=8 if "--restarted" in sys.argv else 0):
        if "--tray" not in sys.argv:
            ask_running_copy_to_show()  # opened again from a shortcut: bring the window up
        return
    listen_for_show()
    app = App(start_hidden="--tray" in sys.argv)
    log.info("Flipzy started")
    app.root.mainloop()


if __name__ == "__main__":
    main()
