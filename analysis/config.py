# config.py — every physical constant and setting for the project, in one place.
#
# WHY: the link budget, the diode model and the analysis scripts all need the same numbers.
# If each file types its own copy, one day they disagree and you chase a "bug" that is a typo.
# Every other script imports from here.
#
# Each one is a named constant in SI units (hertz, metres, watts, ohms, amps, volts), with the
# unit in a comment next to it. dB values stay in dB; convert to linear only where you use them.
#
# Filled in by Claude at severo's request (2026-11-05). Values marked CHECK are typical numbers
# you should confirm against your own parts or bench.

from pathlib import Path

# ---------------------------------------------------------------------------------------------
# STEP 1. Fundamental constants (CODATA 2018; c, k and q are exact by definition)
# ---------------------------------------------------------------------------------------------
c = 299_792_458.0          # m/s
k = 1.380649e-23           # J/K
q = 1.602176634e-19        # C
T = 295.0                  # K, room temperature (about 22 °C). CHECK: your room.
V_T = k * T / q            # V, thermal voltage. About 25.4 mV at 295 K.

# ---------------------------------------------------------------------------------------------
# STEP 2. The radio link
# ---------------------------------------------------------------------------------------------
f = 2.400e9                # Hz, bottom of the 2.4 GHz ISM band
lam = c / f                # m, wavelength. About 12.5 cm.

# ADF4351 output power: the only four steps the chip offers (datasheet, R4 output power bits).
P_TX_DBM_STEPS = [-4.0, -1.0, 2.0, 5.0]   # dBm
P_TX_DBM = P_TX_DBM_STEPS[-1]             # dBm, the +5 dBm maximum used in the checkpoints

# Antenna gains from the listing (approved.json). An ideal half-wave dipole is 2.15 dBi, so
# "3 dBi" from a cheap rubber duck is optimistic; treat it as ±1 dB.
G_TX_DBI = 3.0             # dBi
G_RX_DBI = 3.0             # dBi

# RG316 coax (typical spec-sheet values at 2.4 GHz). CHECK against your cable's sheet.
RG316_LOSS_DB_PER_M = 1.4  # dB/m at 2.4 GHz
RG316_VF = 0.695           # velocity factor (wave travels at 0.695 c in the cable)

# Jumper lengths you bought (approved.json): 6 in and 1 ft.
INCH = 0.0254              # m
L_JUMPER_SHORT = 6 * INCH  # m (0.152 m)
L_JUMPER_LONG = 12 * INCH  # m (0.305 m)

# ---------------------------------------------------------------------------------------------
# STEP 3. The diode (Broadcom HSMS-285x datasheet, "SPICE parameters" table)
# ---------------------------------------------------------------------------------------------
I_s = 3e-6                 # A, saturation current (microamps: unusually large, that's the point)
n = 1.06                   # ideality factor
R_s = 25.0                 # Ω, series resistance
C_j0 = 0.18e-12            # F, zero-bias junction capacitance
B_v = 3.8                  # V, breakdown voltage
# WHY these matter: I_s and n set how "bendy" the diode curve is near 0 V (that bend is what
#   makes DC). R_s and C_j0 set how fast it can respond: the cutoff 1/(2π R_s C_j0) must be well
#   above 2.4 GHz. B_v caps how much voltage you can ever get out.
f_cutoff = 1 / (2 * 3.141592653589793 * R_s * C_j0)   # Hz, about 35 GHz, so 2.4 GHz is fine

R_j0 = n * V_T / I_s       # Ω, zero-bias junction resistance. About 9 kΩ.
#                            Remember this number; it shows up again in file 04.

# ---------------------------------------------------------------------------------------------
# STEP 4. The bench
# ---------------------------------------------------------------------------------------------
# Load resistors. CHECK: trim this to the values actually in your assortment book.
R_LOADS = [1e3, 2.2e3, 4.7e3, 10e3, 22e3, 47e3, 100e3]   # Ω

# Arduino Uno (ATmega328P) ADC with the internal reference (see detector.ino).
ADC_VREF = 1.112             # V, nominal; the real chip is 1.0 to 1.2 V. Calibrate with the meter.
ADC_BITS = 10
V_PER_COUNT = ADC_VREF / 2**ADC_BITS   # V/count. About 1.07 mV per count.

# Serial port. CHECK: plug in the Uno and read the COM number from Windows Device Manager.
SERIAL_PORT = "COM5"
BAUD = 115200              # must match Serial.begin() in rectenna_bench.ino

# Where CSV data files go (project folder / data).
DATA_DIR = Path(__file__).resolve().parents[1] / "data"


if __name__ == "__main__":
    # Run `python3 config.py` to see the checkpoints.
    print(f"V_T         = {V_T * 1e3:.2f} mV      (expect ~25.4)")
    print(f"lambda      = {lam * 100:.2f} cm      (expect ~12.5)")
    print(f"R_j0        = {R_j0 / 1e3:.2f} kOhm    (expect ~9)")
    print(f"V_per_count = {V_PER_COUNT * 1e3:.3f} mV    (expect ~1.07)")
    print(f"f_cutoff    = {f_cutoff / 1e9:.1f} GHz    (must be >> 2.4)")
