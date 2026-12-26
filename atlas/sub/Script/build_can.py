# Build both Atlas G431 images, the SWD factory binary and the CAN package.
import argparse, json, struct, time, subprocess as sp
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parents[1] / "cm4/firmware"))
import fw_identity
from can_update import crc32c, validate

stamp = fw_identity.build_id(root)
parser = argparse.ArgumentParser()
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--ir-step", action="store_true", help="IR発光停止による応答試験（静止専用）")
mode.add_argument("--ir-trace", action="store_true", help="ボールセンサー生値をUARTへ出力する診断版")
mode.add_argument("--ir-recovery", action="store_true", help="消灯後の受光回路の回復波形を記録する診断版")
mode.add_argument("--ir-dark", action="store_true", help="静止試験専用。両IRを消灯してADC波形を取得")
parser.add_argument("--dark-rate", type=int, choices=(50000, 62500), default=None,
                    help="消灯試験の1チャネルあたりのサンプル数/秒（既定50000）")
args = parser.parse_args()
if args.dark_rate and not args.ir_dark:
    parser.error("--dark-rate requires --ir-dark")
variant = "ir-recovery" if args.ir_recovery else "ir-trace" if args.ir_trace else "can"
if args.ir_step:
    variant = "ir-step"
if args.ir_dark:
    variant = "ir-dark"
dest = root / "build" / variant / str(time.time_ns())
dest.mkdir(parents=True)
print(dest, flush=True)
hal = root / "Drivers/STM32G4xx_HAL_Driver"
cmsis = root / "Drivers/CMSIS"
common = [
    "arm-none-eabi-gcc",
    "-mcpu=cortex-m4",
    "-mthumb",
    "-mfpu=fpv4-sp-d16",
    "-mfloat-abi=hard",
    "-std=gnu11",
    "-Wall",
    "-Wextra",
    "-ffunction-sections",
    "-fdata-sections",
    "-DUSE_HAL_DRIVER",
    "-DSTM32G431xx",
    "--specs=nano.specs",
    "--specs=nosys.specs",
]
common += [
    "-I" + str(p)
    for p in [
        root / "Core/Inc",
        cmsis / "Include",
        cmsis / "Device/ST/STM32G4xx/Include",
        hal / "Inc",
        root / "Bootloader/Inc",
    ]
]


def link(name, opt, files, script, extra=None):
    args = (
        common
        + opt.split()
        + (extra or [])
        + [str(x) for x in files]
        + [
            "-T"
            + str(
                root
                / ("Bootloader/boot.ld" if script == "boot" else "STM32G431K6UX_APP.ld")
            ),
            "-Wl,--gc-sections,-Map=" + name + ".map",
            "-o",
            name + ".elf",
        ]
    )
    sp.run(args, cwd=dest, check=True)
    sp.run(
        [
            "arm-none-eabi-objcopy",
            "-O",
            "binary",
            "--gap-fill",
            "0xff",
            name + ".elf",
            name + ".bin",
        ],
        cwd=dest,
        check=True,
    )
    data = (dest / (name + ".bin")).read_bytes()
    base, limit = (0x08000000, 8192) if script == "boot" else (0x08002000, 22528)
    msp, pc = struct.unpack_from("<II", data)
    aligned = (len(data) + 7) & ~7
    if (
        msp != 0x20008000
        or not pc & 1
        or not base <= pc < base + len(data)
        or aligned > limit
    ):
        raise ValueError(f"Invalid {name} vector or image size")
    print(name, len(data), aligned, limit - aligned, flush=True)
    return dict(
        flags=opt,
        bytes=len(data),
        aligned=aligned,
        free=limit - aligned,
        base=hex(base),
        reset=hex(pc),
    )


base = [
    *list((root / "Core/Startup").glob("*.s")),
    root / "Core/Src/system_stm32g4xx.c",
]
bs = (
    base
    + sorted((root / "Bootloader/Src").glob("*.c"))
    + [
        hal / "Src" / ("stm32g4xx_hal" + n + ".c")
        for n in ("", "_cortex", "_rcc", "_gpio", "_fdcan", "_flash", "_flash_ex")
    ]
)
ap = (
    base
    + [root / "Core/Src/board.c", root / "Core/Src/main.c", root / "Core/Src/atlas.c", root / "Core/Src/esc_service.c"]
    + sorted((hal / "Src").glob("*.c"))
)

report = dict(
    boot=link("boot", "-Os", bs, "boot"),
    app=link(
        "app",
        "-Os",
        ap,
        "app",
        [
            "-DATLAS_RESIDENT",
            *(["-DATLAS_IR_TRACE"] if args.ir_trace or args.ir_recovery else []),
            *(["-DATLAS_IR_RECOVERY"] if args.ir_recovery else []),
            *(["-DATLAS_IR_STEP"] if args.ir_step else []),
            *(["-DATLAS_IR_DARK"] if args.ir_dark else []),
            *(["-DDARK_RATE=%dU" % (args.dark_rate or 50000)] if args.ir_dark else []),
            "-DATLAS_BUILD_ID=%dU" % stamp,
            "-DUSER_VECT_TAB_ADDRESS",
            "-DVECT_TAB_OFFSET=0x2000U",
        ],
    ),
)
boot = (dest / "boot.bin").read_bytes()
app = (dest / "app.bin").read_bytes()
crc = crc32c(app)
pkg = app + struct.pack("<I", crc)
if validate(pkg) != (app, stamp, crc) or len(boot) > 8192:
    raise ValueError("Image verification failed")
record = struct.pack("<IHH6I", 0x3157464F, 1, 36, 1, 4, 0, 0x08002000, len(app), crc)
record += struct.pack("<I", crc32c(record))
factory = (
    boot.ljust(8192, b"\xff") + app.ljust(22528, b"\xff") + record.ljust(2048, b"\xff")
)
(dest / "factory.bin").write_bytes(factory)
(dest / "AtlasSubBoard.asb").write_bytes(pkg)
(dest / "manifest.json").write_text(
    json.dumps(dict(report, build=stamp, crc32c=hex(crc)), indent=2)
)
print("Build", stamp, "CRC32C", hex(crc))
