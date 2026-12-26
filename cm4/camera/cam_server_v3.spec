# -*- mode: python ; coding: utf-8 -*-

# このファイルはCM4カメラサーバー v3 を単体実行ファイルへ変換する PyInstaller 設定を担当する。
import os
import platform
import subprocess

binaries = []
if platform.machine() == "aarch64":
    for name in ("red_mask", "uvc_capture"):
        library = os.path.join(workpath, name + ".so")
        subprocess.run(["gcc", "-O3", "-fPIC", "-shared", "-o", library,
                        os.path.join(SPECPATH, name + ".c")], check=True)
        binaries.append((library, "."))
    turbo = subprocess.check_output(["gcc", "-print-file-name=libturbojpeg.so.0"], text=True).strip()
    if os.path.isfile(turbo):
        binaries.append((turbo, "."))

a = Analysis(
    [os.path.join(SPECPATH, 'cam_server_v3.py')],
    pathex=[],
    binaries=binaries,
    datas=[(os.path.join(SPECPATH, 'default_hsv_config.json'), '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='cam_server_v3',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
