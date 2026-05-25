import socket
import threading
import sys

HEADER = 64
PORT = 5050
SERVER = "192.168.1.10"
# SERVER = socket.gethostbyname(socket.gethostname())
ADDR = (SERVER, PORT)
FORMAT = 'utf-8'
DISCONNECT_MESSAGE = "!dc"

active_clients = {}

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(ADDR)

def handle_client(conn, addr):
    username = None
    try:
        # Step 1: Handshake for username
        username_length = conn.recv(HEADER).decode(FORMAT)
        if username_length:
            username_length = int(username_length)
            username = conn.recv(username_length).decode(FORMAT)
            
            active_clients[username] = conn
            print(f"[CONNECTED] User '{username}' has joined the server.")

        # Step 2: Main communication loop
        connected = True
        while connected:
            message_length = conn.recv(HEADER).decode(FORMAT)

            if message_length:
                message_length = int(message_length)
                message = conn.recv(message_length).decode(FORMAT)

                if message == DISCONNECT_MESSAGE:
                    connected = False
                else:
                    # Clean server logging using just the username
                    print(f"{username}: {message}")
                    
    except ConnectionResetError:
        # Handles cases where a client forcefully crashes or closes terminal
        pass
    finally:
        # Step 3: Clean up dictionary and close connection safely
        if username and username in active_clients:
            del active_clients[username]
            print(f"[DISCONNECTED] User '{username}' left.")
        conn.close()



def start():
    server.listen()
    server.settimeout(1.0) 
    
    print(f"[LISTENING] Server is running on {SERVER}:{PORT}")
    print("[INFO] Press Ctrl+C to shut down the server safely.")
    
    try:
        while True:
            try:
                conn, addr = server.accept()
                thread = threading.Thread(target=handle_client, args=(conn, addr))
                thread.start()
                print(f"[STATUS] Active users online: {threading.active_count() - 1}")
            except socket.timeout:
                continue 
    except KeyboardInterrupt:
        print("\n[SHUTTING DOWN] Closing server sockets and exiting...")
        server.close()
        sys.exit()

print("[STARTING] Initializing server...")
start()