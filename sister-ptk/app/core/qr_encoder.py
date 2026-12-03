"""
Pure-Python minimal QR Code (Version 2 / 3 / 4, Error Correction Level L, Byte Mode)
generator producing crisp, scannable ISO/IEC 18004 SVG strings with zero external dependencies.
"""

# Galois Field GF(256) with primitive polynomial 0x11d
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        next_poly = [0] * (len(poly) + 1)
        factor = _GF_EXP[i]
        for j, coef in enumerate(poly):
            next_poly[j] ^= coef
            next_poly[j + 1] ^= _gf_mul(coef, factor)
        poly = next_poly
    return poly


def _rs_remainder(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_generator_poly(ec_count)
    res = list(data) + [0] * ec_count
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(1, len(gen)):
                res[i + j] ^= _gf_mul(gen[j], coef)
    return res[len(data):]


# Version specs for EC Level L (single block): (version, size, total_codewords, ec_codewords, align_centers)
_VERSIONS_L = [
    (1, 21, 26, 7, []),
    (2, 25, 44, 10, [6, 18]),
    (3, 29, 70, 15, [6, 22]),
    (4, 33, 100, 20, [6, 26]),
    (5, 37, 134, 26, [6, 30]),
]

# Format info bits for EC Level L (01) and Mask 0 (000) -> 15-bit BCH + XOR 0x5412 = 0x77c4
_FORMAT_L_MASK0 = 0x77C4


def _build_qr_matrix(payload: str) -> list[list[int]]:
    raw = payload.encode("utf-8")
    chosen = None
    for spec in _VERSIONS_L:
        _, _, total_cw, ec_cw, _ = spec
        data_cw = total_cw - ec_cw
        # 4-bit mode (0100) + 8-bit length + 8*len(raw) + 4-bit terminator
        if len(raw) + 2 <= data_cw:
            chosen = spec
            break
    if chosen is None:
        raw = raw[:100]
        chosen = _VERSIONS_L[-1]

    ver, size, total_cw, ec_cw, align = chosen
    data_cw = total_cw - ec_cw

    bits: list[int] = []
    # Mode: Byte (0100)
    bits.extend([0, 1, 0, 0])
    # Length (8 bits for versions 1-9)
    n = len(raw)
    for shift in range(7, -1, -1):
        bits.append((n >> shift) & 1)
    for b in raw:
        for shift in range(7, -1, -1):
            bits.append((b >> shift) & 1)

    max_bits = data_cw * 8
    term_len = min(4, max_bits - len(bits))
    bits.extend([0] * term_len)
    while len(bits) % 8 != 0:
        bits.append(0)

    data_bytes = []
    for i in range(0, len(bits), 8):
        val = 0
        for b in bits[i : i + 8]:
            val = (val << 1) | b
        data_bytes.append(val)

    pad_cycle = [0xEC, 0x11]
    idx = 0
    while len(data_bytes) < data_cw:
        data_bytes.append(pad_cycle[idx % 2])
        idx += 1

    ec_bytes = _rs_remainder(data_bytes, ec_cw)
    all_bytes = data_bytes + ec_bytes
    stream = []
    for b in all_bytes:
        for shift in range(7, -1, -1):
            stream.append((b >> shift) & 1)

    matrix = [[None for _ in range(size)] for _ in range(size)]
    is_func = [[False for _ in range(size)] for _ in range(size)]

    def set_func(r: int, c: int, val: int):
        if 0 <= r < size and 0 <= c < size:
            matrix[r][c] = val
            is_func[r][c] = True

    def place_finder(top: int, left: int):
        for r in range(-1, 8):
            for c in range(-1, 8):
                rr, cc = top + r, left + c
                if 0 <= rr < size and 0 <= cc < size:
                    in_outer = 0 <= r <= 6 and 0 <= c <= 6
                    on_border = r in (0, 6) or c in (0, 6)
                    in_center = 2 <= r <= 4 and 2 <= c <= 4
                    set_func(rr, cc, 1 if (in_outer and (on_border or in_center)) else 0)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        set_func(6, i, 1 if i % 2 == 0 else 0)
        set_func(i, 6, 1 if i % 2 == 0 else 0)

    # Alignment patterns
    for r in align:
        for c in align:
            if (r == 6 and c == 6) or (r == 6 and c == size - 7) or (r == size - 7 and c == 6):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if max(abs(dr), abs(dc)) in (0, 2) else 0
                    set_func(r + dr, c + dc, val)

    # Dark module
    set_func(4 * ver + 9, 8, 1)

    # Reserve format info areas
    for i in range(9):
        if not is_func[8][i]:
            set_func(8, i, 0)
        if not is_func[i][8]:
            set_func(i, 8, 0)
    for i in range(8):
        set_func(8, size - 1 - i, 0)
        set_func(size - 1 - i, 8, 0)

    # Place data bits with Mask 0: (r + c) % 2 == 0
    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[row][c]:
                    bit = stream[bit_idx] if bit_idx < len(stream) else 0
                    bit_idx += 1
                    if (row + c) % 2 == 0:
                        bit ^= 1
                    matrix[row][c] = bit
        upward = not upward
        col -= 2

    # Write format info bits (15 bits, MSB first)
    fmt_bits = [(_FORMAT_L_MASK0 >> i) & 1 for i in range(14, -1, -1)]
    # Top-left horizontal & vertical
    coords1 = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    coords2 = [
        (size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8),
        (size - 5, 8), (size - 6, 8), (size - 7, 8),
        (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5),
        (8, size - 4), (8, size - 3), (8, size - 2), (8, size - 1),
    ]
    for i in range(15):
        r1, c1 = coords1[i]
        r2, c2 = coords2[i]
        matrix[r1][c1] = fmt_bits[i]
        matrix[r2][c2] = fmt_bits[i]

    return matrix


def generate_qr_svg(payload: str, pixel_size: int = 180, quiet_zone: int = 2) -> str:
    matrix = _build_qr_matrix(payload)
    n = len(matrix)
    total = n + quiet_zone * 2
    rects = []
    for r in range(n):
        for c in range(n):
            if matrix[r][c] == 1:
                rects.append(f'<rect x="{c + quiet_zone}" y="{r + quiet_zone}" width="1" height="1" fill="#0B1F3A"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{pixel_size}" height="{pixel_size}" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="#FFFFFF"/>'
        f'{"".join(rects)}</svg>'
    )
