import socket

def main():
    HOST = '0.0.0.0'	# listening on all interfaces
    PORT = 9999

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)	# IPv4, TCP
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # immediate reusability
    server.bind((HOST, PORT))
    server.listen(1)
    print(f"[RELAY] Listening on {HOST}:{PORT} ...")

    conn, addr = server.accept()	# conn=new socket, client's address=addr
    print(f"[RELAY] Client connected from {addr}")

    while True:
        data = conn.recv(65536)		# 64KB
        if not data:
            break
        conn.sendall(data)		# send data back to client

    print("[RELAY] Client disconnected.")
    conn.close()
    server.close()

if __name__ == '__main__':
    main()
