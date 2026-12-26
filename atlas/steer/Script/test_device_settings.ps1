# 個体設定のホスト検証。実機Flashにはアクセスしない。
param([string]$Compiler = "C:\Program Files\LLVM\bin\clang.exe")
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
  New-Item -ItemType Directory -Force build | Out-Null
  & $Compiler -std=c11 -Wall -Wextra -Werror -DDEVICE_SETTINGS_HOST_TEST -I Core/Inc tests/device_settings_test.c Core/Src/device_settings.c -o build/device_settings_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Settings test compile failed" }
  & .\build\device_settings_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Settings tests failed" }
  & $Compiler -std=c11 -Wall -Wextra -Werror -DDEVICE_SETTINGS_HOST_TEST -I tests/maintenance_stubs -I Core/Inc tests/maintenance_test.c Core/Src/maintenance.c Core/Src/calibration_motion.c -o build/maintenance_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Maintenance test compile failed" }
  & .\build\maintenance_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Maintenance tests failed" }
  & $Compiler -std=c11 -Wall -Wextra -Werror -I Core/Inc tests/calibration_motion_test.c Core/Src/calibration_motion.c -o build/calibration_motion_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Calibration motion compile failed" }
  & .\build\calibration_motion_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Calibration motion tests failed" }
  & $Compiler -std=c11 -Wall -Wextra -Werror -I tests/maintenance_stubs -I Core/Inc tests/rtt_transport_test.c -o build/rtt_transport_test.exe
  if ($LASTEXITCODE -ne 0) { throw "RTT transport test compile failed" }
  & .\build\rtt_transport_test.exe
  if ($LASTEXITCODE -ne 0) { throw "RTT transport tests failed" }
} finally { Pop-Location }
