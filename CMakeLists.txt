cmake_minimum_required(VERSION 3.22)
project(CartesianPhysics VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(CARTESIAN_ENABLE_CUDA "Enable optional CUDA acceleration kernels" OFF)
option(CARTESIAN_ENABLE_OPENMP "Enable OpenMP multi-threading" ON)
option(CARTESIAN_BUILD_TESTS "Build standalone C++23 engine tests" ON)

if(CARTESIAN_BUILD_TESTS)
    enable_testing()
endif()

add_subdirectory(engines/applicate)
add_subdirectory(engines/spissitude)
add_subdirectory(engines/implicate-rt)

