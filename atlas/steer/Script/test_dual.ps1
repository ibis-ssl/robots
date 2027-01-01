# Validate the V4 controller/settings, image/update engine and host tools without hardware.
param([string]$Compiler = "C:\Program Files\LLVM\bin\clang.exe")
$ErrorActionPreference = "Stop"
Push-Location (Split-Path -Parent $PSScriptRoot)
$previousDebugLogDir = $env:DUAL_DEBUG_LOG_DIR
if (-not $env:DUAL_DEBUG_LOG_DIR) { $env:DUAL_DEBUG_LOG_DIR = Join-Path $PWD 'build/test-logs' }
try {
  New-Item -ItemType Directory -Force build | Out-Null
  & python Script/check_docs.py
  if ($LASTEXITCODE -ne 0) { throw "Documentation checks failed" }
  & $Compiler -std=c11 -O2 -Wall -Wextra -Werror -I Core/Dual tests/dual_spi_wait_test.c -o build/dual_spi_wait_test.exe
  if ($LASTEXITCODE -ne 0) { throw "SPI wait compile failed" }
  & ./build/dual_spi_wait_test.exe
  if ($LASTEXITCODE -ne 0) { throw "SPI wait tests failed" }
  & $Compiler -std=c11 -O2 -Wall -Wextra -Werror -I Core/Dual tests/dual_current_average_test.c Core/Dual/dual_current_average.c -o build/dual_current_average_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Current average compile failed" }
  & ./build/dual_current_average_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Current average tests failed" }
  & $Compiler -std=c11 -O2 -Wall -Wextra -Werror -I tests/uart -I Core/Dual -I Core/Inc tests/dual_uart_test.c Core/Dual/dual_observer.c -o build/dual_uart_test.exe
  if ($LASTEXITCODE -ne 0) { throw "UART compile failed" }
  & ./build/dual_uart_test.exe
  if ($LASTEXITCODE -ne 0) { throw "UART tests failed" }
  foreach ($noMotor in @(0, 1)) {
    & $Compiler -std=c11 -Wall -Wextra -Werror -DDUAL_CAN_HOST_TEST "-DDUAL_NO_MOTOR_TEST=$noMotor" -I tests -I Core/Dual tests/dual_can_io_test.c Core/Dual/dual_can_io.c -o "build/dual_can_$noMotor.exe"
    if ($LASTEXITCODE -ne 0) { throw "CAN boundary compile failed" }
    & "./build/dual_can_$noMotor.exe"
    if ($LASTEXITCODE -ne 0) { throw "CAN boundary tests failed" }
    & $Compiler -std=c11 -Wall -Wextra -Werror -DDUAL_OUTPUT_HOST_TEST "-DDUAL_NO_MOTOR_TEST=$noMotor" -I tests -I Core/Dual -I Core/Inc tests/dual_diagnostics_test.c Core/Dual/dual_output.c Core/Src/calibration_motion.c -o "build/dual_diagnostics_$noMotor.exe"
    if ($LASTEXITCODE -ne 0) { throw "Diagnostic compile failed" }
    & "./build/dual_diagnostics_$noMotor.exe"
    if ($LASTEXITCODE -ne 0) { throw "Diagnostic tests failed" }
  }
  & $Compiler -std=c11 -Wall -Wextra -Werror -DDUAL_HOST_TEST -I Core/Dual -I Core/Inc tests/dual_control_test.c Core/Dual/dual_debug_control.c Core/Dual/dual_control.c Core/Dual/dual_settings.c Core/Src/calibration_motion.c -o build/dual_control_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Dual compile failed" }
  & ./build/dual_control_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Dual tests failed" }
  & $Compiler -std=c11 -O2 -Wall -Wextra -Werror -DDUAL_HOST_TEST -I Core/Dual -I Core/Inc tests/dual_atlas_test.c Core/Dual/dual_atlas.c Core/Dual/dual_debug_control.c Core/Dual/dual_control.c Core/Dual/dual_settings.c Core/Src/calibration_motion.c -o build/dual_atlas_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Atlas compile failed" }
  & ./build/dual_atlas_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Atlas tests failed" }
  & $Compiler -std=c11 -O2 -Wall -Wextra -Werror -I Core/Dual -I Core/Inc -c Core/Dual/dual_control.c -o build/dual_control_homing.obj
  if ($LASTEXITCODE -ne 0) { throw "Atlas homing fault path compile failed" }
  & $Compiler -std=c11 -O2 -Wall -Wextra -Werror -DDUAL_HOST_TEST -I Core/Dual -I Core/Inc tests/dual_homing_test.c Core/Dual/dual_observer.c Core/Dual/dual_atlas.c Core/Dual/dual_debug_control.c build/dual_control_homing.obj Core/Dual/dual_settings.c Core/Src/calibration_motion.c -o build/dual_homing_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Atlas homing compile failed" }
  & ./build/dual_homing_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Atlas homing tests failed" }
  & $Compiler -std=c11 -O2 -Wall -Wextra -Werror -D_CRT_SECURE_NO_WARNINGS -DDUAL_HOST_TEST -DDUAL_SERVICE_HOST_TEST -I tests -I Core/Dual -I Core/Inc tests/dual_service_test.c Core/Dual/dual_observer.c Core/Dual/dual_service.c Core/Dual/dual_debug_control.c Core/Dual/dual_control.c Core/Dual/dual_settings.c Core/Src/calibration_motion.c -o build/dual_service_test.exe
  if ($LASTEXITCODE -ne 0) { throw "RTT read-only compile failed" }
  & ./build/dual_service_test.exe
  if ($LASTEXITCODE -ne 0) { throw "RTT read-only tests failed" }
  & $Compiler -std=c11 -Wall -Wextra -Werror -DDUAL_HOST_TEST -I Core/Dual -I Core/Inc tests/dual_trial_test.c Core/Dual/dual_debug_control.c Core/Dual/dual_control.c Core/Dual/dual_settings.c Core/Src/calibration_motion.c -o build/dual_trial_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Trial compile failed" }
  & ./build/dual_trial_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Trial tests failed" }
  & $Compiler -std=c11 -Wall -Wextra -Werror -DDUAL_HOST_TEST -I Core/Dual -I Core/Inc tests/dual_gui_test.c Core/Dual/dual_debug_control.c Core/Dual/dual_control.c Core/Dual/dual_settings.c Core/Src/calibration_motion.c -o build/dual_gui_test.exe
  if ($LASTEXITCODE -ne 0) { throw "GUI RPC compile failed" }
  & ./build/dual_gui_test.exe
  if ($LASTEXITCODE -ne 0) { throw "GUI RPC tests failed" }
  & $Compiler -std=c11 -Wall -Wextra -Werror -I Boot tests/update_protocol_test.c Boot/update_protocol.c Boot/ofw.c -o build/update_protocol_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Update compile failed" }
  & ./build/update_protocol_test.exe
  if ($LASTEXITCODE -ne 0) { throw "Update tests failed" }
  python -m unittest discover -s tests -p 'test_*.py'
  if ($LASTEXITCODE -ne 0) { throw "Python tests failed" }
} finally {
  $env:DUAL_DEBUG_LOG_DIR = $previousDebugLogDir
  Pop-Location
}
