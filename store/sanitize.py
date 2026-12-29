from html import escape
from html.parser import HTMLParser
from urllib.parse import urlparse

ALLOWED_TAGS = {
    "p",
    "br",
    "b",
    "strong",
    "i",
    "em",
    "u",
    "s",
    "h2",
    "h3",
    "h4",
    "ul",
    "ol",
    "li",
    "blockquote",
    "hr",
    "a",
    "div",
}
VOID_TAGS = {"br", "hr"}
BLOCKED_CONTAINER_TAGS = {"script", "style", "iframe", "object", "embed", "svg"}


def _is_safe_url(url):
    cleaned = (url or "").strip()
    if not cleaned or "\\" in cleaned or any(ord(char) < 32 for char in cleaned):
        return False
    if cleaned.startswith("/"):
        return not cleaned.startswith("//")
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return False
    return parsed.scheme.lower() in {"http", "https", "mailto"}


class _SafeHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chunks = []
        self._skip_depth = 0
        self._open_stack = []

    def handle_starttag(self, tag, attrs):
        tag_lower = tag.lower()
        if tag_lower in BLOCKED_CONTAINER_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0 or tag_lower not in ALLOWED_TAGS:
            return

        if tag_lower == "a":
            href = ""
            for attr_name, attr_val in attrs:
                if attr_name.lower() == "href" and _is_safe_url(attr_val):
                    href = attr_val.strip()
                    break
            if href:
                self.chunks.append(
                    f'<a href="{escape(href, quote=True)}" target="_blank" rel="noopener noreferrer">'
                )
            else:
                self.chunks.append("<a>")
        else:
            self.chunks.append(f"<{tag_lower}>")

        if tag_lower not in VOID_TAGS:
            self._open_stack.append(tag_lower)

    def handle_startendtag(self, tag, attrs):
        tag_lower = tag.lower()
        if tag_lower in VOID_TAGS and self._skip_depth == 0:
            self.chunks.append(f"<{tag_lower}>")

    def handle_endtag(self, tag):
        tag_lower = tag.lower()
        if tag_lower in BLOCKED_CONTAINER_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0 or tag_lower not in ALLOWED_TAGS or tag_lower in VOID_TAGS:
            return
        if tag_lower in self._open_stack:
            while self._open_stack:
                top = self._open_stack.pop()
                self.chunks.append(f"</{top}>")
                if top == tag_lower:
                    break

    def handle_data(self, data):
        if self._skip_depth == 0:
            self.chunks.append(escape(data))

    def finish(self):
        while self._open_stack:
            top = self._open_stack.pop()
            self.chunks.append(f"</{top}>")
        return "".join(self.chunks).strip()


def sanitize_rich_html(raw_html):
    """Sanitize rich text HTML allowing only safe formatting tags and links."""
    if not raw_html:
        return ""
    parser = _SafeHTMLParser()
    parser.feed(raw_html)
    parser.close()
    return parser.finish()
