"""FFLZ (method 4) token tools for X-Pro1 3.82: tokenize, stats, encode."""
import struct

def tokenize(stream):
    """stream = section bytes in inverted view, starting at the 20-byte header.
    Returns header tuple and list of tokens (pos_in_stream, kind, length, distance, out_pos)."""
    unpacked, packed, pages, psz, tag = struct.unpack_from('<5I', stream, 0)
    toks = []; pos = 20; end = 20 + packed; out = 0
    while pos < end:
        t = stream[pos]
        if t < 0x80:
            toks.append((pos, 'L', t, 0, out)); out += t; pos += 1 + t
        else:
            b = stream[pos + 1]; ln = b & 15; d = ((t & 127) << 4) | (b >> 4)
            toks.append((pos, 'C', ln, d, out)); out += ln; pos += 2
    assert pos == end and out == unpacked, (hex(pos), hex(end), hex(out), hex(unpacked))
    return (unpacked, packed, pages, psz, tag), toks

def decode(stream):
    (unpacked, packed, *_), toks = tokenize(stream)
    out = bytearray()
    for pos, k, ln, d, o in toks:
        if k == 'L': out += stream[pos + 1:pos + 1 + ln]
        else:
            for _ in range(ln): out.append(out[-d])
    return bytes(out)
