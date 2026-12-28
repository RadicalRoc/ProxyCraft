"""Read the PSD layer directory, skipping unused hidden colour swatches in a temporary copy."""

import struct
from shutil import copyfileobj

SWATCHES = set(
    "W U B R G WU UB BR RG GW WB BG GU UR RW Gold Colorless Artifact Land Vehicle".split()
)


def directory(f):
    def number(length):
        data = f.read(length)
        if len(data) != length:
            raise ValueError("PSD-Lesefehler")
        return int.from_bytes(data, "big")

    if f.read(6) != b"8BPS\x00\x01":
        raise ValueError("PSD-Version nicht unterstützt.")
    f.seek(26)
    for _ in range(2):
        f.seek(number(4), 1)
    start = f.tell()
    section = number(4)
    length = number(4)
    if not section or length < 2:
        raise ValueError("Keine PSD-Ebenen.")
    count = struct.unpack(">h", f.read(2))[0]
    records = []
    for _ in range(abs(count)):
        pos = f.tell()
        rect = struct.unpack(">iiii", f.read(16))
        size = 0
        for _ in range(number(2)):
            f.seek(2, 1)
            size += number(4)
        if f.read(4) != b"8BIM":
            raise ValueError("Ungültige PSD-Ebene.")
        f.seek(6, 1)
        flags = number(1)
        f.seek(1, 1)
        extra = number(4)
        end = f.tell() + extra
        for _ in range(2):
            f.seek(number(4), 1)
        name = f.read(number(1)).decode("latin1")
        f.seek(pos)
        record = f.read(end - pos)
        if len(record) != end - pos or end > start + 8 + length:
            raise ValueError("Ungültige Ebenengröße.")
        records.append((name, bool(flags & 2), record, size, rect))
    if f.tell() + sum(r[3] for r in records) not in (
        start + 8 + length,
        start + 8 + length - 1,
        start + 8 + length - 2,
        start + 8 + length - 3,
    ):
        raise ValueError("Unbekannte PSD-Füllbytes.")
    return start, section, length, count, records


def compact(source, dest, keep):
    """Preserve coordinates, text, effects and all groups. Never change the original."""
    with source.open("rb") as f:
        start, section, length, count, records = directory(f)
        pixels = f.tell()
        subset = []
        for name, hidden, record, size, rect in records:
            unused = (
                hidden
                and name in SWATCHES - set(keep)
                and size > 2000
                and b"8BIMlsct" not in record
                and b"8BIMlsdk" not in record
            )
            if not unused:
                subset.append((record, pixels, size))
            pixels += size
        if len(subset) == len(records):
            return source
        new_length = 2 + sum(len(record) + size for record, _, size in subset)
        pad = (-new_length) % 4
        new_length += pad
        with dest.open("xb") as out:
            f.seek(0)
            out.write(f.read(start))
            out.write(
                struct.pack(
                    ">IIh",
                    section - length + new_length,
                    new_length,
                    (-1 if count < 0 else 1) * len(subset),
                )
            )
            for record, _, _ in subset:
                out.write(record)
            for _, pos, size in subset:
                f.seek(pos)
                while size:
                    chunk = f.read(min(size, 1024 * 1024))
                    if not chunk:
                        raise ValueError("Unvollständige PSD-Datei.")
                    out.write(chunk)
                    size -= len(chunk)
            out.write(bytes(pad))
            f.seek(start + 8 + length)
            copyfileobj(f, out)
    return dest
