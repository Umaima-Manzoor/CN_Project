```markdown
# CS3001 Computer Networks — Project 2
## Multi-Hop Secure Relay Network: Design, Formal Analysis, and Empirical Evaluation

### Project Team & Engineering Roles
* **Umaima Manzoor (24K-0501)** — *Transport, Infrastructure & Network Core Lead*
* **Fabiha Siddiqui (24K-1022)** — *Security, Cryptography & Evaluation Lead*

---

## 1. Executive Summary & Architecture Overview

This project implements and empirically evaluates a **Multi-Hop Zero-Trust Secure Relay Architecture** deployed across Linux Network Namespaces (`ip netns`) in a virtual 4-subnet routed environment. 

The system compares three distinct security paradigms for inter-client messaging:
1. **Insecure Plaintext Relay (`TCP/9999`):** Pure TCP with direct message reflection. Vulnerable to eavesdropping, packet modification, and relay inspection.
2. **Hop-by-Hop TLS 1.3 (`TCP/9998`):** Encrypted transit tunnels terminated at the relay (`client1` $\leftrightarrow$ `relay` $\leftrightarrow$ `client2`). Protects against wiretap in Transit Subnet B and Observer Subnet D, but exposes plaintext application data to a compromised or curious relay server.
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

## 3. Cryptographic Key Management & Certificate Generation

All cryptographic keys and X.509 certificates are generated locally using OpenSSL and PyNaCl.

### 3.1 Local Certificate Authority (X.509 TLS 1.3 PKI)
To generate the local Root CA, Relay Server Certificate, and SAN extensions:
```bash
mkdir -p certs

# 1. Generate Root CA private key and self-signed certificate (valid 365 days)
openssl req -x509 -newkey rsa:4096 -nodes -keyout certs/ca.key -out certs/ca.crt -days 365 \
    -subj "/C=PK/ST=Sindh/L=Karachi/O=FAST-NUCES/OU=CS3001-Lab/CN=Lab-RootCA"

# 2. Generate Relay Server private key and Certificate Signing Request (CSR)
openssl req -new -newkey rsa:2048 -nodes -keyout certs/server.key -out certs/server.csr \
    -subj "/C=PK/ST=Sindh/L=Karachi/O=FAST-NUCES/OU=CS3001-Lab/CN=relay.lab.local"

# 3. Sign the Relay Server certificate using the Root CA with Subject Alternative Names (SAN)
cat > certs/server.ext << 'EOF'
authorityKeyIdentifier=keyid,issuer
basicConstraints=CA:FALSE
keyUsage = digitalSignature, nonRepudiation, keyEncipherment, dataEncipherment
subjectAltName = @alt_names

[alt_names]
DNS.1 = relay.lab.local
IP.1 = 10.0.3.2
EOF

openssl x509 -req -in certs/server.csr -CA certs/ca.crt -CAkey certs/ca.key -CAcreateserial \
    -out certs/server.crt -days 365 -extfile certs/server.ext

chmod 600 certs/ca.key certs/server.key
```

### 3.2 Curve25519 End-to-End Keypairs & Pinned Fingerprints
To generate Curve25519 private keys (`client1.sk`, `client2.sk`) and extract SHA-256 pinned fingerprints:
```python
import json, hashlib, nacl.public

# generate client1 keypair
sk1 = nacl.public.PrivateKey.generate()
with open("certs/client1.sk", "wb") as f:
    f.write(bytes(sk1))
with open("certs/client1.pk", "wb") as f:
    f.write(bytes(sk1.public_key))

# generate client2 keypair
sk2 = nacl.public.PrivateKey.generate()
with open("certs/client2.sk", "wb") as f:
    f.write(bytes(sk2))
with open("certs/client2.pk", "wb") as f:
    f.write(bytes(sk2.public_key))

# build pinned trust store
pins = {
    "client1": hashlib.sha256(bytes(sk1.public_key)).hexdigest(),
    "client2": hashlib.sha256(bytes(sk2.public_key)).hexdigest()
}
with open("certs/pinned_fingerprints.json", "w") as f:
    json.dump(pins, f, indent=2)

print(":- Curve25519 keys and pinned trust store generated successfully.")
```

