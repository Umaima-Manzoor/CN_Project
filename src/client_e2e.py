#!/usr/bin/env python3
import socket
import ssl
import struct		# binary packing
import os
import sys		# for cmd arguments
import json
import hashlib		# hashing lib
import nacl.public	# public key cryptography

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
    
def load_lab_keys(role):	# loads teh secret key and expected peer fingerprint
    base_dir = get_base_dir()
    role_file = "client1" if role == 'sender' else "client2"	# hum
    peer_file = "client2" if role == 'sender' else "client1"	# doosra banda
    
    sk_path = os.path.join(base_dir, "certs", f"{role_file}.sk")
    pins_path = os.path.join(base_dir, "certs", "pinned_fingerprints.json")
    
    with open(sk_path, "rb") as f:
        my_sk = nacl.public.PrivateKey(f.read())
        
    with open(pins_path, "r") as f:
        pins = json.load(f)
        
    expected_peer_fp = pins.get(f"{peer_file}_sha256")
    return my_sk, my_sk.public_key, expected_peer_fp	# apni private and public key and agle bande ka fingerprint
    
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
    
    my_sk, my_pk, expected_peer_fp = load_lab_keys(role)
    
    print(f"[{role.upper()}] Connecting to E2E Relay at {server_ip}:{server_port}...")
    raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw_sock.connect((server_ip, server_port))
    tls_sock = context.wrap_socket(raw_sock, server_hostname='relay')
    print("TLS 1.3 Transport established!")
    
    if role == 'recipient':
        # send client2 public key first, receive client1 public key
        send_frame(tls_sock, bytes(my_pk))
        peer_pk_bytes = recv_frame(tls_sock)
    else:
        # receive client2 pk first, send client1 pk
        peer_pk_bytes = recv_frame(tls_sock)
        send_frame(tls_sock, bytes(my_pk))
        
    peer_pk = nacl.public.PublicKey(peer_pk_bytes)	# agle bande ki public key encrypt
    fingerprint = hashlib.sha256(bytes(peer_pk)).hexdigest()	# hashing the receiver's public key
    print(f"Received Peer SHA-256 Fingerprint: {fingerprint}")
    print(f"Expected Pinned Fingerprint:       {expected_peer_fp}")
    
    # strictly verify fingerprint against pinned trust store :-
    if expected_peer_fp and fingerprint != expected_peer_fp:
        print("SECURITY REJECTION: Fingerprint does not match pinned trust store")
        tls_sock.close()
        sys.exit(1)
        
    print("Verified Peer SHA-256 Fingerprint against pinned trust store")
    
    box = nacl.public.Box(my_sk, peer_pk)
    print("PyNaCl Curve25519 Box ready for End-to-End messaging")
    
    try:
        if role == 'recipient':
            print("Listening for incoming encrypted messages...")
            while True:
                ciphertext = recv_frame(tls_sock)
                if not ciphertext:
                    break
                plaintext = box.decrypt(ciphertext)
                print(f"Received (decrypted) > {plaintext.decode('utf-8', errors='replace')} [Overhead: +{len(ciphertext)-len(plaintext)}B]")
                # encrypt matching application ACK
                encrypted_ack = box.encrypt(b"ACK: Received safely")
                send_frame(tls_sock, encrypted_ack)
        else:
            payload = b"A" * 64
            ciphertext = box.encrypt(payload)
            send_frame(tls_sock, ciphertext)
            enc_ack = recv_frame(tls_sock)
            # decrypt and verify incoming ACK
            decrypted_ack = box.decrypt(enc_ack)
            print(f"Recipient response (decrypted) > {decrypted_ack.decode('utf-8', errors='replace')}")
    except Exception:
        pass
    finally:
        tls_sock.close()
        print("\nConnection closed.")
if __name__ == '__main__':
    run()
