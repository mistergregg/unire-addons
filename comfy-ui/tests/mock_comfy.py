#!/usr/bin/env python3
"""A tiny stub of ComfyUI's server API, for testing unire-comfy without ComfyUI.

Run it with: python3 tests/mock_comfy.py [port]
It implements enough of the real endpoints to exercise the client: /prompt,
/queue, /interrupt, /history, /upload/image, /view, /object_info, /system_stats
and a /ws channel that streams a scripted progress event sequence.
"""

import base64
import hashlib
import json
import struct
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

STATE = {
    "queue": [],  # list of [number, prompt_id, prompt]
    "history": {},  # prompt_id -> entry
    "uploads": {},  # name -> bytes
    "interrupted": 0,
    "next_number": 1,
    "lock": threading.Lock(),
}

OBJECT_INFO = {
    "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [[]]}}},
    "CLIPTextEncode": {"input": {"required": {"text": ["STRING"], "clip": [["CLIP"]]}}},
    "EmptyLatentImage": {
        "input": {
            "required": {"width": ["INT"], "height": ["INT"], "batch_size": ["INT"]}
        }
    },
    "KSampler": {
        "input": {
            "required": {
                "seed": ["INT"],
                "steps": ["INT"],
                "cfg": ["FLOAT"],
                "sampler_name": [[]],
                "scheduler": [[]],
                "denoise": ["FLOAT"],
                "positive": [["CONDITIONING"]],
                "negative": [["CONDITIONING"]],
                "latent_image": [["LATENT"]],
            }
        }
    },
    "VAEEncode": {"input": {"required": {"pixels": [["IMAGE"]], "vae": [["VAE"]]}}},
    "VAEDecode": {"input": {"required": {"samples": [["LATENT"]], "vae": [["VAE"]]}}},
    "SaveImage": {
        "input": {"required": {"filename_prefix": ["STRING"], "images": [["IMAGE"]]}}
    },
    "LoadImage": {"input": {"required": {"image": [["COMFYUI_INPUT"]]}}},
}


def ws_frame(payload: bytes, opcode: int = 0x1) -> bytes:
    header = bytearray([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header += struct.pack(">H", length)
    else:
        header.append(127)
        header += struct.pack(">Q", length)
    return bytes(header) + payload


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, code, body=b"", content_type="application/json"):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/system_stats":
            self._send(
                200,
                json.dumps(
                    {
                        "system": {
                            "comfyui_version": "0.0-mock",
                            "python_version": "3.12",
                        },
                        "devices": [
                            {
                                "name": "mock gpu",
                                "vram_total": 8 * 2**30,
                                "vram_free": 6 * 2**30,
                            }
                        ],
                    }
                ),
            )
        elif path == "/queue":
            with STATE["lock"]:
                body = {"queue_running": [], "queue_pending": STATE["queue"]}
            self._send(200, json.dumps(body))
        elif path == "/history":
            with STATE["lock"]:
                body = dict(STATE["history"])
            self._send(200, json.dumps(body))
        elif path.startswith("/history/"):
            prompt_id = path[len("/history/") :]
            with STATE["lock"]:
                entry = STATE["history"].get(urllib.parse.unquote(prompt_id))
            self._send(200 if entry else 404, json.dumps(entry) if entry else "{}")
        elif path == "/object_info":
            self._send(200, json.dumps(OBJECT_INFO))
        elif path.startswith("/object_info/"):
            name = urllib.parse.unquote(path[len("/object_info/") :])
            entry = OBJECT_INFO.get(name)
            self._send(200 if entry else 404, json.dumps(entry) if entry else "{}")
        elif path == "/view":
            query = urllib.parse.parse_qs(parsed.query)
            name = query.get("filename", [""])[0]
            with STATE["lock"]:
                blob = STATE["uploads"].get(name)
            if blob is None:
                self._send(404, b"not found", "text/plain")
            else:
                self._send(200, blob, "image/png")
        elif path == "/ws":
            self._handle_ws()
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        body = self._read_body()
        if path == "/prompt":
            data = json.loads(body.decode())
            prompt_id = "prompt-" + str(STATE["next_number"])
            with STATE["lock"]:
                STATE["next_number"] += 1
                number = len(STATE["queue"]) + 100
                STATE["queue"].append(
                    [number, prompt_id, data.get("prompt"), data.get("extra_data")]
                )
                STATE["history"][prompt_id] = {
                    "prompt": [None, prompt_id, data.get("prompt"), None],
                    "outputs": {
                        "9": {
                            "images": [
                                {
                                    "filename": prompt_id + "_00001_.png",
                                    "subfolder": "",
                                    "type": "output",
                                }
                            ]
                        }
                    },
                    "status": {"status_str": "success", "completed": True},
                }
                # Move it out of the queue like a real server would after a moment.
                STATE["queue"] = [
                    item for item in STATE["queue"] if item[1] != prompt_id
                ]
            self._send(
                200,
                json.dumps(
                    {"prompt_id": prompt_id, "number": number, "node_errors": {}}
                ),
            )
        elif path == "/interrupt":
            with STATE["lock"]:
                STATE["interrupted"] += 1
                STATE["queue"] = []
            self._send(200, "{}")
        elif path == "/upload/image":
            self._handle_upload(body)
        elif path == "/queue":
            data = json.loads(body.decode() or "{}")
            with STATE["lock"]:
                if data.get("clear"):
                    STATE["queue"] = []
                for prompt_id in data.get("delete", []):
                    STATE["queue"] = [i for i in STATE["queue"] if i[1] != prompt_id]
            self._send(200, "{}")
        elif path == "/history":
            data = json.loads(body.decode() or "{}")
            with STATE["lock"]:
                if data.get("clear"):
                    STATE["history"] = {}
                for prompt_id in data.get("delete", []):
                    STATE["history"].pop(prompt_id, None)
            self._send(200, "{}")
        else:
            self._send(404, b"not found", "text/plain")

    def do_DELETE(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/queue":
            with STATE["lock"]:
                STATE["queue"] = []
            self._send(200, "{}")
        else:
            self._send(404, b"not found", "text/plain")

    def _handle_upload(self, body):
        content_type = self.headers.get("Content-Type", "")
        if "boundary=" not in content_type:
            self._send(400, b"expected multipart", "text/plain")
            return
        boundary = content_type.split("boundary=", 1)[1].encode()
        name = "uploaded.png"
        image = b""
        parts = body.split(b"--" + boundary)
        for part in parts:
            if b"filename=" in part:
                header, _, payload = part.partition(b"\r\n\r\n")
                for line in header.split(b"\r\n"):
                    if b'name="image"' in line:
                        chunk = line.split(b'filename="', 1)[-1]
                        name = chunk.rsplit(b'"', 1)[0].decode()
                image = payload.rstrip(b"\r\n")
        with STATE["lock"]:
            STATE["uploads"][name] = image
        self._send(200, json.dumps({"name": name, "subfolder": "", "type": "input"}))

    def _handle_ws(self):
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        prompt_id = "prompt-1"
        events = [
            {"type": "execution_start", "data": {"prompt_id": prompt_id}},
            {
                "type": "executing",
                "data": {"node": "5", "node_type": "KSampler", "prompt_id": prompt_id},
            },
            {
                "type": "progress",
                "data": {"value": 5, "max": 20, "prompt_id": prompt_id},
            },
            {
                "type": "progress",
                "data": {"value": 20, "max": 20, "prompt_id": prompt_id},
            },
            {"type": "executed", "data": {"node": "5", "prompt_id": prompt_id}},
            {"type": "executing", "data": {"node": None, "prompt_id": prompt_id}},
        ]
        try:
            for event in events:
                self.wfile.write(ws_frame(json.dumps(event).encode()))
            self.wfile.flush()
        except OSError:
            pass
        self.close_connection = True


def serve(port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8188
    print(f"mock ComfyUI on http://127.0.0.1:{port}")
    try:
        serve(port).serve_forever()
    except KeyboardInterrupt:
        pass
