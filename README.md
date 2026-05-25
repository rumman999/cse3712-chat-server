# Multi-Client TCP Chat Application

A real-time, multi-client command-line chat system built from scratch using Python's raw TCP sockets and multithreading. Designed to demonstrate concurrent network programming with a custom application-layer protocol for reliable message framing.

---

## Features

| Capability | Description |
|---|---|
| **Broadcast Messaging** | Any message sent by a client is relayed to all other connected users in real time. |
| **Private Messaging** | Send a direct message to a specific user with `/msg <user> <message>`. |
| **Group Messaging** | Message multiple users at once with `/group <user1,user2> <message>`. |
| **Active User Listing** | Query who's currently online with `/users`. |
| **Duplicate Username Rejection** | Prevents two clients from using the same username, avoiding ghost client issues. |
| **Graceful Disconnection** | Clean shutdown via `!dc` command or `Ctrl+C`, with automatic notification to remaining users. |
| **Thread-Safe Client Registry** | All shared state access is protected by a mutex lock, preventing race conditions under concurrent access. |

---

## Architecture & Protocol

### Client-Server Model

```
┌──────────┐         TCP          ┌──────────────┐         TCP         ┌──────────┐
│ Client A │◄────────────────────►│              │◄───────────────────►│ Client B │
└──────────┘                      │    Server    │                      └──────────┘
                                  │  (Router &   │
┌──────────┐         TCP          │   Registry)  │         TCP         ┌──────────┐
│ Client C │◄────────────────────►│              │◄───────────────────►│ Client N │
└──────────┘                      └──────────────┘                      └──────────┘
```

The server acts as a **central message router**. It maintains a registry (`active_clients`) mapping usernames to their socket connections. When a message arrives, the server inspects it for command prefixes (`/msg`, `/group`, `/users`) and routes accordingly, or broadcasts it to all users by default.

### Concurrency Model

Each client connection is handled in a **dedicated daemon thread** on the server. This allows the server to serve any number of clients concurrently without blocking the accept loop. The shared client registry is protected by a **`threading.Lock`** to prevent dictionary corruption from concurrent reads and writes.

On the client side, a **daemon receiver thread** continuously listens for incoming messages while the main thread handles user input. This separation is necessary because both `input()` and `socket.recv()` are blocking calls that cannot share a single thread.

### The 64-Byte Header Protocol

TCP is a **byte stream** protocol — it guarantees order and delivery, but provides **no message boundaries**. If a sender calls `send("hello")` followed by `send("world")`, the receiver might get `"helloworld"` in a single `recv()`, or `"hel"` and `"loworld"` in two separate calls. This is known as **TCP stream concatenation** (or the message framing problem).

This application solves it with a **fixed-length header protocol**:

```
┌────────────────────────────────┬──────────────────────────┐
│       64-byte HEADER           │     Variable Payload     │
│  (payload length as ASCII,     │   (UTF-8 encoded msg)    │
│   right-padded with spaces)    │                          │
└────────────────────────────────┴──────────────────────────┘
         Always 64 bytes              Exactly N bytes
                                   (N = parsed from header)
```

**How it works:**
1. The sender encodes the message to UTF-8 bytes and measures the byte length.
2. The byte length is converted to a decimal ASCII string, padded with spaces to exactly **64 bytes**, and sent first.
3. The actual message payload is sent immediately after.
4. The receiver **always** reads exactly 64 bytes first, parses the integer, then reads exactly that many bytes — guaranteeing a complete, uncorrupted message every time.

---

## Prerequisites

- **Python 3.6+** (uses f-strings and standard library only)
- No external dependencies — the application uses only built-in modules: `socket`, `threading`, `sys`, `os`

---

## Configuration

### Server IP Address

The **server** binds to `0.0.0.0` by default, meaning it listens on all available network interfaces. No change is needed.

The **client** has a hardcoded `SERVER` variable that must be set to the server machine's IP address:

```python
# In client.py, line 30:
SERVER = "192.168.1.10"  # ← Change this
```

**To find the server's IP address:**

| OS | Command |
|---|---|
| Windows | `ipconfig` → look for **IPv4 Address** under your active adapter |
| Linux / macOS | `ip addr` or `ifconfig` → look for the `inet` address on your LAN interface |
| Localhost testing | Set to `"127.0.0.1"` on both server and client |

### Port

Both files use port **`5050`** by default. To change it, update the `PORT` constant at the top of **both** `server.py` and `client.py` to the same value:

```python
PORT = 5050  # Change to any available port (1024–65535)
```

> **Note:** Ports below 1024 are reserved and require elevated privileges on most systems.

---

## Usage

### 1. Start the Server

```bash
python server.py
```

```
[STARTING] Initializing server...
[LISTENING] Server is running on 0.0.0.0:5050
[INFO] Press Ctrl+C to shut down the server safely.
```

### 2. Connect a Client

Open a new terminal window (one per client) and run:

```bash
python client.py
```

```
Enter your username: Alice
[CONNECTED] Joined as 'Alice'. Type messages below.
[COMMANDS] /msg <user> <message> | /group <user1,user2> <message> | /users | !dc
Alice:
```

### 3. Send Messages

#### Public Broadcast
Simply type a message and press Enter. It will be sent to all other connected users:

```
Alice: Hello everyone!
```

All other clients see:
```
Alice: Hello everyone!
```

#### Private Message
Send a message to a specific user:

```
Alice: /msg Bob Hey, are you there?
```

Only Bob sees:
```
[PRIVATE from Alice]: Hey, are you there?
```

#### Group Message
Message multiple users at once (comma-separated, no spaces in the user list):

```
Alice: /group Bob,Charlie Meeting at 5pm
```

Bob and Charlie both see:
```
[GROUP from Alice]: Meeting at 5pm
```

#### List Online Users

```
Alice: /users
```

```
[SERVER] Active users: Bob, Charlie
```

#### Disconnect

```
Alice: !dc
```

Or press `Ctrl+C` for a graceful shutdown. All remaining users are notified:
```
[DISCONNECTED] Alice has left the chat.
```

---

## Project Structure

```
chatapp/
├── server.py      # TCP chat server — routing, broadcasting, client management
├── client.py      # TCP chat client — connection, I/O threading, command input
└── README.md      # This file
```

---

## License

This project is developed as part of the **CSE 3712 — Computer Networks Lab** coursework. Feel free to use, modify, and distribute for educational purposes.
