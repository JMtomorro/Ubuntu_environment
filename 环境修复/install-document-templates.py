#!/usr/bin/env python3
"""为当前用户的 GNOME 文件管理器补齐三种文档模板，不覆盖已有文件。"""

import os
import subprocess
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile


def templates_dir():
    raw = subprocess.check_output(["xdg-user-dir", "TEMPLATES"], text=True).rstrip("\n")
    folder = Path(raw)
    if not folder.is_absolute() or folder.resolve() in (Path.home().resolve(), Path("/")):
        raise SystemExit("模板目录未启用，请先检查 xdg-user-dir TEMPLATES。")
    return folder


def blank_word():
    try:
        from docx import Document
        from docx.shared import Mm
    except ImportError:
        raise SystemExit("缺少 python-docx，请安装 python3-docx 后用 /usr/bin/python3 运行。") from None

    document = Document()
    document.add_paragraph()
    page = document.sections[0]
    page.page_width, page.page_height = Mm(210), Mm(297)
    props = document.core_properties
    props.author = props.last_modified_by = props.comments = ""
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def install():
    folder = templates_dir()
    print(f"模板目录 {folder}")
    # 本机 GIO 将零字节文件判为 application/x-zerosize。一个换行即可保留空白外观。
    entries = {"Markdown 文档.md": b"\n", "纯文本.txt": b"\n", "Word 文档.docx": None}
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in entries.items():
        target = folder / name
        if os.path.lexists(target):
            print(f"保留已有项 {name}")
            continue
        if data is None:
            data = blank_word()
        # 同目录写完后才发布模板；即使并发运行也不会覆盖新出现的文件或符号链接。
        with NamedTemporaryFile(dir=folder, prefix=".template-") as temp:
            temp.write(data)
            temp.flush()
            try:
                os.link(temp.name, target)
            except FileExistsError:
                print(f"保留已有项 {name}")
            else:
                print(f"已添加 {name}")


if __name__ == "__main__":
    try:
        install()
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"配置未完成，请检查 xdg-user-dirs、模板目录和写入权限。{error}") from None
