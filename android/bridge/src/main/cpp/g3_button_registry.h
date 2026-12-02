#pragma once

#include "g3_virtual_button.h"
#include <array>
#include <cstddef>
#include <cstdint>
#include <mutex>
#include <string_view>
#include <thread>

namespace gos { namespace g3 {
// Native bridge probe only: NO original managed game object, callback, or IL2CPP MethodInfo.
// The Unity caller supplies its own frame/time; this class never calls Unity.
constexpr int kG3MaxButtons = 32;
constexpr std::size_t kG3MaxNameBytes = 64;
constexpr int kG3ButtonSnapshotLength = 11;

struct ButtonRegistrySnapshot {
    bool exists = false;
    bool pressed = false;
    bool button_down = false;
    bool button_up = false;
    int32_t pressed_frame = -5;
    int32_t released_frame = -5;
    int32_t clock_frame = -1;
    bool clock_ready = false;
    int64_t rejected = 0;
    int registered_count = 0;
    int64_t pressed_time_millis = -5000;
};

class ButtonRegistry final {
public:
    // Names are intentionally source-independent. Unique names get a stable slot 0..31;
    // duplicate registration is idempotent. ASCII-only bounded names fail closed.
    int register_button(std::string_view name) noexcept;
    bool begin_frame(int32_t frame, float time_seconds) noexcept;
    bool set_button_down(int id) noexcept;
    bool set_button_up(int id) noexcept;
    // Source-informed original MobileInput name dispatch: get-or-create named
    // VirtualButton then Pressed / Released / Exit; idempotent if repeated.
    // The name registry is our own bounded model, NOT a managed dictionary.
    bool set_named_button_down(std::string_view name) noexcept;
    bool set_named_button_up(std::string_view name) noexcept;
    bool set_named_button_exit(std::string_view name) noexcept;
    int cancel_all() noexcept;
    bool reset() noexcept;
    ButtonRegistrySnapshot snapshot(int id) noexcept;
private:
    struct Entry {
        std::array<char, kG3MaxNameBytes+1> name{};
        std::size_t length = 0;
        VirtualButtonState button{};
    };
    bool owner_locked(bool bind_if_unset = false) noexcept;
    bool valid_id_locked(int id) const noexcept;
    int find_or_create_locked(std::string_view name) noexcept;
    bool fail_locked() noexcept;
    std::mutex mutex_;
    std::thread::id owner_{};
    std::array<Entry, kG3MaxButtons> entries_{};
    int count_ = 0;
    bool clock_ready_ = false;
    int32_t clock_frame_ = -1;
    float clock_time_seconds_ = 0.f;
    int64_t rejected_ = 0;
};
}}
