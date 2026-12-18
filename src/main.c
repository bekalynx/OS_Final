#define _POSIX_C_SOURCE 200809L
#include "FreeRTOS.h"
#include "task.h"
#include "semphr.h"
#include "sim_config.h"

#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

typedef struct {
    int task_id;
    unsigned long period_ticks;
    unsigned long exec_ticks;
    unsigned long priority;
    uint32_t target_releases;
    uint64_t work_units;
    unsigned long start_tick;
} TaskParams_t;

static SimConfig_t g_cfg;
static TaskParams_t g_task_params[NUM_PERIODIC_TASKS];
static TaskHandle_t g_task_handles[NUM_PERIODIC_TASKS];
static SemaphoreHandle_t g_done_sem = NULL;
static volatile uint64_t g_burn_sink = 0;

static const char *kTaskNames[6] = { "T1", "T2", "T3", "IDLE", "COORD", "OTHER" };

static void burn_work(uint64_t iters) {
    uint64_t acc = 0x9E3779B97F4A7C15ULL;
    for (uint64_t i = 0; i < iters; ++i) {
        acc ^= (acc << 7) ^ (acc >> 9) ^ i;
        __asm__ volatile("" : "+r"(acc) : : );
    }
    g_burn_sink ^= acc;
}

static void calibrate_cpu(SimConfig_t *cfg) {
    /* 1. Warm up CPU frequency scaling (e.g., Apple Silicon P-core boost) for ~200 ms */
    uint64_t w_start = sim_thread_cpu_ns();
    while ((sim_thread_cpu_ns() - w_start) < 200000000ULL) {
        burn_work(2000000ULL);
    }

    /* 2. Measure steady-state CPU iteration throughput over ~100 ms */
    uint64_t probe_iters = 10000000ULL;
    uint64_t t0 = sim_thread_cpu_ns();
    burn_work(probe_iters);
    uint64_t t1 = sim_thread_cpu_ns();
    uint64_t elapsed_ns = (t1 > t0) ? (t1 - t0) : 1ULL;

    double rough_iters_per_ns = (double)probe_iters / (double)elapsed_ns;
    uint64_t calib_iters = (uint64_t)(rough_iters_per_ns * 100000000.0);
    if (calib_iters < 5000000ULL) {
        calib_iters = 5000000ULL;
    }

    t0 = sim_thread_cpu_ns();
    burn_work(calib_iters);
    t1 = sim_thread_cpu_ns();
    elapsed_ns = (t1 > t0) ? (t1 - t0) : 1ULL;
    double iters_per_us = ((double)calib_iters * 1000.0) / (double)elapsed_ns;

    /* 3. Measure actual POSIX usleep(portTICK_RATE_MICROSECONDS) tick cadence */
    const int tick_samples = 100;
    uint64_t w0 = sim_now_ns();
    /* nanosleep() instead of usleep(): usleep was removed from POSIX.1-2008, so glibc
     * does not declare it under _POSIX_C_SOURCE=200809L (it builds on macOS only). */
    struct timespec tick_req = { 0, (long)portTICK_RATE_MICROSECONDS * 1000L };
    for (int i = 0; i < tick_samples; ++i) {
        nanosleep(&tick_req, NULL);
    }
    uint64_t w1 = sim_now_ns();
    double measured_tick_us = ((double)(w1 - w0) / 1000.0) / (double)tick_samples;

    cfg->iters_per_us = iters_per_us;
    cfg->measured_tick_us = measured_tick_us;
    if (cfg->iters_per_tick == 0) {
        cfg->iters_per_tick = (uint64_t)(iters_per_us * measured_tick_us);
    }
}

static void vPeriodicTask(void *pvParameters) {
    TaskParams_t *p = (TaskParams_t *)pvParameters;
    TickType_t xLastWakeTime = 0;

    /* Synchronize all tasks to exact phase-0 start tick */
    vTaskDelayUntil(&xLastWakeTime, (TickType_t)p->start_tick);

    for (uint32_t job = 0; job < p->target_releases; ++job) {
        unsigned long nominal_rel_tick = p->start_tick + (unsigned long)job * p->period_ticks;
        unsigned long deadline_tick = nominal_rel_tick + p->period_ticks;

        TickType_t start_tick = xTaskGetTickCount();
        uint64_t origin_ns = trace_get_origin_ns();
        uint64_t start_wall_ns = sim_now_ns();

        uint64_t cpu0 = sim_thread_cpu_ns();
        burn_work(p->work_units);
        uint64_t cpu1 = sim_thread_cpu_ns();

        uint64_t end_wall_ns = sim_now_ns();
        TickType_t comp_tick = xTaskGetTickCount();

        JobRecord_t rec;
        rec.task_id = p->task_id;
        rec.job_idx = job;
        rec.period_ticks = p->period_ticks;
        rec.priority = p->priority;
        rec.target_exec_ticks = p->exec_ticks;
        rec.work_units = p->work_units;
        rec.nominal_release_tick = nominal_rel_tick;
        rec.actual_start_tick = (unsigned long)start_tick;
        rec.completion_tick = (unsigned long)comp_tick;
        rec.deadline_tick = deadline_tick;
        rec.response_ticks = (long)comp_tick - (long)nominal_rel_tick;
        rec.release_lateness_ticks = (long)start_tick - (long)nominal_rel_tick;
        rec.deadline_missed = ((unsigned long)comp_tick > deadline_tick) ? 1 : 0;
        rec.actual_start_us = (int64_t)((start_wall_ns >= origin_ns) ? (start_wall_ns - origin_ns) / 1000ULL : 0);
        rec.completion_us = (int64_t)((end_wall_ns >= origin_ns) ? (end_wall_ns - origin_ns) / 1000ULL : 0);
        rec.response_us = rec.completion_us - (int64_t)((unsigned long)job * p->period_ticks * 1000ULL);
        rec.cpu_exec_us = (int64_t)((cpu1 >= cpu0) ? (cpu1 - cpu0) / 1000ULL : 0);

        trace_record_job(&rec);

        if (job + 1 < p->target_releases) {
            vTaskDelayUntil(&xLastWakeTime, (TickType_t)p->period_ticks);
        }
    }

    xSemaphoreGive(g_done_sem);
    vTaskDelete(NULL);
}

static void vCoordinatorTask(void *pvParameters) {
    (void)pvParameters;
    trace_register_task(TASK_ID_IDLE, xTaskGetIdleTaskHandle());

    TickType_t xLast = 0;
    vTaskDelayUntil(&xLast, (TickType_t)g_cfg.start_tick);
    trace_set_origin_ns(sim_now_ns());

    TickType_t timeout = (TickType_t)(g_cfg.horizon_ticks + 15000UL);
    for (int i = 0; i < NUM_PERIODIC_TASKS; ++i) {
        if (xSemaphoreTake(g_done_sem, timeout) != pdTRUE) {
            break;
        }
    }

    trace_set_enabled(0);
    vTaskEndScheduler();
    vTaskDelete(NULL);
}

static int ensure_dir(const char *path) {
    char tmp[256];
    snprintf(tmp, sizeof(tmp), "%s", path);
    size_t len = strlen(tmp);
    if (len == 0) return -1;
    if (tmp[len - 1] == '/') tmp[len - 1] = '\0';
    for (char *p = tmp + 1; *p; ++p) {
        if (*p == '/') {
            *p = '\0';
            if (mkdir(tmp, 0755) != 0 && errno != EEXIST) return -1;
            *p = '/';
        }
    }
    if (mkdir(tmp, 0755) != 0 && errno != EEXIST) return -1;
    return 0;
}

static int cmp_long(const void *a, const void *b) {
    long va = *(const long *)a;
    long vb = *(const long *)b;
    return (va > vb) - (va < vb);
}

static const char *policy_name(SchedPolicy_t p) {
    switch (p) {
        case POLICY_RMS: return "rms";
        case POLICY_INVERTED: return "inverted";
        case POLICY_EQUAL: return "equal";
        case POLICY_CUSTOM: return "custom";
        default: return "unknown";
    }
}

static int write_outputs(const SimConfig_t *cfg) {
    if (ensure_dir(cfg->out_dir) != 0) {
        fprintf(stderr, "Failed to create output directory: %s\n", cfg->out_dir);
        return -1;
    }

    char path_jobs[384], path_trace[384], path_summary[384];
    snprintf(path_jobs, sizeof(path_jobs), "%s/%s_jobs.csv", cfg->out_dir, cfg->run_id);
    snprintf(path_trace, sizeof(path_trace), "%s/%s_trace.csv", cfg->out_dir, cfg->run_id);
    snprintf(path_summary, sizeof(path_summary), "%s/%s_summary.csv", cfg->out_dir, cfg->run_id);

    const JobRecord_t *jobs = trace_get_jobs();
    size_t job_count = trace_get_job_count();

    FILE *fj = fopen(path_jobs, "w");
    if (!fj) return -1;
    fprintf(fj, "run_id,policy,util_label,task_name,task_id,period_ticks,priority,target_exec_ticks,work_units,job_idx,nominal_release_tick,actual_start_tick,completion_tick,deadline_tick,response_ticks,release_lateness_ticks,deadline_missed,actual_start_us,completion_us,response_us,cpu_exec_us\n");
    for (size_t i = 0; i < job_count; ++i) {
        const JobRecord_t *r = &jobs[i];
        fprintf(fj, "%s,%s,%s,%s,%d,%lu,%lu,%lu,%llu,%u,%lu,%lu,%lu,%lu,%ld,%ld,%d,%lld,%lld,%lld,%lld\n",
                cfg->run_id, policy_name(cfg->policy), cfg->util_label,
                kTaskNames[r->task_id], r->task_id, r->period_ticks, r->priority,
                r->target_exec_ticks, (unsigned long long)r->work_units, r->job_idx,
                r->nominal_release_tick, r->actual_start_tick, r->completion_tick,
                r->deadline_tick, r->response_ticks, r->release_lateness_ticks,
                r->deadline_missed,
                (long long)r->actual_start_us, (long long)r->completion_us,
                (long long)r->response_us, (long long)r->cpu_exec_us);
    }
    fclose(fj);

    const TraceEvent_t *events = trace_get_events();
    size_t event_count = trace_get_event_count();
    FILE *ft = fopen(path_trace, "w");
    if (!ft) return -1;
    fprintf(ft, "run_id,seq,tick,time_us,task_name,task_id,event\n");
    for (size_t i = 0; i < event_count; ++i) {
        const TraceEvent_t *e = &events[i];
        const char *tname = (e->task_id >= 0 && e->task_id < 6) ? kTaskNames[e->task_id] : "OTHER";
        fprintf(ft, "%s,%zu,%lu,%lld,%s,%d,%s\n",
                cfg->run_id, i, e->tick, (long long)e->time_us, tname, e->task_id,
                e->event_type ? "SWITCH_IN" : "SWITCH_OUT");
    }
    fclose(ft);

    /* Compute busy vs idle time from trace events */
    int64_t busy_us = 0, idle_us = 0;
    int active_tid = -1;
    int64_t active_start_us = 0;
    for (size_t i = 0; i < event_count; ++i) {
        const TraceEvent_t *e = &events[i];
        if (e->event_type == 1) {
            active_tid = e->task_id;
            active_start_us = e->time_us;
        } else if (e->event_type == 0 && active_tid == e->task_id && active_tid >= 0) {
            int64_t dur = (e->time_us >= active_start_us) ? (e->time_us - active_start_us) : 0;
            if (active_tid == TASK_ID_IDLE) {
                idle_us += dur;
            } else if (active_tid < NUM_PERIODIC_TASKS) {
                busy_us += dur;
            }
            active_tid = -1;
        }
    }
    double measured_util = (busy_us + idle_us > 0) ? ((double)busy_us / (double)(busy_us + idle_us)) : 0.0;
    double theoretical_util = 0.0;
    for (int t = 0; t < NUM_PERIODIC_TASKS; ++t) {
        theoretical_util += (double)cfg->exec_ticks[t] / (double)cfg->periods[t];
    }

    FILE *fs = fopen(path_summary, "w");
    if (!fs) return -1;
    fprintf(fs, "run_id,policy,util_label,iters_per_tick,measured_tick_us,theoretical_util,measured_busy_util,busy_us,idle_us,dropped_trace_events,task_name,period_ticks,priority,target_exec_ticks,releases,misses,miss_rate,min_resp_ticks,mean_resp_ticks,p95_resp_ticks,max_resp_ticks,jitter_range_ticks,jitter_std_ticks,mean_cpu_exec_us,std_cpu_exec_us\n");

    if (cfg->verbose) {
        printf("\n=== Run Summary: %s (policy=%s, util=%s, theoretical_U=%.1f%%, measured_busy=%.1f%%, tick=%.1fus) ===\n",
               cfg->run_id, policy_name(cfg->policy), cfg->util_label,
               theoretical_util * 100.0, measured_util * 100.0, cfg->measured_tick_us);
        printf("%-5s %6s %5s %5s %8s %7s %8s %8s %8s %8s %8s %10s\n",
               "Task", "Period", "Prio", "Exec", "Releases", "Misses", "MissRate",
               "MeanR(t)", "P95R(t)", "MaxR(t)", "JitRng", "MeanCPU(ms)");
    }

    for (int t = 0; t < NUM_PERIODIC_TASKS; ++t) {
        long resp_buf[MAX_JOB_RECORDS];
        double cpu_buf[MAX_JOB_RECORDS];
        size_t n = 0;
        size_t misses = 0;
        double sum_resp = 0.0;
        double sum_cpu = 0.0;

        for (size_t i = 0; i < job_count; ++i) {
            if (jobs[i].task_id == t) {
                resp_buf[n] = jobs[i].response_ticks;
                cpu_buf[n] = (double)jobs[i].cpu_exec_us;
                sum_resp += (double)jobs[i].response_ticks;
                sum_cpu += (double)jobs[i].cpu_exec_us;
                if (jobs[i].deadline_missed) misses++;
                n++;
            }
        }

        long min_r = 0, max_r = 0, p95_r = 0, jit_rng = 0;
        double mean_r = 0.0, std_r = 0.0, mean_cpu = 0.0, std_cpu = 0.0, miss_rate = 0.0;

        if (n > 0) {
            qsort(resp_buf, n, sizeof(long), cmp_long);
            min_r = resp_buf[0];
            max_r = resp_buf[n - 1];
            size_t p95_idx = (size_t)ceil(0.95 * (double)n);
            if (p95_idx > 0) p95_idx -= 1;
            if (p95_idx >= n) p95_idx = n - 1;
            p95_r = resp_buf[p95_idx];
            jit_rng = max_r - min_r;
            mean_r = sum_resp / (double)n;
            mean_cpu = sum_cpu / (double)n;
            miss_rate = (double)misses / (double)n;

            double var_r = 0.0, var_cpu = 0.0;
            for (size_t k = 0; k < n; ++k) {
                double dr = (double)resp_buf[k] - mean_r;
                var_r += dr * dr;
                double dc = cpu_buf[k] - mean_cpu;
                var_cpu += dc * dc;
            }
            std_r = sqrt(var_r / (double)n);
            std_cpu = sqrt(var_cpu / (double)n);
        }

        fprintf(fs, "%s,%s,%s,%llu,%.2f,%.4f,%.4f,%lld,%lld,%zu,%s,%lu,%lu,%lu,%zu,%zu,%.4f,%ld,%.2f,%ld,%ld,%ld,%.2f,%.2f,%.2f\n",
                cfg->run_id, policy_name(cfg->policy), cfg->util_label,
                (unsigned long long)cfg->iters_per_tick, cfg->measured_tick_us,
                theoretical_util, measured_util, (long long)busy_us, (long long)idle_us,
                trace_get_dropped_events(),
                kTaskNames[t], cfg->periods[t], cfg->priorities[t], cfg->exec_ticks[t],
                n, misses, miss_rate, min_r, mean_r, p95_r, max_r, jit_rng, std_r,
                mean_cpu, std_cpu);

        if (cfg->verbose) {
            printf("%-5s %6lu %5lu %5lu %8zu %7zu %7.1f%% %8.2f %8ld %8ld %8ld %10.2f\n",
                   kTaskNames[t], cfg->periods[t], cfg->priorities[t], cfg->exec_ticks[t],
                   n, misses, miss_rate * 100.0, mean_r, p95_r, max_r, jit_rng, mean_cpu / 1000.0);
        }
    }
    fclose(fs);
    return 0;
}

static void apply_defaults(SimConfig_t *cfg) {
    memset(cfg, 0, sizeof(*cfg));
    cfg->policy = POLICY_RMS;
    snprintf(cfg->util_label, sizeof(cfg->util_label), "medium");
    snprintf(cfg->run_id, sizeof(cfg->run_id), "medium_rms");
    snprintf(cfg->out_dir, sizeof(cfg->out_dir), "results/raw");
    cfg->periods[0] = 50;
    cfg->periods[1] = 100;
    cfg->periods[2] = 200;
    cfg->exec_ticks[0] = 12;
    cfg->exec_ticks[1] = 24;
    cfg->exec_ticks[2] = 40;
    cfg->horizon_ticks = 20000;
    cfg->start_tick = 20;
    cfg->iters_per_tick = 0;
    cfg->calibrate_only = 0;
    cfg->verbose = 1;
}

static void apply_util_preset(SimConfig_t *cfg, const char *util) {
    snprintf(cfg->util_label, sizeof(cfg->util_label), "%s", util);
    if (strcmp(util, "low") == 0) {
        cfg->exec_ticks[0] = 6;   /* 12% */
        cfg->exec_ticks[1] = 12;  /* 12% */
        cfg->exec_ticks[2] = 22;  /* 11% -> 35% */
    } else if (strcmp(util, "medium") == 0) {
        cfg->exec_ticks[0] = 12;  /* 24% */
        cfg->exec_ticks[1] = 24;  /* 24% */
        cfg->exec_ticks[2] = 40;  /* 20% -> 68% */
    } else if (strcmp(util, "high") == 0) {
        cfg->exec_ticks[0] = 16;  /* 32% */
        cfg->exec_ticks[1] = 30;  /* 30% */
        cfg->exec_ticks[2] = 60;  /* 30% -> 92% */
    } else {
        fprintf(stderr, "Unknown util preset '%s' (use low|medium|high)\n", util);
        exit(1);
    }
}

static void apply_priorities(SimConfig_t *cfg) {
    if (cfg->policy == POLICY_RMS) {
        cfg->priorities[0] = 4;
        cfg->priorities[1] = 3;
        cfg->priorities[2] = 2;
    } else if (cfg->policy == POLICY_INVERTED) {
        cfg->priorities[0] = 2;
        cfg->priorities[1] = 3;
        cfg->priorities[2] = 4;
    } else if (cfg->policy == POLICY_EQUAL) {
        cfg->priorities[0] = 3;
        cfg->priorities[1] = 3;
        cfg->priorities[2] = 3;
    }
}

static void print_usage(const char *prog) {
    printf("Usage: %s [options]\n"
           "  --policy rms|inverted|equal|custom  Priority ordering (default: rms)\n"
           "  --util low|medium|high              Utilization preset (default: medium)\n"
           "  --c1 N --c2 N --c3 N                Custom execution ticks\n"
           "  --p1 N --p2 N --p3 N                Custom periods in ticks (default: 50,100,200)\n"
           "  --prio1 N --prio2 N --prio3 N       Custom task priorities (1..6)\n"
           "  --horizon-ticks N                   Simulation horizon in ticks (default: 20000)\n"
           "  --iters-per-tick N                  Fixed calibration work units per tick (0=auto)\n"
           "  --out-dir PATH                      Output directory (default: results/raw)\n"
           "  --run-id NAME                       Run identifier prefix\n"
           "  --calibrate-only                    Run calibration and print constants\n"
           "  --quiet                             Reduce console output\n", prog);
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);   /* line-buffered, so a piped log (web UI) is live */
    apply_defaults(&g_cfg);
    int custom_prio = 0;

    for (int i = 1; i < argc; ++i) {
        if (strcmp(argv[i], "--policy") == 0 && i + 1 < argc) {
            const char *val = argv[++i];
            if (strcmp(val, "rms") == 0) g_cfg.policy = POLICY_RMS;
            else if (strcmp(val, "inverted") == 0) g_cfg.policy = POLICY_INVERTED;
            else if (strcmp(val, "equal") == 0) g_cfg.policy = POLICY_EQUAL;
            else if (strcmp(val, "custom") == 0) g_cfg.policy = POLICY_CUSTOM;
            else { fprintf(stderr, "Invalid policy: %s\n", val); return 1; }
        } else if (strcmp(argv[i], "--util") == 0 && i + 1 < argc) {
            apply_util_preset(&g_cfg, argv[++i]);
        } else if (strcmp(argv[i], "--c1") == 0 && i + 1 < argc) {
            g_cfg.exec_ticks[0] = strtoul(argv[++i], NULL, 10);
            snprintf(g_cfg.util_label, sizeof(g_cfg.util_label), "custom");
        } else if (strcmp(argv[i], "--c2") == 0 && i + 1 < argc) {
            g_cfg.exec_ticks[1] = strtoul(argv[++i], NULL, 10);
            snprintf(g_cfg.util_label, sizeof(g_cfg.util_label), "custom");
        } else if (strcmp(argv[i], "--c3") == 0 && i + 1 < argc) {
            g_cfg.exec_ticks[2] = strtoul(argv[++i], NULL, 10);
            snprintf(g_cfg.util_label, sizeof(g_cfg.util_label), "custom");
        } else if (strcmp(argv[i], "--p1") == 0 && i + 1 < argc) {
            g_cfg.periods[0] = strtoul(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--p2") == 0 && i + 1 < argc) {
            g_cfg.periods[1] = strtoul(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--p3") == 0 && i + 1 < argc) {
            g_cfg.periods[2] = strtoul(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--prio1") == 0 && i + 1 < argc) {
            g_cfg.priorities[0] = strtoul(argv[++i], NULL, 10);
            g_cfg.policy = POLICY_CUSTOM;
            custom_prio = 1;
        } else if (strcmp(argv[i], "--prio2") == 0 && i + 1 < argc) {
            g_cfg.priorities[1] = strtoul(argv[++i], NULL, 10);
            g_cfg.policy = POLICY_CUSTOM;
            custom_prio = 1;
        } else if (strcmp(argv[i], "--prio3") == 0 && i + 1 < argc) {
            g_cfg.priorities[2] = strtoul(argv[++i], NULL, 10);
            g_cfg.policy = POLICY_CUSTOM;
            custom_prio = 1;
        } else if (strcmp(argv[i], "--horizon-ticks") == 0 && i + 1 < argc) {
            g_cfg.horizon_ticks = strtoul(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--iters-per-tick") == 0 && i + 1 < argc) {
            g_cfg.iters_per_tick = strtoull(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--out-dir") == 0 && i + 1 < argc) {
            snprintf(g_cfg.out_dir, sizeof(g_cfg.out_dir), "%s", argv[++i]);
        } else if (strcmp(argv[i], "--run-id") == 0 && i + 1 < argc) {
            snprintf(g_cfg.run_id, sizeof(g_cfg.run_id), "%s", argv[++i]);
        } else if (strcmp(argv[i], "--calibrate-only") == 0) {
            g_cfg.calibrate_only = 1;
        } else if (strcmp(argv[i], "--quiet") == 0) {
            g_cfg.verbose = 0;
        } else if (strcmp(argv[i], "--help") == 0 || strcmp(argv[i], "-h") == 0) {
            print_usage(argv[0]);
            return 0;
        } else {
            fprintf(stderr, "Unknown option: %s\n", argv[i]);
            print_usage(argv[0]);
            return 1;
        }
    }

    if (!custom_prio) {
        apply_priorities(&g_cfg);
    } else {
        for (int t = 0; t < NUM_PERIODIC_TASKS; ++t) {
            if (g_cfg.priorities[t] < 1) g_cfg.priorities[t] = 1;
            if (g_cfg.priorities[t] >= configMAX_PRIORITIES - 1) g_cfg.priorities[t] = configMAX_PRIORITIES - 2;
        }
    }
    calibrate_cpu(&g_cfg);

    if (g_cfg.calibrate_only) {
        printf("iters_per_us=%.2f\nmeasured_tick_us=%.2f\niters_per_tick=%llu\n",
               g_cfg.iters_per_us, g_cfg.measured_tick_us,
               (unsigned long long)g_cfg.iters_per_tick);
        return 0;
    }

    if (g_cfg.verbose) {
        printf("Starting FreeRTOS simulation [%s]: policy=%s, util=%s, horizon=%lu ticks, iters_per_tick=%llu (tick=%.1f us)\n",
               g_cfg.run_id, policy_name(g_cfg.policy), g_cfg.util_label,
               g_cfg.horizon_ticks, (unsigned long long)g_cfg.iters_per_tick, g_cfg.measured_tick_us);
        fflush(stdout);
    }

    trace_init(sim_now_ns(), g_cfg.start_tick);
    g_done_sem = xSemaphoreCreateCounting(NUM_PERIODIC_TASKS, 0);
    configASSERT(g_done_sem != NULL);

    TaskHandle_t coord_handle = NULL;
    BaseType_t rc = xTaskCreate(vCoordinatorTask, "COORD", configMINIMAL_STACK_SIZE * 2,
                                NULL, (UBaseType_t)(configMAX_PRIORITIES - 1), &coord_handle);
    configASSERT(rc == pdPASS);
    trace_register_task(TASK_ID_COORD, coord_handle);

    for (int t = 0; t < NUM_PERIODIC_TASKS; ++t) {
        g_task_params[t].task_id = t;
        g_task_params[t].period_ticks = g_cfg.periods[t];
        g_task_params[t].exec_ticks = g_cfg.exec_ticks[t];
        g_task_params[t].priority = g_cfg.priorities[t];
        g_task_params[t].target_releases = (uint32_t)(g_cfg.horizon_ticks / g_cfg.periods[t]);
        if (g_task_params[t].target_releases == 0) g_task_params[t].target_releases = 1;
        g_task_params[t].work_units = g_cfg.iters_per_tick * (uint64_t)g_cfg.exec_ticks[t];
        g_task_params[t].start_tick = g_cfg.start_tick;

        rc = xTaskCreate(vPeriodicTask, kTaskNames[t], configMINIMAL_STACK_SIZE * 2,
                         &g_task_params[t], (UBaseType_t)g_cfg.priorities[t], &g_task_handles[t]);
        configASSERT(rc == pdPASS);
        trace_register_task(t, g_task_handles[t]);
    }

    vTaskStartScheduler();

    if (write_outputs(&g_cfg) != 0) {
        fprintf(stderr, "Error writing output files\n");
        return 1;
    }

    return 0;
}
