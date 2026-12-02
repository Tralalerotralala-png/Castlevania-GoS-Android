#pragma once
#include <cstdint>
#include <mutex>

namespace gos {
// Multi-pointer counterpart of TouchContract. TouchContract (touch contract v1) stays single-pointer
// and unchanged; this is a separate, additive contract (multitouch contract v1).
// Independent of JNI and Unity. Uses Android MotionEvent action codes DOWN=0 UP=1 MOVE=2 CANCEL=3.
constexpr int kMultiTouchMaxPointerId = 31;  // valid pointer ids are 0..31 (fits the 64-bit mask)
constexpr int kMultiTouchPointerSlots = kMultiTouchMaxPointerId + 1;
constexpr int kMultiTouchMaxActive = 10;     // simultaneous pointers; an 11th DOWN fails closed
// Java long[] layout: 8 header values, then x_milli[32], then y_milli[32].
constexpr int kMultiTouchSnapshotLength = 8 + 2 * kMultiTouchPointerSlots;

struct MultiTouchSnapshot {
    int64_t downs;
    int64_t ups;
    int64_t moves;
    int64_t cancels;
    int64_t rejected;
    int64_t active_count;
    int64_t active_mask;  // bit N set while pointer id N is down
    int64_t max_active;   // always kMultiTouchMaxActive
    // Last accepted position (x1000) while the pointer is down; 0 while it is up.
    int64_t x_milli[kMultiTouchPointerSlots];
    int64_t y_milli[kMultiTouchPointerSlots];
};

// Writes a snapshot in the stable long[] ABI order. T is jlong in the JNI layer, int64_t in tests.
template <typename T>
void flatten_multitouch_snapshot(const MultiTouchSnapshot& s, T* out) noexcept {
    out[0] = static_cast<T>(s.downs);
    out[1] = static_cast<T>(s.ups);
    out[2] = static_cast<T>(s.moves);
    out[3] = static_cast<T>(s.cancels);
    out[4] = static_cast<T>(s.rejected);
    out[5] = static_cast<T>(s.active_count);
    out[6] = static_cast<T>(s.active_mask);
    out[7] = static_cast<T>(s.max_active);
    for (int i = 0; i < kMultiTouchPointerSlots; ++i) {
        out[8 + i] = static_cast<T>(s.x_milli[i]);
        out[8 + kMultiTouchPointerSlots + i] = static_cast<T>(s.y_milli[i]);
    }
}

class MultiTouchContract final {
public:
    // Each pointer id is tracked independently. Fail closed (count in `rejected`, change nothing) on:
    // invalid phase/id/coordinates, DOWN for an already-down id, DOWN beyond kMultiTouchMaxActive,
    // and UP/MOVE/CANCEL for an id that is not down.
    bool record(int phase, int pointer_id, float x, float y) noexcept;
    // Releases every down pointer as a CANCEL (app pause, focus loss). Returns how many were released.
    int cancel_all() noexcept;
    MultiTouchSnapshot snapshot() const noexcept;
private:
    void release_locked(int pointer_id) noexcept;
    mutable std::mutex mutex_;
    MultiTouchSnapshot state_{};
};
} // namespace gos
