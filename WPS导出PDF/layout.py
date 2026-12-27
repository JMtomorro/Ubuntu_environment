"""Explicit, narrow recovery for two WPS static layouts. Never write the PPTX."""

import hashlib
import io
import posixpath
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from zipfile import ZipFile

import fitz
from fontTools.ttLib import TTFont
from lxml import etree as ET
from PIL import Image, ImageChops, ImageStat

from faces import DATA, ROOT, require

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
W5 = "华康行楷体 W5"
W5_PAIRS = {
    "6cd8f39dfec122eea4b2dad6b8f495c7d3e6949667c0929e04a124237a1e6e48": "d74660122d216017989f25fbd3c266489e4981fe4b6443f24ef2834892d7a724",
    "53c8130db6226d3b7834c63d0584211f530e1d75fc001ed17a20e35b4fb135eb": "709a98111d95f1360a5bba41162b83b5462900eae0d6385218b7dbc81079f8d7",
}


def compact(t):
    return "".join(t.split())


def text(el):
    return "".join(t.text or "" for t in el.iter(A + "t"))


def ref(doc, n, key):
    kind, v = doc.xref_get_key(n, key)
    require(kind == "xref", "Font reference has changed: " + key)
    return int(v.split()[0])


def part(z, p, limit=3_000_000):
    require(
        p.startswith("ppt/") and z.getinfo(p).file_size <= limit, "Unexpected PPT part"
    )
    return z.read(p)


def xml(z, p):
    return ET.fromstring(
        part(z, p), parser=ET.XMLParser(resolve_entities=False, no_network=True)
    )


def rels(z, p):
    here, name = posixpath.split(p)
    return {
        r.get("Id"): posixpath.normpath(posixpath.join(here, r.get("Target"))).lstrip(
            "/"
        )
        for r in xml(z, here + "/_rels/" + name + ".rels")
        if r.get("TargetMode") != "External"
    }


def print_font(data):

    known = W5_PAIRS.get(hashlib.sha256(data).hexdigest())
    require(known, "New embedded font needs review")
    with tempfile.TemporaryDirectory(prefix="wps-subset-") as tmp:
        src = Path(tmp) / "font.eot"
        dst = Path(tmp) / "font.ttf"
        src.write_bytes(data)
        tool = Path(shutil.which("eot2ttf") or ROOT / "bin/eot2ttf")
        if not tool.is_file():
            tool = DATA / "answer-presentation" / "eot2ttf"
        require(tool.is_file(), "此版式需要 Ubuntu 的 eot2ttf 包")
        subprocess.run(
            [tool, src, dst],
            env={"LD_LIBRARY_PATH": str(tool.parent)}
            if tool.parent in (DATA / "answer-presentation", ROOT / "bin")
            else {},
            check=True,
            timeout=15,
            stderr=subprocess.DEVNULL,
        )
        face = dst.read_bytes()
    require(hashlib.sha256(face).hexdigest() == known, "Font conversion failed")
    with TTFont(io.BytesIO(face)) as original:
        require(not original["OS/2"].fsType & 0x302, "Font cannot be embedded")
    return face


def subset_w5(data, words):
    from fontTools import subset

    f = TTFont(io.BytesIO(print_font(data)))
    require(
        set(map(ord, words)) <= f.getBestCmap().keys(),
        "Font cannot be embedded or lacks characters",
    )
    opt = subset.Options()
    opt.drop_tables.append("mort")
    sub = subset.Subsetter(options=opt)
    sub.populate(text=words)
    sub.subset(f)
    tag = "".join(chr(65 + x % 26) for x in hashlib.sha256(words.encode()).digest()[:6])
    ps = tag + "+" + f["name"].getDebugName(6)
    for rec in f["name"].names:
        if rec.nameID == 6:
            rec.string = ps.encode(rec.getEncoding())
    out = io.BytesIO()
    f.save(out)
    return out.getvalue(), ps


def award_position(page, sp, motion):
    geom = sp.find(P + "spPr/" + A + "xfrm")
    x, y = (int(geom[0].get(axis)) / 12700 for axis in ["x", "y"])
    w, h = (int(geom[1].get(axis)) / 12700 for axis in ["cx", "cy"])
    path = motion.get("path", "").split()
    require(
        motion.get("origin") == "layout"
        and path[0::3][:2] == ["M", "L"]
        and len(path) in (6, 7),
        "Animation path has changed",
    )
    x += float(path[4]) * page.rect.width
    end = y + float(path[5]) * page.rect.height
    require(
        y >= page.rect.height
        and 0 <= end < page.rect.height
        and 0 <= x
        and x + w <= page.rect.width + 1,
        "Unexpected animation coordinates",
    )
    return x, end, w, h


def add_awards(doc, page, sp, motion, eot, texture):
    x, top, w, _h = award_position(page, sp, motion)
    raw, ps = subset_w5(eot, text(sp))
    face = TTFont(io.BytesIO(raw))
    cmap = face.getBestCmap()

    def width(run, pt, extra):
        return sum(
            face["hmtx"][cmap[ord(c)]][0] * pt / face["head"].unitsPerEm + extra
            for c in run
        )

    def hexrun(run):
        return "".join(f"{face.getGlyphID(cmap[ord(c)]):04X}" for c in run)

    lines = []
    cursor = top + 3.6
    # Text box margin, font, leading, tracking and highlighted runs come from the saved slide.
    for p in sp.find(P + "txBody").findall(A + "p"):
        if not text(p):
            continue
        pp = p.find(A + "pPr")
        require(
            pp.get("algn") == "ctr" and pp.get("indent", "0") == "0",
            "List alignment changed",
        )
        center = x + w / 2 + int(pp.get("marL", 0)) / 25400
        advance = int(pp.find(".//" + A + "spcPts").get("val")) / 100
        cursor += advance
        runs = []
        for r in p.iter(A + "r"):
            if not text(r):
                continue
            style = r.find(A + "rPr")
            require(style.find(A + "ea").get("typeface") == W5, "List font changed")
            attrs = (
                style.find(A + "blipFill") is not None,
                int(style.get("sz")) / 100,
                int(style.get("spc", "0")) / 100,
            )
            if runs and runs[-1][1] == attrs:
                runs[-1] = (runs[-1][0] + text(r), attrs)
            else:
                runs.append((text(r), attrs))
        require(
            runs and "".join(run for run, _ in runs) == text(p), "List fields changed"
        )
        line_width = (
            sum(width(run, pt, extra) for run, (_, pt, extra) in runs) - runs[-1][1][2]
        )
        left = center - line_width / 2
        baseline = page.rect.height - cursor + 5.5
        require(
            left >= x
            and left + line_width <= x + w
            and baseline > 6
            and all(0 < pt <= advance for _, (_, pt, _) in runs),
            "List no longer fits",
        )
        for run, (gold, pt, extra) in runs:
            span = width(run, pt, extra)
            color = "1 0.882 0.56" if gold else "1 1 1"
            lines.append(
                f"q BT /Awards {pt} Tf {extra} Tc {color} rg {4 if gold else 0} Tr "
                f"1 0 0 1 {left:.3f} {baseline:.3f} Tm <{hexrun(run)}> Tj ET"
            )
            if gold:
                lines.append(
                    f"{span + 5:.3f} 0 0 {pt + 6:.3f} {left - 2:.3f} {baseline - 6:.3f} cm /AwardGold Do"
                )
            lines.append("Q")
            left += span
    require(lines, "Empty list")
    with Image.open(io.BytesIO(texture)) as im:
        require(im.width * im.height <= 4_500_000, "Large text fill")
    pix = fitz.Pixmap(texture)
    if pix.alpha:
        pix = fitz.Pixmap(pix, 0)
    require(pix.n == 3 and pix.width * pix.height <= 4500000, "Unknown text fill")
    base = page.get_contents()
    font = page.insert_font(fontname="Awards", fontbuffer=raw)
    cid = int(re.search(r"(\d+) 0 R", doc.xref_get_key(font, "DescendantFonts")[1])[1])
    doc.xref_set_key(font, "BaseFont", "/" + ps)
    doc.xref_set_key(cid, "BaseFont", "/" + ps)
    doc.xref_set_key(cid, "CIDToGIDMap", "/Identity")
    doc.xref_set_key(ref(doc, cid, "FontDescriptor"), "FontName", "/" + ps)
    img = doc.get_new_xref()
    doc.update_object(
        img,
        f"<< /Type /XObject /Subtype /Image /Width {pix.width} /Height {pix.height} "
        "/ColorSpace /DeviceRGB /BitsPerComponent 8 /Interpolate true >>",
    )
    doc.update_stream(img, pix.samples, compress=True)
    doc.xref_set_key(page.xref, "Resources/XObject/AwardGold", f"{img} 0 R")
    extra = doc.get_new_xref()
    doc.update_object(extra, "<<>>")
    doc.update_stream(extra, ("\n" + "\n".join(lines) + "\n").encode())
    doc.xref_set_key(
        page.xref, "Contents", "[" + " ".join(f"{r} 0 R" for r in base + [extra]) + "]"
    )


def missing_list(doc):
    # Only the certificate collage with a final dark mask, no printed text or artwork above it.
    candidates = []
    for page in doc:
        if len(page.get_images()) < 25 or page.get_fonts() or page.get_text().strip():
            continue
        log = page.get_bboxlog()
        if (
            not log
            or log[-1][0] != "fill-path"
            or sum(op == "fill-image" for op, _ in log) < 25
        ):
            continue
        mask = page.get_drawings()[-1]
        if (
            mask.get("fill") == (0.0, 0.0, 0.0)
            and 0.7 < mask["fill_opacity"] < 0.95
            and mask["rect"].contains(page.rect)
        ):
            candidates.append(page.number)
    require(len(candidates) < 2, "Multiple dark collages")
    return candidates[0] if candidates else None


def compare_background(z, path, slide, page):
    # Check the matching saved source even if another deck has the same page count.
    pictures = list(slide.iter(P + "pic"))
    links = rels(z, path)
    images = page.get_images()

    def preview(data):
        with Image.open(io.BytesIO(data)) as im:
            require(im.width * im.height <= 20_000_000, "Image exceeds layout limit")
            return im.convert("RGB").resize((32, 32))

    for i in (
        0,
        len(images) // 4,
        len(images) // 2,
        3 * len(images) // 4,
        len(images) - 1,
    ):
        blip = pictures[i].find(P + "blipFill/" + A + "blip")
        require(blip is not None, "Unsupported background")
        original = preview(part(z, links[blip.get(R + "embed")], 20_000_000))
        exported = preview(page.parent.extract_image(images[i][0])["image"])
        difference = ImageStat.Stat(ImageChops.difference(original, exported)).mean
        require(max(difference) < 6, "PPTX and PDF pictures do not match")


def restore_awards(doc, idx, ppt):
    page = doc[idx]
    with ZipFile(ppt) as z:
        main = "ppt/presentation.xml"
        pres = xml(z, main)
        size = pres.find(P + "sldSz")
        require(
            abs(int(size.get("cx")) / 12700 - page.rect.width) < 0.1
            and abs(int(size.get("cy")) / 12700 - page.rect.height) < 0.1,
            "Slide scale differs",
        )
        paths = rels(z, main)
        entries = [paths[r.get(R + "id")] for r in pres.find(P + "sldIdLst")]
        if len(entries) != len(doc):
            entries = [
                key for key in entries if xml(z, key).get("show") not in ("0", "false")
            ]
        require(len(entries) == len(doc), "Export scope differs from the saved slides")
        path = entries[idx]
        slide = xml(z, path)
        require(
            len(list(slide.iter(P + "pic"))) == len(page.get_images()),
            "Collage differs from PPT",
        )
        compare_background(z, path, slide, page)
        choices = [s for s in slide.iter(P + "sp") if text(s).strip()]
        require(
            len(choices) == 1
            and len(choices[0].findall(".//" + A + "p")) >= 5
            and choices[0].find(".//" + A + "blipFill/" + A + "blip") is not None
            and len(text(choices[0])) >= 80,
            "Not the expected awards list",
        )
        sp = choices[0]
        sid = sp.find(P + "nvSpPr/" + P + "cNvPr").get("id")
        moves = [
            m
            for m in slide.iter(P + "animMotion")
            if any(t.get("spid") == sid for t in m.iter(P + "spTgt"))
        ]
        require(len(moves) == 1, "No unique move for list")
        fid = next(
            el.find(P + "regular").get(R + "id")
            for el in pres.iter(P + "embeddedFont")
            if el.find(P + "font").get("typeface") == W5
        )
        embed = sp.find(".//" + A + "blipFill/" + A + "blip").get(R + "embed")
        asset = part(z, rels(z, path)[embed], 6_000_000)
        add_awards(doc, page, sp, moves[0], part(z, paths[fid]), asset)
        return text(sp)


def split_honors(doc, *, apply=False, ppt=None):
    # Static WPS exports draw the animated honor rows as small transparent image runs.
    # Adjust their y origins only for a real collision with a single white header.
    changed = set()
    for p in doc:
        if (
            p.rect != fitz.Rect(0, 0, 960, 540)
            or len(p.get_contents()) != 1
            or len(p.get_images()) < 30
        ):
            continue
        spans = [
            s
            for b in p.get_text("dict", flags=0)["blocks"]
            for line in b["lines"]
            for s in line["spans"]
            if s["text"].strip()
        ]
        if (
            len(spans) != 1
            or spans[0]["color"] != 0xFFFFFF
            or not 25 <= spans[0]["size"] <= 42
        ):
            continue
        header = fitz.Rect(spans[0]["bbox"])
        if not (0 < header.y0 < header.y1 < 78 and header.x0 > 0 and header.x1 < 960):
            continue
        n = p.get_contents()[0]
        stream = doc.xref_stream(n)
        title = list(
            re.finditer(rb"q\s+BT\s+[^\r\n]*?1 1 1 rg\s+.*?ET\s+Q", stream, re.DOTALL)
        )
        mask = re.search(
            rb"0 0 0 rg\s+q\s+/GS\d+ gs\s+0 0 960 539\.16 re\s+f\*\s+Q", stream
        )
        if len(title) != 1 or not mask or mask.start() < title[0].end():
            continue
        pattern = rb"q ([-.\d]+) 0 0 -([.\d]+) ([-.\d]+) ([-.\d]+) cm\s+/IM\d+ Do Q"
        images = list(re.compile(pattern).finditer(stream, mask.end()))
        if len(images) < 10 or float(images[0][2]) < 500:
            continue
        rows = []
        for m in images[1:]:
            w, h, x, b = map(float, m.groups())
            if not 15 < h < 43:
                break
            if not rows or abs(rows[-1][0][0] - b) > 10:
                rows.append([])
            rows[-1].append((b, b - h, x, x + w, m))
        if sum(map(len, rows)) != len(images) - 1 or not 8 <= len(rows) <= 11:
            continue
        if not any(
            header.intersects(fitz.Rect(left, u, right, v))
            for v, u, left, right, _ in rows[0]
        ):
            continue
        if not apply:
            changed.add(p.number)
            continue
        with ZipFile(ppt) as z:
            main = "ppt/presentation.xml"
            paths = rels(z, main)
            entries = [
                paths[r.get(R + "id")] for r in xml(z, main).find(P + "sldIdLst")
            ]
            if len(entries) != len(doc):
                entries = [
                    key
                    for key in entries
                    if xml(z, key).get("show") not in ("0", "false")
                ]
            require(len(entries) == len(doc), "Different slide count")
            slide = xml(z, entries[p.number])
            texts = [compact(text(s)) for s in slide.iter(P + "sp") if text(s).strip()]
            require(
                len(texts) == 2
                and compact(spans[0]["text"]) in texts
                and max(map(len, texts)) >= 50,
                "PPTX header differs",
            )
        heights = [max(v[0] for v in line) - min(v[1] for v in line) for line in rows]
        gap = (524 - 84 - sum(heights)) / (len(rows) - 1)
        require(gap >= 4, "Honor lines cannot fit")
        edits = [
            (title[0].start(), title[0].end(), b""),
            (images[0].end(), images[0].end(), b"\n" + title[0].group()),
        ]
        top = 84
        for line, ht in zip(rows, heights, strict=True):
            shift = top - min(v[1] for v in line)
            for b, _, _, _, m in line:
                edits.append((m.start(4), m.end(4), f"{b + shift:.3f}".encode()))
            top += ht + gap
        for start, end, replacement in sorted(edits, reverse=True):
            stream = stream[:start] + replacement + stream[end:]
        doc.update_stream(n, stream, compress=True)
        changed.add(p.number)
    return changed
