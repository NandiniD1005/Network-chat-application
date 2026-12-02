"""Integration tests: start the real server as a subprocess and talk to it over TCP."""
import os
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from common.protocol import MAX_MESSAGE_BYTES, MessageBuffer, decode_message, encode_message  # noqa: E402

CLOSED = object()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Conn:
    """A tiny test client speaking the JSON protocol."""

    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=3)
        self.buffer = MessageBuffer()
        self.pending = []
        self.closed = False

    def send(self, **message):
        self.sock.sendall(encode_message(message))

    def send_raw(self, data):
        self.sock.sendall(data)

    def next(self, timeout=2.0):
        """Next message dict, None on timeout, or CLOSED if the server closed the connection."""
        while not self.pending:
            if self.closed:
                return CLOSED
            self.sock.settimeout(timeout)
            try:
                data = self.sock.recv(4096)
            except socket.timeout:
                return None
            except OSError:
                self.closed = True
                continue
            if not data:
                self.closed = True
                continue
            self.pending += [decode_message(line) for line in self.buffer.feed(data)]
        return self.pending.pop(0)

    def expect(self, kind, contains=None, timeout=2.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = self.next(timeout=max(0.05, deadline - time.time()))
            if msg is None or msg is CLOSED:
                break
            if msg.get("type") == kind and (contains is None or contains in str(msg.get("text", ""))):
                return msg
        raise AssertionError(f"did not receive {kind!r} containing {contains!r}")

    def drain(self):
        while self.next(timeout=0.3) not in (None, CLOSED):
            pass

    def abort(self):
        """Close with a TCP reset (simulates a crash / network interruption)."""
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        self.sock.close()

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.port = free_port()
        self.workdir = tempfile.TemporaryDirectory()
        self.proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "server", "server.py"), "--port", str(self.port)],
            cwd=self.workdir.name, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.conns = []
        deadline = time.time() + 5
        while True:
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.5).close()
                break
            except OSError:
                if time.time() > deadline:
                    self.fail("server did not start")
                time.sleep(0.1)

    def tearDown(self):
        for conn in self.conns:
            conn.close()
        if self.proc.poll() is None:
            self.proc.terminate()
        self.proc.wait(timeout=5)
        self.workdir.cleanup()

    def connect(self):
        conn = Conn(self.port)
        self.conns.append(conn)
        return conn

    def join(self, name):
        conn = self.connect()
        conn.send(type="join", username=name)
        conn.expect("system", "Welcome")
        return conn


class TestConnections(ServerTestCase):
    def test_single_client_connects(self):
        alice = self.connect()
        alice.send(type="join", username="alice")
        self.assertIn("alice", alice.expect("system", "Welcome")["text"])

    def test_multiple_clients_connect_simultaneously(self):
        results, errors = [], []

        def worker(name):
            try:
                conn = self.connect()
                conn.send(type="join", username=name)
                conn.expect("system", "Welcome")
                results.append(conn)
            except Exception as exc:               # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(f"user{i}",)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 8)
        results[0].drain()
        results[0].send(type="users")
        self.assertEqual(len(results[0].expect("users")["users"]), 8)

    def test_duplicate_username_rejected_case_insensitive(self):
        self.join("alice")
        second = self.connect()
        second.send(type="join", username="ALICE")
        self.assertIn("already taken", second.expect("error")["text"])
        self.assertIs(second.next(), CLOSED)

    def test_invalid_username_rejected(self):
        conn = self.connect()
        conn.send(type="join", username="a b")
        conn.expect("error")
        self.assertIs(conn.next(), CLOSED)

    def test_chat_before_join_rejected(self):
        conn = self.connect()
        conn.send(type="chat", text="hello")
        conn.expect("error", "join")
        self.assertIs(conn.next(), CLOSED)


class TestMessaging(ServerTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.join("alice")
        self.bob = self.join("bob")
        self.carol = self.join("carol")
        for conn in (self.alice, self.bob, self.carol):
            conn.drain()

    def test_broadcast_reaches_others_but_not_sender(self):
        self.alice.send(type="chat", text="hello all")
        for receiver in (self.bob, self.carol):
            msg = receiver.expect("chat")
            self.assertEqual((msg["from"], msg["text"]), ("alice", "hello all"))
        self.assertIsNone(self.alice.next(timeout=0.5))

    def test_chat_has_timestamp(self):
        self.alice.send(type="chat", text="hi")
        self.assertRegex(self.bob.expect("chat")["timestamp"], r"^\d{2}:\d{2}:\d{2}$")

    def test_message_split_across_two_sends(self):
        data = encode_message({"type": "chat", "text": "split me"})
        self.alice.send_raw(data[:8])
        time.sleep(0.2)
        self.alice.send_raw(data[8:])
        self.assertEqual(self.bob.expect("chat")["text"], "split me")

    def test_two_messages_in_one_send(self):
        self.alice.send_raw(encode_message({"type": "chat", "text": "one"})
                            + encode_message({"type": "chat", "text": "two"}))
        self.assertEqual(self.bob.expect("chat")["text"], "one")
        self.assertEqual(self.bob.expect("chat")["text"], "two")

    def test_malformed_message_keeps_connection(self):
        self.alice.send_raw(b"this is not json\n")
        self.alice.expect("error", "Malformed")
        self.alice.send(type="chat", text="still here")
        self.assertEqual(self.bob.expect("chat")["text"], "still here")

    def test_control_characters_rejected(self):
        self.alice.send(type="chat", text="\x1b[31mred")
        self.alice.expect("error", "control")
        self.assertIsNone(self.bob.next(timeout=0.5))

    def test_oversized_message_disconnects_sender(self):
        self.alice.send_raw(b"x" * (MAX_MESSAGE_BYTES + 100))
        self.assertIs(self._closed_eventually(self.alice), True)
        self.bob.expect("system", "alice left")

    @staticmethod
    def _closed_eventually(conn):
        for _ in range(10):
            if conn.next(timeout=0.5) is CLOSED:
                return True
        return False


class TestPrivateAndUsers(ServerTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.join("alice")
        self.bob = self.join("bob")
        self.carol = self.join("carol")
        for conn in (self.alice, self.bob, self.carol):
            conn.drain()

    def test_private_message_only_reaches_recipient_and_sender(self):
        self.alice.send(type="private", to="bob", text="secret")
        received = self.bob.expect("private")
        self.assertEqual((received["from"], received["to"], received["text"]),
                         ("alice", "bob", "secret"))
        self.assertEqual(self.alice.expect("private")["to"], "bob")   # confirmation copy
        self.assertIsNone(self.carol.next(timeout=0.5))

    def test_private_to_unknown_user(self):
        self.alice.send(type="private", to="nobody", text="hi")
        self.alice.expect("error", "not found")

    def test_private_to_self_rejected(self):
        self.alice.send(type="private", to="alice", text="hi me")
        self.alice.expect("error", "yourself")

    def test_user_list(self):
        self.alice.send(type="users")
        self.assertEqual(self.alice.expect("users")["users"], ["alice", "bob", "carol"])

    def test_user_list_updates_after_disconnect(self):
        self.bob.close()
        self.alice.expect("system", "bob left")
        self.alice.send(type="users")
        self.assertEqual(self.alice.expect("users")["users"], ["alice", "carol"])


class TestDisconnects(ServerTestCase):
    def test_clean_disconnect_announced(self):
        alice, bob = self.join("alice"), self.join("bob")
        alice.drain()
        bob.close()
        alice.expect("system", "bob left")

    def test_abrupt_disconnect_announced(self):
        alice, bob = self.join("alice"), self.join("bob")
        alice.drain()
        bob.abort()
        alice.expect("system", "bob left")

    @unittest.skipUnless(os.name == "posix", "graceful Ctrl+C test needs POSIX signals")
    def test_server_shutdown_notifies_clients(self):
        alice = self.join("alice")
        self.proc.send_signal(signal.SIGINT)
        alice.expect("system", "shutting down")
        self.assertIs(alice.next(), CLOSED)
        self.assertEqual(self.proc.wait(timeout=5), 0)


if __name__ == "__main__":
    unittest.main()
