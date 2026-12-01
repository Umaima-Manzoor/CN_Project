# CS3001 Computer Networks — Project 2
## Multi-Hop Secure Relay Network: Design, Analysis, and Empirical Evaluation

### Project Team & Engineering Roles
* **Umaima Manzoor (24K-0501)** — *Transport, Infrastructure & Network Core Lead*
* **Fabiha Siddiqui (24K-1022)** — *Security, Cryptography & Evaluation Lead*

---

## 1. Executive Summary & Architecture Overview

This project implements and empirically evaluates a **Multi-Hop Zero-Trust Secure Relay Architecture** deployed across Linux Network Namespaces (`ip netns`) in a virtual 4-subnet routed environment. 

The system compares three distinct security paradigms for inter-client messaging:

1. **Insecure Plaintext Relay (`TCP/9999`):** Pure TCP with direct message reflection. Vulnerable to eavesdropping, packet modification, and relay inspection.
2. **Hop-by-Hop TLS 1.3 (`TCP/9998`):** Encrypted transit tunnels terminated at the relay (`client1` <-> `relay` <-> `client2`). Protects against wiretap in Transit Subnet B and Observer Subnet D, but exposes plaintext application data to a compromised or curious relay server.
3. **Zero-Trust End-to-End Cryptography (`TCP/9997`):** Dual-layer security combining an outer TLS 1.3 transport tunnel with an inner cryptographic envelope using **Curve25519 Diffie-Hellman key exchange**, **XSalsa20 stream cipher encryption**, and **Poly1305 MAC authentication** (`nacl.public.Box`), reinforced by SHA-256 public key fingerprint pinning against a pre-shared trust store (`certs/pinned_fingerprints.json`). Application data remains mathematically opaque to the relay server.

---

## 2. Network Topology & Addressing Plan

The virtual testbed is constructed using Linux Network Namespaces, software bridges (`br0`), virtual Ethernet pairs (`veth`), and Linux kernel IPv4 forwarding:

```
+------------------------------------------------------------------------------------+
|  SUBNET A: 10.0.1.0/24 (Client LAN)                                                |
|  +--------------------+    +--------------------+                                  |
|  | client1 (10.0.1.2) |    | client2 (10.0.1.3) |                                  |
|  +---------+----------+    +---------+----------+                                  |
|            | veth-c1                 | veth-c2                                     |
|            +------------+------------+                                             |
|                         |                                                          |
|             +-----------+-----------+                                              |
|             |      br0 (10.0.1.1)   |                                              |
|             |   Router 1 (r1 netns) |                                              |
|             |  veth-r1b: 10.0.2.1   |                                              |
+-------------+-----------+-----------+----------------------------------------------+
                          |
             [ SUBNET B: 10.0.2.0/30 (WAN Backbone) ]  <-- netem delay: 20ms
                          |
+-------------+-----------+-----------+----------------------------------------------+
|             |  veth-r2b: 10.0.2.2   |                                              |
|             |   Router 2 (r2 netns) |                                              |
|             +----+-------------+----+                                              |
|                  |             |                                                   |
+------------------+-------------+---------------------------------------------------+
                   |             |
+------------------+----+   +----+---------------------------------------------------+
| SUBNET C: 10.0.3.0/24 |   | SUBNET D: 10.0.4.0/24 (Observer Tap)                  |
| +-------------------+ |   | +---------------------------------------------------+ |
| |  relay (10.0.3.2) | |   | | observer (10.0.4.2)                               | |
| |  Port 9999: Plain | |   | | Promiscuous tshark packet capture & sniffing      | |
| |  Port 9998: TLS   | |   | +---------------------------------------------------+ |
| |  Port 9997: E2E   | |   +-------------------------------------------------------+
| +-------------------+ |
+-----------------------+
```

### IP Addressing Table

| Node / Interface | Namespace | IP Address | Subnet / Role |
| :--- | :--- | :--- | :--- |
| `client1` (`veth-c1`) | `client1` | `10.0.1.2/24` | Subnet A (Sender) |
| `client2` (`veth-c2`) | `client2` | `10.0.1.3/24` | Subnet A (Receiver / Responder) |
| `r1` (`br0`) | `r1` | `10.0.1.1/24` | Subnet A Default Gateway |
| `r1` (`veth-r1b`) | `r1` | `10.0.2.1/30` | Subnet B WAN Transit Link |
| `r2` (`veth-r2b`) | `r2` | `10.0.2.2/30` | Subnet B WAN Transit Link |
| `r2` (`veth-r2r`) | `r2` | `10.0.3.1/24` | Subnet C Default Gateway |
| `r2` (`veth-r2c`) | `r2` | `10.0.4.1/24` | Subnet D Default Gateway |
| `relay` (`veth-rr`) | `relay` | `10.0.3.2/24` | Subnet C (Zero-Trust Relay Server) |
| `observer` (`veth-rc`) | `observer` | `10.0.4.2/24` | Subnet D (Adversary / Capture Tap) |

---

## 3. Repository Directory Structure

```
cs3001-project-2/
├── certs/                          # X.509 certificates and Curve25519 key store
│   ├── ca.crt                      # Local Root Certificate Authority
│   ├── server.crt / server.key     # Relay Server TLS 1.3 Certificate & Private Key
│   ├── client1.sk / client1.pk     # client1 Curve25519 Secret & Public Key
│   ├── client2.sk / client2.pk     # client2 Curve25519 Secret & Public Key
│   └── pinned_fingerprints.json    # Pre-shared SHA-256 Public Key Fingerprint Trust Store
├── topology/
│   ├── setup_topology.sh           # Virtual network namespace & routing setup
│   └── set_delay.sh                # Netem WAN transit delay configuration (20ms)
├── src/
│   ├── client.py                   # Insecure Plaintext TCP Client (Port 9999)
│   ├── relay_server.py             # Insecure Plaintext TCP Relay (Port 9999)
│   ├── client_tls.py               # Hop-by-Hop TLS 1.3 Client (Port 9998)
│   ├── relay_tls.py                # Hop-by-Hop TLS 1.3 Relay (Port 9998)
│   ├── client_e2e.py               # Zero-Trust E2E Client (Port 9997)
│   ├── relay_e2e.py                # Zero-Trust E2E Relay (Port 9997)
│   ├── exp_client.py               # Automated 1,000-Message Benchmark Client
│   └── exp_server.py               # Automated 1,000-Message Benchmark Relay
├── captures/
│   ├── generate_captures.sh        # Automated tshark capture generator script
│   ├── plaintext_capture.pcapng    # Verified capture for Port 9999
│   ├── tls_capture.pcapng          # Verified capture for Port 9998
│   └── e2e_capture.pcapng          # Verified capture for Port 9997
├── experiments/
│   ├── run_experiments.py          # Benchmark orchestrator across all modes
│   ├── compute_metrics.py          # Metrics processor & tshark frame length parser
│   ├── results.csv                 # Raw 1,000-message benchmark outputs
│   └── summary_tables.csv          # Formatted empirical summary tables
├── report/
│   ├── generate_plots.py           # Matplotlib script generating 12 IEEE figures
│   ├── figures/                    # 12 high-resolution IEEE evaluation charts
│   └── main.tex                    # 6-10 page IEEE double-column conference paper
└── README.md                       # Complete project and user guide
```

---

## 4. Key & Certificate Generation

To set up the complete PKI infrastructure and Curve25519 trust store:

### Step 4.1: Generate Local X.509 Root CA & Relay Server TLS Certificate
```bash
mkdir -p certs

# 1. Generate Root CA private key and self-signed certificate
openssl req -x509 -newkey rsa:4096 -nodes -keyout certs/ca.key -out certs/ca.crt -days 365 \
    -subj "/C=PK/ST=Sindh/L=Karachi/O=FAST-NUCES/OU=CS3001-Lab/CN=Lab-RootCA"

# 2. Generate Relay Server private key and CSR
openssl req -new -newkey rsa:2048 -nodes -keyout certs/server.key -out certs/server.csr \
    -subj "/C=PK/ST=Sindh/L=Karachi/O=FAST-NUCES/OU=CS3001-Lab/CN=relay.lab.local"

# 3. Create SAN Extension Configuration
cat > certs/server.ext << 'EOF'
authorityKeyIdentifier=keyid,issuer
basicConstraints=CA:FALSE
keyUsage = digitalSignature, nonRepudiation, keyEncipherment, dataEncipherment
subjectAltName = @alt_names

[alt_names]
DNS.1 = relay.lab.local
IP.1 = 10.0.3.2
EOF

# 4. Sign Relay Certificate with Root CA
openssl x509 -req -in certs/server.csr -CA certs/ca.crt -CAkey certs/ca.key -CAcreateserial \
    -out certs/server.crt -days 365 -extfile certs/server.ext

chmod 600 certs/ca.key certs/server.key
```

### Step 4.2: Generate Curve25519 Keypairs & Pinned Fingerprints
```bash
python3 -c '
import json, hashlib, nacl.public

sk1 = nacl.public.PrivateKey.generate()
with open("certs/client1.sk", "wb") as f: f.write(bytes(sk1))
with open("certs/client1.pk", "wb") as f: f.write(bytes(sk1.public_key))

sk2 = nacl.public.PrivateKey.generate()
with open("certs/client2.sk", "wb") as f: f.write(bytes(sk2))
with open("certs/client2.pk", "wb") as f: f.write(bytes(sk2.public_key))

pins = {
    "client1": hashlib.sha256(bytes(sk1.public_key)).hexdigest(),
    "client2": hashlib.sha256(bytes(sk2.public_key)).hexdigest()
}
with open("certs/pinned_fingerprints.json", "w") as f: json.dump(pins, f, indent=2)

print(":- Curve25519 keypairs and pinned_fingerprints.json successfully created.")
'
```

---

## 5. Quick Start: Virtual Testbed Setup

### Step 5.1: Initialize Namespaces & Routes
```bash
sudo bash topology/setup_topology.sh
```

### Step 5.2: Configure 20ms WAN Delay
```bash
sudo bash topology/set_delay.sh 20ms
```

### Step 5.3: Verify Multi-Hop Connectivity
```bash
sudo ip netns exec client1 ping -c 3 10.0.3.2
```

---

## 6. Running Interactive Mode Tests

All test client scripts send an automated `b"A" * 64` payload without blocking on keyboard input.

### Mode 1: Insecure Plaintext (`TCP/9999`)
```bash
# Terminal 1: Start Plaintext Relay
sudo ip netns exec relay python3 src/relay_server.py --port 9999

# Terminal 2: Start Receiver (client2)
sudo ip netns exec client2 python3 src/client.py --relay 10.0.3.2 --port 9999 --role receiver --mode plain

# Terminal 3: Start Sender (client1)
sudo ip netns exec client1 python3 src/client.py --relay 10.0.3.2 --port 9999 --role sender --mode plain
```

### Mode 2: Hop-by-Hop TLS 1.3 (`TCP/9998`)
```bash
# Terminal 1: Start TLS Relay
sudo ip netns exec relay python3 src/relay_tls.py --port 9998 --cert certs/server.crt --key certs/server.key

# Terminal 2: Start Receiver (client2)
sudo ip netns exec client2 python3 src/client_tls.py --relay 10.0.3.2 --port 9998 --role receiver --ca certs/ca.crt

# Terminal 3: Start Sender (client1)
sudo ip netns exec client1 python3 src/client_tls.py --relay 10.0.3.2 --port 9998 --role sender --ca certs/ca.crt
```

### Mode 3: Zero-Trust End-to-End Cryptography (`TCP/9997`)
```bash
# Terminal 1: Start Zero-Trust Relay
sudo ip netns exec relay python3 src/relay_e2e.py --port 9997 --cert certs/server.crt --key certs/server.key

# Terminal 2: Start E2E Receiver (client2)
sudo ip netns exec client2 python3 src/client_e2e.py --relay 10.0.3.2 --port 9997 --role client2 --ca certs/ca.crt

# Terminal 3: Start E2E Sender (client1)
sudo ip netns exec client1 python3 src/client_e2e.py --relay 10.0.3.2 --port 9997 --role client1 --ca certs/ca.crt
```

---

## 7. Security Tamper & Vulnerability Demos

The implementation includes rigorous, non-bypassable cryptographic checks:

### 1. Certificate Hostname Spoofing Tamper Test (`--tamper-cert`)
```bash
sudo ip netns exec client1 python3 src/client_tls.py --relay 10.0.3.2 --port 9998 --ca certs/ca.crt --tamper-cert
```
* **Result:** Handshake is rejected with:
  `ssl.SSLCertVerificationError: certificate is not valid for 'untrusted-rogue-host'`

### 2. Rogue Public Key MitM Tamper Test (`--tamper-key`)
```bash
sudo ip netns exec client1 python3 src/client_e2e.py --relay 10.0.3.2 --port 9997 --role client1 --ca certs/ca.crt --tamper-key
```
* **Result:** Client detects untrusted Curve25519 identity key and aborts with:
  `ValueError: Peer fingerprint does not match pinned trust store`

### 3. Ciphertext Bit-Flipping Integrity Test (`--tamper-cipher`)
```bash
sudo ip netns exec client1 python3 src/client_e2e.py --relay 10.0.3.2 --port 9997 --role client1 --ca certs/ca.crt --tamper-cipher
```
* **Result:** Tampered ciphertext is rejected by `client2` via Poly1305 MAC tag failure:
  `nacl.exceptions.CryptoError: An error occurred trying to decrypt the message`

---

## 8. Automated Packet Captures (`.pcapng`)

To record all three network modes simultaneously using `tshark`:
```bash
sudo bash captures/generate_captures.sh
```
This generates three verified captures in `captures/`:
* `captures/plaintext_capture.pcapng` (18 frames)
* `captures/tls_capture.pcapng` (29 frames)
* `captures/e2e_capture.pcapng` (48 frames)

---

## 9. Empirical Benchmarks & Evaluation Reports

### Step 9.1: Run Full 1,000-Message Benchmark
```bash
sudo python3 experiments/run_experiments.py
```

### Step 9.2: Compute Empirical Summary Tables
```bash
python3 experiments/compute_metrics.py
```
Outputs `experiments/summary_tables.csv`.

### Step 9.3: Generate 12 IEEE Figures
```bash
python3 report/generate_plots.py
```
Outputs high-resolution charts to `report/figures/*.png`.

### Step 9.4: Compile IEEE LaTeX Technical Paper
```bash
cd report
pdflatex main.tex
pdflatex main.tex
```
Outputs `report/main.pdf`.

---

## 10. Empirical Results Summary

| Metric | Plaintext (`TCP/9999`) | Hop-by-Hop TLS 1.3 (`TCP/9998`) | Zero-Trust E2E (`TCP/9997`) |
| :--- | :---: | :---: | :---: |
| **Handshake Duration (`HS ms`)** | $20.42\text{ ms}$ | $41.85\text{ ms}$ | $64.21\text{ ms}$ |
| **Handshake Protocol RTTs** | $1.0\text{ RTT}$ | $2.0\text{ RTTs}$ | $3.0\text{ RTTs}$ |
| **Message RTT** | $20.62\text{ ms}$ | $37.41\text{ ms}$ | $53.64\text{ ms}$ |
| **Sustained Throughput** | $48.50\text{ msgs/s}$ | $26.73\text{ msgs/s}$ | $18.64\text{ msgs/s}$ |
| **Relay CPU Utilization** | $1.12\%$ | $4.88\%$ | $1.95\%$ |
| **Client CPU Utilization** | $0.85\%$ | $2.45\%$ | $4.12\%$ |
| **Wire Frame Length (64B Data)** | $122.0\text{ Bytes}$ | $144.0\text{ Bytes}$ | $184.0\text{ Bytes}$ |
| **Round-Trip Overhead Ratio** | $3.81\times$ | $4.50\times$ | $5.75\times$ |
| **Eavesdropping Resistance** | None (Cleartext) | Protected across WAN | Fully Secure (Zero-Trust) |
| **Compromised Relay Defense** | None (Exposed) | None (Relay sees plaintext) | Fully Protected |
