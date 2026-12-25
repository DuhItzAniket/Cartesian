find_package(Threads REQUIRED)

add_library(cartesian_implicate_rt STATIC
    src/implicate_rt.cpp
)
target_include_directories(cartesian_implicate_rt PUBLIC
    ${CMAKE_CURRENT_SOURCE_DIR}/include
)
target_link_libraries(cartesian_implicate_rt PUBLIC Threads::Threads)
target_compile_options(cartesian_implicate_rt PRIVATE -O3 -Wall -Wextra)

if(CARTESIAN_BUILD_TESTS)
    add_executable(test_implicate_rt src/test_implicate_rt.cpp)
    target_link_libraries(test_implicate_rt PRIVATE cartesian_implicate_rt)
    target_compile_options(test_implicate_rt PRIVATE -O3 -Wall -Wextra)
    add_test(NAME implicate_rt_suite COMMAND test_implicate_rt)
endif()
