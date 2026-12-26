# Test results, December 2026

How few RTK corrections do a ZED-F9P and an LC29H(DA) need? All tests sent the corrections over a cable, **not over LoRa**.
Airtime figures are estimates.

## Update size

| Stream | Size per epoch |
|---|---|
| Public base, all MSM7 messages | ~1040 B |
| Same, stripped to GPS + Galileo MSM4 | ~360 B (~0.2 s airtime at 19.2 kbps, ~24 s/h at one update per 30 s) |
| Same, with BeiDou | ~480 B (~0.27 s, ~33 s/h) |
| Own UM980 base in the tests below (GPS + Galileo + BeiDou, stripped) | ~415-580 B |

Generic compression (zlib/lzma) gave nothing.

## Test setup
Corrections were sent over a cable at the given interval. Base (UM980) and rovers (ZED-F9P and LC29H(DA)) had their antennas **behind a window, about 1 m apart**. That is a poor sky view but a very short baseline, so please don't expect the same numbers at longer distances.

## Keeping a fix (8 min per step, after 2 min at 1 Hz)

| Update every | F9P fixed | F9P accuracy, median / 95 % | LC29H(DA) fixed |
|---|---|---|---|
| 5 s | 100 % | 2.3 / 2.7 cm | 100 % |
| 10 s | 100 % | 1.5 / 1.8 cm | 100 % |
| 15 s | 100 % | 1.5 / 1.9 cm | 100 % |
| 20 s | 100 % | 1.7 / 2.4 cm | 100 % |
| 30 s | 100 % | 2.3 / 3.4 cm | 100 % |
| 60 s | 98 % | 3.4 / 5.0 cm | not noted |

Repeated later for 10 min each: 3 s and 30 s both gave 100 % fixed on both receivers (F9P 1.4 / 1.7 cm and 2.0 / 2.9 cm).

## Getting a fix (receiver restarted, 3 min to get fixed, 5 tries each, overnight)

| Corrections | F9P fixed | F9P median time | LC29H(DA) fixed | LC29H median time |
|---|---|---|---|---|
| Own base, 1 s | 4 of 5 | 28 s | 5 of 5 | 51 s |
| Own base, 3 s | 4 of 5 | 90 s | 4 of 5 | 72 s |
| Own base, 5 s | 4 of 5 | 25 s | 3 of 5 | 47 s |
| Own base, 10 s | 3 of 5 | 21 s | 3 of 5 | 53 s |
| Own base, 20 s | 4 of 5 | 98 s | 3 of 5 | 115 s |
| Public base ~20 km away, 1 s | 5 of 5 | 29 s | 0 of 5 | - |

The times are only for the tries that worked, and five tries is not many.

## What did not work
- **Public base ~20 km away, one update every 20 s:** no fix in 12 min on a UM980 or the LC29H(DA). At 1 Hz the UM980 was fixed after 15 s. So a nearby base seems important for slow updates.
- **LC29H with a base that sends no L5:** it only got a fix once the base sent L5 (GPS L5, Galileo E5a, BeiDou B2a). Check this before choosing a base.
- **Overnight, some F9P runs were not fixed all the time**, even at short intervals. We think this is the bad sky view, but we can't prove it.

## Precision and delay (both fixed, 1 Hz corrections, 30 min standing still)

| | ZED-F9P | LC29H(DA) |
|---|---|---|
| Horizontal scatter, median / 95 % / max | 1.0 / 2.8 / 4.1 cm | 1.0 / 2.9 / 5.9 cm |
| Height, 95 % | 2.8 cm | 4.0 cm |
| Output delay, median | 98 ms | 314 ms |
| Output rate | 10 Hz | 1 Hz (fixed in the firmware) |

The delay matters on a moving mower, see [ClemensElflein/open_mower_ros#387](https://github.com/ClemensElflein/open_mower_ros/pull/387).

<details>
<summary>All 50 overnight runs</summary>

"acquire" = receiver restarted first. "hold" = after a 2 min warm-up at 1 Hz. A warm-up did not always give a fix, so some "hold" runs started without one.

| Cycle | Test | Corrections | Every | Length | Avg size | F9P fixed / float | F9P accuracy, median / 95 % | LC29H fixed / float |
|---|---|---|---|---|---|---|---|---|
| 1 | acquire | own base | 1 s | 3 min | 415 B | 0 / 99 % | 4.0 / 20.6 cm | 90 / 10 % |
| 1 | acquire | own base | 3 s | 3 min | 440 B | 0 / 92 % | 4.7 / 82.1 cm | 82 / 18 % |
| 1 | acquire | own base | 5 s | 3 min | 452 B | 0 / 93 % | 4.2 / 80.7 cm | 27 / 73 % |
| 1 | acquire | own base | 10 s | 3 min | 487 B | 0 / 93 % | 4.9 / 83.6 cm | 65 / 35 % |
| 1 | acquire | own base | 20 s | 3 min | 481 B | 0 / 87 % | 5.4 / 79.0 cm | 0 / 100 % |
| 1 | acquire | public base | 1 s | 3 min | 1071 B | 91 / 5 % | 1.4 / 27.1 cm | 0 / 97 % |
| 1 | hold | own base | 3 s | 10 min | 425 B | 0 / 100 % | 1.4 / 1.8 cm | 89 / 11 % |
| 1 | hold | own base | 5 s | 10 min | 455 B | 0 / 100 % | 1.4 / 1.7 cm | 100 / 0 % |
| 1 | hold | own base | 10 s | 10 min | 492 B | 83 / 17 % | 1.4 / 1.6 cm | 100 / 0 % |
| 1 | hold | own base | 20 s | 10 min | 509 B | 100 / 0 % | 1.6 / 2.0 cm | 100 / 0 % |
| 2 | hold | own base | 20 s | 10 min | 577 B | 100 / 0 % | 1.6 / 2.1 cm | 100 / 0 % |
| 2 | hold | own base | 10 s | 10 min | 569 B | 100 / 0 % | 1.4 / 1.6 cm | 100 / 0 % |
| 2 | hold | own base | 5 s | 10 min | 490 B | 100 / 0 % | 1.4 / 2.0 cm | 100 / 0 % |
| 2 | hold | own base | 3 s | 10 min | 476 B | 83 / 17 % | 1.9 / 6.4 cm | 100 / 0 % |
| 2 | acquire | public base | 1 s | 3 min | 1046 B | 26 / 71 % | 3.9 / 11.6 cm | 0 / 98 % |
| 2 | acquire | own base | 20 s | 3 min | 549 B | 88 / 10 % | 1.6 / 15.3 cm | 37 / 53 % |
| 2 | acquire | own base | 10 s | 3 min | 545 B | 88 / 4 % | 1.4 / 78.5 cm | 76 / 24 % |
| 2 | acquire | own base | 5 s | 3 min | 505 B | 85 / 7 % | 1.4 / 76.9 cm | 74 / 26 % |
| 2 | acquire | own base | 3 s | 3 min | 483 B | 10 / 84 % | 4.0 / 81.8 cm | 67 / 33 % |
| 2 | acquire | own base | 1 s | 3 min | 470 B | 83 / 13 % | 1.4 / 17.6 cm | 73 / 27 % |
| 3 | acquire | own base | 1 s | 3 min | 470 B | 88 / 9 % | 1.4 / 19.2 cm | 74 / 26 % |
| 3 | acquire | own base | 3 s | 3 min | 490 B | 96 / 1 % | 1.4 / 1.4 cm | 54 / 46 % |
| 3 | acquire | own base | 5 s | 3 min | 522 B | 95 / 0 % | 1.4 / 87.9 cm | 0 / 100 % |
| 3 | acquire | own base | 10 s | 3 min | 563 B | 58 / 39 % | 2.0 / 3.6 cm | 0 / 100 % |
| 3 | acquire | own base | 20 s | 3 min | 547 B | 41 / 47 % | 5.8 / 87.3 cm | 0 / 100 % |
| 3 | acquire | public base | 1 s | 3 min | 1020 B | 93 / 2 % | 1.4 / 35.5 cm | 0 / 96 % |
| 3 | hold | own base | 3 s | 10 min | 533 B | 77 / 23 % | 1.4 / 2.1 cm | 65 / 35 % |
| 3 | hold | own base | 5 s | 10 min | 503 B | 100 / 0 % | 1.4 / 1.8 cm | 100 / 0 % |
| 3 | hold | own base | 10 s | 10 min | 545 B | 100 / 0 % | 1.5 / 2.0 cm | 100 / 0 % |
| 3 | hold | own base | 20 s | 10 min | 554 B | 100 / 0 % | 1.8 / 2.3 cm | 100 / 0 % |
| 4 | hold | own base | 20 s | 10 min | 555 B | 100 / 0 % | 1.7 / 2.1 cm | 100 / 0 % |
| 4 | hold | own base | 10 s | 10 min | 580 B | 100 / 0 % | 1.5 / 1.8 cm | 100 / 0 % |
| 4 | hold | own base | 5 s | 10 min | 543 B | 100 / 0 % | 1.4 / 1.5 cm | 100 / 0 % |
| 4 | hold | own base | 3 s | 10 min | 492 B | 100 / 0 % | 1.4 / 1.5 cm | 100 / 0 % |
| 4 | acquire | public base | 1 s | 3 min | 1073 B | 40 / 56 % | 3.5 / 17.5 cm | 0 / 97 % |
| 4 | acquire | own base | 20 s | 3 min | 567 B | 50 / 37 % | 5.1 / 88.8 cm | 77 / 1 % |
| 4 | acquire | own base | 10 s | 3 min | 548 B | 0 / 93 % | 4.7 / 81.7 cm | 71 / 29 % |
| 4 | acquire | own base | 5 s | 3 min | 501 B | 47 / 50 % | 4.1 / 16.2 cm | 74 / 26 % |
| 4 | acquire | own base | 3 s | 3 min | 480 B | 63 / 29 % | 1.6 / 89.8 cm | 46 / 54 % |
| 4 | acquire | own base | 1 s | 3 min | 459 B | 90 / 3 % | 1.4 / 87.5 cm | 60 / 40 % |
| 5 | acquire | own base | 1 s | 3 min | 449 B | 77 / 17 % | 1.4 / 92.4 cm | 15 / 85 % |
| 5 | acquire | own base | 3 s | 3 min | 462 B | 36 / 59 % | 3.6 / 97.8 cm | 0 / 100 % |
| 5 | acquire | own base | 5 s | 3 min | 484 B | 87 / 8 % | 1.5 / 30.6 cm | 0 / 100 % |
| 5 | acquire | own base | 10 s | 3 min | 527 B | 55 / 37 % | 1.7 / 94.6 cm | 0 / 100 % |
| 5 | acquire | own base | 20 s | 3 min | 521 B | 39 / 48 % | 5.8 / 111.2 cm | 24 / 76 % |
| 5 | acquire | public base | 1 s | 3 min | 1022 B | 85 / 9 % | 1.4 / 114.9 cm | 0 / 96 % |
| 5 | hold | own base | 3 s | 10 min | 465 B | 30 / 70 % | 3.3 / 7.9 cm | 100 / 0 % |
| 5 | hold | own base | 5 s | 10 min | 482 B | 42 / 58 % | 1.6 / 2.2 cm | 100 / 0 % |
| 5 | hold | own base | 10 s | 10 min | 539 B | 100 / 0 % | 1.7 / 2.0 cm | 100 / 0 % |
| 5 | hold | own base | 20 s | 10 min | 538 B | 100 / 0 % | 2.0 / 2.8 cm | 0 / 100 % |

</details>
