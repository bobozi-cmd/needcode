cmake_minimum_required(VERSION 3.16)
project(three_sum_cpp LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

find_package(GTest REQUIRED)
enable_testing()

if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/test_user.cpp")
    add_executable(user_tests test_user.cpp)
    target_compile_options(user_tests PRIVATE -Wall -Wextra)
    target_link_libraries(user_tests PRIVATE GTest::gtest_main)
    add_test(NAME user_tests COMMAND user_tests)
endif()

if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/test_verify.cpp")
    add_executable(verify_tests test_verify.cpp)
    target_compile_options(verify_tests PRIVATE -Wall -Wextra)
    target_link_libraries(verify_tests PRIVATE GTest::gtest_main)
    add_test(NAME verify_tests COMMAND verify_tests)
endif()
