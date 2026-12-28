#!/usr/bin/python3
"""Install for the current Ubuntu user. No clipboard access or Windows login."""

import argparse
import base64
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
APP = HOME / ".local/share/clipwin"
BIN = HOME / ".local/bin"
CONF = HOME / ".config/clipwin"
SOURCES = (
    "stdin.ps1",
    "desktop.ps1",
    "receive.ps1",
    "send.ps1",
    "session",
    "hotkey",
    "outbound.py",
    "incoming.py",
    "clipwin.py",
)
LINKS = ("fromwin", "towin")


def pin(host, expected):
    result = subprocess.run(
        ["/usr/bin/ssh-keyscan", "-T", "6", "-t", "ed25519", host],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
        timeout=15,
    )
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) != 3 or fields[1] != b"ssh-ed25519":
            continue
        key = base64.b64decode(fields[2], validate=True)
        value = "SHA256:" + base64.b64encode(
            hashlib.sha256(key).digest()
        ).decode().rstrip("=")
        if value == expected:
            return host.encode() + b" ssh-ed25519 " + fields[2] + b"\n"
    raise SystemExit(
        "没有取得匹配的 Windows ED25519 主机密钥，请在目标电脑核对地址和指纹。"
    )


def bind():
    from gi.repository import Gio

    schema = "org.gnome.settings-daemon.plugins.media-keys"
    prefs = Gio.Settings.new(schema)
    path = (
        "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/winclip-f11/"
    )
    paths = prefs.get_strv("custom-keybindings")

    def shortcut(p):
        return Gio.Settings.new_with_path(schema + ".custom-keybinding", p)

    cmd = shlex.quote(str(APP / "hotkey"))
    item = shortcut(path)
    if item.get_string("command") not in (
        "",
        cmd,
        shlex.quote(str(BIN / "fromwin")) + " --notify",
    ) or any(
        p != path and shortcut(p).get_string("binding").upper() == "F11" for p in paths
    ):
        raise SystemExit("命令已安装。F11 已被其他自定义快捷键占用，已保留原绑定。")
    item.delay()
    for key, value in (
        ("name", "取回 Windows 剪贴板"),
        ("command", cmd),
        ("binding", "F11"),
    ):
        if not item.set_string(key, value):
            raise SystemExit("无法设置 F11，请检查桌面快捷键权限。")
    item.apply()
    if path not in paths and not prefs.set_strv("custom-keybindings", paths + [path]):
        raise SystemExit("无法注册 F11。")
    Gio.Settings.sync()
    print("已绑定 F11。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("host", "user", "computer", "fingerprint"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument(
        "--bind-f11",
        action="store_true",
        help="注册 GNOME 全局 F11，浏览器等应用将无法用该键全屏",
    )
    parser.add_argument(
        "--upgrade", action="store_true", help="备份并更新同一目标的已有命令"
    )
    args = parser.parse_args()
    if (
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*", args.host)
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,63}", args.computer)
        or not args.user.strip()
        or any(ord(c) < 32 for c in args.user)
    ):
        parser.error("请核对 IP 或 DNS 主机名、Windows 计算机名和账号。")
    for tool in (
        "ssh",
        "ssh-keyscan",
        "wl-copy",
        "wl-paste",
        "notify-send",
        "gnome-terminal",
    ):
        if not (Path("/usr/bin") / tool).is_file():
            parser.error(f"缺少依赖 {tool}")
    subprocess.run(["/usr/bin/python3", "-B", "-c", "import PIL, gi"], check=True)
    os.umask(0o077)
    peer = (f"{args.host}\n{args.user}\n{args.computer}" + "\n").encode()
    key = pin(args.host, args.fingerprint)
    if (CONF / "target").exists() and (CONF / "target").read_bytes() != peer:
        parser.error("当前已配置另一台主机或其他账户。请断开原会话并单独备份原配置。")
    if (CONF / "known_hosts").exists() and (CONF / "known_hosts").read_bytes() != key:
        parser.error("原有主机密钥不一致，停止安装。")
    files = {APP / name: (HERE / name).read_bytes() for name in SOURCES}
    files.update({CONF / "target": peer, CONF / "known_hosts": key})
    links = [BIN / name for name in LINKS]
    existing = [p for p in [*files, *links] if os.path.lexists(p)]
    if existing and not args.upgrade:
        parser.error("已有文件，确认目标一致后添加 --upgrade 备份并升级。")
    if any(p.is_dir() or (p in files and p.is_symlink()) for p in existing):
        parser.error("配置目标中有目录或异常符号链接，已停止。")
    for d in (APP, BIN, CONF):
        d.mkdir(parents=True, exist_ok=True)
    if existing:
        state = HOME / ".local/state/clipwin"
        state.mkdir(parents=True, exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix="before-", dir=state))
        for p in existing:
            dest = backup / p.relative_to(HOME)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest, follow_symlinks=False)
        print("已备份旧版", backup)
    for path, content in files.items():
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(content)
            os.fchmod(
                tmp.fileno(),
                0o700 if path.name in ("clipwin.py", "session", "hotkey") else 0o600,
            )
        os.replace(tmp.name, path)
    with tempfile.TemporaryDirectory(dir=BIN) as stage:
        for path in links:
            entry = Path(stage) / path.name
            entry.symlink_to(APP / "clipwin.py")
            subprocess.run([entry, "--help"], stdout=subprocess.DEVNULL, check=True)
        for path in links:
            os.replace(Path(stage) / path.name, path)
    print("已安装", *links)
    if args.bind_f11:
        bind()


if __name__ == "__main__":
    main()
