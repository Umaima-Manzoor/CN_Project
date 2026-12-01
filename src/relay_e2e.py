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
    
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(certfile=certfile, keyfile=keyfile)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind(('0.0.0.0', 9997))
    server_sock.listen(5)
    print("Interactive E2E Relay (Zero-Trust) listening on port 9997...")
    
    try:
        while True:
            print("Waiting for recipient (client2) to connect...")
            conn2, addr2 = server_sock.accept()
            tls_client2 = context.wrap_socket(conn2, server_side=True)
            print(f"Recipient connected from {addr2}")
            
            print("Waiting for sender (client1) to connect...")
            conn1, addr1 = server_sock.accept()
            tls_client1 = context.wrap_socket(conn1, server_side=True)
            print(f"Sender connected from {addr1}")
            
            # forward keys blindly
            c2_pk = recv_frame(tls_client2)
            send_frame(tls_client1, c2_pk)
            
            c1_pk = recv_frame(tls_client1)
            send_frame(tls_client2, c1_pk)
            print("Key exchange frames forwarded between clients!")
            
            while True:
                ciphertext = recv_frame(tls_client1)
                if not ciphertext:
                    break
                print(f"[Relay sees only Opaque Ciphertext]: {ciphertext.hex()[:40]}... (cannot decrypt)")
                send_frame(tls_client2, ciphertext)
                ack = recv_frame(tls_client2)
                if not ack:
                    break
                send_frame(tls_client1, ack)
                
            tls_client1.close()
            tls_client2.close()
            print("Clients disconnected.")
    except KeyboardInterrupt:
        pass
    finally:
        server_sock.close()
        print("\nRelay stopped.")

if __name__ == '__main__':
    run()
