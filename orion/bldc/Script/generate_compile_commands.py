"""Makefileのdry-runからアプリとブートローダーのコード解析用DBを生成する。"""

import argparse
import json
from pathlib import Path
import shlex
import shutil
import subprocess


def collect_commands(make: Path, compiler: Path, directory: Path) -> list[dict]:
    # -Bで全ソースを列挙し、-nでコンパイルやリンクを実行せずに取得する。
    result = subprocess.run(
        [str(make), "--no-print-directory", "-B", "-n", "all"],
        cwd=directory, capture_output=True, text=True, check=True,
    )
    entries = []
    for line in result.stdout.splitlines():
        if not line.startswith("arm-none-eabi-gcc "):
            continue
        # CubeIDEが出力するコマンドは相対パスに / を使用する。
        arguments = shlex.split(line)
        if "-c" not in arguments:
            continue
        sources = [arg for arg in arguments[1:] if arg.endswith(".c")]
        if len(sources) != 1:
            continue  # アセンブラのコンパイルはC/C++解析の対象外。
        source = (directory / sources[0]).resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        arguments[0] = compiler.as_posix()
        entries.append({
            "directory": directory.as_posix(),
            "arguments": arguments,
            "file": source.as_posix(),
        })
    if not entries:
        raise RuntimeError(f"C compile commands not found: {directory}")
    return entries


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configuration", choices=("Debug", "Release"), default="Debug")
    parser.add_argument("--make", type=Path, default=Path(
        "C:/ST/STM32CubeIDE_1.17.0/STM32CubeIDE/plugins/"
        "com.st.stm32cube.ide.mcu.externaltools.make.win32_2.2.0.202409170845/tools/bin/make.exe"
    ))
    parser.add_argument("--compiler", type=Path, default=Path(
        shutil.which("arm-none-eabi-gcc") or
        "C:/ST/STM32CubeCLT_1.21.0/GNU-tools-for-STM32/bin/arm-none-eabi-gcc.exe"
    ))
    args = parser.parse_args()
    make = args.make.resolve(strict=True)
    compiler = args.compiler.resolve(strict=True)
    entries = collect_commands(make, compiler, root / args.configuration)
    entries += collect_commands(make, compiler, root / "Bootloader")
    entries.sort(key=lambda entry: entry["file"])
    output = root / "compile_commands.json"
    # 全取得が成功した後だけDBを置換し、失敗時は既存DBを保持する。
    temporary = output.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(output)
    print(f"Generated {len(entries)} C entries ({args.configuration} + Bootloader): {output}")


if __name__ == "__main__":
    main()
