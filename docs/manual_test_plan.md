# Manual Test Plan

Automated tests cover the protocol and server logic (`python -m unittest discover -s tests -v`).
This plan covers what needs a human: the interactive client, Windows behavior, and multiple devices.

**Record your own results.** Fill in the Result column (Pass / Fail / notes) only for tests you actually ran.

| ID | Test | Steps | Expected | Result |
|---|---|---|---|---|
| M1 | One client connects | Start server, start one client, enter a username | Welcome message; server logs the join and `Online: 1` | |
| M2 | Multiple clients | Start 3 clients with different names | Each sees "joined" notices; `/users` lists all three | |
| M3 | Broadcast | Send a message from one client | Others see it with a timestamp; the sender does not see an echo | |
| M4 | Private message | `/msg bob hello` from alice | Only bob (and alice's confirmation) see it | |
| M5 | Invalid port | Enter `5001` (no server there) | "Could not connect ... Is the server running?" | |
| M6 | Invalid port value | Enter `abc` | "Invalid port" message | |
| M7 | Invalid IP | Enter `999.1.1.1` | "Invalid address" message | |
| M8 | Duplicate username | Join twice as `alice` / `ALICE` | Second client gets "Username already taken" | |
| M9 | Invalid username | Enter `a b` | Client asks again | |
| M10 | Over-long message | Paste more than 500 characters | Client refuses it | |
| M11 | Clean disconnect | `/quit` in one client | Others see "left the chat"; server logs it | |
| M12 | Abrupt disconnect | Close a client window with the X button | Server logs the disconnect; others see "left the chat" | |
| M13 | Server shutdown | Ctrl+C on the server while clients are connected | Clients are told, then show "Server closed the connection" | |
| M14 | Network interruption | During a chat, turn off Wi-Fi on a client device (two-device test) | Record what the server and client each do and how long it takes. Note: no heartbeat is implemented, so a silent drop may not be noticed immediately by the server. | |
| M15 | Port already in use | Start two servers on the same port | Second server logs "Cannot bind" and exits | |
| M16 | Log file | After a session, open `server.log` | Joins, messages, disconnects present; private message content absent | |
| M17 | Socket states | `netstat -an` (Windows) with 2 clients connected | One LISTENING and ESTABLISHED entries for the port | |
| M18 | Handshake capture | Wireshark on loopback, filter `tcp.port == 5000` | SYN, SYN-ACK, ACK visible when a client connects | |

## Two-device test (same Wi-Fi)

1. Connect both devices to the same Wi-Fi network.
2. On the server machine, find its IPv4 address: `ipconfig` (Windows) or `ip addr` / `ifconfig` (Linux/macOS). Example: `192.168.1.25`.
3. Start the server on all interfaces: `python server/server.py --host 0.0.0.0 --port 5000`.
4. On Windows, allow Python through Windows Defender Firewall for **Private** networks when prompted (or add an inbound rule for TCP port 5000).
5. On the second device, run the client and enter the server's IP address and port 5000.
6. Optional connectivity check from the second device (Windows PowerShell): `Test-NetConnection 192.168.1.25 -Port 5000`.
7. Repeat M2-M4 and M11-M14.

If it will not connect: confirm both devices are on the same network, check the firewall rule, and note that some routers and guest networks block device-to-device traffic ("client isolation").
