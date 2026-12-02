#include "g3_virtual_button.h"
#include <cmath>

namespace gos { namespace g3 {
bool VirtualButtonState::press(std::int32_t frame, float time_seconds) noexcept {
    if (state_.pressed || !std::isfinite(time_seconds)) return false;
    state_.pressed = true;
    state_.last_pressed_frame = frame;
    state_.last_pressed_time_seconds = time_seconds;
    state_.long_down = false;
    return true;
}
bool VirtualButtonState::release(std::int32_t frame) noexcept {
    const bool transitioned = state_.pressed;
    if (transitioned) {
        state_.pressed = false;
        state_.released_frame = frame;
    }
    state_.long_down = false;
    return transitioned;
}
void VirtualButtonState::exit() noexcept {
    if (state_.pressed) {
        state_.pressed = false;
        state_.released_frame = -5;
    }
    state_.long_down = false;
}
void VirtualButtonState::clear() noexcept { exit(); }
bool VirtualButtonState::button_down(std::int32_t current_frame) const noexcept {
    // Original v27 getter compares a stored frame with (current frame - 1).
    // Cast through unsigned to give the AArch64 32-bit wraparound semantics.
    return static_cast<std::uint32_t>(state_.last_pressed_frame) ==
           static_cast<std::uint32_t>(current_frame) - 1u;
}
bool VirtualButtonState::button_up(std::int32_t current_frame) const noexcept {
    return static_cast<std::uint32_t>(state_.released_frame) ==
           static_cast<std::uint32_t>(current_frame) - 1u;
}
bool VirtualButtonState::button_long_down(std::int32_t current_frame,
                                         float current_time_seconds,
                                         float long_press_interval_seconds) noexcept {
    // Original getter: once latched, true only on its trigger frame.
    // Reject invalid caller-supplied clocks/configuration as a bridge safety
    // extension. The original binary does not enforce these constraints.
    if (!std::isfinite(current_time_seconds) ||
        !std::isfinite(long_press_interval_seconds) ||
        long_press_interval_seconds < 0.0f) return false;
    if (state_.long_down) return state_.long_down_frame == current_frame;
    if (!state_.pressed) return false;
    const float held_seconds = current_time_seconds - state_.last_pressed_time_seconds;
    if (!std::isfinite(held_seconds) || held_seconds < long_press_interval_seconds)
        return false;
    state_.long_down = true;
    state_.long_down_frame = current_frame;
    return true;
}
}} // namespace gos::g3
