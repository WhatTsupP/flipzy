"""Flipzy core: file categories, conversions, file tools and file actions.

Everything runs locally. Media goes through ffmpeg, documents through Python
libraries or Microsoft Office (COM) when it is installed.
"""
from __future__ import annotations

import csv
import gzip
import html
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import zipfile
from html.parser import HTMLParser
from pathlib import Path

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")

# ------------------------------------------------------------------ categories
CATS = {
    "image": "jpg jpeg png webp bmp tif tiff avif heic heif gif ico svg jfif",
    "audio": "mp3 m4a wav flac ogg oga opus aiff aif wma aac",
    "video": "mp4 mov mkv webm avi wmv m4v flv 3gp ts mts m2ts mpg mpeg",
    "pdf": "pdf",
    "word": "docx doc rtf odt",
    "text": "md markdown txt",
    "html": "html htm",
    "slides": "pptx ppt odp",
    "sheet": "xlsx xls ods csv tsv json",
    "subtitle": "srt vtt ass ssa",
    "archive": "zip tar gz tgz rar 7z",
}
EXT2CAT = {e: c for c, exts in CATS.items() for e in exts.split()}
CAT_LABEL = {"image": "Image", "audio": "Audio", "video": "Video", "pdf": "PDF", "word": "Document",
             "text": "Text", "html": "Web page", "slides": "Slides", "sheet": "Spreadsheet",
             "subtitle": "Subtitles", "archive": "Archive", "other": "File", "folder": "Folder"}

CONVERT = {
    "image": ["jpg", "png", "webp", "avif", "heic", "tiff", "bmp", "gif", "ico", "pdf"],
    "audio": ["mp3", "m4a", "wav", "flac", "ogg", "opus", "aiff", "wma"],
    "video": ["mp4", "mov", "mkv", "webm", "avi", "wmv", "gif", "mp3"],
    "pdf": ["docx", "jpg", "png", "txt", "md", "html"],
    "word": ["pdf", "docx", "odt", "rtf", "txt", "md", "html"],
    "text": ["docx", "pdf", "html", "md", "txt"],
    "html": ["pdf", "docx", "md", "txt"],
    "slides": ["pdf", "pptx", "jpg", "png"],
    "sheet": ["xlsx", "csv", "tsv", "json", "ods", "pdf"],
    "subtitle": ["srt", "vtt", "txt"],
    "archive": ["extract"],
    "other": [],
    "folder": ["zip"],
}

TOOLS = {
    "image": ["compress", "resize", "rotate", "flip", "square", "strip", "merge_pdf", "zip"],
    "video": ["compress", "resize", "rotate", "trim", "mute", "split", "merge", "zip"],
    "audio": ["compress", "trim", "split", "merge", "normalize", "mono", "zip"],
    "pdf": ["compress", "split", "merge", "rotate", "zip"],
    "text": ["merge", "zip"],
}
TOOL_LABEL = {
    "compress": ("Compress", "smaller file"), "resize": ("Resize", "50%"),
    "rotate": ("Rotate", "90° right"), "flip": ("Flip", "mirror"), "square": ("Crop", "square"),
    "strip": ("Clean", "remove metadata"), "merge_pdf": ("Merge", "into PDF"),
    "zip": ("Zip", "archive"), "trim": ("Trim", "choose time…"), "mute": ("Mute", "remove audio"),
    "split": ("Split", "into parts…"), "merge": ("Merge", "into one file"),
    "normalize": ("Normalize", "loudness"), "mono": ("Mono", "single channel"),
}
TOOL_NEEDS_MULTI = {"merge", "merge_pdf"}
TOOL_NEEDS_INPUT = {"trim", "split"}

ACTIONS = ["copy", "move", "path", "terminal", "float", "openwith"]
ACTION_LABEL = {"copy": ("Copy", "to clipboard"), "move": ("Move", "to folder…"),
                "path": ("Copy Path", "as text"), "terminal": ("Terminal", "open here"),
                "float": ("Float", "pin on screen"), "openwith": ("Open with", "choose app…")}


def category(p: Path) -> str:
    if p.is_dir():
        return "folder"
    low = p.name.lower()
    if low.endswith((".tar.gz", ".tgz")):
        return "archive"
    return EXT2CAT.get(low.rsplit(".", 1)[-1] if "." in low else "", "other")


def ext_of(p: Path) -> str:
    return p.suffix.lower().lstrip(".")


def convert_targets(cat: str, p: Path | None = None) -> list[str]:
    t = list(CONVERT.get(cat, []))
    if p is not None:
        e = {"jpeg": "jpg", "jfif": "jpg", "tif": "tiff", "aif": "aiff", "htm": "html",
             "markdown": "md", "heif": "heic", "oga": "ogg"}.get(ext_of(p), ext_of(p))
        if e in t and len(t) > 1:
            t.remove(e)
    return t


def tool_list(cat: str) -> list[str]:
    return TOOLS.get(cat, ["zip"])


# ------------------------------------------------------------------ settings
class Settings(dict):
    DEFAULTS = {
        "key_convert": "shift", "key_tools": "ctrl", "key_actions": "alt",
        "save_to": "",            # "" = next to the original file
        "quality": "balanced",    # high | balanced | small
        "keyboard": True,         # Shift+Enter in Explorer opens the wheel
        "all_apps": False,        # allow dragging from any app, not just Explorer/Desktop
        "wheel_size": 420,
        "font": "Prompt",
        "theme": "dark",
        "intensity": 80,
    }
    path = Path(os.environ.get("APPDATA", Path.home())) / "Flipzy" / "settings.json"

    def __init__(self):
        super().__init__(self.DEFAULTS)
        try:
            self.update(json.loads(self.path.read_text("utf-8")))
        except Exception:
            pass

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self, indent=2, ensure_ascii=False), "utf-8")


SETTINGS = Settings()


def qlevel(force: str | None = None) -> dict:
    q = force or SETTINGS["quality"]
    return {
        "high": dict(crf=18, jpg=2, webp=92, avif=22, abr=320, img=95),
        "balanced": dict(crf=23, jpg=4, webp=82, avif=30, abr=192, img=85),
        "small": dict(crf=30, jpg=8, webp=65, avif=40, abr=112, img=65),
    }[q]


# ------------------------------------------------------------------ output naming
def out_dir_for(src: Path) -> Path:
    d = SETTINGS.get("save_to") or ""
    if d and Path(d).is_dir():
        return Path(d)
    return src.parent


def unique(dirpath: Path, stem: str, ext: str = "") -> Path:
    suffix = f".{ext}" if ext else ""
    p = dirpath / f"{stem}{suffix}"
    n = 2
    while p.exists():
        p = dirpath / f"{stem} {n}{suffix}"
        n += 1
    return p


def stem_of(p: Path) -> str:
    return p.name[:-7] if p.name.lower().endswith(".tar.gz") else p.stem


def out_for(src: Path, ext: str, tag: str = "") -> Path:
    stem = stem_of(src) + (f" {tag}" if tag else "")
    if not tag and ext_of(src) == ext:
        stem += " converted"
    return unique(out_dir_for(src), stem, ext)


# ------------------------------------------------------------------ ffmpeg
class JobError(Exception):
    pass


def media_duration(src: Path) -> float:
    if not FFPROBE:
        return 0.0
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)],
                       capture_output=True, text=True, creationflags=NOWIN)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def ffmpeg(args, progress=None, duration: float = 0.0):
    if not FFMPEG:
        raise JobError("ffmpeg is not installed (winget install Gyan.FFmpeg)")
    cmd = [FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y"]
    if progress and duration:
        cmd += ["-progress", "pipe:1", "-nostats"]
    cmd += [str(a) for a in args]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", creationflags=NOWIN)
    err_lines = []
    t = threading.Thread(target=lambda: err_lines.extend(proc.stderr), daemon=True)
    t.start()
    for line in proc.stdout:
        if progress and duration and line.startswith("out_time_us="):
            try:
                progress(min(0.99, int(line.split("=")[1]) / 1e6 / duration))
            except ValueError:
                pass
    proc.wait()
    t.join(1)
    if proc.returncode != 0:
        msg = "".join(err_lines).strip().splitlines()
        raise JobError(msg[-1] if msg else "ffmpeg failed")


def _alpha_to_white():
    return ("format=rgba,geq=r='r(X,Y)*alpha(X,Y)/255+255-alpha(X,Y)':"
            "g='g(X,Y)*alpha(X,Y)/255+255-alpha(X,Y)':b='b(X,Y)*alpha(X,Y)/255+255-alpha(X,Y)'")


def _pil_open(src: Path):
    from PIL import Image
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    try:
        im = Image.open(src)
        im.load()
        return im
    except Exception:
        tmp = Path(tempfile.mkdtemp(prefix="som_")) / "frame.png"
        ffmpeg(["-i", src, "-frames:v", "1", tmp])
        im = Image.open(tmp)
        im.load()
        return im


def _ff_input(src: Path) -> Path:
    """HEIC/HEIF are decoded by Pillow first; ffmpeg's HEIF support is unreliable."""
    if ext_of(src) not in ("heic", "heif"):
        return src
    tmp = Path(tempfile.mkdtemp(prefix="som_")) / (src.stem + ".png")
    _pil_open(src).save(tmp)
    return tmp


# ------------------------------------------------------------------ conversions
def conv_image(src: Path, target: str, out: Path, ctx):
    q = qlevel()
    if target == "pdf":
        _pil_open(src).convert("RGB").save(out, "PDF", resolution=150)
        return
    if target == "heic":
        try:
            import pillow_heif
        except ImportError:
            raise JobError("HEIC needs pillow-heif (pip install pillow-heif)")
        pillow_heif.register_heif_opener()
        im = _pil_open(src)
        im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
        im.save(out, "HEIF", quality=q["img"])
        return
    vf, args = [], ["-i", _ff_input(src)]
    if target == "ico":
        vf = ["scale=256:256:force_original_aspect_ratio=decrease"]
    if target in ("jpg", "bmp"):
        vf += [_alpha_to_white(), "format=yuvj444p" if target == "jpg" else "format=bgr24"]
    if target == "gif":
        vf += ["split[a][b];[a]palettegen[p];[b][p]paletteuse"]
    if vf:
        args += ["-vf", ",".join(vf)]
    if target == "jpg":
        args += ["-q:v", q["jpg"]]
    elif target == "webp":
        args += ["-c:v", "libwebp", "-quality", q["webp"]]
    elif target == "avif":
        args += ["-c:v", "libaom-av1", "-still-picture", "1", "-crf", q["avif"], "-cpu-used", "6"]
    ffmpeg(args + ["-frames:v", "1", "-update", "1", out])


AUDIO_CODEC = {"mp3": ["-c:a", "libmp3lame"], "m4a": ["-c:a", "aac"], "ogg": ["-c:a", "libvorbis"],
               "opus": ["-c:a", "libopus"], "wma": ["-c:a", "wmav2"], "flac": ["-c:a", "flac"],
               "wav": ["-c:a", "pcm_s16le"], "aiff": ["-c:a", "pcm_s16be"]}


def audio_args(target: str, quality=None):
    a = list(AUDIO_CODEC[target])
    if target in ("mp3", "m4a", "ogg", "opus", "wma"):
        br = qlevel(quality)["abr"]
        a += ["-b:a", f"{min(br, 256) if target == 'opus' else br}k"]
    return a


def video_args(target: str, quality=None):
    crf = qlevel(quality)["crf"]
    if target in ("mp4", "mov", "mkv", "m4v"):
        a = ["-c:v", "libx264", "-preset", "medium", "-crf", crf, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k"]
        return a + (["-movflags", "+faststart"] if target != "mkv" else [])
    if target == "webm":
        return ["-c:v", "libvpx-vp9", "-crf", crf + 10, "-b:v", "0", "-row-mt", "1", "-deadline", "good",
                "-cpu-used", "4", "-c:a", "libopus", "-b:a", "128k"]
    qv = max(2, round(crf / 3))
    if target == "avi":
        return ["-c:v", "mpeg4", "-q:v", qv, "-c:a", "libmp3lame", "-b:a", "192k"]
    if target == "wmv":
        return ["-c:v", "wmv2", "-q:v", qv, "-c:a", "wmav2", "-b:a", "192k"]
    raise JobError(f"unknown video format {target}")


def gif_filter(width=480, fps=12):
    return (f"fps={fps},scale='min({width},iw)':-1:flags=lanczos,split[a][b];"
            f"[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4")


def conv_audio(src, target, out, ctx):
    ffmpeg(["-i", src, "-vn", *audio_args(target), out], ctx.progress, media_duration(src))


def conv_video(src, target, out, ctx):
    dur = media_duration(src)
    if target in AUDIO_CODEC:
        return ffmpeg(["-i", src, "-vn", *audio_args(target), out], ctx.progress, dur)
    if target == "gif":
        return ffmpeg(["-i", src, "-vf", gif_filter(), "-loop", "0", out], ctx.progress, dur)
    ffmpeg(["-i", src, *video_args(target), out], ctx.progress, dur)


# ---- subtitles
def conv_subtitle(src, target, out, ctx):
    if target != "txt":
        return ffmpeg(["-i", src, out])
    tmp = Path(tempfile.mkdtemp(prefix="som_")) / "s.srt"
    ffmpeg(["-i", src, tmp])
    lines = []
    for ln in tmp.read_text("utf-8", errors="replace").splitlines():
        ln = ln.strip()
        if not ln or ln.isdigit() or "-->" in ln:
            continue
        ln = re.sub(r"<[^>]+>|\{[^}]+\}", "", ln)
        if not lines or lines[-1] != ln:
            lines.append(ln)
    out.write_text("\n".join(lines) + "\n", "utf-8")


# ---- spreadsheets
def read_table(src: Path):
    e = ext_of(src)
    if e in ("xlsx", "xls", "ods"):
        if e == "xlsx":
            import openpyxl
            ws = openpyxl.load_workbook(src, read_only=True, data_only=True).active
            return [["" if v is None else v for v in row] for row in ws.iter_rows(values_only=True)]
        tmp = Path(tempfile.mkdtemp(prefix="som_")) / "t.xlsx"
        office_excel(src, tmp, 51)
        return read_table(tmp)
    text = src.read_text("utf-8-sig", errors="replace")
    if e == "json":
        data = json.loads(text)
        if isinstance(data, dict):
            data = next((v for v in data.values() if isinstance(v, list)), [data])
        if data and isinstance(data[0], dict):
            keys = list(dict.fromkeys(k for row in data for k in row))
            return [keys] + [[row.get(k, "") for k in keys] for row in data]
        return [r if isinstance(r, list) else [r] for r in data]
    delim = "\t" if e == "tsv" else (csv.Sniffer().sniff(text[:4096], ",;|\t").delimiter if text.strip() else ",")
    return list(csv.reader(io.StringIO(text), delimiter=delim))


def conv_sheet(src, target, out, ctx):
    if target in ("pdf", "ods"):
        return office_excel(src, out, 57 if target == "pdf" else 60)
    rows = read_table(src)
    if target == "json":
        head, body = (rows[0], rows[1:]) if rows else ([], [])
        out.write_text(json.dumps([dict(zip(map(str, head), r)) for r in body], ensure_ascii=False, indent=2,
                                  default=str), "utf-8")
    elif target == "xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        for r in rows:
            ws.append([_num(v) for v in r])
        wb.save(out)
    else:
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f, delimiter="\t" if target == "tsv" else ",").writerows(rows)


def _num(v):
    if isinstance(v, str):
        try:
            return int(v) if re.fullmatch(r"-?\d{1,15}", v) else float(v) if re.fullmatch(r"-?\d+\.\d+", v) else v
        except ValueError:
            return v
    return v


# ---- text / html / markdown
class _TextOf(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article"}

    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip -= 1

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def html_to_text(h: str) -> str:
    p = _TextOf()
    p.feed(h)
    return re.sub(r"\n{3,}", "\n\n", "".join(p.out)).strip() + "\n"


def html_to_md(h: str) -> str:
    h = re.sub(r"(?is)<(script|style).*?</\1>", "", h)
    for n in range(6, 0, -1):
        h = re.sub(rf"(?is)<h{n}[^>]*>(.*?)</h{n}>", lambda m, n=n: "\n" + "#" * n + " " + m.group(1) + "\n", h)
    h = re.sub(r"(?is)<(b|strong)[^>]*>(.*?)</\1>", r"**\2**", h)
    h = re.sub(r"(?is)<(i|em)[^>]*>(.*?)</\1>", r"*\2*", h)
    h = re.sub(r'(?is)<a [^>]*href="([^"]*)"[^>]*>(.*?)</a>', r"[\2](\1)", h)
    h = re.sub(r"(?is)<li[^>]*>", "\n- ", h)
    h = re.sub(r"(?is)<br\s*/?>", "\n", h)
    h = re.sub(r"(?is)</p>", "\n\n", h)
    h = re.sub(r"(?s)<[^>]+>", "", h)
    h = html.unescape(h)
    return re.sub(r"\n{3,}", "\n\n", h).strip() + "\n"


def md_to_html(md: str, title: str) -> str:
    import markdown
    body = markdown.markdown(md, extensions=["tables", "fenced_code"])
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
            "<style>body{font-family:Segoe UI,Leelawadee UI,sans-serif;max-width:760px;margin:40px auto;"
            "line-height:1.6;padding:0 16px}pre{background:#f4f4f4;padding:12px;overflow:auto}"
            "table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:4px 8px}</style>"
            f"</head><body>{body}</body></html>")


def conv_text(src, target, out, ctx):
    text = src.read_text("utf-8-sig", errors="replace")
    if target in ("md", "txt"):
        out.write_text(text, "utf-8")
    elif target == "html":
        out.write_text(md_to_html(text, src.stem), "utf-8")
    elif target in ("docx", "pdf"):
        tmp = Path(tempfile.mkdtemp(prefix="som_")) / (src.stem + ".html")
        tmp.write_text(md_to_html(text, src.stem), "utf-8")
        office_word(tmp, out, 17 if target == "pdf" else 16)


def conv_html(src, target, out, ctx):
    if target in ("pdf", "docx"):
        return office_word(src, out, 17 if target == "pdf" else 16)
    h = src.read_text("utf-8", errors="replace")
    out.write_text(html_to_md(h) if target == "md" else html_to_text(h), "utf-8")


def conv_word(src, target, out, ctx):
    if target in ("md", "html") and ext_of(src) == "docx":
        import mammoth
        with open(src, "rb") as f:
            if target == "html":
                body = mammoth.convert_to_html(f).value
                out.write_text(f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(src.stem)}"
                               f"</title></head><body>{body}</body></html>", "utf-8")
            else:
                out.write_text(html_to_md(mammoth.convert_to_html(f).value), "utf-8")
        return
    if target == "md":
        tmp = Path(tempfile.mkdtemp(prefix="som_")) / "d.html"
        office_word(src, tmp, 10)
        return out.write_text(html_to_md(tmp.read_text("utf-8", errors="replace")), "utf-8")
    fmt = {"pdf": 17, "docx": 16, "odt": 23, "rtf": 6, "txt": 7, "html": 10}[target]
    office_word(src, out, fmt)


# ---- PDF
def conv_pdf(src, target, out, ctx):
    if target == "docx":
        return office_word(src, out, 16)
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(src))
    n = len(pdf)
    if target in ("txt", "md", "html"):
        pages = []
        for i in range(n):
            pages.append(pdf[i].get_textpage().get_text_range().replace("\r\n", "\n"))
            ctx.progress((i + 1) / n)
        if target == "html":
            body = "".join(f"<section><pre style='white-space:pre-wrap'>{html.escape(t)}</pre></section><hr>"
                           for t in pages)
            out.write_text(f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{html.escape(src.stem)}"
                           f"</title></head><body>{body}</body></html>", "utf-8")
        else:
            sep = "\n\n---\n\n" if target == "md" else "\n\n\f"
            out.write_text(sep.join(pages), "utf-8")
        return
    # images: every page at 300 DPI
    folder = None
    if n > 1:
        folder = unique(out.parent, stem_of(src))
        folder.mkdir()
        ctx.result = folder
    for i in range(n):
        img = pdf[i].render(scale=300 / 72).to_pil()
        dest = out if folder is None else folder / f"{stem_of(src)} - page {i + 1:0{len(str(n))}}.{target}"
        if target == "jpg":
            img.convert("RGB").save(dest, "JPEG", quality=qlevel()["img"])
        else:
            img.save(dest, "PNG")
        ctx.progress((i + 1) / n)
    if folder is not None:
        out.unlink(missing_ok=True)


# ---- slides
def conv_slides(src, target, out, ctx):
    if target in ("pdf", "pptx"):
        return office_ppt(src, out, 32 if target == "pdf" else 24)
    folder = unique(out.parent, stem_of(src))
    office_ppt(src, folder, 17 if target == "jpg" else 18)
    ctx.result = folder
    files = sorted(folder.glob("*"), key=lambda p: int(re.sub(r"\D", "", p.stem) or 0))
    for f in files:
        num = re.sub(r"\D", "", f.stem) or "1"
        f.rename(folder / f"{stem_of(src)} - slide {int(num):02}.{target}")


# ---- archives
def conv_archive(src, target, out, ctx):
    dest = unique(out_dir_for(src), stem_of(src))
    dest.mkdir()
    low = src.name.lower()
    root = dest.resolve()
    try:
        if low.endswith(".zip"):
            with zipfile.ZipFile(src) as z:
                for m in z.namelist():
                    if not str((dest / m).resolve()).startswith(str(root)):
                        raise JobError("archive contains unsafe paths")
                z.extractall(dest)
        elif low.endswith((".tar", ".tar.gz", ".tgz")):
            with tarfile.open(src) as t:
                t.extractall(dest, filter="data")
        elif low.endswith(".gz"):
            with gzip.open(src) as g, open(dest / src.stem, "wb") as f:
                shutil.copyfileobj(g, f)
        else:  # rar, 7z -> Windows' built-in tar (libarchive)
            r = subprocess.run(["tar", "-xf", str(src), "-C", str(dest)], capture_output=True, text=True,
                               creationflags=NOWIN)
            if r.returncode != 0:
                raise JobError(r.stderr.strip() or "could not extract")
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    # a single top-level folder inside? lift it up
    items = list(dest.iterdir())
    if len(items) == 1 and items[0].is_dir():
        lifted = unique(dest.parent, items[0].name)
        items[0].rename(lifted)
        dest.rmdir()
        dest = lifted
    ctx.result = dest


def make_zip(paths: list[Path], out: Path):
    try:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for p in paths:
                if p.is_dir():
                    for f in p.rglob("*"):
                        try:
                            z.write(f, Path(p.name) / f.relative_to(p))
                        except OSError:
                            pass  # locked / cloud-only file: skip it
                else:
                    z.write(p, p.name)
    except Exception:
        out.unlink(missing_ok=True)
        raise


CONVERTERS = {"image": conv_image, "audio": conv_audio, "video": conv_video, "subtitle": conv_subtitle,
              "sheet": conv_sheet, "text": conv_text, "html": conv_html, "word": conv_word, "pdf": conv_pdf,
              "slides": conv_slides, "archive": conv_archive}


# ------------------------------------------------------------------ Microsoft Office (COM)
_office_lock = threading.Lock()


def _com():
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    return win32com.client


def office_word(src: Path, out: Path, fmt: int):
    with _office_lock:
        wc = _com()
        try:
            app = wc.DispatchEx("Word.Application")
        except Exception:
            raise JobError("Microsoft Word is needed for this conversion")
        app.Visible = False
        app.DisplayAlerts = 0
        doc = None
        try:
            doc = app.Documents.Open(str(src), ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False,
                                     Visible=False)
            if fmt == 7:
                doc.SaveAs2(str(out), FileFormat=7, Encoding=65001)
            else:
                doc.SaveAs2(str(out), FileFormat=fmt)
        finally:
            if doc is not None:
                doc.Close(False)
            app.Quit()


def office_ppt(src: Path, out: Path, fmt: int):
    with _office_lock:
        wc = _com()
        try:
            app = wc.DispatchEx("PowerPoint.Application")
        except Exception:
            raise JobError("Microsoft PowerPoint is needed for this conversion")
        pres = None
        try:
            pres = app.Presentations.Open(str(src), True, False, False)
            pres.SaveAs(str(out), fmt)
        finally:
            if pres is not None:
                pres.Close()
            app.Quit()


def office_excel(src: Path, out: Path, fmt: int):
    with _office_lock:
        wc = _com()
        try:
            app = wc.DispatchEx("Excel.Application")
        except Exception:
            raise JobError("Microsoft Excel is needed for this conversion")
        app.Visible = False
        app.DisplayAlerts = False
        wb = None
        try:
            wb = app.Workbooks.Open(str(src), ReadOnly=True)
            if fmt == 57:
                wb.ExportAsFixedFormat(0, str(out))
            else:
                wb.SaveAs(str(out), fmt)
        finally:
            if wb is not None:
                wb.Close(False)
            app.Quit()


# ------------------------------------------------------------------ jobs
class Ctx:
    """Per-job context: progress callback and final output path."""

    def __init__(self, progress=None):
        self._p = progress or (lambda f: None)
        self.result: Path | None = None

    def progress(self, f):
        self._p(f)


def convert(src: Path, target: str, ctx: Ctx) -> Path:
    cat = category(src)
    if target == "zip":
        out = unique(out_dir_for(src), src.name if src.is_dir() else stem_of(src), "zip")
        make_zip([src], out)
        return out
    if target not in CONVERT.get(cat, []):
        raise JobError(f"{src.name}: can't convert {CAT_LABEL[cat].lower()} to {target.upper()}")
    if target == "extract":
        conv_archive(src, target, None, ctx)
        return ctx.result
    out = out_for(src, target)
    try:
        CONVERTERS[cat](src, target, out, ctx)
    except Exception:
        if out.exists() and out.is_file():
            out.unlink()
        raise
    return ctx.result or out


def run_tool(tool: str, files: list[Path], ctx: Ctx, opts: dict | None = None) -> list[Path]:
    opts = opts or {}
    cat = category(files[0])
    if tool == "zip":
        out = unique(out_dir_for(files[0]), stem_of(files[0]) if len(files) == 1 else "Archive", "zip")
        make_zip(files, out)
        return [out]
    if tool in ("merge", "merge_pdf"):
        return [merge(files, cat, tool, ctx)]
    outs = []
    for i, f in enumerate(files):
        sub = Ctx(lambda x, i=i: ctx.progress((i + x) / len(files)))
        outs += tool_one(tool, f, category(f), sub, opts)
    return outs


def tool_one(tool, src: Path, cat: str, ctx: Ctx, opts) -> list[Path]:
    e = ext_of(src)
    e = {"jpeg": "jpg", "jfif": "jpg", "tif": "tiff", "heif": "heic"}.get(e, e)
    dur = media_duration(src) if cat in ("audio", "video") else 0
    if cat == "pdf":
        return pdf_tool(tool, src, ctx)
    tag = {"compress": "compressed", "resize": "resized", "rotate": "rotated", "flip": "flipped",
           "square": "square", "strip": "clean", "trim": "trimmed", "mute": "muted",
           "normalize": "normalized", "mono": "mono"}.get(tool, tool)
    if tool == "split":
        return split_media(src, cat, int(opts.get("parts") or 2), ctx)
    out = out_for(src, e, tag)
    if cat == "image":
        if e == "heic":  # write through a modern format we can encode reliably
            out = out_for(src, "jpg", tag)
        vf = {"resize": "scale=trunc(iw/2):-2", "rotate": "transpose=1", "flip": "hflip",
              "square": "crop='min(iw,ih)':'min(iw,ih)'", "compress": None, "strip": None}[tool]
        args = ["-i", _ff_input(src)]
        if vf:
            args += ["-vf", vf]
        oe = ext_of(out)
        q = qlevel("small" if tool == "compress" else None)
        if oe == "jpg":
            args += ["-q:v", q["jpg"]]
        elif oe == "webp":
            args += ["-c:v", "libwebp", "-quality", q["webp"]]
        elif oe == "avif":
            args += ["-c:v", "libaom-av1", "-still-picture", "1", "-crf", q["avif"], "-cpu-used", "6"]
        elif oe == "png" and tool == "compress":
            args += ["-compression_level", "100", "-pred", "mixed"]
        if oe == "gif" and tool not in ("compress",):
            pass
        args += ["-map_metadata", "-1"]
        if oe != "gif":
            args += ["-frames:v", "1", "-update", "1"]
        ffmpeg(args + [out])
        if tool == "compress" and out.stat().st_size >= src.stat().st_size and oe == "png":
            # PNG is lossless; fall back to a palette-reduced PNG which is usually much smaller
            from PIL import Image
            im = Image.open(src)
            im.convert("RGBA").quantize(256, method=Image.Quantize.FASTOCTREE).save(out, optimize=True)
        return [out]
    if cat == "video":
        if out.suffix.lower() not in (".mp4", ".mov", ".mkv", ".webm", ".avi", ".wmv", ".m4v"):
            out = out_for(src, "mp4", tag)
        oe = ext_of(out)
        oe_args = video_args(oe if oe != "m4v" else "mp4", "small" if tool == "compress" else None)
        pre, vf, extra = [], None, []
        if tool == "resize":
            vf = "scale=trunc(iw/4)*2:-2"
        elif tool == "rotate":
            vf = "transpose=1"
        elif tool == "mute":
            extra = ["-an"]
            oe_args = [a for a in oe_args]
            i = oe_args.index("-c:a") if "-c:a" in oe_args else None
            if i is not None:
                del oe_args[i:i + 4]
        elif tool == "trim":
            pre, dur = trim_window(opts, dur)
        args = pre + ["-i", src] + (["-vf", vf] if vf else []) + oe_args + extra + [out]
        ffmpeg(args, ctx.progress, dur)
        return [out]
    if cat == "audio":
        if e not in AUDIO_CODEC:
            out = out_for(src, "m4a", tag)
        oe = ext_of(out)
        pre, af = [], None
        if tool == "trim":
            pre, dur = trim_window(opts, dur)
        elif tool == "normalize":
            af = "loudnorm=I=-16:TP=-1.5:LRA=11"
        elif tool == "mono":
            af = "pan=mono|c0=0.5*c0+0.5*c1"
        q = "small" if tool == "compress" else None
        ffmpeg(pre + ["-i", src, "-vn"] + (["-af", af] if af else []) + audio_args(oe, q) + [out], ctx.progress, dur)
        return [out]
    raise JobError(f"{tool} isn't available for {CAT_LABEL[cat].lower()} files")


def parse_time(s: str) -> float:
    s = (s or "").strip()
    if not s:
        return 0.0
    parts = [float(x) for x in s.replace(",", ".").split(":")]
    v = 0.0
    for p in parts:
        v = v * 60 + p
    return v


def trim_window(opts, dur):
    a, b = parse_time(opts.get("start")), parse_time(opts.get("end"))
    pre = []
    if a:
        pre += ["-ss", f"{a:.3f}"]
    if b and b > a:
        pre += ["-to", f"{b:.3f}"]
        return pre, b - a
    return pre, max(0.0, dur - a)


def split_media(src, cat, parts, ctx):
    dur = media_duration(src)
    if not dur:
        raise JobError("couldn't read the length of this file")
    parts = max(2, min(parts, 50))
    seg = dur / parts
    outs = []
    e = ext_of(src)
    for i in range(parts):
        out = out_for(src, e, f"part {i + 1}")
        args = ["-ss", f"{i * seg:.3f}", "-i", src, "-t", f"{seg:.3f}"]
        if cat == "video":
            args += video_args(e if e in ("mp4", "mov", "mkv", "webm", "avi", "wmv") else "mp4")
        else:
            args += ["-vn"] + (audio_args(e) if e in AUDIO_CODEC else ["-c:a", "aac"])
        ffmpeg(args + [out], lambda f, i=i: ctx.progress((i + f) / parts), seg)
        outs.append(out)
    return outs


def merge(files: list[Path], cat: str, tool: str, ctx) -> Path:
    if len(files) < 2:
        raise JobError("drop two or more files to merge")
    first = files[0]
    if tool == "merge_pdf" or cat == "image":
        out = unique(out_dir_for(first), f"{stem_of(first)} merged", "pdf")
        imgs = [_pil_open(f).convert("RGB") for f in files]
        imgs[0].save(out, "PDF", save_all=True, append_images=imgs[1:], resolution=150)
        return out
    if cat == "pdf":
        from pypdf import PdfWriter
        w = PdfWriter()
        for f in files:
            w.append(str(f))
        out = unique(out_dir_for(first), f"{stem_of(first)} merged", "pdf")
        with open(out, "wb") as fh:
            w.write(fh)
        return out
    if cat == "text":
        out = unique(out_dir_for(first), f"{stem_of(first)} merged", ext_of(first))
        out.write_text("\n\n".join(f.read_text("utf-8-sig", errors="replace").rstrip() for f in files) + "\n", "utf-8")
        return out
    if cat in ("audio", "video"):
        e = ext_of(first)
        total = sum(media_duration(f) for f in files)
        out = unique(out_dir_for(first), f"{stem_of(first)} merged", e if e in AUDIO_CODEC or e in (
            "mp4", "mov", "mkv", "webm", "avi", "wmv") else ("m4a" if cat == "audio" else "mp4"))
        oe = ext_of(out)
        args = []
        for f in files:
            args += ["-i", f]
        n = len(files)
        if cat == "audio":
            fc = "".join(f"[{i}:a:0]" for i in range(n)) + f"concat=n={n}:v=0:a=1[a]"
            args += ["-filter_complex", fc, "-map", "[a]", *audio_args(oe)]
        else:
            # normalise every clip to the first one's size so concat accepts them
            w, h = _video_size(first)
            pre = "".join(f"[{i}:v:0]scale={w}:{h}:force_original_aspect_ratio=decrease,"
                          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30[v{i}];" for i in range(n))
            has_audio = all(_has_audio(f) for f in files)
            if has_audio:
                fc = pre + "".join(f"[v{i}][{i}:a:0]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]"
                args += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]"]
            else:
                fc = pre + "".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]"
                args += ["-filter_complex", fc, "-map", "[v]"]
            args += video_args(oe)
        ffmpeg(args + [out], ctx.progress, total)
        return out
    raise JobError(f"merge isn't available for {CAT_LABEL[cat].lower()} files")


def _video_size(f):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True, creationflags=NOWIN)
    try:
        w, h = (int(x) for x in r.stdout.strip().split(",")[:2])
        return w - w % 2, h - h % 2
    except Exception:
        return 1280, 720


def _has_audio(f):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                        "-of", "csv=p=0", str(f)], capture_output=True, text=True, creationflags=NOWIN)
    return bool(r.stdout.strip())


def pdf_tool(tool, src: Path, ctx) -> list[Path]:
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(str(src))
    if tool == "split":
        folder = unique(out_dir_for(src), f"{stem_of(src)} pages")
        folder.mkdir()
        n = len(reader.pages)
        for i, page in enumerate(reader.pages):
            w = PdfWriter()
            w.add_page(page)
            with open(folder / f"{stem_of(src)} - page {i + 1:0{len(str(n))}}.pdf", "wb") as fh:
                w.write(fh)
            ctx.progress((i + 1) / n)
        return [folder]
    w = PdfWriter(clone_from=reader)
    if tool == "rotate":
        for p in w.pages:
            p.rotate(90)
        out = out_for(src, "pdf", "rotated")
    elif tool == "compress":
        for p in w.pages:
            p.compress_content_streams()
            for img in getattr(p, "images", []):
                try:
                    if img.image.mode in ("RGB", "L") and img.image.width * img.image.height > 200_000:
                        img.replace(img.image, quality=70)
                except Exception:
                    pass
        w.compress_identical_objects()
        out = out_for(src, "pdf", "compressed")
    else:
        raise JobError(f"{tool} isn't available for PDF files")
    with open(out, "wb") as fh:
        w.write(fh)
    return [out]


# ------------------------------------------------------------------ file actions
def copy_files_to_clipboard(paths: list[Path]):
    import struct
    import win32clipboard
    files = "\0".join(str(p) for p in paths) + "\0\0"
    data = struct.pack("IiiII", 20, 0, 0, 0, 1) + files.encode("utf-16-le")
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_HDROP, data)
        effect = win32clipboard.RegisterClipboardFormat("Preferred DropEffect")
        win32clipboard.SetClipboardData(effect, struct.pack("I", 1))  # copy
    finally:
        win32clipboard.CloseClipboard()


def copy_text_to_clipboard(text: str):
    import win32clipboard
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
    finally:
        win32clipboard.CloseClipboard()


def open_terminal(folder: Path):
    wt = shutil.which("wt")
    if wt:
        subprocess.Popen([wt, "-d", str(folder)], creationflags=NOWIN)
    else:
        subprocess.Popen(["powershell", "-NoExit", "-Command", f"Set-Location -LiteralPath '{folder}'"],
                         creationflags=subprocess.CREATE_NEW_CONSOLE)


def open_with(path: Path):
    subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL", str(path)])


def reveal(path: Path):
    if path.exists():
        subprocess.Popen(["explorer", "/select,", str(path)])
