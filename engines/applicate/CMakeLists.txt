set(APPLICATE_WARNINGS -Wall -Wextra -Wpedantic)

add_library(cartesian_applicate STATIC
    src/applicate_capi.cpp
)
target_include_directories(cartesian_applicate PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_compile_options(cartesian_applicate PRIVATE -O3 ${APPLICATE_WARNINGS})

if(CARTESIAN_BUILD_TESTS)
    # applicate_physics_suite covers the published benchmark settings end to end; the others test one module each.
    foreach(suite
            applicate_physics_suite:test_applicate
            applicate_tape_vm:test_tape_vm
            applicate_symplectic:test_symplectic
            applicate_quantum:test_quantum
            applicate_pde:test_pde
            applicate_mesh:test_mesh)
        string(REPLACE ":" ";" pair ${suite})
        list(GET pair 0 test_name)
        list(GET pair 1 target)
        add_executable(${target} src/${target}.cpp)
        target_link_libraries(${target} PRIVATE cartesian_applicate)
        target_compile_options(${target} PRIVATE -O3 ${APPLICATE_WARNINGS})
        add_test(NAME ${test_name} COMMAND ${target})
    endforeach()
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
# Former name of bench_solver_sweep, still called by scripts/reproduce_paper.sh. The program uses no PDEBench data.
applicate_benchmark(bench_pdebench_ood bench_solver_sweep.cpp)
