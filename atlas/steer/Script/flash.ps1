# ST-Link更新を範囲検証・設定バックアップ・起動許可の最終確定付きで実行する。
param(
  [ValidateSet("Debug", "Release")]
  [string]$Configuration = "Debug",
  [string]$ProgrammerPath = "C:\ST\STM32CubeCLT_1.21.0\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe",
  [string]$Serial = "",
  [ValidateSet("NORMAL", "HOTPLUG", "UR")]
  [string]$ConnectionMode = "NORMAL",
  [switch]$List,
  [switch]$ConnectOnly,
  [switch]$NoVerify,
  [switch]$NoReset,
  [switch]$Provision
)
$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath $ProgrammerPath)) { throw "Programmer not found: $ProgrammerPath" }
if ($List) {
  & $ProgrammerPath "-l" "stlink"
  if ($LASTEXITCODE -ne 0) { throw "ST-Link listing failed" }
  exit 0
}
if ($ConnectOnly) {
  $connectionArgs = @("-c", "port=SWD", "mode=$ConnectionMode")
  if ($Serial) { $connectionArgs += "sn=$Serial" }
  & $ProgrammerPath @connectionArgs
  if ($LASTEXITCODE -ne 0) { throw "ST-Link connection failed" }
  exit 0
}
if ($NoVerify) { throw "設定保持と起動許可を保証するため -NoVerify は利用できません" }
# 成果物パスはルートと Boot/CMakeLists.txt の出力設定に対応する。
$app = Join-Path $repoRoot "build\$Configuration\G474_SWCLDvier.bin"
$boot = Join-Path $repoRoot "build\$Configuration\Boot\G474_Boot.bin"
$updateArgs = @((Join-Path $PSScriptRoot "flash_firmware.py"), "--programmer", $ProgrammerPath, "--app", $app, "--boot", $boot)
$updateArgs += @("--connect-mode", $ConnectionMode)
if ($Provision) { $updateArgs += "--provision" }
if ($NoReset) { $updateArgs += "--no-reset" }
if ($Serial) { $updateArgs += @("--serial", $Serial) }
& python @updateArgs
if ($LASTEXITCODE -ne 0) { throw "Firmware update failed; keep Script/log/flash_backup" }
