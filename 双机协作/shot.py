#!/usr/bin/python3
"""从指定的 SSH 主机取回最新截图。所有设置都由本次命令提供。"""

import argparse
import datetime
import fcntl
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# 远端仅依赖 Python 标准库。目录参数独立传递，不拼进 Python 代码。
READ_PNG = r"""
import hashlib, os, stat, subprocess, sys
from pathlib import Path

home = Path.home()
if sys.argv[1]:
    folder = home / sys.argv[1]
else:
    try:
        pictures = subprocess.check_output(["xdg-user-dir", "PICTURES"], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        pictures = ""
    folder = (Path(pictures) if pictures else home / "Pictures") / "Screenshots"
if not folder.is_dir():
    sys.exit("源机没有这个目录，请用 --source 指定：" + str(folder))
files = [p for p in folder.iterdir() if not p.name.startswith(".") and
         p.suffix.lower() == ".png" and not p.is_symlink() and p.is_file()]
if not files:
    sys.exit("源目录中没有可用的 PNG，请先在源机完成截图。")
p = max(files, key=lambda f: f.stat().st_mtime_ns)
with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
    before = os.fstat(f.fileno())
    if not stat.S_ISREG(before.st_mode) or before.st_size > 64 * 1024**2:
        sys.exit("需要不超过 64 MiB 的普通 PNG 文件。")
    data = f.read(before.st_size)
    after = os.fstat(f.fileno())
if (before.st_mtime_ns != after.st_mtime_ns or len(data) != after.st_size
        or not data.endswith(b"\0\0\0\0IEND\xaeB\x60\x82")):
    sys.exit("截图可能仍在写入，请稍后重试。")
print(before.st_mtime_ns, hashlib.sha256(data).hexdigest(), flush=True)
sys.stdout.buffer.write(data)
"""


def fetch(args):
    ssh = [
        "ssh",
        "-T",
        "-x",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=6",
        "-o",
        "StrictHostKeyChecking=yes",
        args.host,
        "/usr/bin/python3 - " + shlex.quote(args.source),
    ]
    raw = subprocess.run(
        ssh, input=READ_PNG.encode(), stdout=subprocess.PIPE, check=True, timeout=50
    ).stdout
    header, _, data = raw.partition(b"\n")
    ns, digest = header.decode("ascii").split()
    if (
        not data.startswith(b"\x89PNG\r\n\x1a\n")
        or hashlib.sha256(data).hexdigest() != digest
    ):
        raise ValueError("PNG 文件头或 SHA-256 校验失败。")
    stamp = int(ns) / 1e9
    directory = Path.home() / "Pictures" / "RemoteShots" / args.host
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    result = directory / (
        datetime.datetime.fromtimestamp(stamp).strftime("%Y%m%d-%H%M%S-")
        + digest[:12]
        + ".png"
    )
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        staged = Path(tmp) / "image.png"
        staged.write_bytes(data)
        try:
            os.link(staged, result)  # 原子发布，已有文件不覆盖。
        except FileExistsError:
            if (
                result.is_symlink()
                or not result.is_file()
                or result.read_bytes() != data
            ):
                raise ValueError("本地同名文件不匹配，已保留原文件。")
    print(f"已保存 {result}")
    if not args.save_only:
        if os.getenv("WAYLAND_DISPLAY"):
            cmd = ["wl-copy", "--type", "image/png"]
        elif os.getenv("DISPLAY"):
            cmd = ["xclip", "-selection", "clipboard", "-t", "image/png", "-i"]
        else:
            raise ValueError("没有图形会话，请在接收端桌面运行，或使用 --save-only。")
        subprocess.run(cmd, input=data, timeout=10, check=True)
    message = "已保存" if args.save_only else "已复制，按 Ctrl+V 粘贴"
    if time.time() - stamp > 600:
        message += "。注意，截图已超过 10 分钟，请核对内容"
    return message


def shortcut(args):
    from gi.repository import Gio

    schema = "org.gnome.settings-daemon.plugins.media-keys"
    manager = Gio.Settings.new(schema)
    paths = manager.get_strv("custom-keybindings")
    key = args.bind or args.unbind
    path = (
        "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/ubuntu-shot-"
        + key.lower()
        + "/"
    )

    def entry(p):
        return Gio.Settings.new_with_path(schema + ".custom-keybinding", p)

    item = entry(path)
    cmd = shlex.join(
        [
            "/usr/bin/python3",
            str(Path(__file__).resolve()),
            args.host,
            "--source=" + args.source,
            "--notify",
        ]
    )
    current = item.get_string("command")
    if current and current != cmd:
        raise ValueError("此键已有其他配置。请先用原脚本路径、主机和目录参数解除绑定。")
    if args.unbind:
        if current != cmd or item.get_string("binding") != key:
            raise ValueError("没有匹配的绑定，未更改任何设置。")
        if not manager.set_strv("custom-keybindings", [p for p in paths if p != path]):
            raise ValueError("无法更新 GNOME 快捷键列表。")
        for field in ("binding", "command", "name"):
            item.reset(field)
        Gio.Settings.sync()
        return "已解除 " + key

    for p in paths:
        if p != path and entry(p).get_string("binding").removeprefix(
            "XF86"
        ) == key.removeprefix("XF86"):
            raise ValueError("快捷键已被占用：" + entry(p).get_string("name"))
    if key in Gio.Settings.new("org.gnome.shell.keybindings").get_strv(
        "show-screenshot-ui"
    ):
        raise ValueError("本机已用这个键打开截图面板，请勿让同一个键同时承担两个角色。")
    item.delay()
    for field, value in {
        "name": "取回截图 " + args.host,
        "command": cmd,
        "binding": key,
    }.items():
        if not item.set_string(field, value):
            raise ValueError("无法写入快捷键配置。")
    item.apply()
    Gio.Settings.sync()
    if path not in paths and not manager.set_strv("custom-keybindings", paths + [path]):
        raise ValueError("无法更新 GNOME 快捷键列表。")
    Gio.Settings.sync()
    return f"已写入 {key}，请实际按键验收"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="SSH 配置里的主机别名")
    parser.add_argument("--source", default="", help="相对源机家目录的截图目录")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--save-only", action="store_true", help="只保存，不修改剪贴板")
    mode.add_argument("--notify", action="store_true", help="用桌面通知显示结果")
    for option, label in (("--bind", "注册"), ("--unbind", "移除")):
        mode.add_argument(
            option, choices=["F10", "XF86Launch2"], help=label + " GNOME 快捷键"
        )
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", args.host):
        parser.error("请使用字母或数字开头的 SSH 别名，允许点、短横线和下划线。")
    if (
        Path(args.source).is_absolute()
        or ".." in Path(args.source).parts
        or "\n" in args.source
    ):
        parser.error("--source 请使用家目录下的相对路径。")

    os.umask(0o077)
    success = True
    try:
        if args.bind or args.unbind:
            message = shortcut(args)
        else:
            with open(__file__, "rb") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise ValueError("已有截图传输正在进行。") from None
                message = fetch(args)
    except (
        OSError,
        ValueError,
        OverflowError,
        ImportError,
        subprocess.SubprocessError,
    ) as exc:
        success = False
        message = "操作未完成：" + str(exc)
    print(message, file=sys.stdout if success else sys.stderr)
    if args.notify and shutil.which("notify-send"):
        body = (
            message
            if success
            else "取图失败。请在终端运行同一命令并去掉 --notify 查看原因。"
        )
        subprocess.run(["notify-send", "远程截图 · " + args.host, body], check=False)
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
