"""Read the supported part of a DOCX in memory. Never follow remote relationships."""

import base64
import io
import re
import zipfile
import zlib
from xml.etree import ElementTree as ET

from fastapi import HTTPException
from pydantic import HttpUrl

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
MAX_UPLOAD = 10 * 1024**2
MAX_IMAGES = 20
MARKER = re.compile(r"\[\[图片([1-9][0-9]{0,3})\]\]")


def xml(archive, name):
    if archive.getinfo(name).file_size > 3 * 1024**2:
        raise ValueError
    data = archive.read(name).decode("utf-8-sig")
    if "\x00" in data or "<!DOCTYPE" in data or "<!ENTITY" in data:
        raise ValueError
    return ET.fromstring(data)


def image_data(archive, rel):
    path = rel.get("Target", "").removeprefix("/word/")
    if rel.get("TargetMode") == "External" or not re.fullmatch(r"media/[^/\\]+", path):
        raise HTTPException(400, "请将外部图片嵌入 Word 后重新导入")
    data = archive.read("word/" + path)
    if data.startswith(b"\xff\xd8\xff"):
        mime = "jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "webp"
    else:
        raise HTTPException(400, "文档含不支持的图片，请转换为 JPG、PNG 或 WebP")
    return "data:image/" + mime + ";base64," + base64.b64encode(data).decode()


def hyperlink(label, target):
    url = HttpUrl(target)
    if url.username or url.password:
        raise ValueError
    href = str(url).replace("(", "%28").replace(")", "%29")
    if label == href:
        return "<" + href + ">"
    return "[" + label.replace("]", r"\]") + "](" + href + ")"


def parse(archive):
    entries = archive.infolist()
    if len(entries) > 1000 or sum(e.file_size for e in entries) > 32 * 1024**2:
        raise ValueError
    root = xml(archive, "word/document.xml")
    rels_path = "word/_rels/document.xml.rels"
    rels = {e.attrib["Id"]: e for e in xml(archive, rels_path)} if rels_path in archive.namelist() else {}
    body = root.find(W + "body")
    if body is None:
        raise ValueError
    if any(e.tag not in (W + "p", W + "sectPr") for e in body):
        raise HTTPException(400, "请将表格或其他嵌入对象转换为普通段落或图片后导入")
    images = {}
    paragraphs = []
    title = summary = ""
    seen_text = False
    image_bytes = 0
    for p in body.findall(W + "p"):
        if any(
            e.tag in (W + "pict", W + "object", W + "txbxContent", W + "fldSimple", W + "instrText")
            for e in p.iter()
        ):
            raise HTTPException(400, "请先把文本框、域或旧版对象转换为普通图文")
        style = p.find(W + "pPr/" + W + "pStyle")
        name = style.get(W + "val", "").lower() if style is not None else ""
        heading = name.startswith(("heading", "标题", "title"))
        links = {
            r: rels[h.attrib[R + "id"]].attrib["Target"]
            for h in p.iter(W + "hyperlink")
            if R + "id" in h.attrib
            for r in h.iter(W + "r")
        }
        pieces = []
        for run in p.iter(W + "r"):
            b = run.find(W + "rPr/" + W + "b")
            bold = heading or (b is not None and b.get(W + "val") not in ("false", "0", "off"))
            link = links.get(run)
            for node in run.iter():
                if node.tag == BLIP:
                    if len(images) >= MAX_IMAGES or R + "embed" not in node.attrib:
                        raise HTTPException(400, "最多支持 20 张内嵌图片，请检查是否含外链图片")
                    key = str(len(images) + 1)
                    images[key] = image_data(archive, rels[node.attrib[R + "embed"]])
                    image_bytes += len(images[key])
                    if image_bytes > 16 * 1024**2:
                        raise HTTPException(400, "图片总量过大，请压缩图片后再导入")
                    pieces.append((f"\n\n[[图片{key}]]\n\n", False, None))
                    continue
                if node.tag not in (W + "t", W + "tab", W + "br", W + "cr"):
                    continue
                text = (node.text or "") if node.tag == W + "t" else " " if node.tag == W + "tab" else "\n"
                if pieces and pieces[-1][1:] == (bold, link) and not pieces[-1][0].startswith("\n\n[[图片"):
                    text = pieces.pop()[0] + text
                pieces.append((text, bold, link))
        raw = "".join(t for t, _, _ in pieces).strip()
        if not raw:
            continue
        plain = MARKER.sub("", raw).strip()
        if (
            plain
            and not seen_text
            and not title
            and len(plain) <= 300
            and not links
            and (heading or all(b for t, b, _ in pieces if t.strip() and not MARKER.search(t)))
        ):
            title = plain
            paragraphs.extend(m.group() for m in MARKER.finditer(raw))
            continue
        seen_text = seen_text or bool(plain)
        if plain and not summary and not re.fullmatch(r"\d+\s*min read", plain, re.I):
            summary = plain[:120]
        formatted = []
        for t, b, link in pieces:
            label = t.strip()
            if label:
                value = hyperlink(label, link) if link else label
                t = t.replace(label, "**" + value + "**" if b else value, 1)
            formatted.append(t)
        paragraphs.append("".join(formatted).strip())
    text = "\n\n".join(paragraphs)
    if not MARKER.sub("", text).strip() or len(text) > 30000:
        raise HTTPException(400, "请检查文档正文是否为空或超过 30000 字")
    return dict(title=title, summary=summary, body=text, images=images)


def import_word(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return parse(archive)
    except (
        zipfile.BadZipFile,
        ET.ParseError,
        KeyError,
        ValueError,
        RuntimeError,
        zlib.error,
        EOFError,
    ) as exc:
        raise HTTPException(400, "无法读取 Word，请检查文档及超链接，另存为未加密的 .docx 后重试") from exc
