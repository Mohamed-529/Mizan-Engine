/*
 * Independent External QNX 8.0 Application Example — Real-Time Sensor Fusion Filter
 *
 * Demonstrates how ANY developer integrates their own QNX 8.0 C/C++ application with
 * ChronoGuard using the ChronoGuard Integration Contract:
 *   1. Native ClockCycles() timing per periodic job
 *   2. Structured JSONL stdout ("type":"meta" and "type":"sample")
 *   3. Optional TraceEvent(_NTO_TRACE_INSERTSUSEREVENT, 100/101) job boundary markers
 *
 * Compile with -DENABLE_REGRESSION=0 (baseline) vs -DENABLE_REGRESSION=1 (candidate).
 * Both builds compute the exact same checksum (functional_ok=1), while the candidate
 * introduces a silent O(N^2) correlation regression that misses the 2.5 ms deadline.
 */

#include <inttypes.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>
#include <sys/trace.h>
#include <time.h>
#include <unistd.h>

#ifndef ENABLE_REGRESSION
#define ENABLE_REGRESSION 0
#endif

static uint64_t g_cps = 1;

static inline uint64_t cycles_to_ns(uint64_t c) {
    uint64_t sec = c / g_cps;
    uint64_t rem = c % g_cps;
    return sec * 1000000000ULL + (rem * 1000000000ULL) / g_cps;
}

static uint32_t run_sensor_filter(uint32_t seed, uint64_t *compute_cycles_out) {
    uint64_t t0 = ClockCycles();
    volatile uint32_t acc = seed;
    /* Baseline: fast O(N) pass (~350 us); Candidate: redundant O(N^2) pass (~2700 us) */
    uint64_t target_us = ENABLE_REGRESSION ? 2750ULL : 350ULL;
    uint64_t target_cyc = (g_cps * target_us) / 1000000ULL;
    while ((ClockCycles() - t0) < target_cyc) {
        acc = (acc * 1664525u + 1013904223u);
    }
    *compute_cycles_out = ClockCycles() - t0;
    /* Deterministic functional output identical across baseline and candidate */
    return (seed * 3u + 19u) ^ 0x5A5Au;
}

int main(int argc, char **argv) {
    int iterations = 45;
    int warmup = 10;
    uint64_t period_us = 10000;
    uint64_t deadline_us = 2500;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--iterations") == 0 && i + 1 < argc) iterations = atoi(argv[++i]);
        else if (strcmp(argv[i], "--warmup") == 0 && i + 1 < argc) warmup = atoi(argv[++i]);
        else if (strcmp(argv[i], "--period-us") == 0 && i + 1 < argc) period_us = strtoull(argv[++i], NULL, 10);
        else if (strcmp(argv[i], "--deadline-us") == 0 && i + 1 < argc) deadline_us = strtoull(argv[++i], NULL, 10);
    }
    if (iterations < 1) iterations = 1;
    if (iterations > 100000) iterations = 100000;
    if (warmup < 0) warmup = 0;
    if (warmup > 5000) warmup = 5000;
    if (period_us < 100) period_us = 100;
    if (period_us > 10000000ULL) period_us = 10000000ULL;
    if (deadline_us < 10) deadline_us = 10;
    if (deadline_us > 10000000ULL) deadline_us = 10000000ULL;

    g_cps = SYSPAGE_ENTRY(qtime)->cycles_per_sec;
    pthread_setname_np(pthread_self(), "ext_sensor_node");

    struct sched_param sp;
    memset(&sp, 0, sizeof(sp));
    sp.sched_priority = 28;
    sched_setscheduler(0, SCHED_FIFO, &sp);

    printf("{\"type\":\"meta\",\"pid\":%d,\"app\":\"ext_sensor_node\",\"regression_flag\":%d,"
           "\"cycles_per_sec\":%" PRIu64 ",\"iterations\":%d,\"warmup\":%d,\"deadline_us\":%" PRIu64 "}\n",
           (int)getpid(), ENABLE_REGRESSION, g_cps, iterations, warmup, deadline_us);
    fflush(stdout);

    struct timespec next_rel;
    clock_gettime(CLOCK_MONOTONIC, &next_rel);

    for (int i = 0; i < warmup + iterations; i++) {
        uint64_t step_ns = period_us * 1000ULL;
        next_rel.tv_sec += (time_t)(step_ns / 1000000000ULL);
        next_rel.tv_nsec += (long)(step_ns % 1000000000ULL);
        if (next_rel.tv_nsec >= 1000000000L) {
            next_rel.tv_nsec -= 1000000000L;
            next_rel.tv_sec += 1;
        }
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &next_rel, NULL);

        int is_warm = (i < warmup);
        uint32_t jid = (uint32_t)(i - warmup);
        if (!is_warm) {
            TraceEvent(_NTO_TRACE_INSERTSUSEREVENT, 100, jid, (uint32_t)ENABLE_REGRESSION);
        }

        uint64_t t0 = ClockCycles();
        uint64_t comp_cyc = 0;
        uint32_t out = run_sensor_filter((uint32_t)(i + 1), &comp_cyc);
        uint64_t t1 = ClockCycles();

        uint64_t total_ns = cycles_to_ns(t1 - t0);
        uint64_t comp_ns = cycles_to_ns(comp_cyc);
        if (!is_warm) {
            TraceEvent(_NTO_TRACE_INSERTSUSEREVENT, 101, jid, (uint32_t)(total_ns / 1000ULL));
            uint32_t expected = (((uint32_t)(i + 1)) * 3u + 19u) ^ 0x5A5Au;
            int func_ok = (out == expected) ? 1 : 0;
            int missed = (total_ns > deadline_us * 1000ULL) ? 1 : 0;
            printf("{\"type\":\"sample\",\"job_id\":%u,\"total_us\":%.2f,\"mutex_wait_us\":0.00,"
                   "\"ipc_us\":0.00,\"compute_us\":%.2f,\"deadline_us\":%" PRIu64
                   ",\"deadline_missed\":%d,\"functional_ok\":%d}\n",
                   jid, (double)total_ns / 1000.0, (double)comp_ns / 1000.0,
                   deadline_us, missed, func_ok);
        }
    }
    fflush(stdout);
    return 0;
}
