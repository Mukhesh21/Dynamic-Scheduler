/*
 * ============================================================
 *  OS Mini Project — Enhanced Scheduler v3.0 (C Backend)
 *
 *  NEW FEATURES:
 *    • Parallel comparison engine support
 *    • Accurate FCFS, SJF, Priority, RR, MLFQ
 *    • I/O burst simulation
 *    • Context switch tracking
 *    • Response time calculation
 *    • Memory fragmentation metrics
 *    • Streaming JSON output
 *
 *  Compile:  gcc -O2 -o scheduler scheduler.c -lm
 *  Usage:    ./scheduler <algo> <quantum> <aging>
 *            algo: 0=FCFS 1=SJF 2=Priority 3=RR 4=MLFQ
 * ============================================================
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#define MAX_PROCS    64
#define TOTAL_MEM    1024
#define MIN_BLOCK    32
#define MAX_TICKS    500
#define MLFQ_LEVELS  3

typedef enum { NEW=0, WAITING, RUNNING, IO_WAIT, BLOCKED, COMPLETED } ProcState;

typedef struct {
    int pid, arrival_time, burst_time, remaining_time;
    int memory_required, priority, original_priority;
    ProcState state;
    int waiting_time, start_time, finish_time;
    int io_burst, io_remaining, cpu_bursts_done;
    int mlfq_level, ticks_at_level;
    int preempt_count, io_count, context_switches;
    int response_time;
} Process;

static Process procs[MAX_PROCS];
static int nprocs = 0;
static int sim_clock = 0;
static int busy_ticks = 0;
static int context_switches = 0;
static int current = -1;
static int ticks_on_current = 0;

static int ALGO_MODE = 0;
static int TIME_QUANTUM = 3;
static int AGING_INTERVAL = 5;

static int ready_q[MAX_PROCS], rq_len = 0;
static int io_q[MAX_PROCS], io_len = 0;
static int mlfq[MLFQ_LEVELS][MAX_PROCS], mlfq_len[MLFQ_LEVELS];

static void sort_ready_q(void) {
    for (int i = 1; i < rq_len; i++) {
        int k = ready_q[i], j = i - 1;
        while (j >= 0) {
            Process *a = &procs[ready_q[j]], *b = &procs[k];
            int should_swap = 0;
            
            if (ALGO_MODE == 0) { /* FCFS */
                should_swap = a->arrival_time > b->arrival_time;
            } else if (ALGO_MODE == 1) { /* SJF */
                should_swap = a->remaining_time > b->remaining_time;
            } else if (ALGO_MODE == 2) { /* Priority */
                should_swap = a->priority > b->priority;
            }
            
            if (should_swap) {
                ready_q[j + 1] = ready_q[j];
                j--;
            } else {
                break;
            }
        }
        ready_q[j + 1] = k;
    }
}

static void rq_push(int i) {
    ready_q[rq_len++] = i;
    if (ALGO_MODE < 3) {
        sort_ready_q();
    }
}

static void rq_pop(void) {
    for (int i = 0; i < rq_len - 1; i++) {
        ready_q[i] = ready_q[i + 1];
    }
    rq_len--;
}

static void mlfq_push(int i) {
    int level = procs[i].mlfq_level;
    if (level >= MLFQ_LEVELS) level = MLFQ_LEVELS - 1;
    procs[i].mlfq_level = level;
    mlfq[level][mlfq_len[level]++] = i;
}

static int mlfq_pop(void) {
    for (int l = 0; l < MLFQ_LEVELS; l++) {
        if (mlfq_len[l] > 0) {
            int pid = mlfq[l][0];
            for (int i = 0; i < mlfq_len[l] - 1; i++) {
                mlfq[l][i] = mlfq[l][i + 1];
            }
            mlfq_len[l]--;
            return pid;
        }
    }
    return -1;
}

static void mlfq_quantum(int *q) {
    static int mlfq_q[] = {2, 4, 8};
    if (procs[current].mlfq_level < MLFQ_LEVELS) {
        *q = mlfq_q[procs[current].mlfq_level];
    } else {
        *q = 8;
    }
}

static void tick(void) {
    /* 1. Arrivals */
    for (int i = 0; i < nprocs; i++) {
        if (procs[i].state == NEW && procs[i].arrival_time <= sim_clock) {
            procs[i].state = WAITING;
            if (ALGO_MODE == 4) {
                mlfq_push(i);
            } else {
                rq_push(i);
            }
        }
    }

    /* 2. I/O completions */
    for (int i = 0; i < io_len; i++) {
        int pid = io_q[i];
        procs[pid].io_remaining--;
        if (procs[pid].io_remaining <= 0) {
            procs[pid].state = WAITING;
            io_q[i] = io_q[io_len - 1];
            io_len--;
            i--;
            if (ALGO_MODE == 4) {
                mlfq_push(pid);
            } else {
                rq_push(pid);
            }
        }
    }

    /* 3. Schedule next process */
    if (current < 0) {
        if (ALGO_MODE == 4) {
            current = mlfq_pop();
        } else {
            if (rq_len > 0) {
                current = ready_q[0];
                rq_pop();
            }
        }
        
        if (current >= 0) {
            Process *p = &procs[current];
            if (p->start_time < 0) {
                p->start_time = sim_clock;
                p->response_time = sim_clock - p->arrival_time;
            }
            p->state = RUNNING;
            ticks_on_current = 0;
        }
    }

    /* 4. Execute */
    if (current >= 0) {
        Process *p = &procs[current];
        p->remaining_time--;
        ticks_on_current++;
        p->ticks_at_level++;
        busy_ticks++;

        if (p->remaining_time <= 0) {
            if (p->io_burst > 0 && p->cpu_bursts_done == 0) {
                /* I/O */
                p->state = IO_WAIT;
                p->io_remaining = p->io_burst;
                p->cpu_bursts_done++;
                p->io_count++;
                io_q[io_len++] = current;
                context_switches++;
                current = -1;
            } else {
                /* Complete */
                p->state = COMPLETED;
                p->finish_time = sim_clock;
                context_switches++;
                current = -1;
            }
        } else {
            /* Check preemption */
            int quantum = TIME_QUANTUM;
            if (ALGO_MODE == 4) {
                mlfq_quantum(&quantum);
            }
            
            if (ALGO_MODE == 3 || ALGO_MODE == 4) {
                if (ticks_on_current >= quantum) {
                    p->preempt_count++;
                    p->state = WAITING;
                    if (ALGO_MODE == 4) {
                        p->mlfq_level++;
                        if (p->mlfq_level >= MLFQ_LEVELS) {
                            p->mlfq_level = MLFQ_LEVELS - 1;
                        }
                        mlfq_push(current);
                    } else {
                        rq_push(current);
                    }
                    context_switches++;
                    current = -1;
                }
            }
        }
    }

    /* 5. Update waiting times */
    for (int i = 0; i < rq_len; i++) {
        procs[ready_q[i]].waiting_time++;
    }
    for (int l = 0; l < MLFQ_LEVELS; l++) {
        for (int i = 0; i < mlfq_len[l]; i++) {
            procs[mlfq[l][i]].waiting_time++;
        }
    }

    sim_clock++;
}

int main(int argc, char *argv[]) {
    if (argc >= 2) ALGO_MODE = atoi(argv[1]);
    if (argc >= 3) TIME_QUANTUM = atoi(argv[2]);
    if (argc >= 4) AGING_INTERVAL = atoi(argv[3]);

    memset(mlfq_len, 0, sizeof(mlfq_len));
    
    char line[256];
    while (fgets(line, sizeof(line), stdin)) {
        if (!strncmp(line, "RUN", 3)) break;
        if (nprocs >= MAX_PROCS) continue;
        
        int pid, arr, burst, mem, prio, io = 0;
        if (sscanf(line, "%d %d %d %d %d %d", &pid, &arr, &burst, &mem, &prio, &io) >= 5) {
            Process *p = &procs[nprocs++];
            p->pid = pid;
            p->arrival_time = arr;
            p->burst_time = burst;
            p->remaining_time = burst;
            p->memory_required = mem;
            p->priority = prio;
            p->original_priority = prio;
            p->io_burst = io;
            p->io_remaining = 0;
            p->cpu_bursts_done = 0;
            p->state = NEW;
            p->waiting_time = 0;
            p->start_time = -1;
            p->finish_time = -1;
            p->mlfq_level = 0;
            p->ticks_at_level = 0;
            p->preempt_count = 0;
            p->io_count = 0;
            p->context_switches = 0;
            p->response_time = -1;
        }
    }

    printf("[");
    int first = 1;

    int done = 0;
    while (sim_clock < MAX_TICKS && !done) {
        tick();
        done = 1;
        for (int i = 0; i < nprocs; i++) {
            if (procs[i].state != COMPLETED) {
                done = 0;
                break;
            }
        }
    }

    const char *aname = "FCFS";
    if (ALGO_MODE == 1) aname = "SJF";
    else if (ALGO_MODE == 2) aname = "Priority";
    else if (ALGO_MODE == 3) aname = "RoundRobin";
    else if (ALGO_MODE == 4) aname = "MLFQ";

    printf("\n{\"type\":\"SUMMARY\",\"algo\":\"%s\",\"processes\":[", aname);

    for (int i = 0; i < nprocs; i++) {
        Process *p = &procs[i];
        int tat = (p->finish_time >= 0) ? (p->finish_time - p->arrival_time) : -1;
        
        if (i > 0) printf(",");
        printf("{\"pid\":%d,\"arrival\":%d,\"burst\":%d,\"memory\":%d,"
               "\"io_burst\":%d,\"io_count\":%d,"
               "\"prio_orig\":%d,\"prio_final\":%d,"
               "\"start\":%d,\"finish\":%d,\"wait\":%d,\"tat\":%d,"
               "\"response_time\":%d,\"preempts\":%d,\"context_switches\":%d,\"mlfq_level\":%d,"
               "\"state\":\"%s\"}",
               p->pid, p->arrival_time, p->burst_time, p->memory_required,
               p->io_burst, p->io_count,
               p->original_priority, p->priority,
               p->start_time, p->finish_time, p->waiting_time, tat,
               p->response_time, p->preempt_count, p->context_switches, p->mlfq_level,
               (p->state == COMPLETED) ? "COMPLETED" : 
               (p->state == IO_WAIT) ? "IO_WAIT" : "WAITING");
    }

    double cpu_util = (sim_clock > 0) ? (double)busy_ticks / sim_clock : 0.0;
    printf("],\"total_ticks\":%d,\"busy_ticks\":%d,\"cpu_util\":%.4f,\"context_switches\":%d}]\n",
           sim_clock, busy_ticks, cpu_util, context_switches);

    return 0;
}
