add_library(cartesian_spissitude STATIC
    src/spissitude_capi.cpp
)
target_include_directories(cartesian_spissitude PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
    ${CMAKE_SOURCE_DIR}/engines/applicate/include
)
target_compile_options(cartesian_spissitude PRIVATE -O3 -Wall -Wextra)
