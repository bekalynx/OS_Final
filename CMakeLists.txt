cmake_minimum_required(VERSION 3.15)
project(freertos_sched_sim C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif()

add_library(freertos_config INTERFACE)
target_include_directories(freertos_config INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/include")

set(FREERTOS_HEAP "4" CACHE STRING "" FORCE)
set(FREERTOS_PORT "GCC_POSIX" CACHE STRING "" FORCE)

add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/third_party/FreeRTOS-Kernel" FreeRTOS-Kernel)

add_executable(freertos_sched_sim
    src/main.c
    src/trace_recorder.c
)

target_include_directories(freertos_sched_sim PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/include")
target_link_libraries(freertos_sched_sim PRIVATE freertos_kernel freertos_config m pthread)
target_compile_options(freertos_sched_sim PRIVATE -O2 -Wall -Wextra)
