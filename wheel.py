"""The Flipzy wheel: rendering (Pillow) and a per-pixel-alpha layered window (Win32).

Look (Flipzy): a near-black disc, charcoal rounded "petal" slices, the active slice in white,
and a dark hub with a pill that names the current choice.
"""
from __future__ import annotations

import ctypes
import math
from ctypes import wintypes
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

FONTS = "C:/Windows/Fonts/"
SS = 3  # supersampling for shapes

ICONS = {
    "compress": "\ue73f", "resize": "\ue740", "rotate": "\ue7ad", "flip": "\ue8ab", "square": "\ue7a8",
    "strip": "\ue8ec", "merge_pdf": "\ue81e", "zip": "\ue7b8", "trim": "\ue8c6", "mute": "\ue74f",
    "split": "\uf0e2", "merge": "\ue81e", "normalize": "\ue9e9", "mono": "\ue767",
    "copy": "\ue8c8", "move": "\ue8de", "path": "\ue71b", "terminal": "\ue756", "float": "\ue718",
    "openwith": "\ue7ac",
}


import os

FONT_DIRS = [FONTS, os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft/Windows/Fonts/")]
LABEL_FONT = "segoeuib.ttf"   # set by the app to the chosen UI font's semibold file


def set_label_font(filename: str):
    global LABEL_FONT
    LABEL_FONT = filename
    font.cache_clear()


@lru_cache(None)
def font(name: str, size: int):
    for n in (name, "segoeuib.ttf", "arialbd.ttf"):
        for d in FONT_DIRS:
            try:
                return ImageFont.truetype(os.path.join(d, n), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _thai(s: str) -> bool:
    return any("\u0e00" <= ch <= "\u0e7f" for ch in s)


def label_font(text: str, size: int):
    return font(LABEL_FONT, size)


# ------------------------------------------------------------------ geometry
class Geo:
    def __init__(self, n: int, scale: float):
        self.n = max(1, n)
        self.s = scale
        self.size = int(400 * scale)          # window is square
        self.c = self.size / 2
        self.R = 170 * scale                  # outer disc
        self.ro = 160 * scale                 # petals outer radius
        self.ri = 62 * scale                  # petals inner radius
        self.hub = 54 * scale                 # hub radius
        self.gap = 7 * scale                  # gap between petals (px)

    def angle_of(self, i: int) -> float:
        """centre angle of slice i in degrees (0 = up, clockwise)."""
        return i * 360 / self.n

    def hit(self, x: float, y: float):
        dx, dy = x - self.c, y - self.c
        r = math.hypot(dx, dy)
        if r < self.hub:
            return "hub"
        if r > self.R + 6 * self.s:
            return None
        a = (math.degrees(math.atan2(dx, -dy)) + 360) % 360
        w = 360 / self.n
        return int(((a + w / 2) % 360) // w)


def _petal_mask(g: Geo, i: int, pop: float = 0) -> Image.Image:
    """Mask (L, full size, antialiased) of one rounded petal."""
    S = g.size * SS
    c = S / 2
    ro, ri = (g.ro + pop) * SS, (g.ri + pop * .3) * SS
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    w = 360 / g.n
    a0 = g.angle_of(i) - w / 2 - 90
    a1 = a0 + w
    if g.n == 1:
        d.ellipse([c - ro, c - ro, c + ro, c + ro], 255)
        d.ellipse([c - ri, c - ri, c + ri, c + ri], 0)
    else:
        d.pieslice([c - ro, c - ro, c + ro, c + ro], a0, a1, 255)
        d.ellipse([c - ri, c - ri, c + ri, c + ri], 0)
        # cut the gaps: thick lines along both slice borders
        for a in (a0, a1):
            rad = math.radians(a)
            d.line([(c, c), (c + math.cos(rad) * S, c + math.sin(rad) * S)], 0, int(g.gap * SS))
    # round the corners: blur + threshold
    rr = 14 * g.s * SS
    m = m.filter(ImageFilter.GaussianBlur(rr / 2)).point(lambda v: 255 if v > 150 else 0)
    return m.resize((g.size, g.size), Image.LANCZOS)


def _center_of(g: Geo, i: int, pop=0):
    a = math.radians(g.angle_of(i) - 90)
    r = (g.ro + g.ri) / 2 + pop * .6
    return g.c + math.cos(a) * r, g.c + math.sin(a) * r


WHEEL_THEMES = {
    "dark": dict(disc=((36, 36, 40, 250), (22, 22, 25, 250)), rim=(255, 255, 255, 45), shadow=170,
                 petal=((54, 54, 59, 255), (40, 40, 44, 255)), edge=(70, 70, 76, 255), pshadow=120,
                 hov=((255, 255, 255, 255), (226, 226, 230, 255)), hov_edge=(205, 205, 210, 255),
                 on=(17, 17, 19), text=(238, 238, 240), off=(92, 92, 98),
                 hub=(24, 24, 27, 255), hub_line=(62, 62, 68, 255), pill=(46, 46, 51, 255),
                 pill_line=(72, 72, 78, 255), cap=(242, 242, 243)),
    "light": dict(disc=((252, 252, 253, 252), (238, 238, 242, 252)), rim=(0, 0, 0, 30), shadow=95,
                  petal=((255, 255, 255, 255), (246, 246, 249, 255)), edge=(214, 214, 220, 255), pshadow=45,
                  hov=((44, 44, 48, 255), (24, 24, 27, 255)), hov_edge=(12, 12, 14, 255),
                  on=(255, 255, 255), text=(29, 29, 31), off=(178, 178, 184),
                  hub=(246, 246, 248, 255), hub_line=(214, 214, 220, 255), pill=(255, 255, 255, 255),
                  pill_line=(206, 206, 212, 255), cap=(29, 29, 31)),
    "glass": dict(disc=((236, 239, 246, 46), (196, 202, 214, 34)), rim=(255, 255, 255, 215), shadow=90,
                  petal=((255, 255, 255, 58), (255, 255, 255, 26)), edge=(255, 255, 255, 0), pshadow=30,
                  hov=((255, 255, 255, 252), (243, 243, 247, 246)), hov_edge=(255, 255, 255, 255),
                  on=(20, 20, 24), text=(255, 255, 255), off=(205, 205, 212),
                  hub=(255, 255, 255, 20), hub_line=(255, 255, 255, 95), pill=(255, 255, 255, 62),
                  pill_line=(255, 255, 255, 140), cap=(255, 255, 255)),
}
WT = dict(WHEEL_THEMES["dark"])
THEME = "dark"


INTENSITY = 80   # 80 = the designed look; lower = more see-through, higher = more solid


def _apply():
    WT.clear()
    WT.update(WHEEL_THEMES[THEME])
    m = INTENSITY / 80
    for k in ("disc", "petal"):
        WT[k] = tuple(c[:3] + (max(0, min(255, int(round(c[3] * m)))),) for c in WT[k])


def set_theme(name: str):
    global THEME
    THEME = name if name in WHEEL_THEMES else "dark"
    _apply()


def set_intensity(v: int):
    global INTENSITY
    INTENSITY = max(0, min(100, int(v)))
    _apply()


def needs_backdrop() -> bool:
    return THEME == "glass" or WT["disc"][1][3] < 250


def glass_backdrop(img: Image.Image, scale: float) -> Image.Image:
    """Blur + saturate a screen grab so it reads like frosted glass."""
    from PIL import ImageEnhance
    img = img.convert("RGB").filter(ImageFilter.GaussianBlur(24 * scale))
    img = ImageEnhance.Color(img).enhance(1.7)
    return ImageEnhance.Brightness(img).enhance(1.04).convert("RGBA")


def _vgrad(size, top, bottom):
    w, h = size
    col = Image.new("RGBA", (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        col.putpixel((0, y), tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(4)))
    return col.resize((w, h))


class WheelArt:
    """Pre-renders static layers for one wheel; frame() composes the hover state."""

    def __init__(self, items: list[dict], scale: float, kind: str):
        # item: {"key", "label", "sub" (optional), "icon" (optional), "disabled"}
        self.items, self.kind = items, kind
        self.g = Geo(len(items), scale)
        g = self.g
        self.masks = [_petal_mask(g, i) for i in range(g.n)]
        self.pop_masks = {}
        size = (g.size, g.size)

        # base: shadow + disc + petals
        base = Image.new("RGBA", size, (0, 0, 0, 0))
        disc = Image.new("L", size, 0)
        ImageDraw.Draw(disc).ellipse([g.c - g.R, g.c - g.R, g.c + g.R, g.c + g.R], 255)
        sh = Image.new("RGBA", size, (0, 0, 0, 0))
        sh.putalpha(ImageChops.offset(disc, 0, int(6 * g.s)).filter(ImageFilter.GaussianBlur(12 * g.s)).point(
            lambda v: v * WT["shadow"] // 255))
        base.alpha_composite(sh)
        disc_fill = _vgrad(size, *WT["disc"])
        disc_fill.putalpha(ImageChops.multiply(disc, disc_fill.getchannel("A")))
        base.alpha_composite(disc_fill)
        rim = Image.new("RGBA", size, WT["rim"][:3] + (0,))
        rim_mask = ImageChops.subtract(disc, disc.filter(ImageFilter.MinFilter(3)))
        if THEME == "glass":  # specular rim: bright on top, fading toward the bottom
            grad = _vgrad(size, (0, 0, 0, 255), (0, 0, 0, 70)).getchannel("A")
            rim_mask = ImageChops.multiply(rim_mask, grad)
        rim.putalpha(rim_mask.point(lambda v: v * WT["rim"][3] // 255))
        base.alpha_composite(rim)
        self.disc_mask = disc

        petal_fill = _vgrad(size, *WT["petal"])
        for m in self.masks:
            base.alpha_composite(self._petal_layer(m, petal_fill))
        self.base = base
        self.petal_fill = petal_fill
        self.cache = {}

    def _petal_layer(self, m, fill, shadow=True, edge=None):
        edge = edge or WT["edge"]
        g = self.g
        size = (g.size, g.size)
        lay = Image.new("RGBA", size, (0, 0, 0, 0))
        if shadow:
            s = Image.new("RGBA", size, (0, 0, 0, 0))
            s.putalpha(ImageChops.offset(m, 0, int(2 * g.s)).filter(ImageFilter.GaussianBlur(3 * g.s)).point(
                lambda v: v * WT["pshadow"] // 255))
            lay.alpha_composite(s)
        e = Image.new("RGBA", size, edge[:3] + (0,))
        e.putalpha(m.point(lambda v: v * edge[3] // 255) if len(edge) > 3 else m)
        lay.alpha_composite(e)
        inner = m.filter(ImageFilter.MinFilter(3))
        f = fill.copy()
        f.putalpha(ImageChops.multiply(inner, fill.getchannel("A")))
        lay.alpha_composite(f)
        if THEME == "glass" and edge[3] < 255:
            lay.alpha_composite(self._specular(m))
        return lay

    def _specular(self, m):
        """Liquid-glass light edge: crisp bright line on top, fading down, plus a soft inner glow."""
        g = self.g
        box = m.getbbox()
        if not box:
            return Image.new("RGBA", m.size, (0, 0, 0, 0))
        x0, y0, x1, y1 = box
        grad = Image.new("L", (1, m.height), 0)
        for y in range(m.height):
            t = min(max((y - y0) / max(1, y1 - y0), 0), 1)
            grad.putpixel((0, y), int(255 - 185 * t))
        grad = grad.resize(m.size)
        line = ImageChops.subtract(m, m.filter(ImageFilter.MinFilter(3)))
        k = max(3, int(5 * g.s) | 1)
        glow = ImageChops.subtract(m, m.filter(ImageFilter.MinFilter(k))).filter(ImageFilter.GaussianBlur(1.5 * g.s))
        a = ImageChops.add(line.point(lambda v: v * 200 // 255), glow.point(lambda v: v * 70 // 255))
        a = ImageChops.multiply(ImageChops.multiply(a, grad), m)
        out = Image.new("RGBA", m.size, (255, 255, 255, 0))
        out.putalpha(a)
        return out

    def frame(self, hover, caption: str) -> Image.Image:
        key = (hover, caption)
        if key in self.cache:
            return self.cache[key]
        g = self.g
        im = self.base.copy()
        if isinstance(hover, int) and not self.items[hover].get("disabled"):
            if hover not in self.pop_masks:
                self.pop_masks[hover] = _petal_mask(g, hover, pop=6 * g.s)
            m = self.pop_masks[hover]
            fill = _vgrad((g.size, g.size), *WT["hov"])
            im.alpha_composite(self._petal_layer(m, fill, edge=WT["hov_edge"]))
        tl = Image.new("RGBA", im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(tl)
        for i, it in enumerate(self.items):
            on = i == hover and not it.get("disabled")
            pop = 6 * g.s if on else 0
            cx, cy = _center_of(g, i, pop)
            col = WT["on"] if on else (WT["off"] if it.get("disabled") else WT["text"])
            if it.get("icon"):
                d.text((cx, cy - 9 * g.s), it["icon"], font=font("SegoeIcons.ttf", int(19 * g.s)), fill=col,
                       anchor="mm")
                lab = it["label"].upper()
                sz = 10.5 if len(lab) <= 9 else 9
                d.text((cx, cy + 13 * g.s), lab, font=label_font(lab, int(sz * g.s)), fill=col, anchor="mm")
            else:
                lab = it["label"].upper()
                sz = 17 if len(lab) <= 4 else (14 if len(lab) <= 6 else 11.5)
                d.text((cx, cy), lab, font=label_font(lab, int(sz * g.s)), fill=col, anchor="mm")
        if THEME == "glass":
            sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
            ta = tl.getchannel("A")
            if isinstance(hover, int) and hover in self.pop_masks:  # no shadow on the white active slice
                ta = ImageChops.multiply(ta, ImageChops.invert(self.pop_masks[hover]))
            sh.putalpha(ta.filter(ImageFilter.GaussianBlur(2.2 * g.s)).point(lambda v: v * 110 // 255))
            im.alpha_composite(ImageChops.offset(sh, 0, max(1, int(g.s))))
        im.alpha_composite(tl)
        # hub
        hub = g.hub
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
        do = ImageDraw.Draw(ov)
        do.ellipse([g.c - hub, g.c - hub, g.c + hub, g.c + hub], fill=WT["hub"], outline=WT["hub_line"],
                   width=max(1, int(g.s)))
        cap = caption or ""
        f = label_font(cap, int((11 if len(cap) > 8 else 12.5) * g.s))
        tw = d.textlength(cap, font=f) if cap else 0
        pw = max(tw + 26 * g.s, 66 * g.s)
        pw = min(pw, hub * 2 - 6 * g.s)
        ph = 30 * g.s
        do.rounded_rectangle([g.c - pw / 2, g.c - ph / 2, g.c + pw / 2, g.c + ph / 2], radius=ph / 2,
                             fill=WT["pill"], outline=WT["pill_line"])
        im.alpha_composite(ov)
        d = ImageDraw.Draw(im)
        if cap:
            while d.textlength(cap, font=f) > pw - 12 * g.s and len(cap) > 4:
                cap = cap[:-2] + "…"
            d.text((g.c, g.c), cap, font=f, fill=WT["cap"], anchor="mm")
        self.cache[key] = im
        return im


def catch_image(scale: float) -> Image.Image:
    """Almost invisible disc used as a drop target before the drag data is known."""
    g = Geo(1, scale)
    im = Image.new("RGBA", (g.size, g.size), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse([g.c - g.R, g.c - g.R, g.c + g.R, g.c + g.R], fill=(0, 0, 0, 1))
    return im


# ------------------------------------------------------------------ Win32 layered window
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = 0x80000, 0x80, 0x8000000, 0x8
ULW_ALPHA, AC_SRC_ALPHA = 2, 1

user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.GetParent.restype = wintypes.HWND
user32.GetDC.restype = wintypes.HDC
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
                                   wintypes.HANDLE, wintypes.DWORD]
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


user32.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                       ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
                                       wintypes.DWORD, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]


def make_layered(hwnd, noactivate=True):
    st = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    st |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
    if noactivate:
        st |= WS_EX_NOACTIVATE
    # Tk may have used SetLayeredWindowAttributes on this window, which blocks UpdateLayeredWindow
    # until the layered bit is cleared and set again.
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, st & ~WS_EX_LAYERED)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, st)


_BLANK = None


def blank_layered(hwnd):
    """Park a layered window: fully transparent and off-screen, but still mapped (no flash on next show)."""
    global _BLANK
    if _BLANK is None:
        _BLANK = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    update_layered(hwnd, _BLANK, -32000, -32000, 0)


def update_layered(hwnd, img: Image.Image, x: int, y: int, alpha: int = 255):
    w, h = img.size
    r, g, b, a = img.convert("RGBa").split()  # premultiplied
    data = Image.merge("RGBA", (b, g, r, a)).tobytes()
    screen = user32.GetDC(None)
    mem = gdi32.CreateCompatibleDC(screen)
    bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    hbmp = gdi32.CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    ctypes.memmove(bits, data, len(data))
    old = gdi32.SelectObject(mem, hbmp)
    blend = BLENDFUNCTION(0, 0, max(0, min(255, int(alpha))), AC_SRC_ALPHA)
    ok = user32.UpdateLayeredWindow(hwnd, screen, ctypes.byref(wintypes.POINT(x, y)),
                                    ctypes.byref(wintypes.SIZE(w, h)), mem, ctypes.byref(wintypes.POINT(0, 0)),
                                    0, ctypes.byref(blend), ULW_ALPHA)
    gdi32.SelectObject(mem, old)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(None, screen)
    return ok
