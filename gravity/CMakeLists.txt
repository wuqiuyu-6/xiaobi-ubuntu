cmake_minimum_required(VERSION 3.16)
project(gravity_from_firmware C)

# Reuse the firmware's gravity sources verbatim. Nothing is copied or edited.
set(FIRMWARE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../3-20-new-controller-arm"
    CACHE PATH "Path to the CtrBoard firmware repository")

set(GRAVITY_SRC
    "${FIRMWARE_DIR}/User/gravity/gravity_comp.c"
    "${FIRMWARE_DIR}/User/gravity/gravity_math.c"
    "${FIRMWARE_DIR}/User/gravity/gravity_identified.c"
)
set(GRAVITY_INC "${FIRMWARE_DIR}/User/gravity")

foreach(f ${GRAVITY_SRC})
    if(NOT EXISTS "${f}")
        message(FATAL_ERROR "firmware source not found: ${f}\n"
                            "pass -DFIRMWARE_DIR=/path/to/3-20-new-controller-arm")
    endif()
endforeach()

set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

# Shared library for ctypes, built exactly as the firmware is configured.
add_library(gravity SHARED ${GRAVITY_SRC})
target_include_directories(gravity PRIVATE "${GRAVITY_INC}")
target_compile_options(gravity PRIVATE -O2 -fPIC -Wall -Wextra)
target_link_libraries(gravity PRIVATE m)

# Same model with the identified correction disabled: comparable against the
# documented CAD reference values.
add_library(gravity_cad SHARED ${GRAVITY_SRC})
target_include_directories(gravity_cad PRIVATE "${GRAVITY_INC}")
target_compile_options(gravity_cad PRIVATE -O2 -fPIC -DGRAVITY_IDENTIFIED_ENABLE=0)
target_link_libraries(gravity_cad PRIVATE m)

# Tiny CLI: one pose per line on stdin (6 floats), six torques on stdout.
add_executable(gravity-cli main.c)
target_include_directories(gravity-cli PRIVATE "${GRAVITY_INC}")
target_link_libraries(gravity-cli PRIVATE gravity m)
