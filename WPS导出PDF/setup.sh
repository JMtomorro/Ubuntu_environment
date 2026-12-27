#!/usr/bin/env bash
# User-level setup. Run from a complete checkout, never under sudo.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
export PYTHONDONTWRITEBYTECODE=1
if ((EUID == 0)); then
    echo "请以桌面用户运行本脚本，不要使用 sudo。" >&2
    exit 2
fi
if (($# > 1)) || [[ -n "${1:-}" && "$1" != "--skip-base" ]]; then
    echo "用法  bash setup.sh [--skip-base]" >&2
    exit 2
fi
if [[ ! -x /usr/bin/wpp ]]; then
    echo "未发现 /usr/bin/wpp，请先安装原生 deb 版 WPS 演示。" >&2
    exit 2
fi
missing=()
for binary in fc-list fc-cache fc-match pdffonts pdftoppm pdftocairo qpdf lsof dbus-run-session xauth xkbcomp apt-get apt-cache dpkg-deb notify-send; do
    command -v "$binary" >/dev/null || missing+=("$binary")
done
if ! /usr/bin/python3 -B -c 'import fitz, fontTools, PIL, lxml.etree, Xlib' || ((${#missing[@]})); then
    echo "缺少运行依赖 ${missing[*]}。请核对 README 中的 Ubuntu 软件包，再重跑。" >&2
    exit 2
fi
if [[ "${1:-}" != "--skip-base" ]]; then
    /usr/bin/python3 -B ../WPS字体/install.py install --offline
    /usr/bin/python3 -B ../WPS字体/install.py verify --offline
fi
/usr/bin/python3 -B install.py install --with-export
/usr/bin/python3 -B install.py verify
/usr/bin/python3 -B test_safety.py
/usr/bin/python3 -B selftest.py
echo "WPS 实际导出通过。请保存工作，完全退出旧 WPS 进程后重新打开。"
