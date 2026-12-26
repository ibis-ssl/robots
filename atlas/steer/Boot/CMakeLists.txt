# 独立ブートは常にサイズ最適化し、アプリ用HALオブジェクトを共有しない。
# 共有ソース・ビルド条件でもブートのバイト列は変わる。通常Flashとの互換性は
# doc/guides/development.md「FW変更時のFlashツール確認」を参照。
set(BOOT_HAL_DIR ${CMAKE_SOURCE_DIR}/Drivers/STM32G4xx_HAL_Driver/Src)
add_executable(G474_Boot boot_main.c update_protocol.c ofw.c
 ${CMAKE_SOURCE_DIR}/startup_stm32g474xx.s
 ${CMAKE_SOURCE_DIR}/Core/Src/system_stm32g4xx.c
 ${CMAKE_SOURCE_DIR}/Core/Dual/dual_settings.c)
foreach(driver hal hal_rcc hal_rcc_ex hal_flash hal_flash_ex hal_pwr hal_pwr_ex hal_cortex hal_fdcan hal_gpio)
 target_sources(G474_Boot PRIVATE ${BOOT_HAL_DIR}/stm32g4xx_${driver}.c)
endforeach()
target_include_directories(G474_Boot PRIVATE . ${CMAKE_SOURCE_DIR}/Core/Inc ${CMAKE_SOURCE_DIR}/Core/Dual
 ${CMAKE_SOURCE_DIR}/Drivers/STM32G4xx_HAL_Driver/Inc
 ${CMAKE_SOURCE_DIR}/Drivers/CMSIS/Device/ST/STM32G4xx/Include
 ${CMAKE_SOURCE_DIR}/Drivers/CMSIS/Include)
target_compile_definitions(G474_Boot PRIVATE USE_HAL_DRIVER STM32G474xx)
target_compile_options(G474_Boot PRIVATE -Os)
target_link_options(G474_Boot PRIVATE -T${CMAKE_CURRENT_SOURCE_DIR}/boot.ld -Wl,-Map=G474_Boot.map)
target_link_libraries(G474_Boot PRIVATE m)
# G474_Boot.bin の名前・出力先は Script/flash.ps1 とそろえる。
add_custom_command(TARGET G474_Boot POST_BUILD
 COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE:G474_Boot> ${CMAKE_CURRENT_BINARY_DIR}/G474_Boot.bin)
