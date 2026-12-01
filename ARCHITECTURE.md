# Architecture and Addressing Plan

![Topology](report/figures/fig_topology_diagram.png)

## Devices (Linux network namespaces)

| Device | Role |
|---|---|
| client1 | sender in all modes |
| client2 | recipient in E2E mode |
| r1 | router; bridge `br0` joins the two clients |
| r2 | router for the relay and observer subnets |
| relay | messaging relay server |
| observer | spare analysis host on its own subnet; the saved captures are taken on the relay's interface |

## Subnets and IP addresses

| Subnet | Prefix | Device | Interface | Address | Gateway |
|---|---|---|---|---|---|
| Client LAN | 10.0.1.0/24 | client1 | veth-c1 | 10.0.1.2 | 10.0.1.1 |
| | | client2 | veth-c2 | 10.0.1.3 | 10.0.1.1 |
| | | r1 | br0 (veth-r1a1, veth-r1a2) | 10.0.1.1 | |
| Backbone | 10.0.2.0/30 | r1 | veth-r1b | 10.0.2.1 | |
| | | r2 | veth-r2b | 10.0.2.2 | |
| Relay LAN | 10.0.3.0/24 | r2 | veth-r2r | 10.0.3.1 | |
| | | relay | veth-relay | 10.0.3.2 | 10.0.3.1 |
| Observer LAN | 10.0.4.0/24 | r2 | veth-r2c | 10.0.4.1 | |
| | | observer | veth-obs | 10.0.4.2 | 10.0.4.1 |

Static routes: r1 reaches 10.0.3.0/24 and 10.0.4.0/24 through 10.0.2.2; r2 reaches 10.0.1.0/24 through 10.0.2.1. IPv4 forwarding is enabled on both routers.

Delay: `tc netem` on `veth-r1b` and `veth-r2b`, half the target RTT on each.

## Ports

| Port (on 10.0.3.2) | Mode |
|---|---|
| TCP 9999 | Plaintext |
| TCP 9998 | TLS 1.3 |
| TCP 9997 | TLS 1.3 + E2E |

Clients use ephemeral source ports.

## Framing

`4-byte big-endian length` followed by `payload` (1 to 65,536 bytes).

## Communication flows

**Plaintext and TLS (echo)**

```
client1 -> r1 -> r2 -> relay      TCP handshake (and TLS 1.3 handshake in TLS mode)
client1 -> relay                  message
relay   -> client1                same message echoed
```

**TLS + E2E**

```
client2 -> relay                  TCP + TLS 1.3
client1 -> relay                  TCP + TLS 1.3
client2 -> relay -> client1       client2 public key, checked against pinned fingerprint
client1 -> relay -> client2       client1 public key, checked against pinned fingerprint
client1 -> relay -> client2       NaCl Box ciphertext (nonce 24 B + tag 16 B)
client2 -> relay -> client1       encrypted acknowledgement
```
