#pragma once
#include <cstdint>
#include <mutex>

namespace gos {
// Independent of JNI and Unity. All fields are signed 64-bit values for stable Java long[] ABI.
struct TouchSnapshot {
    int64_t downs;
    int64_t ups;
    int64_t moves;
    int64_t cancels;
    int64_t rejected;
    int64_t active_pointer;
    int64_t last_x_milli;
    int64_t last_y_milli;
};

class TouchContract final {
public:
    // Uses Android MotionEvent action codes DOWN=0 UP=1 MOVE=2 CANCEL=3.
    // Supports one active pointer. Others and malformed sequences fail closed.
    bool record(int phase, int pointer_id, float x, float y) noexcept;
    TouchSnapshot snapshot() const noexcept;
private:
    mutable std::mutex mutex_;
    TouchSnapshot state_{0, 0, 0, 0, 0, -1, 0, 0};
};
} // namespace gos
