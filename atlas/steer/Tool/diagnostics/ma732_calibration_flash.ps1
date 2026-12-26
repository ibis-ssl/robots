<#
.SYNOPSIS
Reads, backs up, or restores the dedicated MA732 calibration Flash page via ST-Link.
#>
param(
  [ValidateSet("Read", "Write")]
  [string]$Action = "Read",

  [string]$CalibrationPath = "",

  [string]$ProgrammerPath = "C:\ST\STM32CubeCLT_1.21.0\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe"
)

$ErrorActionPreference = "Stop"
$calibrationAddress = "0x0801F800"
$calibrationPageSize = 2048
$calibrationMagic = 0x4D413733
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent (Split-Path -Parent $scriptDir)

if ([string]::IsNullOrWhiteSpace($CalibrationPath)) {
  $CalibrationPath = Join-Path $repoRoot "Tool/log/calibration/ma732_calibration_flash.bin"
}
if (-not (Test-Path $ProgrammerPath)) {
  throw "STM32_Programmer_CLI.exe not found: $ProgrammerPath"
}

if ($Action -eq "Read") {
  $parent = Split-Path -Parent $CalibrationPath
  New-Item -ItemType Directory -Force -Path $parent | Out-Null
  & $ProgrammerPath "-c" "port=SWD mode=UR" "-u" $calibrationAddress $calibrationPageSize $CalibrationPath
  if ($LASTEXITCODE -ne 0) {
    throw "MA732 calibration Flash read failed"
  }
  & $ProgrammerPath "-c" "port=SWD mode=UR" "-g" "0x08000000" | Out-Null
  if ($LASTEXITCODE -ne 0) {
    throw "Application restart after calibration read failed"
  }
  Write-Host "Saved MA732 calibration page: $CalibrationPath"
  exit 0
}

if (-not (Test-Path $CalibrationPath)) {
  throw "Calibration image not found: $CalibrationPath"
}
$bytes = [System.IO.File]::ReadAllBytes($CalibrationPath)
if ($bytes.Length -ne $calibrationPageSize) {
  throw "Calibration image must be exactly $calibrationPageSize bytes"
}
if ([BitConverter]::ToUInt32($bytes, 0) -ne $calibrationMagic) {
  throw "Calibration image magic is invalid"
}

& $ProgrammerPath "-c" "port=SWD mode=UR" "-w" $CalibrationPath $calibrationAddress "-v"
if ($LASTEXITCODE -ne 0) {
  throw "MA732 calibration Flash write failed"
}
& $ProgrammerPath "-c" "port=SWD mode=UR" "-g" "0x08000000" | Out-Null
if ($LASTEXITCODE -ne 0) {
  throw "Application restart after calibration write failed"
}
Write-Host "Restored MA732 calibration page: $CalibrationPath"
