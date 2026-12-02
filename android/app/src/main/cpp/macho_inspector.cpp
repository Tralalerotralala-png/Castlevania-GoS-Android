#include "preflight.h"
namespace gos {
static uint32_t le32(const uint8_t* p) {
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}
MachOStatus inspect_macho(const uint8_t* p, size_t n) {
    if (!p || n < 32) return MachOStatus::Truncated;
    if (le32(p) != 0xfeedfacfU) return MachOStatus::WrongMagic;
    if (le32(p + 4) != 0x0100000cU) return MachOStatus::WrongCpu;
    const uint32_t commands = le32(p + 16);
    const uint32_t commands_size = le32(p + 20);
    if (commands > commands_size / 8 || size_t(commands_size) > n - 32) return MachOStatus::Truncated;
    size_t offset = 32;
    const size_t end = offset + commands_size;
    for (uint32_t i = 0; i < commands; ++i) {
        if (end - offset < 8) return MachOStatus::Truncated;
        const uint32_t command_size = le32(p + offset + 4);
        if (command_size < 8 || (command_size % 8) != 0 || command_size > end - offset)
            return MachOStatus::Truncated;
        offset += command_size;
    }
    if (offset != end) return MachOStatus::Truncated;
    switch (le32(p + 12)) {
        case 2: return MachOStatus::Arm64Executable;
        case 6: return MachOStatus::Arm64Dylib;
        case 8: return MachOStatus::Arm64Bundle;
        default: return MachOStatus::Arm64Other;
    }
}
const char* status_text(MachOStatus s) {
    switch (s) {
        case MachOStatus::Truncated: return "truncated Mach-O header or load commands";
        case MachOStatus::WrongMagic: return "not little-endian 64-bit Mach-O";
        case MachOStatus::WrongCpu: return "not ARM64 Mach-O";
        case MachOStatus::WrongFileType: return "unsupported Mach-O file type";
        case MachOStatus::Arm64Executable: return "ARM64 Mach-O executable (not Android-loadable)";
        case MachOStatus::Arm64Dylib: return "ARM64 Mach-O dylib (not Android-loadable)";
        case MachOStatus::Arm64Bundle: return "ARM64 Mach-O bundle (not Android-loadable)";
        case MachOStatus::Arm64Other: return "ARM64 Mach-O other file type (not Android-loadable)";
    }
    return "unknown";
}
}
