#!/usr/bin/env python3
"""Mower side of the radio link (runs on the mower's Pi 4).

Radio -> GPS receiver: RTK corrections.
Radio -> mower program: {"alert": "clear_area", "id": 7} as UDP to 127.0.0.1, port --order-port.
                       {"command": "charge", "id": 3} the same way (go to the charging station).
Mower program -> radio: status as UDP JSON to 127.0.0.1, port --status-port:
  {"lat":..,"lon":..,"heading":..,"state":"MOWING","battery":80,"fix":"FIXED","speed":1.0}

The mower program, which passes the orders on to OpenMower, is separate and does not exist yet.
"""
import argparse, json, socket, time

import serial

import proto

STATUS_EVERY = 30


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--id", type=int, required=True, help="mower number, 1 to 8")
    p.add_argument("--radio", default="/dev/ttyAMA3")
    p.add_argument("--gps", required=True, help="serial port of the GPS receiver, for corrections")
    p.add_argument("--gps-baud", type=int, default=115200)
    p.add_argument("--order-port", type=int, default=4710)
    p.add_argument("--status-port", type=int, default=4711)
    a = p.parse_args()
    radio = serial.Serial(a.radio, 115200, timeout=0.05)
    gps = serial.Serial(a.gps, a.gps_baud, write_timeout=1)
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind(("127.0.0.1", a.status_port))
    udp.setblocking(False)
    rx, status, status_time = proto.Receiver(), None, 0
    last_alert, last_command, seq = 0, 0, 0
    send_at = time.monotonic() + a.id
    print("mower link started", flush=True)
    while True:
        for kind, n, data in rx.feed(radio.read(max(1, radio.in_waiting))):
            now = time.monotonic()
            if kind == proto.RTCM:
                gps.write(data)
                print(f"corrections {len(data)} B", flush=True)
                # Answer just after the base has sent, each mower in its own moment, so that they do not collide.
                if send_at - now < STATUS_EVERY - 10:
                    send_at = now + 0.1 * a.id
            elif kind == proto.ALERT and data[:1] == bytes([proto.CLEAR_AREA]) and n != last_alert:
                last_alert = n
                print(f"ALERT {n}: clear the area", flush=True)
                udp.sendto(json.dumps({"alert": "clear_area", "id": n}).encode(), ("127.0.0.1", a.order_port))
                send_at = now + 0.1 * a.id
            elif kind == proto.COMMAND and len(data) == 2 and data[0] == a.id:
                name = next((k for k, v in proto.COMMANDS.items() if v == data[1]), None)
                if name and n != last_command:
                    last_command = n
                    print(f"COMMAND {n}: {name}", flush=True)
                    udp.sendto(json.dumps({"command": name, "id": n}).encode(), ("127.0.0.1", a.order_port))
                send_at = now + 0.1
        try:
            while True:
                status, status_time = json.loads(udp.recv(1000)), time.monotonic()
        except BlockingIOError:
            pass
        except ValueError:
            print("bad status ignored", flush=True)
        now = time.monotonic()
        if now >= send_at:
            send_at = now + STATUS_EVERY
            if status and now - status_time < 10:
                try:
                    data = proto.pack_status(a.id, status["lat"], status["lon"], status.get("heading", 0), status["state"],
                                             status.get("battery"), status["fix"], status.get("speed", 0),
                                             status["fix"] != "FIXED" and status["state"] != "CHARGING", last_alert, last_command)
                except (KeyError, ValueError, TypeError) as e:
                    print("bad status:", e, flush=True)
                    continue
                radio.write(proto.frame(proto.STATUS, seq, data))
                seq += 1


if __name__ == "__main__":
    main()
