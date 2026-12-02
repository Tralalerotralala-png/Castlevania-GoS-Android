cmake_minimum_required(VERSION 3.16)
project(gos_preflight_host LANGUAGES CXX)
enable_testing()
add_library(gos_core STATIC ../android/app/src/main/cpp/macho_inspector.cpp)
target_compile_features(gos_core PUBLIC cxx_std_17)
target_compile_options(gos_core PRIVATE -Wall -Wextra -Werror)
add_executable(macho_header_test macho_header_test.cpp)
target_link_libraries(macho_header_test PRIVATE gos_core)
target_compile_options(macho_header_test PRIVATE -Wall -Wextra -Werror)
add_test(NAME macho_header_test COMMAND macho_header_test)

add_executable(touch_contract_test touch_contract_test.cpp ../android/bridge/src/main/cpp/touch_contract.cpp)
target_compile_features(touch_contract_test PRIVATE cxx_std_17)
target_compile_options(touch_contract_test PRIVATE -Wall -Wextra -Werror)
add_test(NAME touch_contract_test COMMAND touch_contract_test)
find_package(Threads REQUIRED)
target_link_libraries(touch_contract_test PRIVATE Threads::Threads)

add_executable(multitouch_contract_test multitouch_contract_test.cpp ../android/bridge/src/main/cpp/multitouch_contract.cpp)
target_compile_features(multitouch_contract_test PRIVATE cxx_std_17)
target_compile_options(multitouch_contract_test PRIVATE -Wall -Wextra -Werror)
add_test(NAME multitouch_contract_test COMMAND multitouch_contract_test)
target_link_libraries(multitouch_contract_test PRIVATE Threads::Threads)

# Exercises the real JNI entry points (unity_bridge.cpp) through a fake JNIEnv; stand-in jni.h lives in host_jni/.
add_executable(jni_bridge_host_test jni_bridge_host_test.cpp
    ../android/bridge/src/main/cpp/unity_bridge.cpp
    ../android/bridge/src/main/cpp/touch_contract.cpp
    ../android/bridge/src/main/cpp/multitouch_contract.cpp)
target_include_directories(jni_bridge_host_test PRIVATE host_jni)
target_compile_features(jni_bridge_host_test PRIVATE cxx_std_17)
target_compile_options(jni_bridge_host_test PRIVATE -Wall -Wextra -Werror)
add_test(NAME jni_bridge_host_test COMMAND jni_bridge_host_test)
target_link_libraries(jni_bridge_host_test PRIVATE Threads::Threads)

# A source-informed prototype of original VirtualButton transitions. This is
# an isolated native model, never an original iOS MethodInfo/runtime call.
add_executable(g3_virtual_button_test
    g3_virtual_button_test.cpp
    ../android/bridge/src/main/cpp/g3_virtual_button.cpp)
target_include_directories(g3_virtual_button_test PRIVATE ../android/bridge/src/main/cpp)
target_compile_features(g3_virtual_button_test PRIVATE cxx_std_17)
target_compile_options(g3_virtual_button_test PRIVATE -Wall -Wextra -Werror)
add_test(NAME g3_virtual_button_test COMMAND g3_virtual_button_test)

# Source-informed, bounded button-name registry and JNI model are NOT original
# IL2CPP game-method execution. Same source used by the Android NDK build.
add_executable(g3_button_registry_test
    g3_button_registry_test.cpp
    ../android/bridge/src/main/cpp/g3_button_registry.cpp
    ../android/bridge/src/main/cpp/g3_virtual_button.cpp)
target_include_directories(g3_button_registry_test PRIVATE ../android/bridge/src/main/cpp)
target_compile_features(g3_button_registry_test PRIVATE cxx_std_17)
target_compile_options(g3_button_registry_test PRIVATE -Wall -Wextra -Werror)
target_link_libraries(g3_button_registry_test PRIVATE Threads::Threads)
add_test(NAME g3_button_registry_test COMMAND g3_button_registry_test)

# Call the actual NEW JNI entrypoints against the fake host JNIEnv shim.
add_executable(g3_button_jni_test
    g3_button_jni_test.cpp
    ../android/bridge/src/main/cpp/g3_button_jni.cpp
    ../android/bridge/src/main/cpp/g3_button_registry.cpp
    ../android/bridge/src/main/cpp/g3_virtual_button.cpp)
target_include_directories(g3_button_jni_test PRIVATE host_jni ../android/bridge/src/main/cpp)
target_compile_features(g3_button_jni_test PRIVATE cxx_std_17)
target_compile_options(g3_button_jni_test PRIVATE -Wall -Wextra -Werror)
target_link_libraries(g3_button_jni_test PRIVATE Threads::Threads)
add_test(NAME g3_button_jni_test COMMAND g3_button_jni_test)
