"""Step 4: chat client with private messages and an online user list."""
import os
import socket
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common.protocol import (  # noqa: E402
    MessageBuffer, ProtocolError, decode_message, encode_message,
    validate_text, validate_username,
)

BUFFER_SIZE = 1024
CONNECT_TIMEOUT = 5
HELP = "Commands: /msg <user> <text>  |  /users  |  /help  |  /quit"


def show(text):
    """Print an incoming line without wrecking the 'You: ' prompt."""
    print("\r" + text + "\nYou: ", end="", flush=True)


def display(message, me):
    kind = message.get("type")
    stamp = message.get("timestamp", "--:--:--")
    if kind == "chat":
        show(f"[{stamp}] {message.get('from', '?')}: {message.get('text', '')}")
    elif kind == "private":
        sender, target = message.get("from", "?"), message.get("to", "?")
        sender = "you" if sender == me else sender
        target = "you" if target == me else target
        show(f"[{stamp}] (private) {sender} -> {target}: {message.get('text', '')}")
    elif kind == "system":
        show(f"[{stamp}] * {message.get('text', '')}")
    elif kind == "users":
        names = message.get("users", [])
        if isinstance(names, list):
            show(f"Online ({len(names)}): " + ", ".join(str(n) for n in names))
    elif kind == "error":
        show(f"[ERROR] {message.get('text', '')}")


def receive_loop(sock, stop_event, me):
    buffer = MessageBuffer()
    try:
        while not stop_event.is_set():
            data = sock.recv(BUFFER_SIZE)
            if not data:
                print("\n[CLIENT] Server closed the connection. Press Enter to exit.")
                break
            for line in buffer.feed(data):
                try:
                    display(decode_message(line), me)
                except ProtocolError:
                    continue                  # ignore malformed server messages
    except (OSError, ProtocolError):
        if not stop_event.is_set():
            print("\n[CLIENT] Connection lost. Press Enter to exit.")
    stop_event.set()


def ask(prompt, default=None):
    value = input(prompt).strip()
    return value or default


def handle_command(sock, text):
    """Handle a line starting with '/'. Returns False if the user wants to quit."""
    command, _, rest = text.partition(" ")
    command = command.lower()
    if command == "/quit":
        return False
    if command == "/help":
        print(HELP)
    elif command == "/users":
        sock.sendall(encode_message({"type": "users"}))
    elif command == "/msg":
        parts = rest.strip().split(None, 1)
        if len(parts) < 2:
            print("[CLIENT] Usage: /msg <user> <text>")
        else:
            target, body = parts
            body = validate_text(body)
            sock.sendall(encode_message({"type": "private", "to": target, "text": body}))
    else:
        print(f"[CLIENT] Unknown command. {HELP}")
    return True


def main():
    host = ask("Server IP [127.0.0.1]: ", "127.0.0.1")
    port_text = ask("Port [5000]: ", "5000")
    try:
        port = int(port_text)
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        print("[CLIENT] Invalid port. It must be a number from 1 to 65535.")
        return

    while True:
        username = ask("Username (3-20 letters/digits/_): ", "")
        try:
            validate_username(username)
            break
        except ProtocolError as exc:
            print(f"[CLIENT] {exc}")

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(CONNECT_TIMEOUT)
    try:
        sock.connect((host, port))
    except socket.gaierror:
        print(f"[CLIENT] Invalid address: {host}")
        sock.close()
        return
    except socket.timeout:
        print(f"[CLIENT] Connection to {host}:{port} timed out.")
        sock.close()
        return
    except OSError as exc:
        print(f"[CLIENT] Could not connect to {host}:{port} ({exc}). Is the server running?")
        sock.close()
        return
    sock.settimeout(None)

    stop_event = threading.Event()
    try:
        sock.sendall(encode_message({"type": "join", "username": username}))
    except OSError:
        print("[CLIENT] Connection lost.")
        sock.close()
        return

    print("[CLIENT] Connected. " + HELP)
    threading.Thread(target=receive_loop, args=(sock, stop_event, username),
                     daemon=True).start()

    try:
        while not stop_event.is_set():
            text = input("You: ").strip()
            if stop_event.is_set():
                break
            if not text:
                continue
            try:
                if text.startswith("/"):
                    if not handle_command(sock, text):
                        break
                else:
                    sock.sendall(encode_message({"type": "chat", "text": validate_text(text)}))
            except ProtocolError as exc:
                print(f"[CLIENT] {exc}")
            except OSError:
                print("[CLIENT] Connection lost.")
                break
    except (EOFError, KeyboardInterrupt):
        pass
    finally:
        stop_event.set()
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        sock.close()
        print("[CLIENT] Disconnected.")


if __name__ == "__main__":
    main()
