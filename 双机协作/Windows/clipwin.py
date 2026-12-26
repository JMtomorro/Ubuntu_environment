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
from datetime import datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from PIL import Image

import outbound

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


def notify(title, body):
    try:
        sp.run(
            [
                "/usr/bin/notify-send",
                "-a",
                "Windows F11",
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
            raise Failure("Windows 暂时离线，正在自动重连。请稍后重试。")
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


def transfer(action, target, request, payload=None, exact=False):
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
            "$p=[Console]::OpenStandardInput();$n=0;"
            "while($n -lt $b.Length){$r=$p.Read($b,$n,($b.Length-$n));"
            "if($r -le 0){exit 2};$n+=$r};"
            "$gz=[IO.Compression.GZipStream]::new([IO.MemoryStream]::new($b),"
            "[IO.Compression.CompressionMode]::Decompress);"
            "$s=[IO.StreamReader]::new($gz).ReadToEnd(); "
            f"& ([ScriptBlock]::Create($s)) '{action}' '{computer}' $p {size} '{digest}'"
        )
        cmd = (
            "powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand "
            + base64.b64encode(bootstrap.encode("utf-16le")).decode("ascii")
        )
    p = sp.run(
        [SESSION, "--run", cmd],
        check=False,
        stdin=request,
        stdout=target,
        stderr=sp.PIPE,
        timeout=900 if action in ("read", "write") else 90,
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


def receive(action, target):
    with tempfile.TemporaryFile(dir=STATE) as request:
        transfer(action, target, request)


def send(kind, data, exact=False, test=False):
    with (
        tempfile.TemporaryFile(dir=STATE) as request,
        tempfile.TemporaryFile(dir=STATE) as ack,
    ):
        transfer("testwrite" if test else "write", ack, request, (kind, data), exact)
        reply = json.loads(ack.read(65536))
    count = len(data) if kind == "files" else 1
    if (
        not isinstance(reply, dict)
        or reply.get("published") is not (not test)
        or reply.get("kind") != kind
        or reply.get("count") != count
    ):
        raise Failure("Windows 返回的结果与请求不符，请检查剪贴板。")
    if test:
        print(f"Ubuntu → Windows · {kind} 样本通过", flush=True)
    elif kind == "files":
        print(f"已发送 {count} 项，可在 Windows 文件资源管理器按 Ctrl+V。")
        print("文件保存在", reply["directory"])
    else:
        print(
            ("文字" if kind == "text" else "图片")
            + "已写入 Windows 剪贴板，可按 Ctrl+V。"
        )


def unpack_files(z, folder):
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
                    shutil.copyfileobj(src, out, length=1024 * 1024)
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


def unpack(data, folder):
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
        return unpack_files(z, folder)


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
            return
        for action in ("sampletext", "sampleimage", "samplefiles"):
            with tempfile.TemporaryFile(dir=STATE) as temp:
                receive(action, temp)
                mime, data, dest = unpack(temp, Path(temp_dir))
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


def pull(hotkey):
    if hotkey:
        notify("正在从 Windows 取回", "等待完成提示后再按 Ctrl+V。")
    with tempfile.TemporaryFile(dir=STATE) as temp:
        receive("read", temp)
        mime, data, dest = unpack(temp, INBOX)
    try:
        publish(mime, data)
    except (OSError, sp.SubprocessError, Failure):
        if dest:
            raise Failure(f"文件已保存到 {dest}，剪贴板写入失败。") from None
        raise Failure("无法写入剪贴板，请确认当前使用 Ubuntu Wayland 桌面。") from None
    if dest:
        message = f"已取回 {len(data.splitlines())} 项，可在文件管理器按 Ctrl+V。"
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
    args = parser.parse_args()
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
    try:
        with (STATE / "pull.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Failure("上一次 Windows 传输仍在进行中，请稍候。") from None
            ensure_login(args.notify)
            if args.check:
                probe()
            elif args.self_test:
                self_test(sending)
            elif sending:
                kind, data = (
                    ("text", sys.stdin.buffer.read(outbound.TEXT_LIMIT + 1))
                    if args.stdin
                    else outbound.clipboard()
                )
                if args.stdin and len(data) > outbound.TEXT_LIMIT:
                    raise Failure("标准输入超过 32 MiB。")
                send(kind, data, args.exact)
            else:
                pull(args.notify)
        return 0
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
    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
