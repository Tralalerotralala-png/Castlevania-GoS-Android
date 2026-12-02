#pragma once
#include <cstddef>
#include <cstdint>

namespace gos_spfx {

struct ExclusiveMonitorState {
    uintptr_t addr = 0;
    uint64_t val = 0;
    uint8_t size = 0;
    bool active = false;
};

inline ExclusiveMonitorState& exclusiveMonitor() {
    thread_local ExclusiveMonitorState state{};
    return state;
}

inline void clearExclusive() {
    auto& m = exclusiveMonitor();
    m.active = false;
    m.addr = 0;
    m.size = 0;
}

template <typename T>
inline T loadExclusive(T* ptr, int memorder = __ATOMIC_ACQUIRE) {
    T v = __atomic_load_n(ptr, memorder);
    auto& m = exclusiveMonitor();
    m.addr = reinterpret_cast<uintptr_t>(ptr);
    m.val = static_cast<uint64_t>(v);
    m.size = static_cast<uint8_t>(sizeof(T));
    m.active = true;
    return v;
}

template <typename T, typename U>
inline uint32_t storeExclusive(T* ptr, U desired_raw, int memorder = __ATOMIC_RELEASE) {
    T desired = static_cast<T>(desired_raw);
    auto& m = exclusiveMonitor();
    const uintptr_t p = reinterpret_cast<uintptr_t>(ptr);
    if (!m.active || m.addr != p || m.size != static_cast<uint8_t>(sizeof(T))) {
        clearExclusive();
        return 1u;
    }
    T expected = static_cast<T>(m.val);
    clearExclusive();
    const int succ = (memorder == __ATOMIC_RELEASE || memorder == __ATOMIC_ACQ_REL || memorder == __ATOMIC_SEQ_CST)
        ? __ATOMIC_ACQ_REL : __ATOMIC_ACQUIRE;
    return __atomic_compare_exchange_n(ptr, &expected, desired, true, succ, __ATOMIC_ACQUIRE) ? 0u : 1u;
}

}  // namespace gos_spfx
