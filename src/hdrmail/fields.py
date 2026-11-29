"""Email header field construction and inspection.

Values that reach the writer come from web forms, mailing-list imports and
foreign mailboxes.  Every field is validated before it is emitted, folded only
at existing whitespace, and unfolded without losing or inventing line breaks.

Hard rules enforced here:

* field names are non-empty visible ASCII, contain no colon and fit on a line;
* field values carry no line breaks, NUL bytes or other invisible control
  characters (horizontal tabs inside the value are allowed);
* folding happens only at existing whitespace, continuation lines start with a
  single space, and a token that cannot fit is rejected -- never truncated;
* unfolding is the exact inverse of folding: a CRLF plus the following
  whitespace run becomes one space, a CRLF without following whitespace is a
  real line break, and bare CR/LF are rejected;
* display names needing it are rendered as RFC 2047 encoded words, with an
  encoded word that would exceed the limit rejected;
* address lists split only on commas outside quoted strings and angle
  brackets, with quote escaping and bracket pairing validated.

Every rejection raises :class:`ValueError`; no sentinel values are returned
and rendering is deterministic, so the same input always yields the same
bytes.
"""

from __future__ import annotations

import base64
import unicodedata

MAX_LINE = 78

# RFC 5322 specials: characters that make an unquoted atom unusable.
_SPECIALS = '()<>@,;:\\".[]'

# Overhead of an RFC 2047 encoded word: "=?utf-8?b?" ... "?="
_ENCODED_WORD_OVERHEAD = len("=?utf-8?b?") + len("?=")
_MAX_ENCODED_WORD = 75


def _is_invisible_control(char: str) -> bool:
    """True for control characters (Unicode category Cc) other than TAB."""
    if char == "\t":
        return False
    return unicodedata.category(char) == "Cc"


def check_field_name(name):
    """Return ``name`` when it is a legal field name.

    The name must be a non-empty string of visible ASCII characters (no
    control characters, spaces or DEL), must not contain a colon, and must
    not exceed the per-line length limit.
    """
    if not isinstance(name, str):
        raise ValueError("field name must be a string")
    if not name:
        raise ValueError("field name must not be empty")
    if len(name) > MAX_LINE:
        raise ValueError("field name longer than line limit")
    for char in name:
        code = ord(char)
        if not 33 <= code <= 126:
            raise ValueError("field name must be visible ASCII")
        if char == ":":
            raise ValueError("field name must not contain a colon")
    return name


def check_field_value(value):
    """Return ``value`` stripped of surrounding whitespace or raise.

    Line breaks, NUL bytes and every other invisible control character are
    rejected; horizontal tabs are allowed inside the value.  Leading and
    trailing spaces and tabs are stripped.
    """
    if not isinstance(value, str):
        raise ValueError("field value must be a string")
    for char in value:
        if _is_invisible_control(char):
            raise ValueError("illegal control character in field value")
    return value.strip(" \t")


def format_field(name, value, limit=MAX_LINE):
    """Render one field, folding at existing spaces so lines fit ``limit``.

    Folding inserts ``CRLF`` plus a single leading space on each continuation
    line.  A line is folded only when the next word would exceed ``limit``;
    a word that cannot fit on any line, or a value whose only fold points
    would make unfolding lossy, raises :class:`ValueError` -- the value is
    never truncated.  Folding and :func:`unfold` are exact inverses.
    """
    check_field_name(name)
    clean = check_field_value(value)
    if not clean:
        return name + ":"
    if limit < 1:
        raise ValueError("line limit too small")

    lines = []
    current = name + ":"
    # Splitting on " " keeps every run of spaces and every tab attached to a
    # token; tokens between two spaces are empty strings.
    for token in clean.split(" "):
        piece = " " + token
        if len(current) + len(piece) > limit:
            # The fold point is the space about to be consumed.  Folding is
            # only lossless when the token after that space is non-empty and
            # does not itself start with whitespace: unfold turns the CRLF
            # and the following whitespace run into exactly one space.
            if not token or token[0] in " \t":
                raise ValueError("value cannot be folded without data loss")
            if not lines and current == name + ":":
                # Nothing was placed on the first line yet, so no earlier
                # fold point exists: the word itself is too long.
                raise ValueError("word cannot be folded")
            lines.append(current)
            current = " " + token
            if len(current) > limit:
                raise ValueError("word cannot be folded")
        else:
            current += piece
    lines.append(current)
    return "\r\n".join(lines)


def unfold(text):
    """Return ``text`` with folded line breaks replaced by a single space.

    Only a CRLF followed by one or more spaces/tabs is a fold; the CRLF and
    the whole whitespace run become one space.  A CRLF without following
    whitespace is preserved as a real line break.  Bare CR and bare LF are
    rejected.
    """
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    out = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char == "\r":
            if not text.startswith("\r\n", index):
                raise ValueError("bare carriage return")
            end = index + 2
            if end < length and text[end] in " \t":
                while end < length and text[end] in " \t":
                    end += 1
                out.append(" ")
                index = end
                continue
            out.append("\r\n")
            index = end
            continue
        if char == "\n":
            raise ValueError("bare line feed")
        out.append(char)
        index += 1
    return "".join(out)


def encode_display(text):
    """Render a display name as plain text, a quoted string or an RFC 2047
    encoded word.

    Pure ASCII without special characters is returned unchanged; ASCII that
    only needs quoting (empty text or surrounding whitespace) is quoted.
    Any non-ASCII text, or text containing RFC 5322 special characters, is
    encoded as a UTF-8 Base64 encoded word; if the encoded word would exceed
    the 75-character encoded-word limit, :class:`ValueError` is raised.
    """
    if not isinstance(text, str):
        raise ValueError("display text must be a string")
    for char in text:
        if _is_invisible_control(char):
            raise ValueError("illegal control character in display text")

    ascii_only = all(ord(char) <= 126 for char in text)
    if ascii_only and not any(char in _SPECIALS for char in text):
        if text and text.strip(" \t") == text:
            return text
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return '"' + escaped + '"'

    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
    word = "=?utf-8?b?" + encoded + "?="
    if len(word) > _MAX_ENCODED_WORD:
        raise ValueError("encoded word too long")
    return word


def split_address_list(value):
    """Split an address list on commas outside quotes and angle brackets.

    Backslash escapes are honoured inside quoted strings, angle brackets must
    pair, quotes must close, and empty entries are rejected.  Each returned
    item is stripped of surrounding spaces and tabs.
    """
    clean = check_field_value(value)
    items = []
    current = []
    quoted = False
    escaped = False
    depth = 0
    for char in clean:
        if escaped:
            current.append(char)
            escaped = False
            continue
        if quoted:
            current.append(char)
            if char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
            continue
        if char == '"':
            quoted = True
            current.append(char)
            continue
        if char == "<":
            depth += 1
            current.append(char)
            continue
        if char == ">":
            if depth == 0:
                raise ValueError("unbalanced angle brackets")
            depth -= 1
            current.append(char)
            continue
        if char == "," and depth == 0:
            item = "".join(current).strip(" \t")
            if not item:
                raise ValueError("empty address list entry")
            items.append(item)
            current = []
            continue
        current.append(char)
    if escaped:
        raise ValueError("dangling backslash in quoted string")
    if quoted:
        raise ValueError("unterminated quoted string")
    if depth:
        raise ValueError("unbalanced angle brackets")
    item = "".join(current).strip(" \t")
    if not item:
        raise ValueError("empty address list entry")
    items.append(item)
    return items
