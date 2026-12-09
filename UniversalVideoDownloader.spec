# PyInstaller spec for Universal Video Downloader
# Build:  pyinstaller UniversalVideoDownloader.spec --noconfirm
# Optional: put FFmpeg in an "ffmpeg/" folder next to this file (ffmpeg.exe on
# Windows) and it will be bundled automatically.

import os
import sys
from PyInstaller.utils.hooks import collect_submodules, collect_all

try:
    from kivymd import hooks_path as kivymd_hooks_path
except Exception:
    kivymd_hooks_path = None

# KivyMD loads some modules (like icon_definitions) from .kv text that
# PyInstaller can't see, so include the whole package, its files and fonts.
kivymd_datas, kivymd_binaries, kivymd_hidden = collect_all("kivymd")

# yt-dlp loads its site extractors dynamically, so include them all.
hiddenimports = (
    collect_submodules("yt_dlp")
    + kivymd_hidden
    + ["PIL._tkinter_finder"]
)

datas = list(kivymd_datas)
if os.path.isdir("ffmpeg"):
    datas.append(("ffmpeg", "ffmpeg"))
elif os.name == "nt":
    # Don't silently ship an app that can't merge/convert on PCs without FFmpeg.
    print("WARNING: no ffmpeg/ folder found - the app will rely on FFmpeg being on PATH.")
for _logo in ("logo.png", "Logo.png"):
    if os.path.isfile(_logo):
        datas.append((_logo, "."))
        break

ICON = "icon.ico" if os.path.isfile("icon.ico") else None

# Windows only: Kivy's SDL2/GLEW runtime (older Kivy versions need this).
kivy_bins = []
try:
    from kivy_deps import sdl2, glew
    kivy_bins = sdl2.dep_bins + glew.dep_bins
except Exception:
    pass

a = Analysis(
    ["main_10.py"],
    pathex=["."],
    binaries=kivymd_binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[kivymd_hooks_path] if kivymd_hooks_path else [],
    excludes=["matplotlib", "numpy", "scipy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Universal Video Downloader",
    console=False,          # set True while debugging to see error messages
    upx=False,              # UPX often triggers antivirus false positives
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    *[Tree(p) for p in kivy_bins],
    upx=False,
    name="Universal Video Downloader",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Universal Video Downloader.app",
        # icon="icon.icns",
        bundle_identifier="com.sahinhaque.universalvideodownloader",
    )