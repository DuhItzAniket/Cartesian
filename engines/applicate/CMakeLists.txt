add_library(cartesian_applicate STATIC
    src/applicate_capi.cpp
)
target_include_directories(cartesian_applicate PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_compile_options(cartesian_applicate PRIVATE -O3 -Wall -Wextra)

if(CARTESIAN_BUILD_TESTS)
    add_executable(test_applicate src/test_applicate.cpp)
    target_link_libraries(test_applicate PRIVATE cartesian_applicate)
    target_compile_options(test_applicate PRIVATE -O3 -Wall -Wextra)
    add_test(NAME applicate_physics_suite COMMAND test_applicate)
endif()

add_executable(bench_physics src/bench_physics.cpp)
target_link_libraries(bench_physics PRIVATE cartesian_applicate cartesian_spissitude cartesian_implicate_rt)
target_compile_options(bench_physics PRIVATE -O3 -Wall -Wextra)

add_executable(bench_wave10 src/bench_wave10.cpp)
target_link_libraries(bench_wave10 PRIVATE cartesian_applicate cartesian_spissitude)
target_compile_options(bench_wave10 PRIVATE -O3 -Wall -Wextra)

add_executable(bench_wave12 src/bench_wave12.cpp)
target_link_libraries(bench_wave12 PRIVATE cartesian_applicate)
target_compile_options(bench_wave12 PRIVATE -O3 -Wall -Wextra)

add_executable(bench_pdebench_ood src/bench_pdebench_ood.cpp)
target_link_libraries(bench_pdebench_ood PRIVATE cartesian_applicate)
target_compile_options(bench_pdebench_ood PRIVATE -O3 -Wall -Wextra)




