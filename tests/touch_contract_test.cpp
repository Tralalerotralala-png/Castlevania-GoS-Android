#include "../android/bridge/src/main/cpp/touch_contract.h"
#include <cstdlib>
#include <cstdio>
#define CHECK(e) do { if (!(e)) { std::fprintf(stderr, "CHECK failed: %s at %d\n", #e, __LINE__); std::abort(); } } while (0)
#include <cmath>
#include <limits>
#include <thread>
#include <vector>
int main() {
    gos::TouchContract c;
    auto s = c.snapshot();
    CHECK(s.active_pointer == -1 && s.downs == 0 && s.rejected == 0);
    CHECK(!c.record(1, 1, 10.f, 10.f)); // UP before DOWN
    CHECK(c.record(0, 1, 1.5f, 2.25f));
    CHECK(!c.record(0, 1, 1.5f, 2.25f)); // duplicate DOWN
    CHECK(!c.record(2, 2, 2.f, 3.f)); // wrong pointer
    CHECK(c.record(2, 1, 6.f, 7.f));
    CHECK(c.record(1, 1, 8.f, 9.f));
    CHECK(!c.record(1, 1, 8.f, 9.f)); // double UP
    CHECK(c.record(0, 0, 10.f, 11.f));
    CHECK(c.record(3, 0, 10.f, 11.f)); // CANCEL releases state
    CHECK(!c.record(0, 32, 1.f, 1.f)); // pointer range
    CHECK(!c.record(8, 0, 1.f, 1.f)); // phase range
    CHECK(!c.record(0, 0, -1.f, 1.f)); // negative coords
    CHECK(!c.record(0, 0, std::numeric_limits<float>::quiet_NaN(), 1.f));
    CHECK(!c.record(0, 0, std::numeric_limits<float>::infinity(), 1.f));
    CHECK(!c.record(0, 0, 100001.f, 1.f));
    s = c.snapshot();
    CHECK(s.downs == 2 && s.ups == 1 && s.moves == 1 && s.cancels == 1);
    CHECK(s.rejected == 10 && s.active_pointer == -1);
    CHECK(s.last_x_milli == 10000 && s.last_y_milli == 11000);
    // Concurrent JNI-style invalid calls must not corrupt counters or state.
    std::vector<std::thread> threads;
    for (int i = 0; i < 4; ++i)
        threads.emplace_back([&c]{ for (int n = 0; n < 3000; ++n) CHECK(!c.record(9, -1, 0.f, 0.f)); });
    for (auto& t : threads) t.join();
    s = c.snapshot();
    CHECK(s.rejected == 12010 && s.active_pointer == -1);
    return 0;
}
