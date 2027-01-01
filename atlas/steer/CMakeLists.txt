cmake_minimum_required(VERSION 3.22)

#
# This file is generated only once,
# and is not re-generated if converter is called multiple times.
#
# User is free to modify the file as much as necessary
#

# Setup compiler settings
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS ON)


# Define the build type
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE "Debug")
endif()

# Set the project name
set(CMAKE_PROJECT_NAME G474_SWCLDvier)

# Enable compile command to ease indexing with e.g. clangd
set(CMAKE_EXPORT_COMPILE_COMMANDS TRUE)

# Core project settings
project(${CMAKE_PROJECT_NAME})
set(DUAL_SEEK_WIDTH_DEG "0" CACHE STRING "Experimental Atlas velocity homing: mechanism stroke in degrees, 0 keeps standard homing")
option(DUAL_SEEK_FIXED_1500 "Experimental Atlas homing with fixed 1.5 A drive limit" OFF)
set(DUAL_SEEK_FIXED_MA "0" CACHE STRING "Atlas homing current in mA: 0 (staged), 1500 or 1800")
set(DUAL_SEEK_TRIP_MA "1000" CACHE STRING "Experimental homing ADC cutoff in mA (1000 or 1800)")
if(DUAL_SEEK_FIXED_1500)
    if(NOT DUAL_SEEK_FIXED_MA STREQUAL "0")
        message(FATAL_ERROR "Use only one fixed homing current option")
    endif()
    set(DUAL_SEEK_FIXED_MA "1500")
endif()
if(NOT DUAL_SEEK_FIXED_MA MATCHES "^(0|1500|1800)$")
    message(FATAL_ERROR "Invalid fixed homing current")
endif()
if(NOT DUAL_SEEK_FIXED_MA STREQUAL "0" AND DUAL_SEEK_WIDTH_DEG STREQUAL "0")
    message(FATAL_ERROR "Fixed current requires experimental Atlas homing")
endif()
if(NOT DUAL_SEEK_TRIP_MA STREQUAL "1000" AND
   NOT (DUAL_SEEK_TRIP_MA STREQUAL "1800" AND DUAL_SEEK_FIXED_MA STREQUAL "1500"))
    message(FATAL_ERROR "The 1800 mA ADC cutoff requires a fixed 1500 mA homing command. Otherwise use 1000 mA.")
endif()
if(NOT DUAL_SEEK_WIDTH_DEG MATCHES "^(0|[1-9][0-9][0-9][0-9]?)$")
    message(FATAL_ERROR "Invalid homing width")
endif()
if(NOT DUAL_SEEK_WIDTH_DEG STREQUAL "0")
    message(WARNING "Experimental Atlas homing enabled for ${DUAL_SEEK_WIDTH_DEG} degrees, fixed=${DUAL_SEEK_FIXED_MA} mA, ADC cutoff=${DUAL_SEEK_TRIP_MA} mA")
endif()
option(DUAL_NO_MOTOR_TEST "Passive CAN/UART/LED bring-up with hard motor inhibit" OFF)
message(STATUS "V4 no-motor diagnostics: ${DUAL_NO_MOTOR_TEST}")
message("Build type: " ${CMAKE_BUILD_TYPE})

# Enable CMake support for ASM and C languages
enable_language(C ASM)

# Create an executable object type
add_executable(${CMAKE_PROJECT_NAME})

# Add STM32CubeMX generated sources
add_subdirectory(cmake/stm32cubemx)

# Link directories setup
target_link_directories(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user defined library search paths
)

# V4 application owns the fixed hardware map; legacy single-axis sources are excluded.
target_sources(${CMAKE_PROJECT_NAME} PRIVATE
    Boot/ofw.c Core/Dual/dual_main.c Core/Dual/dual_board.c Core/Dual/dual_control.c
    Core/Dual/dual_settings.c Core/Dual/dual_service.c Core/Dual/dual_debug_control.c
    Core/Dual/dual_output.c Core/Dual/dual_can_io.c Core/Dual/dual_diagnostics.c
    Core/Dual/dual_current_average.c
    Core/Dual/dual_atlas.c Core/Dual/dual_observer.c Core/Dual/dual_seek.c
    Core/Src/calibration_motion.c Core/Src/rtt_transport.c
    Drivers/STM32G4xx_HAL_Driver/Src/stm32g4xx_hal_dac.c
    Drivers/STM32G4xx_HAL_Driver/Src/stm32g4xx_hal_dac_ex.c
)
target_include_directories(${CMAKE_PROJECT_NAME} PRIVATE Core/Dual)

# Add include paths
target_include_directories(${CMAKE_PROJECT_NAME} PRIVATE
    # Add user defined include paths
)

# VERSION変更時も再リンクする。
set_property(TARGET ${CMAKE_PROJECT_NAME} APPEND PROPERTY LINK_DEPENDS
    "${CMAKE_SOURCE_DIR}/VERSION" "${CMAKE_SOURCE_DIR}/cmake/fw_stamp.cmake"
    "${CMAKE_SOURCE_DIR}/../../cm4/firmware/fw_identity.py")
add_custom_command(TARGET ${CMAKE_PROJECT_NAME} PRE_LINK
    COMMAND ${CMAKE_COMMAND} -DOUT=${CMAKE_CURRENT_BINARY_DIR}/fw_stamp.rsp -P ${CMAKE_SOURCE_DIR}/cmake/fw_stamp.cmake
    BYPRODUCTS ${CMAKE_CURRENT_BINARY_DIR}/fw_stamp.rsp)
target_link_options(${CMAKE_PROJECT_NAME} PRIVATE "@${CMAKE_CURRENT_BINARY_DIR}/fw_stamp.rsp")
target_compile_definitions(${CMAKE_PROJECT_NAME} PRIVATE OFW_VERSION_ONLY)
# Add project symbols (macros)
target_compile_definitions(${CMAKE_PROJECT_NAME} PRIVATE
    DUAL_SEEK_WIDTH_DEG=${DUAL_SEEK_WIDTH_DEG}
    DUAL_SEEK_FIXED_MA=${DUAL_SEEK_FIXED_MA}
    DUAL_SEEK_TRIP_MA=${DUAL_SEEK_TRIP_MA}
    DUAL_NO_MOTOR_TEST=$<BOOL:${DUAL_NO_MOTOR_TEST}>
)

# Remove wrong libob.a library dependency when using cpp files
list(REMOVE_ITEM CMAKE_C_IMPLICIT_LINK_LIBRARIES ob)

# Add linked libraries
target_link_libraries(${CMAKE_PROJECT_NAME}
    stm32cubemx

    # Add user defined libraries
)

# アプリとブートは別のFlash領域へリンクする。
target_link_options(${CMAKE_PROJECT_NAME} PRIVATE -T${CMAKE_SOURCE_DIR}/STM32G474XX_FLASH.ld)
target_compile_definitions(STM32_Drivers PRIVATE USER_VECT_TAB_ADDRESS VECT_TAB_OFFSET=0x4000U)

target_include_directories(${CMAKE_PROJECT_NAME} PRIVATE ${CMAKE_SOURCE_DIR}/Boot)
add_subdirectory(Boot)
# アプリのELF/BIN名・配置は Script/flash.ps1 とそろえる。
add_custom_command(TARGET ${CMAKE_PROJECT_NAME} POST_BUILD
 COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE:${CMAKE_PROJECT_NAME}> ${CMAKE_CURRENT_BINARY_DIR}/G474_SWCLDvier.bin)

# Keep periodic hardware/control code optimized in both configurations.
set_source_files_properties(Core/Dual/dual_control.c Core/Dual/dual_board.c Core/Dual/dual_output.c Core/Dual/dual_debug_control.c PROPERTIES COMPILE_OPTIONS "-O2;-Wextra;-Werror")

set_source_files_properties(Core/Dual/dual_main.c Core/Dual/dual_settings.c Core/Dual/dual_service.c Core/Dual/dual_debug_control.c Core/Dual/dual_diagnostics.c PROPERTIES COMPILE_OPTIONS "-Wextra;-Werror")
set_source_files_properties(Core/Dual/dual_current_average.c PROPERTIES COMPILE_OPTIONS "-O2;-Wextra;-Werror")
set_source_files_properties(Core/Dual/dual_atlas.c Core/Dual/dual_observer.c Core/Dual/dual_seek.c PROPERTIES COMPILE_OPTIONS "-O2;-Wextra;-Werror")
