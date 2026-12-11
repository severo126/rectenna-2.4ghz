# rectenna-2.4ghz

Code for a 2.4 GHz rectenna array on a desk. A rectenna (rectifying antenna) turns microwaves into DC.

**Status (December 2026):** the firmware, physics models and logger are written. The hardware is assembled except for the antennas, and the first measurements come next. The plots below are model predictions, not measurements yet.

## The setup

- An Arduino Uno programs an ADF4351 synthesizer over SPI to put out a 2.4 GHz signal (at most +5 dBm, a few milliwatts).
- A rubber-duck antenna transmits it.
- Four receive antennas each feed an HSMS-285C Schottky-diode voltage doubler, which turns the microwave signal into a DC voltage.
- The Arduino reads the four DC voltages, and a Python script on the laptop logs them to CSV.

## Questions it answers

1. How much power reaches each antenna? (Friis equation)
2. How does a diode turn a tiny AC signal into DC, and why does efficiency drop at low power? (square-law region)
3. Which load resistor gives the most DC power?
4. Is it better to combine the four antennas' microwave signals before one diode, or to add the four DC outputs after? With an ideal combiner, combining first should win, because diode output grows with the square of the input voltage.

## Files

| File | What it does |
|---|---|
| `analysis/config.py` | All constants in one place: frequency, antenna gains, cable loss, diode parameters |
| `analysis/01_link_budget.py` | Received power vs distance (Friis) |
| `analysis/02_diode_model.py` | Simulates the voltage doubler in time and computes efficiency vs input power and load |
| `analysis/03_sweep_logger.py` | Drives the Arduino over serial and logs each sweep to `data/` as CSV |
| `analysis/04_efficiency_vs_load.py` | Measured efficiency vs load and power, compared with the model |
| `analysis/05_array_combining.py` | RF combining vs DC combining, plus a cable-phase interference test |
| `firmware/rectenna_bench/` | Arduino sketch: serial commands, ADF4351 register setup, ADC readings |

## Running it

```bash
pip install numpy scipy matplotlib pandas pyserial
cd analysis
python 01_link_budget.py
python 02_diode_model.py
python 03_sweep_logger.py --dry-run     # simulated Arduino, no hardware needed
python 03_sweep_logger.py --port COM5   # real hardware
```

The Arduino understands one-line commands over serial at 115200 baud: `F 2400` (frequency in MHz), `P 0-3` (power step), `ON`/`OFF`, `R 16` (read all four channels, averaged 16 times), `L` (PLL lock), and `?`.

## Model predictions

![Link budget](figures/link_budget.png)

![Doubler transient](figures/doubler_transient.png)

![Efficiency vs power](figures/efficiency_vs_power.png)

## Next

- Take the first measurements and add them, with the comparison plots, to `data/` and `figures/`
- A version with left- and right-handed helical antennas, so the DC output depends on the handedness of a circularly polarized wave
