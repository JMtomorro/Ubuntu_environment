"""F11 status display. Only sizes and timings are shown, never clipboard contents."""

import fcntl
import os
import struct
import sys
import time
from collections import deque

# Windows gives its desktop worker 290 s to prepare a ZIP before sending it.
PREPARE_TIMEOUT = 330
IDLE_TIMEOUT = 180


def byte_size(n):
    for suffix in ("B", "KiB", "MiB", "GiB"):
        if n < 1024 or suffix == "GiB":
            return f"{n:.2f} {suffix}" if suffix != "B" else f"{int(n)} B"
        n /= 1024


def duration(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes:02d}:{seconds:02d}"


class EntryProgress:
    """Use only complete local headers for estimates. ZipFile validates the real ZIP."""

    def __init__(self):
        self.offset = 0
        self.start = self.end = 0

    def fraction(self, fd, received):
        # .NET writes compressed sizes to seekable ZIPs. Descriptors, ZIP64,
        # short headers and the central directory give no reliable estimate.
        while self.offset is not None and self.end <= received:
            if received - self.offset < 30:
                return None
            header = os.pread(fd, 30, self.offset)
            if len(header) < 30 or header[:4] != b"PK\x03\x04":
                self.offset = None
                return None
            flags = struct.unpack_from("<H", header, 6)[0]
            size, _, name_len, extra_len = struct.unpack_from("<IIHH", header, 18)
            if flags & 9 or size == 0xFFFFFFFF:
                self.offset = None
                return None
            self.start = self.offset + 30 + name_len + extra_len
            self.end = self.start + size
            self.offset = self.end
        if self.start <= received < self.end:
            return (received - self.start) / (self.end - self.start)
        return None


class Window:
    """Optional, non-modal GTK window. Closing it only hides the display."""

    def __init__(self):
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        if not Gtk.init_check()[0]:
            raise RuntimeError("GTK unavailable")
        self.gtk = Gtk
        self.widget = Gtk.Window(title="F11 · Windows → Ubuntu")
        self.widget.set_focus_on_map(False)
        self.widget.set_resizable(False)
        self.widget.set_border_width(20)
        self.widget.connect(
            "delete-event", lambda window, event: window.hide_on_delete()
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_size_request(415, -1)
        self.widget.add(box)
        self.title = Gtk.Label(xalign=0)
        self.title.get_style_context().add_class("title")
        self.bar = Gtk.ProgressBar()
        self.bar.set_pulse_step(0.06)
        self.detail = Gtk.Label(xalign=0)
        hint = Gtk.Label(
            label="关闭窗口后继续传输，收到完成通知再按 Ctrl+V。", xalign=0
        )
        hint.get_style_context().add_class("dim-label")
        for child in (self.title, self.bar, self.detail, hint):
            box.add(child)
        self.widget.show_all()

    def update(self, title, detail, fraction):
        self.title.set_text(title)
        self.detail.set_text(detail)
        if fraction is None:
            self.bar.pulse()
        else:
            self.bar.set_fraction(fraction)
        while self.gtk.events_pending():
            self.gtk.main_iteration_do(False)

    def close(self):
        self.widget.destroy()


def status(path):
    # The lock disappears even on abnormal exit. Never report a stale transfer.
    try:
        with path.open(encoding="utf-8", errors="replace") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return stream.read(1024).strip() or "正在更新接收进度…"
    except FileNotFoundError:
        pass
    return "当前没有正在接收的 F11 任务。"


class Progress:
    def __init__(self, path, hotkey):
        self.path = path
        self.hotkey = hotkey
        self.window = None
        self.show_window = hotkey
        self.samples = deque()
        self.entry = EntryProgress()
        self.started = self.last_move = time.monotonic()
        self.last_print = self.last_save = float("-inf")
        self.count = 0
        self.phase = None
        self.state = None

    def __enter__(self):
        # The caller already holds the transfer lock.
        try:
            self.state = self.path.open("w", encoding="utf-8")
            fcntl.flock(self.state, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            if self.state:
                self.state.close()
            self.state = None
        return self

    def __exit__(self, *exc):
        if self.state:
            self.state.close()
            self.path.unlink(missing_ok=True)
        if self.window:
            self.window.close()
        if not self.hotkey and sys.stderr.isatty():
            print(file=sys.stderr)

    def show(self, phase, title, detail, fraction=None):
        now = time.monotonic()
        changed = phase != self.phase
        self.phase = phase
        line = f"{title}  ·  {detail}"
        if self.state and (changed or now - self.last_save >= 1):
            try:
                self.state.seek(0)
                self.state.write(line)
                self.state.truncate()
                self.state.flush()
                self.last_save = now
            except OSError:
                self.state.close()
                self.state = None
        if not self.hotkey:
            tty = sys.stderr.isatty()
            if changed or now - self.last_print >= (0.5 if tty else 5):
                print(
                    ("\r\033[K" if tty else "") + line,
                    file=sys.stderr,
                    end="" if tty else "\n",
                    flush=True,
                )
                self.last_print = now
        elif self.show_window and (
            (phase == "prepare" and now - self.started >= 4)
            or (phase == "receive" and fraction is not None and self.count >= 1024**2)
            or (phase in {"receive", "unpack"} and now - self.started >= 4)
        ):
            self.show_window = False
            try:
                self.window = Window()
            except (ImportError, RuntimeError, ValueError, OSError):
                pass
        if self.window:
            self.window.update(title, detail, fraction)

    def update(self, fd, count):
        now = time.monotonic()
        elapsed = duration(now - self.started)
        if not count:
            self.show(
                "prepare", "等待 Windows 读取并打包", f"已用时 {elapsed} · 尚未收到数据"
            )
            return
        if count > self.count:
            self.count, self.last_move = count, now
        self.samples.append((now, count))
        while len(self.samples) > 1 and self.samples[1][0] <= now - 5:
            self.samples.popleft()
        first, base = self.samples[0]
        rate = (count - base) / max(0.01, now - first)
        fraction = self.entry.fraction(fd, count)
        title = (
            "正在接收" if fraction is None else f"当前文件已接收 {int(100 * fraction)}%"
        )
        if now - self.last_move >= 5:
            title = f"等待数据 · 已停顿 {int(now - self.last_move)} 秒"
        speed = byte_size(rate) + "/s" if len(self.samples) >= 2 else "测速中"
        self.show(
            "receive",
            title,
            f"累计 {byte_size(count)} · {speed} · 已用时 {elapsed}",
            fraction,
        )

    def timeout(self):
        idle = time.monotonic() - self.last_move
        if not self.count and idle >= PREPARE_TIMEOUT:
            return f"等待 Windows 数据超过 {PREPARE_TIMEOUT} 秒，请检查连接或分批复制。"
        if self.count and idle >= IDLE_TIMEOUT:
            return f"已接收 {byte_size(self.count)}，连续 {IDLE_TIMEOUT} 秒未收到新数据。请检查连接后重新按 F11。"
        return None

    def unpack(self, done, total):
        fraction = done / total if total else None
        self.show(
            "unpack",
            "正在校验并解压文件",
            f"{byte_size(done)} / {byte_size(total)}",
            fraction,
        )
