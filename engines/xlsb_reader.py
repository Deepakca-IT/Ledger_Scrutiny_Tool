"""Small read-only reader for Excel binary workbooks (.xlsb): sheet names and saved cell values."""
import posixpath, struct, zipfile
import xml.etree.ElementTree as ET


def _records(b):
    i, n = 0, len(b)
    while i < n:
        t = b[i]; i += 1
        if t & 0x80:
            t = (t & 0x7F) | (b[i] & 0x7F) << 7; i += 1
        size = shift = 0
        while True:
            c = b[i]; i += 1
            size |= (c & 0x7F) << shift; shift += 7
            if not c & 0x80:
                break
        yield t, b[i:i + size]
        i += size


def _text(d, at):
    n = struct.unpack_from("<I", d, at)[0]
    if n == 0xFFFFFFFF:
        return "", at + 4
    return d[at + 4:at + 4 + 2 * n].decode("utf-16-le", "replace"), at + 4 + 2 * n


def _rk(v):
    x = float(struct.unpack("<i", struct.pack("<I", v))[0] >> 2) if v & 2 else \
        struct.unpack("<d", b"\0\0\0\0" + struct.pack("<I", v & 0xFFFFFFFC))[0]
    return x / 100 if v & 1 else x


class Xlsb:
    def __init__(self, src):
        self.z = zipfile.ZipFile(src)
        rel = {r.get("Id"): r.get("Target") for r in ET.fromstring(self.z.read("xl/_rels/workbook.bin.rels"))}
        self.sheets = []                                   # (name, state 0 shown / 1 hidden / 2 very hidden, part)
        for t, d in _records(self.z.read("xl/workbook.bin")):
            if t == 156:
                rid, at = _text(d, 8)
                name, _ = _text(d, at)
                tg = rel.get(rid, "")
                part = tg.lstrip("/") if tg.startswith("/") else posixpath.normpath("xl/" + tg)
                self.sheets.append((name, struct.unpack_from("<I", d)[0], part))
        self.sst = []
        if "xl/sharedStrings.bin" in self.z.namelist():
            self.sst = [_text(d, 1)[0] for t, d in _records(self.z.read("xl/sharedStrings.bin")) if t == 19]

    def rows(self, name):
        """{row number from 1: {column number from 1: value}} for the cells that hold something."""
        part = next(p for n, _s, p in self.sheets if n == name)
        out, row = {}, 0
        for t, d in _records(self.z.read(part)):
            if t == 0:
                row = struct.unpack_from("<I", d)[0] + 1
            elif 2 <= t <= 11:
                c = struct.unpack_from("<I", d)[0] + 1
                v = (_rk(struct.unpack_from("<I", d, 8)[0]) if t == 2 else "#ERR" if t in (3, 11)
                     else bool(d[8]) if t in (4, 10) else struct.unpack_from("<d", d, 8)[0] if t in (5, 9)
                     else _text(d, 8)[0] if t in (6, 8) else self.sst[struct.unpack_from("<I", d, 8)[0]])
                if v != "":
                    out.setdefault(row, {})[c] = v
            elif t == 146:                                 # end of the sheet's cells
                break
        return out
