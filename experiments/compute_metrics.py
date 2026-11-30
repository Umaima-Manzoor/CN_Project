import os
import csv
import statistics	# for mean and sd

SUDO_USER = os.environ.get('SUDO_USER', os.environ.get('USER', 'umaima'))
PROJECT_DIR = f"/home/{SUDO_USER}/CN_Project"
RESULTS_CSV = f"{PROJECT_DIR}/experiments/results.csv"
SUMMARY_CSV = f"{PROJECT_DIR}/experiments/summary_tables.csv"

def main():
    if not os.path.exists(RESULTS_CSV):
        print(f"Error: {RESULTS_CSV} not found!")
        return

    data = {}
    with open(RESULTS_CSV, "r") as f:
        reader = csv.DictReader(f)	# as a single dict with first row as keys
        for row in reader:
            key = (row['mode'], int(row['size']), int(row['rtt']))
            if key not in data:
                data[key] = {
                    'tcp_hs': [],
                    'tls_hs': [],
                    'e2e_hs': [],
                    'total_hs': [],
                    'overhead': [],
                    'rtt': []
                }
            data[key]['tcp_hs'].append(float(row['tcp_hs_ms']))
            data[key]['tls_hs'].append(float(row['tls_hs_ms']))
            data[key]['e2e_hs'].append(float(row['e2e_hs_ms']))
            data[key]['total_hs'].append(float(row['total_hs_ms']))
            data[key]['overhead'].append(int(row['e2e_overhead_bytes']))
            data[key]['rtt'].append(float(row['avg_rtt_ms']))

    def calc_stats(lst):
        m = statistics.mean(lst) if lst else 0.0
        s = statistics.stdev(lst) if len(lst) > 1 else 0.0
        return m, s

    summary_rows = []

    print("\n")
    print(f"{'MODE':<10} | {'SIZE':<6} | {'TARGET RTT':<10} | {'TOTAL HS (ms)':<18} | {'AVG RTT (ms)':<18} | {'OVERHEAD (B)':<12}")
    print("\n")

    for (mode, size, rtt), metrics in sorted(data.items(), key=lambda x: (x[0][0], x[0][1], x[0][2])):
        ths_m, ths_s = calc_stats(metrics['total_hs'])
        rtt_m, rtt_s = calc_stats(metrics['rtt'])
        ovh_m, _ = calc_stats(metrics['overhead'])

        hs_str = f"{ths_m:.2f} ± {ths_s:.2f}"
        rtt_str = f"{rtt_m:.2f} ± {rtt_s:.2f}"
        ovh_str = f"{int(ovh_m)}"

        print(f"{mode:<10} | {size:<6} | {rtt:<10} | {hs_str:<18} | {rtt_str:<18} | {ovh_str:<12}")

        summary_rows.append({
            'mode': mode,
            'size': size,
            'rtt': rtt,
            'hs_mean': ths_m,
            'hs_std': ths_s,
            'rtt_mean': rtt_m,
            'rtt_std': rtt_s,
            'overhead': int(ovh_m)
        })

    print("\n")

    with open(SUMMARY_CSV, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["mode", "size_bytes", "rtt_target_ms", "hs_mean_ms", "hs_std_ms", "rtt_mean_ms", "rtt_std_ms", "overhead_bytes"])
        for r in summary_rows:
            writer.writerow([r['mode'], r['size'], r['rtt'], f"{r['hs_mean']:.3f}", f"{r['hs_std']:.3f}", f"{r['rtt_mean']:.3f}", f"{r['rtt_std']:.3f}", r['overhead']])

    print(f"Summary saved to: {SUMMARY_CSV}")

if __name__ == "__main__":
    main()
