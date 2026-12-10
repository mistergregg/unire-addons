"""HTTP + WebSocket client for ComfyUI's server API."""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import wsclient


class ComfyError(Exception):
    pass


def _format_http_error(raw: str) -> str:
    """Turn a server error payload into one readable line."""
    try:
        data = json.loads(raw)
    except ValueError:
        return raw[:500]
    if not isinstance(data, dict):
        return raw[:500]
    parts = []
    error = data.get("error")
    if isinstance(error, dict):
        message = error.get("message") or error.get("type")
        if message:
            parts.append(str(message))
    node_errors = data.get("node_errors")
    if isinstance(node_errors, dict):
        for node_id, info in node_errors.items():
            for item in (info or {}).get("errors") or []:
                message = item.get("message", "")
                details = item.get("details", "")
                line = f"node {node_id}: {message}"
                if details:
                    line += f" ({details})"
                parts.append(line)
    if not parts:
        return raw[:500]
    return "; ".join(parts)[:500]


class ComfyClient:
    def __init__(self, url: str, timeout: float = 30.0):
        self.url = url.rstrip("/")
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        body=None,
        content_type: str | None = None,
        raw_body: bytes | None = None,
    ) -> bytes:
        target = self.url + path
        data = raw_body
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if content_type is not None:
            headers["Content-Type"] = content_type
        request = urllib.request.Request(
            target, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            detail = _format_http_error(error.read().decode("utf-8", "replace"))
            raise ComfyError(f"HTTP {error.code} from {target}: {detail}") from error
        except urllib.error.URLError as error:
            raise ComfyError(
                f"cannot reach ComfyUI at {self.url}: {error.reason}"
            ) from error

    def _json(self, method: str, path: str, body=None):
        raw = self._request(method, path, body=body)
        if not raw:
            return None
        return json.loads(raw.decode("utf-8"))

    def system_stats(self):
        return self._json("GET", "/system_stats")

    def queue(self):
        return self._json("GET", "/queue")

    def clear_queue(self):
        try:
            return self._json("POST", "/queue", body={"clear": True})
        except ComfyError:
            # Older servers accepted DELETE /queue instead.
            return self._json("DELETE", "/queue", body={"clear": True})

    def interrupt(self):
        return self._json("POST", "/interrupt", body={})

    def queue_prompt(self, prompt: dict, client_id: str, extra_data=None):
        body = {"prompt": prompt, "client_id": client_id}
        if extra_data is not None:
            body["extra_data"] = extra_data
        result = self._json("POST", "/prompt", body=body)
        if not isinstance(result, dict) or "prompt_id" not in result:
            raise ComfyError(f"unexpected response queueing prompt: {result!r}")
        node_errors = result.get("node_errors") or {}
        if node_errors:
            raise ComfyError(
                "workflow has invalid nodes: " + json.dumps(node_errors)[:800]
            )
        return result["prompt_id"]

    def history(self):
        return self._json("GET", "/history") or {}

    def get_history(self, prompt_id: str):
        entry = self._json("GET", "/history/" + urllib.parse.quote(prompt_id)) or {}
        if isinstance(entry, dict) and prompt_id in entry:
            # Some server versions answer /history/<id> with the entry keyed
            # by the prompt id instead of the entry itself.
            entry = entry[prompt_id]
        return entry if isinstance(entry, dict) else {}

    def delete_history(self, prompt_id: str | None = None):
        if prompt_id:
            return self._json("POST", "/history", body={"delete": [prompt_id]})
        return self._json("POST", "/history", body={"clear": True})

    def object_info(self):
        return self._json("GET", "/object_info") or {}

    def upload_image(
        self,
        path: str | Path,
        subfolder: str = "",
        img_type: str = "input",
        overwrite: bool = False,
        name: str | None = None,
    ):
        path = Path(path)
        if not path.is_file():
            raise ComfyError(f"no such file: {path}")
        name = name or path.name
        boundary = "----unirecomfy" + uuid.uuid4().hex
        fields = {
            "subfolder": (None, subfolder),
            "type": (None, img_type),
            "overwrite": (None, "true" if overwrite else "false"),
        }
        body = bytearray()
        for key, (_, value) in fields.items():
            body += f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="image"; '
            f'filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'
        ).encode()
        body += path.read_bytes()
        body += f"\r\n--{boundary}--\r\n".encode()
        content_type = f"multipart/form-data; boundary={boundary}"
        raw = self._request(
            "POST", "/upload/image", raw_body=bytes(body), content_type=content_type
        )
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            return {"name": name, "subfolder": subfolder, "type": img_type}

    def view(
        self, filename: str, subfolder: str = "", img_type: str = "output"
    ) -> bytes:
        query = urllib.parse.urlencode(
            {"filename": filename, "subfolder": subfolder, "type": img_type}
        )
        return self._request("GET", "/view?" + query)

    def ws_url(self, client_id: str) -> str:
        base = self.url
        if base.startswith("https://"):
            base = "wss://" + base[len("https://") :]
        elif base.startswith("http://"):
            base = "ws://" + base[len("http://") :]
        else:
            base = "ws://" + base
        return base + "/ws?clientId=" + urllib.parse.quote(client_id)

    def watch(
        self,
        client_id: str,
        on_event,
        timeout: float = 300.0,
        prompt_id: str | None = None,
    ) -> dict:
        """Stream execution events until the watched job finishes or timeout.

        on_event(type, data) is called for every message. Returns the last
        status seen: {"state": "done"|"error"|"timeout", ...}.
        """
        client = wsclient.WebSocketClient(
            self.ws_url(client_id), timeout=min(self.timeout, 30.0)
        )
        client.connect()
        deadline = time.monotonic() + timeout
        result = {"state": "timeout"}
        try:
            for message in wsclient.iter_messages(client, deadline=deadline):
                if not isinstance(message, dict):
                    continue
                kind = message.get("type", "")
                data = (
                    message.get("data", {})
                    if isinstance(message.get("data"), dict)
                    else {}
                )
                on_event(kind, data)
                message_prompt = data.get("prompt_id")
                if prompt_id and message_prompt and message_prompt != prompt_id:
                    continue
                if kind == "execution_error":
                    result = {"state": "error", "data": data}
                    break
                if kind == "executing" and data.get("node") is None:
                    result = {"state": "done", "data": data}
                    break
        finally:
            client.close()
        return result

    def wait_for_prompt(
        self, prompt_id: str, timeout: float = 300.0, poll: float = 1.0
    ) -> dict:
        """Poll /history until the prompt appears there with a status."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            entry = self.get_history(prompt_id)
            if entry:
                status = entry.get("status") or {}
                if status.get("completed") or status.get("status_str") in (
                    "success",
                    "error",
                ):
                    return entry
                if status.get("status_str") == "error":
                    return entry
            time.sleep(poll)
        raise ComfyError(f"timed out after {timeout}s waiting for prompt {prompt_id}")
