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
    if (warmup < 0) warmup = 0;
    if (warmup > 5000) warmup = 5000;
    if (period_us < 100) period_us = 100;
    if (period_us > 10000000ULL) period_us = 10000000ULL;
    if (deadline_us < 10) deadline_us = 10;
    if (deadline_us > 10000000ULL) deadline_us = 10000000ULL;

    g_mode = parse_mode(mode_str);
    g_cps = SYSPAGE_ENTRY(qtime)->cycles_per_sec;
    pthread_setname_np(pthread_self(), "cg_ctrl_main");

    struct sched_param self_param;
    memset(&self_param, 0, sizeof(self_param));
    self_param.sched_priority = 30;
    sched_setscheduler(0, SCHED_FIFO, &self_param);

    pthread_mutexattr_t mattr;
    pthread_mutexattr_init(&mattr);
    if (g_mode == MODE_MUTEX_CONTENTION || g_mode == MODE_TRANSITIVE_PI) {
        pthread_mutexattr_setprotocol(&mattr, PTHREAD_PRIO_NONE);
    } else {
        pthread_mutexattr_setprotocol(&mattr, PTHREAD_PRIO_INHERIT);
    }
    pthread_mutex_init(&g_shared_mutex, &mattr);
    pthread_mutexattr_destroy(&mattr);

    g_chid = ChannelCreate(0);
    if (g_chid == -1) {
        perror("ChannelCreate");
        return 1;
    }
    int coid = ConnectAttach(0, 0, g_chid, _NTO_SIDE_CHANNEL, 0);
    if (coid == -1) {
        perror("ConnectAttach");
        return 1;
    }

    pthread_t ipc_tid, log_tid;
    pthread_t hog_tids[4];
    int hog_count = 0;

    if (start_thread_with_prio(&ipc_tid, ipc_server_thread, 31) != 0) {
        perror("start_thread_with_prio(ipc_server_thread)");
        return 1;
    }
    if (start_thread_with_prio(&log_tid, mutex_holder_thread, 15) != 0) {
        perror("start_thread_with_prio(mutex_holder_thread)");
        return 1;
    }

    if (g_mode == MODE_MUTEX_CONTENTION || g_mode == MODE_TRANSITIVE_PI) {
        if (start_thread_with_prio(&hog_tids[hog_count], cpu_contender_thread, 22) == 0) {
            hog_count++;
        } else {
            perror("start_thread_with_prio(cpu_contender_thread)");
            return 1;
        }
    } else if (g_mode == MODE_CPU_CONTENTION || g_mode == MODE_COMBINED_FAULT) {
        long ncpus = sysconf(_SC_NPROCESSORS_ONLN);
        if (ncpus < 1) ncpus = 1;
        if (ncpus > 4) ncpus = 4;
        for (int c = 0; c < (int)ncpus; c++) {
            if (start_thread_with_prio(&hog_tids[hog_count], cpu_contender_thread, 35) == 0) {
                hog_count++;
            } else {
                perror("start_thread_with_prio(cpu_contender_thread)");
                return 1;
            }
        }
    }

    printf("{\"type\":\"meta\",\"pid\":%d,\"mode\":\"%s\",\"cycles_per_sec\":%" PRIu64
           ",\"iterations\":%d,\"warmup\":%d,\"period_us\":%" PRIu64
           ",\"deadline_us\":%" PRIu64 ",\"trace_markers\":%d}\n",
           (int)getpid(), mode_str, g_cps, iterations, warmup, period_us, deadline_us, g_trace_markers);
    fflush(stdout);

    /* Special controlled deadlock scenario: spawn AB/BA threads, record trace for 150ms, exit cleanly */
    if (g_mode == MODE_DEADLOCK_AB_BA) {
        pthread_t dl_a, dl_b;
        emit_trace_marker(100, 0, (uint32_t)g_mode);
        uint64_t t0 = ClockCycles();
        start_thread_with_prio(&dl_a, deadlock_thread_a, 28);
        start_thread_with_prio(&dl_b, deadlock_thread_b, 28);
        struct timespec wd = { .tv_sec = 0, .tv_nsec = 150000000L }; /* 150 ms watchdog */
        nanosleep(&wd, NULL);
        uint64_t t1 = ClockCycles();
        uint64_t total_ns = cycles_to_ns(t1 - t0);
        emit_trace_marker(101, 0, (uint32_t)(total_ns / 1000ULL));
        for (int i = 0; i < iterations; i++) {
            printf("{\"type\":\"sample\",\"job_id\":%d,\"total_us\":%.2f,"
                   "\"mutex_wait_us\":%.2f,\"ipc_us\":0.00,\"compute_us\":0.00,"
                   "\"release_jitter_us\":0.00,\"deadline_us\":%" PRIu64
                   ",\"deadline_missed\":1,\"functional_ok\":1}\n",
                   i, (double)total_ns / 1000.0, (double)total_ns / 1000.0, deadline_us);
        }
        fflush(stdout);
        _exit(0); /* Clean process exit tears down deadlocked threads immediately */
    }

    int total = warmup + iterations;
    struct timespec next_release;
    clock_gettime(CLOCK_MONOTONIC, &next_release);
    uint64_t wall_start = ClockCycles();

    for (int iter = 0; iter < total; iter++) {
        uint64_t step_ns = period_us * 1000ULL;
        next_release.tv_sec += (time_t)(step_ns / 1000000000ULL);
        next_release.tv_nsec += (long)(step_ns % 1000000000ULL);
        if (next_release.tv_nsec >= 1000000000L) {
            next_release.tv_nsec -= 1000000000L;
            next_release.tv_sec += 1;
        }
        clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &next_release, NULL);

        struct timespec actual_wake;
        clock_gettime(CLOCK_MONOTONIC, &actual_wake);
        int64_t wake_diff_ns = (int64_t)(actual_wake.tv_sec - next_release.tv_sec) * 1000000000LL +
                               (int64_t)(actual_wake.tv_nsec - next_release.tv_nsec);
        if (wake_diff_ns < 0) wake_diff_ns = 0;

        int is_warmup = (iter < warmup);
        uint32_t job_id = (uint32_t)(iter - warmup);
        if (iter == warmup) {
            wall_start = ClockCycles();
        }

        if (!is_warmup) {
            emit_trace_marker(100, job_id, (uint32_t)g_mode);
        }

        uint64_t t0 = ClockCycles();

        /* Phase 1: Acquire shared mutex (skipped in transitive_pi so IPC server hits it instead) */
        uint64_t t_after_lock = t0;
        if (g_mode != MODE_TRANSITIVE_PI) {
            pthread_mutex_lock(&g_shared_mutex);
            t_after_lock = ClockCycles();
            busy_spin_us(50);
            pthread_mutex_unlock(&g_shared_mutex);
        }

        /* Phase 2: Synchronous QNX IPC MsgSend to sensor server */
        ipc_req_t req = { .seq = (uint32_t)iter, .sensor_val = (uint32_t)(iter + 10) };
        ipc_rep_t rep = { 0, 0 };
        uint64_t t_ipc_start = ClockCycles();
        int rc = MsgSend(coid, &req, sizeof(req), &rep, sizeof(rep));
        uint64_t t_ipc_end = ClockCycles();

        /* Phase 3: Control computation / memory pressure / tail spike / soak drift */
        uint64_t t_comp_start = ClockCycles();
        if (g_mode == MODE_EXEC_SLOWDOWN) {
            busy_spin_us(2600);
        } else if (g_mode == MODE_TAIL_SPIKE) {
            /* Rare 5% outlier spike: 19/20 jobs are baseline fast, 1/20 spikes to 3400 us */
            if (!is_warmup && (job_id % 20 == 17)) {
                busy_spin_us(3400);
            } else {
                busy_spin_us(300);
            }
        } else if (g_mode == MODE_MEMORY_PRESSURE) {
            /* Genuine QNX virtual memory churn: mmap 2 MB anonymous region + page-fault every 4KB page */
            size_t sz = 2 * 1024 * 1024;
            volatile uint8_t *buf = (volatile uint8_t *)mmap(
                NULL, sz, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
            if (buf != MAP_FAILED) {
                for (size_t off = 0; off < sz; off += 4096) {
                    buf[off] = (uint8_t)(off ^ iter);
                }
                munmap((void *)buf, sz);
            }
            busy_spin_us(300);
        } else if (g_mode == MODE_SOAK_DRIFT) {
            /* Gradual monotonic degradation (+32 us per job) */
            uint64_t extra = is_warmup ? 0ULL : ((uint64_t)job_id * 32ULL);
            busy_spin_us(300 + extra);
        } else {
            busy_spin_us(300);
        }
        uint64_t t_end = ClockCycles();

        if (!is_warmup) {
            emit_trace_marker(101, job_id, (uint32_t)(cycles_to_ns(t_end - t0) / 1000ULL));
        }

        int functional_ok = (rc == EOK && rep.seq == req.seq &&
                             rep.processed_val == (req.sensor_val * 2u + 7u));

        if (!is_warmup) {
            uint64_t total_ns = cycles_to_ns(t_end - t0);
            uint64_t mutex_ns = cycles_to_ns(t_after_lock - t0);
            uint64_t ipc_ns = cycles_to_ns(t_ipc_end - t_ipc_start);
            uint64_t comp_ns = cycles_to_ns(t_end - t_comp_start);
            int missed = (total_ns > deadline_us * 1000ULL) ? 1 : 0;

            printf("{\"type\":\"sample\",\"job_id\":%u,\"total_us\":%.2f,"
                   "\"mutex_wait_us\":%.2f,\"ipc_us\":%.2f,\"compute_us\":%.2f,"
                   "\"release_jitter_us\":%.2f,"
                   "\"deadline_us\":%" PRIu64 ",\"deadline_missed\":%d,\"functional_ok\":%d}\n",
                   job_id,
                   (double)total_ns / 1000.0,
                   (double)mutex_ns / 1000.0,
                   (double)ipc_ns / 1000.0,
                   (double)comp_ns / 1000.0,
                   (double)wake_diff_ns / 1000.0,
                   deadline_us,
                   missed,
                   functional_ok);
        }
    }

    uint64_t wall_ns = cycles_to_ns(ClockCycles() - wall_start);
    double wall_s = (double)wall_ns / 1e9;
    printf("{\"type\":\"summary\",\"completed_jobs\":%d,\"wall_duration_s\":%.4f,\"throughput_jps\":%.2f}\n",
           iterations, wall_s, wall_s > 1e-6 ? ((double)iterations / wall_s) : 0.0);
    fflush(stdout);

    g_running = 0;
    MsgSendPulse(coid, 30, 1, 0);
    pthread_join(ipc_tid, NULL);
    pthread_join(log_tid, NULL);
    for (int c = 0; c < hog_count; c++) {
        pthread_join(hog_tids[c], NULL);
    }

    ConnectDetach(coid);
    ChannelDestroy(g_chid);
    pthread_mutex_destroy(&g_shared_mutex);
    return 0;
}
