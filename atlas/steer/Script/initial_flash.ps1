# Build and provision the V4 bootloader and application using the settings-preserving writer.

<#
.SYNOPSIS
Build and perform the first ST-Link firmware installation on a V4 board.
.DESCRIPTION
Always enables Provision. For later application updates, use build_and_flash.ps1 instead.
Verification, settings backup and ST-Link writer priority are inherited from the existing writer.
Blank 128 KiB G474 boards are backed up and configured for contiguous Flash and Flash boot.
Bank conversion is refused when either physical bank contains data.
.EXAMPLE
.\Script\initial_flash.ps1
#>
[CmdletBinding()]
param(
  [ValidateSet("Debug", "Release")]
  [string]$Configuration = "Release",
  [switch]$Rebuild,
  [string]$Serial = "",
  [string]$ProgrammerPath = "C:\ST\STM32CubeCLT_1.21.0\STM32CubeProgrammer\bin\STM32_Programmer_CLI.exe",
  [ValidateSet("NORMAL", "HOTPLUG", "UR")]
  [string]$ConnectionMode = "NORMAL",
  [switch]$NoReset
)

$ErrorActionPreference = "Stop"
$entry = Join-Path $PSScriptRoot "build_and_flash.ps1"
if (-not (Test-Path -LiteralPath $entry)) { throw "build_and_flash.ps1 not found: $entry" }

$forward = @{
  Configuration = $Configuration
  ProgrammerPath = $ProgrammerPath
  ConnectionMode = $ConnectionMode
  Provision = $true
}
if (-not [string]::IsNullOrWhiteSpace($Serial)) { $forward.Serial = $Serial }
if ($Rebuild) { $forward.Rebuild = $true }
if ($NoReset) { $forward.NoReset = $true }

& $entry @forward
if ($LASTEXITCODE -ne 0) { throw "Initial firmware installation failed" }
