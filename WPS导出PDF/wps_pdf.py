#!/usr/bin/python3
"""Check PDF rendering and repair a validated, newly exported WPS Presentation PDF in place."""

import argparse
import io
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import fitz
from fontTools.cffLib import CFFFontSet
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont

from faces import DATA, FACES, ROOT, compat_name, digest, require, source_files
from layout import compact, missing_list, ref, restore_awards, split_honors


def reference(ps):
    # The installed TTF has the same glyph IDs (checked during install). Otherwise
    # use the pinned original, either locally installed or from the split archive.
    path = ROOT / "faces" / (compat_name(ps) + ".ttf")
    manifest = ROOT / "manifest.json"
    if path.is_file() and manifest.is_file():
        expected = json.loads(manifest.read_text())["files"].get(
            str(path.relative_to(DATA))
        )
        data = path.read_bytes()
        require(digest(data) == expected, "已安装字型校验失败，请检查安装记录")
        return io.BytesIO(data)
    return io.BytesIO(next(source_files([ps]))[1])


def repair_fonts(doc):
    # WPS writes raw CID CFF under FontFile2 and paints GIDs as if they were CIDs.
    pages = {}
    for page in doc:
        for n, _, kind, base, _, enc in page.get_fonts():
            if base.split("+")[-1] in FACES and kind == "Type0" and enc == "Identity-H":
                pages.setdefault((n, base.split("+")[-1]), set()).add(page.number)
    changed = set()
    for (n, ps), used in pages.items():
        arr = doc.xref_get_key(n, "DescendantFonts")[1]
        match = re.fullmatch(r"\[\s*(\d+) 0 R\s*\]", arr)
        require(match, "Unexpected descendant array")
        cid = int(match[1])
        if doc.xref_get_key(cid, "Subtype")[1] != "/CIDFontType2":
            continue
        desc = ref(doc, cid, "FontDescriptor")
        if doc.xref_get_key(desc, "FontFile2")[0] != "xref":
            continue
        fil = ref(doc, desc, "FontFile2")
        raw = bytearray(doc.xref_stream(fil))
        if raw[:3] != b"\x01\x00\x04":
            continue
        require(
            doc.xref_get_key(cid, "CIDToGIDMap")[1] in ("null", "/Identity"),
            "Unexpected CID mapping",
        )
        cff = CFFFontSet()
        cff.decompile(io.BytesIO(raw), None)
        require(cff.fontNames == [ps], "CFF name differs")
        face = cff[ps]
        offset = face.rawDict["charset"]
        count = len(face.charset) - 1
        require(
            face.ROS == ("Adobe", "Identity", 0)
            and raw[offset] == 0
            and offset + 1 + 2 * count == face.rawDict["FDSelect"],
            "Unknown CFF layout",
        )
        mapping = doc.xref_stream(ref(doc, n, "ToUnicode")).decode("ascii")
        entries = re.findall(r"(\d+)\s+beginbfchar(.*?)endbfchar", mapping, re.DOTALL)
        require(
            entries and "beginbfrange" not in mapping, "Unknown WPS character mapping"
        )
        # Confirm character codes against the local full source font, not a fixed page or string.
        with TTFont(reference(ps), lazy=True) as full:
            cmap = full.getBestCmap()
            for num, chunk in entries:
                codes = re.findall(r"<([0-9a-fA-F]{4})>\s*<([0-9a-fA-F]+)>", chunk)
                require(len(codes) == int(num), "Incomplete text mapping")
                for code, ucs in codes:
                    gid = int(code, 16)
                    ch = bytes.fromhex(ucs).decode("utf-16-be")
                    require(
                        0 < gid <= count
                        and len(ch) == 1
                        and ord(ch) in cmap
                        and full.getGlyphID(cmap[ord(ch)]) == gid,
                        "Unknown WPS glyph order",
                    )
                    glyph = face.CharStrings[face.charset[gid]]
                    pen = BoundsPen(None)
                    glyph.draw(pen)
                    require(ch.isspace() or pen.bounds, "Missing glyph outlines")
        # Only change the CID index. Original outlines, advances, colors and text streams stay intact.
        raw[offset + 1 : offset + 1 + 2 * count] = struct.pack(
            ">" + str(count) + "H", *range(1, count + 1)
        )
        doc.update_stream(fil, bytes(raw), compress=True)
        for obj, key, val in [
            (fil, "Subtype", "/CIDFontType0C"),
            (fil, "Length1", "null"),
            (desc, "FontFile2", "null"),
            (desc, "FontFile3", f"{fil} 0 R"),
            (cid, "Subtype", "/CIDFontType0"),
            (cid, "CIDToGIDMap", "null"),
        ]:
            doc.xref_set_key(obj, key, val)
        changed.update(used)
    return changed


def stamp(f):
    st = f.lstat()
    require(
        stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1,
        "Not a plain local file",
    )
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def writing(path):
    check = subprocess.run(
        ["/usr/bin/lsof", "-nP", "-Fa", "--", str(path)],
        capture_output=True,
        timeout=5,
        check=False,
    )
    require(check.returncode in (0, 1), "Cannot verify file state")
    return any(line in (b"aw", b"au") for line in check.stdout.splitlines())


def publish(pdf, src, original, st, ppt_st, ppt=None):
    # The input must still be exactly what was validated. Never truncate an open PDF.
    with tempfile.NamedTemporaryFile(
        dir=pdf.parent, prefix=".wps-check-", suffix=".tmp", delete=False
    ) as out:
        tmp = Path(out.name)
        try:
            out.write(src)
            out.flush()
            shutil.copystat(pdf, tmp, follow_symlinks=False)
            os.utime(tmp, None)
            os.fsync(out.fileno())
            if writing(pdf) or (
                ppt_st and (stamp(ppt or pdf.with_suffix(".pptx")) != ppt_st)
            ):
                return False
            if pdf.read_bytes() != original or stamp(pdf) != st:
                return False
            os.replace(tmp, pdf)
            fd = os.open(pdf.parent, os.O_DIRECTORY | os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            return True
        finally:
            tmp.unlink(missing_ok=True)


def numbers(page_ids):
    return "、".join(str(i + 1) for i in sorted(page_ids))


def report(data):
    """Independent structural, font, page painting and template diagnostics."""
    errors = []
    with tempfile.TemporaryDirectory(prefix="wps-qa-") as work:
        f = Path(work) / "test.pdf"
        f.write_bytes(data)
        for cmd in (
            ["qpdf", "--check", f],
            ["pdffonts", f],
            ["pdftoppm", "-scale-to", "640", f],
        ):
            run = subprocess.run(
                cmd,
                timeout=120,
                env={**os.environ, "LC_ALL": "C"},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE if cmd[0] == "pdffonts" else subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            if run.returncode or run.stderr:
                errors.append(
                    cmd[0]
                    + "  "
                    + " / ".join(
                        dict.fromkeys(
                            run.stderr.decode(errors="replace").strip().splitlines()
                        )
                    )[:300]
                )
            if cmd[0] == "pdffonts" and run.stdout:
                unembedded = [
                    line.split()[0].decode(errors="replace")
                    for line in run.stdout.splitlines()[2:]
                    if len(line.split()) >= 6 and line.split()[-5] == b"no"
                ]
                if unembedded:
                    errors.append("存在未嵌入的字体  " + ", ".join(unembedded[:5]))
    fitz.TOOLS.mupdf_warnings()
    with fitz.open(stream=data, filetype="pdf") as doc:
        require(
            len(doc) > 0 and not doc.is_repaired and not doc.needs_pass,
            "PDF 不完整或需要密码",
        )
        bad = []
        for page in doc:
            scale = 640 / max(page.rect.width, page.rect.height)
            page.get_pixmap(matrix=fitz.Matrix(scale, scale))
            warnings = fitz.TOOLS.mupdf_warnings()
            if warnings:
                bad.append(page.number)
        if bad:
            errors.append(f"MuPDF 渲染警告，第 {numbers(bad)} 页")
        if doc.metadata.get("creator") in ("WPS 演示", "WPS Presentation"):
            hits = split_honors(doc)
            if hits:
                errors.append(f"标题与首行图文重叠，第 {numbers(hits)} 页")
            idx = missing_list(doc)
            if idx is not None:
                errors.append(
                    f"深色拼图上未见文字，需确认是否有画外动画，第 {idx + 1} 页"
                )
        return len(doc), errors


def allowed(doc):
    require(
        not doc.needs_pass
        and not doc.is_repaired
        and doc.version_count == 1
        and doc.get_sigflags() <= 0
        and doc.metadata.get("creator") in ("WPS 演示", "WPS Presentation")
        and not doc.metadata.get("encryption")
        and doc.metadata.get("creationDate") == doc.metadata.get("modDate")
        and not any(p.first_annot or p.first_widget for p in doc),
        "只接受刚由 WPS 演示导出的无密码、无签名、无批注且未二次修改的 PDF",
    )


def repair(pdf, data, st, layout):
    with fitz.open(stream=data, filetype="pdf") as doc:
        allowed(doc)
        fonts = repair_fonts(doc)
        hits = split_honors(doc)
        idx = missing_list(doc)
        words = ""
        ppt_st = None
        changed = fonts | hits
        if hits or idx is not None:
            require(
                layout,
                "检测到特殊静态版式。请先保存并导出同名 PPTX，核实后用 repair --layout",
            )
            ppt = pdf.with_suffix(".pptx")
            ppt_st = stamp(ppt)
            require(ppt_st[3] <= st[3], "PPTX 更新过，请先重新导出 PDF")
            require(split_honors(doc, apply=True, ppt=ppt) == hits, "标题结构已变化")
            if idx is not None:
                words = restore_awards(doc, idx, ppt)
                changed.add(idx)
        if not changed:
            return set()
        output = doc.tobytes(garbage=0, deflate=True)
        with fitz.open(stream=output, filetype="pdf") as candidate:
            require(
                len(doc) == len(candidate) and not candidate.is_repaired,
                "PDF 结构或页数异常",
            )
            for i, p in enumerate(candidate):
                require(doc[i].rect == p.rect, "页面尺寸改变")
                if i == idx:
                    require(
                        compact(p.get_text()) == compact(words),
                        "恢复文字与已保存的 PPTX 不同",
                    )
                elif i in changed:
                    require(
                        p.get_text().strip()
                        and compact(p.get_text()) == compact(doc[i].get_text()),
                        "页面文字改变",
                    )
    _, errors = report(output)
    require(not errors, "验证未通过，保留原文件。" + "  ".join(errors))
    require(
        publish(pdf, output, data, st, ppt_st), "文件正被写入或已变化，本次没有替换"
    )
    return changed


def execute(pdf, action="check", layout=False):
    require(pdf.suffix.lower() == ".pdf", "只接受本地 PDF 文件")
    if action == "repair":
        st = stamp(pdf)
        require(1024 <= st[2] <= 300_000_000, "文件大小超出修复范围")
        time.sleep(0.45)
        require(stamp(pdf) == st and not writing(pdf), "请等 PDF 完全写入再运行")
    data = pdf.read_bytes()
    require(b"%%EOF" in data[-1024:], "PDF 不完整")
    if action == "repair":
        require(stamp(pdf) == st, "读取期间文件发生变化")
        changed = repair(pdf, data, st, layout)
        if changed:
            print(f"已验证并原位修复第 {numbers(changed)} 页。")
            return 0
    count, errors = report(data)
    if errors:
        print(f"{count} 页，发现以下情况", file=sys.stderr)
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print(f"{count} 页通过结构、字体与双渲染检查，未改写文件。")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "repair"])
    parser.add_argument("pdf", type=Path)
    parser.add_argument(
        "--layout",
        action="store_true",
        help="允许读取同名已保存 PPTX，限下述两类已验证的静态版式",
    )
    args = parser.parse_args()
    if args.action == "check" and args.layout:
        parser.error("--layout 仅用于 repair")
    try:
        sys.exit(execute(args.pdf.absolute(), args.action, args.layout))
    except Exception as exc:
        parser.exit(2, f"未完成  {type(exc).__name__}  {str(exc)[:450]}\n")
