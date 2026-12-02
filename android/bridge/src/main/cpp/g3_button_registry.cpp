#include "g3_button_registry.h"
#include <cmath>
#include <cstring>
#include <limits>

namespace gos { namespace g3 {
bool ButtonRegistry::fail_locked() noexcept {
    if (rejected_ < std::numeric_limits<int64_t>::max()) ++rejected_;
    return false;
}
bool ButtonRegistry::owner_locked(bool bind_if_unset) noexcept {
    const auto caller = std::this_thread::get_id();
    // Only a validated register_button or begin_frame call may claim ownership.
    // Otherwise a stray off-thread snapshot/cancel/invalid event could hijack
    // the singleton before Unity's main thread reaches Start/Update.
    if (owner_ == std::thread::id{} && bind_if_unset) owner_ = caller;
    return owner_ != std::thread::id{} && owner_ == caller;
}
bool ButtonRegistry::valid_id_locked(int id) const noexcept {
    return id >= 0 && id < count_;
}
int ButtonRegistry::register_button(std::string_view name) noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    return find_or_create_locked(name);
}
int ButtonRegistry::find_or_create_locked(std::string_view name) noexcept {
    // Caller must hold mutex_. Valid names may bind owner for registration.
    if (name.empty() || name.size() > kG3MaxNameBytes) {
        fail_locked();
        return -1;
    }
    // JNI uses modified UTF-8; keeping this diagnostic interface printable
    // ASCII avoids invalid UTF-8, embedded NUL and normalization ambiguity.
    for (const char ch : name) {
        if (ch < ' ' || ch > '~') {
            fail_locked();
            return -1;
        }
    }
    if (!owner_locked(true)) { fail_locked(); return -1; }
    for (int i = 0; i < count_; ++i) {
        const auto &e = entries_[static_cast<std::size_t>(i)];
        if (e.length == name.size() && std::memcmp(e.name.data(), name.data(), name.size()) == 0)
            return i;
    }
    if (count_ == kG3MaxButtons) {
        fail_locked();
        return -1;
    }
    auto &entry = entries_[static_cast<std::size_t>(count_)];
    std::memcpy(entry.name.data(), name.data(), name.size());
    entry.length = name.size();
    entry.name[entry.length] = '\0';
    return count_++;
}
bool ButtonRegistry::begin_frame(int32_t frame, float time_seconds) noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    if (frame < 0 || !std::isfinite(time_seconds) || time_seconds < 0.f)
        return fail_locked();
    if (!owner_locked(true)) return fail_locked();
    if (clock_ready_) {
        const std::uint32_t delta = static_cast<std::uint32_t>(frame) -
                                    static_cast<std::uint32_t>(clock_frame_);
        // Reject duplicate/reversed/stale frames. The modulo difference check
        // rejects backward or half-range jumps.
        if (delta == 0 || delta >= 0x80000000u || time_seconds < clock_time_seconds_)
            return fail_locked();
    }
    clock_ready_ = true;
    clock_frame_ = frame;
    clock_time_seconds_ = time_seconds;
    return true;
}
bool ButtonRegistry::set_button_down(int id) noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    if (!owner_locked() || !clock_ready_ || !valid_id_locked(id)) return fail_locked();
    if (!entries_[static_cast<std::size_t>(id)].button.press(clock_frame_, clock_time_seconds_))
        return fail_locked();
    return true;
}
bool ButtonRegistry::set_button_up(int id) noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    if (!owner_locked() || !clock_ready_ || !valid_id_locked(id)) return fail_locked();
    if (!entries_[static_cast<std::size_t>(id)].button.release(clock_frame_))
        return fail_locked();
    return true;
}
// These separate APIs model original MobileInput.SetButtonDown/Up/Exit:
// each path checks the name, creates a missing VirtualButton, and calls the
// selected state method. The original managed receiver and generic imports
// are NOT used here. A valid Unity frame clock is mandatory.
bool ButtonRegistry::set_named_button_down(std::string_view name) noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    if (!owner_locked() || !clock_ready_) return fail_locked();
    const int id = find_or_create_locked(name);
    if (id < 0) return false;
    auto &button = entries_[static_cast<std::size_t>(id)].button;
    // Original VirtualButton.Pressed is idempotent while held; unlike the
    // strict legacy id-based probe, a duplicate named DOWN is accepted.
    if (!button.is_pressed() && !button.press(clock_frame_, clock_time_seconds_))
        return fail_locked();
    return true;
}
bool ButtonRegistry::set_named_button_up(std::string_view name) noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    if (!owner_locked() || !clock_ready_) return fail_locked();
    const int id = find_or_create_locked(name);
    if (id < 0) return false;
    // The original Released getter clears long-press state even if not down;
    // a successful dispatch need not be a state transition.
    (void)entries_[static_cast<std::size_t>(id)].button.release(clock_frame_);
    return true;
}
bool ButtonRegistry::set_named_button_exit(std::string_view name) noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    if (!owner_locked() || !clock_ready_) return fail_locked();
    const int id = find_or_create_locked(name);
    if (id < 0) return false;
    entries_[static_cast<std::size_t>(id)].button.exit();
    return true;
}
int ButtonRegistry::cancel_all() noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    if (!owner_locked()) { fail_locked(); return -1; }
    int released = 0;
    for (int i = 0; i < count_; ++i) {
        auto &button = entries_[static_cast<std::size_t>(i)].button;
        if (button.is_pressed()) { button.exit(); ++released; }
    }
    return released;
}
bool ButtonRegistry::reset() noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    // An unowned registry may be reset without claiming its main-thread owner.
    if (owner_ != std::thread::id{} && !owner_locked()) return fail_locked();
    for (auto &entry : entries_) entry = Entry{};
    count_ = 0;
    clock_ready_ = false;
    clock_frame_ = -1;
    clock_time_seconds_ = 0.f;
    rejected_ = 0;
    owner_ = std::thread::id{};
    return true;
}
ButtonRegistrySnapshot ButtonRegistry::snapshot(int id) noexcept {
    std::lock_guard<std::mutex> guard(mutex_);
    ButtonRegistrySnapshot result;
    if (!owner_locked()) { fail_locked(); return result; }
    if (!valid_id_locked(id)) fail_locked();
    result.clock_frame = clock_frame_;
    result.clock_ready = clock_ready_;
    result.registered_count = count_;
    result.rejected = rejected_;
    if (!valid_id_locked(id)) return result;
    const auto &button = entries_[static_cast<std::size_t>(id)].button;
    const auto state = button.snapshot();
    result.exists = true;
    result.pressed = state.pressed;
    result.button_down = clock_ready_ && button.button_down(clock_frame_);
    result.button_up = clock_ready_ && button.button_up(clock_frame_);
    result.pressed_frame = state.last_pressed_frame;
    result.released_frame = state.released_frame;
    result.pressed_time_millis = static_cast<int64_t>(std::llround(
        static_cast<double>(state.last_pressed_time_seconds) * 1000.0));
    return result;
}
}}
