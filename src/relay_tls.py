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
    base_dir = get_base_dir()
    certfile = os.path.join(base_dir, "certs", "server.crt")
    keyfile = os.path.join(base_dir, "certs", "server.key")
    
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)	# authenticating the server to connecting clients
    context.load_cert_chain(certfile=certfile, keyfile=keyfile)	# private key and CA signed cert
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)	# reusability for port
    server_sock.bind(('0.0.0.0', 9998))
    server_sock.listen(5)
    print("Interactive TLS 1.3 Relay listening on port 9998...")
    
    try:
        while True:
            conn, addr = server_sock.accept()
            print(f"Client connected from {addr}")
            tls_conn = context.wrap_socket(conn, server_side=True)
            while True:
                data = recv_frame(tls_conn)
                if not data:
                    break
                print(f"[Relay Decrypted in RAM]: {data.decode('utf-8', errors='replace')}")
                send_frame(tls_conn, data)
            tls_conn.close()
            print(f"Client {addr} disconnected.")
    except Exception:
        pass
    finally:
        server_sock.close()
        print("\nRelay stopped.")

if __name__ == '__main__':
    run()
