"""
OS Mini Project: Enhanced Scheduler v2.0
=========================================
Python bridge + pure-Python fallback simulator.

NEW in v2:
  • MLFQ support (3 queues, doubling quantums)
  • I/O burst simulation (IO_WAIT state)
  • Priority Inversion detection + Priority Inheritance
  • Mutex simulation
  • Internal + external fragmentation metrics
  • Bug fix: duplicate RUN event removed from Python scheduler
  • Bug fix: stdarg.h portability fix applied to C backend usage
  • Algorithm selector: FCFS / SJF / Priority / RR / MLFQ

NEW in v2.1 (psutil integration):
  • /real-processes  — reads actual running OS processes from your computer
  • /system-stats    — live CPU %, RAM %, process count, top 5 CPU hogs
  • /compare         — simulate real processes and compare predicted vs actual
  • Automatic mapping: real memory → buddy-system blocks, nice → priority

Usage:
    python simulator.py                     # demo CLI run
    python simulator.py --serve [--port N]  # HTTP API server
"""

import math
import json
import subprocess
import sys
import os
import threading
from collections import defaultdict
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# psutil for real computer process integration
try:
    import psutil
    PSUTIL_AVAILABLE = True
except ImportError:
    PSUTIL_AVAILABLE = False


# ─────────────────────────────────────────────
#  PROCESS
# ─────────────────────────────────────────────

class Process:
    STATES = ("NEW", "WAITING", "RUNNING", "IO_WAIT", "BLOCKED", "COMPLETED")

    def __init__(self, pid, arrival_time, burst_time, memory_required,
                 priority=5, io_burst=0):
        self.pid              = pid
        self.arrival_time     = arrival_time
        self.burst_time       = burst_time
        self.remaining_time   = burst_time
        self.memory_required  = memory_required
        self.priority         = priority
        self.original_priority= priority
        self.inherited_priority = 0
        self.io_burst         = io_burst
        self.io_remaining     = 0
        self.cpu_bursts_done  = 0
        self.state            = "NEW"
        self.waiting_time     = 0
        self.start_time       = None
        self.finish_time      = None
        self.memory_block     = None
        self.mlfq_level       = 0
        self.ticks_at_level   = 0
        self.holding_mutex    = -1
        self.waiting_mutex    = -1
        self.preempt_count    = 0
        self.io_count         = 0
        self.aging_boosts     = 0

    @property
    def turnaround_time(self):
        if self.finish_time is None:
            return None
        return self.finish_time - self.arrival_time

    def to_dict(self):
        return {
            "pid":            self.pid,
            "arrival":        self.arrival_time,
            "burst":          self.burst_time,
            "memory":         self.memory_required,
            "io_burst":       self.io_burst,
            "io_count":       self.io_count,
            "priority_orig":  self.original_priority,
            "priority_final": self.priority,
            "start":          self.start_time,
            "finish":         self.finish_time,
            "waiting":        self.waiting_time,
            "turnaround":     self.turnaround_time,
            "preempts":       self.preempt_count,
            "aging_boosts":   self.aging_boosts,
            "mlfq_level":     self.mlfq_level,
            "state":          self.state,
        }


# ─────────────────────────────────────────────
#  BUDDY MEMORY MANAGER
# ─────────────────────────────────────────────

class BuddyMemoryManager:
    def __init__(self, total_memory=1024):
        self.total_memory = 2 ** math.ceil(math.log2(total_memory))
        self.min_block    = 32
        self.free_lists   = defaultdict(list)
        self.free_lists[self.total_memory].append(0)
        self.allocations  = {}   # addr → allocated_size
        self.actual_req   = {}   # addr → requested_size
        self.log          = []

    def _next_pow2(self, n):
        return max(self.min_block, 2 ** math.ceil(math.log2(max(n, 1))))

    def _buddy_of(self, addr, size):
        return addr ^ size

    @property
    def internal_fragmentation(self):
        return sum(self.allocations[a] - self.actual_req[a] for a in self.allocations)

    @property
    def external_fragmentation(self):
        total_free = sum(k * len(v) for k, v in self.free_lists.items())
        largest    = max((k for k, v in self.free_lists.items() if v), default=0)
        return total_free - largest

    def allocate(self, size):
        needed = self._next_pow2(size)
        block_size = needed
        while block_size <= self.total_memory:
            if self.free_lists[block_size]:
                addr = self.free_lists[block_size].pop(0)
                while block_size > needed:
                    block_size //= 2
                    buddy = addr + block_size
                    self.free_lists[block_size].append(buddy)
                    self.free_lists[block_size].sort()
                    self.log.append({"action": "split", "addr": addr,
                                     "from": block_size*2, "to": block_size, "buddy": buddy})
                self.allocations[addr] = needed
                self.actual_req[addr]  = size
                self.log.append({"action": "alloc", "size": needed, "addr": addr})
                return addr
            block_size *= 2
        self.log.append({"action": "fail", "size": needed})
        return None

    def free(self, addr):
        if addr not in self.allocations:
            return False
        size = self.allocations.pop(addr)
        self.actual_req.pop(addr, None)
        self.log.append({"action": "free", "size": size, "addr": addr})
        while size < self.total_memory:
            buddy = self._buddy_of(addr, size)
            if buddy in self.free_lists[size]:
                self.free_lists[size].remove(buddy)
                addr  = min(addr, buddy)
                size *= 2
                self.log.append({"action": "merge", "size": size, "addr": addr})
            else:
                break
        self.free_lists[size].append(addr)
        self.free_lists[size].sort()
        return True

    def snapshot(self):
        free_units = sum(k * len(v) for k, v in self.free_lists.items())
        used_units = sum(self.allocations.values())
        return {
            "total":            self.total_memory,
            "free_blocks":      {str(k): v for k, v in self.free_lists.items() if v},
            "allocations":      dict(self.allocations),
            "free_units":       free_units,
            "used_units":       used_units,
            "internal_frag":    self.internal_fragmentation,
            "external_frag":    self.external_fragmentation,
        }

    def drain_log(self):
        log, self.log = self.log, []
        return log


# ─────────────────────────────────────────────
#  MUTEX
# ─────────────────────────────────────────────

class Mutex:
    def __init__(self, mid):
        self.mid     = mid
        self.holder  = None  # Process or None
        self.waiters = []    # list of Process

    def try_acquire(self, proc, scheduler):
        if self.holder is None:
            self.holder = proc
            proc.holding_mutex = self.mid
            scheduler._log("MUTEX", f"[T={scheduler.clock}] P{proc.pid} acquired mutex {self.mid}")
            scheduler.timeline.append({
                "tick": scheduler.clock, "event": "MUTEX",
                "pid": proc.pid, "action": "acquire", "mutex": self.mid
            })
            return True

        # Check priority inversion
        if self.holder.priority > proc.priority:
            old_prio = self.holder.priority
            self.holder.inherited_priority = old_prio
            self.holder.priority = proc.priority
            scheduler.inversions += 1
            scheduler._log("PRIORITY_INVERSION",
                f"[T={scheduler.clock}] PRIORITY INVERSION: P{proc.pid}(prio={proc.priority}) "
                f"blocked by P{self.holder.pid}(prio={old_prio}) → inheritance applied")
            scheduler.timeline.append({
                "tick": scheduler.clock, "event": "PRIORITY_INVERSION",
                "high_pid": proc.pid, "high_prio": proc.priority,
                "low_pid": self.holder.pid, "old_prio": old_prio,
                "inherited_prio": proc.priority
            })

        proc.waiting_mutex = self.mid
        proc.state = "BLOCKED"
        self.waiters.append(proc)
        scheduler._log("MUTEX", f"[T={scheduler.clock}] P{proc.pid} blocked on mutex {self.mid}")
        return False

    def release(self, proc, scheduler):
        if self.holder is not proc:
            return
        if proc.inherited_priority:
            proc.priority = proc.original_priority
            proc.inherited_priority = 0
        proc.holding_mutex = -1
        self.holder = None
        scheduler.timeline.append({
            "tick": scheduler.clock, "event": "MUTEX",
            "pid": proc.pid, "action": "release", "mutex": self.mid
        })
        if self.waiters:
            best = min(self.waiters, key=lambda p: p.priority)
            self.waiters.remove(best)
            self.holder = best
            best.holding_mutex = self.mid
            best.waiting_mutex = -1
            best.state = "WAITING"
            if proc in scheduler.blocked:
                scheduler.blocked.remove(best)
            if scheduler.algo == "MLFQ":
                scheduler._mlfq_push(best, 0)
            else:
                scheduler.ready_queue.append(best)
                scheduler._sort_ready()
            scheduler.timeline.append({
                "tick": scheduler.clock, "event": "MUTEX",
                "pid": best.pid, "action": "unblock", "mutex": self.mid
            })


# ─────────────────────────────────────────────
#  DYNAMIC SCHEDULER (pure Python fallback)
# ─────────────────────────────────────────────

ALGO_MODES = {
    "FCFS":     lambda p: p.arrival_time,
    "SJF":      lambda p: p.remaining_time,
    "Priority": lambda p: p.priority,
    "RR":       None,
    "MLFQ":     None,
}
MLFQ_QUANTUMS = [2, 4, 8]


class DynamicScheduler:
    def __init__(self, memory_manager, time_quantum=3, aging_interval=5,
                 high_load_threshold=0.80, low_priority_cutoff=8, algo="MLFQ"):
        self.mm                  = memory_manager
        self.time_quantum        = time_quantum
        self.aging_interval      = aging_interval
        self.high_load_threshold = high_load_threshold
        self.low_priority_cutoff = low_priority_cutoff
        self.algo                = algo

        self.all_processes: list[Process] = []
        self.ready_queue:   list[Process] = []
        self.waiting_mem:   list[Process] = []
        self.io_queue:      list[Process] = []
        self.blocked:       list[Process] = []
        self.completed:     list[Process] = []

        # MLFQ queues
        self.mlfq_queues = [[] for _ in range(3)]

        # Mutexes
        self.mutexes = [Mutex(i) for i in range(2)]
        self.inversions = 0

        self.current_process  = None
        self.ticks_on_current = 0
        self.clock            = 0
        self._busy_ticks      = 0
        self._window          = []
        self._window_size     = 20
        self.timeline         = []
        self.eventLog         = []

    def add_process(self, p: Process):
        self.all_processes.append(p)

    def _cpu_utilisation(self):
        if not self._window:
            return 0.0
        return sum(self._window) / len(self._window)

    def _sort_ready(self):
        key = ALGO_MODES.get(self.algo)
        if key:
            self.ready_queue.sort(key=key)

    def _mlfq_push(self, p, level):
        level = min(level, 2)
        p.mlfq_level = level
        self.mlfq_queues[level].append(p)

    def _mlfq_pick(self, high_load):
        for lv, q in enumerate(self.mlfq_queues):
            for i, p in enumerate(q):
                if high_load and p.priority >= self.low_priority_cutoff:
                    continue
                q.pop(i)
                return p
        return None

    def _try_admit(self, p: Process):
        addr = self.mm.allocate(p.memory_required)
        if addr is not None:
            p.memory_block = addr
            p.state = "WAITING"
            if self.algo == "MLFQ":
                self._mlfq_push(p, 0)
            else:
                self.ready_queue.append(p)
                self._sort_ready()
            return True
        p.state = "WAITING"
        self.waiting_mem.append(p)
        return False

    def _retry_waiting_mem(self):
        pending = list(self.waiting_mem)
        self.waiting_mem.clear()
        for p in pending:
            self._try_admit(p)

    def _age_processes(self):
        queues = (self.ready_queue + self.waiting_mem + self.blocked
                  + [p for q in self.mlfq_queues for p in q])
        for p in queues:
            if p.waiting_time > 0 and p.waiting_time % self.aging_interval == 0:
                if p.priority > 1:
                    p.priority -= 1
                    p.aging_boosts += 1
                    self.timeline.append({
                        "tick": self.clock, "event": "AGING",
                        "pid": p.pid, "prio": p.priority
                    })
                    self._log("AGING", f"[T={self.clock}] ↑ AGING P{p.pid} → priority {p.priority}")

    def _log(self, t, msg):
        self.eventLog.append({"type": t, "msg": msg, "tick": self.clock})

    def _tick_io(self):
        done = []
        still_in = []
        for p in self.io_queue:
            p.io_remaining -= 1
            if p.io_remaining <= 0:
                p.state = "WAITING"
                p.io_count += 1
                done.append(p)
                if self.algo == "MLFQ":
                    self._mlfq_push(p, 0)  # I/O-bound boost
                else:
                    self.ready_queue.append(p)
                    self._sort_ready()
                self._log("IO_DONE", f"[T={self.clock}] P{p.pid} I/O complete (count={p.io_count})")
                self.timeline.append({"tick": self.clock, "event": "IO_DONE", "pid": p.pid, "io_count": p.io_count})
            else:
                still_in.append(p)
                self.timeline.append({"tick": self.clock, "event": "IO", "pid": p.pid, "io_remaining": p.io_remaining})
        self.io_queue = still_in

    def tick(self):
        self.clock += 1

        # 1. Arrive
        for p in self.all_processes:
            if p.state == "NEW" and p.arrival_time <= self.clock:
                self._log("ARRIVE", f"[T={self.clock}] P{p.pid} arrived (burst={p.burst_time}, mem={p.memory_required}, prio={p.priority}, io={p.io_burst})")
                self.timeline.append({"tick": self.clock, "event": "ARRIVE", "pid": p.pid})
                if not self._try_admit(p):
                    self._log("MEM", f"[T={self.clock}] P{p.pid} waiting for memory ({p.memory_required} units)")

        # 2. I/O
        self._tick_io()

        util     = self._cpu_utilisation()
        high_load = util > self.high_load_threshold

        # 3. Schedule
        if self.current_process is None:
            if self.algo == "MLFQ":
                p = self._mlfq_pick(high_load)
            else:
                p = None
                for cand in self.ready_queue:
                    if high_load and cand.priority >= self.low_priority_cutoff:
                        continue
                    p = cand
                    self.ready_queue.remove(p)
                    break

            if p:
                # Mutex: low-prio (>=6) grabs mutex 0 eagerly.
                # High-prio (<=3) also needs mutex 0 → Priority Inversion!
                if p.cpu_bursts_done == 0 and p.holding_mutex < 0 and p.waiting_mutex < 0:
                    if p.priority >= 6:
                        self.mutexes[0].try_acquire(p, self)  # grab (non-blocking)
                        goto_skip = False
                    elif p.priority <= 3 and self.mutexes[0].holder is not None:
                        if not self.mutexes[0].try_acquire(p, self):
                            self.blocked.append(p)
                            goto_skip = True
                        else:
                            goto_skip = False
                    else:
                        goto_skip = False
                else:
                    goto_skip = False

                if not goto_skip:
                    self.current_process = p
                    self.ticks_on_current = 0
                    if p.start_time is None:
                        p.start_time = self.clock
                    p.state = "RUNNING"
                    reason = (f"Level {p.mlfq_level} queue" if self.algo == "MLFQ"
                              else f"Selected by {self.algo}")
                    self._log("SCHEDULE", f"[T={self.clock}] → P{p.pid} (prio={p.priority}, rem={p.remaining_time}, algo={self.algo})")
                    self.timeline.append({
                        "tick": self.clock, "event": "SCHEDULE",
                        "pid": p.pid, "prio": p.priority,
                        "remaining": p.remaining_time,
                        "algo": self.algo, "mlfq_level": p.mlfq_level,
                        "reason": reason
                    })

        # 4. Execute
        if self.current_process:
            cp = self.current_process
            cp.remaining_time   -= 1
            self.ticks_on_current += 1
            cp.ticks_at_level   += 1
            self._busy_ticks    += 1
            self._window.append(1)

            # BUG FIX: only emit ONE RUN event per tick (removed duplicate from schedule step)
            self.timeline.append({
                "tick": self.clock, "event": "RUN",
                "pid": cp.pid, "remaining": cp.remaining_time,
                "prio": cp.priority, "mlfq_level": cp.mlfq_level,
                "internal_frag": self.mm.internal_fragmentation,
                "external_frag": self.mm.external_fragmentation,
            })

            if cp.remaining_time <= 0:
                if cp.io_burst > 0 and cp.cpu_bursts_done == 0:
                    # Start I/O
                    cp.state = "IO_WAIT"
                    cp.io_remaining = cp.io_burst
                    cp.cpu_bursts_done += 1
                    if cp.holding_mutex >= 0:
                        self.mutexes[cp.holding_mutex].release(cp, self)
                    self._log("IO_START", f"[T={self.clock}] P{cp.pid} → I/O ({cp.io_burst} ticks)")
                    self.timeline.append({"tick": self.clock, "event": "IO_START", "pid": cp.pid, "io_burst": cp.io_burst})
                    self.io_queue.append(cp)
                    self.current_process  = None
                    self.ticks_on_current = 0
                else:
                    # Complete
                    cp.state      = "COMPLETED"
                    cp.finish_time = self.clock
                    if cp.holding_mutex >= 0:
                        self.mutexes[cp.holding_mutex].release(cp, self)
                    self._log("COMPLETE", f"[T={self.clock}] ✓ P{cp.pid} done — TAT={cp.turnaround_time}, WT={cp.waiting_time}")
                    self.timeline.append({
                        "tick": self.clock, "event": "COMPLETE",
                        "pid": cp.pid, "turnaround": cp.turnaround_time,
                        "waiting": cp.waiting_time, "preempts": cp.preempt_count
                    })
                    self.mm.free(cp.memory_block)
                    self.completed.append(cp)
                    self.current_process  = None
                    self.ticks_on_current = 0
                    self._retry_waiting_mem()
            else:
                quantum = (MLFQ_QUANTUMS[cp.mlfq_level] if self.algo == "MLFQ"
                           else self.time_quantum)
                has_waiting = (any(q for q in self.mlfq_queues) if self.algo == "MLFQ"
                               else bool(self.ready_queue))
                if self.ticks_on_current >= quantum and has_waiting:
                    cp.state = "WAITING"
                    cp.preempt_count += 1
                    self._log("PREEMPT", f"[T={self.clock}] ↺ P{cp.pid} preempted (quantum={quantum})")
                    self.timeline.append({
                        "tick": self.clock, "event": "PREEMPT",
                        "pid": cp.pid, "mlfq_level": cp.mlfq_level
                    })
                    if self.algo == "MLFQ":
                        new_lv = min(cp.mlfq_level + 1, 2)
                        self.timeline.append({
                            "tick": self.clock, "event": "MLFQ_DEMOTE",
                            "pid": cp.pid, "from": cp.mlfq_level, "to": new_lv
                        })
                        self._mlfq_push(cp, new_lv)
                    else:
                        self.ready_queue.append(cp)
                        self._sort_ready()
                    self.current_process  = None
                    self.ticks_on_current = 0
        else:
            self._window.append(0)
            self._log("IDLE", f"[T={self.clock}] CPU IDLE")
            self.timeline.append({"tick": self.clock, "event": "IDLE"})

        if len(self._window) > self._window_size:
            self._window.pop(0)

        # 5. Waiting times
        all_waiting = (self.ready_queue + self.waiting_mem + self.blocked
                       + [p for q in self.mlfq_queues for p in q])
        for p in all_waiting:
            p.waiting_time += 1

        # 6. Aging
        self._age_processes()

        # 7. Fragmentation snapshot
        if self.clock % 10 == 0:
            self.timeline.append({
                "tick": self.clock, "event": "FRAG_SNAPSHOT",
                "internal_frag": self.mm.internal_fragmentation,
                "external_frag": self.mm.external_fragmentation,
                "free_units": sum(k * len(v) for k, v in self.mm.free_lists.items()),
            })

        return self.eventLog[-20:]  # recent events

    def run(self, max_ticks=500):
        all_log = []
        while self.clock < max_ticks:
            lines = self.tick()
            all_log.extend(lines)
            if self._all_done():
                break
        return all_log

    def _all_done(self):
        return all(p.state == "COMPLETED" for p in self.all_processes)

    def summary(self):
        return [p.to_dict() for p in sorted(self.all_processes, key=lambda x: x.pid)]

    def cpu_utilisation(self):
        return self._busy_ticks / self.clock if self.clock else 0.0


# ─────────────────────────────────────────────
#  C-BACKEND RUNNER
# ─────────────────────────────────────────────

def _find_c_binary():
    candidates = [
        os.path.join(os.path.dirname(__file__), "scheduler"),
        os.path.join(os.path.dirname(__file__), "scheduler.exe"),
        "./scheduler",
    ]
    for c in candidates:
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def run_c_simulation(processes, time_quantum=3, aging_interval=5,
                     high_load_pct=80, algo_mode=4) -> dict:
    binary = _find_c_binary()
    if not binary:
        raise FileNotFoundError("C scheduler binary not found.")

    stdin_data = "\n".join(
        f"{p['pid']} {p['arrival']} {p['burst']} {p['memory']} {p['priority']} {p.get('io_burst',0)}"
        for p in processes
    ) + "\nRUN\n"

    # C usage: ./scheduler <algo_mode> <quantum> <aging>
    result = subprocess.run(
        [binary, str(algo_mode), str(time_quantum), str(aging_interval)],
        input=stdin_data, capture_output=True, text=True, timeout=15
    )

    if result.returncode != 0:
        raise RuntimeError(f"C scheduler error: {result.stderr}")

    raw = json.loads(result.stdout)
    summary_event = next((e for e in raw if e.get("type") == "SUMMARY"), None)
    events = [e for e in raw if e.get("type") != "SUMMARY"]

    return {
        "backend":    "C",
        "algo":       summary_event.get("algo", "MLFQ") if summary_event else "MLFQ",
        "events":     events,
        "summary":    summary_event.get("processes", []) if summary_event else [],
        "total_ticks":summary_event.get("total_ticks", 0) if summary_event else 0,
        "cpu_util":   summary_event.get("cpu_util", 0.0) if summary_event else 0.0,
        "priority_inversions": summary_event.get("priority_inversions", 0) if summary_event else 0,
    }


def run_python_simulation(processes, time_quantum=3, aging_interval=5,
                          high_load_pct=80, algo_mode=4) -> dict:
    algo_names = {0: "FCFS", 1: "SJF", 2: "Priority", 3: "RR", 4: "MLFQ"}
    algo = algo_names.get(algo_mode, "MLFQ")

    mm    = BuddyMemoryManager(total_memory=1024)
    sched = DynamicScheduler(
        mm, time_quantum=time_quantum,
        aging_interval=aging_interval,
        high_load_threshold=high_load_pct / 100,
        algo=algo
    )
    for p_data in processes:
        p = Process(
            pid=p_data["pid"], arrival_time=p_data["arrival"],
            burst_time=p_data["burst"], memory_required=p_data["memory"],
            priority=p_data["priority"], io_burst=p_data.get("io_burst", 0)
        )
        sched.add_process(p)

    log = sched.run()

    return {
        "backend":    "Python",
        "algo":       algo,
        "events":     sched.timeline,
        "log":        [e["msg"] for e in sched.eventLog],
        "summary":    sched.summary(),
        "total_ticks":sched.clock,
        "cpu_util":   sched.cpu_utilisation(),
        "priority_inversions": sched.inversions,
    }


def run_simulation(processes, time_quantum=3, aging_interval=5,
                   high_load_pct=80, algo_mode=4) -> dict:
    try:
        return run_c_simulation(processes, time_quantum, aging_interval,
                                high_load_pct, algo_mode)
    except (FileNotFoundError, RuntimeError) as e:
        print(f"[Python fallback] {e}", file=sys.stderr)
        return run_python_simulation(processes, time_quantum, aging_interval,
                                     high_load_pct, algo_mode)


# ─────────────────────────────────────────────
#  DEFAULT DEMO PROCESSES  (with I/O bursts)
# ─────────────────────────────────────────────

DEFAULT_PROCESSES = [
    {"pid": 1, "arrival": 0,  "burst": 8,  "memory": 128, "priority": 3, "io_burst": 4},
    {"pid": 2, "arrival": 1,  "burst": 5,  "memory": 256, "priority": 7, "io_burst": 0},
    {"pid": 3, "arrival": 2,  "burst": 12, "memory": 64,  "priority": 5, "io_burst": 3},
    {"pid": 4, "arrival": 3,  "burst": 4,  "memory": 512, "priority": 1, "io_burst": 0},
    {"pid": 5, "arrival": 5,  "burst": 6,  "memory": 128, "priority": 9, "io_burst": 2},
    {"pid": 6, "arrival": 8,  "burst": 3,  "memory": 64,  "priority": 2, "io_burst": 0},
    {"pid": 7, "arrival": 10, "burst": 10, "memory": 256, "priority": 6, "io_burst": 4},
    {"pid": 8, "arrival": 12, "burst": 7,  "memory": 128, "priority": 4, "io_burst": 0},
]


# ─────────────────────────────────────────────
#  HTTP API SERVER
# ─────────────────────────────────────────────


# ─────────────────────────────────────────────
#  PSUTIL — REAL COMPUTER PROCESS INTEGRATION
# ─────────────────────────────────────────────

def get_real_processes(limit=10):
    """
    Read actual running processes from the computer using psutil.
    Maps real OS attributes to simulator fields:
      pid        → pid (kept real)
      name       → label shown in UI
      cpu_percent→ burst time  (more CPU usage = longer burst)
      memory RSS → memory_required (clamped to buddy system blocks)
      nice value → priority (inverted: lower nice = higher priority)
      io_counters→ io_burst estimate
    """
    if not PSUTIL_AVAILABLE:
        raise RuntimeError("psutil not installed. Run: pip install psutil")

    # Warm up cpu_percent (first call always returns 0.0)
    for p in psutil.process_iter(['pid']): 
        try: p.cpu_percent()
        except: pass

    import time; time.sleep(0.2)  # short wait for accurate reading

    raw = []
    for p in psutil.process_iter(['pid','name','cpu_percent',
                                   'memory_info','nice','status','num_threads']):
        try:
            info = p.info
            if info['status'] in ('zombie', 'dead'): continue
            mem_mb = (info['memory_info'].rss // (1024 * 1024)) if info['memory_info'] else 0
            if mem_mb == 0: continue
            raw.append({
                '_pid':    info['pid'],
                '_name':   (info['name'] or 'unknown')[:16],
                '_cpu':    info['cpu_percent'] or 0.0,
                '_mem_mb': mem_mb,
                '_nice':   info['nice'] or 0,
                '_threads':info['num_threads'] or 1,
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    # Sort by memory (most interesting first)
    raw.sort(key=lambda x: x['_mem_mb'], reverse=True)
    raw = raw[:limit]

    # Map to simulator format
    result = []
    for i, r in enumerate(raw):
        # burst: CPU-heavy processes get longer burst (2–20 ticks)
        cpu = r['_cpu']
        burst = max(2, min(20, int(cpu * 2) if cpu > 1 else 5 + (r['_threads'] // 2)))

        # memory: round up to nearest buddy block (32,64,128,256,512)
        mem_mb = r['_mem_mb']
        for block in [32, 64, 128, 256, 512]:
            if mem_mb <= block:
                mem_req = block
                break
        else:
            mem_req = 512

        # priority: nice -20..20 → simulator 1..10 (inverted)
        nice = max(-20, min(20, r['_nice']))
        priority = max(1, min(10, 5 - (nice // 4)))

        # io_burst: processes with many threads likely do more I/O
        io_burst = 2 if r['_threads'] > 4 else 0

        result.append({
            "pid":      r['_pid'],
            "name":     r['_name'],
            "arrival":  i,           # stagger arrivals
            "burst":    burst,
            "memory":   mem_req,
            "priority": priority,
            "io_burst": io_burst,
            "_real":    True,        # flag: came from real OS
            "_mem_mb":  r['_mem_mb'],
            "_cpu_pct": round(r['_cpu'], 1),
            "_nice":    r['_nice'],
            "_threads": r['_threads'],
        })

    return result


def get_system_stats():
    """Live snapshot of real computer resources."""
    if not PSUTIL_AVAILABLE:
        return {"error": "psutil not installed"}

    # Top CPU processes
    top_cpu = []
    for p in psutil.process_iter(['pid','name','cpu_percent','memory_info']):
        try:
            top_cpu.append({
                "pid":  p.info['pid'],
                "name": (p.info['name'] or '?')[:16],
                "cpu":  round(p.info['cpu_percent'] or 0, 1),
                "mem_mb": (p.info['memory_info'].rss // (1024*1024)) if p.info['memory_info'] else 0,
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    top_cpu.sort(key=lambda x: x['cpu'], reverse=True)

    mem = psutil.virtual_memory()
    return {
        "cpu_percent":     round(psutil.cpu_percent(interval=0.1), 1),
        "cpu_count":       psutil.cpu_count(),
        "memory_total_mb": mem.total // (1024*1024),
        "memory_used_mb":  mem.used  // (1024*1024),
        "memory_percent":  round(mem.percent, 1),
        "process_count":   len(psutil.pids()),
        "top_cpu":         top_cpu[:6],
        "psutil_available":True,
    }



# ─────────────────────────────────────────────
#  MULTI-ALGORITHM COMPARISON ENGINE
# ─────────────────────────────────────────────

ALL_ALGOS = [
    {"name": "FCFS",     "mode": 0, "color": "#00d4ff"},
    {"name": "SJF",      "mode": 1, "color": "#10d47d"},
    {"name": "Priority", "mode": 2, "color": "#f97316"},
    {"name": "RR",       "mode": 3, "color": "#8b5cf6"},
    {"name": "MLFQ",     "mode": 4, "color": "#f43f5e"},
]

def run_all_algorithms(processes, time_quantum=3, aging_interval=5, high_load_pct=80):
    """Run all 5 algorithms on the SAME process set and return comparison data."""
    results = []
    for algo in ALL_ALGOS:
        try:
            r = run_simulation(processes, time_quantum, aging_interval,
                               high_load_pct, algo["mode"])
            # Compute summary stats
            procs_done = [p for p in r.get("summary", [])
                          if p.get("state") == "COMPLETED" or p.get("finish", -1) != -1]
            n = len(procs_done) or 1
            avg_wait = sum(p.get("wait", p.get("waiting", 0)) for p in procs_done) / n
            avg_tat  = sum(p.get("tat",  p.get("turnaround", 0) or 0) for p in procs_done) / n
            # per-process detail
            proc_detail = []
            for p in r.get("summary", []):
                proc_detail.append({
                    "pid":       p.get("pid"),
                    "burst":     p.get("burst", p.get("burst_time", 0)),
                    "wait":      p.get("wait", p.get("waiting", 0)),
                    "tat":       p.get("tat",  p.get("turnaround", 0)),
                    "start":     p.get("start", p.get("start_time", -1)),
                    "finish":    p.get("finish", p.get("finish_time", -1)),
                    "preempts":  p.get("preempts", 0),
                    "mlfq_lvl":  p.get("mlfq_level", 0),
                    "state":     p.get("state", "?"),
                })
            results.append({
                "algo":         algo["name"],
                "algo_mode":    algo["mode"],
                "color":        algo["color"],
                "backend":      r.get("backend", "?"),
                "total_ticks":  r.get("total_ticks", 0),
                "cpu_util":     round(r.get("cpu_util", 0) * 100, 2),
                "avg_wait":     round(avg_wait, 2),
                "avg_tat":      round(avg_tat, 2),
                "completed":    len(procs_done),
                "inversions":   r.get("priority_inversions", 0),
                "processes":    proc_detail,
                "timeline":     r.get("events", [])[:200],  # cap for JSON size
            })
        except Exception as e:
            results.append({
                "algo": algo["name"], "algo_mode": algo["mode"],
                "color": algo["color"], "error": str(e),
                "total_ticks": 0, "cpu_util": 0,
                "avg_wait": 0, "avg_tat": 0, "completed": 0,
                "inversions": 0, "processes": [], "timeline": [],
            })
    # Rank algorithms (lower avg_wait = better)
    ranked = sorted([r for r in results if "error" not in r], key=lambda x: x["avg_wait"])
    for i, r in enumerate(ranked):
        r["rank"] = i + 1
    for r in results:
        if "rank" not in r:
            r["rank"] = 99
    return {"algorithms": results, "process_count": len(processes),
            "time_quantum": time_quantum, "aging_interval": aging_interval}


# ─────────────────────────────────────────────
#  PDF REPORT GENERATOR
# ─────────────────────────────────────────────

def generate_pdf_report(comparison_data, output_path="os_scheduler_report.pdf"):
    """Generate a professional PDF report from multi-algorithm comparison data."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                    TableStyle, HRFlowable, PageBreak, KeepTogether)
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    import datetime

    PAGE_W, PAGE_H = A4
    doc = SimpleDocTemplate(
        output_path, pagesize=A4,
        leftMargin=2*cm, rightMargin=2*cm,
        topMargin=2.5*cm, bottomMargin=2*cm
    )

    # ── Color palette
    C_DARK   = colors.HexColor("#0a0e1a")
    C_BLUE   = colors.HexColor("#00d4ff")
    C_GREEN  = colors.HexColor("#10d47d")
    C_ORANGE = colors.HexColor("#f97316")
    C_PURPLE = colors.HexColor("#8b5cf6")
    C_RED    = colors.HexColor("#f43f5e")
    C_YELLOW = colors.HexColor("#fcd34d")
    C_GRAY   = colors.HexColor("#4a6080")
    C_LIGHT  = colors.HexColor("#c8d8f0")
    C_PANEL  = colors.HexColor("#0c1120")
    C_BORDER = colors.HexColor("#162040")
    ALGO_COLORS = {
        "FCFS": C_BLUE, "SJF": C_GREEN, "Priority": C_ORANGE,
        "RR": C_PURPLE, "MLFQ": C_RED
    }

    styles = getSampleStyleSheet()

    def S(name, **kw):
        return ParagraphStyle(name, **kw)

    s_title   = S("Title2",   fontName="Helvetica-Bold",  fontSize=26, textColor=C_BLUE,   alignment=TA_CENTER, spaceAfter=4)
    s_sub     = S("Sub",      fontName="Helvetica",        fontSize=11, textColor=C_GRAY,   alignment=TA_CENTER, spaceAfter=2)
    s_h1      = S("H1",       fontName="Helvetica-Bold",  fontSize=14, textColor=C_BLUE,   spaceBefore=14, spaceAfter=6)
    s_h2      = S("H2",       fontName="Helvetica-Bold",  fontSize=11, textColor=C_LIGHT,  spaceBefore=10, spaceAfter=4)
    s_body    = S("Body2",    fontName="Helvetica",        fontSize=9,  textColor=C_LIGHT,  leading=14, spaceAfter=4)
    s_caption = S("Caption2", fontName="Helvetica-Oblique",fontSize=8, textColor=C_GRAY,   alignment=TA_CENTER, spaceAfter=6)
    s_winner  = S("Winner",   fontName="Helvetica-Bold",  fontSize=10, textColor=C_GREEN,  spaceAfter=4)
    s_label   = S("Label",    fontName="Helvetica-Bold",  fontSize=8,  textColor=C_GRAY)
    s_center  = S("Center2",  fontName="Helvetica",        fontSize=9,  textColor=C_LIGHT,  alignment=TA_CENTER)

    story = []
    algos  = comparison_data.get("algorithms", [])
    n_proc = comparison_data.get("process_count", 0)
    tq     = comparison_data.get("time_quantum", 3)
    ai     = comparison_data.get("aging_interval", 5)
    now    = datetime.datetime.now().strftime("%d %B %Y, %H:%M")

    # ════════════════════════════════════════
    # PAGE 1 — COVER
    # ════════════════════════════════════════
    story += [
        Spacer(1, 1.5*cm),
        Paragraph("OS KERNEL SIMULATOR", s_title),
        Paragraph("Multi-Algorithm Scheduling Comparison Report", s_sub),
        Spacer(1, 0.3*cm),
        HRFlowable(width="100%", thickness=2, color=C_BLUE),
        Spacer(1, 0.3*cm),
        Paragraph(f"Generated: {now}", s_sub),
        Paragraph(f"Process Count: {n_proc}  |  Time Quantum: {tq}  |  Aging Interval: {ai}", s_sub),
        Spacer(1, 1*cm),
    ]

    # ── Winner banner
    ranked = sorted([a for a in algos if "error" not in a], key=lambda x: x["avg_wait"])
    if ranked:
        winner = ranked[0]
        story.append(
            Table([[Paragraph(f"BEST ALGORITHM: {winner['algo']}   (Avg Wait = {winner['avg_wait']} ticks)", s_winner)]],
                  colWidths=[PAGE_W - 4*cm],
                  style=TableStyle([
                      ("BACKGROUND", (0,0), (-1,-1), colors.HexColor("#0a2a10")),
                      ("BOX",        (0,0), (-1,-1), 1.5, C_GREEN),
                      ("TOPPADDING",(0,0),(-1,-1),10),
                      ("BOTTOMPADDING",(0,0),(-1,-1),10),
                      ("LEFTPADDING",(0,0),(-1,-1),14),
                  ]))
        )
        story.append(Spacer(1, 0.6*cm))

    # ── Quick summary table on cover
    story.append(Paragraph("QUICK COMPARISON SUMMARY", s_h1))
    story.append(HRFlowable(width="100%", thickness=0.5, color=C_BORDER))
    story.append(Spacer(1, 0.2*cm))

    hdr = ["Rank", "Algorithm", "Avg Wait (ticks)", "Avg TAT (ticks)", "CPU Util %", "Ticks", "Inversions", "Backend"]
    rows = [hdr]
    for a in ranked:
        rows.append([
            str(a["rank"]),
            a["algo"],
            str(a["avg_wait"]),
            str(a["avg_tat"]),
            f"{a['cpu_util']}%",
            str(a["total_ticks"]),
            str(a["inversions"]),
            a.get("backend","?"),
        ])
    for a in algos:
        if "error" in a:
            rows.append(["—", a["algo"], "ERROR", a.get("error","?")[:30], "—","—","—","—"])

    col_w = [(PAGE_W-4*cm)*x for x in [0.07,0.12,0.16,0.16,0.12,0.1,0.13,0.14]]
    tbl = Table(rows, colWidths=col_w, repeatRows=1)
    ts = TableStyle([
        ("BACKGROUND",    (0,0), (-1,0),  C_DARK),
        ("TEXTCOLOR",     (0,0), (-1,0),  C_BLUE),
        ("FONTNAME",      (0,0), (-1,0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0,0), (-1,-1), 8),
        ("GRID",          (0,0), (-1,-1), 0.4, C_BORDER),
        ("ALIGN",         (0,0), (-1,-1), "CENTER"),
        ("VALIGN",        (0,0), (-1,-1), "MIDDLE"),
        ("TOPPADDING",    (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
        ("ROWBACKGROUNDS",(0,1), (-1,-1), [colors.HexColor("#080c14"), colors.HexColor("#0c1120")]),
        ("TEXTCOLOR",     (0,1), (-1,-1), C_LIGHT),
    ])
    # Colour rank-1 row
    for i, a in enumerate(rows[1:], 1):
        if a[0] == "1":
            ts.add("BACKGROUND", (0,i), (-1,i), colors.HexColor("#0a2a10"))
            ts.add("TEXTCOLOR",  (1,i), (1,i),  C_GREEN)
            ts.add("FONTNAME",   (0,i), (-1,i),  "Helvetica-Bold")
    tbl.setStyle(ts)
    story += [tbl, Spacer(1,0.3*cm)]

    # Intro explanation
    story.append(Paragraph(
        "This report compares five CPU scheduling algorithms — FCFS, SJF, Priority, RR, and MLFQ — "
        "run on the identical process set. All simulations use the same Buddy System memory manager. "
        "Lower Average Wait Time indicates better scheduling performance. "
        "Higher CPU Utilisation means the CPU spent less time idle.",
        s_body))
    story.append(PageBreak())

    # ════════════════════════════════════════
    # PAGE 2+ — PER-ALGORITHM DETAIL
    # ════════════════════════════════════════
    story.append(Paragraph("PER-ALGORITHM DETAILED ANALYSIS", s_h1))
    story.append(HRFlowable(width="100%", thickness=1, color=C_BLUE))
    story.append(Spacer(1, 0.3*cm))

    algo_descriptions = {
        "FCFS":     "First Come First Served — non-preemptive, processes run in arrival order. Simple but can cause convoy effect where short processes wait behind long ones.",
        "SJF":      "Shortest Job First — picks the process with the least remaining CPU time. Minimises average wait time but requires knowing burst times in advance.",
        "Priority":  "Priority Scheduling — always runs the highest-priority (lowest number) process. Supports aging to prevent starvation of low-priority processes.",
        "RR":        f"Round Robin — each process gets a fixed time quantum ({tq} ticks) then is preempted. Fair to all processes; suitable for interactive systems.",
        "MLFQ":     f"Multi-Level Feedback Queue — 3 queues with quantums 2/4/8. Processes demote on full quantum use (CPU-bound) and promote after I/O. Best for mixed workloads.",
    }

    for a in algos:
        ac = ALGO_COLORS.get(a["algo"], C_GRAY)
        rank_str = f"  [RANK #{a['rank']}]" if a.get("rank",99) < 99 else "  [ERROR]"
        story.append(KeepTogether([
            Paragraph(f"{a['algo']}{rank_str}", S(f"ah_{a['algo']}",
                fontName="Helvetica-Bold", fontSize=13, textColor=ac,
                spaceBefore=8, spaceAfter=4)),
            HRFlowable(width="100%", thickness=0.8, color=ac),
            Spacer(1,0.15*cm),
            Paragraph(algo_descriptions.get(a["algo"], ""), s_body),
        ]))

        if "error" in a:
            story.append(Paragraph(f"ERROR: {a['error']}", S("err",fontName="Helvetica",fontSize=9,textColor=C_RED,spaceAfter=8)))
            continue

        # Metric cards row
        metrics_data = [[
            Paragraph("AVG WAIT",     s_label),
            Paragraph("AVG TAT",      s_label),
            Paragraph("CPU UTIL",     s_label),
            Paragraph("TOTAL TICKS",  s_label),
            Paragraph("INVERSIONS",   s_label),
            Paragraph("COMPLETED",    s_label),
        ],[
            Paragraph(f"{a['avg_wait']}t",   S("mv",fontName="Helvetica-Bold",fontSize=14,textColor=ac,alignment=TA_CENTER)),
            Paragraph(f"{a['avg_tat']}t",    S("mv2",fontName="Helvetica-Bold",fontSize=14,textColor=C_LIGHT,alignment=TA_CENTER)),
            Paragraph(f"{a['cpu_util']}%",   S("mv3",fontName="Helvetica-Bold",fontSize=14,textColor=C_GREEN if a['cpu_util']>70 else C_YELLOW,alignment=TA_CENTER)),
            Paragraph(str(a['total_ticks']), S("mv4",fontName="Helvetica-Bold",fontSize=14,textColor=C_LIGHT,alignment=TA_CENTER)),
            Paragraph(str(a['inversions']),  S("mv5",fontName="Helvetica-Bold",fontSize=14,textColor=C_RED if a['inversions']>0 else C_GRAY,alignment=TA_CENTER)),
            Paragraph(str(a['completed']),   S("mv6",fontName="Helvetica-Bold",fontSize=14,textColor=C_GREEN,alignment=TA_CENTER)),
        ]]
        cw = [(PAGE_W-4*cm)/6] * 6
        mt = Table(metrics_data, colWidths=cw)
        mt.setStyle(TableStyle([
            ("BACKGROUND",    (0,0),(-1,-1), colors.HexColor("#080c14")),
            ("BOX",           (0,0),(-1,-1), 1, ac),
            ("INNERGRID",     (0,0),(-1,-1), 0.3, C_BORDER),
            ("ALIGN",         (0,0),(-1,-1), "CENTER"),
            ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
            ("TOPPADDING",    (0,0),(-1,0),  4),
            ("BOTTOMPADDING", (0,0),(-1,0),  2),
            ("TOPPADDING",    (0,1),(-1,1),  4),
            ("BOTTOMPADDING", (0,1),(-1,1),  8),
            ("TEXTCOLOR",     (0,0),(-1,0),  C_GRAY),
            ("FONTSIZE",      (0,0),(-1,0),  7),
            ("FONTNAME",      (0,0),(-1,0),  "Helvetica-Bold"),
        ]))
        story += [mt, Spacer(1,0.25*cm)]

        # Per-process table
        if a.get("processes"):
            story.append(Paragraph("Process-Level Results", s_h2))
            ph = ["PID","Burst","Wait","TAT","Start","Finish","Preempts","MLFQ Lv","State"]
            prows = [ph]
            for p in a["processes"]:
                prows.append([
                    str(p.get("pid","?")),
                    str(p.get("burst","?")),
                    str(p.get("wait","?")),
                    str(p.get("tat","?") or "—"),
                    str(p.get("start","?") if p.get("start",-1)>=0 else "—"),
                    str(p.get("finish","?") if p.get("finish",-1)>=0 else "—"),
                    str(p.get("preempts",0)),
                    str(p.get("mlfq_lvl","—")),
                    str(p.get("state","?")),
                ])
            pw = [(PAGE_W-4*cm)*x for x in [0.08,0.09,0.09,0.09,0.09,0.1,0.12,0.1,0.14]]
            pt = Table(prows, colWidths=pw, repeatRows=1)
            pt.setStyle(TableStyle([
                ("BACKGROUND",    (0,0),(-1,0),  colors.HexColor("#0a0e1a")),
                ("TEXTCOLOR",     (0,0),(-1,0),  ac),
                ("FONTNAME",      (0,0),(-1,0),  "Helvetica-Bold"),
                ("FONTSIZE",      (0,0),(-1,-1), 7.5),
                ("GRID",          (0,0),(-1,-1), 0.3, C_BORDER),
                ("ALIGN",         (0,0),(-1,-1), "CENTER"),
                ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
                ("TOPPADDING",    (0,0),(-1,-1), 4),
                ("BOTTOMPADDING", (0,0),(-1,-1), 4),
                ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#080c14"),colors.HexColor("#0c1120")]),
                ("TEXTCOLOR",     (0,1),(-1,-1), C_LIGHT),
            ]))
            story += [pt, Spacer(1, 0.35*cm)]

    story.append(PageBreak())

    # ════════════════════════════════════════
    # PAGE — HEAD-TO-HEAD ASCII BAR CHARTS
    # ════════════════════════════════════════
    story.append(Paragraph("HEAD-TO-HEAD COMPARISON CHARTS", s_h1))
    story.append(HRFlowable(width="100%", thickness=1, color=C_BLUE))
    story.append(Spacer(1,0.3*cm))

    def bar_table(title, metric_key, unit, color_good="low"):
        vals = [(a["algo"], a.get(metric_key, 0)) for a in algos if "error" not in a]
        if not vals: return
        max_v = max(v for _,v in vals) or 1
        story.append(Paragraph(title, s_h2))
        brows = []
        for algo_name, val in sorted(vals, key=lambda x: x[1]):
            bar_w = int((val / max_v) * 28)
            bar   = "█" * bar_w + "░" * (28 - bar_w)
            ac    = ALGO_COLORS.get(algo_name, C_GRAY)
            is_best = (color_good == "low" and val == min(v for _,v in vals)) or                       (color_good == "high" and val == max(v for _,v in vals))
            brows.append([
                Paragraph(algo_name, S(f"bn_{algo_name}",fontName="Helvetica-Bold",fontSize=9,textColor=ac)),
                Paragraph(bar, S(f"bar_{algo_name}",fontName="Courier",fontSize=7,textColor=ac)),
                Paragraph(f"{val}{unit}" + (" ◀ BEST" if is_best else ""),
                    S(f"bv_{algo_name}",fontName="Helvetica-Bold",fontSize=9,
                      textColor=C_GREEN if is_best else C_LIGHT)),
            ])
        bt = Table(brows, colWidths=[(PAGE_W-4*cm)*x for x in [0.14,0.65,0.21]])
        bt.setStyle(TableStyle([
            ("BACKGROUND",(0,0),(-1,-1),colors.HexColor("#080c14")),
            ("BOX",(0,0),(-1,-1),0.5,C_BORDER),
            ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
            ("LEFTPADDING",(0,0),(-1,-1),8),("RIGHTPADDING",(0,0),(-1,-1),8),
            ("LINEBELOW",(0,0),(-1,-2),0.3,C_BORDER),
        ]))
        story.append(bt); story.append(Spacer(1,0.3*cm))

    bar_table("Average Waiting Time (lower is better)",       "avg_wait",    "t",  "low")
    bar_table("Average Turnaround Time (lower is better)",    "avg_tat",     "t",  "low")
    bar_table("CPU Utilisation % (higher is better)",         "cpu_util",    "%",  "high")
    bar_table("Total Simulation Ticks (lower is better)",     "total_ticks", " tk","low")
    story.append(PageBreak())

    # ════════════════════════════════════════
    # PAGE — ANALYSIS & CONCLUSIONS
    # ════════════════════════════════════════
    story.append(Paragraph("ANALYSIS & CONCLUSIONS", s_h1))
    story.append(HRFlowable(width="100%", thickness=1, color=C_BLUE))
    story.append(Spacer(1,0.3*cm))

    if ranked:
        best = ranked[0]
        worst = ranked[-1]
        story.append(Paragraph(
            f"Based on the simulation with {n_proc} processes, <b>{best['algo']}</b> achieved the "
            f"lowest average waiting time of <b>{best['avg_wait']} ticks</b>, making it the most "
            f"efficient algorithm for this workload. "
            f"<b>{worst['algo']}</b> had the highest average wait of <b>{worst['avg_wait']} ticks</b>.",
            s_body))

    # Algorithm insights table
    insights = [
        ["Algorithm","Best For","Weakness","Real-World Use"],
        ["FCFS","Simple batch jobs","Convoy effect — long jobs block short ones","Early batch systems"],
        ["SJF","Minimising wait time","Requires burst time knowledge; starvation possible","Job scheduling with known runtimes"],
        ["Priority","Real-time tasks","Starvation without aging","Embedded/real-time OS"],
        ["RR","Interactive systems","High context-switch overhead with small quantum","Desktop OS (time-sharing)"],
        ["MLFQ","Mixed workloads","Complex to tune","Linux CFS, Windows scheduler"],
    ]
    it = Table(insights, colWidths=[(PAGE_W-4*cm)*x for x in [0.14,0.24,0.3,0.32]], repeatRows=1)
    it.setStyle(TableStyle([
        ("BACKGROUND",    (0,0),(-1,0),  C_DARK),
        ("TEXTCOLOR",     (0,0),(-1,0),  C_BLUE),
        ("FONTNAME",      (0,0),(-1,0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0,0),(-1,-1), 8),
        ("GRID",          (0,0),(-1,-1), 0.4, C_BORDER),
        ("ALIGN",         (0,0),(-1,-1), "LEFT"),
        ("VALIGN",        (0,0),(-1,-1), "MIDDLE"),
        ("TOPPADDING",    (0,0),(-1,-1), 5),
        ("BOTTOMPADDING", (0,0),(-1,-1), 5),
        ("LEFTPADDING",   (0,0),(-1,-1), 6),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#080c14"),colors.HexColor("#0c1120")]),
        ("TEXTCOLOR",     (0,1),(-1,-1), C_LIGHT),
        ("FONTNAME",      (0,1),(0,-1),  "Helvetica-Bold"),
    ]))
    story += [Spacer(1,0.3*cm), it, Spacer(1,0.4*cm)]

    story.append(Paragraph("KEY CONCEPTS DEMONSTRATED", s_h1))
    story.append(HRFlowable(width="100%", thickness=0.5, color=C_BORDER))
    concepts = [
        ["Concept","What It Shows In This Simulation"],
        ["MLFQ Demotion","CPU-bound processes drop to lower queues; I/O-bound stay at top"],
        ["Priority Inversion","Low-prio process holds mutex needed by high-prio → Priority Inheritance applied"],
        ["Buddy System","Memory split/merge events visible; internal+external fragmentation tracked"],
        ["I/O Bursts","Processes alternate CPU and IO_WAIT states — CPU never sits idle"],
        ["Aging","Low-priority processes get priority boosts to prevent starvation"],
        ["Preemption","Processes interrupted when quantum expires; context-switch cost visible"],
    ]
    ct = Table(concepts, colWidths=[(PAGE_W-4*cm)*x for x in [0.28,0.72]], repeatRows=1)
    ct.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),C_DARK),("TEXTCOLOR",(0,0),(-1,0),C_BLUE),
        ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),("FONTSIZE",(0,0),(-1,-1),8),
        ("GRID",(0,0),(-1,-1),0.4,C_BORDER),("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5),
        ("LEFTPADDING",(0,0),(-1,-1),6),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.HexColor("#080c14"),colors.HexColor("#0c1120")]),
        ("TEXTCOLOR",(0,1),(-1,-1),C_LIGHT),("FONTNAME",(0,1),(0,-1),"Helvetica-Bold"),
        ("TEXTCOLOR",(0,1),(0,-1),C_ORANGE),
    ]))
    story += [Spacer(1,0.2*cm), ct, Spacer(1,0.6*cm)]

    story.append(Paragraph(
        f"Report generated by OS Kernel Simulator v2  |  {now}  |  "
        "Algorithms: FCFS · SJF · Priority · RR · MLFQ  |  Memory: Buddy System 1024 units",
        S("footer",fontName="Helvetica-Oblique",fontSize=7.5,textColor=C_GRAY,alignment=TA_CENTER)))

    doc.build(story)
    return output_path


class SimHandler(BaseHTTPRequestHandler):
    GUI_FILE = os.path.join(os.path.dirname(__file__), "index.html")

    def log_message(self, fmt, *args): pass

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            try:
                with open(self.GUI_FILE, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self._cors(); self.end_headers(); self.wfile.write(data)
            except FileNotFoundError:
                self.send_response(404); self.end_headers()
                self.wfile.write(b"index.html not found")
        elif parsed.path == "/health":
            body = json.dumps({"status": "ok", "c_backend": bool(_find_c_binary())})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors(); self.end_headers(); self.wfile.write(body.encode())
        elif parsed.path == "/real-processes":
            try:
                procs = get_real_processes(limit=10)
                body  = json.dumps({
                    "processes":  procs,
                    "count":      len(procs),
                    "psutil_available": PSUTIL_AVAILABLE,
                    "note": "Real processes from your computer mapped to simulator format"
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors(); self.end_headers(); self.wfile.write(body)
            except Exception as e:
                err = json.dumps({"error": str(e), "psutil_available": PSUTIL_AVAILABLE}).encode()
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self._cors(); self.end_headers(); self.wfile.write(err)

        elif parsed.path == "/system-stats":
            try:
                stats = get_system_stats()
                body  = json.dumps(stats).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._cors(); self.end_headers(); self.wfile.write(body)
            except Exception as e:
                err = json.dumps({"error": str(e)}).encode()
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self._cors(); self.end_headers(); self.wfile.write(err)

        elif parsed.path == "/compare-all":
            # Return pre-cached comparison if available and valid
            body = json.dumps({"status":"use_POST"}).encode()
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self._cors(); self.end_headers(); self.wfile.write(body)

        else:
            self.send_response(404); self.end_headers()

    def do_POST(self):
        if self.path == "/compare-all":
            length = int(self.headers.get("Content-Length", 0))
            body   = self.rfile.read(length)
            try:
                req          = json.loads(body)
                processes    = req.get("processes", DEFAULT_PROCESSES)
                time_quantum = int(req.get("time_quantum", 3))
                aging        = int(req.get("aging_interval", 5))
                high_load    = int(req.get("high_load_pct", 80))
                result = run_all_algorithms(processes, time_quantum, aging, high_load)
                resp   = json.dumps(result).encode()
                self.send_response(200)
                self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(resp)))
                self._cors(); self.end_headers(); self.wfile.write(resp)
            except Exception as exc:
                import traceback; traceback.print_exc()
                err = json.dumps({"error": str(exc)}).encode()
                self.send_response(500)
                self.send_header("Content-Type","application/json")
                self._cors(); self.end_headers(); self.wfile.write(err)
            return

        if self.path == "/generate-pdf":
            length = int(self.headers.get("Content-Length", 0))
            body   = self.rfile.read(length)
            try:
                comparison_data = json.loads(body)
                import tempfile, os
                tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
                tmp.close()
                generate_pdf_report(comparison_data, tmp.name)
                with open(tmp.name, "rb") as f:
                    pdf_bytes = f.read()
                os.unlink(tmp.name)
                self.send_response(200)
                self.send_header("Content-Type","application/pdf")
                self.send_header("Content-Disposition",'attachment; filename="os_scheduler_report.pdf"')
                self.send_header("Content-Length", str(len(pdf_bytes)))
                self._cors(); self.end_headers(); self.wfile.write(pdf_bytes)
            except Exception as exc:
                import traceback; traceback.print_exc()
                err = json.dumps({"error": str(exc)}).encode()
                self.send_response(500)
                self.send_header("Content-Type","application/json")
                self._cors(); self.end_headers(); self.wfile.write(err)
            return

        if self.path != "/simulate":
            self.send_response(404); self.end_headers(); return
        length = int(self.headers.get("Content-Length", 0))
        body   = self.rfile.read(length)
        try:
            req          = json.loads(body)
            processes    = req.get("processes", DEFAULT_PROCESSES)
            time_quantum = int(req.get("time_quantum", 3))
            aging        = int(req.get("aging_interval", 5))
            high_load    = int(req.get("high_load_pct", 80))
            algo_mode    = int(req.get("algo_mode", 4))
            result = run_simulation(processes, time_quantum, aging, high_load, algo_mode)
            resp   = json.dumps(result).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self._cors(); self.end_headers(); self.wfile.write(resp)
        except Exception as exc:
            err = json.dumps({"error": str(exc)}).encode()
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self._cors(); self.end_headers(); self.wfile.write(err)


def serve(port=8765):
    server = HTTPServer(("0.0.0.0", port), SimHandler)
    print(f"╔══════════════════════════════════════════╗")
    print(f"║  OS Kernel Simulator v2.0 — API Server   ║")
    print(f"║  http://localhost:{port}                   ║")
    print(f"║  C backend: {'✓ found' if _find_c_binary() else '✗ using Python fallback'}              ║")
    print(f"╚══════════════════════════════════════════╝")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")


# ─────────────────────────────────────────────
#  CLI ENTRY POINT
# ─────────────────────────────────────────────

if __name__ == "__main__":
    if "--serve" in sys.argv:
        port = 8765
        for i, arg in enumerate(sys.argv):
            if arg == "--port" and i + 1 < len(sys.argv):
                port = int(sys.argv[i + 1])
        serve(port)
    else:
        print("OS Mini Project v2.0 — Enhanced Scheduler + Buddy System")
        print("=" * 60)
        result = run_simulation(DEFAULT_PROCESSES)
        print(f"Backend    : {result['backend']}")
        print(f"Algorithm  : {result['algo']}")
        print(f"Total ticks: {result['total_ticks']}")
        print(f"CPU util   : {result['cpu_util']:.1%}")
        print(f"P. Invers. : {result['priority_inversions']}")
        print()

        if "log" in result:
            print("── EXECUTION LOG (first 40 lines) ──")
            for line in result["log"][:40]:
                print(line)

        print()
        print("── PROCESS SUMMARY ──")
        hdr = f"{'PID':>4}  {'Arr':>4}  {'Bst':>4}  {'Mem':>5}  {'IO':>3}  "
        hdr += f"{'PriO':>4}  {'PriF':>4}  {'Start':>5}  {'End':>5}  "
        hdr += f"{'Wait':>4}  {'TAT':>4}  {'Pre':>3}  State"
        print(hdr)
        print("-" * len(hdr))
        for r in result["summary"]:
            pid  = r.get("pid")
            arr  = r.get("arrival", r.get("arrival_time", "?"))
            bst  = r.get("burst",   r.get("burst_time",  "?"))
            mem  = r.get("memory",  r.get("memory_required", "?"))
            io   = r.get("io_burst", 0)
            po   = r.get("prio_orig",   r.get("priority_orig",  "?"))
            pf   = r.get("prio_final",  r.get("priority_final", "?"))
            st   = r.get("start",  r.get("start_time",  "?"))
            fin  = r.get("finish", r.get("finish_time", "?"))
            wt   = r.get("wait",   r.get("waiting",     "?"))
            tat  = r.get("tat",    r.get("turnaround",  "?"))
            pre  = r.get("preempts", "?")
            state= r.get("state", "?")
            print(f"{pid:>4}  {arr:>4}  {bst:>4}  {mem:>5}  {io:>3}  "
                  f"{str(po):>4}  {str(pf):>4}  {str(st):>5}  {str(fin):>5}  "
                  f"{str(wt):>4}  {str(tat):>4}  {str(pre):>3}  {state}")
