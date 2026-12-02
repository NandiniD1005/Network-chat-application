"""Step 3: multi-client chat server with JSON framing, usernames,
timestamps, input validation and activity logging."""
import argparse
import logging
import os
import socket
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common.protocol import (  # noqa: E402
    MessageBuffer, ProtocolError, decode_message, encode_message,
    timestamp, validate_text, validate_username,
)

BUFFER_SIZE = 1024
JOIN_TIMEOUT = 30          # seconds a new connection has to send its "join" message

log = logging.getLogger("chat-server")
users = {}                 # lowercase username -> ClientInfo
users_lock = threading.Lock()


class ClientInfo:
    def __init__(self, sock, address):
        self.sock = sock
        self.address = address
        self.username = None                 # set after a successful "join"
        self.send_lock = threading.Lock()    # one thread at a time may write to this socket

    @property
    def label(self):
        return self.username or f"{self.address[0]}:{self.address[1]}"


def system_message(text):
    return {"type": "system", "text": text, "timestamp": timestamp()}


def error_message(text):
    return {"type": "error", "text": text}


def send(info, message):
    """Send one message to one client. Returns False if it failed."""
    try:
        data = encode_message(message)
        with info.send_lock:
            info.sock.sendall(data)
        return True
    except (OSError, ProtocolError):
        return False


def online_count():
    with users_lock:
        return len(users)


def remove_client(info):
    """Unregister and close. Returns True only for the call that really removed a joined user."""
    removed = False
    if info.username:
        with users_lock:
            if users.get(info.username.lower()) is info:
                del users[info.username.lower()]
                removed = True
    try:
        info.sock.shutdown(socket.SHUT_RDWR)   # wakes a thread blocked in recv()
    except OSError:
        pass
    try:
        info.sock.close()
    except OSError:
        pass
    return removed


def drop_client(info, reason="disconnected"):
    if remove_client(info):
        log.info("%s %s. Online: %d", info.username, reason, online_count())
        broadcast(system_message(f"{info.username} left the chat"))


def broadcast(message, exclude=None):
    with users_lock:
        targets = [u for u in users.values() if u is not exclude]
    for target in targets:
        if not send(target, message):
            drop_client(target, "dropped (send failed)")


def register(info, message):
    try:
        name = validate_username(message.get("username"))
    except ProtocolError as exc:
        send(info, error_message(str(exc)))
        return False
    with users_lock:
        taken = name.lower() in users
        if not taken:
            users[name.lower()] = info
            info.username = name
    if taken:
        send(info, error_message("Username already taken"))
        return False
    info.sock.settimeout(None)               # joined: no more timeout
    send(info, system_message(f"Welcome, {name}!"))
    log.info("%s joined from %s:%s. Online: %d", name, info.address[0], info.address[1], online_count())
    broadcast(system_message(f"{name} joined the chat"), exclude=info)
    return True


def online_users():
    with users_lock:
        return sorted((u.username for u in users.values()), key=str.lower)


def handle_private(info, message):
    """Deliver a private message to one user (and a copy back to the sender)."""
    try:
        text = validate_text(message.get("text"))
    except ProtocolError as exc:
        send(info, error_message(str(exc)))
        return True
    try:
        target_name = validate_username(message.get("to"))
    except ProtocolError:
        send(info, error_message("User not found"))
        return True
    with users_lock:
        target = users.get(target_name.lower())
    if target is None:
        send(info, error_message("User not found"))
        return True
    if target is info:
        send(info, error_message("You cannot send a private message to yourself"))
        return True
    payload = {"type": "private", "from": info.username, "to": target.username,
               "text": text, "timestamp": timestamp()}
    if not send(target, payload):
        drop_client(target, "dropped (send failed)")
        send(info, error_message("Could not deliver message"))
        return True
    send(info, payload)                       # confirmation copy for the sender
    # Log metadata only: private message content is not written to the log.
    log.info("%s -> %s (private, %d chars)", info.username, target.username, len(text))
    return True


def process_line(info, line):
    """Handle one framed message. Returns False if the connection should be closed."""
    try:
        message = decode_message(line)
    except ProtocolError as exc:
        send(info, error_message(str(exc)))
        log.warning("Malformed message from %s", info.label)
        return info.username is not None     # tolerate junk after join, not before

    kind = message["type"]
    if info.username is None:
        if kind != "join":
            send(info, error_message("Send a join message first"))
            return False
        return register(info, message)

    if kind == "chat":
        try:
            text = validate_text(message.get("text"))
        except ProtocolError as exc:
            send(info, error_message(str(exc)))
            return True
        log.info("%s: %s", info.username, text)
        broadcast({"type": "chat", "from": info.username, "text": text,
                   "timestamp": timestamp()}, exclude=info)
        return True

    if kind == "private":
        return handle_private(info, message)

    if kind == "users":
        send(info, {"type": "users", "users": online_users()})
        return True

    send(info, error_message("Unknown message type"))
    return True


def handle_client(sock, address):
    """One thread per client."""
    info = ClientInfo(sock, address)
    buffer = MessageBuffer()
    sock.settimeout(JOIN_TIMEOUT)
    try:
        while True:
            data = sock.recv(BUFFER_SIZE)
            if not data:
                break
            for line in buffer.feed(data):
                if not process_line(info, line):
                    return
    except socket.timeout:
        send(info, error_message("Join timed out"))
        log.info("%s timed out before joining", info.label)
    except ProtocolError as exc:
        send(info, error_message(str(exc)))
        log.warning("Protocol violation from %s: %s", info.label, exc)
    except OSError as exc:
        log.info("Connection with %s lost (%s)", info.label, type(exc).__name__)
    finally:
        if info.username:
            drop_client(info)
        else:
            remove_client(info)


def main():
    parser = argparse.ArgumentParser(description="TCP chat server")
    parser.add_argument("--host", default="127.0.0.1",
                        help="address to bind (use 0.0.0.0 to accept other devices)")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [SERVER] %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.StreamHandler(), logging.FileHandler("server.log", encoding="utf-8")],
    )

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server_socket.bind((args.host, args.port))
    except OSError as exc:
        log.error("Cannot bind to %s:%s (%s)", args.host, args.port, exc)
        return
    server_socket.listen(5)
    server_socket.settimeout(1.0)            # lets Ctrl+C work on Windows
    log.info("Listening on %s:%s (Ctrl+C to stop)", args.host, args.port)

    try:
        while True:
            try:
                client_socket, address = server_socket.accept()
            except socket.timeout:
                continue
            log.info("Connection from %s:%s", address[0], address[1])
            threading.Thread(target=handle_client, args=(client_socket, address),
                             daemon=True).start()
    except KeyboardInterrupt:
        log.info("Shutting down...")
    finally:
        with users_lock:
            remaining = list(users.values())
        for info in remaining:
            send(info, system_message("Server is shutting down"))
            remove_client(info)
        server_socket.close()
        log.info("Stopped")


if __name__ == "__main__":
    main()
