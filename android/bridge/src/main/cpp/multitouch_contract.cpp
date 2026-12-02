#include "multitouch_contract.h"
#include <cmath>

namespace gos {
void MultiTouchContract::release_locked(int pointer_id) noexcept {
    state_.active_mask &= ~(int64_t{1} << pointer_id);
    --state_.active_count;
    state_.x_milli[pointer_id] = 0;
    state_.y_milli[pointer_id] = 0;
}

bool MultiTouchContract::record(int phase, int pointer_id, float x, float y) noexcept {
    const bool valid = phase >= 0 && phase <= 3 && pointer_id >= 0 && pointer_id <= kMultiTouchMaxPointerId &&
                       std::isfinite(x) && std::isfinite(y) &&
                       x >= 0.0f && y >= 0.0f && x <= 100000.0f && y <= 100000.0f;
    std::lock_guard<std::mutex> lock(mutex_);
    if (!valid) { ++state_.rejected; return false; }
    const bool down = (state_.active_mask & (int64_t{1} << pointer_id)) != 0;
    if (phase == 0) { // DOWN
        if (down || state_.active_count >= kMultiTouchMaxActive) { ++state_.rejected; return false; }
        state_.active_mask |= int64_t{1} << pointer_id;
        ++state_.active_count;
        ++state_.downs;
    } else {
        if (!down) { ++state_.rejected; return false; }
        if (phase == 2) { // MOVE
            ++state_.moves;
        } else {
            if (phase == 1) ++state_.ups; else ++state_.cancels;
            release_locked(pointer_id);
            return true;
        }
    }
    state_.x_milli[pointer_id] = static_cast<int64_t>(std::llround(static_cast<double>(x) * 1000.0));
    state_.y_milli[pointer_id] = static_cast<int64_t>(std::llround(static_cast<double>(y) * 1000.0));
    return true;
}

int MultiTouchContract::cancel_all() noexcept {
    std::lock_guard<std::mutex> lock(mutex_);
    int released = 0;
    for (int id = 0; id < kMultiTouchPointerSlots; ++id) {
        if ((state_.active_mask & (int64_t{1} << id)) == 0) continue;
        release_locked(id);
        ++state_.cancels;
        ++released;
    }
    return released;
}

MultiTouchSnapshot MultiTouchContract::snapshot() const noexcept {
    std::lock_guard<std::mutex> lock(mutex_);
    MultiTouchSnapshot s = state_;
    s.max_active = kMultiTouchMaxActive;
    return s;
}
} // namespace gos
