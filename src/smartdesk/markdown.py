"""Showing untrusted text literally in Markdown (AC-J4).

Ticket titles, descriptions, Support Team comments and draft text come from people or the
model. Escaping them before they are rendered as Markdown means a title like
"[click](http://evil)" or "![x](y)" shows as text, never as a link or an image.
"""

import re

_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|<>~])")


def escape(text: str) -> str:
    return _SPECIAL.sub(r"\\\1", text)
