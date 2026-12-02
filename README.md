# Multi-Client TCP Chat Application (Python Socket Programming)

A real-time chat server and client built from scratch with Python sockets and threads. Multiple clients connect to one server over TCP, exchange broadcast and private messages, and see who is online. It uses a custom application protocol (JSON messages framed by newlines) and includes unit and integration tests.

Built as a networking portfolio project to demonstrate TCP/IP, client-server architecture, socket programming, concurrency and error handling.

## Problem statement

Real-time communication between several users needs a central point that accepts connections, tracks who is online, and relays messages reliably. This project implements that from the socket level up, instead of using a chat framework, to show how the underlying network communication works.

## Objectives

- Implement a TCP server that serves many clients concurrently.
- Implement a client that connects, sends and receives messages in real time, and handles failures.
- Design and implement a message protocol with reliable framing over a byte stream.
- Validate all input and handle malformed messages and disconnections safely.
- Test the system automatically and manually, and document its limitations honestly.

## Features

- Configurable server address and port
- Multiple simultaneous clients (one thread per client)
- Usernames, unique case-insensitively
- Broadcast chat with server-side timestamps
- Private messages (`/msg`) and online user list (`/users`)
- Join/leave notices; connection and disconnection logging (console and `server.log`)
- JSON messages with newline framing; message size and text length limits
- Input validation and malformed-message handling
- Graceful server shutdown and handling of abrupt client disconnects
- 44 automated tests (protocol unit tests and server integration tests)

## System architecture

```mermaid
flowchart LR
    C1["Client A"] <-->|TCP| S
    C2["Client B"] <-->|TCP| S
    C3["Client C"] <-->|TCP| S
    subgraph S["Server"]
        A["Accept loop<br/>main thread"] --> T1["Handler thread per client"]
        T1 --- U[("Shared users table<br/>protected by lock")]
    end
```

Details, sequence diagram and state machine: [docs/architecture.md](docs/architecture.md)

## Technologies used

- Python 3 (standard library only)
- `socket` (TCP), `threading`, `json`, `logging`, `argparse`, `unittest`
- Git and GitHub

## Networking concepts demonstrated

| Concept | Where |
|---|---|
| Socket API: `socket`, `bind`, `listen`, `accept`, `connect`, `sendall`, `recv`, `close` | `server/server.py`, `client/client.py` |
| TCP three-way handshake and connection teardown | observed with `netstat` and Wireshark; see docs |
| Client-server architecture | one server, many clients |
| IP addresses and ports (`127.0.0.1`, `0.0.0.0`, ephemeral ports) | `--host` / `--port`, server logs |
| Application-layer protocol and message framing over a byte stream | `common/protocol.py` |
| Multi-threading, locks, race-condition avoidance | server `users_lock`, per-client `send_lock` |
| Connection management and error handling | disconnect, reset, timeout, validation |

Full explanation: [docs/networking_concepts.md](docs/networking_concepts.md)

## Project structure

```
network-chat-application/
  server/server.py          server
  client/client.py          command-line client
  common/protocol.py        shared protocol, framing, validation
  tests/test_protocol.py    unit tests
  tests/test_server.py      integration tests
  docs/                     architecture, networking concepts, manual test plan
  screenshots/              add your screenshots here
  run_server.bat            Windows shortcuts
  run_client.bat
  run_tests.bat
  README.md  requirements.txt  LICENSE  .gitignore
```

## Installation

Requires Python 3.8 or newer. No packages to install.



```bash
git clone https://github.com/NandiniD1005/Network-chat-application.git
cd Network-chat-application
python --version

```

## Running the server

```bash
python server/server.py                           # 127.0.0.1:5000 (this computer only)
python server/server.py --host 0.0.0.0 --port 5000   # accept other devices on the network
```

On Windows you can also double-click `run_server.bat`. Press Ctrl+C to stop it. Activity is logged to the console and to `server.log`.

## Running multiple clients

Open a separate terminal (or double-click `run_client.bat`) for each client:

```bash
python client/client.py
```

Press Enter to accept the default IP (`127.0.0.1`) and port (`5000`), then choose a username (3-20 letters, digits or `_`).

Commands inside the client:

| Command | Action |
|---|---|
| `text` | Broadcast to everyone else |
| `/msg <user> <text>` | Private message |
| `/users` | List online users |
| `/help` | Show commands |
| `/quit` | Disconnect |

### Two devices on the same Wi-Fi

Start the server with `--host 0.0.0.0`, find the server machine's IPv4 address (`ipconfig` or `ip addr`), allow Python through the firewall for private networks, and enter that IP in the client on the other device. Full steps and troubleshooting: [docs/manual_test_plan.md](docs/manual_test_plan.md).

## Protocol

One JSON object per line (UTF-8), terminated by `\n`.

| Direction | Example |
|---|---|
| client to server | `{"type":"join","username":"alice"}` (must be first) |
| client to server | `{"type":"chat","text":"hello"}` |
| client to server | `{"type":"private","to":"bob","text":"hi"}` |
| client to server | `{"type":"users"}` |
| server to client | `{"type":"chat","from":"alice","text":"hello","timestamp":"14:03:22"}` |
| server to client | `{"type":"private","from":"alice","to":"bob","text":"hi","timestamp":"14:05:01"}` |
| server to client | `{"type":"system","text":"bob joined the chat","timestamp":"14:03:30"}` |
| server to client | `{"type":"users","users":["alice","bob"]}` |
| server to client | `{"type":"error","text":"Username already taken"}` |

Limits: 4096 bytes per message, 500 characters of text, usernames 3-20 characters of `A-Za-z0-9_`.

## Screenshots

Add screenshots to the `screenshots/` folder (suggested list in [screenshots/README.md](screenshots/README.md)), then uncomment the lines below.


![Server running](screenshots/server-running.png)
![Clients chatting](screenshots/clients-chatting.png)
![Private message](screenshots/private-message.png)
![TCP handshake in Wireshark](screenshots/wireshark-handshake.png)


## Testing

### Automated tests

```bash
python -m unittest discover -s tests -v
```

| Suite | Tests | Covers |
|---|---|---|
| `tests/test_protocol.py` | 24 | encoding/decoding, newline framing (partial and merged messages), size limits, username and text validation |
| `tests/test_server.py` | 20 | single client, 8 simultaneous clients, broadcast, no echo to sender, timestamps, duplicate/invalid usernames, chat before join, split and merged messages, malformed JSON, control characters, oversized message, private messages, user list, clean and abrupt (TCP reset) disconnects, graceful server shutdown |

The graceful-shutdown test uses POSIX signals and is skipped on Windows.

### Results
| Environment | Result |
|---|---|
| Windows 11, Python 3.x.x | 44 tests run, 1 skipped (Linux/POSIX-only shutdown test), OK |




### Manual tests

Interactive client behavior, invalid IP/port handling, Ctrl+C shutdown, firewall, Wireshark, and the two-device test are listed in [docs/manual_test_plan.md](docs/manual_test_plan.md). Two-device results: _not yet recorded_.

## Limitations

This is an educational project, not production software.

- **No encryption.** All traffic is plain TCP and can be read by anyone who can observe the network. No TLS is implemented.
- **No authentication.** A username is a label, not a login.
- **Private messages are only hidden from other users.** The server can read them (it logs only metadata).
- **No heartbeat or keepalive tuning.** A client that vanishes without closing (for example a Wi-Fi drop) may not be noticed until a send to it fails.
- **No rate limiting or connection limit**, so a client can flood the server with valid messages.
- **One thread per client** does not scale to very large numbers of users.
- Messages are not stored; a client that is offline misses them.
- Command-line interface only.

## Future enhancements

- TLS using Python's `ssl` module, and real authentication
- Heartbeat/ping messages and TCP keepalive to detect silent disconnects
- Rate limiting and a maximum client count
- Tkinter or web GUI
- Chat rooms, message history, file transfer
- `asyncio` or `selectors` based server for better scalability
- Continuous integration running the test suite on Windows and Linux

## Documentation

- [Architecture](docs/architecture.md)
- [Networking concepts](docs/networking_concepts.md)
- [Manual test plan](docs/manual_test_plan.md)


## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.

Copyright (c) 2026 Nandini Dhondge 
Copyright (c) 2026 Kunal Dongare


