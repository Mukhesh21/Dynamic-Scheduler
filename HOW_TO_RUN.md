# OS Kernel Simulator — How to Run Everything

## Project Structure
```
os_scheduler/
├── scheduler.c       ← C backend (fast simulation engine)
├── scheduler         ← Pre-compiled C binary (Linux x86-64)
├── simulator.py      ← Python server + fallback simulator
├── index.html        ← Web UI (runs in browser)
└── HOW_TO_RUN.md     ← This file
└── READ_Me.md
```

---

## OPTION 1 — Full Stack (Recommended)

### Step 1 — Compile the C backend
```bash
gcc -O2 -o scheduler scheduler.c -lm
```

### Step 2 — Install Python dependencies
```bash
pip install psutil reportlab
```

### Step 3 — Start the Python server
```bash
python simulator.py --serve


You'll see:
``
╔══════════════════════════════════════════╗
║  OS Kernel Simulator v2.0 — API Server   ║
║  http://localhost:8765                   ║
║  C backend: ✓ found                      ║
╚══════════════════════════════════════════╝
```

### Step 4 — Open the UI
Open your browser and go to:
```
http://localhost:8765
```

### Features unlocked in full-stack mode:
-  Compare All Algos — runs all 5 algorithms server-side using C backend
- **Download PDF Report — generates printable comparison report
- **Import from My Computer — reads real OS processes via psutil
- System Stats panel — live CPU/RAM monitoring
- Header badge shows C BACKEND(green) instead of JS SIM

---

## OPTION 2 — Browser Only (No server needed)
Just open `index.html` directly in your browser:
```bash
# Linux / macOS:
open index.html
# Windows:
start index.html
```

---
## OPTION 3 — Python CLI (no browser)
```bash
# Run demo simulation (uses C backend if compiled, else Python fallback)
python3 simulator.py

# Start server on default port 8765
python3 simulator.py --serve

# Custom port
python3 simulator.py --serve --port 9000
```

---

## OPTION 4 — C binary directly 
```bash
# Compile first
gcc -O2 -o scheduler scheduler.c -lm

# Usage: ./scheduler <algo_mode> <quantum> <aging_interval>
# algo_mode: 0=FCFS  1=SJF  2=Priority  3=RoundRobin  4=MLFQ

# Example — MLFQ with quantum=3, aging=5:
echo "1 0 8 128 3 4
2 1 5 256 7 0
3 2 12 64 5 3
4 3 4 512 1 0
RUN" | ./scheduler 4 3 5

# Example — FCFS:
echo "1 0 5 64 5 0
2 2 3 64 3 0
RUN" | ./scheduler 0

# Input format (one process per line, then "RUN"):
# <pid> <arrival_time> <burst_time> <memory_MB> <priority> <io_burst>
```

Output is a JSON array with a SUMMARY event containing:
- `algo`, `total_ticks`, `busy_ticks`, `cpu_util`, `context_switches`
- `processes[]` with: pid, wait, tat, response_time, preempts, mlfq_level, state

---

## Algorithms
| Mode | Name | Description |
|------|------|-------------|
| 0 | FCFS | First Come First Served (non-preemptive) |
| 1 | SJF | Shortest Job First (non-preemptive) |
| 2 | Priority | Priority scheduling (lower number = higher priority) |
| 3 | RR | Round Robin (preemptive, configurable quantum) |
| 4 | MLFQ | Multi-Level Feedback Queue (3 levels, quantums 2/4/8) |

---

## Bug Fixes Applied
1. **C arg order bug** — `simulator.py` was calling the C binary with args in wrong order
   (`time_quantum, aging, high_load, algo_mode`) instead of the correct order
   (`algo_mode, time_quantum, aging`). This caused the C backend to always run
   RoundRobin (mode 3) instead of the selected algorithm.

2. **C binary pre-compiled** — included `scheduler` binary so the Python server
   finds the C backend automatically without requiring manual compilation.

