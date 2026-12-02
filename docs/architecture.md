# Architecture

## 1. Overview

The system is a classic **client-server** design over **TCP**. One server process
accepts many client connections. Clients never talk to each other directly: every
message goes to the server, which validates it and forwards it.

```mermaid
flowchart LR
    C1["Client A<br/>main thread: input<br/>thread: receive"] <-->|TCP| S
    C2["Client B"] <-->|TCP| S
    C3["Client C"] <-->|TCP| S
    subgraph S["Server process"]
        A["Main thread<br/>accept loop"] --> T1["Handler thread A"]
        A --> T2["Handler thread B"]
        A --> T3["Handler thread C"]
        T1 --- U[("users table<br/>protected by lock")]
        T2 --- U
        T3 --- U
    end
```

## 2. Modules

| Module | Responsibility |
|---|---|
| `common/protocol.py` | Message encoding/decoding, newline framing (`MessageBuffer`), validation rules, size limits. Shared by server and client so both sides agree on the format. |
| `server/server.py` | Listening socket, accept loop, one handler thread per client, user registry, broadcast, private messages, logging, graceful shutdown. |
| `client/client.py` | Connection setup and error handling, username entry, a receive thread, command parsing (`/msg`, `/users`, `/help`, `/quit`). |
| `tests/test_protocol.py` | Unit tests for the protocol layer (no network). |
| `tests/test_server.py` | Integration tests: start the real server as a subprocess, connect with raw sockets. |

## 3. Threading model

**Server**
- The main thread runs `accept()` in a loop (with a 1-second timeout so Ctrl+C works on Windows).
- Each accepted connection gets a daemon thread running `handle_client()`, which blocks in `recv()`.
- Shared state is the `users` dictionary (lowercase username to `ClientInfo`). Every access holds `users_lock`.
- Each client has its own `send_lock`, so two threads broadcasting to the same client cannot interleave bytes.
- The lock is released before sending, so one slow client cannot freeze lookups for everyone else.

**Client**
- The main thread reads keyboard input and sends.
- A background thread blocks in `recv()` and prints incoming messages.
- A `threading.Event` signals both sides to stop.

## 4. Connection lifecycle

```mermaid
stateDiagram-v2
    [*] --> Connected: TCP accepted
    Connected --> Joined: valid join
    Connected --> Closed: bad join, junk, 30 s timeout
    Joined --> Joined: chat, private, users
    Joined --> Closed: quit, reset, protocol violation
    Closed --> [*]
```

- Before `join`, only a valid `join` message is accepted. Anything else closes the connection.
- After `join`, a malformed message gets an error reply but the connection stays open.
- An oversized message is a protocol violation and closes the connection.

## 5. Message flow

```mermaid
sequenceDiagram
    participant A as Client alice
    participant S as Server
    participant B as Client bob
    A->>S: TCP connect (handshake done by the OS)
    A->>S: join (username alice)
    S-->>A: system: Welcome alice
    B->>S: join (username bob)
    S-->>B: system: Welcome bob
    S-->>A: system: bob joined
    A->>S: chat (text hello)
    S-->>B: chat from alice with timestamp
    A->>S: private (to bob)
    S-->>B: private from alice
    S-->>A: private confirmation copy
    B->>S: TCP close
    S-->>A: system: bob left
```

## 6. Protocol specification

Transport: TCP. Encoding: UTF-8. Each message is one JSON object followed by a newline (`\n`).
JSON escapes control characters, so a raw newline inside a message is impossible and the delimiter is unambiguous.

| Direction | Type | Fields |
|---|---|---|
| C to S | `join` | `username` (must be the first message) |
| C to S | `chat` | `text` |
| C to S | `private` | `to`, `text` |
| C to S | `users` | none |
| S to C | `chat` | `from`, `text`, `timestamp` |
| S to C | `private` | `from`, `to`, `text`, `timestamp` |
| S to C | `system` | `text`, `timestamp` |
| S to C | `users` | `users` (list of names) |
| S to C | `error` | `text` |

Rules (see `common/protocol.py`):
- Maximum message size: 4096 bytes including the newline.
- Maximum text length: 500 characters. Control characters are rejected.
- Usernames: 3-20 characters from `A-Z a-z 0-9 _`, unique case-insensitively.
- The server sets `from` and `timestamp`. Clients cannot forge them.

## 7. Error handling

| Situation | Behavior |
|---|---|
| Client closes cleanly (`recv()` returns empty bytes) | Handler cleans up and announces the departure. |
| Client crashes or connection reset (`OSError`) | Same cleanup path, logged with the exception name. |
| Send to a dead client fails | That client is removed and announced. |
| Malformed JSON after join | Error reply, connection kept. |
| Oversized message | Error reply, connection closed. |
| No `join` within 30 s | Error reply, connection closed. |
| Server port already in use | Logged error, server exits. |
| Client: bad port, bad address, refused, timeout | Clear message, client exits. |
| Server Ctrl+C | Clients are notified, sockets closed, listening socket closed. |

## 8. Design decisions and trade-offs

- **Thread per client** keeps the code easy to read and demonstrates concurrency directly. It does not scale to thousands of clients; `selectors` or `asyncio` would be the next step.
- **Newline-delimited JSON** is human-readable and simple to debug. A length-prefixed binary format would be more compact and robust for binary data.
- **Server-side timestamps** avoid depending on client clocks.
- **Shared `protocol.py`** guarantees both sides use the same limits and validation, and lets the protocol be unit-tested without sockets.
- **Private messages are routed, not encrypted.** The server can read them. The log records only sender, recipient and length.

## 9. Known gaps

- No TLS, so no confidentiality or integrity on the wire. No authentication.
- No heartbeat or TCP keepalive tuning: if a client disappears without a FIN or RST (for example a Wi-Fi drop), the server may not notice until a send fails.
- No rate limiting or connection limit.
- Unjoined connections are not tracked at shutdown; they end when the process exits.
