#!/usr/bin/env bash
# Install on the laptop only. No network or clipboard access.
set -euo pipefail
umask 077
export LC_ALL=C
if [[ $# != 1 || ! $1 =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]]; then
    echo "用法：bash install-clip3.sh <已配置的 SSH 别名>" >&2
    exit 2
fi
src="$(cd -- "$(dirname -- "$0")" && pwd)/to3"
bin="$HOME/.local/bin"
mkdir -p -- "$bin"
for name in to3 from3; do
    if [[ -e "$bin/$name" || -L "$bin/$name" ]]; then
        echo "$bin/$name 已存在，已保留原命令。升级步骤见双机协作说明。" >&2
        exit 1
    fi
done
stage=$(mktemp -d "$bin/.clip3-XXXXXXXX")
trap 'rm -f -- "$stage/to3"; rmdir -- "$stage"' EXIT
sed "s/^HOST = \"\" .*/HOST = \"$1\"/" "$src" > "$stage/to3"
grep -Fxq "HOST = \"$1\"" "$stage/to3"
chmod 700 "$stage/to3"
"$stage/to3" --help >/dev/null
ln -T -- "$stage/to3" "$bin/to3"
if ! ln -sT -- to3 "$bin/from3"; then
    rm -- "$bin/to3"
    exit 1
fi
echo "已安装 $bin/to3 和 $bin/from3，目标 SSH 别名为 $1。"
