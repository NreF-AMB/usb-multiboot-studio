# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for tidy green portable Windows package (onedir + runtime/ subfolder)."""

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=[("usb_studio/locales/*.json", "usb_studio/locales")],
    hiddenimports=[
        "tkinter",
        "tkinter.ttk",
        "tkinter.filedialog",
        "tkinter.messagebox",
        "tkinter.scrolledtext",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["usb_studio.cli"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="multibooter",
    contents_directory="runtime",  # tuck all DLLs/libs/Tcl/Tk neatly inside runtime/
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # avoid UPX packer to minimize antivirus false positives
    console=False,  # pure GUI, no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    uac_admin=False,  # avoid auto-elevation heuristic; app prompts only when writing disk
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="multibooter",
)
