#!/usr/bin/env python3
import subprocess
import time
import re		# regular expressions
import csv
import os
import sys
try:
    import psutil	# CPU time measurement
except ImportError:
    psutil = None

def get_base_dir():
    current = os.path.dirname(os.path.abspath(__file__))
    return os.path.abspath(os.path.join(current, ".."))

PROJECT_DIR = get_base_dir()
RESULTS_FILE = os.path.join(PROJECT_DIR, "experiments", "results.csv")
MODES = ["plaintext", "tls", "e2e"]
PAYLOAD_SIZES = [64, 1024, 16384]
WAN_DELAYS = ["20ms", "100ms", "200ms"]
REPETITIONS = 3
NUM_MESSAGES = 1000

FIELDNAMES = [
    "mode", "payload_bytes", "wan_delay", "run",
    "tcp_hs_ms", "tls_hs_ms", "e2e_hs_ms", "tot_hs_ms",
    "crypto_ovh_bytes", "app_rtt_ms", "cpu_client_pct", "cpu_server_pct"
]

def set_wan_delay(delay_str):
    cmd = ["bash", os.path.join(PROJECT_DIR, "topology", "set_delay.sh"), delay_str]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)	# launches the server as asynchronous bg process - DEVNULL: executes the scripts and silences terminal logs - check=True: if a cmd fails continue silently

def parse_client_output(output):
    # parse metrics printed by exp_client.py
    tcp_hs = 0.0
    tls_hs = 0.0
    e2e_hs = 0.0
    tot_hs = 0.0
    ovh = 0
    avg_rtt = 0.0
    cpu_client = 0.0
    
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("HANDSHAKE:"):
            m = re.match(r"HANDSHAKE:tcp=([\d\.]+):tls=([\d\.]+):e2e=([\d\.]+):total=([\d\.]+)", line)
            if m:
                tcp_hs, tls_hs, e2e_hs, tot_hs = map(float, m.groups())
        elif line.startswith("OVERHEAD:"):
            m = re.match(r"OVERHEAD:(\d+)", line)
            if m:
                ovh = int(m.group(1))
        elif line.startswith("AVG_RTT:"):
            m = re.match(r"AVG_RTT:([\d\.]+)", line)
            if m:
                avg_rtt = float(m.group(1))
        elif line.startswith("CPU_CLIENT:"):
            m = re.match(r"CPU_CLIENT:([\d\.]+)", line)	# % of CPU used by client
            if m:
                cpu_client = float(m.group(1))
                
    return tcp_hs, tls_hs, e2e_hs, tot_hs, ovh, avg_rtt, cpu_client

def load_completed_runs():
    # smart complete: check if results.csv already has valid runs with current schema
    completed = set()
    if not os.path.exists(RESULTS_FILE) or "--fresh" in sys.argv:
        return completed
    try:
        with open(RESULTS_FILE, mode='r', newline='') as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != FIELDNAMES:
                return set()  # schema upgraded, start fresh
            for row in reader:
                if float(row.get("tot_hs_ms", 0)) > 0 and float(row.get("app_rtt_ms", 0)) > 0:
                    key = (row["mode"], int(row["payload_bytes"]), row["wan_delay"], int(row["run"]))
                    completed.add(key)
    except Exception:
        return set()
    return completed

def run_single_experiment(mode, payload_size, delay_str, run_idx):
    server_cmd = ["ip", "netns", "exec", "relay", "python3", os.path.join(PROJECT_DIR, "src", "exp_server.py"), mode]
    server_proc = subprocess.Popen(server_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.4)  # allow server socket to bind
    
    server_psutil = psutil.Process(server_proc.pid) if (psutil and server_proc.pid) else None
    srv_t0 = (server_psutil.cpu_times().user + server_psutil.cpu_times().system) if server_psutil else 0.0
    wall_t0 = time.perf_counter()
        
    recipient_proc = None
    if mode == "e2e":
        # spawn client2 (recipient) in client2 namespace
        recip_cmd = ["ip", "netns", "exec", "client2", "python3", os.path.join(PROJECT_DIR, "src", "exp_client.py"), "e2e", str(payload_size), str(NUM_MESSAGES), "recipient"]
        recipient_proc = subprocess.Popen(recip_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.4)
        
    # spawn client1 (sender) in client1 namespace
    client_cmd = ["ip", "netns", "exec", "client1", "python3", os.path.join(PROJECT_DIR, "src", "exp_client.py"), mode, str(payload_size), str(NUM_MESSAGES)]
    res = subprocess.run(client_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    
    wall_t1 = time.perf_counter()
    srv_t1 = (server_psutil.cpu_times().user + server_psutil.cpu_times().system) if server_psutil else 0.0
    wall_dt = max(wall_t1 - wall_t0, 1e-6)
    cpu_server = min(100.0, ((srv_t1 - srv_t0) / wall_dt) * 100.0)
    
    # clean up background server and recipient
    server_proc.terminate()
    try:
        server_proc.wait(timeout=1)
    except subprocess.TimeoutExpired:
        server_proc.kill()
        
    if recipient_proc:
        recipient_proc.terminate()
        try:
            recipient_proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            recipient_proc.kill()
            
    tcp_hs, tls_hs, e2e_hs, tot_hs, ovh, avg_rtt, cpu_client = parse_client_output(res.stdout)
    return {
        "mode": mode,
        "payload_bytes": payload_size,
        "wan_delay": delay_str,
        "run": run_idx,
        "tcp_hs_ms": f"{tcp_hs:.3f}",
        "tls_hs_ms": f"{tls_hs:.3f}",
        "e2e_hs_ms": f"{e2e_hs:.3f}",
        "tot_hs_ms": f"{tot_hs:.3f}",
        "crypto_ovh_bytes": ovh,
        "app_rtt_ms": f"{avg_rtt:.3f}",
        "cpu_client_pct": f"{cpu_client:.3f}",
        "cpu_server_pct": f"{cpu_server:.3f}"
    }

def main():
    print("=" * 75)
    print("Starting Smart 81-Condition Benchmark Suite (3 modes x 3 sizes x 3 delays x 3 runs):-")
    print("=" * 75)
    
    os.makedirs(os.path.dirname(RESULTS_FILE), exist_ok=True)
    completed = load_completed_runs()
    
    if completed:
        print(f"Smart Resume: Found {len(completed)}/81 completed runs in results.csv. Completing remaining runs...")
        file_mode = 'a'
        write_header = False
    else:
        file_mode = 'w'
        write_header = True
        
    with open(RESULTS_FILE, mode=file_mode, newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        if write_header:
            writer.writeheader()
            f.flush()		# immediately save
            
        condition_idx = 1
        for delay in WAN_DELAYS:
            delay_needed = any((m, s, delay, r) not in completed for m in MODES for s in PAYLOAD_SIZES for r in range(1, REPETITIONS + 1))
            if delay_needed:
                print(f"\nApplying WAN Backbone Delay: {delay}...")
                set_wan_delay(delay)
                time.sleep(0.3)
                
            for mode in MODES:
                for size in PAYLOAD_SIZES:
                    for run_idx in range(1, REPETITIONS + 1):
                        key = (mode, size, delay, run_idx)
                        if key in completed:
                            print(f"[{condition_idx:02d}/81] Mode: {mode:9s} | Size: {size:5d}B | Delay: {delay:5s} | Run {run_idx}/3 -> [SKIPPED - ALREADY COMPLETE]")
                            condition_idx += 1
                            continue
                            
                        row = run_single_experiment(mode, size, delay, run_idx)
                        writer.writerow(row)
                        f.flush()
                        
                        print(f"[{condition_idx:02d}/81] Mode: {mode:9s} | Size: {size:5d}B | Delay: {delay:5s} | Run {run_idx}/3 -> "
                              f"HS: {float(row['tot_hs_ms']):6.2f}ms | RTT: {float(row['app_rtt_ms']):6.2f}ms | OVH: {row['crypto_ovh_bytes']:2d}B | CPU: {row['cpu_client_pct']}%")
                        condition_idx += 1
                        
    print("\n" + "=" * 75)
    print("ALL 81 EVALUATION RUNS COMPLETED SUCCESSFULLY!")
    print(f"Data saved to: {RESULTS_FILE}")
    print("=" * 75)

if __name__ == '__main__':
    main()
