# Out-of-tree MicroPython user C module for EspCalc Firefly UI.
add_library(usermod_firefly_native INTERFACE)
target_sources(usermod_firefly_native INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}/firefly_native.c
    ${CMAKE_CURRENT_LIST_DIR}/firefly_engine.c
    ${CMAKE_CURRENT_LIST_DIR}/firefly_engine_rgb666.c
    ${CMAKE_CURRENT_LIST_DIR}/firefly_ttf.c
)
target_include_directories(usermod_firefly_native INTERFACE
    ${CMAKE_CURRENT_LIST_DIR}
)
target_link_libraries(usermod INTERFACE usermod_firefly_native)
