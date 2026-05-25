"""
Multi-Client TCP Chat Client

Connects to the chat server via TCP and provides a CLI interface for
real-time messaging. Supports public broadcasts, private messages (/msg),
group messages (/group), and active user queries (/users).

Protocol: Uses the same 64-byte length-prefixed header protocol as the
server to enforce message boundaries over the TCP byte stream.
"""

import socket
import threading
import sys
import os

# ---------------------------------------------------------------------------
# Protocol Constants
# ---------------------------------------------------------------------------
# These MUST exactly match the server's values for the framing protocol to
# work. A mismatch in HEADER size or FORMAT encoding will cause the receiver
# to misparse the byte stream.
HEADER = 64
PORT = 5050
FORMAT = "utf-8"
DISCONNECT_MESSAGE = "!dc"

# Server address — change this to match the IP where server.py is running.
# Use `ipconfig` (Windows) or `ip addr` (Linux/macOS) on the server machine
# to find the correct LAN IP address.
SERVER = "192.168.1.10"
ADDR = (SERVER, PORT)

# ---------------------------------------------------------------------------
# Socket Initialization
# ---------------------------------------------------------------------------
# AF_INET = IPv4, SOCK_STREAM = TCP (reliable, ordered byte stream).
exit_event = threading.Event()
client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect(ADDR)


# ---------------------------------------------------------------------------
# Terminal I/O Helpers
# ---------------------------------------------------------------------------
def safe_print(msg):
    """
    Print an incoming message without corrupting the user's in-progress input.

    Problem: The receiver thread and the main input thread both write to
    stdout. If a message arrives while the user is mid-typing, the output
    interleaves and garbles both lines.

    Solution:
      \\r       — Carriage return: move the cursor to column 0.
      \\033[K   — ANSI escape: erase everything from the cursor to end-of-line.
    This wipes the user's partially-typed input, prints the incoming message
    cleanly, then reprints the input prompt so the user can continue typing
    without noticing the interruption.
    """
    print(f"\r\033[K{msg}")
    print(f"{username}: ", end="", flush=True)


# ---------------------------------------------------------------------------
# Network I/O
# ---------------------------------------------------------------------------
def receive_messages():
    """
    Listener thread: continuously reads incoming messages from the server.

    Runs as a daemon thread so it is killed automatically when the main
    thread exits. On any connection failure, uses os._exit(0) to force-
    terminate the entire process. This is necessary because the main thread
    is blocked on input(), which cannot be interrupted from another thread
    on most platforms. A cleaner approach would require non-blocking I/O or
    platform-specific tricks, but os._exit(0) is the pragmatic choice for
    a CLI application.
    """
    while True:
        try:
            message_length = client.recv(HEADER).decode(FORMAT)
            if not message_length:
                # Empty recv() means the server closed the connection.
                raise ConnectionError("Server closed the connection.")

            message_length = int(message_length)
            message = client.recv(message_length).decode(FORMAT)
            safe_print(message)
        except Exception:
            if exit_event.is_set():
                break
            print("\r\033[K[DISCONNECTED] Connection to server lost.")
            os._exit(0)


def send(msg):
    """
    Encode and transmit a message using the 64-byte length-prefixed protocol.

    Identical framing to the server's send_with_header() — both endpoints
    must use the same scheme or the receiver will misparse the stream.
    The header is the payload byte-length as a decimal string, right-padded
    with spaces to exactly HEADER bytes.
    """
    message = msg.encode(FORMAT)
    message_length = len(message)
    send_length = str(message_length).encode(FORMAT)
    send_length += b" " * (HEADER - len(send_length))

    try:
        client.send(send_length)
        client.send(message)
    except Exception as e:
        print(f"[ERROR] Failed to send: {e}")


# ---------------------------------------------------------------------------
# Main Execution
# ---------------------------------------------------------------------------
# The first message sent to the server is always the username, used for
# registration in the server's active_clients registry.
username = input("Enter your username: ")
send(username)

print(f"[CONNECTED] Joined as '{username}'. Type messages below.")
print("[COMMANDS] /msg <user> <message> | /group <user1,user2> <message> | /users | !dc\n")

# Spawn the receiver as a daemon thread. Daemon threads are terminated
# automatically when the main thread exits, so no explicit join() or
# cleanup is needed.
receive_thread = threading.Thread(target=receive_messages)
receive_thread.daemon = True
receive_thread.start()

# The main thread owns user input. This blocks on input() each iteration,
# which is why incoming messages must be handled in a separate thread.
while True:
    try:
        msg = input(f"{username}: ")

        if msg == DISCONNECT_MESSAGE:
            send(msg)
            exit_event.set()
            client.close()
            sys.exit(0)

        if msg.strip():
            send(msg)
    except (KeyboardInterrupt, EOFError):
        # Ctrl+C or piped stdin EOF — send a clean disconnect to the server
        # so it can notify other users, then exit gracefully.
        send(DISCONNECT_MESSAGE)
        exit_event.set()
        client.close()
        sys.exit(0)