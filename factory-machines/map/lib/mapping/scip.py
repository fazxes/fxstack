"""Read a SCIP index (scip.proto from scip-code/scip) with the standard library.

Only what map uses is decoded: each document's path, its text encoding, and its occurrences
(position, symbol, roles). Everything else is skipped by wire type, so newer fields don't break the reader.

Field numbers (scip.proto):
  Index:      2 documents
  Document:   1 relative_path, 2 occurrences, 6 position_encoding
  Occurrence: 1 range (packed int32, older), 2 symbol, 3 symbol_roles,
              8 single_line_range {1 line, 2 start, 3 end}, 9 multi_line_range {1 line, 2 start, 3 end line, 4 end}
"""

from __future__ import annotations

DEFINITION = 0x1
IMPORT = 0x2

# Document.position_encoding: how a position's character counts. Unspecified is read as UTF-8 bytes,
# which is what most indexers write; the others are converted per line when a line isn't ASCII.
UTF8, UTF16, UTF32 = 1, 2, 3


class ScipError(ValueError):
    pass


def _varint(buf, i):
    result = shift = 0
    while True:
        if i >= len(buf):
            raise ScipError("truncated varint")
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if b < 0x80:
            return result, i
        shift += 7
        if shift > 63:
            raise ScipError("varint too long")


def _fields(buf, start, end):
    """(field, value) for every field in buf[start:end]; value is an int, or a (start, end) slice."""
    i = start
    while i < end:
        key, i = _varint(buf, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _varint(buf, i)
        elif wire == 2:
            n, i = _varint(buf, i)
            value = (i, i + n)
            i += n
        elif wire == 1:
            value, i = None, i + 8
        elif wire == 5:
            value, i = None, i + 4
        else:
            raise ScipError(f"unsupported wire type {wire}")
        if i > end:
            raise ScipError("field runs past its message")
        yield field, wire, value


def _ints(buf, value, wire):
    if wire == 0:
        return [value]
    s, e = value
    out = []
    while s < e:
        v, s = _varint(buf, s)
        out.append(v)
    return out


def _range(buf, value, multi):
    s, e = value
    got = {}
    for f, w, v in _fields(buf, s, e):
        if w == 0:
            got[f] = v
    if multi:
        return got.get(1, 0), got.get(2, 0), got.get(3, 0), got.get(4, 0)
    line = got.get(1, 0)
    return line, got.get(2, 0), line, got.get(3, 0)


def _occurrence(buf, s, e):
    packed, typed, symbol, roles = [], None, "", 0
    for f, w, v in _fields(buf, s, e):
        if f == 1:
            packed.extend(_ints(buf, v, w))
        elif f == 2 and w == 2:
            symbol = bytes(buf[v[0]:v[1]]).decode("utf-8", "replace")
        elif f == 3 and w == 0:
            roles = v
        elif f in (8, 9) and w == 2:
            typed = _range(buf, v, f == 9)
    if typed is None:
        if len(packed) == 3:
            typed = (packed[0], packed[1], packed[0], packed[2])
        elif len(packed) == 4:
            typed = tuple(packed)
        else:
            return None
    return typed + (symbol, roles)


def read(data: bytes):
    """[{"path", "encoding", "occurrences": [(line, col, end_line, end_col, symbol, roles), ...]}] (0-based)."""
    buf = memoryview(data)
    docs = []
    for f, w, v in _fields(buf, 0, len(buf)):
        if f != 2 or w != 2:
            continue
        path, encoding, occs = "", 0, []
        for df, dw, dv in _fields(buf, v[0], v[1]):
            if df == 1 and dw == 2:
                path = bytes(buf[dv[0]:dv[1]]).decode("utf-8", "replace")
            elif df == 6 and dw == 0:
                encoding = dv
            elif df == 2 and dw == 2:
                o = _occurrence(buf, dv[0], dv[1])
                if o is not None and o[4]:
                    occs.append(o)
        docs.append({"path": path, "encoding": encoding, "occurrences": occs})
    return docs


def column(line_text: str, col: int, encoding: int) -> int:
    """A SCIP character position on one line, as an index into the Python string."""
    if line_text.isascii():
        return col
    if encoding == UTF32:
        return col
    if encoding == UTF16:
        units = line_text.encode("utf-16-le")[: col * 2]
        return len(units.decode("utf-16-le", "ignore"))
    return len(line_text.encode("utf-8")[:col].decode("utf-8", "ignore"))
