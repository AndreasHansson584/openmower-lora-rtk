# openmower-lora-rtk

RTK corrections, status, alerts and simple commands between a base station and robot mowers over LoRa, for places without Wi-Fi or mobile internet.

> **Work in progress. It has only been tested over a simulated radio, not with real LoRa modules, and not on a mower.**
> Range and airtime are not measured yet.

This is a separate community project, not an official part of [OpenMower](https://github.com/ClemensElflein/open_mower_ros). The idea was discussed in [open_mower_ros#235](https://github.com/ClemensElflein/open_mower_ros/issues/235).

## The idea

A normal 1 Hz RTCM stream is too much for LoRa in the EU 868.0-868.6 MHz band, where a transmitter may use 1 % of the time (36 s per hour). But in our [tests](docs/test-results.md), receivers that already had a fix mostly kept it with one small update every 10-30 s. So the base:

- sends an update every 30 s, stripped to the signals the receivers use and converted from MSM7 to MSM4 (about 1040 → 360 bytes with real data),
- sends at 1 Hz only when a mower has lost its fix and asks for it,
- counts its own airtime and never lets the fast updates use up what the slow ones need.

## What is here

| File | Job |
|---|---|
| `base_link.py` | Base station: reads the RTCM stream of [RTKBase](https://github.com/Stefal/rtkbase), sends corrections, alerts and commands, receives status |
| `mower_link.py` | Mower: passes corrections to the GPS receiver and orders to another program, sends the mower's status |
| `proto.py` | Radio format: frames of at most 240 bytes with a checksum |
| `rtcm.py` | Signal stripping, MSM7 → MSM4, message 1006 with the base position |
| `link.example.json` | Settings of the base station |

**Not here yet:** the program on the mower that connects this to OpenMower (position and state in, "go to charge" and alerts out).

## Hardware we plan to use

- Base: Raspberry Pi 3, Unicore UM980 with RTKBase, Ebyte E22-900T22D
- Mower: Raspberry Pi 4, u-blox ZED-F9P or Quectel LC29H, Ebyte E22-900T22D

Planned radio settings: transparent mode, 240 byte packets, 115200 baud on the serial side, 19.2 kbps on air, 868.125 MHz. Check the frequency, power and duty cycle rules of your country, and include the antenna gain.

## Try it

```
pip install pyserial
python3 tests/test_link.py          # Linux, no hardware needed
cp link.example.json link.json      # then edit it
python3 base_link.py
python3 mower_link.py --id 1 --radio /dev/ttyAMA3 --gps /dev/ttyACM0
```

Orders are sent to `base_link.py` as small JSON messages over UDP, see the text at the top of the file.

## Safety

- The radio link is **not encrypted or authenticated**. Anyone nearby with the same kind of radio could send orders or false corrections.
- Messages can be lost. Do not use the alert as the only protection of people, animals or property.
- RTCM message 1006 contains the exact position of your base station, and status messages contain the position of the mower.

## Contributing

Test results with real radios, ideas and corrections are welcome as issues or pull requests.

## Licence

GPL-3.0, see [LICENSE](LICENSE). Written with help from Claude Code.
