# Secure Messaging over TLS 1.3 with End-to-End Encryption

CS3001 Computer Networks, Project 2: Handshake and Overhead Analysis
National University of Computer and Emerging Sciences (FAST-NUCES), Karachi

**Team:** Umaima Manzoor (24K-0501), Fabiha Siddiqui (24K-1022)

A TCP relay with length-prefixed framing, run and measured in three modes:

| Mode | Port | Path measured | Who can read messages |
|---|---|---|---|
| Plaintext | 9999 | client1 → relay → client1 | anyone on the path, relay |
| TLS 1.3 (local CA) | 9998 | client1 → relay → client1 | client1, relay |
| TLS 1.3 + E2E (PyNaCl Box) | 9997 | client1 → relay → client2 → relay → client1 | client1, client2 |

See [ARCHITECTURE.md](ARCHITECTURE.md) for the topology, addressing plan and flows.

## Repository layout

```
src/          exp_server.py, exp_client.py   benchmark relay and client (all modes)
              relay_server.py, client.py     interactive plaintext demo
              relay_tls.py, client_tls.py    interactive TLS demo
              relay_e2e.py, client_e2e.py    interactive E2E demo
topology/     setup_topology.sh, set_delay.sh
captures/     generate_captures.sh, .pcapng traces, screenshots/
experiments/  run_experiments.py, compute_metrics.py, results.csv
certs/        CA, server certificate, client keys, pinned fingerprints
report/       make_report.py, Technical_Report.md / .docx / .pdf, fast_logo.jpg, figures
"CN Project Proposal (Revised)" .docx / .pdf   project proposal
```

## Requirements

Linux with root access (network namespaces and `tc netem`), Python 3, OpenSSL, tshark.

```bash
sudo apt install -y python3 python3-pip openssl tshark iproute2
sudo apt install -y python3-nacl python3-psutil
# only needed to rebuild the report
sudo apt install -y python3-matplotlib python3-docx python3-pil libreoffice
```

Clone to `~/CN_Project` (the capture script expects this path).

## 1. Server certificate

The server private key is not stored in the repository, so create it once after cloning:

```bash
openssl req -new -newkey rsa:2048 -nodes -keyout certs/server.key -out /tmp/server.csr \
  -subj "/C=PK/ST=Sindh/L=Karachi/O=FAST-NUCES/OU=CS3001/CN=relay"

printf '%s\n' "basicConstraints=CA:FALSE" \
  "keyUsage=critical,digitalSignature,keyEncipherment" \
  "extendedKeyUsage=serverAuth" \
  "authorityKeyIdentifier=keyid" \
  "subjectAltName=DNS:relay,DNS:localhost,IP:10.0.3.2,IP:127.0.0.1" > /tmp/server.ext

openssl x509 -req -in /tmp/server.csr -CA certs/ca.crt -CAkey certs/ca.key -CAcreateserial \
  -out certs/server.crt -days 365 -extfile /tmp/server.ext

openssl verify -CAfile certs/ca.crt certs/server.crt
```

If you create a new CA instead, add `-addext "keyUsage=critical,keyCertSign,cRLSign"`; newer Python versions reject a CA without it.

To create new client keys and matching fingerprints:

```bash
python3 - <<'EOF'
import json, hashlib, nacl.public
pins = {}
for name in ("client1", "client2"):
    sk = nacl.public.PrivateKey.generate()
    open(f"certs/{name}.sk", "wb").write(bytes(sk))
    open(f"certs/{name}.pk", "wb").write(bytes(sk.public_key))
    pins[f"{name}_sha256"] = hashlib.sha256(bytes(sk.public_key)).hexdigest()
json.dump(pins, open("certs/pinned_fingerprints.json", "w"), indent=2)
EOF
```

## 2. Build the network

```bash
sudo bash topology/setup_topology.sh
sudo bash topology/set_delay.sh 20          # target RTT in ms: 20, 100 or 200
sudo ip netns exec client1 ping -c 3 10.0.3.2
```

## 3. Run each mode

Arguments: `exp_client.py <mode> <payload_bytes> <messages> [recipient]`.

```bash
# Plaintext
sudo ip netns exec relay   python3 src/exp_server.py plaintext
sudo ip netns exec client1 python3 src/exp_client.py plaintext 64 1000

# TLS 1.3
sudo ip netns exec relay   python3 src/exp_server.py tls
sudo ip netns exec client1 python3 src/exp_client.py tls 64 1000

# TLS + E2E (start in this order; same message count on both clients)
sudo ip netns exec relay   python3 src/exp_server.py e2e
sudo ip netns exec client2 python3 src/exp_client.py e2e 64 1000 recipient
sudo ip netns exec client1 python3 src/exp_client.py e2e 64 1000
```

Run each command in its own terminal. The client prints handshake times (`tcp`, `tls`, `e2e`), mean message RTT, E2E overhead and client CPU. The largest payload that fits the 64 KiB frame limit in E2E mode is 65,496 bytes.

### Interactive demos

```bash
sudo ip netns exec relay   python3 src/relay_server.py
sudo ip netns exec client1 python3 src/client.py

sudo ip netns exec relay   python3 src/relay_tls.py      # prints what the relay can read
sudo ip netns exec client1 python3 src/client_tls.py

sudo ip netns exec relay   python3 src/relay_e2e.py      # prints only ciphertext
sudo ip netns exec client2 python3 src/client_e2e.py recipient
sudo ip netns exec client1 python3 src/client_e2e.py sender
```

## 4. Security tests

Start the matching server (and, for E2E, the recipient with message count 1) before each test.

```bash
sudo ip netns exec client1 python3 src/exp_client.py --tamper-cert     # wrong host name, TLS rejects
sudo ip netns exec client1 python3 src/exp_client.py --tamper-key      # replaced peer key, fingerprint check rejects
sudo ip netns exec client1 python3 src/exp_client.py --tamper-cipher   # flipped byte, recipient MAC check rejects
```

## 5. Packet captures

```bash
sudo bash captures/generate_captures.sh
```

Captures five 64 B messages per mode on `veth-relay` at 20 ms RTT. Useful Wireshark filters: `tcp.port == 9999`, `tcp.port == 9998`, `tls.handshake`.

## 6. Experiments

3 modes × 3 payload sizes (64 B, 1 KB, 16 KB) × 3 RTTs (20, 100, 200 ms) × 3 runs, 1,000 messages per run.

```bash
sudo python3 experiments/run_experiments.py            # resumes, runs only what is missing
sudo python3 experiments/run_experiments.py --fresh    # starts again from zero
python3 experiments/compute_metrics.py                 # writes experiments/summary_tables.csv
```

The 200 ms runs take the longest. Run on an otherwise idle machine.

`results.csv` columns: `tcp_hs_ms`, `tls_hs_ms`, `e2e_hs_ms`, `tot_hs_ms` (setup time), `crypto_ovh_bytes` (E2E bytes added per message), `app_rtt_ms` (mean message RTT), `cpu_client_pct`, `cpu_server_pct`.

## 7. Rebuild the report

```bash
python3 report/make_report.py
libreoffice --headless --convert-to pdf --outdir report report/Technical_Report.docx
```

The script reads `experiments/results.csv` and `captures/screenshots/`, uses the logo at `report/fast_logo.jpg`, and writes the figures, `report/Technical_Report.md` and `report/Technical_Report.docx`. Make text changes in `make_report.py`, because rebuilding overwrites both report files.

## Troubleshooting

| Problem | Fix |
|---|---|
| `CERTIFICATE_VERIFY_FAILED` | Recreate the server certificate (step 1) |
| `FileNotFoundError: server.key` | Step 1 has not been run |
| `Address already in use` | Stop the earlier server: `sudo pkill -f exp_server.py` |
| `Cannot find device` / no route | Run `setup_topology.sh` again |
