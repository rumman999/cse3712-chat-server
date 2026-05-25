import socket
import threading
import sys

HEADER = 64
PORT = 5050
FORMAT = 'utf-8'
DISCONNECT_MESSAGE = "!dc"
SERVER = "192.168.1.10"
ADDR = (SERVER, PORT)


client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect(ADDR)


def receive_messages():
    while True:
        try:
            message = client.recv(2048).decode(FORMAT)
            if message:
                print(f"\n{message}")
            else:
                print("\n[DISCONNECTED] Disconnected from server.")
                break
        except Exception:
            break

def send(msg):
    message = msg.encode(FORMAT)
    message_length = len(message)
    send_length = str(message_length).encode(FORMAT)
    send_length += b' ' * (HEADER - len(send_length))
    
    try:
        client.send(send_length)
        client.send(message)
    except Exception as e:
        print(f"[ERROR] Failed to send: {e}")


username = input("Enter your username: ")
send(username)

print(f"[SUCCESS] Connected as {username}. Type messages below.")

receive_thread = threading.Thread(target=receive_messages)
receive_thread.daemon = True
receive_thread.start()

while True:
    try:
        msg = input(username + ": ")
        if msg == DISCONNECT_MESSAGE:
            send(msg)
            client.close()
            sys.exit()
        
        if msg.strip():
            send(msg)
    except (KeyboardInterrupt, EOFError):
        send(DISCONNECT_MESSAGE)
        client.close()
        sys.exit()