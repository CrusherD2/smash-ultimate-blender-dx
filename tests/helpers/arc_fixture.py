"""Builds small made-up data.arc files."""
import struct
from zlib import crc32

FILE_SECTION = 0x100
REGIONAL = 1 << 15


def hash40(name):
    data = name.encode()
    return len(data) << 32 | crc32(data)


def _hashed(name, index=0):
    return struct.pack('<Q', hash40(name) | index << 40)


def frame(data):
    """``data`` as a zstd frame of blocks that aren't compressed."""
    out = bytearray(struct.pack('<IBI', 0xFD2FB528, 0xA0, len(data)))
    blocks = [data[at:at + 0x10000] for at in range(0, len(data), 0x10000)] or [b'']
    for index, block in enumerate(blocks):
        out += struct.pack('<I', len(block) << 3 | (index == len(blocks) - 1))[:3] + block
    return bytes(out)


def unframe(data, size):
    """The opposite of ``frame``, for Pythons without zstd."""
    at, out = 9, bytearray()
    while True:
        header = int.from_bytes(data[at:at + 3], 'little')
        out += data[at + 3:at + 3 + (header >> 3)]
        at += 3 + (header >> 3)
        if header & 1:
            return bytes(out)


def build_arc(files, streams=None):
    """``(bytes, names)`` of an arc with ``files`` by path: bytes, or a list with one for each of
    the 15 regions. ``streams`` are by their ``stream:/`` paths. Every other file is compressed."""
    streams = streams or {}
    data, datas = bytearray(), []
    paths, infos, to_datas, names = bytearray(), bytearray(), bytearray(), set()
    for index, (path, contents) in enumerate(files.items()):
        parent, _, name = path.rpartition('/')
        # The game's own list has folders with and without a slash at the end.
        parent += '/' if index % 2 else ''
        names |= {parent, name}
        paths += _hashed(path, index) + _hashed('ext') + _hashed(parent) + _hashed(name)
        regional = isinstance(contents, list)
        infos += struct.pack('<4I', 0, 0, len(datas), REGIONAL if regional else 0)
        for version in contents if regional else [contents]:
            data += bytes(-len(data) % 4)
            stored = version if index % 2 else frame(version)
            to_datas += struct.pack('<3I', 0, len(datas), 0)
            datas.append(struct.pack('<4I', len(data) // 4, len(stored), len(version), 0 if index % 2 else 3))
            data += stored
    stream_entries, stream_datas = bytearray(), bytearray()
    for index, (path, contents) in enumerate(streams.items()):
        names.add(path)
        stream_entries += _hashed(path, index) + struct.pack('<I', 0)
        stream_datas += struct.pack('<2Q', len(contents), FILE_SECTION + len(data))
        data += contents

    counts = [0] * 64
    counts[1] = counts[2] = counts[6] = len(files)
    counts[4] = 1
    counts[7] = counts[8] = len(datas)
    number = len(streams)
    table = b''.join((
        struct.pack('<64I', *counts),
        struct.pack('<4I', 0, number, number, number),
        bytes(8 * number), stream_entries, struct.pack(f'<{number}I', *range(number)), stream_datas,
        struct.pack('<2I', 0, 0),
        paths, b''.join(struct.pack('<2I', 0, index) for index in range(len(files))),
        bytes(28), infos, to_datas, *datas,
    ))
    packed = frame(table)
    header = struct.pack('<6Q', 0xABCDEF9876543210, 0, FILE_SECTION, 0, FILE_SECTION + len(data), 0)
    arc = header.ljust(FILE_SECTION, b'\0') + data + struct.pack('<4I', 0x10, len(table), len(packed), 0) + packed
    return arc, '\n'.join(sorted(names))
