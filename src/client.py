#!/usr/bin/env python3
import socket
import struct	# to convert py int into big-endian (!I)
import sys

def send_frame(sock, data: bytes):
    length_prefix = struct.pack('!I', len(data))	# 32-bit big-endian header (4 bytes)
    sock.sendall(length_prefix + data)

def recv_frame(sock) -> bytes:
    raw_len = sock.recv(4)
    if not raw_len or len(raw_len) < 4:
        return b""
    msg_len = struct.unpack('!I', raw_len)[0]	# decoding the 4-byte header to get payload length
    chunks = []
    bytes_recd = 0
    while bytes_recd < msg_len:
        chunk = sock.recv(min(msg_len - bytes_recd, 4096))	# 4KB is rwnd - standard
        if not chunk:
            raise ConnectionResetError("socket closed while reading frame payload")
        chunks.append(chunk)
        bytes_recd += len(chunk)
    return b"".join(chunks)

def run():
    server_ip = '10.0.3.2'
    server_port = 9999
    
    print(f"Connecting to Plaintext Server at {server_ip}:{server_port}...")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((server_ip, server_port))
    print("Connected! Sending automated 64-byte plaintext payload:-")
    
    try:
        payload = b'A' * 64	
        send_frame(s, payload)
        print(f"client1 sent > {payload[:20]}... ({len(payload)} bytes)")
        
        resp = recv_frame(s)
        print(f"server echo > {resp[:20]}... ({len(resp)} bytes)")
    finally:
        s.close()
        print("Connection closed.")

if __name__ == '__main__':
    run()
