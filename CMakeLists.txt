cmake_minimum_required(VERSION 3.22)
project(CartesianPhysics VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

option(CARTESIAN_BUILD_TESTS "Build standalone C++23 engine tests" ON)
option(CARTESIAN_WERROR "Treat compiler warnings as errors" OFF)
set(CARTESIAN_SANITIZE "" CACHE STRING
    "Comma-separated sanitizers for every target, for example 'address,undefined' or 'thread'")

add_compile_options(-Wall -Wextra -Wpedantic)
if(CARTESIAN_WERROR)
    add_compile_options(-Werror)
endif()
if(CARTESIAN_SANITIZE)
    add_compile_options(-fsanitize=${CARTESIAN_SANITIZE} -fno-sanitize-recover=all -fno-omit-frame-pointer -g)
    add_link_options(-fsanitize=${CARTESIAN_SANITIZE})
endif()

if(CARTESIAN_BUILD_TESTS)
    enable_testing()
endif()

add_subdirectory(engines/applicate)
add_subdirectory(engines/spissitude)
add_subdirectory(engines/implicate-rt)
add_subdirectory(engines/implicate-laws)
add_subdirectory(studio/native)
