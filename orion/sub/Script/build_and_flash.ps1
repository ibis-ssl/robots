# Builds relocated F303 sub artifacts and flashes a bootloader-enabled target.
param(
  [ValidateSet("Debug", "Release")]
  [string]$Configuration = "Debug",

  [string]$MakePath = "",

  [string]$ProgrammerPath = "C:\ST\STM32CubeCLT_1.21.0\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe",

  [string]$ProbeSerial = "",

  [ValidateRange(1, 64)]
  [int]$Jobs = 4,

  [switch]$Rebuild,
  [switch]$NoVerify,
  [switch]$NoReset
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$buildScript = Join-Path $scriptDir "build_application.ps1"
$flashScript = Join-Path $scriptDir "flash.ps1"

$buildArgs = @{
  Configuration = $Configuration
  MakePath = $MakePath
  Jobs = $Jobs
}
if ($Rebuild) {
  $buildArgs.Rebuild = $true
}

& $buildScript @buildArgs
if ($LASTEXITCODE -ne 0) {
  throw "Build step failed"
}

$flashArgs = @{
  Configuration = $Configuration
  ProgrammerPath = $ProgrammerPath
}
$flashArgs.BootloaderInstalled = $true
if (-not [string]::IsNullOrWhiteSpace($ProbeSerial)) { $flashArgs.ProbeSerial = $ProbeSerial }
if ($NoVerify) {
  $flashArgs.NoVerify = $true
}
if ($NoReset) {
  $flashArgs.NoReset = $true
}

& $flashScript @flashArgs
if ($LASTEXITCODE -ne 0) {
  throw "Flash step failed"
}
