"""Pure Python Valve Data Format (KeyValues `.vdf` / `.acf`) parser and serializer."""

from __future__ import annotations

from pathlib import Path
from typing import Any


class VDFSyntaxError(ValueError):
    """Raised when a VDF/ACF document is malformed."""


def tokenize_vdf(text: str) -> list[str]:
    """Tokenize Valve KeyValues VDF text into strings and braces (`{`, `}`)."""
    tokens: list[str] = []
    n = len(text)
    i = 0

    # Strip UTF-8 BOM if present
    if text.startswith("\ufeff"):
        i = 1

    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue

        # Comments: // ...
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in "\r\n":
                i += 1
            continue

        # Block comments: /* ... */
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue

        # Conditional tags like [$LINUX] or [$WIN32] -> skip token
        if ch == "[":
            while i < n and text[i] != "]":
                i += 1
            i += 1
            continue

        if ch in "{}":
            tokens.append(ch)
            i += 1
            continue

        if ch == '"':
            i += 1
            buf: list[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    escapes = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\"}
                    buf.append(escapes.get(nxt, nxt))
                    i += 2
                    continue
                if c == '"':
                    i += 1
                    break
                buf.append(c)
                i += 1
            tokens.append("".join(buf))
            continue

        # Unquoted token
        start = i
        while i < n and text[i] not in ' \t\r\n{}"':
            i += 1
        tokens.append(text[start:i])

    return tokens


def parse_vdf(text: str) -> dict[str, Any]:
    """Parse Valve KeyValues text into nested Python dictionaries."""
    tokens = tokenize_vdf(text)
    pos = 0
    total = len(tokens)

    def _parse_block(expect_closing: bool) -> dict[str, Any]:
        nonlocal pos
        node: dict[str, Any] = {}
        while pos < total:
            tok = tokens[pos]
            if tok == "}":
                if expect_closing:
                    pos += 1
                    return node
                raise VDFSyntaxError("Unexpected closing brace '}' at root.")
            if tok == "{":
                raise VDFSyntaxError("Unexpected opening brace '{' without key.")

            key = tok
            pos += 1
            if pos >= total:
                break

            val_tok = tokens[pos]
            if val_tok == "{":
                pos += 1
                sub = _parse_block(expect_closing=True)
                if key in node and isinstance(node[key], dict):
                    node[key].update(sub)
                else:
                    node[key] = sub
            elif val_tok == "}":
                raise VDFSyntaxError(f"Key '{key}' missing value before '}}'.")
            else:
                node[key] = val_tok
                pos += 1

        if expect_closing:
            raise VDFSyntaxError("Unexpected EOF while waiting for closing brace '}'.")
        return node

    return _parse_block(expect_closing=False)


def parse_vdf_file(path: Path) -> dict[str, Any]:
    """Read and parse a `.vdf` or `.acf` file safely."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    return parse_vdf(raw)


def escape_vdf_string(value: str) -> str:
    """Escape backslashes, quotes, and control characters for Valve VDF files."""
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )


def build_workshop_item_vdf(
    *,
    content_folder: Path,
    preview_file: Path | None,
    title: str,
    description: str,
    changenote: str = "",
    published_file_id: str = "0",
    visibility: int = 0,
    appid: int = 4000,
) -> str:
    """Generate a `workshopitem` VDF string compatible with `steamcmd +workshop_build_item`."""
    pfid = published_file_id.strip() if published_file_id else "0"
    if not pfid.isdigit():
        pfid = "0"

    vis = max(0, min(3, int(visibility)))
    lines = [
        '"workshopitem"',
        "{",
        f'\t"appid"\t\t"{appid}"',
        f'\t"publishedfileid"\t\t"{pfid}"',
        f'\t"contentfolder"\t\t"{escape_vdf_string(str(content_folder.resolve()))}"',
    ]
    if preview_file is not None:
        lines.append(f'\t"previewfile"\t\t"{escape_vdf_string(str(preview_file.resolve()))}"')
    lines.extend(
        [
            f'\t"visibility"\t\t"{vis}"',
            f'\t"title"\t\t"{escape_vdf_string(title)}"',
            f'\t"description"\t\t"{escape_vdf_string(description)}"',
            f'\t"changenote"\t\t"{escape_vdf_string(changenote)}"',
            "}",
            "",
        ]
    )
    return "\n".join(lines)
