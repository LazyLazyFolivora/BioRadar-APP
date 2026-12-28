"""Best-effort public previews. Never fetch arbitrary editor-entered URLs or follow redirects."""

import asyncio
import base64
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException


class ArticleHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.metadata = {}
        self.text = []
        self.stack = []
        self.author = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "meta":
            self.metadata[attr.get("property") or attr.get("name")] = attr.get("content") or ""
        if tag in ("br", "img", "hr", "input", "source", "link", "meta", "wbr"):
            if tag == "br" and "js_content" in self.stack:
                self.text.append("\n")
            if tag == "img" and "js_content" in self.stack:
                self.metadata.setdefault("og:image", attr.get("data-src") or attr.get("src"))
            return
        self.stack.append(attr.get("id") or tag)

    def handle_endtag(self, tag):
        if tag in ("p", "div", "section", "li") and "js_content" in self.stack:
            self.text.append("\n")
        if self.stack and tag not in ("br", "img", "hr", "input", "source", "link", "meta", "wbr"):
            self.stack.pop()

    def handle_data(self, data):
        if "js_name" in self.stack:
            self.author.append(data)
        if "js_content" in self.stack and "script" not in self.stack and "style" not in self.stack:
            self.text.append(data)


async def read_public(client, url, limit):
    async with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response:
        response.raise_for_status()
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError
        return bytes(data)


async def extract(client, url):
    source = urlsplit(url)
    status = re.fullmatch(r"/(?:\w+|i/web)/status/([0-9]{1,22})/?", source.path)
    if source.hostname in {"x.com", "www.x.com", "twitter.com", "mobile.twitter.com"} and status:
        try:
            tweet = json.loads(
                await read_public(
                    client,
                    "https://cdn.syndication.twimg.com/tweet-result?id=" + status[1] + "&lang=zh-cn",
                    1_000_000,
                )
            )
            if not (tweet.get("text") or tweet.get("article")):
                raise ValueError
        except (httpx.HTTPError, ValueError):
            embed = json.loads(
                await read_public(
                    client,
                    "https://publish.twitter.com/oembed?omit_script=true&url=https://twitter.com/i/status/"
                    + status[1],
                    200_000,
                )
            )
            parser = ArticleHTML()
            parser.feed('<div id="js_content">' + embed.get("html", "").split("</p>")[0] + "</div>")
            tweet = {"text": "".join(parser.text).strip(), "user": {"name": embed.get("author_name")}}
        user = tweet.get("user") or {}
        author = " ".join(
            filter(None, [user.get("name"), "@" + user["screen_name"] if user.get("screen_name") else ""])
        )
        article = tweet.get("article") or {}
        body = article.get("preview_text") or tweet.get("text") or ""
        title = article.get("title") or body.partition("\n")[0][:80]
        image = ((tweet.get("photos") or [{}])[0]).get("url")
    elif source.hostname == "mp.weixin.qq.com" and (source.path == "/s" or source.path.startswith("/s/")):
        html = await read_public(client, url, 3_000_000)
        parser = ArticleHTML()
        parser.feed(html.decode("utf-8", "replace"))
        title = parser.metadata.get("og:title", "")
        author = "".join(parser.author).strip() or parser.metadata.get("author", "")
        body = "\n".join(s.strip() for s in "".join(parser.text).splitlines() if s.strip())
        image = parser.metadata.get("og:image")
    else:
        raise HTTPException(400, "自动提取支持公开的 X 帖子和微信公众号文章，其他链接请手动填写")
    if not (title or body):
        raise ValueError
    result = {"title": title[:300], "author": author[:120], "body": body[:30000]}
    if image and re.match(r"^https://(?:pbs\.twimg\.com/media/|mmbiz\.qpic\.cn/)", image):
        try:
            async with asyncio.timeout(4):
                data = await read_public(client, image, 2_000_000)
            if data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
                mime = "jpeg" if data[0] == 255 else "png"
                result["image"] = f"data:image/{mime};base64," + base64.b64encode(data).decode()
        except (httpx.HTTPError, ValueError, TimeoutError):
            pass  # The editor can still supply a local image.
    return result


async def import_source(payload):
    try:
        async with (
            asyncio.timeout(16),
            httpx.AsyncClient(timeout=8, trust_env=False, follow_redirects=False) as client,
        ):
            return await extract(client, str(payload.url))
    except (ValueError, TypeError, AttributeError, httpx.HTTPError, TimeoutError) as exc:
        raise HTTPException(422, "未能读取公开原文，请手动粘贴正文并填写作者") from exc
