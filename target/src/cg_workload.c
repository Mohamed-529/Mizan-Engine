/*
 * ChronoGuard — Native QNX 8.0 Real-Time Reference Workload & Multi-Fault Harness
 *
 * Preserves all v1.0 modes (baseline, exec_slowdown, ipc_delay, mutex_contention,
 * cpu_contention) and adds controlled real QNX 8.0 modes for comprehensive
 * 14-category regression & cross-thread causal dependency verification:
 *   - transitive_pi     : 4-hop chain (Control -> IPC Server -> Mutex -> LowLogger <- MedHog)
 *   - tail_spike        : rare extreme outliers (5% jobs >3.4 ms, median unchanged)
 *   - memory_pressure   : per-job mmap + page-fault churn + munmap
 *   - soak_drift        : gradual monotonic per-job execution creep
 *   - deadlock_ab_ba    : real AB/BA mutex wait-for cycle with safe 150ms watchdog
 *   - combined_fault    : simultaneous IPC delay + SMP CPU contention
 */

#include <errno.h>
#include <inttypes.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>
#include <sys/trace.h>
#include <time.h>
#include <unistd.h>

typedef enum {
    MODE_BASELINE = 0,
    MODE_EXEC_SLOWDOWN,
    MODE_IPC_DELAY,
    MODE_MUTEX_CONTENTION,
    MODE_CPU_CONTENTION,
    MODE_TRANSITIVE_PI,
    MODE_TAIL_SPIKE,
    MODE_MEMORY_PRESSURE,
    MODE_SOAK_DRIFT,
    MODE_DEADLOCK_AB_BA,
    MODE_COMBINED_FAULT
} workload_mode_t;

typedef struct {
    uint32_t seq;
    uint32_t sensor_val;
} ipc_req_t;

typedef struct {
    uint32_t seq;
    uint32_t processed_val;
} ipc_rep_t;

static volatile int g_running = 1;
static int g_chid = -1;
static pthread_mutex_t g_shared_mutex;
static pthread_mutex_t g_dl_mutex_a = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_dl_mutex_b = PTHREAD_MUTEX_INITIALIZER;
static workload_mode_t g_mode = MODE_BASELINE;
static uint64_t g_cps = 1;
static int g_trace_markers = 0;

static inline uint64_t cycles_to_ns(uint64_t cycles) {
    uint64_t sec = cycles / g_cps;
    uint64_t rem = cycles % g_cps;
    return sec * 1000000000ULL + (rem * 1000000000ULL) / g_cps;
}

static void busy_spin_us(uint64_t target_us) {
    uint64_t start = ClockCycles();
    uint64_t target_cycles = (g_cps * target_us) / 1000000ULL;
    volatile uint64_t sink = 0;
    while ((ClockCycles() - start) < target_cycles) {
        sink += 1;
    }
    (void)sink;
}

static inline void emit_trace_marker(int event_id, uint32_t d0, uint32_t d1) {
    if (g_trace_markers) {
        TraceEvent(_NTO_TRACE_INSERTSUSEREVENT, event_id, d0, d1);
    }
}

/* IPC Server Thread (QNX native MsgReceive / MsgReply) */
static void *ipc_server_thread(void *arg) {
    (void)arg;
    pthread_setname_np(pthread_self(), "cg_ipc_srv");

    ipc_req_t req;
    ipc_rep_t rep;

    while (g_running) {
        int rcvid = MsgReceive(g_chid, &req, sizeof(req), NULL);
        if (rcvid == -1) {
            if (errno == EINTR) continue;
            break;
        }
        if (rcvid == 0) {
            break;
        }

        if (g_mode == MODE_TRANSITIVE_PI) {
            /* Transitive dependency: IPC server (prio 31) blocks on shared mutex held by low-prio thread */
            pthread_mutex_lock(&g_shared_mutex);
            busy_spin_us(80);
            pthread_mutex_unlock(&g_shared_mutex);
        } else if (g_mode == MODE_IPC_DELAY) {
            busy_spin_us(2800);
        } else if (g_mode == MODE_COMBINED_FAULT) {
            busy_spin_us(1500);
        } else {
            busy_spin_us(120);
        }

        rep.seq = req.seq;
        rep.processed_val = req.sensor_val * 2u + 7u;
        MsgReply(rcvid, EOK, &rep, sizeof(rep));
    }
    return NULL;
}

/* Low-priority background logger thread that shares g_shared_mutex */
static void *mutex_holder_thread(void *arg) {
    (void)arg;
    pthread_setname_np(pthread_self(), "cg_log_low");

    struct timespec ts = {
        .tv_sec = 0,
        .tv_nsec = (g_mode == MODE_MUTEX_CONTENTION || g_mode == MODE_TRANSITIVE_PI) ? 350000L : 1500000L
    };
    while (g_running) {
        pthread_mutex_lock(&g_shared_mutex);
        if (g_mode == MODE_MUTEX_CONTENTION || g_mode == MODE_TRANSITIVE_PI) {
            busy_spin_us(2600);
        } else {
            busy_spin_us(40);
        }
        pthread_mutex_unlock(&g_shared_mutex);
        nanosleep(&ts, NULL);
    }
    return NULL;
}

/* Medium/High-priority CPU-bound thread */
static void *cpu_contender_thread(void *arg) {
    (void)arg;
    pthread_setname_np(pthread_self(), "cg_cpu_hog");

    uint64_t burn = (g_mode == MODE_CPU_CONTENTION || g_mode == MODE_COMBINED_FAULT) ? 3500 : 2200;
    long sleep_ns = (g_mode == MODE_CPU_CONTENTION || g_mode == MODE_COMBINED_FAULT) ? 200000L : 800000L;
    struct timespec ts = { .tv_sec = 0, .tv_nsec = sleep_ns };
    while (g_running) {
        busy_spin_us(burn);
        nanosleep(&ts, NULL);
    }
    return NULL;
}

/* AB/BA Deadlock helper threads (only used in MODE_DEADLOCK_AB_BA; process exits cleanly via watchdog) */
static void *deadlock_thread_a(void *arg) {
    (void)arg;
    pthread_setname_np(pthread_self(), "cg_dl_a");
    pthread_mutex_lock(&g_dl_mutex_a);
    busy_spin_us(2000);
    pthread_mutex_lock(&g_dl_mutex_b);
    pthread_mutex_unlock(&g_dl_mutex_b);
    pthread_mutex_unlock(&g_dl_mutex_a);
    return NULL;
}

static void *deadlock_thread_b(void *arg) {
    (void)arg;
    pthread_setname_np(pthread_self(), "cg_dl_b");
    pthread_mutex_lock(&g_dl_mutex_b);
    busy_spin_us(2000);
    pthread_mutex_lock(&g_dl_mutex_a);
    pthread_mutex_unlock(&g_dl_mutex_a);
    pthread_mutex_unlock(&g_dl_mutex_b);
    return NULL;
}

static int start_thread_with_prio(pthread_t *tid, void *(*fn)(void *), int prio) {
    pthread_attr_t attr;
    struct sched_param param;
    pthread_attr_init(&attr);
    pthread_attr_setinheritsched(&attr, PTHREAD_EXPLICIT_SCHED);
    pthread_attr_setschedpolicy(&attr, SCHED_FIFO);
    memset(&param, 0, sizeof(param));
    param.sched_priority = prio;
    pthread_attr_setschedparam(&attr, &param);
    int rc = pthread_create(tid, &attr, fn, NULL);
    pthread_attr_destroy(&attr);
    return rc;
}

static workload_mode_t parse_mode(const char *s) {
    if (strcmp(s, "baseline") == 0) return MODE_BASELINE;
    if (strcmp(s, "exec_slowdown") == 0) return MODE_EXEC_SLOWDOWN;
    if (strcmp(s, "ipc_delay") == 0) return MODE_IPC_DELAY;
    if (strcmp(s, "mutex_contention") == 0) return MODE_MUTEX_CONTENTION;
    if (strcmp(s, "cpu_contention") == 0) return MODE_CPU_CONTENTION;
    if (strcmp(s, "transitive_pi") == 0) return MODE_TRANSITIVE_PI;
    if (strcmp(s, "tail_spike") == 0) return MODE_TAIL_SPIKE;
    if (strcmp(s, "memory_pressure") == 0) return MODE_MEMORY_PRESSURE;
    if (strcmp(s, "soak_drift") == 0) return MODE_SOAK_DRIFT;
    if (strcmp(s, "deadlock_ab_ba") == 0) return MODE_DEADLOCK_AB_BA;
    if (strcmp(s, "combined_fault") == 0) return MODE_COMBINED_FAULT;
    fprintf(stderr, "Unknown mode: %s\n", s);
    exit(2);
}

int main(int argc, char **argv) {
    const char *mode_str = "baseline";
    int iterations = 60;
    int warmup = 10;
    uint64_t period_us = 10000;
    uint64_t deadline_us = 2500;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--mode") == 0 && i + 1 < argc) mode_str = argv[++i];
        else if (strcmp(argv[i], "--iterations") == 0 && i + 1 < argc) iterations = atoi(argv[++i]);
        else if (strcmp(argv[i], "--warmup") == 0 && i + 1 < argc) warmup = atoi(argv[++i]);
        else if (strcmp(argv[i], "--period-us") == 0 && i + 1 < argc) period_us = strtoull(argv[++i], NULL, 10);
        else if (strcmp(argv[i], "--deadline-us") == 0 && i + 1 < argc) deadline_us = strtoull(argv[++i], NULL, 10);
        else if (strcmp(argv[i], "--trace-markers") == 0) g_trace_markers = 1;
    }

    if (iterations < 1) iterations = 1;
    if (iterations > 100000) iterations = 100000;
