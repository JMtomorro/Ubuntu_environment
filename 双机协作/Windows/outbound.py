"""Pack a single explicit Ubuntu copy action for a Windows desktop."""

import hashlib
import io
import os
import re
import stat
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageOps

TEXT_LIMIT = 32 * 1024**2
IMAGE_LIMIT = 128 * 1024**2
FILE_LIMIT = 2 * 1024**3
FILES = (
    "x-special/gnome-copied-files",
    "x-special/nautilus-clipboard",
    "text/uri-list",
)
IMAGES = (
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/bmp",
    "image/gif",
    "image/tiff",
)
INVALID = re.compile(
    r'[\\:*?"<>|\x00-\x1f]|[. ]$|^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³]) *(?:\.|$)',
    re.IGNORECASE,
)


def clipboard():
    if not os.environ.get("WAYLAND_DISPLAY"):
        raise ValueError("请在 Ubuntu Wayland 桌面终端运行 towin。")

    def paste(*options):
        try:
            return subprocess.check_output(
                ["/usr/bin/wl-paste", *options], stderr=subprocess.DEVNULL, timeout=20
            )
        except subprocess.CalledProcessError:
            raise ValueError("剪贴板为空或格式不可用，请重新复制。") from None

    types = paste("--list-types").decode().splitlines()
    for mime in FILES:
        if mime in types:
            lines = paste("-n", "--type", mime).decode().rstrip("\0").splitlines()
            rows = [
                s
                for s in lines
                if s not in ("", "copy", "cut") and not s.startswith("#")
            ]
            if mime == "text/uri-list" and not any(
                s.lower().startswith("file:") for s in rows
            ):
                continue
            paths = []
            for s in rows:
                uri = urlsplit(s)
                if (
                    uri.scheme != "file"
                    or uri.netloc not in ("", "localhost")
                    or uri.query
                    or uri.fragment
                ):
                    raise ValueError("只支持本机文件，请先把远程文件下载到 Ubuntu。")
                p = Path(unquote(uri.path, errors="strict"))
                if (
                    not p.is_absolute()
                    or not p.name
                    or ".." in p.parts
                    or p in (Path.home(), Path("/home"))
                ):
                    raise ValueError("请选中具体文件或子文件夹。")
                paths.append(p)
            if not paths:
                raise ValueError("未找到可以发送的本地项目。")
            return "files", paths
    for mime in IMAGES:
        if mime in types:
            return "image", paste("-n", "--type", mime)
    if any(
        t.lower().startswith("text/plain") or t in ("UTF8_STRING", "STRING", "TEXT")
        for t in types
    ):
        return "text", paste("-n", "--type", "text")
    raise ValueError("请先复制文字、图片或文件管理器内的文件。")


def text_data(raw, exact):
    text = raw.decode("utf-8").replace("\r\n", "\n")
    if not exact:
        text = text.rstrip("\r\n")
    if not text or "\0" in text:
        raise ValueError("请复制非空且不含空字符的文本。")
    value = text.replace("\n", "\r\n").encode()
    if len(value) > TEXT_LIMIT:
        raise ValueError("文本超过 32 MiB，请改发文件。")
    return value


def png_data(raw):
    if len(raw) > IMAGE_LIMIT:
        raise ValueError("图片超过 128 MiB，请改发文件。")
    with Image.open(
        io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP", "BMP", "GIF", "TIFF"]
    ) as im:
        if im.width * im.height > 64000000:
            raise ValueError("图片超过 6400 万像素，请改发文件。")
        output = io.BytesIO()
        ImageOps.exif_transpose(im).convert("RGBA").save(output, format="PNG")
        if output.tell() > IMAGE_LIMIT:
            raise ValueError("PNG 超过 128 MiB，请改发文件。")
        return output.getvalue()


class ArchiveStream:
    """The ZIP starts after the PowerShell source in the same private temporary file."""

    def __init__(self, handle):
        self.handle = handle
        self.digest = hashlib.sha256()

    def write(self, buf):
        self.digest.update(buf)
        return self.handle.write(buf)

    def flush(self):
        self.handle.flush()


def add_paths(archive, paths):
    seen = set()
    total = 0

    def add(path, parent):
        nonlocal total
        if INVALID.search(path.name) or len(path.name.encode("utf-16le")) > 510:
            raise ValueError(f"Windows 不支持这个名称，请重命名后重试：{path.name!r}")
        name = parent + path.name
        key = name.casefold()
        if key in seen:
            raise ValueError(
                "Windows 下存在同名项目（含大小写差异），请重命名或分批复制。"
            )
        seen.add(key)
        if len(seen) > 10000:
            raise ValueError("每批最多 10000 个文件及目录。")
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            archive.writestr(name + "/", b"")
            for child in sorted(path.iterdir()):
                add(child, name + "/")
        elif stat.S_ISREG(info.st_mode):
            total += info.st_size
            if total > FILE_LIMIT:
                raise ValueError("单批文件超过 2 GiB，请分批复制。")
            with os.fdopen(
                os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
            ) as file:
                opened = os.fstat(file.fileno())
                if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(
                    info, opened
                ):
                    raise ValueError("文件在传输前发生变化，请重新复制。")
                with archive.open(
                    name, "w", force_zip64=info.st_size >= 2**31 - 1
                ) as out:
                    remaining = info.st_size
                    while remaining:
                        block = file.read(min(remaining, 1024**2))
                        if not block:
                            raise ValueError("文件在打包时被截断。")
                        out.write(block)
                        remaining -= len(block)
                    if (
                        file.read(1)
                        or os.fstat(file.fileno()).st_mtime_ns != info.st_mtime_ns
                    ):
                        raise ValueError("文件在打包时发生变化，请重新复制。")
        else:
            raise ValueError(f"请移除符号链接或特殊文件后重试：{path.name!r}")

    if not paths:
        raise ValueError("未选中文件。")
    for path in paths:
        if (
            not path.is_absolute()
            or path.resolve(strict=True) != path
            or path in (Path.home(), Path("/home"), Path("/"))
        ):
            raise ValueError("请在实际目录选择普通文件或子文件夹，避免符号链接。")
        add(path, "files/")


def package(handle, kind, value, exact=False):
    pos = handle.tell()
    stream = ArchiveStream(handle)
    with ZipFile(stream, "w", compression=ZIP_DEFLATED, compresslevel=1) as archive:
        if kind == "text":
            archive.writestr("text.utf8", text_data(value, exact))
        elif kind == "image":
            archive.writestr("image.png", png_data(value))
        elif kind == "files":
            add_paths(archive, value)
        else:
            raise ValueError("未知格式。")
    return handle.tell() - pos, stream.digest.hexdigest()


def samples(folder):
    yield "text", "towin 中文\nOK\n".encode()
    mem = io.BytesIO()
    image = Image.new("RGB", (2, 1))
    image.putdata([(255, 0, 0), (0, 0, 255)])
    image.save(mem, format="PNG")
    yield "image", mem.getvalue()
    sub = folder / "test 中文"
    (sub / "empty").mkdir(parents=True)
    (sub / "a #.bin").write_bytes(bytes([0, 255, 13, 10]))
    top = folder / "test.txt"
    top.write_bytes(b"hello")
    yield "files", [sub, top]
