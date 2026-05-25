"""
Multi-Client TCP Chat Server

A concurrent chat server that accepts multiple client connections over TCP,
routing messages via broadcast, private (/msg), and group (/group) channels.
Each client connection is handled in its own thread, with a shared registry
of active clients protected by a mutex lock.

Protocol: Every message is prefixed with a fixed-length 64-byte ASCII header
containing the byte length of the payload that follows. This solves the TCP
stream boundary problem — without it, consecutive send() calls may coalesce
into a single recv() on the other end, making it impossible to determine
where one message ends and the next begins.
"""

import socket
import threading
import sys

# ---------------------------------------------------------------------------
# Protocol Constants
# ---------------------------------------------------------------------------
# HEADER defines the fixed byte-width of the length prefix sent before every
# message payload. The receiver always reads exactly HEADER bytes first to
# learn how many subsequent bytes constitute the actual message. 64 bytes is
# generous enough to represent any realistic payload length as a decimal string.
HEADER = 64
PORT = 5050
SERVER = "0.0.0.0"
ADDR = (SERVER, PORT)
FORMAT = "utf-8"
DISCONNECT_MESSAGE = "!dc"

# ---------------------------------------------------------------------------
# Shared State
# ---------------------------------------------------------------------------
# Registry mapping username -> socket connection for all connected clients.
# Accessed concurrently by every client handler thread, so all reads and
# writes MUST be guarded by clients_lock to prevent dict corruption under
# concurrent modification from multiple threads.
active_clients = {}
clients_lock = threading.Lock()

# ---------------------------------------------------------------------------
# Socket Initialization
# ---------------------------------------------------------------------------
# AF_INET = IPv4, SOCK_STREAM = TCP (reliable, ordered byte stream).
server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
# SO_REUSEADDR allows the server to rebind to this port immediately after a
# restart, bypassing the TIME_WAIT state that would otherwise block the port
# for up to 2 minutes after the previous process exits.
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(ADDR)


# ---------------------------------------------------------------------------
# Protocol Layer
# ---------------------------------------------------------------------------
def send_with_header(conn, msg):
    """
    Encode and transmit a message using the length-prefixed protocol.

    Sends a fixed-width HEADER (64 bytes) containing the payload length as a
    decimal string, right-padded with spaces, followed by the UTF-8 encoded
    payload itself. The receiver strips and int-parses the header to know
    exactly how many bytes to read next.

    Returns True on success, False if the connection is broken.
    """
    message = msg.encode(FORMAT)
    msg_length = len(message)
    send_length = str(msg_length).encode(FORMAT)
    send_length += b" " * (HEADER - len(send_length))

    try:
        conn.send(send_length)
        conn.send(message)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Broadcasting
# ---------------------------------------------------------------------------
def broadcast(message, sender_username):
    """
    Send a message to every connected client except the sender.

    Takes a snapshot of active_clients under the lock to prevent RuntimeError
    from dictionary mutation during iteration (e.g., if another thread
    disconnects a client mid-broadcast). The snapshot also minimizes lock
    hold time — actual network I/O happens outside the critical section.
    """
    with clients_lock:
        snapshot = list(active_clients.items())

    for user, client_conn in snapshot:
        if user != sender_username:
            send_with_header(client_conn, message)


# ---------------------------------------------------------------------------
# Per-Client Handler
# ---------------------------------------------------------------------------
def handle_client(conn, addr):
    """
    Per-client handler running in its own dedicated thread.

    Lifecycle:
      1. Receive the client's chosen username via the header protocol.
      2. Validate uniqueness — reject and close if the name is already taken.
      3. Enter the message loop: parse commands or broadcast plain text.
      4. On disconnect (voluntary or crash), clean up the registry and
         notify remaining users.
    """
    username = None
    try:
        # --- Username Registration ---
        username_length = conn.recv(HEADER).decode(FORMAT)
        if not username_length:
            conn.close()
            return

        username_length = int(username_length)
        username = conn.recv(username_length).decode(FORMAT)

        # Reject duplicate usernames to prevent ghost clients. Without this
        # check, the old connection's registry entry is silently overwritten,
        # making it unreachable for broadcasts and corrupting cleanup logic
        # in the finally block.
        with clients_lock:
            if username in active_clients:
                send_with_header(
                    conn,
                    f"[SERVER] Username '{username}' is already taken. Disconnecting.",
                )
                conn.close()
                username = None
                return
            active_clients[username] = conn

        join_msg = f"[CONNECTED] {username} has joined the server."
        print(join_msg)
        broadcast(join_msg, username)

        # --- Message Loop ---
        connected = True
        while connected:
            message_length = conn.recv(HEADER).decode(FORMAT)

            if not message_length:
                # Empty recv() means the peer closed the connection cleanly.
                break

            message_length = int(message_length)
            message = conn.recv(message_length).decode(FORMAT)

            if message == DISCONNECT_MESSAGE:
                connected = False

            elif message.startswith("/msg "):
                handle_private_message(conn, username, message)

            elif message.startswith("/group "):
                handle_group_message(conn, username, message)

            elif message == "/users":
                handle_users_query(conn, username)

            else:
                formatted_message = f"{username}: {message}"
                print(f"  {formatted_message}")
                broadcast(formatted_message, username)

    except ConnectionResetError:
        # Client process was killed or lost network connectivity.
        # Not an application error — fall through to finally for cleanup.
        pass
    finally:
        # Guarantee the client is removed from the registry and the socket is
        # closed, regardless of how the handler exits (clean disconnect, crash,
        # or unhandled exception).
        if username:
            with clients_lock:
                active_clients.pop(username, None)

            leave_msg = f"[DISCONNECTED] {username} has left the chat."
            print(leave_msg)
            broadcast(leave_msg, username)

        conn.close()


# ---------------------------------------------------------------------------
# Command Handlers
# ---------------------------------------------------------------------------
def handle_private_message(conn, sender, message):
    """
    Parse and route a private message: /msg <target_user> <message>

    Uses split(" ", 2) with maxsplit=2 so that the message body (third token)
    preserves any internal spaces. The target user is looked up under the lock
    to get a stable socket reference.
    """
    parts = message.split(" ", 2)

    if len(parts) < 3:
        send_with_header(conn, "[SERVER] Invalid format. Use: /msg <user> <message>")
        return

    target_user = parts[1]
    private_message = parts[2]

    with clients_lock:
        target_conn = active_clients.get(target_user)

    if target_conn:
        formatted = f"[PRIVATE from {sender}]: {private_message}"
        send_with_header(target_conn, formatted)
        print(f"  Private: {sender} -> {target_user}")
    else:
        send_with_header(conn, f"[SERVER] User '{target_user}' is not online.")


def handle_group_message(conn, sender, message):
    """
    Parse and route a group message: /group <user1,user2,...> <message>

    Comma-separated target list is split from the message body. A snapshot
    of the client registry is taken once under the lock, then each target
    is resolved against it — avoiding repeated lock acquisitions per target.
    """
    parts = message.split(" ", 2)

    if len(parts) < 3:
        send_with_header(
            conn, "[SERVER] Invalid format. Use: /group <user1,user2> <message>"
        )
        return

    targets = [t.strip() for t in parts[1].split(",")]
    group_message = parts[2]
    formatted = f"[GROUP from {sender}]: {group_message}"
    print(f"  Group: {sender} -> {targets}")

    with clients_lock:
        snapshot = dict(active_clients)

    for target in targets:
        if target in snapshot and target != sender:
            send_with_header(snapshot[target], formatted)
        elif target not in snapshot:
            send_with_header(conn, f"[SERVER] User '{target}' is not online.")


def handle_users_query(conn, requester):
    """
    Respond with a list of all other online users, or indicate if none exist.
    """
    with clients_lock:
        online_users = [user for user in active_clients if user != requester]

    if online_users:
        users_list = ", ".join(online_users)
        send_with_header(conn, f"[SERVER] Active users: {users_list}")
    else:
        send_with_header(conn, "[SERVER] You are the only one in the server.")


# ---------------------------------------------------------------------------
# Server Main Loop
# ---------------------------------------------------------------------------
def start():
    """
    Main accept loop for incoming client connections.

    The server socket uses a 1-second timeout so that accept() periodically
    unblocks, giving the main thread an opportunity to check for
    KeyboardInterrupt (Ctrl+C). Without this timeout, accept() blocks
    indefinitely, making the process unresponsive to interrupt signals on
    some platforms (notably Windows).
    """
    server.listen()
    server.settimeout(1.0)

    print(f"[LISTENING] Server is running on {SERVER}:{PORT}")
    print("[INFO] Press Ctrl+C to shut down the server safely.")

    try:
        while True:
            try:
                conn, addr = server.accept()
                # Each client handler runs in a daemon thread so the server
                # process can exit cleanly on Ctrl+C without waiting for
                # all handler threads to finish.
                thread = threading.Thread(target=handle_client, args=(conn, addr))
                thread.daemon = True
                thread.start()
                print(f"[STATUS] Active connections: {threading.active_count() - 1}")
            except socket.timeout:
                # Expected every ~1s when no client is connecting. Loop back
                # to re-enter accept() and keep checking for KeyboardInterrupt.
                continue
    except KeyboardInterrupt:
        print("\n[SHUTTING DOWN] Closing server socket and exiting...")
        server.close()
        sys.exit(0)


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------
print("[STARTING] Initializing server...")
start()