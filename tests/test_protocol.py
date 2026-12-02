import json
import re
import unittest

from common.protocol import (
    MAX_MESSAGE_BYTES, MAX_TEXT_LENGTH, MessageBuffer, ProtocolError,
    decode_message, encode_message, timestamp, validate_text, validate_username,
)


class TestEncodeDecode(unittest.TestCase):
    def test_encode_ends_with_newline_and_is_json(self):
        data = encode_message({"type": "chat", "text": "hi"})
        self.assertTrue(data.endswith(b"\n"))
        self.assertEqual(json.loads(data), {"type": "chat", "text": "hi"})

    def test_roundtrip_unicode(self):
        msg = {"type": "chat", "text": "héllo 你好 🙂"}
        self.assertEqual(decode_message(encode_message(msg).rstrip(b"\n")), msg)

    def test_newline_in_text_is_escaped(self):
        data = encode_message({"type": "chat", "text": "a\nb"})
        self.assertEqual(data.count(b"\n"), 1)   # only the delimiter

    def test_encode_too_large(self):
        with self.assertRaises(ProtocolError):
            encode_message({"type": "chat", "text": "x" * MAX_MESSAGE_BYTES})

    def test_decode_malformed_json(self):
        with self.assertRaises(ProtocolError):
            decode_message(b"not json")

    def test_decode_invalid_utf8(self):
        with self.assertRaises(ProtocolError):
            decode_message(b"\xff\xfe")

    def test_decode_not_an_object(self):
        with self.assertRaises(ProtocolError):
            decode_message(b"[1, 2, 3]")

    def test_decode_missing_type(self):
        with self.assertRaises(ProtocolError):
            decode_message(b'{"text": "hi"}')

    def test_decode_non_string_type(self):
        with self.assertRaises(ProtocolError):
            decode_message(b'{"type": 5}')


class TestMessageBuffer(unittest.TestCase):
    def test_single_message(self):
        self.assertEqual(MessageBuffer().feed(b'{"type":"a"}\n'), [b'{"type":"a"}'])

    def test_two_messages_in_one_chunk(self):
        self.assertEqual(MessageBuffer().feed(b"one\ntwo\n"), [b"one", b"two"])

    def test_message_split_across_chunks(self):
        buf = MessageBuffer()
        self.assertEqual(buf.feed(b"hel"), [])
        self.assertEqual(buf.feed(b"lo\n"), [b"hello"])

    def test_partial_message_kept_for_next_feed(self):
        buf = MessageBuffer()
        self.assertEqual(buf.feed(b"one\ntw"), [b"one"])
        self.assertEqual(buf.feed(b"o\n"), [b"two"])

    def test_empty_lines_ignored(self):
        self.assertEqual(MessageBuffer().feed(b"\n\nx\n"), [b"x"])

    def test_oversize_without_newline(self):
        with self.assertRaises(ProtocolError):
            MessageBuffer().feed(b"x" * MAX_MESSAGE_BYTES)

    def test_oversize_with_newline(self):
        with self.assertRaises(ProtocolError):
            MessageBuffer().feed(b"x" * MAX_MESSAGE_BYTES + b"\n")


class TestValidation(unittest.TestCase):
    def test_valid_usernames(self):
        for name in ("abc", "Alice_1", "a" * 20):
            self.assertEqual(validate_username(name), name)

    def test_invalid_usernames(self):
        for name in ("ab", "a" * 21, "has space", "bad!", "", None, 123):
            with self.assertRaises(ProtocolError, msg=repr(name)):
                validate_username(name)

    def test_text_is_stripped(self):
        self.assertEqual(validate_text("  hi  "), "hi")

    def test_text_empty(self):
        for text in ("", "   "):
            with self.assertRaises(ProtocolError):
                validate_text(text)

    def test_text_too_long(self):
        self.assertEqual(len(validate_text("x" * MAX_TEXT_LENGTH)), MAX_TEXT_LENGTH)
        with self.assertRaises(ProtocolError):
            validate_text("x" * (MAX_TEXT_LENGTH + 1))

    def test_text_control_characters(self):
        for text in ("a\x00b", "a\x1b[31mred", "a\nb"):
            with self.assertRaises(ProtocolError):
                validate_text(text)

    def test_text_not_a_string(self):
        with self.assertRaises(ProtocolError):
            validate_text(42)

    def test_timestamp_format(self):
        self.assertRegex(timestamp(), r"^\d{2}:\d{2}:\d{2}$")


if __name__ == "__main__":
    unittest.main()
