"""Phase 5 Security: 100% Python stdlib RFC 6238 TOTP, Recovery Codes & ISO-18004 QR SVG."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse
from typing import List, Optional, Tuple


def generate_totp_secret() -> str:
    """Generate a 160-bit Base32 TOTP secret without '=' padding."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def build_otpauth_uri(secret_b32: str, username: str, issuer: str = "HomeGuard AI") -> str:
    label = urllib.parse.quote(f"{issuer}:{username}")
    params = urllib.parse.urlencode(
        {"secret": secret_b32, "issuer": issuer, "algorithm": "SHA1", "digits": "6", "period": "30"}
    )
    return f"otpauth://totp/{label}?{params}"


def _decode_b32(secret_b32: str) -> bytes:
    cleaned = secret_b32.strip().replace(" ", "").upper()
    pad = "=" * ((8 - len(cleaned) % 8) % 8)
    return base64.b32decode((cleaned + pad).encode("ascii"))


def totp_code_at(secret_b32: str, timestamp: Optional[float] = None, step: int = 30, digits: int = 6) -> str:
    """Compute 6-digit RFC 6238 TOTP code at given Unix timestamp."""
    ts = time.time() if timestamp is None else timestamp
    counter = int(ts // step)
    key = _decode_b32(secret_b32)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def verify_totp_code(
    secret_b32: str, code: str, timestamp: Optional[float] = None, window: int = 1
) -> bool:
    """Verify a 6-digit TOTP code with ±window*30s clock tolerance using constant-time compare."""
    cleaned = (code or "").strip().replace(" ", "")
    if len(cleaned) != 6 or not cleaned.isdigit():
        return False
    ts = time.time() if timestamp is None else timestamp
    for offset in range(-window, window + 1):
        expected = totp_code_at(secret_b32, timestamp=ts + offset * 30)
        if hmac.compare_digest(cleaned, expected):
            return True
    return False


def generate_recovery_codes(count: int = 8) -> List[str]:
    """Generate 8 one-time recovery codes (format XXXX-XXXX)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    codes: List[str] = []
    for _ in range(count):
        p1 = "".join(secrets.choice(alphabet) for _ in range(4))
        p2 = "".join(secrets.choice(alphabet) for _ in range(4))
        codes.append(f"{p1}-{p2}")
    return codes


# --- Compact Pure-Python ISO/IEC 18004 QR Code Matrix & SVG Generator (Byte Mode, ECC L, V1-V10) ---

# Total data codewords & ECC codewords per single block (ECC Level L, Versions 1..10)
# Format: version -> (total_data_cw, ecc_cw_per_block, num_blocks_g1, data_cw_g1, num_blocks_g2, data_cw_g2, align_coords)
_QR_SPECS = {
    1: (19, 7, 1, 19, 0, 0, []),
    2: (34, 10, 1, 34, 0, 0, [6, 18]),
    3: (55, 15, 1, 55, 0, 0, [6, 22]),
    4: (80, 20, 1, 80, 0, 0, [6, 26]),
    5: (108, 26, 1, 108, 0, 0, [6, 30]),
    6: (136, 18, 2, 68, 0, 0, [6, 34]),
    7: (156, 20, 2, 78, 0, 0, [6, 22, 38]),
    8: (194, 24, 2, 97, 0, 0, [6, 24, 42]),
    9: (232, 30, 2, 116, 0, 0, [6, 26, 46]),
    10: (274, 18, 2, 68, 2, 69, [6, 28, 50]),
}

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


def _rs_generator_poly(degree: int) -> List[int]:
    poly = [1]
    for i in range(degree):
        next_poly = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coeff in enumerate(poly):
            next_poly[j] ^= coeff
            next_poly[j + 1] ^= _gf_mul(coeff, root)
        poly = next_poly
    return poly


def _rs_encode(data: List[int], ecc_len: int) -> List[int]:
    gen = _rs_generator_poly(ecc_len)
    rem = [0] * ecc_len
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        for j in range(ecc_len):
            rem[j] ^= _gf_mul(gen[j + 1], factor)
    return rem


def generate_qr_matrix(text: str) -> List[List[int]]:
    """Encode UTF-8 text into a 2D QR module matrix (1=dark, 0=light) using ECC Level L."""
    payload = text.encode("utf-8")
    ver = 1
    for v, spec in _QR_SPECS.items():
        cap = spec[0]
        header_bytes = 2 if v <= 9 else 3
        if len(payload) + header_bytes <= cap:
            ver = v
            break
    else:
        raise ValueError("Text too long for QR V1-V10")

    total_dcw, ecc_len, nb1, dcw1, nb2, dcw2, align_pos = _QR_SPECS[ver]
    bits: List[int] = [0, 1, 0, 0]  # Byte mode (0100)
    cc_bits = 8 if ver <= 9 else 16
    for i in range(cc_bits - 1, -1, -1):
        bits.append((len(payload) >> i) & 1)
    for b in payload:
        for i in range(7, -1, -1):
            bits.append((b >> i) & 1)

    max_bits = total_dcw * 8
    for _ in range(min(4, max_bits - len(bits))):
        bits.append(0)
    while len(bits) % 8 != 0:
        bits.append(0)

    codewords = [
        int("".join(str(bit) for bit in bits[i : i + 8]), 2)
        for i in range(0, len(bits), 8)
    ]
    pads = [0xEC, 0x11]
    idx = 0
    while len(codewords) < total_dcw:
        codewords.append(pads[idx % 2])
        idx += 1

    blocks_data: List[List[int]] = []
    blocks_ecc: List[List[int]] = []
    pos = 0
    for _ in range(nb1):
        blk = codewords[pos : pos + dcw1]
        pos += dcw1
        blocks_data.append(blk)
        blocks_ecc.append(_rs_encode(blk, ecc_len))
    for _ in range(nb2):
        blk = codewords[pos : pos + dcw2]
        pos += dcw2
        blocks_data.append(blk)
        blocks_ecc.append(_rs_encode(blk, ecc_len))

    final_bytes: List[int] = []
    max_blk_len = max(len(b) for b in blocks_data)
    for i in range(max_blk_len):
        for b in blocks_data:
            if i < len(b):
                final_bytes.append(b[i])
    for i in range(ecc_len):
        for e in blocks_ecc:
            final_bytes.append(e[i])

    size = ver * 4 + 17
    matrix: List[List[Optional[int]]] = [[None] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            matrix[r][c] = val
            is_func[r][c] = True

    def place_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                val = (
                    1
                    if (
                        0 <= dr <= 6
                        and 0 <= dc <= 6
                        and (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4))
                    )
                    else 0
                )
                set_func(top + dr, left + dc, val)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    for i in range(8, size - 8):
        set_func(6, i, 1 if i % 2 == 0 else 0)
        set_func(i, 6, 1 if i % 2 == 0 else 0)

    for ar in align_pos:
        for ac in align_pos:
            if (ar == 6 and ac == 6) or (ar == 6 and ac == size - 7) or (ar == size - 7 and ac == 6):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (max(abs(dr), abs(dc)) in (0, 2)) else 0
                    set_func(ar + dr, ac + dc, val)

    # Reserve format info & dark module
    for i in range(9):
        if not is_func[8][i]:
            set_func(8, i, 0)
        if not is_func[i][8]:
            set_func(i, 8, 0)
    for i in range(8):
        set_func(8, size - 1 - i, 0)
        set_func(size - 1 - i, 8, 0)
    set_func(size - 8, 8, 1)

    if ver >= 7:
        rem = ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        v_bits = (ver << 12) | rem
        for i in range(18):
            bit = (v_bits >> i) & 1
            a, b = i // 3, i % 3 + size - 11
            set_func(b, a, bit)
            set_func(a, b, bit)

    # Zig-zag data placement
    stream_bits: List[int] = []
    for byte in final_bytes:
        for i in range(7, -1, -1):
            stream_bits.append((byte >> i) & 1)

    bit_idx = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    bit = stream_bits[bit_idx] if bit_idx < len(stream_bits) else 0
                    bit_idx += 1
                    # Mask 0: (r + c) % 2 == 0
                    if (r + c) % 2 == 0:
                        bit ^= 1
                    matrix[r][c] = bit
        upward = not upward
        col -= 2

    # Format info for ECC L (01) + Mask 0 (000) -> data = 0b01000
    fmt_data = (0b01 << 3) | 0b000
    rem = fmt_data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    fmt_bits = ((fmt_data << 10) | rem) ^ 0x5412

    for i in range(6):
        set_func(8, i, (fmt_bits >> (14 - i)) & 1)
    set_func(8, 7, (fmt_bits >> 8) & 1)
    set_func(8, 8, (fmt_bits >> 7) & 1)
    set_func(7, 8, (fmt_bits >> 6) & 1)
    for i in range(9, 15):
        set_func(14 - i, 8, (fmt_bits >> (14 - i)) & 1)

    for i in range(8):
        set_func(8, size - 8 + i, (fmt_bits >> (7 - i)) & 1)
    for i in range(7):
        set_func(size - 1 - i, 8, (fmt_bits >> (14 - i)) & 1)

    return [[int(cell or 0) for cell in row] for row in matrix]


def generate_qr_svg(text: str, border: int = 3) -> str:
    """Render QR code matrix as compact, crisp inline SVG."""
    mat = generate_qr_matrix(text)
    n = len(mat)
    dim = n + border * 2
    rects = []
    for r in range(n):
        for c in range(n):
            if mat[r][c] == 1:
                rects.append(f"M{c + border},{r + border}h1v1h-1z")
    path_d = "".join(rects)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'shape-rendering="crispEdges">'
        f'<rect width="{dim}" height="{dim}" fill="#ffffff"/>'
        f'<path d="{path_d}" fill="#0b0f17"/></svg>'
    )
