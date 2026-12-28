#!/usr/bin/python3 -B
"""On-demand, user-initiated Windows clipboard transfers over a pinned SSH connection."""

import argparse
import base64
import fcntl
import gzip
import io
import json
import os
import re
import shutil
import stat
import subprocess as sp
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from PIL import Image

import incoming
import outbound
from incoming import byte_size

APP = Path(__file__).resolve().parent
SESSION = APP / "session"
STATE = Path.home() / ".config/clipwin"
INBOX = Path.home() / "Downloads/来自Windows"
TEXT, IMAGE, FILES = "text/plain;charset=utf-8", "image/png", "text/uri-list"
LIMIT = 2 * 1024**3
ERRORS = {
    "CW_DENIED": "Windows 已拒绝此操作，请检查双方工具版本。",
    "CW_NAME": "Windows 文件名或路径无效，请改名后重试。",
    "CW_HOST": "目标电脑名与配置不符，已停止。",
    "CW_SCHEDULER": "Windows 无法创建当前用户的临时任务。",
    "CW_DESKTOP": "请在 Windows 登录与 SSH 相同用户的桌面后重试。",
    "CW_CLIPBOARD": "Windows 剪贴板正忙或图片读取失败，请重新复制。",
    "CW_EMPTY": "Windows 剪贴板为空或格式不支持，请复制文字、图片或本地文件。",
    "CW_FILES": "文件无法读取，请确认文件已下载到本机、没有被占用且磁盘有空间。",
    "CW_LINK": "请选择 Windows 本机普通文件或文件夹，避开链接、仅在线文件和网络盘。",
    "CW_DUPLICATE": "选中了同名项目，请分开复制。",
    "CW_LIMIT": "超出限制，请分批复制（文件最多 2 GiB、10000 项）。",
    "CW_TIMEOUT": "Windows 打包超时，请分批复制。",
    "CW_STREAM": "数据传输或完整性检查失败，请重新尝试。",
    "CW_WORKER": "Windows 桌面任务执行失败。",
    "CW_CLEANUP": "Windows 临时任务未能正常清理，请检查后再试。",
}


class Failure(Exception):
    pass


def notify(title, body, *, sending=False):
    try:
        sp.run(
            [
                "/usr/bin/notify-send",
                "-a",
                "towin" if sending else "Windows F11",
                "-i",
                "edit-paste",
                "-t",
                "4500",
                title,
                body,
            ],
            timeout=3,
            check=False,
            stdout=sp.DEVNULL,
            stderr=sp.DEVNULL,
        )
    except (OSError, sp.TimeoutExpired):
        pass


class Progress:
    """Show transport progress separately from a validated Windows reply."""

    def __init__(self, size, stream):
        self.size = size
        self.stream = stream
        self.tty = stream.isatty()
        self.started = time.monotonic()
        self.last = 0
        self.phase = None
        self.waiting = None

    def update(self, sent):
        now = time.monotonic()
        done = sent >= self.size
        if done and self.waiting is None:
            self.waiting = now
        phase = "wait" if done else "send"
        if phase == self.phase and now - self.last < (0.3 if self.tty else 5):
            return
        self.phase, self.last = phase, now
        if done:
            line = (
                f"[{'█' * 16}] 已接收 {byte_size(self.size)}，"
                f"等待 Windows 确认… {now - self.waiting:.0f}s"
            )
        else:
            fraction = sent / self.size
            blocks = int(16 * fraction)
            bar = "█" * blocks + "░" * (16 - blocks)
            rate = sent / max(0.1, now - self.started)
            line = (
                f"Windows 接收 [{bar}] {int(100 * fraction):3d}% "
                f"{byte_size(sent)} / {byte_size(self.size)} · {byte_size(rate)}/s"
            )
        if self.tty:
            print("\r\033[K" + line, end="", file=self.stream, flush=True)
        else:
            print(line, file=self.stream, flush=True)

    def finish(self):
        if self.tty:
            print("\r\033[K", end="", file=self.stream, flush=True)


def connected():
    return (
        sp.run(
            [SESSION, "--status"],
            check=False,
            stdout=sp.DEVNULL,
            stderr=sp.DEVNULL,
            timeout=5,
        ).returncode
        == 0
    )


def ensure_login(hotkey):
    if connected():
        return
    if (STATE / "auto").is_file():
        if sp.run([SESSION, "--connect"], check=False, timeout=12).returncode:
            raise Failure(
                "暂时连不上 Windows 的 SSH 服务，正在自动重连。恢复后请重新按 F11 或运行原命令。"
            )
        return
    if hotkey:
        # Password stays in the native SSH terminal. Never send it to the Python helper.
        sp.run(
            [
                "/usr/bin/gnome-terminal",
                "--wait",
                "--title=F11 · 连接 Windows",
                "--",
                str(SESSION),
                "--connect",
            ],
            timeout=180,
            check=False,
        )
    elif sys.stdin.isatty():
        sp.run([SESSION, "--connect"], check=False)
    if not connected():
        raise Failure("SSH 尚未连接，请在本机终端运行 ~/.local/bin/fromwin --connect。")


def received_bytes(tail, size):
    """Ignore unrelated diagnostics, partial lines, and impossible counts."""
    return max(
        (
            int(n)
            for n in re.findall(rb"(?m)^CW_RX ([0-9]{1,10})\r?\n", tail)
            if int(n) <= size
        ),
        default=0,
    )


def upload(command, request, target, timeout, size):
    progress = Progress(size, sys.stderr)
    progress.update(0)
    # Keep stderr draining even if SSH emits a lot of diagnostics. Only the
    # final bounded diagnostics are checked against the known error codes.
    with (
        tempfile.TemporaryFile(dir=STATE) as errors,
        sp.Popen(command, stdin=request, stdout=target, stderr=errors) as process,
    ):
        try:
            last_pos, received, last_move = 0, 0, time.monotonic()
            reply_timeout = min(330, 60 + size // 1048576)
            while process.poll() is None:
                try:
                    process.wait(timeout=0.35)
                except sp.TimeoutExpired:
                    pass
                pos = os.lseek(request.fileno(), 0, os.SEEK_CUR)
                tail = os.pread(errors.fileno(), 8192, max(0, errors.tell() - 8192))
                current = max(received, received_bytes(tail, size))
                progress.update(current)
                now = time.monotonic()
                if pos != last_pos or current != received:
                    last_pos, received, last_move = pos, current, now
                if process.returncode is not None:
                    break
                idle_timeout = reply_timeout if received == size else 60
                if now - last_move > idle_timeout or now - progress.started > timeout:
                    if received == size:
                        raise Failure(
                            "未收到 Windows 确认，请先检查接收目录，避免重复发送。"
                        )
                    raise Failure(
                        f"传输超时或长时间无进展，Windows 已报告接收 "
                        f"{byte_size(received)} / {byte_size(size)}。请检查连接和接收端版本。"
                    )
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            progress.finish()
        tail = os.pread(errors.fileno(), 8192, max(0, errors.tell() - 8192))
        return sp.CompletedProcess(command, process.returncode, stderr=tail)


def download(command, request, target, progress):
    progress.last_move = time.monotonic()
    # SSH writes directly to disk. Observe the file without moving its offset
    # or keeping copies of potentially large files in Python memory.
    with (
        tempfile.TemporaryFile(dir=STATE) as errors,
        sp.Popen(command, stdin=request, stdout=target, stderr=errors) as process,
    ):
        try:
            while True:
                try:
                    process.wait(timeout=0.2)
                except sp.TimeoutExpired:
                    pass
                count = os.fstat(target.fileno()).st_size
                if count > LIMIT + 32 * 1024**2:
                    raise Failure(ERRORS["CW_LIMIT"])
                if process.returncode is not None:
                    if not process.returncode and count:
                        progress.update(target.fileno(), count)
                    break
                progress.update(target.fileno(), count)
                failure = progress.timeout()
                if failure:
                    raise Failure(failure)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        tail = os.pread(errors.fileno(), 8192, max(0, errors.tell() - 8192))
        return sp.CompletedProcess(command, process.returncode, stderr=tail)


def transfer(action, target, request, payload=None, exact=False, *, progress=None):
    sending = action in {"write", "testwrite"}
    if not sending and action not in {
        "read",
        "probe",
        "sampletext",
        "sampleimage",
        "samplefiles",
    }:
        raise Failure("未知操作。")
    computer = (STATE / "target").read_text().splitlines()[2]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", computer):
        raise Failure("Windows 计算机名格式不正确。")
    if (STATE / "auto").is_file():
        # The restricted key can only request one of the fixed operations.
        size, digest = (
            outbound.package(request, *payload, exact) if sending else (0, "-")
        )
        request.seek(0)
        cmd = f"clipwin-v1 {action} {size} {digest}"
    else:
        # Only static program text becomes code. Data follows it as a separate ZIP stream.
        worker = (APP / ("send.ps1" if sending else "receive.ps1")).read_text()
        source = gzip.compress(
            (APP / "desktop.ps1").read_text().replace("# WORKER", worker).encode(),
            mtime=0,
        )
        request.write(source)
        size, digest = (
            outbound.package(request, *payload, exact) if sending else (0, "")
        )
        request.seek(0)
        # Windows OpenSSH may keep stdin open. Both parts use exact byte counts.
        bootstrap = (
            "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; "
            f"$b=[byte[]]::new({len(source)});"
            "$p=Open-ClipWinInput;$n=0;"
            "while($n -lt $b.Length){$r=$p.Read($b,$n,($b.Length-$n));"
            "if($r -le 0){exit 2};$n+=$r};"
            "$gz=[IO.Compression.GZipStream]::new([IO.MemoryStream]::new($b),"
            "[IO.Compression.CompressionMode]::Decompress);"
            "$s=[IO.StreamReader]::new($gz).ReadToEnd(); "
            f"& ([ScriptBlock]::Create($s)) '{action}' '{computer}' $p {size} '{digest}'"
        )
        cmd = (
            "powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand "
            + base64.b64encode(
                ((APP / "stdin.ps1").read_text() + "\n" + bootstrap).encode("utf-16le")
            ).decode("ascii")
        )
    command = [SESSION, "--run", cmd]
    if sending:
        p = upload(command, request, target, 900 if action == "write" else 90, size)
    elif progress is not None:
        p = download(command, request, target, progress)
    else:
        p = sp.run(
            command,
            check=False,
            stdin=request,
            stdout=target,
            stderr=sp.PIPE,
            timeout=90,
        )
    for code in re.findall(rb"CW_[A-Z_]+", p.stderr):
        if code.decode() in ERRORS:
            raise Failure(ERRORS[code.decode()])
    if p.returncode in (77, 255):
        raise Failure("SSH 已中断，请检查两台电脑的网络，稍后重试。")
    if p.returncode:
        raise Failure(
            "Windows 任务执行失败，请在终端运行 ~/.local/bin/fromwin --check。"
        )
    if not 0 < target.tell() <= LIMIT + 32 * 1024**2:
        raise Failure("传输为空或数据过大，请核对结果。")
    target.seek(0)


def receive(action, target, progress=None):
    with tempfile.TemporaryFile(dir=STATE) as request:
        transfer(action, target, request, progress=progress)


def send(kind, data, exact=False, test=False):
    count = len(data) if kind == "files" else 1
    label = {"files": f"{count} 项文件或文件夹", "image": "图片", "text": "文字"}[kind]
    print(f"正在打包 {label}…", file=sys.stderr, flush=True)
    started = time.monotonic()
    with (
        tempfile.TemporaryFile(dir=STATE) as request,
        tempfile.TemporaryFile(dir=STATE) as ack,
    ):
        transfer("testwrite" if test else "write", ack, request, (kind, data), exact)
        try:
            reply = json.loads(ack.read(65536))
        except (ValueError, UnicodeError) as exc:
            raise Failure("Windows 回执格式异常，未能确认是否已保存。") from exc
    if (
        not isinstance(reply, dict)
        or reply.get("published") is not (not test)
        or reply.get("kind") != kind
        or reply.get("count") != count
        or (
            kind == "files"
            and (
                not isinstance(reply.get("directory"), str)
                or not reply["directory"].strip()
            )
        )
    ):
        raise Failure("Windows 返回的结果与请求不符，请检查剪贴板。")
    elapsed = time.monotonic() - started
    if test:
        print(f"Ubuntu → Windows · {kind} 样本通过", flush=True)
        return
    if kind == "files":
        message = f"已发送 {count} 项，可在 Windows 文件资源管理器按 Ctrl+V。"
    else:
        message = f"{label}已写入 Windows 剪贴板，可按 Ctrl+V。"
    print(f"{message}（耗时 {elapsed:.1f} 秒）", flush=True)
    if kind == "files":
        print("文件保存在", reply["directory"], flush=True)
    notify("已发送到 Windows", message, sending=True)


def unpack_files(z, folder, progress=None):
    items = z.infolist()
    total = sum(entry.file_size for entry in items)
    if not 0 < len(items) <= 10000 or total > LIMIT:
        raise Failure(ERRORS["CW_LIMIT"])
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink() or not folder.is_dir():
        raise Failure("请检查接收目录。")
    if shutil.disk_usage(folder).free < total + 1024 * 1024:
        raise Failure("接收磁盘空间不足。")
    prefix = ".part-" + datetime.now().strftime("%Y%m%d-%H%M%S-")
    stage = Path(tempfile.mkdtemp(prefix=prefix, dir=folder))
    roots = {}
    seen = set()
    done = 0
    next_update = 0
    try:
        for info in items:
            path = info.filename
            parts = path.removesuffix("/").split("/")
            mode = stat.S_IFMT(info.external_attr >> 16)
            if (
                len(parts) < 2
                or parts[0] != "files"
                or path != info.orig_filename
                or any(p in {"", ".", ".."} or "\\" in p or ":" in p for p in parts)
                or mode not in (0, stat.S_IFDIR, stat.S_IFREG)
                or info.flag_bits & 1
                or tuple(parts) in seen
                or (info.is_dir() and info.file_size)
            ):
                raise Failure("收到不受支持的文件名或文件类型，已停止。")
            roots[parts[1]] = None
            seen.add(tuple(parts))
            dest = stage.joinpath(*parts[1:])
            if info.is_dir():
                dest.mkdir(mode=0o700, parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with z.open(info) as src, dest.open("xb") as out:
                    while block := src.read(1024 * 1024):
                        out.write(block)
                        done += len(block)
                        if progress and time.monotonic() >= next_update:
                            progress.unpack(done, total)
                            next_update = time.monotonic() + 0.2
                if dest.stat().st_size != info.file_size:
                    raise Failure("收到的文件不完整，已停止。")
        final = stage.with_name(stage.name.removeprefix(".part-"))
        if os.path.lexists(final):
            raise Failure("接收目录重名，请重试。")
        stage.rename(final)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    uris = "".join((final / n).as_uri() + "\r\n" for n in roots).encode("ascii")
    return FILES, uris, final


def unpack(data, folder, progress=None):
    # On .NET Framework the ZIP UTF-8 flag can be missing even with UTF-8 names.
    with ZipFile(data, metadata_encoding="utf-8") as z:
        entries = z.infolist()
        if len(entries) == 1:
            a = entries[0]
            if a.filename == "text.utf8" and 0 < a.file_size <= 32 * 1024**2:
                txt = z.read(a).decode("utf-8")
                if "\0" in txt:
                    raise Failure("文字包含空字符，请复制纯文本。")
                return TEXT, txt.replace("\r\n", "\n").encode("utf-8"), None
            if a.filename == "image.png" and 0 < a.file_size <= 128 * 1024**2:
                png = z.read(a)
                with Image.open(io.BytesIO(png), formats=["PNG"]) as im:
                    if im.width * im.height > 64000000:
                        raise Failure("图片过大。")
                    im.verify()
                return IMAGE, png, None
        return unpack_files(z, folder, progress)


def publish(mime, data):
    if not os.environ.get("WAYLAND_DISPLAY"):
        raise Failure("请在 Ubuntu Wayland 桌面会话中按 F11。")
    sp.run(
        ["/usr/bin/wl-copy", "--type", mime],
        input=data,
        check=True,
        timeout=15,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
    )


def probe():
    with tempfile.TemporaryFile(dir=STATE) as temp:
        receive("probe", temp)
        with ZipFile(temp) as archive:
            status = archive.read("probe").decode("ascii")
            if not re.fullmatch(r"desktop=[1-9][0-9]*", status):
                raise Failure(ERRORS["CW_DESKTOP"])
            print("Windows · SSH 和桌面会话就绪 · " + status, flush=True)


def self_test(sending):
    # Fixtures do not access either user's actual clipboard.
    probe()
    with tempfile.TemporaryDirectory(dir=STATE) as temp_dir:
        if sending:
            for kind, value in outbound.samples(Path(temp_dir)):
                send(kind, value, test=True)
                if kind == "files":
                    # The old tiny fixture never filled the Windows input buffer.
                    # Keep the two top-level items expected by testwrite.
                    print("测试 2.17 MiB 文件与中文子目录…", flush=True)
                    (value[0] / "large.bin").write_bytes(os.urandom(2271300))
                    send(kind, value, test=True)
            return
        for action in ("sampletext", "sampleimage", "samplefiles"):
            with (
                tempfile.TemporaryFile(dir=STATE) as temp,
                incoming.Progress(
                    Path(temp_dir) / "sample.progress", False
                ) as progress,
            ):
                receive(action, temp, progress)
                mime, data, dest = unpack(temp, Path(temp_dir), progress)
            if action == "sampletext":
                ok = mime == TEXT and data == "F11 中文\nOK".encode()
            elif action == "sampleimage":
                with Image.open(io.BytesIO(data)) as im:
                    ok = (
                        mime == IMAGE
                        and im.size == (2, 1)
                        and list(im.convert("RGB").getdata())
                        == [(255, 0, 0), (0, 0, 255)]
                    )
            else:
                ok = (
                    mime == FILES
                    and (dest / "test.txt").read_bytes() == b"hello"
                    and (dest / "F11 中文/empty").is_dir()
                    and (dest / "F11 中文/a #.bin").read_bytes()
                    == bytes([0, 255, 13, 10])
                    and len(data.splitlines()) == 2
                    and b"%23" not in data
                    and b"F11%20%E4%B8%AD%E6%96%87" in data
                )
            if not ok:
                raise Failure(f"{action} 样本校验失败。")
            print(f"{action} 校验通过", flush=True)


def pull(hotkey, progress):
    with tempfile.TemporaryFile(dir=STATE) as temp:
        receive("read", temp, progress)
        progress.show(
            "verify", "正在校验接收内容", f"已接收 {byte_size(progress.count)}"
        )
        mime, data, dest = unpack(temp, INBOX, progress)
    progress.show("publish", "正在写入 Ubuntu 剪贴板", "请稍候…")
    try:
        publish(mime, data)
    except (OSError, sp.SubprocessError, Failure):
        if dest:
            raise Failure(f"文件已保存到 {dest}，剪贴板写入失败。") from None
        raise Failure("无法写入剪贴板，请确认当前使用 Ubuntu Wayland 桌面。") from None
    if dest:
        message = (
            f"已取回 {len(data.splitlines())} 项，传输 {byte_size(progress.count)}，"
            f"共用时 {incoming.duration(time.monotonic() - progress.started)}。可在文件管理器按 Ctrl+V。"
        )
        print(dest)
    else:
        message = ("文字" if mime == TEXT else "图片") + "已就绪，按 Ctrl+V 粘贴。"
    print(message)
    if hotkey:
        notify("已从 Windows 取回", message)


def main():
    sending = Path(sys.argv[0]).name == "towin"
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description=(
            "发送文字、图片或文件到 Windows。"
            if sending
            else "从 Windows 取回文字、图片或文件。"
        )
        + "之后手动按 Ctrl+V 粘贴。",
    )
    modes = parser.add_mutually_exclusive_group()
    for key, help_text in (
        ("connect", "登录 Windows SSH"),
        ("disconnect", "关闭此连接"),
        ("status", "查看连接状态"),
        ("check", "检查登录和桌面，不读取剪贴板"),
        ("self-test", "使用临时样本测试三种传输，不读写剪贴板"),
    ):
        modes.add_argument("--" + key, action="store_true", help=help_text)
    if sending:
        modes.add_argument(
            "--stdin", action="store_true", help="从标准输入发送 UTF-8 文本"
        )
        parser.add_argument("--exact", action="store_true", help="保留文本末尾换行")
        parser.set_defaults(notify=False)
    else:
        modes.add_argument("--notify", action="store_true", help="快捷键模式")
        modes.add_argument(
            "--progress", action="store_true", help="查看当前 F11 接收进度，不发起传输"
        )
    args = parser.parse_args()
    progress_path = STATE / "incoming.progress"
    if not sending and args.progress:
        print(incoming.status(progress_path))
        return 0
    if args.disconnect or args.status or args.connect:
        return sp.call(
            [
                SESSION,
                "--disconnect"
                if args.disconnect
                else "--status"
                if args.status
                else "--connect",
            ]
        )
    real_send = sending and not (args.check or args.self_test)
    try:
        with (STATE / "pull.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Failure("上一次 Windows 传输仍在进行中，请稍候。") from None
            if real_send:
                print("正在检查 Windows 连接…", file=sys.stderr, flush=True)
            if not (sending or args.check or args.self_test):
                with incoming.Progress(progress_path, args.notify) as progress:
                    progress.show("login", "正在连接 Windows", "检查 SSH 连接…")
                    if args.notify:
                        notify(
                            "正在从 Windows 取回",
                            "大文件会显示进度窗口。也可运行 fromwin --progress 查看。",
                        )
                    ensure_login(args.notify)
                    pull(args.notify, progress)
                return 0
            ensure_login(False)
            if args.check:
                probe()
            elif args.self_test:
                self_test(sending)
            elif sending:
                print(
                    "正在读取标准输入…" if args.stdin else "正在读取剪贴板…",
                    file=sys.stderr,
                    flush=True,
                )
                kind, data = (
                    ("text", sys.stdin.buffer.read(outbound.TEXT_LIMIT + 1))
                    if args.stdin
                    else outbound.clipboard()
                )
                if args.stdin and len(data) > outbound.TEXT_LIMIT:
                    raise Failure("标准输入超过 32 MiB。")
                send(kind, data, args.exact)
        return 0
    except KeyboardInterrupt:
        print("\n操作已取消。若数据已发出，请先核对接收结果。", file=sys.stderr)
        return 130
    except Failure as e:
        message = str(e)
    except sp.TimeoutExpired:
        message = "连接或传输超时，请确认网络、登录状态并分批传输。"
    except (
        BadZipFile,
        UnicodeError,
        KeyError,
        Image.DecompressionBombError,
    ):
        message = "数据不完整或格式异常，请重新复制。"
    except ValueError as exc:
        message = str(exc) if sending else "接收内容格式异常。"
    except (OSError, sp.SubprocessError) as exc:
        message = f"传输出错（{type(exc).__name__}），请检查磁盘或在终端运行 fromwin --check。"
    if args.notify:
        notify("Windows F11 提示", message)
    if real_send:
        notify(
            "towin 未确认成功",
            message
            if isinstance(message, str) and message in ERRORS.values()
            else "请查看终端中的具体原因。",
            sending=True,
        )
    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
