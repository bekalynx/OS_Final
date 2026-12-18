#ifndef SIM_CONFIG_H
#define SIM_CONFIG_H

#include <stdint.h>
#include <stddef.h>

#define NUM_PERIODIC_TASKS 3
#define MAX_JOB_RECORDS    4096
#define MAX_TRACE_EVENTS   262144

typedef enum {
    POLICY_RMS = 0,
    POLICY_INVERTED = 1,
    POLICY_EQUAL = 2,
    POLICY_CUSTOM = 3
} SchedPolicy_t;

typedef enum {
    TASK_ID_T1 = 0,
    TASK_ID_T2 = 1,
    TASK_ID_T3 = 2,
    TASK_ID_IDLE = 3,
    TASK_ID_COORD = 4,
    TASK_ID_UNKNOWN = 5
} SimTaskId_t;

typedef struct {
    int task_id;
    uint32_t job_idx;
    unsigned long period_ticks;
    unsigned long priority;
    unsigned long target_exec_ticks;
    uint64_t work_units;
    unsigned long nominal_release_tick;
    unsigned long actual_start_tick;
    unsigned long completion_tick;
    unsigned long deadline_tick;
    long response_ticks;
    long release_lateness_ticks;
    int deadline_missed;
    int64_t actual_start_us;
    int64_t completion_us;
    int64_t response_us;
    int64_t cpu_exec_us;
} JobRecord_t;

typedef struct {
    unsigned long tick;
    int64_t time_us;
    int task_id;
    int event_type; /* 1 = SWITCH_IN, 0 = SWITCH_OUT */
} TraceEvent_t;

typedef struct {
    SchedPolicy_t policy;
    char util_label[32];
    char run_id[64];
    char out_dir[256];
    unsigned long periods[NUM_PERIODIC_TASKS];
    unsigned long exec_ticks[NUM_PERIODIC_TASKS];
    unsigned long priorities[NUM_PERIODIC_TASKS];
    unsigned long horizon_ticks;
    unsigned long start_tick;
    uint64_t iters_per_tick;
    double measured_tick_us;
    double iters_per_us;
    int calibrate_only;
    int verbose;
} SimConfig_t;

void trace_init(uint64_t origin_ns, unsigned long start_tick);
void trace_set_origin_ns(uint64_t origin_ns);
uint64_t trace_get_origin_ns(void);
void trace_register_task(int task_id, const void *handle);
void trace_set_enabled(int enabled);
void trace_record_job(const JobRecord_t *rec);
size_t trace_get_job_count(void);
const JobRecord_t *trace_get_jobs(void);
size_t trace_get_event_count(void);
const TraceEvent_t *trace_get_events(void);
size_t trace_get_dropped_events(void);

uint64_t sim_now_ns(void);
uint64_t sim_thread_cpu_ns(void);

#endif /* SIM_CONFIG_H */
