"""Radio format shared by the base station and the mowers (Ebyte E22 in transparent mode).

Frame: "BM" type seq part length payload crc16      part: high 4 bits = index, low 4 bits = last index
At most 240 bytes, so that one frame is one LoRa packet.
"""
import binascii, struct, time

RTCM, ALERT, STATUS, COMMAND = 1, 2, 3, 4
CLEAR_AREA = 1           # ALERT payload: for all mowers
COMMANDS = {"charge": 1}  # COMMAND payload: mower number, command
MAX_PAYLOAD = 232
STATES = ["IDLE", "MOWING", "DRIVING", "DOCKING", "CHARGING", "PAUSED", "ERROR", "CLEARING", "WAITING"]
FIXES = ["NONE", "GPS", "FLOAT", "FIXED"]


def frame(kind, seq, payload, index=0, last=0):
    body = struct.pack("BBBB", kind, seq & 255, index << 4 | last, len(payload)) + payload
    return b"BM" + body + struct.pack(">H", binascii.crc_hqx(body, 0xFFFF))


def split(kind, seq, data):
    parts = [data[i:i + MAX_PAYLOAD] for i in range(0, len(data), MAX_PAYLOAD)]
    if len(parts) > 16:
        raise ValueError("message too long")
    return [frame(kind, seq, p, i, len(parts) - 1) for i, p in enumerate(parts)]


def airtime(size, bps):
    """Estimated seconds on air of one packet. TODO: check against the AUX pin of the module."""
    return size * 8 / bps + 0.02


class Receiver:
    """Bytes from the radio in, complete messages (kind, seq, data) out."""

    def __init__(self):
        self.buf = b""
        self.last = 0.0
        self.parts = {}      # (kind, seq) -> [time, last index, {index: payload}]
        self.bad = 0

    def feed(self, data, now=None):
        now = now or time.monotonic()
        if data:
            # A frame arrives in one go. After a pause the old rest is a cut-off frame, which must not
            # swallow the start of the next one (that could be an alert).
            if now - self.last > 0.3:
                self.buf = b""
            self.last = now
        self.buf += data
        out = []
        while True:
            start = self.buf.find(b"BM")
            if start < 0:
                self.buf = self.buf[-1:] if self.buf.endswith(b"B") else b""
                return out
            self.buf = self.buf[start:]
            if len(self.buf) < 6:
                return out
            size = 8 + self.buf[5]
            if self.buf[5] > MAX_PAYLOAD:
                self.buf = self.buf[2:]
                continue
            if len(self.buf) < size:
                return out
            body = self.buf[2:size - 2]
            if binascii.crc_hqx(body, 0xFFFF) != int.from_bytes(self.buf[size - 2:size], "big"):
                self.bad += 1
                self.buf = self.buf[2:]      # search on, a good frame may start inside
                continue
            self.buf = self.buf[size:]
            kind, seq, part, _ = body[:4]
            index, last = part >> 4, part & 15
            self.parts = {k: v for k, v in self.parts.items() if now - v[0] < 5}
            entry = self.parts.setdefault((kind, seq), [now, last, {}])
            entry[2][index] = body[4:]
            if len(entry[2]) == last + 1:
                del self.parts[(kind, seq)]
                out.append((kind, seq, b"".join(entry[2][i] for i in sorted(entry[2]))))



_STATUS = struct.Struct(">BiiBBBBbBBB")


def pack_status(mower, lat, lon, heading, state, battery, fix, speed, fast=False, last_alert=0, last_command=0):
    return _STATUS.pack(mower, round(lat * 1e7), round(lon * 1e7), round(heading / 2) % 180, STATES.index(state),
                        255 if battery is None else round(battery), FIXES.index(fix),
                        max(-127, min(127, round(speed * 10))), int(fast), last_alert, last_command)


def unpack_status(data):
    m, lat, lon, heading, state, battery, fix, speed, fast, alert, command = _STATUS.unpack(data)
    return {"mower": m, "lat": lat / 1e7, "lon": lon / 1e7, "heading": heading * 2, "state": STATES[state],
            "battery": None if battery == 255 else battery, "fix": FIXES[fix], "speed": speed / 10,
            "fast": bool(fast), "last_alert": alert, "last_command": command}
