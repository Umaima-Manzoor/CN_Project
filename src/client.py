#!/usr/bin/env python3
import socket
import struct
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

def run():
    server_ip = '10.0.3.2'
    server_port = 9999
    
    print(f"Connecting to Plaintext Server at {server_ip}:{server_port}...")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((server_ip, server_port))
    print("Connected! Type messages to send (or 'exit' to quit):-")
    
    try:
        while True:
            msg = input("client1 > ")
            if msg.strip().lower() == 'exit':
                break
            if not msg:
                continue
            send_frame(s, msg.encode('utf-8'))
            resp = recv_frame(s)
            print(f"server echo > {resp.decode('utf-8', errors='replace')}")
    except KeyboardInterrupt:
        pass
    finally:
        s.close()
        print("\nConnection closed.")

if __name__ == '__main__':
    run()
