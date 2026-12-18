"""Flipzy UI pieces: pill buttons and the "liquid glass" notification.

* Shapes are drawn with Pillow (antialiased); button text is drawn by Tk so Thai
  vowels and tone marks are placed correctly.
* The notification is a per-pixel-alpha layered window. Its text is rendered by
  Windows GDI (Uniscribe shaping, correct Thai) and composited over a blurred
  copy of what is behind the window.
"""
from __future__ import annotations

import ctypes
import math
import time
import tkinter as tk
import tkinter.font as tkf
from collections import OrderedDict
from ctypes import wintypes
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageGrab, ImageTk

import wheel as W

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32


def _rgb(widget, color):
    r, g, b = widget.winfo_rgb(color)
    return r >> 8, g >> 8, b >> 8


# ------------------------------------------------------------------ pill button
BUTTON_KINDS = _DARK_BUTTONS = {
    #          fill           hover          pressed        border         text
    "normal": ((30, 30, 34), (44, 44, 50), (56, 56, 63), (62, 62, 70), "#f2f2f3"),
    "accent": ((242, 242, 243), (255, 255, 255), (214, 214, 218), (242, 242, 243), "#111113"),
    "danger": ((44, 24, 27), (62, 30, 34), (78, 36, 41), (96, 44, 50), "#ff6b6b"),
    "ghost": (None, (34, 34, 39), (46, 46, 52), None, "#8e8e93"),
    "disabled": ((26, 26, 29), (26, 26, 29), (26, 26, 29), (44, 44, 48), "#55555a"),
}


BUTTON_THEMES = {
    "dark": dict(_DARK_BUTTONS),
    "light": {
        "normal": ((255, 255, 255), (242, 242, 246), (230, 230, 235), (212, 212, 218), "#1d1d1f"),
        "accent": ((29, 29, 31), (52, 52, 56), (0, 0, 0), (29, 29, 31), "#ffffff"),
        "danger": ((255, 240, 240), (255, 228, 228), (250, 214, 214), (240, 192, 192), "#d93636"),
        "ghost": (None, (232, 232, 237), (220, 220, 226), None, "#6e6e73"),
        "disabled": ((242, 242, 244), (242, 242, 244), (242, 242, 244), (226, 226, 230), "#b4b4ba"),
    },
    "glass": {
        "normal": ((34, 34, 40), (52, 52, 60), (66, 66, 76), (84, 84, 96), "#ffffff"),
        "accent": ((236, 236, 240), (255, 255, 255), (206, 206, 212), (255, 255, 255), "#000000"),
        "danger": ((58, 22, 26), (78, 28, 34), (96, 34, 40), (120, 50, 58), "#ff8a8a"),
        "ghost": (None, (40, 40, 46), (54, 54, 62), None, "#a9a9b0"),
        "disabled": ((20, 20, 24), (20, 20, 24), (20, 20, 24), (44, 44, 50), "#5c5c64"),
    },
}
HOVER_TEXT = {"dark": "#f2f2f3", "light": "#1d1d1f", "glass": "#ffffff"}
THEME = "dark"

TOAST_THEMES = {
    "dark": dict(tint=(22, 22, 26, 120), lift=14, gloss=34, rim=(190, 130), shadow=120, hl=(255, 255, 255, 22),
                 title=(245, 245, 247, 255), work=(235, 235, 240, 165), done=(150, 232, 182, 235),
                 err=(255, 150, 150, 240), line=(255, 255, 255, 26), fg=(255, 255, 255), onfg=(17, 17, 19),
                 bad=(255, 107, 107)),
    "light": dict(tint=(250, 250, 252, 170), lift=0, gloss=60, rim=(255, 160), shadow=70, hl=(0, 0, 0, 14),
                  title=(24, 24, 27, 255), work=(60, 60, 67, 190), done=(24, 135, 72, 255),
                  err=(205, 45, 45, 255), line=(0, 0, 0, 22), fg=(30, 30, 34), onfg=(255, 255, 255),
                  bad=(222, 60, 60)),
}
TOAST_THEMES["glass"] = dict(TOAST_THEMES["dark"], tint=(225, 230, 240, 44), lift=0, gloss=40, rim=(245, 165),
                             shadow=95, hl=(255, 255, 255, 34), work=(255, 255, 255, 215),
                             done=(176, 255, 206, 255), err=(255, 178, 178, 255), line=(255, 255, 255, 60))
for _t in TOAST_THEMES.values():
    _t.setdefault("tshadow", 0)
TOAST_THEMES["glass"]["tshadow"] = 120
TT = dict(TOAST_THEMES["dark"])


INTENSITY = 80


def set_theme(name: str):
    global THEME
    THEME = name if name in BUTTON_THEMES else "dark"
    BUTTON_KINDS.update({k: v for k, v in BUTTON_THEMES[THEME].items()})
    _apply_toast()


def set_intensity(v: int):
    global INTENSITY
    INTENSITY = max(0, min(100, int(v)))
    _apply_toast()


def _apply_toast():
    TT.clear()
    TT.update(TOAST_THEMES[THEME])
    t = TT["tint"]
    TT["tint"] = t[:3] + (max(0, min(255, int(t[3] * INTENSITY / 80))),)


def pill_image(w, h, fill, border, bg, scale=4):
    im = Image.new("RGBA", (w * scale, h * scale), bg + (255,))
    d = ImageDraw.Draw(im)
    if fill is not None or border is not None:
        d.rounded_rectangle([0, 0, w * scale - 1, h * scale - 1], radius=h * scale // 2,
                            fill=fill if fill is not None else bg,
                            outline=border, width=scale if border is not None else 0)
        if fill is not None and sum(fill) < 300:  # soft top sheen on dark pills
            sheen = Image.new("L", im.size, 0)
            ImageDraw.Draw(sheen).rounded_rectangle([scale, scale, w * scale - scale - 1, h * scale // 2],
                                                    radius=h * scale // 2, fill=14)
            im = Image.composite(Image.new("RGBA", im.size, (255, 255, 255, 255)), im, sheen)
    return im.resize((w, h), Image.LANCZOS)


class RoundButton(tk.Canvas):
    def __init__(self, parent, text, command, kind="normal", font=None, padx=20, pady=8, width=None):
        self._bg = _rgb(parent, parent["bg"])
        self.text, self.command, self.kind, self.font = text, command, kind, font
        f = tkf.Font(root=parent, font=font)
        self.w = width or f.measure(text) + padx * 2
        self.h = f.metrics("linespace") + pady * 2
        super().__init__(parent, width=self.w, height=self.h, bg=parent["bg"], highlightthickness=0, bd=0,
                         cursor="hand2")
        self.disabled = False
        self.hover = self.down = False
        self.img_item = self.create_image(0, 0, anchor="nw")
        self.txt_item = self.create_text(self.w / 2, self.h / 2, text=text, font=font)
        self._imgs = {}
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, down=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(down=True))
        self.bind("<ButtonRelease-1>", self._release)
        self._draw()

    def _set(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self._draw()

    def _release(self, e):
        fire = self.down and self.hover and not self.disabled
        self._set(down=False)
        if fire and self.command:
            self.command()

    def _draw(self):
        kind = "disabled" if self.disabled else self.kind
        fill, hov, prs, border, fg = BUTTON_KINDS[kind]
        st = "pressed" if (self.down and self.hover) else ("hover" if self.hover else "normal")
        col = {"normal": fill, "hover": hov, "pressed": prs}[st]
        key = (kind, st)
        if key not in self._imgs:
            self._imgs[key] = ImageTk.PhotoImage(pill_image(self.w, self.h, col, border, self._bg))
        self.itemconfigure(self.img_item, image=self._imgs[key])
        if kind == "ghost" and st != "normal":
            fg = HOVER_TEXT[THEME]
        self.itemconfigure(self.txt_item, fill=fg)
        self.configure(cursor="arrow" if self.disabled else "hand2")

    def set_kind(self, kind):
        self.kind = kind
        self._draw()

    def state(self, flags):  # ttk-compatible: state(["disabled"]) / state(["!disabled"])
        for f in flags:
            self.disabled = f == "disabled"
        self._draw()


# ------------------------------------------------------------------ GDI text (correct Thai shaping)
class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


gdi32.CreateFontW.restype = wintypes.HFONT
gdi32.CreateFontW.argtypes = [ctypes.c_int] * 5 + [wintypes.DWORD] * 8 + [wintypes.LPCWSTR]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.SetBkColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
gdi32.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
                                   wintypes.HANDLE, wintypes.DWORD]
user32.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(RECT), ctypes.c_uint]
DT_FLAGS = 0x20 | 0x800  # single line, no prefix
DT_CALCRECT = 0x400


@lru_cache(maxsize=512)
def gdi_text(text: str, face: str, px: int, weight: int = 400) -> Image.Image:
    """White-on-black antialiased text mask (mode L), shaped by Windows."""
    mem = gdi32.CreateCompatibleDC(None)
    hfont = gdi32.CreateFontW(-px, 0, 0, 0, weight, 0, 0, 0, 1, 0, 0, 4, 0, face)  # ANTIALIASED_QUALITY
    old_font = gdi32.SelectObject(mem, hfont)
    r = RECT(0, 0, 0, 0)
    user32.DrawTextW(mem, text, -1, ctypes.byref(r), DT_FLAGS | DT_CALCRECT)
    w, h = max(1, r.right + 4), max(1, r.bottom + 4)
    bmi = W.BITMAPINFOHEADER(ctypes.sizeof(W.BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    hbmp = gdi32.CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    old_bmp = gdi32.SelectObject(mem, hbmp)
    gdi32.SetBkMode(mem, 2)
    gdi32.SetBkColor(mem, 0)
    gdi32.SetTextColor(mem, 0xFFFFFF)
    r2 = RECT(2, 2, w, h)
    user32.DrawTextW(mem, text, -1, ctypes.byref(r2), DT_FLAGS)
    gdi32.GdiFlush()
    buf = ctypes.string_at(bits, w * h * 4)
    mask = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).getchannel("G").copy()
    gdi32.SelectObject(mem, old_bmp)
    gdi32.SelectObject(mem, old_font)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteObject(hfont)
    gdi32.DeleteDC(mem)
    return mask


def fit_text(text, face, px, weight, maxw):
    m = gdi_text(text, face, px, weight)
    if m.width <= maxw:
        return m
    t = text
    while len(t) > 2:
        t = t[:-1]
        m = gdi_text(t.rstrip() + "…", face, px, weight)
        if m.width <= maxw:
            return m
    return m


def paint(img, mask, xy, color, shadow=0):
    if shadow:
        sh = Image.new("RGBA", mask.size, (0, 0, 0, 0))
        sh.putalpha(mask.filter(ImageFilter.GaussianBlur(2)).point(lambda v: v * shadow // 255))
        img.alpha_composite(sh, (int(xy[0]), int(xy[1]) + 1))
    _paint(img, mask, xy, color)


def _paint(img, mask, xy, color):
    lay = Image.new("RGBA", mask.size, color[:3] + (0,))
    a = mask if len(color) < 4 or color[3] == 255 else mask.point(lambda v: v * color[3] // 255)
    lay.putalpha(a)
    img.alpha_composite(lay, (int(xy[0]), int(xy[1])))


# ------------------------------------------------------------------ liquid-glass notification
def _ease(t):
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


class GlassToast:
    WIDTH = 360

    def __init__(self, app, face_regular: str, face_semibold: str, semibold_weight=400, on_open=None):
        self.app = app
        self.faces = (face_regular, face_semibold, semibold_weight)
        self.on_open = on_open
        self.top = tk.Toplevel(app.root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.geometry("10x10+-3000+-3000")
        self.top.title("Flipzy notification")
        self.top.update_idletasks()
        self.hwnd = user32.GetParent(self.top.winfo_id()) or self.top.winfo_id()
        W.make_layered(self.hwnd)
        W.blank_layered(self.hwnd)
        # keep the toast out of screen captures so we can blur what is behind it
        try:
            self.exclude_ok = bool(user32.SetWindowDisplayAffinity(wintypes.HWND(self.hwnd), 0x11))
        except Exception:
            self.exclude_ok = False
        self.top.deiconify()   # stays mapped; hidden = transparent + off-screen (no opaque flash)
        self.top.bind("<Motion>", self._motion)
        self.top.bind("<Leave>", self._leave)
        self.top.bind("<Button-1>", self._click)
        self.rows: OrderedDict = OrderedDict()
        self.visible = False
        self.anim = None          # ("in"|"out", start_time)
        self.hide_at = None
        self.hover_row = None
        self.hovering = False
        self.last_render = 0
        self.backdrop = None
        self.backdrop_t = 0
        self.geom = None

    # --- public API (same as the old panel)
    def add(self, jid, title):
        self.rows[jid] = dict(title=title, status="กำลังเตรียม…", state="work", progress=None, outs=[])
        while len(self.rows) > 5:
            self.rows.popitem(last=False)
        self.hide_at = None
        self._show()

    def progress(self, jid, f):
        r = self.rows.get(jid)
        if r and r["state"] == "work":
            r["progress"] = f
            r["status"] = f"{int(f * 100)}%"
            self.render()

    def set_status(self, jid, text):
        if jid in self.rows:
            self.rows[jid]["status"] = text
            self.render()

    def done(self, jid, outs, err=None, human=None):
        r = self.rows.get(jid)
        if not r:
            return
        r["progress"] = None
        if err:
            r["state"], r["status"] = "err", err.replace("\n", " ")[:160]
        else:
            r["state"], r["outs"] = "done", outs
            names = ", ".join(p.name for p in outs[:2]) + (f" +{len(outs) - 2}" if len(outs) > 2 else "")
            size = sum(p.stat().st_size for p in outs if p.is_file())
            extra = f"  ·  {human(size)}" if (size and human) else ""
            r["status"] = (f"{names}{extra}  ·  คลิกเพื่อดูไฟล์" if names else "เรียบร้อย")
        self._arm()
        self._show()

    def tick(self):
        now = time.time()
        if self.hide_at and now > self.hide_at and not self.hovering and self.anim is None:
            self.hide_at = None
            self.anim = ("out", now)
        if self.visible and (self.anim or any(r["state"] == "work" for r in self.rows.values())):
            if now - self.last_render > 1 / 30:
                self.render()

    # --- internals
    def _arm(self):
        if not any(r["state"] == "work" for r in self.rows.values()):
            self.hide_at = time.time() + 6

    def _show(self):
        if not self.visible:
            self.visible = True
            self.anim = ("in", time.time())
            self.backdrop = None
        elif self.anim and self.anim[0] == "out":
            self.anim = ("in", time.time())
        self.render()

    def _layout(self):
        import app as A  # cursor/monitor helpers live in the app module
        s, (l, t, r, b) = A.monitor_scale_and_area(*A.cursor())
        if self.geom and self.geom[0] == s:
            s, l, t, r, b = self.geom
        self.geom = (s, l, t, r, b)
        n = max(1, len(self.rows))
        wc = int(self.WIDTH * s)
        rowh, pad = int(64 * s), int(8 * s)
        hc = pad * 2 + rowh * n
        m = int(30 * s)
        cx = r - int(18 * s) - wc
        cy = b - int(18 * s) - hc
        return s, wc, hc, rowh, pad, m, cx, cy

    def _grab_backdrop(self, cx, cy, wc, hc, s):
        now = time.time()
        key = (cx, cy, wc, hc)
        if self.backdrop is not None and self.backdrop[0] == key and (now - self.backdrop_t < 0.5 or not self.exclude_ok):
            return self.backdrop[1]
        vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
        try:
            bd = ImageGrab.grab((cx - vx, cy - vy, cx - vx + wc, cy - vy + hc), all_screens=True).convert("RGB")
        except Exception:
            bd = Image.new("RGB", (wc, hc), (30, 30, 34))
        bd = bd.filter(ImageFilter.GaussianBlur(20 * s))
        bd = ImageEnhance.Color(bd).enhance(1.6)
        self.backdrop = (key, bd)
        self.backdrop_t = now
        return bd

    def render(self):
        if not self.visible:
            return
        now = time.time()
        self.last_render = now
        s, wc, hc, rowh, pad, m, cx, cy = self._layout()
        # animation: slide up + fade
        alpha, dy = 255, 0
        if self.anim:
            kind, t0 = self.anim
            t = (now - t0) / (0.26 if kind == "in" else 0.2)
            e = _ease(t)
            if kind == "out":
                e = 1 - e
            alpha, dy = int(255 * e), int((1 - e) * 16 * s)
            if t >= 1:
                self.anim = None
                if kind == "out":
                    self.visible = False
                    W.blank_layered(self.hwnd)
                    self.rows.clear()
                    self.geom = None
                    return
        W_, H_ = wc + 2 * m, hc + 2 * m
        img = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
        R = int(24 * s)
        SS = 3
        big = Image.new("L", (W_ * SS, H_ * SS), 0)
        ImageDraw.Draw(big).rounded_rectangle([m * SS, m * SS, (m + wc) * SS - 1, (m + hc) * SS - 1],
                                              radius=R * SS, fill=255)
        mask = big.resize((W_, H_), Image.LANCZOS)
        # drop shadow
        sh = ImageChops.offset(mask, 0, int(10 * s)).filter(ImageFilter.GaussianBlur(18 * s))
        shadow = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
        shadow.putalpha(sh.point(lambda v: v * TT["shadow"] // 255))
        img.alpha_composite(shadow)
        # glass body: blurred backdrop + tint + top gloss
        glass = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
        glass.paste(self._grab_backdrop(cx, cy, wc, hc, s).convert("RGBA"), (m, m))
        glass.alpha_composite(Image.new("RGBA", (W_, H_), TT["tint"]))
        glass.alpha_composite(Image.new("RGBA", (W_, H_), (255, 255, 255, TT["lift"])))
        gloss = Image.new("L", (1, H_), 0)
        for y in range(H_):
            t = (y - m) / max(1, hc * 0.55)
            gloss.putpixel((0, y), int(TT["gloss"] * (1 - t)) if 0 <= t <= 1 else 0)
        glow = Image.new("RGBA", (W_, H_), (255, 255, 255, 0))
        glow.putalpha(gloss.resize((W_, H_)))
        glass.alpha_composite(glow)
        glass.putalpha(mask)
        img.alpha_composite(glass)
        # specular rim: bright at the top, fading down
        inner = mask.filter(ImageFilter.MinFilter(3))
        rim = ImageChops.subtract(mask, inner)
        grad = Image.new("L", (1, H_), 0)
        for y in range(H_):
            t = min(max((y - m) / max(1, hc), 0), 1)
            grad.putpixel((0, y), int(TT["rim"][0] - TT["rim"][1] * t))
        rim = ImageChops.multiply(rim, grad.resize((W_, H_)))
        rim_l = Image.new("RGBA", (W_, H_), (255, 255, 255, 0))
        rim_l.putalpha(rim)
        img.alpha_composite(rim_l)
        # rows
        face_r, face_b, wb = self.faces
        for i, (jid, r) in enumerate(self.rows.items()):
            y0 = m + pad + i * rowh
            if i == self.hover_row and r["outs"]:
                hl = Image.new("L", (W_, H_), 0)
                ImageDraw.Draw(hl).rounded_rectangle([m + 6 * s, y0 + 2 * s, m + wc - 6 * s, y0 + rowh - 2 * s],
                                                     radius=int(16 * s), fill=TT["hl"][3])
                lay = Image.new("RGBA", (W_, H_), TT["hl"][:3] + (0,))
                lay.putalpha(hl)
                img.alpha_composite(lay)
            self._icon(img, r, m + 30 * s, y0 + rowh / 2, s, now)
            tx = m + 56 * s
            maxw = int(wc - 56 * s - 18 * s)
            title = fit_text(r["title"], face_b, int(14 * s), wb, maxw)
            paint(img, title, (tx - 2, y0 + 11 * s - 2), TT["title"], TT["tshadow"])
            col = TT[r["state"]]
            st = fit_text(r["status"], face_r, int(12 * s), 400, maxw)
            paint(img, st, (tx - 2, y0 + 33 * s - 2), col, TT["tshadow"])
            if r["state"] == "work":
                self._bar(img, tx, m + wc - 18 * s, y0 + rowh - 12 * s, s, r["progress"], now)
            if i < len(self.rows) - 1:
                ln = Image.new("RGBA", img.size, (0, 0, 0, 0))
                ImageDraw.Draw(ln).line([(tx, y0 + rowh), (m + wc - 18 * s, y0 + rowh)],
                                        fill=TT["line"], width=max(1, int(s)))
                img.alpha_composite(ln)
        W.update_layered(self.hwnd, img, cx - m, cy - m + dy, alpha)

    def _icon(self, img, r, cx, cy, s, now):
        S = 4
        rad = 12 * s
        size = int(rad * 2 + 6 * s)
        ic = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(ic)
        c = size * S / 2
        R = rad * S
        lw = max(2, int(2.4 * s * S))
        if r["state"] == "work":
            fg = TT["fg"]
            d.ellipse([c - R, c - R, c + R, c + R], outline=fg + (55,), width=lw)
            if r["progress"] is None:
                a0 = (now * 360) % 360
                d.arc([c - R, c - R, c + R, c + R], a0, a0 + 100, fill=fg + (240,), width=lw)
            else:
                d.arc([c - R, c - R, c + R, c + R], -90, -90 + 360 * r["progress"], fill=fg + (240,),
                      width=lw)
        elif r["state"] == "done":
            d.ellipse([c - R, c - R, c + R, c + R], fill=TT["fg"] + (245,))
            d.line([(c - R * .42, c + R * .02), (c - R * .1, c + R * .34), (c + R * .45, c - R * .3)],
                   fill=TT["onfg"] + (255,), width=lw, joint="curve")
        else:
            d.ellipse([c - R, c - R, c + R, c + R], fill=TT["bad"] + (245,))
            d.line([(c, c - R * .45), (c, c + R * .1)], fill=(255, 255, 255, 255), width=lw)
            d.ellipse([c - lw * .6, c + R * .32, c + lw * .6, c + R * .32 + lw * 1.2], fill=(255, 255, 255, 255))
        ic = ic.resize((size, size), Image.LANCZOS)
        img.alpha_composite(ic, (int(cx - size / 2), int(cy - size / 2)))

    def _bar(self, img, x0, x1, y, s, progress, now):
        h = max(3, int(3 * s))
        lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        fg = TT["fg"]
        d.rounded_rectangle([x0, y, x1, y + h], radius=h / 2, fill=fg + (40,))
        if progress is None:
            span = (x1 - x0) * 0.3
            t = (math.sin(now * 2.4) + 1) / 2
            a = x0 + (x1 - x0 - span) * t
            d.rounded_rectangle([a, y, a + span, y + h], radius=h / 2, fill=fg + (230,))
        elif progress > 0:
            d.rounded_rectangle([x0, y, x0 + max(h, (x1 - x0) * progress), y + h], radius=h / 2,
                                fill=fg + (235,))
        img.alpha_composite(lay)

    def _row_at(self, y):
        if not self.geom:
            return None
        s, wc, hc, rowh, pad, m, cx, cy = self._layout()
        i = int((y - m - pad) // rowh)
        return i if 0 <= i < len(self.rows) else None

    def _motion(self, e):
        self.hovering = True
        self.hide_at = None
        i = self._row_at(e.y)
        if i != self.hover_row:
            self.hover_row = i
            self.render()

    def _leave(self, e):
        self.hovering = False
        self.hover_row = None
        self._arm()
        self.render()

    def _click(self, e):
        i = self._row_at(e.y)
        if i is None:
            return
        r = list(self.rows.values())[i]
        if r["outs"] and self.on_open:
            self.on_open(r["outs"][0])


# ================================================================== settings-page controls
PAL = dict(BG="#111113", CARD="#141416", CARD_LINE="#26262b", LINE="#2e2e33", TEXT="#f2f2f3", MUTED="#8e8e93",
           FIELD_LINE="#3a3a41", ACC="#f2f2f3", ACC_TEXT="#111113", MENU="#1c1c1f", SEL="#3a3a40")


def set_palette(**kw):
    PAL.update(kw)


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


ICON_FONT = "Segoe Fluent Icons"
GLYPH = dict(sun="\ue706", moon="\ue708", drop="\ueb42", chevron="\ue70d", check="\ue73e")


def rounded(w, h, r, fill, line=None, bg=None, width=1, scale=4):
    """Antialiased rounded rectangle as a PhotoImage-ready PIL image (bg colour outside)."""
    im = Image.new("RGBA", (w * scale, h * scale), (_hex(bg) + (255,)) if bg else (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w * scale - 1, h * scale - 1], radius=r * scale,
                        fill=_hex(fill) if fill else (_hex(bg) if bg else None),
                        outline=_hex(line) if line else None, width=max(1, int(width * scale)))
    return im.resize((w, h), Image.LANCZOS)


class Card(tk.Canvas):
    """Rounded card; put widgets into .body (bg = PAL['CARD'])."""

    def __init__(self, parent, pad=18, radius=16, width=None):
        super().__init__(parent, bg=PAL["BG"], highlightthickness=0, bd=0)
        if width:
            self.configure(width=width)
        self.pad, self.radius = pad, radius
        self.body = tk.Frame(self, bg=PAL["CARD"])
        self._win = self.create_window(pad, pad, anchor="nw", window=self.body)
        self._img = None
        self._bgitem = self.create_image(0, 0, anchor="nw")
        self.tag_lower(self._bgitem)
        self.body.bind("<Configure>", self._fit)
        self.bind("<Configure>", self._redraw)

    def _fit(self, e=None):
        w = max(self.body.winfo_reqwidth(), self.winfo_width() - 2 * self.pad)
        self.configure(height=self.body.winfo_reqheight() + 2 * self.pad)
        self.itemconfigure(self._win, width=w)

    def _redraw(self, e=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        self.itemconfigure(self._win, width=w - 2 * self.pad)
        self._img = ImageTk.PhotoImage(rounded(w, h, self.radius, PAL["CARD"], PAL["CARD_LINE"], PAL["BG"]))
        self.itemconfigure(self._bgitem, image=self._img)


class Segmented(tk.Canvas):
    def __init__(self, parent, options, var, font, height=40, on_change=None):
        # options: [(value, label, glyph)]
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=height, cursor="hand2")
        self.options, self.var, self.font, self.h, self.on_change = options, var, font, height, on_change
        self.icon_font = (ICON_FONT, max(9, int(font[1] * 1.15)) if isinstance(font, tuple) else 12)
        self._imgs = []
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Button-1>", self._click)
        var.trace_add("write", lambda *a: self.draw())

    def _click(self, e):
        w = self.winfo_width() / len(self.options)
        i = min(len(self.options) - 1, max(0, int(e.x // w)))
        self.var.set(self.options[i][0])
        if self.on_change:
            self.on_change()

    def draw(self):
        self.delete("all")
        W_, H = self.winfo_width(), self.h
        if W_ < 10:
            return
        self._imgs = [ImageTk.PhotoImage(rounded(W_, H, H // 2, PAL["CARD"], PAL["FIELD_LINE"], parent_bg(self)))]
        self.create_image(0, 0, anchor="nw", image=self._imgs[0])
        n = len(self.options)
        sw = W_ / n
        for i, (val, lab, gl) in enumerate(self.options):
            on = self.var.get() == val
            x0 = i * sw
            if on:
                im = ImageTk.PhotoImage(rounded(int(sw), H, H // 2, PAL["ACC"], None, None))
                self._imgs.append(im)
                self.create_image(x0, 0, anchor="nw", image=im)
            elif i > 0 and self.options[i - 1][0] != self.var.get():
                self.create_line(x0, 6, x0, H - 6, fill=PAL["FIELD_LINE"])
            col = PAL["ACC_TEXT"] if on else PAL["TEXT"]
            f = tkf.Font(root=self, font=self.font)
            fi = tkf.Font(root=self, font=self.icon_font)
            tw = f.measure(lab) + fi.measure(gl) + 10
            cx = x0 + (sw - tw) / 2
            self.create_text(cx, H / 2, text=gl, font=self.icon_font, fill=col, anchor="w")
            self.create_text(cx + fi.measure(gl) + 10, H / 2, text=lab, fill=col, anchor="w",
                             font=(self.font[0], self.font[1], "bold") if on and len(self.font) < 3 else self.font)


def parent_bg(w):
    return w.master["bg"] if "bg" in w.master.keys() else PAL["CARD"]


class Slider(tk.Canvas):
    def __init__(self, parent, var, height=30, on_change=None):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, height=height, cursor="hand2")
        self.var, self.h, self.on_change = var, height, on_change
        self._imgs = []
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        var.trace_add("write", lambda *a: self.draw())

    def _geom(self):
        k = self.h * 0.36
        return k, k, self.winfo_width() - k

    def _drag(self, e):
        k, x0, x1 = self._geom()
        v = round((min(max(e.x, x0), x1) - x0) / max(1, x1 - x0) * 100)
        if v != self.var.get():
            self.var.set(v)
            if self.on_change:
                self.on_change()

    def draw(self):
        self.delete("all")
        W_, H = self.winfo_width(), self.h
        if W_ < 20:
            return
        k, x0, x1 = self._geom()
        th = max(6, int(H * 0.26))
        S = 4
        im = Image.new("RGBA", (W_ * S, H * S), _hex(parent_bg(self)) + (255,))
        tr = Image.new("L", im.size, 0)
        ImageDraw.Draw(tr).rounded_rectangle([x0 * S - th * S / 2, (H - th) / 2 * S, x1 * S + th * S / 2,
                                              (H + th) / 2 * S], radius=th * S / 2, fill=255)
        a, b = _hex(PAL["FIELD_LINE"]), _hex(PAL["TEXT"])
        grad = Image.new("RGBA", (W_ * S, 1))
        for x in range(W_ * S):
            t = min(max((x / S - x0) / max(1, x1 - x0), 0), 1) ** 1.3
            grad.putpixel((x, 0), tuple(int(a[i] + (b[i] - a[i]) * t * 0.75) for i in range(3)) + (255,))
        grad = grad.resize(im.size)
        im = Image.composite(grad, im, tr)
        d = ImageDraw.Draw(im)
        line = Image.new("L", im.size, 0)
        ImageDraw.Draw(line).rounded_rectangle([x0 * S - th * S / 2, (H - th) / 2 * S, x1 * S + th * S / 2,
                                                (H + th) / 2 * S], radius=th * S / 2, outline=255, width=S)
        im = Image.composite(Image.new("RGBA", im.size, _hex(PAL["FIELD_LINE"]) + (255,)), im, line)
        kx = x0 + (x1 - x0) * self.var.get() / 100
        d = ImageDraw.Draw(im)
        d.ellipse([(kx - k) * S, (H / 2 - k) * S, (kx + k) * S, (H / 2 + k) * S], fill=(255, 255, 255, 255),
                  outline=_hex(PAL["FIELD_LINE"]), width=S)
        self._imgs = [ImageTk.PhotoImage(im.resize((W_, H), Image.LANCZOS))]
        self.create_image(0, 0, anchor="nw", image=self._imgs[0])


class PillBox(tk.Canvas):
    """Pill-outlined field; subclasses put content inside."""

    def __init__(self, parent, width, height):
        super().__init__(parent, bg=parent["bg"], highlightthickness=0, bd=0, width=width, height=height)
        self.w, self.h = width, height
        self._img = ImageTk.PhotoImage(rounded(width, height, height // 2, parent["bg"], PAL["FIELD_LINE"],
                                               parent["bg"]))
        self.create_image(0, 0, anchor="nw", image=self._img)


class PillSelect(PillBox):
    def __init__(self, parent, var, values, font, width=210, height=34):
        super().__init__(parent, width, height)
        self.var, self.values, self.font = var, values, font
        self.configure(cursor="hand2")
        self.txt = self.create_text(16, height / 2, text=var.get(), fill=PAL["TEXT"], font=font, anchor="w")
        self.create_text(width - 16, height / 2, text=GLYPH["chevron"], fill=PAL["TEXT"],
                         font=(ICON_FONT, max(8, int(font[1] * 0.9))), anchor="e")
        var.trace_add("write", lambda *a: self.itemconfigure(self.txt, text=var.get()))
        self.bind("<Button-1>", self.open)

    def open(self, e=None):
        m = tk.Menu(self, tearoff=0, bg=PAL["MENU"], fg=PAL["TEXT"], activebackground=PAL["SEL"],
                    activeforeground=PAL["TEXT"], bd=0, relief="flat", font=self.font)
        for v in self.values:
            m.add_command(label=("✓  " if v == self.var.get() else "     ") + v, command=lambda v=v: self.var.set(v))
        m.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.h + 4)


class PillEntry(PillBox):
    def __init__(self, parent, var, font, width=300, height=34):
        super().__init__(parent, width, height)
        e = tk.Entry(self, textvariable=var, font=font, bg=parent["bg"], fg=PAL["TEXT"], bd=0, relief="flat",
                     insertbackground=PAL["TEXT"], highlightthickness=0, selectbackground=PAL["SEL"],
                     selectforeground=PAL["TEXT"])
        self.create_window(16, height / 2, anchor="w", window=e, width=width - 32)
        self.entry = e


class Dot(tk.Frame):
    """Round radio / toggle: pass value for radio (StringVar) or omit for a BooleanVar toggle."""

    def __init__(self, parent, text, var, font, value=None, size=22):
        super().__init__(parent, bg=parent["bg"], cursor="hand2")
        self.var, self.value, self.s = var, value, size
        self.c = tk.Canvas(self, width=size, height=size, bg=parent["bg"], highlightthickness=0, bd=0)
        self.c.pack(side="left")
        self.l = tk.Label(self, text=text, bg=parent["bg"], fg=PAL["TEXT"], font=font)
        self.l.pack(side="left", padx=(10, 0))
        for w in (self, self.c, self.l):
            w.bind("<Button-1>", self.toggle)
        self._img = None
        var.trace_add("write", lambda *a: self.draw())
        self.draw()

    def on(self):
        return self.var.get() == self.value if self.value is not None else bool(self.var.get())

    def toggle(self, e=None):
        if self.value is not None:
            self.var.set(self.value)
        else:
            self.var.set(not self.var.get())

    def draw(self):
        s, S = self.s, 4
        im = Image.new("RGBA", (s * S, s * S), _hex(self["bg"]) + (255,))
        d = ImageDraw.Draw(im)
        if self.on():
            d.ellipse([S, S, s * S - S, s * S - S], fill=_hex(PAL["ACC"]))
            r = s * S * 0.2
            c = s * S / 2
            d.ellipse([c - r, c - r, c + r, c + r], fill=_hex(PAL["ACC_TEXT"]))
        else:
            d.ellipse([S, S, s * S - S, s * S - S], outline=_hex(PAL["FIELD_LINE"]), width=int(1.6 * S))
        self._img = ImageTk.PhotoImage(im.resize((s, s), Image.LANCZOS))
        self.c.delete("all")
        self.c.create_image(0, 0, anchor="nw", image=self._img)
