"""CSP hash tokens for the inline <script> and <style> elements of a page.

    csp-hashes.py INDEX_HTML OUT_DIR

Writes OUT_DIR/script-src and OUT_DIR/style-src: one line each, the
space-separated `'sha256-<base64>'` tokens of every inline script (a
<script> with no src) and every <style> in INDEX_HTML, in document order.
A file is written empty when the page has none.

Why this exists: trunk emits the few lines that import and start the wasm
module as an inline <script type="module">, and the page's own <style> is
inline too. A Content-Security-Policy without 'unsafe-inline' has to allow
each by the SHA-256 of its exact text, which changes whenever the hashed
asset names in it do, so it is computed from the built page rather than
written down.

The text hashed is everything between the tags, byte for byte, which is
what a browser hashes. HTML comments are skipped first, so markup quoted
inside a comment is not mistaken for an element.
"""

import base64
import hashlib
import pathlib
import re
import sys

COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.DOTALL | re.IGNORECASE)
STYLE = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.DOTALL | re.IGNORECASE)
HAS_SRC = re.compile(r"\bsrc\s*=", re.IGNORECASE)


def token(text: str) -> str:
    """The CSP source expression that allows exactly `text`."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"


def inline_scripts(html: str) -> list[str]:
    """The text of every <script> that has no src attribute."""
    html = COMMENT.sub("", html)
    return [body for attrs, body in SCRIPT.findall(html) if not HAS_SRC.search(attrs)]


def inline_styles(html: str) -> list[str]:
    """The text of every <style> element."""
    return STYLE.findall(COMMENT.sub("", html))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    html = pathlib.Path(argv[1]).read_text(encoding="utf-8")
    out = pathlib.Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    (out / "script-src").write_text(" ".join(map(token, inline_scripts(html))) + "\n")
    (out / "style-src").write_text(" ".join(map(token, inline_styles(html))) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
