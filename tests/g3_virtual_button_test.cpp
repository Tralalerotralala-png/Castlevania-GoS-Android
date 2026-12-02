#include "g3_virtual_button.h"
#include <cstdio>
#include <cstdlib>
// Always-on checks: this CI job compiles in Release with NDEBUG.
#define REQUIRE(condition) do { if (!(condition)) { std::fprintf(stderr, "FAIL %s:%d %s\n", __FILE__, __LINE__, #condition); std::abort(); } } while (false)
#include <cstdint>
#include <limits>

int main() {
    using gos::g3::VirtualButtonState;
    VirtualButtonState button;
    const auto init = button.snapshot();
    REQUIRE(init.last_pressed_frame == -5 && init.released_frame == -5);
    REQUIRE(init.last_pressed_time_seconds == -5.0f && init.long_down_frame == -5);
    REQUIRE(!init.pressed && !init.long_down);
    REQUIRE(!button.is_pressed());
    REQUIRE(!button.button_down(50) && !button.button_up(50));

    REQUIRE(!button.press(60, std::numeric_limits<float>::quiet_NaN()));
    REQUIRE(!button.press(60, std::numeric_limits<float>::infinity()));
    REQUIRE(!button.is_pressed());
    REQUIRE(button.press(60, 1.25f));
    REQUIRE(button.is_pressed());
    REQUIRE(!button.press(61, 5.0f)); // repeated press preserves original timestamp
    const auto down = button.snapshot();
    REQUIRE(down.last_pressed_frame == 60 && down.last_pressed_time_seconds == 1.25f);
    REQUIRE(!button.button_down(60) && button.button_down(61) && !button.button_down(62));
    REQUIRE(button.release(62));
    REQUIRE(!button.is_pressed());
    REQUIRE(!button.release(80)); // redundant UP does not overwrite release timestamp
    REQUIRE(button.snapshot().released_frame == 62);
    REQUIRE(!button.button_up(62) && button.button_up(63) && !button.button_up(64));

    REQUIRE(button.press(100, 2.25f));
    button.clear();
    REQUIRE(!button.is_pressed() && button.snapshot().released_frame == -5);
    REQUIRE(!button.button_up(101));
    button.exit();
    REQUIRE(button.snapshot().released_frame == -5);
    REQUIRE(button.press(110, 4.0f));
    button.exit();
    REQUIRE(!button.is_pressed() && button.snapshot().released_frame == -5);
    REQUIRE(button.snapshot().last_pressed_frame == 110); // exit retains press history

    // Private source-verified getter: CrossPlatformInputManager.longPressInterval
    // is initialized to 0.32f in original iOS build93; it remains caller-
    // supplied here because the original static managed field is not linked.
    VirtualButtonState long_press;
    REQUIRE(!long_press.button_long_down(1, 1.0f, 0.32f));
    REQUIRE(long_press.press(100, 5.0f));
    REQUIRE(!long_press.button_long_down(100, 5.0f, 0.32f));
    REQUIRE(!long_press.button_long_down(101, 5.31f, 0.32f));
    REQUIRE(!long_press.snapshot().long_down);
    REQUIRE(!long_press.button_long_down(102, std::numeric_limits<float>::quiet_NaN(), 0.32f));
    REQUIRE(!long_press.button_long_down(102, 5.33f, -0.1f));
    REQUIRE(!long_press.button_long_down(102, 5.33f, std::numeric_limits<float>::infinity()));
    REQUIRE(!long_press.snapshot().long_down);
    REQUIRE(long_press.button_long_down(103, 5.33f, 0.32f));
    REQUIRE(long_press.snapshot().long_down && long_press.snapshot().long_down_frame == 103);
    REQUIRE(long_press.button_long_down(103, 5.34f, 0.32f));
    REQUIRE(!long_press.button_long_down(104, 5.35f, 0.32f));
    REQUIRE(long_press.release(104));
    REQUIRE(!long_press.snapshot().long_down);
    REQUIRE(!long_press.button_long_down(105, 6.0f, 0.32f));
    REQUIRE(long_press.press(106, 8.0f));
    REQUIRE(long_press.button_long_down(106, 8.0f, 0.0f)); // zero interval: immediate
    REQUIRE(long_press.snapshot().long_down_frame == 106);
    long_press.clear();
    REQUIRE(!long_press.snapshot().long_down);
    REQUIRE(long_press.press(110, 9.0f));
    REQUIRE(!long_press.button_long_down(111, 9.1f, 0.32f));
    long_press.exit();
    REQUIRE(!long_press.snapshot().long_down);

    // Source getter operates on w registers: frame comparison is modulo 2^32.
    REQUIRE(button.press(-1, 10.0f));
    REQUIRE(button.button_down(0));
    REQUIRE(button.release(-1));
    REQUIRE(button.button_up(0));
}
