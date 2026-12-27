"""Build three local WPS renderings from the exact licensed Source Han files in WPS字体."""

import hashlib
import io
import os
import tarfile
import tempfile
from pathlib import Path

from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable

DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
ROOT = DATA / "wps-pdf-compat"
ARCHIVE = Path(__file__).resolve().parent.parent / "WPS字体"
FACES = {
    "SourceHanSerifCN-Heavy": (
        "Source Han Serif CN Heavy",
        "思源宋体 CN Heavy",
        "f9d5be2a437281927676109e185d16646f5d73918ea301203f97296d06a3efd7",
    ),
    "SourceHanSerifCN-Light": (
        "Source Han Serif CN Light",
        "思源宋体 CN Light",
        "9223f53fa7841395a2bc6719067670156885d1246b9398799c6c82121eab1ec5",
    ),
    "SourceHanSansCN-Bold": (
        "Source Han Sans CN Bold",
        "思源黑体 CN Bold",
        "2938b2bda6dab76304c10fbc8c6665737d6132ed2c8764f6963e99d495998fe6",
    ),
}


def require(test, reason):
    if not test:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compat_name(ps):
    return ps.replace("SourceHan", "ExportCN")


def source_files(keys, archive=ARCHIVE):
    """Never extract the archive to disk. Only read allowlisted members with pinned hashes."""
    wanted = set(keys)
    require(wanted <= FACES.keys(), "未知字型")
    for ps in sorted(wanted):
        for folder in ("AnswerPresentation", "OfficePrior-v1/AnswerPresentation"):
            path = DATA / "fonts" / folder / (ps + ".otf")
            if path.is_file() and path.stat().st_size <= 32_000_000:
                data = path.read_bytes()
                if digest(data) == FACES[ps][2]:
                    yield ps, data
                    wanted.remove(ps)
                    break
    if not wanted:
        return
    members = {f"prior/AnswerPresentation/{ps}.otf": ps for ps in wanted}
    hashes = {
        line[66:]: line[:64]
        for line in (archive / "SHA256SUMS").read_text().splitlines()
        if len(line) > 66
    }
    with tempfile.TemporaryFile() as stream:
        for number in range(1, 7):
            name = f"字体包/Presentation.tar.xz.{number:03d}"
            part = archive / name
            require(
                part.is_file() and part.stat().st_size <= 5_600_000,
                f"分卷缺失或大小不符，请完整下载仓库 {name}",
            )
            data = part.read_bytes()
            require(digest(data) == hashes.get(name), f"分卷校验失败 {name}")
            stream.write(data)
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r|xz") as tf:
            for member in tf:
                if member.name not in members:
                    continue
                ps = members.pop(member.name)
                require(member.isfile() and member.size <= 32_000_000, "字体档案异常")
                data = tf.extractfile(member).read()
                require(digest(data) == FACES[ps][2], f"{ps} 源文件校验失败")
                yield ps, data
                if not members:
                    return
    require(not members, "档案中缺少原字体")


def metrics(font):
    order = font.getGlyphOrder()
    ids = {name: i for i, name in enumerate(order)}
    cmap = sorted((u, ids[g]) for u, g in font.getBestCmap().items())
    return (
        font["head"].unitsPerEm,
        len(order),
        cmap,
        [font["hmtx"][g][0] for g in order],
    )


def convert(ps, source, out):
    """Keep glyph indices and spacing. Convert cubic outlines to quadratic offline."""
    require(digest(source) == FACES[ps][2], "源字体不匹配")
    with TTFont(io.BytesIO(source), recalcTimestamp=False) as font:
        require(
            "CFF " in font
            and font["OS/2"].fsType == 0
            and font["name"].getDebugName(6) == ps,
            "字型或嵌入权限异常",
        )
        reference = metrics(font)
        order = font.getGlyphOrder()
        glyf = newTable("glyf")
        glyf.glyphOrder = order
        glyf.glyphs = {}
        cff = font["CFF "].cff[0]
        for name in order:
            pen = TTGlyphPen(None)
            cff.CharStrings[name].draw(
                Cu2QuPen(pen, max_err=0.6, reverse_direction=True)
            )
            glyf.glyphs[name] = pen.glyph()
        font["glyf"] = glyf
        font["loca"] = newTable("loca")
        font.sfntVersion = "\x00\x01\x00\x00"
        for key in ("CFF ", "VORG", "DSIG"):
            if key in font:
                del font[key]
        font["maxp"] = mp = newTable("maxp")
        mp.tableVersion = 0x00010000
        mp.numGlyphs = len(order)
        mp.maxZones = 1
        for key in (
            "maxTwilightPoints",
            "maxStorage",
            "maxFunctionDefs",
            "maxInstructionDefs",
            "maxStackElements",
            "maxSizeOfInstructions",
            "maxComponentElements",
            "maxComponentDepth",
        ):
            setattr(mp, key, 0)
        font["post"].formatType = 3.0
        # Keep license and author records. Use a new internal font name. Fontconfig
        # presents the original document aliases only to the selected WPS process.
        for rec in font["name"].names:
            if rec.nameID in (1, 3, 4, 6, 16, 21):
                rec.string = compat_name(ps).encode(rec.getEncoding())
            if rec.nameID in (2, 17, 22):
                rec.string = "Regular".encode(rec.getEncoding())
        font.save(out)
    with TTFont(out) as check:
        require(
            "glyf" in check and "CFF " not in check and metrics(check) == reference,
            f"{ps} 字形编号或字宽改变",
        )
        print(
            f"{ps}  已核对 {reference[1]} 个字形的字宽和 {len(reference[2])} 个字符的映射",
            flush=True,
        )
