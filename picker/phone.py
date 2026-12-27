"""Reads the real iPhone through iphone-control's MCP server. It looks, and never taps."""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading

from .screen import Element, parse


class PhoneError(RuntimeError):
    pass


class Phone:
    def __init__(self, command: list[str] | None = None, timeout: float = 45):
        command = command or ["iphone-control", "mcp", "--local"]
        if not shutil.which(command[0]):
            raise PhoneError("iphone-control isn't installed. See “Connect your iPhone” in README.md.")
        self.timeout, self._id = timeout, 0
        self._process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", env=os.environ | {"IPHONE_CONTROL_LANG": "en"})
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._reader = threading.Thread(target=self._listen, daemon=True)
        self._reader.start()
        try:
            self._call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "phone-picker", "version": "0.1"}})
            self._write({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except PhoneError:
            self.close()
            raise

    def __enter__(self) -> "Phone":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def close(self) -> None:
        self._process.terminate()
        self._process.wait()
        self._reader.join(timeout=5)
        self._process.stdout.close()
        try:
            self._process.stdin.close()
        except OSError:
            pass

    def _listen(self) -> None:
        for line in self._process.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _write(self, message: dict) -> None:
        try:
            self._process.stdin.write(json.dumps(message) + "\n")
            self._process.stdin.flush()
        except OSError as e:
            raise PhoneError("iphone-control stopped. Run “iphone-control doctor”.") from e

    def _call(self, method: str, params: dict) -> dict:
        self._id += 1
        self._write({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params})
        while True:
            try:
                line = self._lines.get(timeout=self.timeout)
            except queue.Empty:
                raise PhoneError("iphone-control didn't answer in time. Run “iphone-control doctor”.") from None
            if line is None:
                raise PhoneError("iphone-control stopped. Run “iphone-control doctor”.")
            try:
                reply = json.loads(line)
            except json.JSONDecodeError:
                continue
            if reply.get("id") != self._id:
                continue
            if "error" in reply:
                raise PhoneError(reply["error"].get("message", "iphone-control refused the request"))
            return reply["result"]

    def look(self) -> tuple[str, list[Element]]:
        """The screen as iphone-control wrote it, and the elements read from it."""
        result = self._call("tools/call", {"name": "iphone_list_elements", "arguments": {"limit": 150}})
        text = "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
        if result.get("isError"):
            raise PhoneError(text or "iphone-control couldn't read the screen")
        return text, parse(text)
