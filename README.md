# rectenna-2.4ghz

Code for a 2.4 GHz rectenna array on a desk. A rectenna (rectifying antenna) turns microwaves into DC.

**Status (December 2026):** everything is built and running: the transmitter, four hand-soldered detectors, the logger, the analysis and a live display. The first measurements are taken. The plots below are still the model predictions; the measured data and plots come next.

## The setup

- An Arduino Uno programs an ADF4351 synthesizer over SPI to put out a 2.4 GHz signal (at most +5 dBm, a few milliwatts).
- A rubber-duck antenna transmits it.
- Four receive antennas each feed an HSMS-285C Schottky-diode voltage doubler, which turns the microwave signal into a DC voltage.
- The Arduino reads the four DC voltages, and a Python script on the laptop logs them to CSV.

## Questions it answers

1. How much power reaches each antenna? (Friis equation)
2. How does a diode turn a tiny AC signal into DC, and why does efficiency drop at low power? (square-law region)
3. Which load resistor gives the most DC power?
4. How much does each of the four antennas catch, and what do the four DC outputs add up to? Each antenna has its own detector, so there is no phase to match: every diode has already turned its wave into DC.

## Files

| File | What it does |
|---|---|
| `analysis/config.py` | All constants in one place: frequency, antenna gains, cable loss, diode parameters |
| `analysis/01_link_budget.py` | Received power vs distance (Friis) |
| `analysis/02_diode_model.py` | Simulates the voltage doubler in time and computes efficiency vs input power and load |
| `analysis/03_sweep_logger.py` | Drives the Arduino over serial and logs each sweep to `data/` as CSV |
| `analysis/04_efficiency_vs_load.py` | Measured efficiency vs load and power, compared with the model |
| `analysis/05_array_combining.py` | Four antennas, four detectors: each detector's voltage, their sum, and the total DC power |
| `analysis/06_live_demo.py` | Live display: a bar per detector, a scrolling trace, and a power sweep that builds up on screen |
| `firmware/rectenna_bench/` | Arduino sketch: serial commands, ADF4351 register setup, ADC readings |

## Running it

```bash
pip install numpy scipy matplotlib pandas pyserial
cd analysis
python 01_link_budget.py
python 02_diode_model.py
python 03_sweep_logger.py --dry-run     # simulated Arduino, no hardware needed
python 03_sweep_logger.py --port COM5   # real hardware: logs one sweep to data/
python 04_efficiency_vs_load.py         # efficiency vs load, from the single-detector runs
python 05_array_combining.py            # the latest four-antenna run
python 06_live_demo.py --dry-run        # live display with the simulated Arduino
python 06_live_demo.py                  # live display on the real bench
```

The Arduino understands one-line commands over serial at 115200 baud: `F 2400` (frequency in MHz), `P 0-3` (power step), `ON`/`OFF`, `R 16` (read all four channels, averaged 16 times), `L` (PLL lock), and `?`.

## Model predictions

![Link budget](figures/link_budget.png)

![Doubler transient](figures/doubler_transient.png)

![Efficiency vs power](figures/efficiency_vs_power.png)

## Next

- Add the measured data and the comparison plots to `data/` and `figures/`
- A version with left- and right-handed helical antennas, so the DC output depends on the handedness of a circularly polarized wave
