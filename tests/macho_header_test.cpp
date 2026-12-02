#include "../android/app/src/main/cpp/preflight.h"
#include <array>
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
int main() {
    std::array<uint8_t, 40> h{};
    h[0]=0xcf; h[1]=0xfa; h[2]=0xed; h[3]=0xfe;
    h[4]=0x0c; h[7]=0x01; h[12]=2;
    using S=gos::MachOStatus;
    assert(gos::inspect_macho(h.data(), h.size()) == S::Arm64Executable);
    h[12]=6; assert(gos::inspect_macho(h.data(), h.size()) == S::Arm64Dylib);
    h[4]=7; assert(gos::inspect_macho(h.data(), h.size()) == S::WrongCpu);
    h[4]=0x0c; h[16]=1; h[20]=8; h[32]=1; h[36]=8;
    assert(gos::inspect_macho(h.data(), h.size()) == S::Arm64Dylib);
    h[36]=0; assert(gos::inspect_macho(h.data(), h.size()) == S::Truncated);
    return 0;
}
