# Host-side tests. Pass a native compiler or use Zig's C frontend.
param([string]$Compiler='zig')
$ErrorActionPreference='Stop'
Push-Location "$PSScriptRoot/.."
try {
    New-Item -ItemType Directory -Force build | Out-Null
    $cc=@()
    if($Compiler -match 'zig(\.exe)?$'){$cc=@('cc')}
    if($Compiler -match 'python(\.exe)?$'){$cc=@('-m','ziglang','cc')}
    & $Compiler @cc -std=c11 -Wall -Wextra -Werror -ICore/Inc Core/Src/atlas.c tests/test_atlas.c -o build/test_atlas.exe
    if($LASTEXITCODE){throw 'test compile failed'}
    & ./build/test_atlas.exe
    if($LASTEXITCODE){throw 'test failed'}
} finally {Pop-Location}

