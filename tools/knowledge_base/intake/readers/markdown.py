"""Split Markdown into headings and paragraphs without interpreting its content.

Only `#` headings count. An underlined (setext) heading stays part of its paragraph, because telling it apart
from a rule below a list, quote, or code block needs a full Markdown parser. Locators stay exact either way.
"""

import re


_HEADING = re.compile(r" {0,3}#{1,6}(?:[ \t]|$)")
# The text after an opening backtick fence cannot contain a backtick; otherwise the line is inline code.
_FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")


def blocks(body: str) -> list[dict]:
    """Return heading and paragraph ordinals; paragraph 0 is the heading line itself."""
    result, heading, paragraph, start, fence = [], 0, 0, None, None
    lines = body.splitlines()

    def close(end: int) -> None:
        nonlocal paragraph, start
        if start is not None:
            paragraph += 1
            result.append({"heading": heading, "paragraph": paragraph, "start": start, "end": end})
            start = None

    for number, line in enumerate(lines, 1):
        marker = _FENCE.match(line)
        if fence is not None:
            # Text inside a fence belongs to one paragraph until a matching fence closes it.
            if marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = None
        elif marker:
            fence, start = marker[1], start or number
        elif _HEADING.match(line):
            close(number - 1)
            heading, paragraph = heading + 1, 0
            result.append({"heading": heading, "paragraph": 0, "start": number, "end": number})
        elif not line.strip():
            close(number - 1)
        elif start is None:
            start = number
    close(len(lines))
    return result
