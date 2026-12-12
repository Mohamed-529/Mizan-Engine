/*
 * ChronoGuard — Controlled External Interference Generator for QNX 8.0
 *
 * Allows ChronoGuard to stress-test ANY user-supplied QNX binary under reproducible
 * CPU contention at configurable real-time FIFO priority and duty cycle.
 */

#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>
#include <time.h>
#include <unistd.h>

static volatile sig_atomic_t g_stop = 0;

static void on_sig(int sig) {
    (void)sig;
    g_stop = 1;
}

int main(int argc, char **argv) {
    int prio = 20;
    int duration_ms = 3000;
    uint64_t burn_us = 2000;
    uint64_t sleep_us = 2000;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--prio") == 0 && i + 1 < argc) {
            prio = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--duration-ms") == 0 && i + 1 < argc) {
            duration_ms = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--burn-us") == 0 && i + 1 < argc) {
            burn_us = strtoull(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--sleep-us") == 0 && i + 1 < argc) {
            sleep_us = strtoull(argv[++i], NULL, 10);
        }
    }

    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    pthread_setname_np(pthread_self(), "cg_interferer");

    if (prio < 1) prio = 1;
    if (prio > 63) prio = 63;
    if (duration_ms < 1) duration_ms = 1;
    if (duration_ms > 3600000) duration_ms = 3600000;
    if (burn_us < 1) burn_us = 1;
    if (burn_us > 1000000ULL) burn_us = 1000000ULL;
    if (sleep_us > 1000000ULL) sleep_us = 1000000ULL;

    struct sched_param sp;
    memset(&sp, 0, sizeof(sp));
    sp.sched_priority = prio;
    if (sched_setscheduler(0, SCHED_FIFO, &sp) != 0) {
        perror("sched_setscheduler");
    }

    uint64_t cps = SYSPAGE_ENTRY(qtime)->cycles_per_sec;
    uint64_t end_cycles = ClockCycles() + (cps / 1000ULL) * (uint64_t)duration_ms +
                          ((cps % 1000ULL) * (uint64_t)duration_ms) / 1000ULL;
    uint64_t burn_cycles = (cps / 1000000ULL) * burn_us +
                           ((cps % 1000000ULL) * burn_us) / 1000000ULL;

    struct timespec ts = {
        .tv_sec = (time_t)(sleep_us / 1000000ULL),
        .tv_nsec = (long)((sleep_us % 1000000ULL) * 1000ULL)
    };

    while (!g_stop && ClockCycles() < end_cycles) {
        uint64_t s = ClockCycles();
        volatile uint64_t x = 0;
        while ((ClockCycles() - s) < burn_cycles) {
            x++;
        }
        (void)x;
        if (sleep_us > 0) {
            nanosleep(&ts, NULL);
        }
    }
    return 0;
}
