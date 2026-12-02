#pragma once
#include <cstddef>
#include <cstdint>
namespace gos {
enum class MachOStatus { Truncated, WrongMagic, WrongCpu, WrongFileType, Arm64Executable, Arm64Dylib, Arm64Bundle, Arm64Other };
MachOStatus inspect_macho(const uint8_t* bytes, size_t length);
const char* status_text(MachOStatus status);
}
