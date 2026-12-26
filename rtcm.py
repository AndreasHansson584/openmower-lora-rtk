"""RTCM3 helpers: cut frames out of a stream, keep only wanted signals, shrink MSM7 to MSM4, make message 1006."""
import math

# RTCM 3.3 MSM signal ID (1..32) -> RINEX code, per system
SIG = {
    "GPS": {2: "1C", 3: "1P", 4: "1W", 8: "2C", 9: "2P", 10: "2W", 15: "2S", 16: "2L", 17: "2X",
            22: "5I", 23: "5Q", 24: "5X", 30: "1S", 31: "1L", 32: "1X"},
    "GLO": {2: "1C", 3: "1P", 8: "2C", 9: "2P"},
    "GAL": {2: "1C", 3: "1A", 4: "1B", 5: "1X", 6: "1Z", 8: "6C", 9: "6A", 10: "6B", 11: "6X",
            12: "6Z", 14: "7I", 15: "7Q", 16: "7X", 18: "8I", 19: "8Q", 20: "8X", 22: "5I", 23: "5Q", 24: "5X"},
    "BDS": {2: "2I", 3: "2Q", 4: "2X", 8: "6I", 9: "6Q", 10: "6X", 14: "7I", 15: "7Q", 16: "7X",
            22: "5D", 23: "5P", 24: "5X", 25: "7D", 30: "1D", 31: "1P", 32: "1X"},
    "QZS": {2: "1C", 9: "6S", 10: "6L", 11: "6X", 15: "2S", 16: "2L", 17: "2X", 22: "5I", 23: "5Q", 24: "5X",
            30: "1S", 31: "1L", 32: "1X"},
}
SYS_OF = {107: "GPS", 108: "GLO", 109: "GAL", 111: "QZS", 112: "BDS"}

# field widths (bits): satellite fields, then signal (cell) fields, per MSM type
SAT_F = {4: [8, 10], 5: [8, 4, 10, 14], 6: [8, 10], 7: [8, 4, 10, 14]}
SIG_F = {4: [15, 22, 4, 1, 6], 5: [15, 22, 4, 1, 6, 15], 6: [20, 24, 10, 1, 10], 7: [20, 24, 10, 1, 10, 15]}
HDR_BITS = 169   # 12+12+30+1+3+7+2+2+1+3 = 73, + 64 sat mask + 32 sig mask

class BitReader:
    def __init__(self, b): self.b, self.p = b, 0
    def get(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | ((self.b[self.p >> 3] >> (7 - (self.p & 7))) & 1); self.p += 1
        return v

class BitWriter:
    def __init__(self): self.bits = []
    def put(self, v, n):
        for i in range(n - 1, -1, -1):
            self.bits.append((v >> i) & 1)
    def bytes(self):
        bits = self.bits + [0] * (-len(self.bits) % 8)
        return bytes(int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))

def crc24q(data):
    crc = 0
    for b in data:
        crc ^= b << 16
        for _ in range(8):
            crc <<= 1
            if crc & 0x1000000:
                crc ^= 0x1864CFB
    return crc & 0xFFFFFF

def msg_type(frame):
    return (frame[3] << 4) | (frame[4] >> 4)

def trim_msm(frame, keep):
    """frame: complete RTCM3 frame (D3 .. CRC). keep: {"GPS": {"1C","2L",...}, ...}.
    Non-MSM messages and systems without a keep entry are returned unchanged."""
    mt = msg_type(frame)
    sysn, kind = SYS_OF.get(mt // 10), mt % 10
    if sysn is None or kind not in SAT_F or sysn not in keep:
        return frame
    body = frame[3:-3]
    r = BitReader(body)
    hdr = r.get(73)
    satmask, sigmask = r.get(64), r.get(32)
    sats = [i for i in range(64) if satmask >> (63 - i) & 1]
    sigs = [i for i in range(32) if sigmask >> (31 - i) & 1]
    ns, ng = len(sats), len(sigs)
    cellmask = [r.get(1) for _ in range(ns * ng)]
    satvals = [[r.get(w) for _ in range(ns)] for w in SAT_F[kind]]
    ncell = sum(cellmask)
    cellvals = [[r.get(w) for _ in range(ncell)] for w in SIG_F[kind]]

    keep_sig = [j for j, s in enumerate(sigs) if SIG[sysn].get(s + 1) in keep[sysn]]
    # map each cell to (sat index, sig index)
    cells, k = [], 0
    for si in range(ns):
        for gj in range(ng):
            if cellmask[si * ng + gj]:
                cells.append((si, gj, k)); k += 1
    kept_cells = [(si, gj, k) for si, gj, k in cells if gj in keep_sig]
    keep_sat = sorted({si for si, _, _ in kept_cells})
    if not kept_cells:
        return None
    new_sigs = [sigs[j] for j in keep_sig if any(gj == j for _, gj, _ in kept_cells)]
    new_sig_idx = {sigs.index(s): n for n, s in enumerate(new_sigs)}
    nsi = {si: n for n, si in enumerate(keep_sat)}

    w = BitWriter()
    w.put(hdr, 73)
    w.put(sum(1 << (63 - sats[si]) for si in keep_sat), 64)
    w.put(sum(1 << (31 - s) for s in new_sigs), 32)
    cm = [0] * (len(keep_sat) * len(new_sigs))
    for si, gj, _ in kept_cells:
        cm[nsi[si] * len(new_sigs) + new_sig_idx[gj]] = 1
    for bit in cm:
        w.put(bit, 1)
    for f, width in enumerate(SAT_F[kind]):
        for si in keep_sat:
            w.put(satvals[f][si], width)
    # cells must stay in sat-major, then signal order
    order = sorted(kept_cells, key=lambda c: (nsi[c[0]], new_sig_idx[c[1]]))
    for f, width in enumerate(SIG_F[kind]):
        for _, _, k in order:
            w.put(cellvals[f][k], width)
    nb = w.bytes()
    head = bytes([0xD3, (len(nb) >> 8) & 3, len(nb) & 0xFF]) + nb
    return head + crc24q(head).to_bytes(3, "big")

def parse_keep(text):
    """'GPS:1C,2L,2X,5Q GAL:1C,7Q' -> dict"""
    out = {}
    for part in text.split():
        sysn, _, codes = part.partition(":")
        out[sysn.upper()] = set(c.strip() for c in codes.split(",") if c.strip())
    return out


def finish(body):
    head = bytes([0xD3, len(body) >> 8 & 3, len(body) & 255]) + body
    return head + crc24q(head).to_bytes(3, "big")


def frames(buf):
    """-> (list of good frames, rest of the buffer)"""
    out = []
    while True:
        i = buf.find(b"\xd3")
        if i < 0:
            return out, b""
        buf = buf[i:]
        if len(buf) < 6:
            return out, buf
        size = ((buf[1] & 3) << 8 | buf[2]) + 6
        if buf[1] & 0xFC:
            buf = buf[1:]
            continue
        if len(buf) < size:
            return out, buf
        if crc24q(buf[:size - 3]) == int.from_bytes(buf[size - 3:size], "big") and size > 8:
            out.append(buf[:size])
            buf = buf[size:]
        else:
            buf = buf[1:]


def is_msm(frame):
    mt = msg_type(frame)
    return mt // 10 in SYS_OF and 4 <= mt % 10 <= 7


def more_follow(frame):
    """The MSM 'multiple message' bit: more messages of the same epoch follow."""
    return bool(frame[3 + 54 // 8] >> (7 - 54 % 8) & 1)


def set_more_follow(frame, more):
    body = bytearray(frame[3:-3])
    bit = 1 << (7 - 54 % 8)
    body[54 // 8] = body[54 // 8] | bit if more else body[54 // 8] & ~bit
    return finish(bytes(body))


def station_id(frame):
    return (frame[4] & 15) << 8 | frame[5]


def _rescale(value, bits_in, bits_out, shift):
    """Signed field to a coarser one; the lowest value means 'invalid' in both."""
    if value == 1 << (bits_in - 1):
        return 1 << (bits_out - 1)
    if value >> (bits_in - 1):
        value -= 1 << bits_in
    limit = (1 << (bits_out - 1)) - 1
    value = max(-limit, min(limit, math.floor(value / (1 << shift) + 0.5)))
    return value & ((1 << bits_out) - 1)


def _lock(i):
    """Lock time indicator DF407 (MSM6/7) -> DF402 (MSM4/5)"""
    if i < 64:
        ms = i
    else:
        k = (i - 64) // 32
        ms = (64 << k) + (i - 64 - 32 * k) * (2 << k)
    return min(15, max(0, ms.bit_length() - 5))


def msm7_to_msm4(frame):
    if msg_type(frame) % 10 != 7 or not is_msm(frame):
        return frame
    r, w = BitReader(frame[3:-3]), BitWriter()
    w.put(r.get(12) - 3, 12)
    w.put(r.get(61), 61)
    satmask, sigmask = r.get(64), r.get(32)
    w.put(satmask, 64)
    w.put(sigmask, 32)
    sats, cells = bin(satmask).count("1"), 0
    for _ in range(sats * bin(sigmask).count("1")):
        bit = r.get(1)
        cells += bit
        w.put(bit, 1)
    sat = [[r.get(n) for _ in range(sats)] for n in SAT_F[7]]
    sig = [[r.get(n) for _ in range(cells)] for n in SIG_F[7]]
    for v in sat[0]: w.put(v, 8)                               # rough range, ms
    for v in sat[2]: w.put(v, 10)                              # rough range, fraction
    for v in sig[0]: w.put(_rescale(v, 20, 15, 5), 15)         # pseudorange
    for v in sig[1]: w.put(_rescale(v, 24, 22, 2), 22)         # carrier phase
    for v in sig[2]: w.put(_lock(v), 4)
    for v in sig[3]: w.put(v, 1)                               # half cycle
    for v in sig[4]: w.put(min(63, (v + 8) >> 4), 6)           # signal strength
    return finish(w.bytes())


def shrink_epoch(epoch, keep):
    """All MSM frames of one epoch -> small MSM4 frames with only the wanted systems and signals."""
    out = []
    for f in epoch:
        if SYS_OF[msg_type(f) // 10] in keep:
            f = trim_msm(msm7_to_msm4(f), keep)
            if f:
                out.append(f)
    return [set_more_follow(f, i < len(out) - 1) for i, f in enumerate(out)]


def message_1006(station, lat, lon, height):
    """Base antenna position (WGS84/ETRS89 degrees and metres)."""
    a, e2 = 6378137.0, 6.69437999014e-3
    p, q = math.radians(lat), math.radians(lon)
    n = a / math.sqrt(1 - e2 * math.sin(p) ** 2)
    xyz = ((n + height) * math.cos(p) * math.cos(q), (n + height) * math.cos(p) * math.sin(q),
           (n * (1 - e2) + height) * math.sin(p))
    x, y, z = (round(v * 1e4) & (1 << 38) - 1 for v in xyz)
    w = BitWriter()
    for value, bits in ((1006, 12), (station, 12), (0, 6), (1, 1), (0, 1), (1, 1), (0, 1), (x, 38), (0, 1), (0, 1),
                        (y, 38), (0, 2), (z, 38), (0, 16)):
        w.put(value, bits)
    return finish(w.bytes())
