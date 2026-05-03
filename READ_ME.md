# Enhanced Scheduler v3.0

**CPU Scheduling Simulation & Comparison Framework**

Comprehensive implementation of FCFS, SJF, Priority, Round Robin, and MLFQ scheduling algorithms with interactive visualization and dual-engine architecture.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.8+](https://img.shields.io/badge/Python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![C99](https://img.shields.io/badge/C-C99-brightgreen.svg)](https://en.wikipedia.org/wiki/C99)

---

## 📋 Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Quick Start](#quick-start)
- [Installation](#installation)
- [Usage](#usage)
- [Algorithms](#algorithms)
- [Architecture](#architecture)
- [Metrics](#metrics)
- [Examples](#examples)
- [Troubleshooting](#troubleshooting)
- [Contributing](#contributing)
- [License](#license)

---

## Overview

Enhanced Scheduler v3.0 is a comprehensive CPU scheduling simulator that implements and compares five major scheduling algorithms used in modern operating systems. The project demonstrates practical applications of scheduling theory through:

- **Dual-engine architecture**: High-performance C backend with Python fallback
- **Interactive web interface**: Real-time visualization and algorithm comparison
- **Accurate metrics**: Waiting time, turnaround time, response time, CPU utilization
- **Advanced features**: I/O simulation, priority inheritance, memory management
- **Real OS integration**: Monitor and simulate actual system processes

**Project Details:**
- Course: 23AD481 – Operating System Principles Laboratory
- Institution: MEPCO Schlenk Engineering College, Sivakasi
- Developed by: P Mukhesh, G S Hariish, M Rockland Rowan

---

## Features

✨ **Five Scheduling Algorithms**
- FCFS (First Come First Served)
- SJF (Shortest Job First)
- Priority-Based Scheduling with priority inheritance
- Round Robin with configurable time quantum
- MLFQ (Multi-Level Feedback Queue)

⚡ **High Performance**
- C backend compiled with optimization flags (-O2)
- Simulates 64 processes in <100ms
- Automatic Python fallback for cross-platform compatibility

📊 **Comprehensive Metrics**
- Waiting time and turnaround time calculation
- Response time tracking (critical for interactive systems)
- CPU utilization percentage
- Context switch overhead analysis
- Throughput measurement

🔄 **Advanced Capabilities**
- I/O burst simulation with queue management
- Priority inheritance (prevents priority inversion)
- Memory management with buddy system allocation
- Process state machine (NEW → WAITING → RUNNING → COMPLETED)
- Real OS process integration via psutil

🎨 **Interactive Web UI**
- Dashboard with algorithm selector
- Process input form with validation
- Gantt chart visualization
- Real-time performance metrics
- Memory map display
- System statistics monitor
- Algorithm comparison tool
- PDF report export

---

## Quick Start

### 1. Prerequisites
```bash
Python 3.8+
GCC/Clang compiler
pip (Python package manager)
Modern web browser
```

### 2. Install & Run
```bash
# Clone or download the project
git clone <repository-url>
cd enhanced-scheduler-v3

# Install Python dependencies
pip install -r requirements.txt

# Compile C backend (optional but recommended)
gcc -O2 -o scheduler scheduler.c -lm

# Start the web server
python simulator.py --serve

# Open browser and navigate to:
# http://localhost:8000
```

### 3. Use the Application
1. Select scheduling algorithm from dropdown
2. Enter process details (PID, Arrival Time, Burst Time, Memory, Priority)
3. Click "Run Simulation" to execute
4. View results in Gantt chart and metrics table
5. Compare algorithms using "Compare All" button

---

## Installation

### System Requirements
- **OS**: Linux, macOS, or Windows
- **Python**: 3.8 or higher
- **Compiler**: GCC, Clang, or MSVC (for C backend)
- **RAM**: 512MB minimum
- **Disk**: 100MB for project files

### Step 1: Clone Repository
```bash
git clone https://github.com/yourusername/enhanced-scheduler-v3.git
cd enhanced-scheduler-v3
```

### Step 2: Create Virtual Environment (Recommended)
```bash
python -m venv venv

# Activate on Linux/macOS:
source venv/bin/activate

# Activate on Windows:
venv\Scripts\activate
```

### Step 3: Install Dependencies
```bash
pip install -r requirements.txt
```

**Required Packages:**
- `psutil` - Operating system process monitoring
- `Pillow` - Image processing
- `reportlab` - PDF generation

### Step 4: Compile C Backend (Optional)
```bash
# Linux/macOS:
gcc -O2 -o scheduler scheduler.c -lm

# Windows (MinGW):
gcc -O2 -o scheduler.exe scheduler.c -lm

# Windows (MSVC):
cl /O2 scheduler.c
```

If compilation fails, the system automatically falls back to Python engine.

### Step 5: Verify Installation
```bash
# Test C backend (if compiled):
./scheduler 0 3 5
# (Input: 1 0 8 128 3 0, then type RUN)

# Test Python backend:
python -c "from simulator import Scheduler; print('OK')"
```

---

## Usage

### Web Interface

#### Start Server
```bash
python simulator.py --serve

# Options:
# --port 9000          # Run on custom port
# --debug              # Enable debug mode
# --no-open            # Don't auto-open browser
```

#### Access Interface
- **URL**: http://localhost:8000
- **Direct**: Open `index.html` in browser (limited features)

#### Input Process
```
PID: 1
Arrival Time: 0 (seconds)
Burst Time: 8 (time units)
Memory: 128 (MB)
Priority: 3 (0=highest, 9=lowest, for Priority algo only)
I/O Burst: 0 (seconds, optional)
```

#### Run Simulation
1. Fill in process details
2. Click "Add Process"
3. Repeat for additional processes
4. Click "Run Simulation"
5. View Gantt chart and metrics

### Command Line

#### Compile and Run C Backend
```bash
# Compile
gcc -O2 -o scheduler scheduler.c -lm

# Run with specific algorithm
./scheduler <algo> <quantum> <aging>
```

**Parameters:**
- `algo`: 0=FCFS, 1=SJF, 2=Priority, 3=RR, 4=MLFQ
- `quantum`: Time quantum for RR/MLFQ (default: 3)
- `aging`: Aging interval for Priority (default: 5)

**Example:**
```bash
./scheduler 4 4 5    # Run MLFQ with quantum=4, aging=5
```

**Input Format:**
```
1 0 8 128 3 0
2 1 4 256 1 2
3 2 2 64 2 0
4 3 5 128 1 0
5 5 3 192 3 1
RUN
```

**Output:**
```json
[{"type":"SUMMARY","algo":"MLFQ","processes":[...], "metrics":{...}}]
```

### Python API

```python
from simulator import Scheduler, Process

# Create scheduler
sched = Scheduler(algo='MLFQ', quantum=4, aging=5)

# Add processes
sched.add_process(pid=1, arrival=0, burst=8, memory=128, priority=3, io_burst=0)
sched.add_process(pid=2, arrival=1, burst=4, memory=256, priority=1, io_burst=2)
sched.add_process(pid=3, arrival=2, burst=2, memory=64, priority=2, io_burst=0)

# Run simulation
results = sched.schedule()

# Access results
print(f"Avg Waiting Time: {results['avg_waiting_time']:.2f}")
print(f"Avg Turnaround Time: {results['avg_turnaround_time']:.2f}")
print(f"CPU Utilization: {results['cpu_utilization']:.2%}")
print(f"Context Switches: {results['total_context_switches']}")

# Get process details
for proc in results['processes']:
    print(f"P{proc['pid']}: Wait={proc['waiting']}, TAT={proc['turnaround']}")

# Generate PDF report
sched.export_pdf('report.pdf')
```

---

## Algorithms

### 1. FCFS (First Come First Served)

**Description**: Non-preemptive algorithm that executes processes in arrival order.

**Characteristics**:
- Simplest to implement
- Fair to all processes
- No starvation
- High average waiting time
- Convoy effect possible

**Best For**: Batch processing systems

**Example**:
```
Process:  P1(8)  P2(4)  P3(2)
Time:     0-8    8-12   12-14
Wait:     0      8      12
```

### 2. SJF (Shortest Job First)

**Description**: Selects process with shortest remaining burst time.

**Characteristics**:
- Minimizes average waiting time (optimal non-preemptive)
- Requires burst time knowledge
- Can starve long jobs
- Low context switch overhead

**Best For**: Systems with known burst times

**Example**:
```
Process:  P3(2)  P2(4)  P1(8)
Time:     0-2    2-6    6-14
Wait:     0      2      6
Average Waiting Time: 2.67 (vs 5.33 for FCFS)
```

### 3. Priority-Based Scheduling

**Description**: Each process assigned priority (0=highest, 9=lowest).

**Features**:
- Priority levels 0-9
- Priority inheritance (prevents inversion)
- Aging mechanism (prevents starvation)

**Characteristics**:
- Good for real-time systems
- Supports priority inheritance
- Risk of starvation without aging

**Best For**: Real-time and interactive systems

**Example with Priority Inheritance**:
```
Without Inheritance:
P1 (Prio=0) waits for P3 (Prio=9) - inversion!

With Inheritance:
P3 temporarily inherits P1's priority, executes first
P1 can then execute immediately after
```

**Parameters**:
- `priority`: 0-9 (0=highest)
- `aging_interval`: Increase priority every N ticks

### 4. Round Robin (RR)

**Description**: Each process gets fixed time quantum; if not complete, goes to end of queue.

**Characteristics**:
- Fair CPU time distribution
- Good response time for interactive systems
- Preemptive scheduling
- Higher context switch overhead
- Quantum selection critical

**Best For**: Time-sharing and interactive systems

**Example (Quantum=2)**:
```
P1(5) P2(4) P3(3)

Timeline:
0-2:   P1 (remaining: 3)
2-4:   P2 (remaining: 2)
4-6:   P3 (remaining: 1)
6-8:   P1 (remaining: 1)
8-10:  P2 (done)
10-11: P3 (done)
11-12: P1 (done)
```

**Tuning**:
- **Small Quantum** (1-3): Better responsiveness, more overhead
- **Large Quantum** (5-10): Better throughput, longer waits

### 5. MLFQ (Multi-Level Feedback Queue)

**Description**: Multiple queues with adaptive level transitions based on process behavior.

**Queue Structure**:
```
Level 0 (Quantum=2):  [Interactive processes]
Level 1 (Quantum=4):  [Mixed processes]
Level 2 (Quantum=8):  [CPU-bound processes]
```

**Characteristics**:
- Adapts to process behavior
- Prevents starvation through aging
- Default in modern OSes (Linux, Windows, macOS)
- Complex but highly effective

**Promotion/Demotion Logic**:
```
If process yields CPU early (I/O operation):
  → Promote to higher priority level (better responsiveness for interactive tasks)

If process uses full quantum:
  → Demote to lower priority level (recognize CPU-bound behavior)

If process waiting too long:
  → Boost priority (prevent starvation)
```

**Best For**: General-purpose systems with mixed interactive and batch workloads

**Example**:
```
P1 (I/O-heavy, 2-1-2):    Level 0 → Level 0 → done
P2 (CPU-intensive, 8-8):  Level 0 → Level 1 → Level 2

Result: Interactive tasks get priority, batch tasks complete eventually
```

---

## Architecture

### Three-Tier Design

```
┌─────────────────────────────────────────────────┐
│   Frontend Layer (Web UI)                       │
│   index.html, CSS, JavaScript                   │
│   - Dashboard, Gantt Chart, Stats Monitor       │
└─────────────────────────────────────────────────┘
                    ↓ HTTP/JSON
┌─────────────────────────────────────────────────┐
│   Middleware Layer (Python)                     │
│   simulator.py - HTTP Server, REST API          │
│   - /simulate, /compare-all, /real-processes    │
│   - psutil integration, Report generation       │
└─────────────────────────────────────────────────┘
         ↓ Subprocess (C)    ↓ Object Call (Python)
┌──────────────────────┐  ┌──────────────────────┐
│  C Engine            │  │  Python Engine       │
│  scheduler.c         │  │  DynamicScheduler    │
│  - High performance  │  │  - Cross-platform    │
│  - All 5 algorithms  │  │  - Flexible          │
└──────────────────────┘  └──────────────────────┘
         ↓ Data Flow        ↓ Process Monitoring
┌─────────────────────────────────────────────────┐
│   Host Operating System                         │
│   psutil: CPU %, Memory, Process Info           │
└─────────────────────────────────────────────────┘
```

### Component Details

**Frontend (index.html)**:
- Real-time process visualization
- Algorithm selector and parameter controls
- Gantt chart rendering
- Performance metrics dashboard
- System statistics display

**Middleware (simulator.py)**:
- HTTP server on port 8000
- REST API endpoints for simulation
- Real OS process fetching (psutil)
- PDF report generation
- Dual-engine orchestration

**C Backend (scheduler.c)**:
- High-performance simulation (~10x faster)
- All 5 algorithms optimized in C
- I/O queue management
- JSON streaming output
- Compiled binary for production use

**Python Engine (DynamicScheduler)**:
- Cross-platform compatibility
- Identical algorithm implementations
- Buddy system memory manager
- Priority inheritance support
- Fallback when C binary unavailable

---

## Metrics

### Waiting Time
**Definition**: Total time process spends in ready queue (not executing)

**Formula**: `Waiting Time = Start Time - Arrival Time`

**Interpretation**: 
- Lower is better
- Critical metric for fairness
- High values indicate poor scheduling

**Example**:
```
Process P1: Arrives at 0, starts at 5 → Wait = 5
Process P2: Arrives at 1, starts at 2 → Wait = 1
Average Waiting Time = (5 + 1) / 2 = 3
```

### Turnaround Time
**Definition**: Total time from process arrival to completion

**Formula**: `Turnaround Time = Finish Time - Arrival Time`

**Interpretation**:
- Lower is better
- Includes waiting time + execution time
- Overall measure of system responsiveness

**Example**:
```
Process P1: Arrives 0, Finishes 10 → TAT = 10
Average TAT = sum of all TATs / number of processes
```

### Response Time
**Definition**: Time from process arrival to first execution

**Formula**: `Response Time = First Execution Start - Arrival Time`

**Interpretation**:
- Lower is better
- Critical for interactive systems
- Users perceive this as system responsiveness
- Different from waiting time (includes scheduling latency)

### CPU Utilization
**Definition**: Percentage of time CPU is executing (not idle)

**Formula**: `CPU Utilization = (Busy Ticks / Total Ticks) × 100%`

**Interpretation**:
- Higher is better
- Indicates scheduling efficiency
- Target: 80-95% for good systems
- 100% means no idle time

### Context Switches
**Definition**: Number of times scheduler switches from one process to another

**Interpretation**:
- Lower is usually better (less overhead)
- But necessary for fairness (RR has more switches)
- Each switch costs ~1-10 microseconds

**Trade-off**:
```
FCFS:      Very low context switches, poor fairness
RR:        Many context switches, good fairness
MLFQ:      Moderate switches, excellent overall performance
```

### Throughput
**Definition**: Number of processes completed per unit time

**Formula**: `Throughput = Processes Completed / Total Time`

**Interpretation**:
- Higher is better
- Indicates scheduling efficiency
- Often measured in processes/second

---

## Examples

### Example 1: Basic Usage
```bash
# Compile C backend
gcc -O2 -o scheduler scheduler.c -lm

# Run FCFS on simple workload
./scheduler 0 3 5
# Input:
1 0 5 128 1 0
2 2 3 256 1 0
3 4 2 64 1 0
RUN

# Output shows Gantt chart and metrics
```

### Example 2: Web Interface
```bash
# Start server
python simulator.py --serve

# Open browser
# http://localhost:8000

# 1. Select MLFQ algorithm
# 2. Add 5 processes with varied burst times
# 3. Click "Run Simulation"
# 4. View Gantt chart
# 5. Click "Compare All" to compare with other algorithms
# 6. Export results as PDF
```

### Example 3: Python API
```python
from simulator import Scheduler

# Create and run multiple algorithms
algorithms = ['FCFS', 'SJF', 'Priority', 'RR', 'MLFQ']
processes = [
    {'pid': 1, 'arrival': 0, 'burst': 8, 'memory': 128, 'priority': 3},
    {'pid': 2, 'arrival': 1, 'burst': 4, 'memory': 256, 'priority': 1},
    {'pid': 3, 'arrival': 2, 'burst': 2, 'memory': 64, 'priority': 2},
]

results = {}
for algo in algorithms:
    sched = Scheduler(algo=algo, quantum=4)
    for p in processes:
        sched.add_process(**p)
    results[algo] = sched.schedule()

# Compare results
for algo, result in results.items():
    print(f"{algo}: Avg Wait={result['avg_waiting_time']:.2f}, "
          f"CPU Util={result['cpu_utilization']:.2%}")
```

---

## Troubleshooting

### Issue: C Backend Won't Compile
**Solution**:
```bash
# Install GCC
# Ubuntu/Debian:
sudo apt-get install build-essential

# macOS:
brew install gcc

# Windows:
# Download MinGW or use WSL

# Verify installation:
gcc --version

# The system will fall back to Python if compilation fails
```

### Issue: Port 8000 Already in Use
**Solution**:
```bash
# Use different port
python simulator.py --serve --port 9000

# Find process using port 8000:
# Linux/macOS: lsof -i :8000
# Windows: netstat -ano | findstr :8000

# Then access: http://localhost:9000
```

### Issue: No Processes Appearing in UI
**Solution**:
```
1. Ensure burst time > 0
2. Ensure arrival time >= 0
3. Check browser console for JavaScript errors (F12)
4. Verify server is running (check terminal)
5. Try refresh browser (Ctrl+R or Cmd+R)
```

### Issue: Metrics Showing NaN or Infinity
**Solution**:
```
1. Don't set burst time to 0
2. Add at least 1 process before running
3. Clear processes and start over
4. Check for negative values in input fields
```

### Issue: "Connection Refused" Error
**Solution**:
```bash
# 1. Verify server is running:
python simulator.py --serve

# 2. Check firewall isn't blocking port 8000
# 3. Use 127.0.0.1 instead of localhost:
# http://127.0.0.1:8000

# 4. Try different port:
python simulator.py --serve --port 9000
```

---

## Performance Tuning

### For Speed
```
1. Use C backend (10x faster)
2. Increase time quantum (fewer context switches)
3. Reduce number of processes
4. Compile with -O3 flag (vs -O2)
```

### For Accuracy
```
1. Use small time quantum (1-2)
2. Enable I/O bursts for realism
3. Use MLFQ for mixed workloads
4. Test with diverse process mix
```

### Profiling
```bash
# Profile Python code
python -m cProfile -s cumulative simulator.py --serve

# Profile C code (Linux)
gcc -O2 -pg -o scheduler scheduler.c -lm
./scheduler 4 4 5 < input.txt
gprof scheduler gmon.out
```

---

## Project Files

```
enhanced-scheduler-v3/
├── README.md                            # This file
├── README.docx                          # Microsoft Word version
│
├── scheduler.c                          # C backend engine
├── scheduler[.exe]                      # Compiled binary
│
├── simulator.py                         # Python middleware
├── requirements.txt                     # Python dependencies
│
├── index.html                           # Web interface
├── style.css                            # CSS styling
├── script.js                            # JavaScript logic
│
├── OS_SCHEDULER_REPORT_COMPLETE.docx    # Full project report
├── ARCHITECTURE_DETAILED.docx           # Architecture docs
├── ABSTRACT_AND_SDGs.docx              # Abstract & SDG alignment
│
└── tests/                               # Test cases
    ├── test_fcfs.txt
    ├── test_sjf.txt
    ├── test_priority.txt
    ├── test_rr.txt
    └── test_mlfq.txt
```

---

## Contributing

Contributions are welcome! Please follow these guidelines:

1. **Fork** the repository
2. **Create** a feature branch: `git checkout -b feature/your-feature`
3. **Make changes** and test thoroughly
4. **Commit** with clear messages: `git commit -m 'Add feature: description'`
5. **Push** to branch: `git push origin feature/your-feature`
6. **Create** Pull Request with description

### Code Guidelines
- Follow Python PEP 8 style
- Use meaningful variable names
- Add docstrings to functions
- Compile C code with: `gcc -Wall -Wextra -O2`
- Test before submitting PR

---

## Limitations & Future Work

### Current Limitations
- Single CPU only (no multi-core)
- Max 64 processes (configurable in C)
- Fixed I/O burst length
- No network/disk simulation
- No process creation/termination

### Planned Enhancements
- [ ] Multi-core CPU simulation
- [ ] Advanced priority protocols (MPCP, PIP)
- [ ] Dynamic quantum adjustment
- [ ] ML-based burst time prediction
- [ ] Real-time deadline scheduling
- [ ] Energy-aware scheduling
- [ ] Docker containerization
- [ ] Web-based collaborative simulation

---

## License

This project is licensed under the **MIT License** - see LICENSE file for details.

**Attribution**: Educational project developed for OS Principles course at MEPCO Schlenk Engineering College.

---

## Support & Contact

**Project Team**:
- P Mukhesh (9517202409071)
- G S Hariish (9517202409035)
- M Rockland Rowan (9517202409094)

**For Issues/Questions**:
- GitHub Issues: [Create an issue]
- Email: [Department Email]
- Documentation: See included `.docx` files

---

## Acknowledgments

- Operating Systems Concepts (Silberschatz, Galvin, Gagne)
- Linux kernel scheduling documentation
- POSIX scheduling standards
- MEPCO Schlenk Engineering College

---

**Last Updated**: May 2026
**Version**: 3.0
**Status**: Stable