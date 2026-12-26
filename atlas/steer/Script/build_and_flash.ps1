# Build the selected firmware and forward ST-Link selection to the priority-aware writer.
param(
  [ValidateSet("Debug", "Release")]
  [string]$Configuration = "Debug",

  [switch]$Rebuild,

  [switch]$NoVerify,
  [switch]$NoReset,
  [string]$Serial = "",
  [string]$ProgrammerPath = "C:\ST\STM32CubeCLT_1.21.0\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe",
  [ValidateSet("NORMAL", "HOTPLUG", "UR")]
  [string]$ConnectionMode = "NORMAL",
  [switch]$Provision
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$buildScript = Join-Path $scriptDir "build.ps1"
$flashScript = Join-Path $scriptDir "flash.ps1"

if (-not (Test-Path $buildScript)) {
  throw "build.ps1 not found: $buildScript"
}

if (-not (Test-Path $flashScript)) {
  throw "flash.ps1 not found: $flashScript"
}

$buildArgs = @{
  Configuration = $Configuration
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
  Serial = $Serial
  ProgrammerPath = $ProgrammerPath
  ConnectionMode = $ConnectionMode
}
if ($Provision) { $flashArgs.Provision = $true }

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
