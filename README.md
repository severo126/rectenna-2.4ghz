# rectenna-2.4ghz

A rectenna is an antenna with a rectifier on it: it turns radio waves into DC. This is a small one on my desk. One antenna transmits at 2.4 GHz, four antennas receive it, and a Schottky diode detector behind each one turns what it catches into a few millivolts.

![Bench setup](figures/bench.jpg)

## Hardware

- Arduino Uno + ADF4351 synthesizer board as the transmitter (2.4 GHz, up to +5 dBm)
- 5 rubber-duck antennas: 1 transmit, 4 receive
- 4 detectors I soldered dead-bug style onto SMA edge connectors. Each is an HSMS-285C diode pair wired as a voltage doubler, two 100 pF caps and a 22 kΩ load
- Detector outputs go to A0-A3 on the Uno, and Python logs them over serial

## Results so far

- **Load resistor.** Tried 1 kΩ to 100 kΩ on one detector at 13 in. 22 kΩ gave the most DC power: 9.4 mV, about 0.04 % efficiency. The diode model says about 0.8 %, so I'm roughly 14 dB short. There's no matching network between the antenna and the diode, which is probably a big part of that.
- **Four antennas** at 11 in and +5 dBm: 10, 5, 14 and 253 mV. One detector reads way more than the other three. I swapped two of them and the high reading followed the detector and its antenna, not the spot on the desk. Haven't figured out why yet.
- Anything under about 3 mV is at the Uno's ADC floor (one step is about 1 mV). Moving the laptop next to the antennas changed the readings by 2x, so metal nearby matters.

## Code

| File | What it does |
|---|---|
| `analysis/config.py` | Constants: frequency, antenna gains, diode parameters, serial port |
| `analysis/01_link_budget.py` | Friis: power at the receive antenna vs distance |
| `analysis/02_diode_model.py` | Simulates the doubler, efficiency vs input power and load |
| `analysis/03_sweep_logger.py` | Talks to the Uno, steps the transmit power, saves a CSV in `data/` |
| `analysis/04_efficiency_vs_load.py` | Load resistor sweep compared with the model |
| `analysis/05_array_combining.py` | Four-antenna run: voltage per detector, the sum, DC power |
| `analysis/06_live_demo.py` | Live window: a bar per detector, a scrolling trace, a power sweep |
| `firmware/rectenna_bench/` | Arduino sketch |

```bash
pip install numpy scipy matplotlib pandas pyserial
cd analysis
python 03_sweep_logger.py --port COM5   # log a sweep
python 05_array_combining.py            # plot the latest four-antenna run
python 06_live_demo.py                  # live display
```

Add `--dry-run` to 03 or 06 to try them without hardware. 01 and 02 are models and don't need any.

The Uno takes one-line serial commands at 115200 baud: `F 2400` (MHz), `P 0`-`P 3` (power step, -4 to +5 dBm), `ON`, `OFF`, `R 16` (read all four channels, 16 averages), `L` (PLL lock), `?`.

Model plots are in `figures/`.
