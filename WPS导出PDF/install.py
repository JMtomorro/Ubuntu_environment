#!/usr/bin/python3
"""Install, verify or remove a WPS-only Fontconfig profile in the current account."""

import argparse
import fcntl
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

from faces import DATA, FACES, ROOT, compat_name, convert, digest, require, source_files

DB = ROOT / "manifest.json"
PROFILE = ROOT / "fonts.conf"
FRAGMENT = ROOT / "compat.conf"
FONT_DIR = ROOT / "faces"
MENU = DATA / "applications"
DESKTOPS = ["wps-office-" + name + ".desktop" for name in ("prometheus", "wpp", "wps")]
LIBS = (
    "faces.py",
    "wps_pdf.py",
    "layout.py",
    "selftest.py",
    "probe.py",
    "export_pdf.py",
)
ACTION = DATA / "nautilus/scripts/WPS 校验导出 PDF（覆盖同名）"
XVFB = ROOT / "bin/Xvfb"
EOT = ROOT / "bin/eot2ttf"
LIBEOT = ROOT / "bin/libeot.so.0"
EXECUTABLES = {XVFB, EOT, ACTION}
HERE = Path(__file__).resolve().parent
FONT_PATHS = {ps: FONT_DIR / (compat_name(ps) + ".ttf") for ps in FACES}
ALLOWED = {
    ACTION,
    XVFB,
    EOT,
    LIBEOT,
    PROFILE,
    FRAGMENT,
    *FONT_PATHS.values(),
    *(MENU / s for s in DESKTOPS),
    *(ROOT / s for s in LIBS),
}
PREAMBLE = '<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n<fontconfig>\n'


def read_manifest():
    if not DB.exists():
        return {}
    require(DB.is_file() and not DB.is_symlink(), "安装记录异常")
    state = json.loads(DB.read_text())
    require(state["version"] == 1, "安装记录版本不兼容")
    result = {}
    for name, checksum in state["files"].items():
        path = DATA / name
        require(path in ALLOWED, "安装记录含未知路径，已停止")
        require(not path.is_symlink(), f"目标已改成符号链接，已停止 {path}")
        if path.exists():
            require(
                path.is_file() and digest(path.read_bytes()) == checksum,
                f"存在手动修改，已保留，请先检查 {path}",
            )
        result[path] = checksum
    return result


def atomic(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def fontconfig(command, *args, profile=None):
    env = os.environ.copy()
    env.pop("FONTCONFIG_FILE", None)
    env.pop("FONTCONFIG_PATH", None)
    if profile:
        env["FONTCONFIG_FILE"] = str(profile)
    run = subprocess.run(
        [command, *args],
        env=env,
        text=True,
        capture_output=True,
        timeout=60,
        check=True,
    )
    require("Fontconfig error:" not in run.stderr, run.stderr[:400])
    return run.stdout


def source_paths():
    paths = set(
        Path(p) for p in fontconfig("fc-list", "-f", "%{file}\\n").splitlines() if p
    )
    for ps in FACES:
        for base in ("AnswerPresentation", "OfficePrior-v1/AnswerPresentation"):
            paths.add(DATA / "fonts" / base / (ps + ".otf"))
    return sorted(
        p
        for p in paths
        if p.stem in FACES
        and p.suffix.lower() == ".otf"
        and p.is_file()
        and p.stat().st_size <= 32_000_000
        and digest(p.read_bytes()) == FACES[p.stem][2]
    )


def make_configs():
    # Absolute files only. Reject exactly the local copies verified above, never a wildcard family.
    lines = [PREAMBLE, f"<dir>{escape(str(FONT_DIR))}</dir>\n"]
    for ps, (en, zh, _) in FACES.items():
        lines.append(f"""<match target="scan">
  <test name="file" compare="eq"><string>{escape(str(FONT_PATHS[ps]))}</string></test>
  <edit name="family" mode="assign_replace"><string>{en}</string><string>{zh}</string></edit>
  <edit name="familylang" mode="assign_replace"><string>en</string><string>zh-cn</string></edit>
  <edit name="style" mode="assign_replace"><string>Regular</string></edit>
  <edit name="weight" mode="assign_replace"><const>regular</const></edit>
</match>
""")
    paths = source_paths()
    if paths:
        lines.append("<selectfont><rejectfont>\n")
        for p in paths:
            require(not set(str(p)) & set("*?[]"), "字体路径含 glob 特殊字符")
            lines.append(f"  <glob>{escape(str(p))}</glob>\n")
        lines.append("</rejectfont></selectfont>\n")
    lines.append("</fontconfig>\n")
    profile = (
        PREAMBLE
        + "<include>/etc/fonts/fonts.conf</include>\n"
        + f"<include>{escape(str(FRAGMENT))}</include>\n</fontconfig>\n"
    )
    return {FRAGMENT: "".join(lines).encode(), PROFILE: profile.encode()}


def desktops():
    require(
        not set(str(PROFILE)) & set('%\n\r"\\$`'),
        "用户数据目录含桌面启动器不支持的字符",
    )
    files = {}
    for name in DESKTOPS:
        template = Path("/usr/share/applications") / name
        if not template.is_file():
            continue
        data = template.read_text()
        pattern = r"^Exec=((?:/usr/bin/)?(?:wpp|wps)(?: .*)?)$"
        data, count = re.subn(
            pattern,
            lambda m: f'Exec=/usr/bin/env "FONTCONFIG_FILE={PROFILE}" ' + m[1],
            data,
            flags=re.M,
        )
        require(count == 1, f"WPS 启动命令已改变，请检查 {template}")
        files[MENU / name] = data.encode()
    require(
        any((MENU / name) in files for name in DESKTOPS[:2]),
        "请先安装原生 deb 版 WPS 演示，或用 --no-desktop 只生成独立配置",
    )
    return files


def matches(profile=PROFILE):
    for ps, (en, zh, _) in FACES.items():
        for query in (en, zh):
            got = fontconfig("fc-match", "-f", "%{file}", query, profile=profile)
            require(got == str(FONT_PATHS[ps]), f"{query} 匹配失败，实际选择 {got}")
        print(f"匹配通过  {zh}  {FONT_PATHS[ps].name}")


def verify(state):
    require(
        state
        and {PROFILE, FRAGMENT, *FONT_PATHS.values(), *(ROOT / f for f in LIBS)}
        <= state.keys(),
        "请先执行 install",
    )
    for path in state:
        require(path.is_file(), f"已安装文件缺失，请重跑 install  {path}")
    for name in LIBS:
        require(
            digest((HERE / name).read_bytes()) == state[ROOT / name],
            "仓库脚本有更新，请重跑 install",
        )
    for path, data in make_configs().items():
        require(state.get(path) == digest(data), "原字体目录有变化，请重跑 install")
    if any(p.parent == MENU for p in state):
        for path, data in desktops().items():
            require(
                state.get(path) == digest(data),
                f"WPS 桌面入口有变化，请重跑 install  {path.name}",
            )
        print("已检查 WPS 桌面入口")
    else:
        print("使用独立配置，未接管桌面入口")
    for path in EXECUTABLES & state.keys():
        require(os.access(path, os.X_OK), f"缺少运行权限  {path}")
    if ACTION in state:
        require(digest(menu_action()) == state[ACTION], "文件管理器入口需要更新")
        print("已检查文件管理器校验导出入口")
    matches()
    print("配置校验通过。实际导出还需检查 PDF。")


def menu_action():
    script = shlex.quote(str(ROOT / "export_pdf.py"))
    return f'#!/bin/sh\nexec /usr/bin/python3 -B {script} --desktop --replace -- "$@"\n'.encode()


def export_tools(old):
    # Use native packages when available. Otherwise ask APT for signed-index
    # packages and unpack only the three selected runtime files as this user.
    needed = []
    if not Path("/usr/bin/Xvfb").is_file() and not (XVFB in old and XVFB.exists()):
        needed.append("xvfb")
    if not Path("/usr/bin/eot2ttf").is_file() and not (
        EOT in old and LIBEOT in old and EOT.exists() and LIBEOT.exists()
    ):
        needed.extend(["libeot0", "eot2ttf"])
    if not needed:
        return {}
    result = {}
    with tempfile.TemporaryDirectory(prefix="wps-deps-") as tmp:
        folder = Path(tmp)
        print("通过 APT 获取本用户缺少的组件  " + ", ".join(needed), flush=True)
        subprocess.run(
            ["apt-get", "download", *needed], cwd=tmp, check=True, timeout=160
        )
        for package in needed:
            matches = list(folder.glob(package + "_*.deb"))
            require(len(matches) == 1, "APT 软件包数量异常")
            deb = matches[0]
            info = subprocess.check_output(
                ["apt-cache", "show", package], text=True, timeout=20
            )
            require(
                digest(deb.read_bytes())
                in re.findall(r"^SHA256: ([a-f0-9]{64})$", info, re.M),
                "APT 分发包校验失败",
            )
            subprocess.run(
                ["dpkg-deb", "-x", deb, folder / "unpack"], check=True, timeout=30
            )
        unpack = folder / "unpack/usr"
        if "xvfb" in needed:
            result[XVFB] = (unpack / "bin/Xvfb").read_bytes()
        if "eot2ttf" in needed:
            libs = list(unpack.glob("lib/*/libeot.so.0"))
            require(
                len(libs) == 1 and libs[0].resolve().is_relative_to(unpack),
                "libeot 文件异常",
            )
            result[EOT] = (unpack / "bin/eot2ttf").read_bytes()
            result[LIBEOT] = libs[0].read_bytes()
    return result


def install(old, no_desktop, with_export):
    expected = make_configs()
    for script in LIBS:
        expected[ROOT / script] = (HERE / script).read_bytes()
    if with_export or ACTION in old:
        expected.update(export_tools(old))
        if not no_desktop:
            expected[ACTION] = menu_action()
    if not no_desktop:
        expected.update(desktops())
    elif any(p.parent == MENU for p in old):
        raise ValueError("已有桌面配置。如要取消入口，请先卸载再用 --no-desktop 安装")
    for p in [*expected, *FONT_PATHS.values()]:
        require(
            not p.is_symlink() and (not p.exists() or p in old),
            f"保留现有同名文件，停止安装  {p}",
        )
    needed = [ps for ps, p in FONT_PATHS.items() if p not in old or not p.exists()]
    if needed:
        require(shutil.disk_usage(ROOT).free > 200_000_000, "请先留出至少 200 MB")
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            for ps, src in source_files(needed):
                print("准备兼容字形  " + ps, flush=True)
                dest = Path(tmp) / FONT_PATHS[ps].name
                convert(ps, src, dest)
                expected[FONT_PATHS[ps]] = dest.read_bytes()
    pending = {
        p: b for p, b in expected.items() if not p.exists() or digest(b) != old.get(p)
    }
    new = old | {p: digest(data) for p, data in expected.items()}
    data = (
        json.dumps(
            {
                "version": 1,
                "files": {str(p.relative_to(DATA)): v for p, v in new.items()},
            },
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n"
    ).encode()
    if not DB.exists() or DB.read_bytes() != data:
        pending[DB] = data
    undo = {}
    try:
        # Publish the desktop entries last, after real font lookup succeeds.
        for menu in (False, True):
            for path, content in pending.items():
                if (path.parent == MENU or path == ACTION) != menu or path == DB:
                    continue
                if path.exists():
                    prev = path.read_bytes()
                    require(digest(prev) == old.get(path), f"安装中有并发修改 {path}")
                    undo[path] = (prev, stat.S_IMODE(path.stat().st_mode))
                else:
                    undo[path] = None
                atomic(path, content, 0o700 if path in EXECUTABLES else 0o600)
            if not menu:
                if needed or FRAGMENT in pending:
                    fontconfig("fc-cache", "-f", str(FONT_DIR), profile=PROFILE)
                matches()
        if DB in pending:
            atomic(DB, data)
    except BaseException:
        for path, prior in reversed(list(undo.items())):
            if prior is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, *prior)
        raise
    print(
        f"配置完成，更新 {len(pending)} 个文件。请先保存工作，完全退出 WPS 后从桌面重新打开。"
    )
    print(f"独立运行命令  FONTCONFIG_FILE='{PROFILE}' /usr/bin/wpp -multiply")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "verify", "uninstall"])
    parser.add_argument(
        "--no-desktop", action="store_true", help="只生成独立配置，不修改 WPS 桌面入口"
    )
    parser.add_argument(
        "--with-export",
        action="store_true",
        help="准备隔离实测与按需导出，缺少时从 APT 提取用户级组件",
    )
    args = parser.parse_args()
    require(os.getuid() != 0, "请用普通桌面用户运行，不要用 sudo")
    require(DATA.is_absolute() and not ROOT.is_symlink(), "用户数据路径无效")
    if args.action != "install" and not DB.exists():
        require(args.action == "uninstall", "找不到安装记录")
        print("没有需要卸载的配置")
        return
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(ROOT, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        tracked = read_manifest()
        if args.action == "install":
            install(tracked, args.no_desktop, args.with_export)
        elif args.action == "verify":
            verify(tracked)
        else:
            for p in sorted(tracked, key=lambda p: p.parent != MENU):
                p.unlink(missing_ok=True)
            DB.unlink(missing_ok=True)
            for p in [FONT_DIR, ROOT / "bin", ROOT]:
                if p.is_dir() and not any(p.iterdir()):
                    p.rmdir()
            print("已移除本工具登记的配置。原有字体和文档未改动。")
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        sys.exit(f"未完成  {e}")
