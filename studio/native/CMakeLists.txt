add_executable(implicate_infer implicate_infer.cpp)
target_link_libraries(implicate_infer PRIVATE cartesian_implicate_rt)
target_compile_options(implicate_infer PRIVATE -O3 -Wall -Wextra -Wpedantic)
