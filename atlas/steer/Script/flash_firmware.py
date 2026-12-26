"""ST-Link通常更新で設定領域を保存・照合し、最後に起動許可を確定する。"""
from pathlib import Path
import argparse
import datetime
import hashlib
import subprocess
from fw_image import (APP_ADDRESS, META_ADDRESS, SETTINGS_ADDRESS, SETTINGS_SIZE,
                      metadata, validate_boot, elf_load_ranges)

def update(programmer: Path, app: Path, boot: Path, backup: Path, *, provision=False, reset=True, serial=None, connect_mode='NORMAL'):
    image, boot_image = app.read_bytes(), boot.read_bytes()
    meta = metadata(image)
    validate_boot(boot_image)
    elf_load_ranges(app.with_suffix(".elf"))
    backup.mkdir(parents=True, exist_ok=False)
    def run(*args):
        connection = ["-c", "port=SWD", "mode="+connect_mode]
        if serial:
            connection.append("sn=" + serial)
        subprocess.run([str(programmer), *connection, "-halt", *map(str, args)], check=True)
    def read(address, size, name):
        path = backup / name
        run("-u", hex(address), str(size), path)
        content = path.read_bytes()
        if len(content) != size:
            raise RuntimeError(f"読戻し長が不正です: {name}")
        return content
    if provision:
        from firmware_tools.initial_board import prepare_initial_board
        prepare_initial_board(read, run)
    before = read(SETTINGS_ADDRESS, SETTINGS_SIZE, "settings_before.bin")
    # Compare bytes, including changes from shared sources and build flags.
    # Boot changes require provisioning; see doc/guides/development.md.
    installed_boot = read(0x08000000, 16 * 1024, "boot_before.bin")
    if not provision and installed_boot[:len(boot_image)] != boot_image:
        reason = ("実機にブートが未導入です" if installed_boot == b"\xff" * len(installed_boot)
                  else "実機のブートが今回のビルドと一致しません")
        raise RuntimeError(f"{reason}。初回導入またはブート更新として、同じビルド構成で "
                           r".\Script\initial_flash.ps1 -Configuration <Debug|Release>"
                           " を実行してください。FWの消去・書き込みは開始していません。")
    body, marker = backup / "metadata_body.bin", backup / "metadata_commit.bin"
    body.write_bytes(meta[8:])
    marker.write_bytes(meta[:8])
    # Keep the metadata layout and commit order aligned with Boot/update_protocol.c.
    # Auto-erase of this aligned metadata page invalidates magic BEFORE app writes.
    # Starting at +8 leaves the final commit doubleword truly erased (no FF programming).
    run("-w", body, hex(META_ADDRESS + 8), "-v")
    if provision:
        run("-w", boot, "0x08000000", "-v")
    run("-w", app, hex(APP_ADDRESS), "-v")
    after = read(SETTINGS_ADDRESS, SETTINGS_SIZE, "settings_after.bin")
    if before != after:
        raise RuntimeError("設定領域の照合に失敗しました。起動許可を確定しません。バックアップを保持してください")
    run("--skipErase", "-w", marker, hex(META_ADDRESS), "-v")
    if read(META_ADDRESS, len(meta), "metadata_after.bin") != meta:
        raise RuntimeError("起動メタデータの読戻しが一致しません")
    print(f"設定保持確認 SHA256={hashlib.sha256(after).hexdigest()} backup={backup}")
    if reset:
        run("-rst")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--programmer", type=Path, required=True)
    p.add_argument("--app", type=Path, required=True)
    p.add_argument("--boot", type=Path, required=True)
    p.add_argument("--backup", type=Path)
    p.add_argument("--provision", action="store_true")
    p.add_argument("--no-reset", action="store_true")
    p.add_argument("--serial", help="使用するST-Linkのシリアル番号")
    p.add_argument('--connect-mode', choices=('NORMAL', 'HOTPLUG', 'UR'), default='NORMAL', help='P1にNRSTがないV4ではNORMALを使用')
    a = p.parse_args()
    backup = a.backup or Path(__file__).resolve().parent / "log" / "flash_backup" / datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    from firmware_tools.probe_access import flash_access
    with flash_access(a.serial or ''):
        update(a.programmer, a.app, a.boot, backup, provision=a.provision, reset=not a.no_reset, serial=a.serial, connect_mode=a.connect_mode)

if __name__ == "__main__":
    main()
