# HAL非依存更新エンジンとPython更新ツールの検証を実行する。
param([string]$Compiler = "C:\Program Files\LLVM\bin\clang.exe")
$ErrorActionPreference = "Stop"
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
  & $Compiler -std=c11 -Wall -Wextra -Werror -I Boot tests/update_protocol_test.c Boot/update_protocol.c Boot/ofw.c -o build/update_protocol_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Update test compile failed" }
  & .\build\update_protocol_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Update protocol tests failed" }
  & python -m unittest discover -s tests -p test_fw_update.py
  if ($LASTEXITCODE -ne 0) { throw "Update Python tests failed" }
} finally { Pop-Location }
