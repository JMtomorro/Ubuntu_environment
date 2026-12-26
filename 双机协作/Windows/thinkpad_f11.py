#!/usr/bin/python3
"""GNOME Wayland, only for the ThinkPad Phone Link key missing in Ubuntu 24.04 XKB."""

import argparse
import os
import shlex
from pathlib import Path

from gi.repository import Gio

HOME = Path.home()
ROOT = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "xkb"
FILES = {
    "rules/evdev": "! include %S/evdev\n\n! option = keycodes\n  clipwin:phone = +clipwin(phone)\n! option = symbols\n  clipwin:phone = +clipwin(phone)\n",
    "keycodes/clipwin": 'partial xkb_keycodes "phone" { <I455> = 455; };\n',
    "symbols/clipwin": 'partial function_keys xkb_symbols "phone" { key <I455> { [ F35 ] }; };\n',
}
SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
KEY = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/winclip-phone-f11/"
OPTION = "clipwin:phone"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remove", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    hotkey = HOME / ".local/share/clipwin/hotkey"
    cmd = shlex.quote(str(hotkey)) + " phone"
    source = Gio.Settings.new("org.gnome.desktop.input-sources")
    options = source.get_strv("xkb-options")
    root = Gio.Settings.new(SCHEMA)
    paths = root.get_strv("custom-keybindings")

    def item(p):
        return Gio.Settings.new_with_path(SCHEMA + ".custom-keybinding", p)

    slot = item(KEY)
    if slot.get_string("command") not in ("", cmd):
        parser.error("已存在其他命令，停止变更。")
    if args.remove:
        root.set_strv("custom-keybindings", [p for p in paths if p != KEY])
        for name in ("command", "name", "binding"):
            slot.reset(name)
        source.set_strv("xkb-options", [k for k in options if k != OPTION])
        Gio.Settings.sync()
        for name, text in FILES.items():
            path = ROOT / name
            if path.is_file() and not path.is_symlink() and path.read_text() == text:
                path.unlink()
        return
    if not hotkey.is_file() or os.getenv("XDG_SESSION_TYPE") != "wayland":
        parser.error("请先安装 clipwin，并在 Wayland 会话里执行。")
    if any(item(p).get_string("binding").upper() == "F35" for p in paths if p != KEY):
        parser.error("F35 已有绑定。")
    for name, text in FILES.items():
        path = ROOT / name
        if path.is_symlink() or (path.exists() and path.read_text() != text):
            parser.error(f"请先检查已有的自定义 XKB 配置 {path}。")
    for name, text in FILES.items():
        path = ROOT / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(text)
    if OPTION not in options and not source.set_strv("xkb-options", options + [OPTION]):
        parser.error("无法启用自定义选项。")
    Gio.Settings.sync()
    slot.delay()
    for key, value in (
        ("command", cmd),
        ("name", "取回 Windows 剪贴板 · F11 手机连接键"),
        ("binding", "F35"),
    ):
        if not slot.set_string(key, value):
            parser.error("无法设置快捷键。")
    slot.apply()
    if KEY not in paths and not root.set_strv("custom-keybindings", paths + [KEY]):
        parser.error("无法添加快捷键。")
    Gio.Settings.sync()
    print("已设置 KEY_LINK_PHONE → F35，未改变 Fn 模式。")


if __name__ == "__main__":
    main()
