#!/usr/bin/python3
"""A data-free six-line WPS export fixture and a two-renderer visibility check."""

import argparse
import io
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import fitz
from PIL import Image

from faces import FACES, compat_name, require

ROWS = [
    (ps, family, f"第{num}行  {zh}   导出后白字应清晰可见  123")
    for num, (ps, family, zh) in enumerate(
        ((ps, f, zh) for ps, (en, zh, _) in FACES.items() for f in (zh, en)), 1
    )
]
SCHEMA = "http://schemas.openxmlformats.org"
REL = SCHEMA + "/officeDocument/2006/relationships"
NS = f'xmlns:p="{SCHEMA}/presentationml/2006/main" xmlns:a="{SCHEMA}/drawingml/2006/main" xmlns:r="{REL}"'
GROUP = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'


def make(path, verbose=True):
    require(path.suffix.lower() == ".pptx", "测试路径请以 .pptx 结尾")

    def relationships(*pairs):
        items = "".join(
            f'<Relationship Id="rId{i}" Type="{REL}/{kind}" Target="{target}"/>'
            for i, (kind, target) in enumerate(pairs, 1)
        )
        return f'<Relationships xmlns="{SCHEMA}/package/2006/relationships">{items}</Relationships>'

    def row(i, family, label):
        y = (90 * i + 11) * 12700
        return f"""<p:sp><p:nvSpPr><p:cNvPr id="{2 + i}" name="Test {1 + i}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>
        <p:spPr><a:xfrm><a:off x="381000" y="{y}"/><a:ext cx="11430000" cy="863600"/></a:xfrm>
        <a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></p:spPr>
        <p:txBody><a:bodyPr wrap="none" lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr"/><a:lstStyle/>
        <a:p><a:pPr algn="ctr"/><a:r><a:rPr lang="zh-CN" sz="2800"><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill>
        <a:latin typeface="{family}"/><a:ea typeface="{family}"/></a:rPr><a:t>{label}</a:t></a:r></a:p></p:txBody></p:sp>"""

    types = {
        "ppt/presentation.xml": "presentation.main",
        "ppt/slides/slide1.xml": "slide",
        "ppt/slideMasters/slideMaster1.xml": "slideMaster",
        "ppt/slideLayouts/slideLayout1.xml": "slideLayout",
    }
    overrides = "".join(
        f'<Override PartName="/{name}" ContentType="application/vnd.openxmlformats-officedocument.presentationml.{t}+xml"/>'
        for name, t in types.items()
    )
    overrides += '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
    colors = "".join(
        f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>'
        for k, v in zip(
            (
                "dk1",
                "lt1",
                "dk2",
                "lt2",
                "accent1",
                "accent2",
                "accent3",
                "accent4",
                "accent5",
                "accent6",
                "hlink",
                "folHlink",
            ),
            (
                "000000",
                "FFFFFF",
                "252525",
                "EEEEEE",
                "AE1929",
                "147896",
                "666666",
                "0000FF",
                "003311",
                "AA3400",
                "000088",
                "880044",
            ),
            strict=True,
        )
    )
    fonts = "".join(
        f'<a:{t}Font><a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/></a:{t}Font>'
        for t in ("major", "minor")
    )
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    theme = (
        f'<a:theme {NS} name="Fixture"><a:themeElements><a:clrScheme name="Fixture">{colors}</a:clrScheme><a:fontScheme name="Fixture">{fonts}</a:fontScheme><a:fmtScheme name="Fixture"><a:fillStyleLst>{fill * 3}</a:fillStyleLst><a:lnStyleLst>'
        + f'<a:ln w="12700">{fill}</a:ln>' * 3
        + "</a:lnStyleLst><a:effectStyleLst>"
        + "<a:effectStyle><a:effectLst/></a:effectStyle>" * 3
        + f"</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>"
    )
    parts = {
        "ppt/theme/theme1.xml": theme,
        "[Content_Types].xml": f'<Types xmlns="{SCHEMA}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>{overrides}</Types>',
        "_rels/.rels": relationships(("officeDocument", "ppt/presentation.xml")),
        "ppt/presentation.xml": f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": relationships(
            ("slideMaster", "slideMasters/slideMaster1.xml"),
            ("slide", "slides/slide1.xml"),
        ),
        "ppt/slideMasters/slideMaster1.xml": f'<p:sldMaster {NS}><p:cSld><p:spTree>{GROUP}</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>',
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": relationships(
            ("slideLayout", "../slideLayouts/slideLayout1.xml"),
            ("theme", "../theme/theme1.xml"),
        ),
        "ppt/slideLayouts/slideLayout1.xml": f'<p:sldLayout {NS} type="blank"><p:cSld><p:spTree>{GROUP}</p:spTree></p:cSld></p:sldLayout>',
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": relationships(
            ("slideMaster", "../slideMasters/slideMaster1.xml")
        ),
        "ppt/slides/_rels/slide1.xml.rels": relationships(
            ("slideLayout", "../slideLayouts/slideLayout1.xml")
        ),
        "ppt/slides/slide1.xml": f'<p:sld {NS}><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="AE1929"/></a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree>{GROUP}'
        + "".join(row(i, f, l) for i, (_, f, l) in enumerate(ROWS))
        + "</p:spTree></p:cSld></p:sld>",
    }
    with ZipFile(path, "x", ZIP_DEFLATED) as z:
        for name, part in parts.items():
            z.writestr(
                name,
                b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                + part.encode(),
            )
    if verbose:
        print(f"请在 WPS 中将 {path} 输出为标准 PDF，然后执行 verify。")


def visible(image):
    require(image.size == (960, 540), "PDF 画幅异常")
    channel = image.convert("RGB").getchannel("G")
    for i in range(6):
        counts = channel.crop((40, 90 * i + 5, 920, 90 * i + 85)).histogram()
        require(
            sum(counts[:65]) > 40_000 and sum(counts[210:]) > 800,
            f"第 {i + 1} 行像素异常",
        )
        for x in (170, 430, 630):
            counts = channel.crop((x, 90 * i + 5, x + 150, 90 * i + 85)).histogram()
            require(sum(counts[210:]) > 100, f"第 {i + 1} 行存在空缺")


def verify(path):
    fonts = subprocess.run(
        ["pdffonts", path], capture_output=True, check=True, timeout=20
    )
    require(not fonts.stderr, fonts.stderr.decode(errors="replace")[:240])
    with fitz.open(path) as doc:
        require(len(doc) == 1, "请使用一页测试稿的标准导出")
        page = doc[0]
        require(
            {compat_name(p) for p in FACES}
            <= {f[3].split("+")[-1] for f in page.get_fonts() if f[1] == "ttf"},
            "PDF 未嵌入三种兼容字形，请检查 WPS 启动入口和后台进程",
        )
        for i, (ps, _, label) in enumerate(ROWS):
            clip = fitz.Rect(0, i * 90, 960, (i + 1) * 90)
            spans = [
                s
                for b in page.get_text("dict", flags=0, clip=clip)["blocks"]
                for line in b["lines"]
                for s in line["spans"]
            ]
            actual = "".join(s["text"] for s in spans)
            require(
                "".join(actual.split()) == "".join(label.split()),
                f"第 {i + 1} 行文字内容不一致",
            )
            require(
                all(
                    s["font"].split("+")[-1] == compat_name(ps)
                    for s in spans
                    if s["text"].strip()
                ),
                f"第 {i + 1} 行字体被替换",
            )
        pix = page.get_pixmap()
        visible(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
    other = subprocess.run(
        ["pdftocairo", "-singlefile", "-scale-to", "960", "-png", path, "-"],
        check=True,
        capture_output=True,
        timeout=20,
    )
    require(not other.stderr, other.stderr.decode(errors="replace")[:240])
    visible(Image.open(io.BytesIO(other.stdout)))
    print(
        "通过。三种字体的中英文名称均匹配，六行文字完整，MuPDF 与 Poppler 均渲染出白字。"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["make", "verify"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        (make if args.action == "make" else verify)(args.path.absolute())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"测试未通过  {error}\n")
