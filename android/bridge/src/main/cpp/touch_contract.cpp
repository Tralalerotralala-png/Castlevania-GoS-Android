#include "touch_contract.h"
#include <cmath>

namespace gos {
bool TouchContract::record(int phase, int pointer_id, float x, float y) noexcept {
    const bool valid = phase >= 0 && phase <= 3 && pointer_id >= 0 && pointer_id <= 31 &&
                       std::isfinite(x) && std::isfinite(y) &&
                       x >= 0.0f && y >= 0.0f && x <= 100000.0f && y <= 100000.0f;
    std::lock_guard<std::mutex> lock(mutex_);
    if (!valid) { ++state_.rejected; return false; }
    if (phase == 0) { // DOWN
        if (state_.active_pointer != -1) { ++state_.rejected; return false; }
        state_.active_pointer = pointer_id;
        ++state_.downs;
    } else {
        if (state_.active_pointer != pointer_id) { ++state_.rejected; return false; }
        if (phase == 1) { ++state_.ups; state_.active_pointer = -1; }
        else if (phase == 2) ++state_.moves;
        else { ++state_.cancels; state_.active_pointer = -1; }
    }
    state_.last_x_milli = static_cast<int64_t>(std::llround(static_cast<double>(x) * 1000.0));
    state_.last_y_milli = static_cast<int64_t>(std::llround(static_cast<double>(y) * 1000.0));
    return true;
}
TouchSnapshot TouchContract::snapshot() const noexcept {
    std::lock_guard<std::mutex> lock(mutex_);
    return state_;
}
} // namespace gos
