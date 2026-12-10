"""A minimal RFC 6455 WebSocket client using only the standard library."""

import base64
import hashlib
import json
import os
import socket
import ssl
import struct
import time
import urllib.parse

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class WebSocketError(Exception):
    pass


class WebSocketClient:
    def __init__(self, url: str, timeout: float = 10.0):
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme == "wss":
            self._host = parsed.hostname or "127.0.0.1"
            self._port = parsed.port or 443
            self._tls = True
        elif parsed.scheme == "ws":
            self._host = parsed.hostname or "127.0.0.1"
            self._port = parsed.port or 80
            self._tls = False
        else:
            raise WebSocketError(f"not a ws:// or wss:// URL: {url}")
        self._path = parsed.path or "/"
        if parsed.query:
            self._path += "?" + parsed.query
        self._timeout = timeout
        self._sock: socket.socket | None = None
        self._buffer = b""
        self._closed = False

    def connect(self) -> None:
        sock = socket.create_connection((self._host, self._port), timeout=self._timeout)
        if self._tls:
            context = ssl.create_default_context()
            sock = context.wrap_socket(sock, server_hostname=self._host)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {self._path} HTTP/1.1\r\n"
            f"Host: {self._host}:{self._port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        sock.settimeout(self._timeout)
        sock.sendall(request.encode("ascii"))
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = sock.recv(4096)
            if not chunk:
                raise WebSocketError("server closed during handshake")
            head += chunk
        line_end = head.index(b"\r\n")
        status_line = head[:line_end].decode("latin-1")
        if " 101 " not in status_line:
            raise WebSocketError(f"handshake failed: {status_line}")
        accept = b""
        for line in head[line_end:].split(b"\r\n"):
            if line.lower().startswith(b"sec-websocket-accept:"):
                accept = line.split(b":", 1)[1].strip()
        expect = base64.b64encode(
            hashlib.sha1((key + _GUID).encode()).digest()
        ).decode()
        if accept.decode() != expect:
            raise WebSocketError("bad Sec-WebSocket-Accept from server")
        self._sock = sock
        self._buffer = head[head.index(b"\r\n\r\n") + 4 :]

    def _recv_exact(self, count: int) -> bytes:
        assert self._sock is not None
        while len(self._buffer) < count:
            chunk = self._sock.recv(max(4096, count - len(self._buffer)))
            if not chunk:
                self._closed = True
                raise WebSocketError("connection closed")
            self._buffer += chunk
        data, self._buffer = self._buffer[:count], self._buffer[count:]
        return data

    def send(self, text: str) -> None:
        assert self._sock is not None
        payload = text.encode("utf-8")
        header = bytearray()
        header.append(0x81)  # FIN + text frame
        length = len(payload)
        mask_bit = 0x80
        if length < 126:
            header.append(mask_bit | length)
        elif length < 65536:
            header.append(mask_bit | 126)
            header += struct.pack(">H", length)
        else:
            header.append(mask_bit | 127)
            header += struct.pack(">Q", length)
        mask = os.urandom(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def _read_frame(self):
        first = self._recv_exact(1)[0]
        opcode = first & 0x0F
        second = self._recv_exact(1)[0]
        length = second & 0x7F
        if length == 126:
            length = struct.unpack(">H", self._recv_exact(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self._recv_exact(8))[0]
        if second & 0x80:
            raise WebSocketError("server frame was masked, which the RFC forbids")
        payload = self._recv_exact(length) if length else b""
        return opcode, payload

    def recv(self) -> str | None:
        """Return the next text message, or None when the server closes."""
        if self._closed:
            return None
        try:
            while True:
                opcode, payload = self._read_frame()
                if opcode == 0x8:  # close
                    self._closed = True
                    return None
                if opcode == 0x9:  # ping -> pong
                    self._send_frame(0xA, payload)
                    continue
                if opcode == 0xA:  # pong
                    continue
                if opcode in (0x1, 0x2, 0x0):  # text, binary, continuation
                    if opcode == 0x1:
                        return payload.decode("utf-8", "replace")
                    continue
        except (WebSocketError, OSError, struct.error):
            self._closed = True
            return None

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        assert self._sock is not None
        mask = os.urandom(4)
        header = bytearray([0x80 | opcode, 0x80 | len(payload)])
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._send_frame(0x8, b"")
            except OSError:
                pass
            try:
                self._sock.close()
            finally:
                self._sock = None
                self._closed = True


def iter_messages(client: WebSocketClient, deadline: float | None = None):
    """Yield parsed JSON messages until the deadline passes or the socket ends."""
    while True:
        if deadline is not None and time.monotonic() > deadline:
            return
        message = client.recv()
        if message is None:
            return
        try:
            yield json.loads(message)
        except json.JSONDecodeError:
            continue
