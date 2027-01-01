# Laws from data without external libraries and threads. Also built for WebAssembly: src/laws.cpp needs only the C++ standard library.
add_library(cartesian_implicate_laws STATIC src/laws.cpp)
target_include_directories(cartesian_implicate_laws PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_compile_options(cartesian_implicate_laws PRIVATE -O3 -Wall -Wextra -Wpedantic)

add_executable(implicate_laws src/main.cpp)
target_link_libraries(implicate_laws PRIVATE cartesian_implicate_laws)
target_compile_options(implicate_laws PRIVATE -Wall -Wextra -Wpedantic)

if(CARTESIAN_BUILD_TESTS)
    add_executable(test_implicate_laws src/test_laws.cpp)
    target_link_libraries(test_implicate_laws PRIVATE cartesian_implicate_laws)
    target_compile_options(test_implicate_laws PRIVATE -Wall -Wextra -Wpedantic)
    add_test(NAME implicate_laws_suite COMMAND test_implicate_laws ${CMAKE_CURRENT_SOURCE_DIR}/data/hybrid_state.txt)
endif()
