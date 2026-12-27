#!/usr/bin/python3
"""One-shot WPS integration test. Only a fresh local Xvfb display may receive test input."""

import os
import secrets
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xml.sax.saxutils import escape

from faces import DATA, ROOT, require
from probe import make, verify


def wait_for(check, message, limit=25):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.2)
    raise TimeoutError(message)


def close(process):
    if process is None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=4)
    except ProcessLookupError:
        process.wait()
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def close_private_helpers(env):
    # Some WPS builds detach the cloud helper from the launch process group.
    # Verify both the new private display and its random session identity.
    # PID file descriptors protect against PID reuse. Never signal a user's WPS.
    keys = ("HOME", "XAUTHORITY", "DISPLAY", "WPS_PDF_RUN_ID")
    markers = {os.fsencode(f"{key}={env[key]}") for key in keys}
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if (proc / "comm").read_bytes().strip() not in (
                b"wpscloudsvr",
                b"wpsoffice",
                b"wpp",
            ):
                continue
            pidfd = os.pidfd_open(int(proc.name))
            try:
                if proc.stat().st_uid != os.getuid() or not markers.issubset(
                    (proc / "environ").read_bytes().split(b"\0")
                ):
                    continue
                signal.pidfd_send_signal(pidfd, signal.SIGTERM)
                if not select.select([pidfd], [], [], 3)[0]:
                    signal.pidfd_send_signal(pidfd, signal.SIGKILL)
                    select.select([pidfd], [], [], 1)
            finally:
                os.close(pidfd)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue


def render(tmp, source=None):
    from Xlib import X, display
    from Xlib.ext import xtest

    xvfb = shutil.which("Xvfb") or str(ROOT / "bin/Xvfb")
    require(os.access(xvfb, os.X_OK), "缺少 Xvfb，请运行 setup.sh")
    for binary in ("xauth", "dbus-run-session", "wpp"):
        require(shutil.which(binary), f"缺少 {binary}")
    # Copy just the already accepted EULA flag. Do not agree on behalf of a new user.
    settings = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        / "Kingsoft/Office.conf"
    )
    accepted = r"common\AcceptedEULA=true"
    require(
        settings.is_file()
        and accepted in settings.read_text(errors="replace").splitlines(),
        "请先打开 WPS，自行阅读并确认许可，再重试。",
    )
    conf = tmp / ".config/Kingsoft"
    conf.mkdir(parents=True)
    (conf / "Office.conf").write_text(
        "[6.0]\n"
        + accepted
        + "\n"
        + r"wpsoffice\Application%20Settings\AppComponentMode=prome_independ"
        + "\n"
    )
    for directory in [
        "Desktop",
        "Documents",
        ".local/share",
        ".cache",
        ".config/fontconfig",
        "tmp",
        "run",
    ]:
        (tmp / directory).mkdir(mode=0o700, parents=True, exist_ok=True)
    # Test selection even in the presence of the old fonts.
    (tmp / ".config/fontconfig/fonts.conf").write_text(
        f"<fontconfig><dir>{escape(str(DATA / 'fonts'))}</dir></fontconfig>"
    )
    deck = tmp / "Desktop" / "check.pptx"
    if source is None:
        make(deck, verbose=False)
    else:
        shutil.copyfile(source, deck)
    pdf = deck.with_suffix(".pdf")
    profile = ROOT / "fonts.conf"
    entry = DATA / "applications/wps-office-wpp.desktop"
    require(profile.is_file(), "请先执行 install.py install")
    if entry.is_file():
        lines = [
            shlex.split(line[5:])
            for line in entry.read_text().splitlines()
            if line.startswith("Exec=")
        ]
        require(
            len(lines) == 1
            and lines[0][:2] == ["/usr/bin/env", f"FONTCONFIG_FILE={profile}"]
            and lines[0][2] in ("/usr/bin/wpp", "wpp"),
            "WPS 演示入口未应用兼容配置",
        )
    else:
        print("未发现用户级演示入口，仅测试独立配置。")
    if source is not None:
        from export_pdf import export_profile

        profile = export_profile(tmp, deck)
    identifier = secrets.randbelow(20000) + 500
    name = f":{identifier}"
    sock = Path(f"/tmp/.X11-unix/X{identifier}")
    require(
        not sock.exists() and not Path(f"/tmp/.X{identifier}-lock").exists(),
        "隔离显示编号已占用，请重试",
    )
    auth = tmp / "xauth"
    auth.touch(mode=0o600)
    env = dict(
        PATH="/usr/bin:/bin",
        LANG="zh_CN.UTF-8",
        USER=os.environ.get("USER", ""),
        HOME=str(tmp),
        DISPLAY=name,
        XAUTHORITY=str(auth),
        XDG_RUNTIME_DIR=str(tmp / "run"),
        XDG_SESSION_TYPE="x11",
        QT_QPA_PLATFORM="xcb",
        TMPDIR=str(tmp / "tmp"),
        XDG_CONFIG_HOME=str(tmp / ".config"),
        XDG_CACHE_HOME=str(tmp / ".cache"),
        XDG_DATA_HOME=str(tmp / ".local/share"),
        FONTCONFIG_FILE=str(profile),
        WPS_PDF_RUN_ID=secrets.token_hex(16),
    )
    subprocess.run(
        ["/usr/bin/xauth", "-q", "-f", auth, "source", "-"],
        env=env,
        input=f"add {name} . {secrets.token_hex(16)}\n",
        text=True,
        check=True,
        timeout=5,
    )
    wps = connection = server = None
    try:
        server = subprocess.Popen(
            [
                xvfb,
                name,
                "-screen",
                "0",
                "1600x960x24",
                "-auth",
                auth,
                "-nolisten",
                "tcp",
                "-noreset",
            ],
            env=env,
            cwd=tmp,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        wait_for(
            lambda: sock.is_socket() and server.poll() is None, "无法启动专用 Xvfb", 8
        )
        # This script is its own process. Do not inherit or fall back to the user's DISPLAY.
        original_env = os.environ.copy()
        try:
            os.environ.update(DISPLAY=name, XAUTHORITY=str(auth))
            connection = display.Display(name)
        finally:
            for var in ("DISPLAY", "XAUTHORITY"):
                if var in original_env:
                    os.environ[var] = original_env[var]
                else:
                    os.environ.pop(var, None)
        require(
            connection.screen().width_in_pixels == 1600
            and connection.screen().height_in_pixels == 960
            and server.poll() is None,
            "显示隔离校验失败",
        )
        root = connection.screen().root
        wps = subprocess.Popen(
            ["/usr/bin/dbus-run-session", "--", "/usr/bin/wpp", "-multiply", deck],
            env=env,
            cwd=deck.parent,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        def color(x, y):
            b, g, r = root.get_image(x, y, 1, 1, X.ZPixmap, 0xFFFFFFFF).data[:3]
            return r, g, b

        def editor():
            for w in root.query_tree().children:
                try:
                    g = w.get_geometry()
                    title = w.get_full_property(
                        connection.intern_atom("_NET_WM_NAME"), X.AnyPropertyType
                    )
                    if (
                        title
                        and b"check.pptx" in bytes(title.value)
                        and (g.width, g.height, g.x, g.y) == (1280, 800, 160, 80)
                    ):
                        if (
                            source is not None
                            or color(510, 380) == (174, 25, 41)
                            and color(1250, 630)
                            == (
                                174,
                                25,
                                41,
                            )
                        ):
                            return w
                except Exception:
                    continue

        def click(x, y):
            require(server.poll() is None and wps.poll() is None, "隔离窗口已退出")
            xtest.fake_input(connection, X.MotionNotify, x=x, y=y)
            connection.sync()
            time.sleep(0.1)
            for event in (X.ButtonPress, X.ButtonRelease):
                xtest.fake_input(connection, event, 1)
                connection.sync()
            time.sleep(0.3)

        win = wait_for(editor, "未识别此版本的 WPS 编辑界面，请用 probe.py 验证。")
        win.set_input_focus(X.RevertToParent, X.CurrentTime)
        connection.sync()
        # A newly drawn slide can precede completion of the startup menus.
        time.sleep(1.5 if source is None else 2.5)
        click(193, 139)
        time.sleep(0.4)
        click(242, 362)

        def dialog():
            r, g, b = color(1075, 744)
            return (
                r < 90
                and b > 160
                and (source is not None or color(437, 385) == (174, 25, 41))
            )

        wait_for(dialog, "未识别标准 PDF 输出对话框，请用 probe.py 验证。", 12)
        time.sleep(0.5)
        click(1172, 747)

        def complete():
            if pdf.is_file() and pdf.stat().st_size > 1024:
                with pdf.open("rb") as stream:
                    stream.seek(-1024, os.SEEK_END)
                    return b"%%EOF" in stream.read()

        wait_for(complete, "WPS 未生成完整 PDF", 120 if source else 25)
        if source is None:
            verify(pdf)
        return pdf
    finally:
        if connection:
            connection.close()
        close(wps)
        close(server)
        time.sleep(0.4)
        close_private_helpers(env)


if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory(prefix="wps-check-") as tmp:
            render(Path(tmp))
    except Exception as error:
        sys.exit(f"未通过 WPS 实测  {type(error).__name__}  {error}")
