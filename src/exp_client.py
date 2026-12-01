#!/usr/bin/env python3
import socket
import ssl
import sys
import time
import os
import json
import struct
import hashlib
try:
    import psutil	# CPU time measurement
except ImportError:
    psutil = None
try:
    import nacl.public
    import nacl.utils
    import nacl.exceptions
except ImportError:
    nacl = None

MAX_FRAME_LEN = 65536  # 64KB - prevents buffer overflow if a corrupted length header is received

# framing helpers with 4-byte length prefix (network byte order !I)
def send_frame(sock, data: bytes):
    length_prefix = struct.pack('!I', len(data))
    sock.sendall(length_prefix + data)

def recv_frame(sock) -> bytes:
    raw_len = b""
    while len(raw_len) < 4:
        chunk = sock.recv(4 - len(raw_len))
        if not chunk:
            return b""
        raw_len += chunk
    msg_len = struct.unpack('!I', raw_len)[0]
    if msg_len == 0 or msg_len > MAX_FRAME_LEN:
        raise ValueError(f"invalid frame length: {msg_len}")
    chunks = []
    bytes_recd = 0
    while bytes_recd < msg_len:
        chunk = sock.recv(min(msg_len - bytes_recd, 16384))	# 64B
        if not chunk:
            raise ConnectionResetError("socket closed while reading frame payload")
        chunks.append(chunk)
        bytes_recd += len(chunk)
    return b"".join(chunks)

def get_base_dir():
    current = os.path.dirname(os.path.abspath(__file__))
    return os.path.abspath(os.path.join(current, ".."))
    
def load_lab_keypair(role_name):
    # strictly load pinned lab keypair and fingerprints from certs/ :-
    base_dir = get_base_dir()
    sk_path = os.path.join(base_dir, "certs", f"{role_name}.sk")
    pins_path = os.path.join(base_dir, "certs", "pinned_fingerprints.json")
    
    if not os.path.exists(sk_path):
        raise FileNotFoundError(f"Missing required Curve25519 secret key: {sk_path}")
    if not os.path.exists(pins_path):
        raise FileNotFoundError(f"Missing required pinned trust store: {pins_path}")
        
    with open(sk_path, "rb") as f:
        sk = nacl.public.PrivateKey(f.read())
        
    with open(pins_path, "r") as f:
        expected_pins = json.load(f)
        
    return sk, sk.public_key, expected_pins

def get_cpu_time(proc):
    if not proc:
        return 0.0
    t = proc.cpu_times()
    return t.user + t.system	# user-space + kernel-space

def run_plaintext_client(server_ip='10.0.3.2', port=9999, payload_size=64, num_messages=1000):
    proc = psutil.Process() if psutil else None
    payload = b'A' * payload_size
    
    # measure tcp 3-way handshake time using perf_counter_ns
    t0 = time.perf_counter_ns()
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((server_ip, port))
    t1 = time.perf_counter_ns()
    
    tcp_handshake_ms = (t1 - t0) / 1e6
    tls_handshake_ms = 0.0
    e2e_handshake_ms = 0.0
    total_handshake_ms = tcp_handshake_ms
    
    # transmit all sequential messages over the wire
    rtt_list = []
    wall_t0 = time.perf_counter()
    cpu_t0 = get_cpu_time(proc)
    
    for _ in range(num_messages):
        msg_t0 = time.perf_counter_ns()
        send_frame(s, payload)
        resp = recv_frame(s)
        msg_t1 = time.perf_counter_ns()
        if not resp:
            break
        rtt_list.append((msg_t1 - msg_t0) / 1e6)
        
    cpu_t1 = get_cpu_time(proc)
    wall_t1 = time.perf_counter()
    s.close()
    
    wall_dt = max(wall_t1 - wall_t0, 1e-6)
    cpu_percent = min(100.0, ((cpu_t1 - cpu_t0) / wall_dt) * 100.0)
    avg_rtt = sum(rtt_list) / len(rtt_list) if rtt_list else 0.0
    
    print(f"HANDSHAKE:tcp={tcp_handshake_ms:.3f}:tls={tls_handshake_ms:.3f}:e2e={e2e_handshake_ms:.3f}:total={total_handshake_ms:.3f}")
    print("OVERHEAD:0")
    print(f"AVG_RTT:{avg_rtt:.3f}")
    print(f"CPU_CLIENT:{cpu_percent:.3f}")

def run_tls_client(server_ip='10.0.3.2', port=9998, payload_size=64, num_messages=1000, tamper_cert=False):
    proc = psutil.Process() if psutil else None
    base_dir = get_base_dir()
    cafile = os.path.join(base_dir, "certs", "ca.crt")
    
    # configure strict tls 1.3 verification against local root CA
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=cafile)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    
    payload = b'A' * payload_size
    target_hostname = 'untrusted-rogue-host' if tamper_cert else 'relay'
    
    #measure tcp handshake
    t0 = time.perf_counter_ns()
    raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw_sock.connect((server_ip, port))
    t1 = time.perf_counter_ns()
    tcp_handshake_ms = (t1 - t0) / 1e6
    
    # measure tls 1.3 do_handshake() explicitly
    tls_sock = context.wrap_socket(raw_sock, server_hostname=target_hostname, do_handshake_on_connect=False)
    t2 = time.perf_counter_ns()
    try:
        tls_sock.do_handshake()
    except ssl.SSLCertVerificationError as e:
        if tamper_cert:
            print(f"SECURITY REJECTION (TLS Cert Validation Failed): {e}")
            raw_sock.close()
            return
        raise
    t3 = time.perf_counter_ns()
    tls_handshake_ms = (t3 - t2) / 1e6
    
    e2e_handshake_ms = 0.0
    total_handshake_ms = tcp_handshake_ms + tls_handshake_ms
    
    # transmit all sequential messages over TLS 1.3
    rtt_list = []
    wall_t0 = time.perf_counter()
    cpu_t0 = get_cpu_time(proc)
    
    for _ in range(num_messages):
        msg_t0 = time.perf_counter_ns()
        send_frame(tls_sock, payload)
        resp = recv_frame(tls_sock)
        msg_t1 = time.perf_counter_ns()
        if not resp:
            break
        rtt_list.append((msg_t1 - msg_t0) / 1e6)
        
    cpu_t1 = get_cpu_time(proc)
    wall_t1 = time.perf_counter()
    tls_sock.close()
    
    wall_dt = max(wall_t1 - wall_t0, 1e-6)
    cpu_percent = min(100.0, ((cpu_t1 - cpu_t0) / wall_dt) * 100.0)
    avg_rtt = sum(rtt_list) / len(rtt_list) if rtt_list else 0.0
    
    print(f"HANDSHAKE:tcp={tcp_handshake_ms:.3f}:tls={tls_handshake_ms:.3f}:e2e={e2e_handshake_ms:.3f}:total={total_handshake_ms:.3f}")
    print("OVERHEAD:0")
    print(f"AVG_RTT:{avg_rtt:.3f}")
    print(f"CPU_CLIENT:{cpu_percent:.3f}")

def run_e2e_sender(server_ip='10.0.3.2', port=9997, payload_size=64, num_messages=1000, tamper_key=False, tamper_cipher=False):
    proc = psutil.Process() if psutil else None
    base_dir = get_base_dir()
    cafile = os.path.join(base_dir, "certs", "ca.crt")
    
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=cafile)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    
    client1_sk, client1_pk, expected_pins = load_lab_keypair("client1")
    
    # measure tcp handshake
    t0 = time.perf_counter_ns()
    raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw_sock.connect((server_ip, port))
    t1 = time.perf_counter_ns()
    tcp_handshake_ms = (t1 - t0) / 1e6
    
    # measure tls 1.3 handshake
    tls_sock = context.wrap_socket(raw_sock, server_hostname='relay', do_handshake_on_connect=False)
    t2 = time.perf_counter_ns()
    tls_sock.do_handshake()
    t3 = time.perf_counter_ns()
    tls_handshake_ms = (t3 - t2) / 1e6
    
    # measure e2e key exchange & pinned fingerprint verification
    t4 = time.perf_counter_ns()
    peer_pk_bytes = recv_frame(tls_sock)
    send_frame(tls_sock, bytes(client1_pk))
    
    # if tamper_key simulated, swap peer key to rogue key to trigger real comparison failure :-
    if tamper_key:
        rogue_pk = bytes(nacl.public.PrivateKey.generate().public_key)
        peer_pk_bytes = rogue_pk
        
    peer_pk = nacl.public.PublicKey(peer_pk_bytes)
    fingerprint = hashlib.sha256(bytes(peer_pk)).hexdigest()
    expected_fp = expected_pins.get("client2_sha256")
    
    if expected_fp and fingerprint != expected_fp:
        print(f"SECURITY REJECTION: Peer fingerprint {fingerprint} does not match pinned trust store {expected_fp}!")
        tls_sock.close()
        return
        
    print(f"FINGERPRINT_VERIFIED:{fingerprint}")
    box = nacl.public.Box(client1_sk, peer_pk)
    t5 = time.perf_counter_ns()
    e2e_handshake_ms = (t5 - t4) / 1e6
    
    total_handshake_ms = tcp_handshake_ms + tls_handshake_ms + e2e_handshake_ms
    
    payload = b'A' * payload_size
    overhead_bytes = 40
    
    # transmit all sequential messages with NaCl Box encryption and decrypt ACKs
    rtt_list = []
    wall_t0 = time.perf_counter()
    cpu_t0 = get_cpu_time(proc)
    
    for i in range(num_messages):
        msg_t0 = time.perf_counter_ns()
        encrypted_data = box.encrypt(payload)  # fresh 24B random nonce + 16B Poly1305 tag = 40B header
        if tamper_cipher and i == 0:
            # flip last byte to test MAC rejection
            ba = bytearray(encrypted_data)
            ba[-1] ^= 0xFF
            encrypted_data = bytes(ba)
            print("Sent corrupted ciphertext to test MAC rejection")
            
        overhead_bytes = len(encrypted_data) - len(payload)
        send_frame(tls_sock, encrypted_data)
        ack_enc = recv_frame(tls_sock)
        msg_t1 = time.perf_counter_ns()
        if not ack_enc:
            break
            
        # decrypt ACK
        try:
            _ = box.decrypt(ack_enc)
        except Exception as e:
            if tamper_cipher:
                print(f"SECURITY REJECTION (ACK Decryption / MAC Failure): {e}")
                break
            raise
            
        rtt_list.append((msg_t1 - msg_t0) / 1e6)
        
    cpu_t1 = get_cpu_time(proc)
    wall_t1 = time.perf_counter()
    tls_sock.close()
    
    wall_dt = max(wall_t1 - wall_t0, 1e-6)
    cpu_percent = min(100.0, ((cpu_t1 - cpu_t0) / wall_dt) * 100.0)
    avg_rtt = sum(rtt_list) / len(rtt_list) if rtt_list else 0.0
    
    print(f"HANDSHAKE:tcp={tcp_handshake_ms:.3f}:tls={tls_handshake_ms:.3f}:e2e={e2e_handshake_ms:.3f}:total={total_handshake_ms:.3f}")
    print(f"OVERHEAD:{overhead_bytes}")
    print(f"AVG_RTT:{avg_rtt:.3f}")
    print(f"CPU_CLIENT:{cpu_percent:.3f}")

def run_e2e_recipient(server_ip='10.0.3.2', port=9997, num_messages=1000):
    base_dir = get_base_dir()
    cafile = os.path.join(base_dir, "certs", "ca.crt")
    
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=cafile)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    
    client2_sk, client2_pk, expected_pins = load_lab_keypair("client2")
    
    raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw_sock.connect((server_ip, port))
    tls_sock = context.wrap_socket(raw_sock, server_hostname='relay')
    
    send_frame(tls_sock, bytes(client2_pk))
    peer_pk_bytes = recv_frame(tls_sock)
    
    peer_pk = nacl.public.PublicKey(peer_pk_bytes)
    fingerprint = hashlib.sha256(bytes(peer_pk)).hexdigest()
    expected_fp = expected_pins.get("client1_sha256")
    if expected_fp and fingerprint != expected_fp:
        print("SECURITY REJECTION: Sender fingerprint mismatch!")
        tls_sock.close()
        return
        
    box = nacl.public.Box(client2_sk, peer_pk)
    
    for _ in range(num_messages):
        encrypted_data = recv_frame(tls_sock)
        if not encrypted_data:
            break
        try:
            _ = box.decrypt(encrypted_data)
            encrypted_ack = box.encrypt(b"ACK")
            send_frame(tls_sock, encrypted_ack)
        except nacl.exceptions.CryptoError as e:
            print(f"SECURITY REJECTION: Poly1305 MAC tag failure: {e}")
            break
            
    tls_sock.close()

if __name__ == '__main__':
    if '--tamper-cert' in sys.argv:
        run_tls_client('10.0.3.2', 9998, 64, 1, tamper_cert=True)
        sys.exit(0)
    if '--tamper-key' in sys.argv:
        run_e2e_sender('10.0.3.2', 9997, 64, 1, tamper_key=True)
        sys.exit(0)
    if '--tamper-cipher' in sys.argv:
        run_e2e_sender('10.0.3.2', 9997, 64, 1, tamper_cipher=True)
        sys.exit(0)
        
    mode = sys.argv[1] if len(sys.argv) > 1 else 'plaintext'
    payload_size = int(sys.argv[2]) if len(sys.argv) > 2 else 64
    num_messages = int(sys.argv[3]) if len(sys.argv) > 3 else 1000
    role = sys.argv[4] if len(sys.argv) > 4 else 'sender'
    
    if mode == 'plaintext':
        run_plaintext_client('10.0.3.2', 9999, payload_size, num_messages)
    elif mode == 'tls':
        run_tls_client('10.0.3.2', 9998, payload_size, num_messages)
    elif mode == 'e2e':
        if role == 'recipient':
            run_e2e_recipient('10.0.3.2', 9997, num_messages)
        else:
            run_e2e_sender('10.0.3.2', 9997, payload_size, num_messages)
