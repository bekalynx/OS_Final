#define _POSIX_C_SOURCE 200809L
#include "sim_config.h"

#include <string.h>
#include <time.h>

static JobRecord_t g_jobs[MAX_JOB_RECORDS];
static size_t g_job_count = 0;

static TraceEvent_t g_events[MAX_TRACE_EVENTS];
static size_t g_event_count = 0;
static size_t g_dropped_events = 0;

static const void *g_task_handles[TASK_ID_UNKNOWN] = { NULL };
static uint64_t g_origin_ns = 0;
static unsigned long g_start_tick = 0;
static volatile int g_trace_enabled = 0;

uint64_t sim_now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

uint64_t sim_thread_cpu_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

void trace_init(uint64_t origin_ns, unsigned long start_tick) {
    memset(g_jobs, 0, sizeof(g_jobs));
    memset(g_events, 0, sizeof(g_events));
    memset((void *)g_task_handles, 0, sizeof(g_task_handles));
    __atomic_store_n(&g_job_count, 0, __ATOMIC_SEQ_CST);
    __atomic_store_n(&g_event_count, 0, __ATOMIC_SEQ_CST);
    __atomic_store_n(&g_dropped_events, 0, __ATOMIC_SEQ_CST);
    g_origin_ns = origin_ns;
    g_start_tick = start_tick;
    __atomic_store_n(&g_trace_enabled, 1, __ATOMIC_SEQ_CST);
}

void trace_set_origin_ns(uint64_t origin_ns) {
    __atomic_store_n(&g_origin_ns, origin_ns, __ATOMIC_SEQ_CST);
}

uint64_t trace_get_origin_ns(void) {
    return __atomic_load_n(&g_origin_ns, __ATOMIC_SEQ_CST);
}

void trace_register_task(int task_id, const void *handle) {
    if (task_id >= 0 && task_id < TASK_ID_UNKNOWN) {
        g_task_handles[task_id] = handle;
    }
}

void trace_set_enabled(int enabled) {
    __atomic_store_n(&g_trace_enabled, enabled ? 1 : 0, __ATOMIC_SEQ_CST);
}

static int resolve_task_id(const void *pxTCB) {
    for (int i = 0; i < TASK_ID_UNKNOWN; ++i) {
        if (g_task_handles[i] != NULL && g_task_handles[i] == pxTCB) {
            return i;
        }
    }
    return TASK_ID_UNKNOWN;
}

static void record_switch_event(const void *pxTCB, unsigned long ulTick, int event_type) {
    if (__atomic_load_n(&g_trace_enabled, __ATOMIC_RELAXED) == 0) {
        return;
    }
    if (ulTick < g_start_tick) {
        return;
    }
    size_t idx = __atomic_fetch_add(&g_event_count, 1, __ATOMIC_RELAXED);
    if (idx >= MAX_TRACE_EVENTS) {
        __atomic_fetch_add(&g_dropped_events, 1, __ATOMIC_RELAXED);
        return;
    }
    uint64_t now_ns = sim_now_ns();
    g_events[idx].tick = ulTick;
    g_events[idx].time_us = (int64_t)((now_ns >= g_origin_ns) ? (now_ns - g_origin_ns) / 1000ULL : 0);
    g_events[idx].task_id = resolve_task_id(pxTCB);
    g_events[idx].event_type = event_type;
}

void trace_on_task_switched_in(const void *pxTCB, unsigned long ulTick) {
    record_switch_event(pxTCB, ulTick, 1);
}

void trace_on_task_switched_out(const void *pxTCB, unsigned long ulTick) {
    record_switch_event(pxTCB, ulTick, 0);
}

void trace_record_job(const JobRecord_t *rec) {
    size_t idx = __atomic_fetch_add(&g_job_count, 1, __ATOMIC_RELAXED);
    if (idx < MAX_JOB_RECORDS) {
        g_jobs[idx] = *rec;
    }
}

size_t trace_get_job_count(void) {
    size_t count = __atomic_load_n(&g_job_count, __ATOMIC_SEQ_CST);
    return count < MAX_JOB_RECORDS ? count : MAX_JOB_RECORDS;
}

const JobRecord_t *trace_get_jobs(void) {
    return g_jobs;
}

size_t trace_get_event_count(void) {
    size_t count = __atomic_load_n(&g_event_count, __ATOMIC_SEQ_CST);
    return count < MAX_TRACE_EVENTS ? count : MAX_TRACE_EVENTS;
}

const TraceEvent_t *trace_get_events(void) {
    return g_events;
}

size_t trace_get_dropped_events(void) {
    return __atomic_load_n(&g_dropped_events, __ATOMIC_SEQ_CST);
}
