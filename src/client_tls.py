#!/usr/bin/env python3
import socket
import ssl		# for security
import struct
import os
import sys

def send_frame(sock, data: bytes):
    length_prefix = struct.pack('!I', len(data))
    sock.sendall(length_prefix + data)

def recv_frame(sock) -> bytes:
    raw_len = sock.recv(4)
    if not raw_len or len(raw_len) < 4:
        return b""
    msg_len = struct.unpack('!I', raw_len)[0]
    chunks = []
    bytes_recd = 0
    while bytes_recd < msg_len:
        chunk = sock.recv(min(msg_len - bytes_recd, 4096))
        if not chunk:
            raise ConnectionResetError("socket closed while reading frame payload")
        chunks.append(chunk)
        bytes_recd += len(chunk)
    return b"".join(chunks)

def get_base_dir():
    current = os.path.dirname(os.path.abspath(__file__))
    return os.path.abspath(os.path.join(current, ".."))

def run():
    server_ip = '10.0.3.2'
    server_port = 9998
    base_dir = get_base_dir()
    cafile = os.path.join(base_dir, "certs", "ca.crt")
    
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=cafile)	# configure the context to verify a server's identity - trust certificates only from local root cA
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    
    print(f"Connecting to TLS 1.3 Server at {server_ip}:{server_port}...")
    raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw_sock.connect((server_ip, server_port))
    tls_sock = context.wrap_socket(raw_sock, server_hostname='relay')
    print("TLS 1.3 Handshake completed successfully!")
    print(f"Cipher Suite: {tls_sock.cipher()}")		# encyption details
    
     try:
        payload = b'A' * 64
        send_frame(tls_sock, payload)
        print(f"client1 (tls) sent > {payload[:20]}... ({len(payload)} bytes)")
        
        resp = recv_frame(tls_sock)
        print(f"server echo > {resp[:20]}... ({len(resp)} bytes)")
    finally:
        tls_sock.close()
        print("Connection closed.")

if __name__ == '__main__':
    run()
