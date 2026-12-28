add_library(cartesian_spissitude STATIC
    src/spissitude_capi.cpp
)
target_include_directories(cartesian_spissitude PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
    ${CMAKE_SOURCE_DIR}/engines/applicate/include
)
set(SPISSITUDE_WARNINGS -O3 -Wall -Wextra -Wpedantic)
target_compile_options(cartesian_spissitude PRIVATE ${SPISSITUDE_WARNINGS})

if(CARTESIAN_BUILD_TESTS)
    foreach(suite test_spissitude test_spissitude_geometry test_spissitude_gr test_spissitude_long_orbits
            test_spissitude_polytope_nd)
        add_executable(${suite} src/${suite}.cpp)
        target_link_libraries(${suite} PRIVATE cartesian_spissitude)
        target_compile_options(${suite} PRIVATE ${SPISSITUDE_WARNINGS})
    endforeach()
    add_test(NAME spissitude_relativity_suite COMMAND test_spissitude)
    add_test(NAME spissitude_geometry_suite COMMAND test_spissitude_geometry)
    add_test(NAME spissitude_spacetime_suite COMMAND test_spissitude_gr)
    add_test(NAME spissitude_long_orbit_suite COMMAND test_spissitude_long_orbits)
    add_test(NAME spissitude_polytope_nd_suite COMMAND test_spissitude_polytope_nd)
endif()

add_executable(bench_wave15_gr src/bench_wave15_gr.cpp)
target_link_libraries(bench_wave15_gr PRIVATE cartesian_spissitude)
target_compile_options(bench_wave15_gr PRIVATE ${SPISSITUDE_WARNINGS})
