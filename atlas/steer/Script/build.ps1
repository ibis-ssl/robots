param(
  [ValidateSet("Debug", "Release")]
  [string]$Configuration = "Debug",

  [string]$CMakePath = "cmake",

  [switch]$Rebuild
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$repoRoot = Split-Path -Parent $scriptDir
$buildDir = Join-Path $repoRoot "build\$Configuration"

Push-Location $repoRoot
try {
  if (-not (Test-Path $buildDir)) {
    & $CMakePath "--preset" $Configuration
    if ($LASTEXITCODE -ne 0) {
      throw "CMake configure failed for $Configuration"
    }
  }

  $buildArgs = @("--build", "--preset", $Configuration)
  if ($Rebuild) {
    $buildArgs += "--clean-first"
  }

  & $CMakePath @buildArgs
  if ($LASTEXITCODE -ne 0) {
    throw "Build failed for $Configuration"
  }
} finally {
  Pop-Location
}
