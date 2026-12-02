package org.gosrecomp.bootstrap;

/** Tracks pending Unity lifecycle observations without retaining Activities. */
final class ResumeWatchdog {
    enum Phase { HANDOFF, CREATE_BEGIN, CREATE_CALLBACK, CREATE_RETURNED,
        START_CALLBACK, START_RETURNED, RESUME_BEGIN, RESUME_CALLBACK }

    private long generation;
    private boolean pending;
    private Phase phase;

    synchronized long begin() {
        pending = true;
        phase = Phase.HANDOFF;
        return ++generation;
    }

    synchronized void observe(Phase observed) {
        if (pending && observed.ordinal() > phase.ordinal()) phase = observed;
    }

    synchronized void complete() {
        pending = false;
    }

    /** Returns the latest observed phase once, only for the outstanding attempt. */
    synchronized Phase timeout(long attempt) {
        if (!pending || attempt != generation) return null;
        pending = false;
        return phase;
    }
}
