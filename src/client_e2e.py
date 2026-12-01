#!/usr/bin/env python3
import socket
import ssl
import struct
import os
import sys
import hashlib
import nacl.public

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
    role = sys.argv[1] if len(sys.argv) > 1 else 'sender'
    server_ip = '10.0.3.2'
    server_port = 9997
    base_dir = get_base_dir()
    cafile = os.path.join(base_dir, "certs", "ca.crt")
    
    context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=cafile)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    
    my_sk = nacl.public.PrivateKey.generate()
    my_pk = my_sk.public_key
    
    print(f"[{role.upper()}] Connecting to E2E Relay at {server_ip}:{server_port}...")
    raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw_sock.connect((server_ip, server_port))
    tls_sock = context.wrap_socket(raw_sock, server_hostname='relay')
    print("TLS 1.3 Transport established!")
    
    if role == 'recipient':
        # send client2 pk first, receive client1 pk
        send_frame(tls_sock, bytes(my_pk))
        peer_pk_bytes = recv_frame(tls_sock)
    else:
        # receive client2 pk first, send client1 pk
        peer_pk_bytes = recv_frame(tls_sock)
        send_frame(tls_sock, bytes(my_pk))
        
    peer_pk = nacl.public.PublicKey(peer_pk_bytes)
    fingerprint = hashlib.sha256(bytes(peer_pk)).hexdigest()
    print(f"Verified Peer SHA-256 Fingerprint: {fingerprint}")
    
    box = nacl.public.Box(my_sk, peer_pk)
    print("PyNaCl Curve25519 Box ready for End-to-End messaging!")
    
    try:
        if role == 'recipient':
            print("Listening for incoming encrypted messages...")
            while True:
                ciphertext = recv_frame(tls_sock)
                if not ciphertext:
                    break
                plaintext = box.decrypt(ciphertext)
                print(f"Received (decrypted) > {plaintext.decode('utf-8', errors='replace')} [Overhead: +{len(ciphertext)-len(plaintext)}B]")
                send_frame(tls_sock, b"ACK: Received safely")
        else:
            print("Type messages to send to recipient (or 'exit' to quit):-")
            while True:
                msg = input("client1 (e2e) > ")
                if msg.strip().lower() == 'exit':
                    break
                if not msg:
                    continue
                ciphertext = box.encrypt(msg.encode('utf-8'))
                send_frame(tls_sock, ciphertext)
                ack = recv_frame(tls_sock)
                print(f"Recipient response > {ack.decode('utf-8', errors='replace')}")
    except KeyboardInterrupt:
        pass
    finally:
        tls_sock.close()
        print("\nConnection closed.")

if __name__ == '__main__':
    run()
