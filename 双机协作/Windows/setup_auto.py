#!/usr/bin/python3
"""Enable one restricted clipboard SSH key for an already authenticated Windows desktop."""

import argparse
import base64
import hashlib
import ipaddress
import json
import os
import subprocess as sp
import time
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".config/clipwin"
APP = HOME / ".local/share/clipwin"
SESSION = APP / "session"
UNIT = HOME / ".config/systemd/user/clipwin.service"
HERE = Path(__file__).resolve().parent


def upload(body):
    # Send fixed installer code and configuration, never a private key.
    prelude = """$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';
    $stream=Open-ClipWinInput;$buf=[byte[]]::new(LENGTH);$offset=0;
    while ($offset -lt $buf.Length){
        $n=$stream.Read($buf,$offset,($buf.Length-$offset));if($n -le 0){exit 2};$offset+=$n
    };$job=[Text.Encoding]::UTF8.GetString($buf)|ConvertFrom-Json;
    & ([ScriptBlock]::Create($job.program)) $job.config"""
    ps = (
        (HERE / "stdin.ps1").read_text()
        + "\n"
        + prelude.replace("LENGTH", str(len(body)))
    )
    cmd = (
        "powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand "
        + base64.b64encode(ps.encode("utf-16le")).decode()
    )
    p = sp.run(
        [SESSION, "--run", cmd],
        input=body,
        capture_output=True,
        timeout=40,
        check=False,
    )
    if p.returncode or p.stdout.strip() != b"CW_INSTALLED":
        reason = next(
            (
                s
                for s in ["CW_HOST", "CW_ACL", "CW_KEY", "CW_PATH", "CW_DUPLICATE"]
                if s.encode() in p.stderr
            ),
            "SSH/PowerShell",
        )
        raise SystemExit(f"Windows 安装失败（{reason}）。未启用本机后台连接。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-ip",
        required=True,
        type=ipaddress.ip_address,
        help="Ubuntu address visible to Windows SSH",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="已有专用密钥和 Windows 授权时，只验证并启动",
    )
    args = parser.parse_args()
    os.umask(0o077)
    if not SESSION.is_file() or not (STATE / "target").is_file():
        parser.error("请先安装并连接 fromwin。")
    if UNIT.exists() and UNIT.read_bytes() != (HERE / "clipwin.service").read_bytes():
        parser.error("已有同名服务，请先核对。")
    private = STATE / "id_ed25519"
    public = STATE / "id_ed25519.pub"
    if not args.verify_only:
        if (STATE / "auto").exists():
            parser.error("已启用自动连接。")
        sp.run([SESSION, "--status"], check=True)
        if not private.exists() and not public.exists():
            sp.run(
                [
                    "ssh-keygen",
                    "-q",
                    "-t",
                    "ed25519",
                    "-N",
                    "",
                    "-C",
                    "clipwin-only",
                    "-f",
                    private,
                ],
                check=True,
            )
        if not public.is_file() or not private.is_file():
            parser.error("专用密钥不完整，已停止。")
        pub = " ".join(public.read_text().split()[:2])
        tag = hashlib.sha256(pub.encode()).hexdigest()[:16]
        desktop = (APP / "desktop.ps1").read_text()
        files = {
            name: (HERE / name).read_text() for name in ("bridge.ps1", "stdin.ps1")
        }
        for name, worker in (("pull", "receive"), ("push", "send")):
            files[name + ".ps1"] = desktop.replace(
                "# WORKER", (APP / (worker + ".ps1")).read_text()
            )
        conf = {
            "pub": pub,
            "id": tag,
            "ip": str(args.source_ip),
            "computer": (STATE / "target").read_text().splitlines()[2],
            "files": {
                n: base64.b64encode(s.encode("utf-8-sig")).decode()
                for n, s in files.items()
            },
        }
        job = {"config": conf, "program": (HERE / "enroll.ps1").read_text()}
        print("Windows 专用授权标记 clipwin-" + tag, flush=True)
        upload(json.dumps(job).encode())
        (STATE / "key-label").write_text("clipwin-" + tag + "\n")
    # Test the key directly, not through the earlier password control socket.
    denied = sp.run(
        [SESSION, "--verify", "clipwin-invalid"],
        capture_output=True,
        timeout=20,
        check=False,
    )
    if not denied.returncode or b"CW_DENIED" not in denied.stderr:
        raise SystemExit("未确认专用命令限制，请核对 Windows 配置。")
    probe = sp.run(
        [SESSION, "--verify", "clipwin-v1 probe 0 -"],
        capture_output=True,
        timeout=30,
        check=False,
    )
    if probe.returncode or not probe.stdout.startswith(b"PK"):
        raise SystemExit("受限账号桌面检查失败，未开启自动连接。")
    print("已验证拒绝非剪贴板命令、允许桌面探测。", flush=True)
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    UNIT.write_bytes((HERE / "clipwin.service").read_bytes())
    (STATE / "auto").touch()
    sp.run(["systemctl", "--user", "daemon-reload"], check=True)
    sp.run(["systemctl", "--user", "enable", "--now", UNIT.name], check=True)
    time.sleep(0.5)
    sp.run([SESSION, "--connect"], check=True)
    sp.run([HOME / ".local/bin/fromwin", "--check"], check=True)
    sp.run(
        [SESSION, "--close-bootstrap"],
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
        check=False,
    )
    print("专用连接已启动。")


if __name__ == "__main__":
    main()
