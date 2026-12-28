set(APPLICATE_WARNINGS -Wall -Wextra -Wpedantic)

add_library(cartesian_applicate STATIC
    src/applicate_capi.cpp
    src/simulation_capi.cpp
    src/surface_capi.cpp
)
target_include_directories(cartesian_applicate PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_compile_options(cartesian_applicate PRIVATE -O3 ${APPLICATE_WARNINGS})
# Compilers may otherwise fuse a * b + c on processors that have such an instruction, and results would depend on them.
target_compile_options(cartesian_applicate PUBLIC -ffp-contract=off)

if(CARTESIAN_BUILD_TESTS)
    # applicate_physics_suite covers the published benchmark settings end to end; the others test one module each.
    foreach(suite
            applicate_physics_suite:test_applicate
            applicate_tape_vm:test_tape_vm
            applicate_symplectic:test_symplectic
            applicate_quantum:test_quantum
            applicate_pde:test_pde
            applicate_mesh:test_mesh
            applicate_surface:test_surface
            applicate_simulation:test_simulation
            applicate_field_system:test_field_system
            applicate_simulation_capi:test_simulation_capi)
        string(REPLACE ":" ";" pair ${suite})
        list(GET pair 0 test_name)
        list(GET pair 1 target)
        add_executable(${target} src/${target}.cpp)
        target_link_libraries(${target} PRIVATE cartesian_applicate)
        target_compile_options(${target} PRIVATE -O3 ${APPLICATE_WARNINGS})
        add_test(NAME ${test_name} COMMAND ${target})
    endforeach()
    find_package(Threads REQUIRED)
    target_link_libraries(test_simulation_capi PRIVATE Threads::Threads)
endif()

function(applicate_benchmark target source)
    add_executable(${target} src/${source})
    target_link_libraries(${target} PRIVATE cartesian_applicate ${ARGN})
    target_compile_options(${target} PRIVATE -O3 ${APPLICATE_WARNINGS})
endfunction()

applicate_benchmark(bench_physics bench_physics.cpp cartesian_spissitude cartesian_implicate_rt)
applicate_benchmark(bench_wave10 bench_wave10.cpp cartesian_spissitude)
applicate_benchmark(bench_wave12 bench_wave12.cpp)
applicate_benchmark(bench_applicate_gates bench_applicate_gates.cpp)
applicate_benchmark(bench_solver_sweep bench_solver_sweep.cpp)
# Former name of bench_solver_sweep, kept for existing command lines. The program uses no PDEBench data.
applicate_benchmark(bench_pdebench_ood bench_solver_sweep.cpp)

if(CARTESIAN_BUILD_TESTS)
    # bench_applicate_gates uses the same code for its output but runs for most of a minute.
    add_test(NAME benchmark_output COMMAND ${CMAKE_COMMAND}
        "-DPROGRAMS=$<TARGET_FILE:bench_physics>,$<TARGET_FILE:bench_wave10>,$<TARGET_FILE:bench_wave12>,$<TARGET_FILE:bench_solver_sweep>,$<TARGET_FILE:bench_wave15_gr>"
        -DDIR=${CMAKE_CURRENT_BINARY_DIR}/test_bench_output
        -P ${CMAKE_CURRENT_SOURCE_DIR}/src/test_bench_output.cmake)
endif()
