# Test CAN commands, FIFOs, stop transitions and passive startup with peripheral stubs.
param([string]$Compiler = "C:\Program Files\LLVM\bin\clang.exe")
$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Push-Location $repo
try {
  New-Item -ItemType Directory -Force build | Out-Null
  & $Compiler -std=c11 -Wall -Wextra -Werror -I Core/Inc tests/motor_speed_limit_test.c -o build/motor_speed_limit_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Motor speed test compile failed" }
  & .\build\motor_speed_limit_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Motor speed tests failed" }
  & $Compiler -std=c11 -Wall -Wextra -Werror -I tests/stubs -I Core/Inc tests/can_control_test.c Core/Src/can_protocol.c Core/Src/startup_sequence.c Core/Src/motor_control.c -o build/can_control_test.exe
  if ($LASTEXITCODE -ne 0) { throw "CAN test compile failed" }
  & .\build\can_control_test.exe
  if ($LASTEXITCODE -ne 0) { throw "CAN tests failed" }
} finally {
  Pop-Location
}
