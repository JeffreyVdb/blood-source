"""Pictures for tests, made with Python's standard library."""

import os
import struct
import zlib


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(width, height, colour=(200, 30, 30), alpha=None, claims=None):
    """A PNG in stripes. `claims` is the size that its header has instead."""
    kind = 2 if alpha is None else 6
    pixel = bytes(colour) + (b"" if alpha is None else bytes([alpha]))
    dark = bytes(c // 2 for c in colour) + (b"" if alpha is None else bytes([alpha]))
    pack = zlib.compressobj(6)
    rows = [b"\0" + pixel * width, b"\0" + dark * width]
    data = b"".join(pack.compress(rows[y // 8 % 2]) for y in range(height)) + pack.flush()
    header = struct.pack(">IIBBBBB", *(claims or (width, height)), 8, kind, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", data) + chunk(b"IEND", b"")


def size_of(data):
    """The format, the width and the height of a PNG or JPEG."""
    if data.startswith(b"\x89PNG"):
        return ("png", *struct.unpack(">II", data[16:24]))
    assert data.startswith(b"\xff\xd8"), data[:20]
    at = 2
    while at < len(data):
        kind, length = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
        if 0xC0 <= kind <= 0xC3:
            height, width = struct.unpack(">HH", data[at + 5:at + 9])
            return ("jpeg", width, height)
        at += 2 + length
    raise AssertionError("no size in this JPEG")


def turned(jpeg, orientation):
    """The same JPEG from a camera that was held another way."""
    exif = b"Exif\0\0" + b"MM\0\x2a\0\0\0\x08" + struct.pack(">H", 1) + struct.pack(">HHIHH", 0x0112, 3, 1, orientation, 0) + b"\0\0\0\0"
    return jpeg[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + jpeg[2:]


def noise(width, height):
    """A PNG that is as large as its pixels, three bytes each."""
    row = 1 + 3 * width
    raw = bytearray(os.urandom(row * height))
    raw[::row] = bytes(height)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(raw), 0)) + chunk(b"IEND", b"")


def gif(width, height):
    """A GIF of two colours whose codes are never longer than eight bits."""
    codes = []
    for y in range(height):
        for x in range(width):
            if (y * width + x) % 100 == 0:
                codes.append(128)
            codes.append(y // 8 % 2)
    data = bytes([*codes, 129])
    blocks = b"".join(bytes([len(data[i:i + 255])]) + data[i:i + 255] for i in range(0, len(data), 255))
    colours = bytes([200, 30, 30, 30, 30, 200]) + bytes(126 * 3)
    return b"GIF89a" + struct.pack("<HHBBB", width, height, 0xF6, 0, 0) + colours + b"," + struct.pack("<HHHHB", 0, 0, width, height, 0) + b"\x07" + blocks + b"\0;"


def webp(width, height, colour=(200, 30, 30)):
    """A WebP without loss, in one colour: each of its five codes has one symbol, so the pixels take no bits."""
    bits = [(0x2F, 8), (width - 1, 14), (height - 1, 14), (0, 1), (0, 3), (0, 1), (0, 1), (0, 1)]
    red, green, blue = colour
    for symbol in (green, red, blue, 255, 0):
        bits += [(1, 1), (0, 1), (1, 1), (symbol, 8)]
    value = at = 0
    for number, size in bits:
        value |= number << at
        at += size
    data = value.to_bytes((at + 7) // 8, "little")
    data += b"\0" * (len(data) % 2)
    body = b"WEBPVP8L" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def bmp(width, height, colour=(200, 30, 30)):
    row = bytes(reversed(colour)) * width
    data = (row + bytes(-len(row) % 4)) * height
    return b"BM" + struct.pack("<IHHI", 54 + len(data), 0, 0, 54) + struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, len(data), 0, 0, 0, 0) + data
