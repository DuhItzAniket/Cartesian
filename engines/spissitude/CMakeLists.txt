add_library(cartesian_spissitude STATIC
    src/spissitude_capi.cpp
)
target_include_directories(cartesian_spissitude PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
    ${CMAKE_SOURCE_DIR}/engines/applicate/include
)
target_compile_options(cartesian_spissitude PRIVATE -O3 -Wall -Wextra)

if(CARTESIAN_BUILD_TESTS)
    add_executable(test_spissitude src/test_spissitude.cpp)
    target_link_libraries(test_spissitude PRIVATE cartesian_spissitude)
    target_compile_options(test_spissitude PRIVATE -O3 -Wall -Wextra)
    add_test(NAME spissitude_relativity_suite COMMAND test_spissitude)
endif()

add_executable(bench_wave15_gr src/bench_wave15_gr.cpp)
target_link_libraries(bench_wave15_gr PRIVATE cartesian_spissitude)
target_compile_options(bench_wave15_gr PRIVATE -O3 -Wall -Wextra)


