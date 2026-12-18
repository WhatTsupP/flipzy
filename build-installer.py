"""Build Flipzy-Setup.exe: zips the app files into the exe and compiles installer/Setup.cs with the
C# compiler that ships with Windows (.NET Framework 4). Run: python build-installer.py"""
import os, subprocess, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ["app.py", "core.py", "wheel.py", "ui.py", "Flipzy.pyw", "icon.ico", "flipzy_logo.png", "flipzy_icon.png",
         "requirements.txt", "uninstall.ps1"]
build = HERE / "installer" / "build"
build.mkdir(parents=True, exist_ok=True)
payload = build / "payload.zip"
with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as z:
    for f in FILES:
        z.write(HERE / f, f)
fw = Path(os.environ.get("WINDIR", r"C:\Windows")) / r"Microsoft.NET\Framework64\v4.0.30319"
out = HERE / "dist" / "Flipzy-Setup.exe"
out.parent.mkdir(exist_ok=True)
cmd = [str(fw / "csc.exe"), "/nologo", "/target:winexe", "/optimize+", "/platform:anycpu",
       f"/out:{out}", f"/win32icon:{HERE / 'icon.ico'}", f"/win32manifest:{HERE / 'installer' / 'app.manifest'}",
       "/r:System.dll", "/r:System.Core.dll", "/r:System.Drawing.dll", "/r:System.Windows.Forms.dll",
       "/r:System.Management.dll", f"/r:{fw / 'System.IO.Compression.dll'}",
       f"/r:{fw / 'System.IO.Compression.FileSystem.dll'}",
       f"/resource:{payload},payload.zip", f"/resource:{HERE / 'flipzy_logo.png'},flipzy_logo.png",
       *[f"/resource:{c},{c.name}" for c in sorted((HERE / "installer" / "cursors").glob("*.*"))],
       str(HERE / "installer" / "Setup.cs")]
r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r.stdout, r.stderr)
if r.returncode:
    sys.exit(r.returncode)
print("built", out, out.stat().st_size // 1024, "KB")
