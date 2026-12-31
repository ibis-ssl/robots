param(
  [ValidateSet("Debug", "Release", "DebugOrion07")]
  [string]$Configuration = "Debug",

  [string]$MakePath = "",

  [string]$ToolchainBin = "C:\ST\STM32CubeCLT_1.21.0\GNU-tools-for-STM32\bin",

  [switch]$Rebuild,

  [int]$Generation = 1
)

$ErrorActionPreference = "Stop"
# CubeIDEの版に依存せず、明示されたmakeを優先する。
if (-not $MakePath) {
  $MakePath = (Get-Command make.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
  if (-not $MakePath) {
    $MakePath = Get-ChildItem 'C:/ST/STM32CubeIDE_*/STM32CubeIDE/plugins/com.st.stm32cube.ide.mcu.externaltools.make.win32_*/tools/bin/make.exe' | Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
  }
}

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptDir
$buildDir = Join-Path $repoRoot $Configuration

# 7番・1600 CPI用の成果物を通常版の配布先から分離する。
if ($Configuration -eq "DebugOrion07") {
  $template = Join-Path $repoRoot "Debug"
  foreach ($file in @("makefile", "objects.list", "objects.mk", "sources.mk",
      "Core/Src/subdir.mk", "Core/Startup/subdir.mk", "Drivers/STM32G4xx_HAL_Driver/Src/subdir.mk")) {
    $dest = Join-Path $buildDir $file
    New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
    Copy-Item -LiteralPath (Join-Path $template $file) -Destination $dest
  }
  $rules = Join-Path $buildDir "Core/Src/subdir.mk"
  $src = [IO.File]::ReadAllText($rules)
  if (!$src.Contains(" -DDEBUG -c ")) { throw "Unexpected Debug compiler options" }
  [IO.File]::WriteAllText($rules, $src.Replace(" -DDEBUG -c ", " -DDEBUG -DORION07_CALIBRATED -c "))
  $Rebuild = $true
}

if (-not (Test-Path $MakePath)) {
  throw "make.exe not found: $MakePath"
}

if (-not (Test-Path $buildDir)) {
  throw "Build directory not found: $buildDir"
}

$makeArgs = @()
if ($Rebuild) {
  $makeArgs += "-B"
}
$makeArgs += "-j4"
$makeArgs += "all"

Push-Location $buildDir
try {
  & $MakePath @makeArgs
  if ($LASTEXITCODE -ne 0) {
    throw "Build failed for $Configuration"
  }
} finally {
  Pop-Location
}

$elfPath = Join-Path $buildDir "G474_Orion_main.elf"
$binPath = Join-Path $buildDir "G474_Orion_main.bin"
$objcopy = Join-Path $ToolchainBin "arm-none-eabi-objcopy.exe"
& python (Join-Path $scriptDir "stamp_fw_version.py") $elfPath --objcopy $objcopy --repo $repoRoot --target main_slot_a --log-dir (Join-Path $scriptDir "Logs\Build")
if ($LASTEXITCODE -ne 0) { throw "FW version stamping failed" }
& $objcopy -O binary $elfPath $binPath
if ($LASTEXITCODE -ne 0) { throw "Binary regeneration failed" }
$metadataPath = Join-Path $buildDir "G474_Orion_main_slot_a.metadata.bin"
& python (Join-Path $scriptDir "generate_boot_metadata.py") $binPath $metadataPath --generation $Generation --slot a
if ($LASTEXITCODE -ne 0) { throw "Slot A metadata generation failed" }
Write-Output "Slot A image: $binPath"
Write-Output "Slot A metadata: $metadataPath"

