#!/usr/bin/env python3
import socket
import ssl
import sys
import struct
import os

MAX_FRAME_LEN = 65536  # validate frame length (up to 64 KiB)

# framing helpers using 4-byte length prefix (network byte order !I):-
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
        chunk = sock.recv(min(msg_len - bytes_recd, 16384))
        if not chunk:
            raise ConnectionResetError("socket closed while reading frame payload")
        chunks.append(chunk)
        bytes_recd += len(chunk)
    return b"".join(chunks)

def get_base_dir():
    # locate CN_Project directory dynamically
    current = os.path.dirname(os.path.abspath(__file__))
    return os.path.abspath(os.path.join(current, ".."))

def run_plaintext_server(host='0.0.0.0', port=9999):
    # plaintext echo/relay server (port 9999)
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((host, port))
    server_sock.listen(5)
    
    while True:
        try:
            conn, addr = server_sock.accept()
            while True:
                data = recv_frame(conn)
                if not data:
                    break
                send_frame(conn, data)  # echo back framed message
            conn.close()
        except KeyboardInterrupt:
            break
        except Exception:
            pass
    server_sock.close()

def run_tls_server(host='0.0.0.0', port=9998):
    # tls 1.3 server with local root CA certificate (port 9998)
    base_dir = get_base_dir()
    certfile = os.path.join(base_dir, "certs", "server.crt")
    keyfile = os.path.join(base_dir, "certs", "server.key")
    
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(certfile=certfile, keyfile=keyfile)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((host, port))
    server_sock.listen(5)
    
    while True:
        try:
            conn, addr = server_sock.accept()
            tls_conn = context.wrap_socket(conn, server_side=True)
            while True:
                data = recv_frame(tls_conn)
                if not data:
                    break
                send_frame(tls_conn, data)  # echo payload inside tls record
            tls_conn.close()
        except KeyboardInterrupt:
            break
        except Exception:
            pass
    server_sock.close()

def run_e2e_server(host='0.0.0.0', port=9997):
    # e2e relay server: bridges client1 (sender) and client2 (recipient) blindly
    base_dir = get_base_dir()
    certfile = os.path.join(base_dir, "certs", "server.crt")
    keyfile = os.path.join(base_dir, "certs", "server.key")
    
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(certfile=certfile, keyfile=keyfile)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((host, port))
    server_sock.listen(5)
    
    while True:
        try:
            # accept client2 (recipient) first
            conn2, addr2 = server_sock.accept()
            tls_client2 = context.wrap_socket(conn2, server_side=True)
            
            # accept client1 (sender)
            conn1, addr1 = server_sock.accept()
            tls_client1 = context.wrap_socket(conn1, server_side=True)
            
            # forward client2 public key (32 bytes) to client1
            c2_pk = recv_frame(tls_client2)
            send_frame(tls_client1, c2_pk)
            
            # forward client1 public key (32 bytes) to client2
            c1_pk = recv_frame(tls_client1)
            send_frame(tls_client2, c1_pk)
            
            # relay encrypted messages between client1 and client2
            while True:
                ciphertext = recv_frame(tls_client1)
                if not ciphertext:
                    break
                send_frame(tls_client2, ciphertext)
                ack = recv_frame(tls_client2)
                if not ack:
                    break
                send_frame(tls_client1, ack)
                
            tls_client1.close()
            tls_client2.close()
        except KeyboardInterrupt:
            break
        except Exception:
            pass
    server_sock.close()

if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'plaintext'
    if mode == 'plaintext':
        run_plaintext_server()
    elif mode == 'tls':
        run_tls_server()
    elif mode == 'e2e':
        run_e2e_server()
