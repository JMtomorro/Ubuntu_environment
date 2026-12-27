#!/usr/bin/python3
"""On-demand checked export. Only a saved local PPTX is opened in the isolated WPS process."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile

import fitz

from faces import ROOT, require
from layout import W5, A, P, R, compact, part, print_font, rels, text, xml
from selftest import render
from wps_pdf import allowed, execute, publish, stamp, writing


def export_profile(tmp, deck):
    # Keep the print/preview-only font in this process' temporary font directory.
    fonts = tmp / "print-fonts"
    fonts.mkdir(mode=0o700)
    with ZipFile(deck) as z:
        main = "ppt/presentation.xml"
        for item in xml(z, main).iter(P + "embeddedFont"):
            if item.find(P + "font").get("typeface") == W5:
                reg = item.find(P + "regular")
                require(reg is not None, "无法识别此嵌入字体")
                font = part(z, rels(z, main)[reg.get(R + "id")], 4_000_000)
                (fonts / "print.ttf").write_bytes(print_font(font))
                break
    config = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        / "fontconfig/conf.d"
    )
    pieces = [
        "<fontconfig><include>/etc/fonts/fonts.conf</include>",
        f"<dir>{escape(str(fonts))}</dir>",
    ]
    for name in ("65-officecommon-v1.conf", "78-hust-awards.conf"):
        pieces.append(
            f'<include ignore_missing="yes">{escape(str(config / name))}</include>'
        )
    pieces.append(
        f"<include>{escape(str(ROOT / 'compat.conf'))}</include></fontconfig>"
    )
    profile = tmp / "export.conf"
    profile.write_text("".join(pieces))
    return profile


def new_file(pdf, data, ppt, initial):
    with tempfile.NamedTemporaryFile(
        dir=pdf.parent, prefix=".wps-export-", suffix=".tmp", delete=False
    ) as out:
        path = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            require(stamp(ppt) == initial, "导出期间原稿发生变化")
            os.link(path, pdf)
        finally:
            path.unlink(missing_ok=True)


def entering_text(slide, width, height):
    # WPS can discard text whose initial position is outside the canvas.
    # If the final frame cannot be confirmed as text, leave the old PDF alone.
    shapes = {
        s.find(P + "nvSpPr/" + P + "cNvPr").get("id"): s
        for s in slide.findall("./" + P + "cSld/" + P + "spTree/" + P + "sp")
    }
    for move in slide.iter(P + "animMotion"):
        for target in move.iter(P + "spTgt"):
            sp = shapes.get(target.get("spid"))
            if sp is None or not compact(text(sp)):
                continue
            transform = sp.find(P + "spPr/" + A + "xfrm")
            if transform is None:
                continue
            off = transform.find(A + "off")
            ext = transform.find(A + "ext")
            if off is None or ext is None:
                continue
            x, y = (int(off.get(k)) / 12700 for k in ("x", "y"))
            w, h = (int(ext.get(k)) / 12700 for k in ("cx", "cy"))
            if x >= width or y >= height or x + w <= 0 or y + h <= 0:
                yield compact(text(sp))


def export(ppt, replace=False):
    require(
        ppt.suffix.lower() == ".pptx" and not ppt.name.startswith(("~", ".~")),
        "请选择一份已保存的本地 .pptx",
    )
    initial = stamp(ppt)
    require(0 < initial[2] <= 900_000_000, "原稿大小超出范围")
    pdf = ppt.with_suffix(".pdf")
    require(not pdf.is_symlink(), "跳过符号链接")
    prev = None
    if pdf.exists():
        require(replace, "已有同名 PDF，确认可覆盖时使用 --replace")
        prev = stamp(pdf)
        require(prev[2] <= 300_000_000 and not writing(pdf), "PDF 正在写入或过大")
        old = pdf.read_bytes()
        with fitz.open(stream=old, filetype="pdf") as previous:
            allowed(previous)
    with ZipFile(ppt) as z:
        require(
            not any(n.lower().endswith("vbaproject.bin") for n in z.namelist()),
            "请使用不含宏的 PPTX",
        )
        main = "ppt/presentation.xml"
        pres = xml(z, main)
        paths = rels(z, main)
        slides = [paths[r.get(R + "id")] for r in pres.find(P + "sldIdLst")]
        require(0 < len(slides) <= 500, "页数不在支持范围")
        visible = sum(xml(z, s).get("show") not in ("0", "false") for s in slides)
        require(visible == len(slides), "含隐藏页，请在 WPS 里手动选择导出范围")
        size = pres.find(P + "sldSz")
        width, height = [int(size.get(k)) / 12700 for k in ("cx", "cy")]
        animated = [
            (i, list(entering_text(xml(z, key), width, height)))
            for i, key in enumerate(slides)
        ]
        for name in z.namelist():
            if name.startswith("ppt/") and name.endswith(".rels"):
                for rel in xml(z, name):
                    if rel.get("TargetMode") == "External":
                        require(
                            rel.get("Type", "").endswith("/hyperlink"),
                            "含外链素材，请在 WPS 中核对后导出",
                        )
    require(
        shutil.disk_usage(tempfile.gettempdir()).free > 2 * initial[2] + 100_000_000,
        "临时目录空间不足",
    )
    with tempfile.TemporaryDirectory(prefix="wps-export-") as folder:
        result = render(Path(folder), ppt)
        require(stamp(ppt) == initial, "导出期间原稿发生变化")
        with fitz.open(result) as raw:
            require(
                len(raw) == visible
                and all(
                    abs(p.rect.width - width) < 0.3
                    and abs(p.rect.height - height) < 0.3
                    for p in raw
                ),
                "PDF 页数或页面大小不匹配",
            )
        require(execute(result, "repair", layout=True) == 0, "校验失败，请检查日志")
        with fitz.open(result) as checked:
            for i, expected in animated:
                if expected:
                    content = compact(checked[i].get_text())
                    require(
                        all(item in content for item in expected),
                        f"第 {i + 1} 页有画外动画文字，无法确认其在 PDF 中完整呈现，请核对静态版式",
                    )
        data = result.read_bytes()
        if prev is not None:
            require(
                publish(pdf, data, old, prev, initial, ppt),
                "导出期间 PDF 或 PPTX 发生变化，未覆盖",
            )
        else:
            new_file(pdf, data, ppt, initial)
    print(f"已生成  {pdf}")
    return pdf


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pptx", type=Path, nargs="*")
    ap.add_argument(
        "--replace", action="store_true", help="允许覆盖同名且未二次编辑的 WPS 演示 PDF"
    )
    ap.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.desktop and not args.pptx:
        args.pptx = [
            Path(s)
            for s in os.environ.get(
                "NAUTILUS_SCRIPT_SELECTED_FILE_PATHS", ""
            ).splitlines()
            if s
        ]

    def tell(msg):
        print(msg, flush=True)
        if args.desktop and shutil.which("notify-send"):
            try:
                subprocess.run(
                    ["/usr/bin/notify-send", "-a", "WPS", "WPS 校验导出", msg],
                    timeout=4,
                    check=False,
                    stderr=subprocess.DEVNULL,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass

    try:
        require(len(args.pptx) == 1, "一次请选择一份已保存的本地 PPTX")
        if args.desktop:
            tell("正在导出磁盘上已保存的内容，请稍候。")
        path = export(args.pptx[0].absolute(), args.replace)
        if args.desktop:
            tell(f"校验通过，已写入 {path.name}")
    except Exception as e:
        tell(f"导出未完成  {str(e)[:360]}")
        raise SystemExit(1) from None
