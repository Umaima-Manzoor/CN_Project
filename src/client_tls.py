#!/usr/bin/env python3
import socket
import ssl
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
    
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=cafile)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    
    print(f"Connecting to TLS 1.3 Server at {server_ip}:{server_port}...")
    raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw_sock.connect((server_ip, server_port))
    tls_sock = context.wrap_socket(raw_sock, server_hostname='relay')
    print("TLS 1.3 Handshake completed successfully!")
    print(f"Cipher Suite: {tls_sock.cipher()}")
    print("Type messages to send (or 'exit' to quit):-")
    
    try:
        while True:
            msg = input("client1 (tls) > ")
            if msg.strip().lower() == 'exit':
                break
            if not msg:
                continue
            send_frame(tls_sock, msg.encode('utf-8'))
            resp = recv_frame(tls_sock)
            print(f"server echo > {resp.decode('utf-8', errors='replace')}")
    except KeyboardInterrupt:
        pass
    finally:
        tls_sock.close()
        print("\nConnection closed.")

if __name__ == '__main__':
    run()
