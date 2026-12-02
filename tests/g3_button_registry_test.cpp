#include "g3_button_registry.h"
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <thread>
#include <string>

#define CHECK(e) do { if (!(e)) { std::fprintf(stderr,"FAIL %s:%d: %s\n",__FILE__,__LINE__,#e); std::abort(); } } while (0)
int main() {
    using gos::g3::ButtonRegistry;
    // Regression: an invalid off-thread query or event before Unity Start
    // must NOT seize the registry's thread ownership.
    ButtonRegistry fresh;
    bool offthread_snapshot_exists = true;
    bool offthread_down = true;
    int offthread_cancel = 0;
    std::thread before_start([&] {
        offthread_snapshot_exists = fresh.snapshot(0).exists;
        offthread_down = fresh.set_button_down(0);
        offthread_cancel = fresh.cancel_all();
    });
    before_start.join();
    CHECK(!offthread_snapshot_exists && !offthread_down && offthread_cancel == -1);
    CHECK(fresh.register_button("probe:main-thread") == 0);
    CHECK(fresh.begin_frame(1, 0.0f));
    CHECK(fresh.set_button_down(0));
    CHECK(fresh.snapshot(0).pressed);
    CHECK(fresh.reset());
    // Reset while unowned is safe and does not steal ownership either.
    CHECK(fresh.reset());
    bool offthread_snapshot_again = true;
    std::thread after_reset([&] { offthread_snapshot_again = fresh.snapshot(0).exists; });
    after_reset.join();
    CHECK(!offthread_snapshot_again);
    CHECK(fresh.register_button("probe:rebound") == 0);
    CHECK(fresh.begin_frame(2, 0.1f));

    // New source-informed MobileInput named DOWN / UP / EXIT dispatch.
    ButtonRegistry named;
    CHECK(!named.set_named_button_down("probe:auto")); // no Unity clock; no binding
    CHECK(named.begin_frame(30, 1.0f));
    CHECK(named.set_named_button_down("probe:auto")); // auto creates named VirtualButton
    CHECK(named.register_button("probe:auto") == 0);
    CHECK(named.snapshot(0).registered_count == 1 && named.snapshot(0).pressed);
    CHECK(named.set_named_button_down("probe:auto")); // idempotent original Pressed()
    CHECK(named.snapshot(0).pressed_frame == 30);
    CHECK(named.begin_frame(31, 1.1f));
    CHECK(named.snapshot(0).button_down);
    CHECK(named.set_named_button_up("probe:auto"));
    CHECK(named.set_named_button_up("probe:auto")); // original Released() can no-op
    CHECK(named.begin_frame(32, 1.2f));
    CHECK(named.snapshot(0).button_up && !named.snapshot(0).pressed);
    CHECK(named.set_named_button_exit("probe:absent")); // original Exit also auto creates
    CHECK(named.register_button("probe:absent") == 1);
    CHECK(!named.snapshot(1).pressed && named.snapshot(1).released_frame == -5);
    CHECK(named.set_named_button_down("probe:auto"));
    CHECK(named.set_named_button_exit("probe:auto"));
    CHECK(!named.snapshot(0).pressed && named.snapshot(0).released_frame == -5);
    CHECK(named.set_named_button_exit("probe:auto")); // idempotent no-op
    const auto count_before_invalid = named.snapshot(0).registered_count;
    CHECK(!named.set_named_button_down(""));
    CHECK(!named.set_named_button_down(std::string(1, static_cast<char>(0x80))));
    CHECK(!named.set_named_button_up(std::string(65, 'x')));
    CHECK(named.snapshot(0).registered_count == count_before_invalid);
    bool named_wrong_thread_accepted = true;
    std::thread named_worker([&]{ named_wrong_thread_accepted = named.set_named_button_down("probe:off-thread"); });
    named_worker.join();
    CHECK(!named_wrong_thread_accepted && named.snapshot(0).registered_count == 2);
    CHECK(named.reset());
    CHECK(!named.snapshot(0).exists);

    ButtonRegistry r;
    const int jump = r.register_button("probe:jump");
    const int attack = r.register_button("probe:attack");
    CHECK(jump == 0 && attack == 1 && r.register_button("probe:jump") == jump);
    CHECK(r.snapshot(jump).registered_count == 2);
    CHECK(!r.set_button_down(jump));  // clock not yet supplied
    CHECK(!r.begin_frame(1, -1.f));
    CHECK(!r.begin_frame(1, std::numeric_limits<float>::quiet_NaN()));
    CHECK(r.begin_frame(10, 1.0f));
    CHECK(!r.begin_frame(10, 1.0f));  // duplicate frame
    CHECK(r.set_button_down(jump) && r.set_button_down(attack));
    CHECK(!r.set_button_down(jump)); // duplicate down
    CHECK(r.snapshot(jump).pressed && !r.snapshot(jump).button_down);
    CHECK(r.begin_frame(11, 1.05f));
    CHECK(r.snapshot(jump).button_down && r.snapshot(attack).button_down);
    CHECK(!r.begin_frame(9, 1.06f));
    CHECK(!r.begin_frame(12, 0.9f));
    CHECK(r.set_button_up(jump));
    CHECK(!r.set_button_up(jump)); // duplicate up
    CHECK(!r.snapshot(jump).pressed && r.snapshot(attack).pressed);
    CHECK(r.begin_frame(12, 1.08f));
    CHECK(r.snapshot(jump).button_up);
    CHECK(!r.snapshot(attack).button_up);
    CHECK(r.cancel_all() == 1);
    CHECK(!r.snapshot(attack).pressed && !r.snapshot(attack).button_up);
    CHECK(r.cancel_all() == 0);
    CHECK(r.register_button("") == -1);
    CHECK(r.register_button(std::string_view("bad\0name", 8)) == -1);
    CHECK(r.register_button(std::string(65, 'x')) == -1);
    CHECK(r.register_button("test \xC3\xA9") == -1);
    CHECK(r.snapshot(999).exists == false);
    const auto before = r.snapshot(jump).rejected;
    bool other_thread_ok = false;
    std::thread worker([&] { other_thread_ok = r.begin_frame(13, 1.1f); });
    worker.join();
    CHECK(!other_thread_ok);
    CHECK(r.snapshot(jump).rejected == before + 1);
    CHECK(!r.begin_frame(11, 1.1f));
    CHECK(r.begin_frame(20, 2.0f));
    CHECK(r.snapshot(jump).clock_frame == 20);
    CHECK(r.reset());
    CHECK(!r.snapshot(jump).exists && !r.snapshot(jump).clock_ready);
    for (int i = 0; i < gos::g3::kG3MaxButtons; ++i) {
        CHECK(r.register_button("key-" + std::to_string(i)) == i);
    }
    CHECK(r.register_button("overflow") == -1);
    CHECK(r.register_button("key-20") == 20);
    CHECK(r.snapshot(20).registered_count == 32);
    std::puts("G3 source-informed named registry / Unity clock contract: PASS");
    return 0;
}
