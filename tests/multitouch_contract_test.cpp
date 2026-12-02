#include "../android/bridge/src/main/cpp/multitouch_contract.h"
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <thread>
#include <vector>
#define CHECK(e) do { if (!(e)) { std::fprintf(stderr, "CHECK failed: %s at %d\n", #e, __LINE__); std::abort(); } } while (0)

namespace {
enum { DOWN = 0, UP = 1, MOVE = 2, CANCEL = 3 };

int popcount64(int64_t v) {
    int n = 0;
    for (int i = 0; i < 64; ++i) n += static_cast<int>((v >> i) & 1);
    return n;
}
} // namespace

int main() {
    using gos::MultiTouchContract;
    using gos::MultiTouchSnapshot;
    CHECK(gos::kMultiTouchSnapshotLength == 72);

    // Fresh state.
    {
        MultiTouchContract c;
        const MultiTouchSnapshot s = c.snapshot();
        CHECK(s.downs == 0 && s.ups == 0 && s.moves == 0 && s.cancels == 0 && s.rejected == 0);
        CHECK(s.active_count == 0 && s.active_mask == 0 && s.max_active == 10);
        for (int i = 0; i < 32; ++i) CHECK(s.x_milli[i] == 0 && s.y_milli[i] == 0);
    }

    // Two fingers at once (joystick + attack button): the case the single-pointer contract cannot do.
    MultiTouchContract c;
    CHECK(c.record(DOWN, 0, 100.f, 200.f));
    CHECK(c.record(DOWN, 1, 900.5f, 300.25f));
    MultiTouchSnapshot s = c.snapshot();
    CHECK(s.active_count == 2 && s.active_mask == 0x3 && s.downs == 2);
    CHECK(s.x_milli[0] == 100000 && s.y_milli[0] == 200000);
    CHECK(s.x_milli[1] == 900500 && s.y_milli[1] == 300250);
    CHECK(c.record(MOVE, 0, 110.f, 210.f));
    CHECK(c.record(MOVE, 1, 905.f, 305.f));
    s = c.snapshot();
    CHECK(s.moves == 2 && s.x_milli[0] == 110000 && s.y_milli[1] == 305000);
    CHECK(c.record(UP, 0, 110.f, 210.f));
    s = c.snapshot();
    CHECK(s.active_count == 1 && s.active_mask == 0x2 && s.ups == 1);
    CHECK(s.x_milli[0] == 0 && s.y_milli[0] == 0);   // released slot is cleared
    CHECK(s.x_milli[1] == 905000);                    // the other finger is undisturbed
    CHECK(c.record(CANCEL, 1, 905.f, 305.f));
    s = c.snapshot();
    CHECK(s.downs == 2 && s.ups == 1 && s.moves == 2 && s.cancels == 1);
    CHECK(s.active_count == 0 && s.active_mask == 0 && s.rejected == 0);

    // Per-pointer fail-closed rules.
    CHECK(c.record(DOWN, 5, 1.f, 1.f));
    CHECK(!c.record(DOWN, 5, 1.f, 1.f));              // duplicate DOWN
    CHECK(!c.record(MOVE, 6, 1.f, 1.f));              // MOVE for a pointer that is not down
    CHECK(!c.record(UP, 6, 1.f, 1.f));                // UP for a pointer that is not down
    CHECK(!c.record(CANCEL, 6, 1.f, 1.f));            // CANCEL for a pointer that is not down
    CHECK(c.record(UP, 5, 1.f, 1.f));
    CHECK(!c.record(UP, 5, 1.f, 1.f));                // double UP
    s = c.snapshot();
    CHECK(s.downs == 3 && s.ups == 2 && s.moves == 2 && s.cancels == 1 && s.rejected == 5);
    CHECK(s.downs == s.ups + s.cancels + s.active_count);

    // At most 10 simultaneous pointers; the 11th DOWN fails closed and frees up after an UP.
    {
        MultiTouchContract m;
        for (int id = 0; id < 10; ++id) CHECK(m.record(DOWN, id, 10.f + id, 20.f));
        CHECK(!m.record(DOWN, 10, 1.f, 1.f));
        MultiTouchSnapshot t = m.snapshot();
        CHECK(t.active_count == 10 && t.active_mask == 0x3FF && t.rejected == 1);
        CHECK(m.record(UP, 3, 13.f, 20.f));
        CHECK(m.record(DOWN, 10, 1.f, 1.f));
        t = m.snapshot();
        CHECK(t.active_count == 10 && t.active_mask == 0x7F7 && t.rejected == 1);
    }

    // Invalid input is rejected without touching any other state.
    {
        MultiTouchContract m;
        const float nan = std::numeric_limits<float>::quiet_NaN();
        const float inf = std::numeric_limits<float>::infinity();
        CHECK(!m.record(4, 0, 1.f, 1.f));
        CHECK(!m.record(-1, 0, 1.f, 1.f));
        CHECK(!m.record(DOWN, -1, 1.f, 1.f));
        CHECK(!m.record(DOWN, 32, 1.f, 1.f));
        CHECK(!m.record(DOWN, 0, nan, 1.f));
        CHECK(!m.record(DOWN, 0, 1.f, nan));
        CHECK(!m.record(DOWN, 0, inf, 1.f));
        CHECK(!m.record(DOWN, 0, -inf, 1.f));
        CHECK(!m.record(DOWN, 0, -1.f, 1.f));
        CHECK(!m.record(DOWN, 0, 1.f, -1.f));
        CHECK(!m.record(DOWN, 0, 100001.f, 1.f));
        CHECK(!m.record(DOWN, 0, 1.f, 100001.f));
        MultiTouchSnapshot t = m.snapshot();
        CHECK(t.rejected == 12 && t.downs == 0 && t.ups == 0 && t.moves == 0 && t.cancels == 0);
        CHECK(t.active_count == 0 && t.active_mask == 0);
        // Boundary coordinates are valid.
        CHECK(m.record(DOWN, 0, 0.f, 0.f));
        CHECK(m.record(MOVE, 0, 100000.f, 100000.f));
        t = m.snapshot();
        CHECK(t.x_milli[0] == 100000000 && t.y_milli[0] == 100000000 && t.rejected == 12);
    }

    // Highest pointer id exercises the top bit of the 64-bit mask without sign problems.
    {
        MultiTouchContract m;
        CHECK(m.record(DOWN, 31, 7.f, 8.f));
        MultiTouchSnapshot t = m.snapshot();
        CHECK(t.active_mask == (int64_t{1} << 31) && t.active_mask > 0 && t.active_count == 1);
        CHECK(t.x_milli[31] == 7000 && t.y_milli[31] == 8000);
        CHECK(m.record(DOWN, 0, 1.f, 2.f));
        CHECK(m.snapshot().active_mask == ((int64_t{1} << 31) | 1));
        CHECK(m.record(UP, 31, 7.f, 8.f));
        t = m.snapshot();
        CHECK(t.active_mask == 1 && t.x_milli[31] == 0 && t.y_milli[31] == 0);
    }

    // cancel_all releases every down pointer as a CANCEL, exactly once.
    {
        MultiTouchContract m;
        CHECK(m.cancel_all() == 0);                    // nothing down: no effect
        CHECK(m.snapshot().cancels == 0);
        CHECK(m.record(DOWN, 2, 5.f, 6.f));
        CHECK(m.record(DOWN, 7, 8.f, 9.f));
        CHECK(m.record(DOWN, 31, 1.f, 1.f));
        CHECK(m.cancel_all() == 3);
        MultiTouchSnapshot t = m.snapshot();
        CHECK(t.downs == 3 && t.ups == 0 && t.cancels == 3 && t.rejected == 0);
        CHECK(t.active_count == 0 && t.active_mask == 0);
        for (int i = 0; i < 32; ++i) CHECK(t.x_milli[i] == 0 && t.y_milli[i] == 0);
        CHECK(m.cancel_all() == 0);
        CHECK(m.snapshot().cancels == 3);
        CHECK(!m.record(UP, 2, 5.f, 6.f));             // a late UP after cancel_all is rejected
        CHECK(m.record(DOWN, 2, 5.f, 6.f));            // and the pointer can go down again
        CHECK(m.snapshot().rejected == 1);
    }

    // The long[] ABI layout: 8 header values, then x[32], then y[32].
    {
        MultiTouchContract m;
        CHECK(m.record(DOWN, 0, 10.5f, 20.25f));
        CHECK(m.record(DOWN, 31, 7.f, 8.f));
        CHECK(!m.record(UP, 4, 1.f, 1.f));
        const MultiTouchSnapshot t = m.snapshot();
        int64_t out[gos::kMultiTouchSnapshotLength];
        gos::flatten_multitouch_snapshot(t, out);
        CHECK(out[0] == 2 && out[1] == 0 && out[2] == 0 && out[3] == 0 && out[4] == 1);
        CHECK(out[5] == 2 && out[6] == ((int64_t{1} << 31) | 1) && out[7] == 10);
        CHECK(out[8 + 0] == 10500 && out[8 + 31] == 7000);
        CHECK(out[8 + 32 + 0] == 20250 && out[8 + 32 + 31] == 8000);
        for (int i = 1; i < 31; ++i) CHECK(out[8 + i] == 0 && out[8 + 32 + i] == 0);
        long long wide[gos::kMultiTouchSnapshotLength];  // same values through a different integer type
        gos::flatten_multitouch_snapshot(t, wide);
        for (int i = 0; i < gos::kMultiTouchSnapshotLength; ++i) CHECK(wide[i] == out[i]);
    }

    // Concurrency: four fingers on four threads, one thread hammering invalid input, and one thread
    // checking that every snapshot is internally consistent.
    {
        MultiTouchContract m;
        constexpr int kCycles = 2000;
        std::atomic<bool> stop{false};
        std::thread observer([&m, &stop] {
            while (!stop.load()) {
                const MultiTouchSnapshot t = m.snapshot();
                CHECK(t.downs == t.ups + t.cancels + t.active_count);
                CHECK(popcount64(t.active_mask) == t.active_count);
                CHECK(t.active_count >= 0 && t.active_count <= 4);
            }
        });
        std::vector<std::thread> threads;
        for (int id = 0; id < 4; ++id) {
            threads.emplace_back([&m, id] {
                for (int n = 0; n < kCycles; ++n) {
                    CHECK(m.record(DOWN, id, 1.f + n, 2.f));
                    CHECK(m.record(MOVE, id, 2.f + n, 3.f));
                    CHECK(m.record(MOVE, id, 3.f + n, 4.f));
                    CHECK(m.record(MOVE, id, 4.f + n, 5.f));
                    CHECK(m.record(UP, id, 5.f + n, 6.f));
                }
            });
        }
        threads.emplace_back([&m] { for (int n = 0; n < 3000; ++n) CHECK(!m.record(9, -1, 0.f, 0.f)); });
        for (auto& t : threads) t.join();
        stop.store(true);
        observer.join();
        const MultiTouchSnapshot t = m.snapshot();
        CHECK(t.downs == 4 * kCycles && t.ups == 4 * kCycles && t.moves == 12 * kCycles);
        CHECK(t.cancels == 0 && t.rejected == 3000 && t.active_count == 0 && t.active_mask == 0);
    }
    std::puts("multitouch_contract_test: all checks passed");
    return 0;
}
