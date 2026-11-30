import socket
import ssl	# encryption lib

def main():
    HOST = '0.0.0.0'
    PORT = 9998

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)	# tls config object for a server - presenting a certificate
    context.load_cert_chain(
        certfile='../certs/server.crt',
        keyfile='../certs/server.key'
    )
    context.minimum_version = ssl.TLSVersion.TLSv1_3

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((HOST, PORT))
    server.listen(1)
    print(f"[RELAY-TLS] Listening on {HOST}:{PORT} ...")

    raw_conn, addr = server.accept()
    print(f"[RELAY-TLS] TCP connection from {addr}")

    conn = context.wrap_socket(raw_conn, server_side=True)	# wrapping conn in TLS
    print(f"[RELAY-TLS] TLS handshake done! Version: {conn.version()}")

    while True:
        data = conn.recv(65536)
        if not data:
            break
        conn.sendall(data)

    print("[RELAY-TLS] Client disconnected.")
    conn.close()
    server.close()

if __name__ == '__main__':
    main()
