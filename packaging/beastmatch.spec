# PyInstaller onedir spec — Sprint 0/1 packaging spike.
# Build: pyinstaller packaging/beastmatch.spec --noconfirm
# Output: dist/beastmatch/beastmatch.exe (+ _internal/ with data + static)

import os

from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

hiddenimports = []
hiddenimports += collect_submodules("uvicorn")

datas = [
    (os.path.join(ROOT, "data", "species"), "data/species"),
    (os.path.join(ROOT, "data", "sources.yaml"), "data"),
    (os.path.join(ROOT, "backend", "static"), "backend/static"),
]

a = Analysis(
    [os.path.join(ROOT, "packaging", "launcher.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="beastmatch",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="beastmatch",
)
