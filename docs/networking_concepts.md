# Networking Concepts Demonstrated

This document maps each concept to the place in the code where it appears.

## 1. Layers

| Layer | In this project |
|---|---|
| Application | The chat protocol: JSON messages, `join`/`chat`/`private`, validation (`common/protocol.py`) |
| Transport | TCP: reliable, ordered byte stream, accessed through Python sockets |
| Network | IP addressing and routing, handled by the operating system |
| Link | Wi-Fi/Ethernet, or the loopback interface for localhost tests |

TCP gives reliability and ordering but **no message boundaries**. The application layer must add them.

## 2. IP addresses and ports

- An **IP address** identifies a host; a **port** identifies a program on that host. A connection is identified by four values: client IP, client port, server IP, server port.
- `127.0.0.1` is the **loopback** address: traffic never leaves the machine. Good for first tests.
- `0.0.0.0` as a server bind address means "all network interfaces", so other devices can connect. Clients then use the server machine's LAN address (for example a `192.168.x.x` address).
- The server uses port `5000` by default (a registered-range port, above 1023 so no admin rights are needed).
- The client's own port is an **ephemeral port** chosen automatically by the OS. You can see it in the server log (`Connection from 127.0.0.1:64491`).

## 3. The socket API

| Call | Used by | Where | What it does |
|---|---|---|---|
| `socket()` | both | `main()` in server and client | Creates a TCP endpoint (`AF_INET`, `SOCK_STREAM`). |
| `setsockopt(SO_REUSEADDR)` | server | `main()` | Lets the server restart immediately while the old port is in `TIME_WAIT`. |
| `bind()` | server | `main()` | Attaches the socket to an IP and port. Fails if the port is already in use. |
| `listen()` | server | `main()` | Marks the socket as passive; the argument is the backlog of pending connections. |
| `accept()` | server | accept loop in `main()` | Returns a **new socket** for each client plus the client's address. |
| `connect()` | client | `main()` | Starts the three-way handshake. |
| `sendall()` | both | `send()` / client main loop | Sends all bytes (a plain `send()` may send only part). |
| `recv()` | both | `handle_client()` / `receive_loop()` | Reads up to N bytes. Returns empty bytes when the peer closed. |
| `shutdown()` / `close()` | both | `remove_client()` / client `finally` | Ends the connection; `shutdown` also wakes a thread blocked in `recv()`. |

The server has **two kinds of sockets**: one listening socket that only accepts, and one connected socket per client.

## 4. TCP three-way handshake

```
Client                      Server
  | ---- SYN ------------->  |   client connect() starts
  | <--- SYN-ACK ----------  |
  | ---- ACK ------------->  |   connection established
```

The operating system's TCP stack performs this, not Python. `connect()` returns on the client when the handshake finishes. Completed connections wait in the backlog queue until `accept()` takes them.

**Connection teardown:** each side sends FIN and the other acknowledges. The side that closes first enters `TIME_WAIT`, which is why `SO_REUSEADDR` is set. If a program crashes, the OS may send a **RST** instead, which Python reports as `ConnectionResetError`. The server treats both clean and abrupt endings through the same cleanup path.

**How to observe it yourself**
- `netstat -an | findstr 5000` (Windows) or `ss -tan | grep 5000` (Linux/macOS) shows one `LISTENING` entry and `ESTABLISHED` entries (two per connection on localhost, one from each side's view).
- Wireshark: capture the loopback adapter (on Windows this needs Npcap's loopback adapter) with the display filter `tcp.port == 5000`, then start a client. The first three packets are SYN, SYN-ACK, ACK.

## 5. Byte stream and message framing

TCP does not preserve message boundaries. Two `sendall()` calls can arrive as one `recv()`, and one message can arrive in two pieces. The project handles this with **delimiter-based framing**:

- Every message is JSON on one line ending in `\n`.
- `MessageBuffer.feed()` appends received bytes, returns each complete line, and keeps any partial line for the next `recv()`.
- The unit tests and integration tests include the "split across sends" and "two in one send" cases.

## 6. Concurrency

- `accept()` and `recv()` **block**. A single thread could serve only one client at a time.
- The server uses **one thread per client**, so one blocked `recv()` does not stop the others.
- Shared data (`users`) needs a **lock** to prevent race conditions. A per-client `send_lock` prevents two threads from interleaving writes to one socket.
- Threads are fine here because the work is I/O-bound (Python's GIL is released while waiting on the network). For very large numbers of clients, an event-driven design (`selectors` or `asyncio`) is the usual alternative.

## 7. Connection management and errors

- A client is registered only after a valid `join`; unregistered connections time out after 30 seconds.
- Disconnects are detected by `recv()` returning empty bytes (clean) or raising `OSError` (reset/abort), and by failed sends during broadcast.
- The server announces joins and departures, and keeps an accurate user list.
- Client-side errors (invalid port, invalid address, connection refused, timeout) each produce a specific message.

## 8. Why TCP and not UDP

Chat needs every message delivered, in order, without duplicates. TCP provides this. UDP would require the application to implement acknowledgements and ordering, though it would suit real-time voice or game state better.

## 9. Security notes

Implemented: message validation, size limits, control-character filtering, server-set sender names, no IP addresses shown to other users.

**Not implemented:** encryption, authentication, rate limiting. All traffic is plain TCP, so anyone able to observe the network can read it. This project does not claim to be secure. Adding TLS (`ssl` module) would be the next step.
