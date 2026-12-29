"""Split plain text into paragraphs separated by blank lines."""


def blocks(body: str) -> list[dict]:
    """Return paragraph ordinals with their line range; plain text has no headings."""
    result, start = [], None
    lines = body.splitlines()
    for number, line in enumerate([*lines, ""], 1):
        if line.strip():
            start = start or number
        elif start is not None:
            result.append({"heading": 0, "paragraph": len(result) + 1, "start": start, "end": number - 1})
            start = None
    return result
