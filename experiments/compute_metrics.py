#!/usr/bin/env python3
# compute statistical metrics and measure real wire bytes from .pcapng captures :-
import csv
import math
import os
import sys
import subprocess
from collections import defaultdict	# grouping 81 into categories

def get_base_dir():
    current = os.path.dirname(os.path.abspath(__file__))
    return os.path.abspath(os.path.join(current, ".."))

PROJECT_DIR = get_base_dir()
RESULTS_FILE = os.path.join(PROJECT_DIR, "experiments", "results.csv")
SUMMARY_FILE = os.path.join(PROJECT_DIR, "experiments", "summary_tables.csv")
CAPTURES_DIR = os.path.join(PROJECT_DIR, "captures")

def calculate_stats(values):
    if not values:	# not using built-in func bcoz they throw exception when it has 0 or 1 value
        return 0.0, 0.0
    n = len(values)
    mean = sum(values) / n
    if n > 1:
        variance = sum((x - mean) ** 2 for x in values) / (n - 1)
        std_dev = math.sqrt(variance)
    else:
        std_dev = 0.0
    return mean, std_dev

def measure_wire_bytes_from_capture(mode, payload_size):
    # measure real frame lengths from captured .pcapng files using tshark :-
    capture_file = os.path.join(CAPTURES_DIR, f"{mode}_capture.pcapng")
    
    if os.path.exists(capture_file):
        try:
            # extract frame.len for all tcp data frames (request + response) :-
            cmd = ["tshark", "-r", capture_file, "-Y", "tcp.len > 0", "-T", "fields", "-e", "frame.len"]	# read the .cpcapng - display filter (with payload) - output rawtext values - only frame length in bytes
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)	# in string
            frame_lens = [int(line.strip()) for line in res.stdout.splitlines() if line.strip().isdigit()]
            
            if frame_lens:
                # average data frame size across the capture :-
                avg_frame_size = sum(frame_lens) / len(frame_lens)
                # 2 frames per round-trip (request + ACK) :-
                total_wire_bytes = avg_frame_size * 2
                wire_ratio = total_wire_bytes / float(payload_size)
                return int(avg_frame_size), wire_ratio, "Measured (pcapng)"
        except Exception:
            pass

    # fallback calculation if capture file not yet generated :-
    ETH_IP_TCP = 14 + 20 + 20  # 54 bytes
    FRAMING = 4                # 4-byte length prefix
    
    if mode == 'plaintext':
        tls_overhead = 0
        crypto_overhead = 0
    elif mode == 'tls':
        records = math.ceil((payload_size + FRAMING) / 16384)	# no of packets
        tls_overhead = records * 22  # 5B header + 1B inner type + 16B Poly1305 MAC
        crypto_overhead = 0
    elif mode == 'e2e':
        crypto_overhead = 40  # 24B nonce + 16B Poly1305 MAC
        records = math.ceil((payload_size + crypto_overhead + FRAMING) / 16384)
        tls_overhead = records * 22
        
    frame_size = ETH_IP_TCP + tls_overhead + FRAMING + payload_size + crypto_overhead
    total_wire_bytes = frame_size * 2
    byte_ratio = total_wire_bytes / payload_size
    return frame_size, byte_ratio, "Calculated"

def parse_delay_ms(delay_str):
    return float(delay_str.replace("ms", ""))	# removes prefixes & units

def main():
    if not os.path.exists(RESULTS_FILE):
        print(f"Error: {RESULTS_FILE} not found. Please run experiments/run_experiments.py first!")
        sys.exit(1)
        
    grouped_data = defaultdict(lambda: defaultdict(list))
    
    with open(RESULTS_FILE, mode='r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            mode = row['mode']
            size = int(row['payload_bytes'])
            delay = row['wan_delay']
            
            key = (mode, size, delay)
            grouped_data[key]['tot_hs'].append(float(row['tot_hs_ms']))
            grouped_data[key]['ovh'].append(int(row['crypto_ovh_bytes']))
            grouped_data[key]['rtt'].append(float(row['app_rtt_ms']))
            grouped_data[key]['cpu_c'].append(float(row['cpu_client_pct']))
            grouped_data[key]['cpu_s'].append(float(row['cpu_server_pct']))
            
    summary_rows = []
    
    print("=" * 125)
    print("CN PROJECT: STATISTICAL EVALUATION SUMMARY TABLE (Mean ± StdDev):-")
    print("=" * 125)
    print(f"{'Mode':<10} | {'Size':<6} | {'WAN RTT':<7} | {'HS (ms)':<15} | {'HS (RTTs)':<10} | {'Msg RTT (ms)':<15} | {'Crypto OVH':<10} | {'Wire/Payload':<12} | {'CPU (Cl/Srv)':<14}")
    print("-" * 125)
    
    modes = ['plaintext', 'tls', 'e2e']
    sizes = [64, 1024, 16384]
    delays = ['20ms', '100ms', '200ms']
    
    for mode in modes:
        for size in sizes:
            for delay in delays:
                key = (mode, size, delay)
                data = grouped_data[key]
                if not data['tot_hs']:
                    continue
                
                hs_mean, hs_std = calculate_stats(data['tot_hs'])
                rtt_mean, rtt_std = calculate_stats(data['rtt'])
                ovh_mean, _ = calculate_stats(data['ovh'])
                cpu_c_mean, _ = calculate_stats(data['cpu_c'])
                cpu_s_mean, _ = calculate_stats(data['cpu_s'])
                
                wan_rtt_val = parse_delay_ms(delay)
                normalized_hs_rtts = hs_mean / wan_rtt_val if wan_rtt_val > 0 else 0.0
                
                # measured real wire bytes from capture :-
                frame_bytes, wire_ratio, source = measure_wire_bytes_from_capture(mode, size)
                
                hs_str = f"{hs_mean:.2f} ± {hs_std:.2f}"
                rtt_str = f"{rtt_mean:.2f} ± {rtt_std:.2f}"
                cpu_str = f"{cpu_c_mean:.1f}% / {cpu_s_mean:.1f}%"
                
                print(f"{mode:<10} | {size:<6} | {delay:<7} | {hs_str:<15} | {normalized_hs_rtts:<10.2f} | {rtt_str:<15} | {int(ovh_mean):<3d} B      | {wire_ratio:<12.2f} | {cpu_str:<14}")
                
                summary_rows.append({
                    "mode": mode,
                    "payload_bytes": size,
                    "wan_delay": delay,
                    "handshake_ms_mean": f"{hs_mean:.3f}",
                    "handshake_ms_std": f"{hs_std:.3f}",
                    "handshake_rtts": f"{normalized_hs_rtts:.3f}",
                    "app_rtt_ms_mean": f"{rtt_mean:.3f}",
                    "app_rtt_ms_std": f"{rtt_std:.3f}",
                    "crypto_overhead_bytes": int(ovh_mean),
                    "wire_frame_bytes": frame_bytes,
                    "wire_to_payload_ratio": f"{wire_ratio:.3f}",
                    "wire_measurement_source": source,
                    "client_cpu_pct": f"{cpu_c_mean:.2f}",
                    "server_cpu_pct": f"{cpu_s_mean:.2f}"
                })
                
    # save structured summary csv :-
    with open(SUMMARY_FILE, mode='w', newline='') as f:
        fieldnames = [
            "mode", "payload_bytes", "wan_delay",
            "handshake_ms_mean", "handshake_ms_std", "handshake_rtts",
            "app_rtt_ms_mean", "app_rtt_ms_std",
            "crypto_overhead_bytes", "wire_frame_bytes", "wire_to_payload_ratio",
            "wire_measurement_source", "client_cpu_pct", "server_cpu_pct"
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summary_rows)
        
    print("-" * 125)
    print(f"[+] Summary table successfully written to: {SUMMARY_FILE}\n")

if __name__ == '__main__':
    main()
