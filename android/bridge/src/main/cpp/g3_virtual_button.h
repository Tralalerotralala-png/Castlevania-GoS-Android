#pragma once
#include <cstdint>

namespace gos { namespace g3 {
// An isolated, source-informed port of a single VirtualButton state transition.
// NOT an IL2CPP object, managed MethodInfo, engine callback, or game-ready proof.
struct VirtualButtonSnapshot {
    std::int32_t last_pressed_frame = -5;
    std::int32_t released_frame = -5;
    float last_pressed_time_seconds = -5.0f;
    std::int32_t long_down_frame = -5;
    bool pressed = false;
    bool long_down = false;
};
class VirtualButtonState final {
public:
    VirtualButtonSnapshot snapshot() const noexcept { return state_; }
    // False means unchanged or invalid input. No Unity runtime is accessed here.
    bool press(std::int32_t frame, float time_seconds) noexcept;
    bool release(std::int32_t frame) noexcept;
    void exit() noexcept;
    void clear() noexcept;
    bool is_pressed() const noexcept { return state_.pressed; }
    bool button_down(std::int32_t current_frame) const noexcept;
    bool button_up(std::int32_t current_frame) const noexcept;
    // Source-informed GetButtonLongDown: a one-frame threshold-crossing event.
    // Caller explicitly supplies Unity's clock and current static interval;
    // no IL2CPP memory, original code, or Unity symbol is dereferenced.
    bool button_long_down(std::int32_t current_frame, float current_time_seconds,
                          float long_press_interval_seconds) noexcept;
private:
    VirtualButtonSnapshot state_{};
};
}} // namespace gos::g3
