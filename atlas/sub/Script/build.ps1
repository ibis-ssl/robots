# Standalone build with STM32CubeCLT or Arm GNU Toolchain on PATH.
param([ValidateSet('Debug','Release','Bench','Linker','Motor')]$Configuration='Release')
$ErrorActionPreference='Stop'
Push-Location "$PSScriptRoot/.."
try {
    $out="build/$Configuration"
    New-Item -Force -ItemType Directory $out | Out-Null
    $name="$out/AtlasSubBoard_V1"
    $opt=if($Configuration -eq 'Debug'){'-Og'}else{'-O2'}
    $sources=Get-ChildItem Core/Src/*.c,Core/Startup/*.s,Drivers/STM32G4xx_HAL_Driver/Src/*.c | ForEach-Object {Resolve-Path -Relative $_.FullName}
    $flags=@('-mcpu=cortex-m4','-mthumb','-mfpu=fpv4-sp-d16','-mfloat-abi=hard','-std=gnu11','-Wall','-Wextra','-g3',$opt,
      '-ffunction-sections','-fdata-sections','-DUSE_HAL_DRIVER','-DSTM32G431xx','-ICore/Inc',
      '-IDrivers/CMSIS/Include','-IDrivers/CMSIS/Device/ST/STM32G4xx/Include','-IDrivers/STM32G4xx_HAL_Driver/Inc',
      '--specs=nano.specs','--specs=nosys.specs','-TSTM32G431K6UX_FLASH.ld',"-Wl,--gc-sections,-Map=$name.map")
    if ($Configuration -eq 'Bench') { $flags += '-DATLAS_BENCH=1' }
    if ($Configuration -eq 'Linker') { $flags += '-DATLAS_LINKER=1' }
    if ($Configuration -eq 'Motor') { $flags += '-DATLAS_MOTOR=1' }
    arm-none-eabi-gcc @flags @sources -o "$name.elf"
    if($LASTEXITCODE){throw 'compile/link failed'}
    foreach($type in 'binary','ihex'){
        $ext=if($type -eq 'binary'){'bin'}else{'hex'}
        arm-none-eabi-objcopy -O $type "$name.elf" "$name.$ext"
        if($LASTEXITCODE){throw 'objcopy failed'}
    }
    arm-none-eabi-size "$name.elf"
} finally {Pop-Location}

