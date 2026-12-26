#!/usr/bin/env python3
"""Base station side of the radio link.

Sends over LoRa: small RTK corrections made from RTKBase's stream, "clear the area" alerts and commands.
Receives: mower status, passed on to the web page.

Alerts and commands come as UDP packets to alert_port from this computer (a web page, a sensor):
  {"action": "clear_area", "source": "web", "text": "Children on the lawn"}
  {"action": "charge", "mower": 1, "source": "web"}
The answer is {"ok": true} or {"error": "..."}. By hand:
  python3 base_link.py --alert "Test"
Settings are in link.json.
"""
import argparse, collections, json, queue, random, re, socket, threading, time, urllib.request
from pathlib import Path

import serial

import proto, rtcm

HERE = Path(__file__).resolve().parent
ALERT_TIMES = (0, 3, 8)      # an alert is sent three times, in case one is lost
COMMAND_TIMES = (0, 2, 5, 10, 20, 35)      # a command is repeated until the mower confirms it
COMMAND_TEXT = {"charge": "Go to charge"}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


class Budget:
    """Radio time used in the last hour."""

    def __init__(self, limit, reserve):
        self.limit, self.reserve = limit, reserve
        self.sent = collections.deque()      # (time, seconds, class)

    def used(self, cls=None):
        old = time.monotonic() - 3600
        while self.sent and self.sent[0][0] < old:
            self.sent.popleft()
        return sum(s for _, s, c in self.sent if cls in (None, c))

    def add(self, seconds, cls):
        self.sent.append((time.monotonic(), seconds, cls))

    def allows(self, seconds, cls, hold_interval):
        left = self.limit - self.used() - seconds
        if cls == "alert":
            return left >= 0
        if left < self.reserve:
            return False
        # Fast updates must never eat the time needed to keep the other mowers fixed.
        spare = self.limit - self.reserve - 3600 / hold_interval * seconds
        return cls == "hold" or self.used("fast") + seconds <= spare


class Corrections(threading.Thread):
    """Reads RTKBase's stream and keeps the newest complete epoch."""

    def __init__(self, cfg):
        super().__init__(daemon=True)
        self.cfg, self.latest = cfg, None      # (time, [frames])

    def run(self):
        while True:
            try:
                with socket.create_connection((self.cfg["rtcm_host"], self.cfg["rtcm_port"]), 10) as s:
                    log("connected to RTKBase")
                    s.settimeout(15)
                    buf, epoch = b"", []
                    while True:
                        data = s.recv(4096)
                        if not data:
                            raise OSError("stream closed")
                        found, buf = rtcm.frames(buf + data)
                        for f in filter(rtcm.is_msm, found):
                            epoch.append(f)
                            if not rtcm.more_follow(f):
                                self.latest, epoch = (time.monotonic(), epoch), []
                            elif len(epoch) > 12:
                                epoch = []
            except OSError as e:
                log("no corrections from RTKBase:", e)
                time.sleep(5)


def base_position(cfg):
    if cfg["position"]:
        return cfg["position"]
    try:
        m = re.search(r"^position='?\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)",
                      Path(cfg["rtkbase_settings"]).read_text(), re.M)
    except OSError:
        return None
    pos = [float(x) for x in m.groups()] if m else None
    return None if pos and abs(pos[0] - 47.0983869) < 1e-6 else pos      # RTKBase's example position


class Link:
    def __init__(self, cfg):
        self.cfg = cfg
        self.keep = rtcm.parse_keep(cfg["keep_signals"])
        self.radio = serial.Serial(cfg["radio_port"], cfg["radio_baud"], timeout=0.05)
        self.rx = proto.Receiver()
        self.budget = Budget(cfg["duty_seconds_per_hour"], cfg["alert_reserve_s"])
        self.corrections = Corrections(cfg)
        self.web_queue = queue.Queue(200)
        self.seq = {proto.RTCM: 0, proto.ALERT: random.randrange(255), proto.COMMAND: random.randrange(255)}
        self.cleared = -1e9          # time of the last alert
        self.states = {}             # mower -> last state
        self.used = set()            # kinds sent since the start
        self.alerts = []             # (time to send, frame)
        self.commands = {}           # mower -> [number, name, frame, times left to send, give up at]
        self.want_fast = {}          # mower -> time it last asked for fast updates
        self.confirmed = {}          # mower -> last alert it confirmed
        self.last_rtk, self.sent_epoch, self.updates = -1e9, None, 0
        self.warned = 0

    def warn(self, message):
        if time.monotonic() - self.warned > 60:
            self.warned = time.monotonic()
            log(message)

    def web(self, **message):
        try:
            self.web_queue.put_nowait(message)
        except queue.Full:
            pass

    def web_loop(self):
        while True:
            m = self.web_queue.get()
            try:
                urllib.request.urlopen(urllib.request.Request(
                    self.cfg["web"], json.dumps(m).encode(), {"Content-Type": "application/json"}), timeout=5).close()
            except OSError as e:
                log("web page:", e)

    def send(self, frames, cls):
        cost = sum(proto.airtime(len(f), self.cfg["air_bps"]) for f in frames)
        if not self.budget.allows(cost, cls, self.cfg["hold_interval_s"]):
            return False
        for f in frames:
            self.radio.write(f)
            self.radio.flush()
            time.sleep(proto.airtime(len(f), self.cfg["air_bps"]))
        self.budget.add(cost, cls)
        return True

    def next_number(self, kind):
        self.seq[kind] = self.seq[kind] % 255 + 1       # 1..255, 0 means none
        self.used.add(kind)
        return self.seq[kind]

    def command(self, mower, name, source):
        n, now = self.next_number(proto.COMMAND), time.monotonic()
        f = proto.frame(proto.COMMAND, n, bytes([mower, proto.COMMANDS[name]]))
        self.commands[mower] = [n, name, f, [now + t for t in COMMAND_TIMES], now + COMMAND_TIMES[-1] + 10]
        log(f"COMMAND {n} {name} to mower {mower}")
        self.web(type="event", kind="mower", source=source, text=f"{COMMAND_TEXT[name]}: sent to {self.cfg['mowers'][str(mower)]}")

    def handle(self, m):
        """One request from this computer -> answer"""
        action, source = m.get("action"), str(m.get("source") or "base")[:40]
        if action == "clear_area":
            self.alert(source, str(m.get("text") or "by hand")[:150])
        elif action in proto.COMMANDS:
            if type(m.get("mower")) is not int or str(m["mower"]) not in self.cfg["mowers"]:
                return {"error": "unknown mower"}
            if time.monotonic() - self.cleared < 60 or self.states.get(m["mower"]) in ("CLEARING", "WAITING"):
                return {"error": "Not sent: the area is being cleared"}
            self.command(m["mower"], action, source)
        else:
            return {"error": "unknown action"}
        return {"ok": True}

    def send_commands(self):
        now = time.monotonic()
        for mower, (n, name, f, times, give_up) in list(self.commands.items()):
            if times and times[0] <= now:
                times.pop(0)
                self.send([f], "alert")
            if now > give_up:
                del self.commands[mower]
                self.web(type="event", kind="alert", level="warning", source=f"mower{mower}",
                         text=f"{COMMAND_TEXT[name]}: no answer from the mower")

    def alert(self, source, text):
        self.commands.clear()        # an old "go to charge" must not send a mower back into the area
        self.cleared = time.monotonic()
        n = self.next_number(proto.ALERT)
        f = proto.frame(proto.ALERT, n, bytes([proto.CLEAR_AREA]))
        now = time.monotonic()
        self.alerts = [(now + t, f) for t in ALERT_TIMES]
        log(f"ALERT {n}: {text}")
        self.web(type="event", kind="alert", level="critical", source=source, text=f"{self.cfg['alert_name']}: {text}")

    def send_corrections(self):
        now = time.monotonic()
        fast = any(now - t < 45 for t in self.want_fast.values())
        since = now - self.last_rtk
        if since < self.cfg["fast_interval_s" if fast else "hold_interval_s"]:
            return
        latest = self.corrections.latest
        if not latest or now - latest[0] > 5 or latest[0] == self.sent_epoch:
            return
        position = base_position(self.cfg)
        if not position:
            return self.warn("no corrections sent: the base position is not surveyed yet")
        out = rtcm.shrink_epoch(latest[1], self.keep)
        if not out:
            return
        if self.updates % 5 == 0:
            out.insert(0, rtcm.message_1006(rtcm.station_id(out[0]), *position))
        frames = proto.split(proto.RTCM, self.seq[proto.RTCM], b"".join(out))
        cls = "hold" if since >= self.cfg["hold_interval_s"] else "fast"
        if self.send(frames, cls):
            self.last_rtk, self.sent_epoch = now, latest[0]
            self.updates += 1
            self.seq[proto.RTCM] += 1
            if cls == "hold":
                log(f"RTK update {sum(map(len, frames))} B, radio time last hour {self.budget.used():.1f} s")
        elif cls == "hold":
            self.warn("radio time used up, RTK update skipped")

    def receive(self):
        data = self.radio.read(max(1, self.radio.in_waiting))
        for kind, _, payload in self.rx.feed(data):
            if kind != proto.STATUS:
                continue
            try:
                s = proto.unpack_status(payload)
            except Exception:
                continue
            mid = s["mower"]
            name = self.cfg["mowers"].get(str(mid))
            if not name:
                continue
            if s["fast"]:
                self.want_fast[mid] = time.monotonic()
            else:
                self.want_fast.pop(mid, None)
            # After a restart, do not reuse the number a mower saw last: it would ignore the message.
            for kind, seen in ((proto.ALERT, s["last_alert"]), (proto.COMMAND, s["last_command"])):
                if kind not in self.used and seen == self.seq[kind] % 255 + 1:
                    self.seq[kind] = seen
            self.states[mid] = s["state"]
            waiting = self.commands.get(mid)
            if waiting and s["last_command"] == waiting[0]:
                del self.commands[mid]
                self.web(type="event", kind="mower", source=f"mower{mid}", text=f"{COMMAND_TEXT[waiting[1]]}: confirmed")
            old = self.confirmed.get(mid)
            self.confirmed[mid] = s["last_alert"]
            if s["last_alert"] and s["last_alert"] != old and s["last_alert"] == self.seq[proto.ALERT]:
                self.web(type="event", kind="mower", source=f"mower{mid}", text="Got the alert")
            self.web(type="status", id=f"mower{mid}", name=name, **{
                k: s[k] for k in ("lat", "lon", "heading", "state", "battery", "fix", "speed")})

    def run(self):
        self.corrections.start()
        threading.Thread(target=self.web_loop, daemon=True).start()
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.bind(("127.0.0.1", self.cfg["alert_port"]))
        udp.setblocking(False)
        log("base link started")
        while True:
            try:
                data, sender = udp.recvfrom(1000)
                udp.sendto(json.dumps(self.handle(json.loads(data))).encode(), sender)
            except BlockingIOError:
                pass
            except (ValueError, AttributeError, OSError):
                log("bad alert message ignored")
            while self.alerts and self.alerts[0][0] <= time.monotonic():
                if not self.send([self.alerts.pop(0)[1]], "alert"):
                    log("ALERT NOT SENT: radio time used up")
            self.send_commands()
            self.send_corrections()
            self.receive()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, default=HERE / "link.json")
    p.add_argument("--alert", metavar="TEXT", help="send a clear the area alert through the running link and exit")
    args = p.parse_args()
    cfg = json.loads(args.config.read_text())
    if args.alert:
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(
            json.dumps({"action": "clear_area", "source": "base", "text": args.alert}).encode(), ("127.0.0.1", cfg["alert_port"]))
        return
    Link(cfg).run()


if __name__ == "__main__":
    main()
