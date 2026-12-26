#!/usr/bin/env python3
"""python3 tests/test_link.py - needs pyserial and Linux (pseudo terminals stand in for the radio)."""
import json, os, pty, random, socket, subprocess, sys, tempfile, threading, time, tty, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import base_link, proto, rtcm  # noqa: E402


def msm7(message, signals, sats=8, more=False, seed=1):
    """An invented but well-formed MSM7 message."""
    r, w = random.Random(seed), rtcm.BitWriter()
    for v, n in ((message, 12), (7, 12), (1000, 30), (int(more), 1), (0, 18)):
        w.put(v, n)
    w.put(sum(1 << (63 - 3 * i) for i in range(sats)), 64)
    w.put(sum(1 << (32 - s) for s in signals), 32)
    cells = sats * len(signals)
    w.put((1 << cells) - 1, cells)
    for n in rtcm.SAT_F[7]:
        for _ in range(sats):
            w.put(r.getrandbits(n), n)
    for n in rtcm.SIG_F[7]:
        for _ in range(cells):
            w.put(r.getrandbits(n), n)
    return rtcm.finish(w.bytes())


EPOCH = [msm7(1077, (2, 10, 16, 23), more=True), msm7(1087, (2, 8), more=True), msm7(1097, (2, 15, 23), more=True),
         msm7(1127, (2, 14, 23))]
KEEP = rtcm.parse_keep("GPS:1C,2L,5Q GAL:1C,7Q,5Q")


class Rtcm(unittest.TestCase):
    def test_stream(self):
        good, rest = rtcm.frames(b"noise\xd3\x00" + EPOCH[0] + b"\xd3" + EPOCH[1] + EPOCH[2][:20])
        self.assertEqual(good, EPOCH[:2])
        self.assertEqual(rtcm.frames(rest + EPOCH[2][20:])[0], [EPOCH[2]])

    def test_shrink(self):
        out = rtcm.shrink_epoch(EPOCH, KEEP)
        self.assertEqual([rtcm.msg_type(f) for f in out], [1074, 1094])
        self.assertEqual([rtcm.more_follow(f) for f in out], [True, False])     # last one closes the epoch
        self.assertEqual(rtcm.frames(b"".join(out))[0], out)
        self.assertLess(sum(map(len, out)), sum(map(len, EPOCH)) / 2)

    def test_values(self):
        self.assertEqual(rtcm._rescale(1 << 19, 20, 15, 5), 1 << 14)            # invalid stays invalid
        self.assertEqual(rtcm._rescale(-64 & 0xFFFFF, 20, 15, 5), -2 & 0x7FFF)
        self.assertEqual(rtcm._rescale((1 << 19) - 1, 20, 15, 5), (1 << 14) - 1)
        self.assertEqual([rtcm._lock(i) for i in (0, 31, 32, 63, 64, 96, 704)], [0, 0, 1, 1, 2, 3, 15])

    def test_1006(self):
        f = rtcm.message_1006(7, 0.0, 0.0, 0.0)          # on the equator: X = earth radius, Y = Z = 0
        r = rtcm.BitReader(f[3:-3])
        self.assertEqual([r.get(12), r.get(12)], [1006, 7])
        r.get(10)
        self.assertEqual(r.get(38), 63781370000)


class Radio(unittest.TestCase):
    def test_reassembly(self):
        data = bytes(range(256)) * 2
        a, b, c = proto.split(proto.RTCM, 3, data)
        rx, got = proto.Receiver(), []
        blob = c + b"BM" + a + b
        for i in range(len(blob)):
            got += rx.feed(blob[i:i + 1], 10 + i * 1e-4)
        self.assertEqual(got, [(proto.RTCM, 3, data)])

    def test_alert_after_cut_off_frame(self):
        rx, alert = proto.Receiver(), proto.frame(proto.ALERT, 9, b"\1")
        self.assertEqual(rx.feed(proto.split(proto.RTCM, 1, bytes(200))[0][:50], 10), [])
        self.assertEqual(rx.feed(alert, 11), [(proto.ALERT, 9, b"\1")])

    def test_status(self):
        s = proto.unpack_status(proto.pack_status(2, 1.2345678, -9.8765432, 90, "DOCKING", None, "FLOAT", -0.5, True, 4, 5))
        self.assertEqual(s, {"mower": 2, "lat": 1.2345678, "lon": -9.8765432, "heading": 90, "state": "DOCKING", "battery": None,
                             "fix": "FLOAT", "speed": -0.5, "fast": True, "last_alert": 4, "last_command": 5})

    def test_airtime_limit(self):
        """A mower that asks for 1 Hz all the time must not break the limit or stop the slow updates."""
        now = [0.0]
        real, base_link.time = base_link.time, type("T", (), {"monotonic": staticmethod(lambda: now[0])})
        try:
            b, last, gap, peak, cost = base_link.Budget(36, 2), -99, 0, 0, 0.21
            while now[0] < 2 * 3600:
                cls = "hold" if now[0] - last >= 30 else "fast"
                if b.allows(cost, cls, 30):
                    b.add(cost, cls)
                    last = now[0]
                gap, peak = max(gap, now[0] - last), max(peak, b.used())
                self.assertTrue(b.allows(0.03, "alert", 30))
                now[0] += 1
        finally:
            base_link.time = real
        self.assertLessEqual(peak, 34)
        self.assertLessEqual(gap, 30)


class WholeLink(unittest.TestCase):
    def test_base_to_mower_and_back(self):
        def terminal():
            master, slave = pty.openpty()
            tty.setraw(master), tty.setraw(slave)
            return master, os.ttyname(slave)
        (base, base_name), (mower, mower_name), (gps, gps_name) = terminal(), terminal(), terminal()
        gps_data = bytearray()

        def copy(source, target):
            while True:
                data = os.read(source, 4096)
                gps_data.extend(data) if target is None else os.write(target, data)
        for pair in ((base, mower), (mower, base), (gps, None)):
            threading.Thread(target=copy, args=pair, daemon=True).start()

        def udp():
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("127.0.0.1", 0))
            s.settimeout(8)
            return s
        orders, control, spare1, spare2 = udp(), udp(), udp(), udp()
        alert_port, status_port = spare1.getsockname()[1], spare2.getsockname()[1]
        spare1.close(), spare2.close()
        server = socket.create_server(("127.0.0.1", 0))

        def rtkbase():
            c, _ = server.accept()
            while True:
                c.sendall(b"".join(EPOCH))
                time.sleep(1)
        threading.Thread(target=rtkbase, daemon=True).start()
        cfg = json.loads((ROOT / "link.example.json").read_text())
        cfg.update(radio_port=base_name, rtcm_port=server.getsockname()[1], position=[0, 0, 0], alert_port=alert_port,
                   web="http://127.0.0.1:9/")
        path = Path(tempfile.mkdtemp()) / "link.json"
        path.write_text(json.dumps(cfg))
        run = lambda *a: subprocess.Popen([sys.executable, *map(str, a)], cwd=ROOT, stdout=subprocess.DEVNULL)
        programs = [run("mower_link.py", "--id", 1, "--radio", mower_name, "--gps", gps_name,
                        "--order-port", orders.getsockname()[1], "--status-port", status_port)]
        time.sleep(1)
        programs.append(run("base_link.py", "--config", path))
        try:
            time.sleep(3)

            def ask(**order):
                control.sendto(json.dumps(order).encode(), ("127.0.0.1", alert_port))
                return json.loads(control.recv(1000))
            self.assertEqual(ask(action="charge", mower=9), {"error": "unknown mower"})
            self.assertEqual(ask(action="charge", mower=1), {"ok": True})
            self.assertEqual(json.loads(orders.recv(1000))["command"], "charge")
            self.assertEqual(ask(action="clear_area"), {"ok": True})
            self.assertEqual(json.loads(orders.recv(1000))["alert"], "clear_area")
            self.assertIn("error", ask(action="charge", mower=1))         # not while the area is being cleared
            self.assertEqual([rtcm.msg_type(f) for f in rtcm.frames(bytes(gps_data))[0]][:3], [1006, 1074, 1094])
        finally:
            for p in programs:
                p.terminate()
                p.wait()


if __name__ == "__main__":
    unittest.main()
