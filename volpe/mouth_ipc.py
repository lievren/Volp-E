"""Latest-state Unix stream IPC: no TCP listener, queue, audio or servo commands.

Producer calls are lock-only. One optional publisher coalesces updates, sends a
heartbeat, and restores the current snapshot after renderer restart. On Windows,
use MouthEngine directly; the production IPC deliberately requires AF_UNIX.
"""
import errno
import json
import logging
import math
import os
import socket
import select
import stat
import threading
import time
from collections import deque
from pathlib import Path

from .mouth import BASE_STATES, EMOTIONS, STATES, MouthControl, unit

LOGGER = logging.getLogger(__name__)
MAX_PACKET = 1024


def socket_path(settings):
    if settings.socket_path:
        return Path(settings.socket_path)
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        if not hasattr(os, "getuid"):
            raise RuntimeError("Unix IPC requires Linux; use the standalone desktop demo")
        runtime = "/run/user/" + str(os.getuid())
    return Path(runtime) / "volpe-mouth" / "control.sock"


def validate_snapshot(data, now, watchdog):
    keys = {"version", "seq", "sent_at", "state", "state_since", "emotion", "emotion_until",
            "emotion_since", "level", "level_at", "brightness"}
    if not isinstance(data, dict) or set(data) != keys or type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("invalid mouth protocol")
    if type(data["seq"]) is not int or not 0 <= data["seq"] <= 2 ** 63 - 1:
        raise ValueError("invalid sequence")
    if data["state"] not in BASE_STATES or (data["emotion"] is not None and data["emotion"] not in EMOTIONS):
        raise ValueError("invalid mouth state")
    for name in ("sent_at", "state_since", "emotion_until", "emotion_since", "level_at"):
        value = data[name]
        if name == "level_at" and value is None:
            continue
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError("invalid mouth timestamp")
    if not -.1 <= now - data["sent_at"] <= watchdog:
        raise ValueError("stale mouth snapshot")
    if (data["state_since"] > now + .1 or data["emotion_since"] > now + .1
            or data["emotion_until"] > now + 10.1
            or (data["level_at"] is not None and data["level_at"] > now + .1)):
        raise ValueError("future mouth timestamp")
    unit(data["level"])
    unit(data["brightness"])
    return data


def _connect(path, timeout):
    if not hasattr(socket, "AF_UNIX"):
        raise OSError("Unix IPC unavailable")
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(timeout)
    try:
        connection.connect(str(path))
        return connection
    except Exception:
        connection.close()
        raise


class MouthClient(MouthControl):
    def __init__(self, settings=None, *, clock=time.monotonic, connector=_connect, state_provider=None):
        super().__init__(settings, clock=clock)
        self._connector, self._state_provider = connector, state_provider
        self._stop = threading.Event()
        self._thread = None
        self._connected = False
        self.feedback_observer=None
        self._feedback = None
        self._reply_buffer = bytearray()
        self._render_history = deque(maxlen=32)

    def status(self):
        """Publisher and actual rendered state; never contains text or PCM."""
        with self._lock:
            feedback = dict(self._feedback) if self._feedback else None
            history = list(self._render_history)
        age = self.clock() - feedback['at'] if feedback else None
        return {'connected': self.connected, 'requested': self.snapshot(),
                'renderer': feedback, 'renderer_fresh': self.connected and age is not None and 0 <= age < 2,
                'recent_rendered_states': history}

    def _read_feedback(self, connection):
        if not select.select([connection], [], [], 0)[0]:
            return
        chunk = connection.recv(MAX_PACKET)
        if not chunk:
            raise OSError('mouth renderer disconnected')
        self._reply_buffer.extend(chunk)
        while b'\n' in self._reply_buffer:
            line, _, rest = self._reply_buffer.partition(b'\n')
            self._reply_buffer = bytearray(rest)
            data = json.loads(line)
            if (not isinstance(data, dict) or data.get('type') != 'rendered'
                    or data.get('state') not in STATES or type(data.get('seq')) is not int
                    or type(data.get('at')) not in (int, float)
                    or not math.isfinite(data['at']) or not -.1 <= self.clock() - data['at'] <= 2):
                raise ValueError('invalid renderer feedback')
            unit(data['opening'])
            with self._lock:
                self._feedback = data
                if not self._render_history or self._render_history[-1]['state'] != data['state']:
                    self._render_history.append({'state': data['state'], 'at': data['at']})
            if self.feedback_observer is not None:self.feedback_observer(data)
        if len(self._reply_buffer) > MAX_PACKET:
            raise ValueError('oversized renderer feedback')

    def start(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            if self._stop.is_set():
                raise RuntimeError("mouth client is closed")
            self._thread = threading.Thread(target=self._run, name="volpe-mouth-publisher", daemon=True)
            self._thread.start()

    @property
    def connected(self):
        return self._connected

    def _run(self):
        connection = None
        sent_seq, sent_at, retry_at = -1, float("-inf"), 0.0
        failed = False
        while not self._stop.is_set():
            try:
                if self._state_provider is not None:
                    self.set_state(self._state_provider())
                now = self.clock()
                if connection is None and now >= retry_at:
                    connection = self._connector(socket_path(self.settings), .1)
                    self._connected, sent_seq = True, -1
                    self._reply_buffer.clear()
                    with self._lock:
                        self._feedback = None
                    LOGGER.info("mouth_link_connected")
                    failed = False
                data = self.snapshot()
                if connection is not None and (data["seq"] != sent_seq or now - sent_at >= self.settings.heartbeat_seconds):
                    packet = json.dumps(data, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"
                    if len(packet) > MAX_PACKET:
                        raise ValueError("mouth snapshot too large")
                    connection.sendall(packet)
                    sent_seq, sent_at = data["seq"], now
                if connection is not None:
                    self._read_feedback(connection)
            except Exception as exc:
                if connection is not None:
                    connection.close()
                connection, self._connected = None, False
                retry_at = self.clock() + self.settings.reconnect_seconds
                if not failed:
                    LOGGER.warning("mouth_link_unavailable reason=%s", type(exc).__name__)
                    failed = True
            self._stop.wait(1 / min(30, self.settings.fps))
        if connection is not None:
            connection.close()
        self._connected = False

    def close(self):
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(1)
            if thread.is_alive():
                raise RuntimeError("mouth publisher is still stopping")


class MouthServer:
    def __init__(self, engine, *, listener=None, clock=time.monotonic):
        self.engine, self.clock = engine, clock
        self._connection, self._buffer, self._seq = None, bytearray(), -1
        self._last_seen = None
        self._path = None
        self._owned_inode = None
        self._next_feedback = 0
        self._pending_feedback = b''
        self._last_feedback_state = None
        if listener is None:
            if not hasattr(socket, "AF_UNIX"):
                raise RuntimeError("Unix IPC unavailable; use --demo on this platform")
            path = socket_path(engine.settings)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = path.parent.stat()
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise PermissionError("mouth runtime directory must be private and owned by this user")
            if path.exists() or path.is_symlink():
                if not stat.S_ISSOCK(path.lstat().st_mode):
                    raise FileExistsError("refusing to replace a non-socket path")
                try:
                    old = _connect(path, .1)
                except OSError as exc:
                    if exc.errno not in (errno.ECONNREFUSED, errno.ENOENT):
                        raise
                    path.unlink(missing_ok=True)
                else:
                    old.close()
                    raise RuntimeError("another mouth renderer owns this socket")
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                listener.bind(str(path))
                os.chmod(path, 0o600)
                listener.listen(1)
                self._path, self._owned_inode = path, path.stat().st_ino
            except Exception:
                listener.close()
                raise
        self._listener = listener
        listener.setblocking(False)

    def _disconnect(self):
        if self._connection is not None:
            self._connection.close()
        self._connection, self._buffer, self._seq = None, bytearray(), -1
        self._last_seen = None
        self._pending_feedback = b''
        self.engine.reset()

    def report_frame(self):
        """Nonblocking feedback after drawing: 5 Hz plus actual state transitions.

        Older publishers can ignore these replies. A slow reader never creates
        an unbounded output queue or blocks the HDMI render loop.
        """
        now = self.clock()
        if self._connection is None:
            return
        if not self._pending_feedback and (now >= self._next_feedback
                                          or self.engine.effective_state != self._last_feedback_state):
            data = {'type': 'rendered', 'seq': self._seq, 'at': now,
                    'state': self.engine.effective_state, 'opening': self.engine.opening}
            self._pending_feedback = json.dumps(data, separators=(',', ':')).encode('ascii') + b'\n'
            self._next_feedback = now + .2
            self._last_feedback_state = self.engine.effective_state
        if self._pending_feedback:
            try:
                count = self._connection.send(self._pending_feedback)
                self._pending_feedback = self._pending_feedback[count:]
            except BlockingIOError:
                pass
            except OSError:
                self._disconnect()

    def poll(self):
        """Nonblocking, bounded work per graphical frame, at most 16 small packets."""
        now = self.clock()
        if self._connection is None:
            try:
                self._connection, _ = self._listener.accept()
                self._connection.setblocking(False)
                self._last_seen = now
            except BlockingIOError:
                return
        try:
            for _ in range(16):
                try:
                    chunk = self._connection.recv(MAX_PACKET)
                except BlockingIOError:
                    break
                if not chunk:
                    self._disconnect()
                    return
                self._buffer.extend(chunk)
                while b"\n" in self._buffer:
                    line, _, rest = self._buffer.partition(b"\n")
                    self._buffer = bytearray(rest)
                    if len(line) > MAX_PACKET:
                        raise ValueError("mouth packet too large")
                    data = validate_snapshot(json.loads(line), now, self.engine.settings.watchdog_seconds)
                    if data["seq"] < self._seq:
                        continue
                    if data["seq"] != self._seq:
                        self.engine.apply_snapshot(data)
                    self._seq, self._last_seen = data["seq"], now
                if len(self._buffer) > MAX_PACKET:
                    raise ValueError("unterminated mouth packet")
            if self._last_seen is not None and now - self._last_seen > self.engine.settings.watchdog_seconds:
                self._disconnect()
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            LOGGER.warning("mouth_protocol_disconnected")
            self._disconnect()

    def close(self):
        self._disconnect()
        self._listener.close()
        if self._path is not None and self._path.exists() and self._path.stat().st_ino == self._owned_inode:
            self._path.unlink()
        self._path = None
