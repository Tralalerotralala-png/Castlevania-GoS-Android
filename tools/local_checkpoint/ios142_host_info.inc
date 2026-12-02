    // The iOS 1.4.2 worker pool consumes logical_cpu_max at byte offset 36
    // of the 12-word Darwin HOST_BASIC_INFO reply.
    void HostInfo(Ctx& c)
    {
        auto* info = static_cast<uint32_t*>(P(c.x[2]));
        auto* count = static_cast<uint32_t*>(P(c.x[3]));
        constexpr uint32_t basicInfoWords = 12;
        if (c.x[1] != 1 || !info || !count || *count < basicInfoWords)
        {
            c.x[0] = 4; // KERN_INVALID_ARGUMENT
            return;
        }

        cpu_set_t allowed{};
        long cpus = sched_getaffinity(0, sizeof(allowed), &allowed) == 0
            ? CPU_COUNT(&allowed) : sysconf(_SC_NPROCESSORS_ONLN);
        const uint32_t available = static_cast<uint32_t>(std::max(1L, cpus));
        std::fill_n(info, basicInfoWords, 0u);
        info[0] = info[1] = available;
        info[3] = 0x0100000c; // CPU_TYPE_ARM64
        info[6] = info[7] = info[8] = info[9] = available;
        *count = basicInfoWords;
        c.x[0] = 0;
    }
