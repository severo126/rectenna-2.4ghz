# 05_array_combining.py — combine four antennas' microwaves BEFORE the diode (RF combining), or
# rectify each one and add the DC AFTER (DC combining)?
#
# Run it in parts:
#   python 05_array_combining.py model          Step 1-2 numbers (no hardware)
#   python 05_array_combining.py measure-cable  Step 3: wired cable interferometer (Arduino)
#   python 05_array_combining.py measure-air    Step 3b: two antennas, slide one (Arduino)
#   python 05_array_combining.py plot           Step 4: both figures from the saved CSVs
#
# Arrangement (a) and (b) data come from 03_sweep_logger.py runs: give the run a label containing
# "dccomb" (four antennas -> four detectors, channels 0-3) or "rfcomb" (four antennas -> resistive
# tree -> one detector on channel 0). The label is in the file name, which is how this file finds them.

import csv
import glob
import importlib.util
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from config import (c, f, lam, I_s, n, V_T, R_s, R_j0, G_TX_DBI, G_RX_DBI,
                    RG316_VF, L_JUMPER_SHORT, L_JUMPER_LONG, DATA_DIR)

Z0 = 50.0                  # Ω, every port of the cables and dividers
NVT = n * V_T              # V, the diode's voltage scale (about 27 mV)
R_V = 2 * (R_j0 + R_s)     # Ω, doubler's internal resistance = its best load (file 04)
DL_CABLE_M = L_JUMPER_LONG - L_JUMPER_SHORT   # m, cable length difference. Chain jumpers for more.
FIG_DIR = Path(DATA_DIR).parent / "figures"


# =============================================================================================
# STEP 1. Model
# =============================================================================================
def amplitude(p_w):
    """Peak voltage of a wave carrying power p_w on a 50 Ω line: P = V0² / 2Z0."""
    return np.sqrt(2 * Z0 * np.asarray(p_w, dtype=float))


def resistive_tree(a):
    """4-to-1 tree of resistive dividers used backwards: each stage gives (in1 + in2) / 2."""
    a = np.asarray(a, dtype=complex)
    return ((a[0] + a[1]) / 2 + (a[2] + a[3]) / 2) / 2          # = sum / 4


def wilkinson_tree(a):
    """Same tree with ideal lossless (Wilkinson) combiners: each stage gives (in1 + in2) / √2."""
    a = np.asarray(a, dtype=complex)
    s2 = np.sqrt(2)
    return ((a[0] + a[1]) / s2 + (a[2] + a[3]) / s2) / s2        # = sum / 2


def doubler_voc(v0):
    """Open-circuit DC out of the voltage doubler for a wave of peak amplitude v0.
    One diode: V = nV_T · ln I0(V_s / nV_T)  (exact for an ideal diode; I0 = Bessel function)
      small V_s: ≈ V_s² / 4nV_T  (square law, as in file 02);  large V_s: ≈ V_s (peak detector)
    V_s = 2·v0 (the high-impedance diode sees the source's full EMF). Doubler: two diodes, twice."""
    x = 2 * np.abs(v0) / NVT
    return 2 * NVT * np.log(np.i0(x))


def dc_power(v0):
    """DC power into the best load R_L = R_v."""
    return doubler_voc(v0) ** 2 / (4 * R_V)


def compare(p_each_w, phases=(0, 0, 0, 0)):
    """DC power for (a) four detectors added, (b) resistive tree -> one detector,
    (c) ideal Wilkinson tree -> one detector."""
    v = amplitude(p_each_w) * np.exp(1j * np.asarray(phases, dtype=float))
    return sum(dc_power(vi) for vi in v), dc_power(resistive_tree(v)), dc_power(wilkinson_tree(v))


def friis_dbm(d_m, p_tx_dbm):
    return p_tx_dbm + G_TX_DBI + G_RX_DBI + 20 * np.log10(lam / (4 * math.pi * np.asarray(d_m)))


# =============================================================================================
# STEP 2. Phase from cable length
# =============================================================================================
def cable_phase(dL_m, freq_hz, vf=RG316_VF):
    """Δφ = 2π ΔL / (v_f λ): the wave in the cable travels at v_f·c, so its wavelength is v_f·λ."""
    return 2 * math.pi * dL_m * np.asarray(freq_hz) / (vf * c)


def fringe_spacing_hz(dL_m, vf=RG316_VF):
    """Frequency change that winds Δφ through one full cycle: Δf = v_f c / ΔL."""
    return vf * c / dL_m


def two_arm_ratio(dphi):
    """Cable test, square law: DC(both arms) / DC(one arm) = 4 cos²(Δφ/2).
    Splitter then combiner: both arms give (a + a e^{iΔφ})/2, one arm alone gives a/2.
    Voltage ratio 2|cos(Δφ/2)|; the diode's DC follows POWER, so the ratio is squared."""
    return 4 * np.cos(np.asarray(dphi) / 2) ** 2


def run_model():
    print("STEP 1: DC power, relative to four separate detectors (a)")
    print("  P each  | resistive | Wilkinson in phase | Wilkinson random phases")
    rng = np.random.default_rng(0)
    for p_dbm in [-40, -30, -23, -20, -10, 0]:
        p = 1e-3 * 10 ** (p_dbm / 10)
        a, b, w = compare(p)
        rand = np.mean([compare(p, rng.uniform(0, 2 * np.pi, 4))[2] for _ in range(2000)])
        print(f"  {p_dbm:4d} dBm |   {b/a:5.2f}   |       {w/a:5.2f}        |   {rand/a:5.2f}")

    print("\nSTEP 2: cable phase")
    turns = cable_phase(DL_CABLE_M, f) / (2 * math.pi)
    print(f"  6 in -> 12 in at {f/1e9:.3f} GHz: {turns:.3f} wavelengths, "
          f"leftover {turns % 1:.2f} of a cycle ({360 * (turns % 1):.0f}°)")
    for fghz in [2.35, 2.40, 2.45, 2.50]:
        dphi = cable_phase(DL_CABLE_M, fghz * 1e9)
        print(f"  {fghz:.2f} GHz: Δφ = {math.degrees(dphi) % 360:5.1f}°   "
              f"voltage |cos(Δφ/2)| = {abs(math.cos(dphi / 2)):.2f}   DC ratio = {two_arm_ratio(dphi):.2f}")
    print(f"  Fringe spacing for ΔL = {DL_CABLE_M*100:.1f} cm: "
          f"{fringe_spacing_hz(DL_CABLE_M)/1e9:.2f} GHz (rubber ducks cover ~0.3 GHz, so test it wired)")
    print(f"  Over the air, maxima repeat every λ = {lam*100:.1f} cm of path difference")


# =============================================================================================
# STEP 3. Measurements (they reuse the serial functions from 03_sweep_logger.py)
# =============================================================================================
def load_logger():
    spec = importlib.util.spec_from_file_location("logger", Path(__file__).with_name("03_sweep_logger.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def measure_pair(lg, ser, channel, repeats=3):
    """Tare and read like the logger's sweep: fresh OFF zero before every ON."""
    dc = []
    for _ in range(repeats):
        lg.send_command(ser, "OFF"); time.sleep(lg.SETTLE_S)
        off = lg.read_mV(ser)[channel]
        lg.send_command(ser, "ON"); time.sleep(lg.SETTLE_S)
        on = lg.read_mV(ser)[channel]
        dc.append(on - off)
    return float(np.mean(dc)), float(np.std(dc, ddof=1))


def new_csv(label, columns):
    Path(DATA_DIR).mkdir(parents=True, exist_ok=True)
    path = Path(DATA_DIR) / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{label}.csv"
    fh = open(path, "w", newline="")
    w = csv.DictWriter(fh, fieldnames=columns)
    w.writeheader(); fh.flush()
    return path, fh, w


def measure_cable(channel=0, power_step=0, f_start=500, f_stop=4400, f_step=20):
    """Wired interferometer: synth -> divider (splitter) -> two cables of different length ->
    divider (combiner) -> one detector. Sweep F twice: both arms, then one arm unplugged."""
    lg = load_logger()
    ser = lg.connect()
    cols = ["freq_MHz", "arms", "V_dc_mV", "std_mV", "dL_m"]
    path, fh, w = new_csv("cable_interferometer", cols)
    freqs = np.arange(f_start, f_stop + 1, f_step)
    try:
        lg.send_command(ser, f"P {power_step}")      # lowest power keeps the diode nearer square law
        for arms in ("both", "one"):
            if arms == "one":
                input("\nUnplug ONE cable at the combiner (terminate it in 50 Ω if you can), Enter: ")
            else:
                input(f"\nBoth arms connected, ΔL = {DL_CABLE_M*100:.1f} cm. Press Enter: ")
            for fm in freqs:
                lg.send_command(ser, f"F {fm:.0f}")
                v, s = measure_pair(lg, ser, channel)
                w.writerow({"freq_MHz": fm, "arms": arms, "V_dc_mV": round(v, 3),
                            "std_mV": round(s, 3), "dL_m": DL_CABLE_M})
                fh.flush()
                print(f"  {arms:4s} {fm:5.0f} MHz: {v:7.2f} mV")
    finally:
        try:
            lg.send_command(ser, "OFF"); lg.send_command(ser, f"F {f/1e6:.0f}")
        except Exception:
            pass
        fh.close(); ser.close()
    print(f"Saved {path}")


def measure_air(channel=0, power_step=3, steps_cm=range(0, 26)):
    """Two antennas side by side, equal cables, one combiner, one detector. Fixed frequency.
    Slide ONE antenna toward the transmitter 1 cm at a time."""
    lg = load_logger()
    ser = lg.connect()
    path, fh, w = new_csv("air_slide", ["x_cm", "V_dc_mV", "std_mV", "freq_MHz"])
    try:
        lg.send_command(ser, f"F {f/1e6:.0f}")
        lg.send_command(ser, f"P {power_step}")
        for x in steps_cm:
            ans = input(f"Move antenna to +{x} cm, Enter (q = quit): ").strip().lower()
            if ans == "q":
                break
            v, s = measure_pair(lg, ser, channel, repeats=5)
            w.writerow({"x_cm": x, "V_dc_mV": round(v, 3), "std_mV": round(s, 3),
                        "freq_MHz": round(f / 1e6)})
            fh.flush()
            print(f"  {x:3d} cm: {v:7.2f} mV")
    finally:
        try:
            lg.send_command(ser, "OFF")
        except Exception:
            pass
        fh.close(); ser.close()
    print(f"Saved {path}")


# =============================================================================================
# STEP 3 analysis: fit the fringes
# =============================================================================================
def fit_fringes(x, y, scale_grid, phase_of):
    """Least-squares fit y ≈ A cos²(phase_of(x, s)/2 + φ0) + B over a grid of s and φ0.
    A and B come out of a linear solve for each (s, φ0). Returns the best s, φ0, A, B."""
    best = None
    for s in scale_grid:
        base = phase_of(x, s)
        for phi0 in np.linspace(0, math.pi, 90, endpoint=False):
            g = np.cos(base / 2 + phi0) ** 2
            M = np.column_stack([g, np.ones_like(g)])
            (A, B), *_ = np.linalg.lstsq(M, y, rcond=None)
            err = np.sum((M @ [A, B] - y) ** 2)
            if A > 0 and (best is None or err < best[0]):
                best = (err, s, phi0, A, B)
    return best[1:]


def latest(pattern):
    files = sorted(glob.glob(str(Path(DATA_DIR) / pattern)))
    return files[-1] if files else None


# =============================================================================================
# STEP 4. Plots
# =============================================================================================
def plot_cable(path):
    d = pd.read_csv(path)
    both = d[d["arms"] == "both"].set_index("freq_MHz")
    one = d[d["arms"] == "one"].set_index("freq_MHz")
    common = both.index.intersection(one.index)
    fm = common.values.astype(float)
    ratio = both.loc[common, "V_dc_mV"].values / one.loc[common, "V_dc_mV"].values
    dL = float(d["dL_m"].iloc[0])

    vf_fit, phi0, A, B = fit_fringes(
        fm * 1e6, ratio, np.arange(0.55, 0.90, 0.0005),
        lambda fr, vf: 2 * math.pi * dL * fr / (vf * c))
    print(f"Cable test: fitted v_f = {vf_fit:.3f}  (datasheet {RG316_VF}),  "
          f"fringe spacing {vf_fit * c / dL / 1e9:.2f} GHz")

    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    ax.plot(fm, ratio, "o", ms=3, label="measured: DC(both arms) / DC(one arm)")
    ff = np.linspace(fm.min(), fm.max(), 1000)
    ax.plot(ff, two_arm_ratio(cable_phase(dL, ff * 1e6)), color="C1", lw=1,
            label=f"prediction 4cos²(Δφ/2), v_f = {RG316_VF}")
    ax.plot(ff, A * np.cos(cable_phase(dL, ff * 1e6, vf_fit) / 2 + phi0) ** 2 + B, "--",
            color="C2", lw=1, label=f"fit, v_f = {vf_fit:.3f}")
    ax.set_xlabel("frequency (MHz)")
    ax.set_ylabel("normalised DC")
    ax.set_title(f"Cable interferometer, ΔL = {dL*100:.1f} cm")
    ax.grid(alpha=0.3); ax.legend(fontsize=8)
    fig.tight_layout()
    return fig


def plot_air(path):
    d = pd.read_csv(path)
    x = d["x_cm"].values / 100
    y = d["V_dc_mV"].values
    lam_fit, phi0, A, B = fit_fringes(x, y, np.arange(0.08, 0.20, 0.0002),
                                      lambda xx, L: 2 * math.pi * xx / L)
    print(f"Over the air: maxima every {lam_fit*100:.1f} cm (predicted λ = {lam*100:.1f} cm)")
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.errorbar(d["x_cm"], y, yerr=d["std_mV"], fmt="o", capsize=3, label="measured")
    xx = np.linspace(x.min(), x.max(), 400)
    ax.plot(xx * 100, A * np.cos(math.pi * xx / lam_fit + phi0) ** 2 + B, color="C1",
            label=f"fit: spacing {lam_fit*100:.1f} cm")
    ax.set_xlabel("antenna moved toward transmitter (cm)")
    ax.set_ylabel("V_dc (mV)")
    ax.set_title("Two antennas, one combiner: sliding one antenna")
    ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout()
    return fig


def plot_arrangements():
    """(a) DC combining vs (b) RF combining against power per antenna, with the model."""
    def load(tag):
        files = sorted(glob.glob(str(Path(DATA_DIR) / f"*{tag}*.csv")))
        return pd.concat([pd.read_csv(p) for p in files], ignore_index=True) if files else None

    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    p_dbm = np.linspace(-45, -5, 200)
    p_w = 1e-3 * 10 ** (p_dbm / 10)
    a_m, b_m, w_m = np.array([compare(p) for p in p_w]).T
    ax.plot(p_dbm, a_m * 1e9, color="C0", label="model (a) four detectors, DC added")
    ax.plot(p_dbm, b_m * 1e9, color="C3", label="model (b) resistive tree, one detector")
    ax.plot(p_dbm, w_m * 1e9, color="C2", ls="--", label="model, ideal Wilkinson tree")

    for tag, color, label, chans in [("dccomb", "C0", "measured (a)", [0, 1, 2, 3]),
                                     ("rfcomb", "C3", "measured (b)", [0])]:
        d = load(tag)
        if d is None:
            print(f"No '{tag}' runs found yet")
            continue
        d = d[d["channel"].isin(chans)].copy()
        d["P_DC_W"] = (d["V_dc_mV"] * 1e-3) ** 2 / d["R_load_ohm"]
        g = d.groupby(["distance_m", "power_dBm"])["P_DC_W"].sum().reset_index()
        g["P_each_dBm"] = friis_dbm(g["distance_m"], g["power_dBm"])
        ax.plot(g["P_each_dBm"], g["P_DC_W"] * 1e9, "o", color=color, label=label)

    ax.set_yscale("log")
    ax.set_xlabel("RF power per antenna (dBm, Friis)")
    ax.set_ylabel("total DC power (nW)")
    ax.set_title("Combine before the diode, or after?")
    ax.grid(True, which="both", alpha=0.3); ax.legend(fontsize=8)
    fig.tight_layout()
    return fig


def save(fig, name):
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(FIG_DIR / f"{name}.{ext}", dpi=200)
    print(f"Saved {FIG_DIR / name}.png/.pdf")


def run_plots():
    p = latest("*cable_interferometer*.csv")
    if p:
        save(plot_cable(p), "array_cable_interferometer")
    else:
        print("No cable interferometer data yet (run: measure-cable)")
    p = latest("*air_slide*.csv")
    if p:
        save(plot_air(p), "array_air_slide")
    else:
        print("No over-the-air data yet (run: measure-air)")
    save(plot_arrangements(), "array_dc_vs_rf_combining")
    plt.show()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "model"
    if cmd == "model":
        run_model()
    elif cmd == "measure-cable":
        measure_cable()
    elif cmd == "measure-air":
        measure_air()
    elif cmd == "plot":
        run_plots()
    else:
        print(__doc__ or "", "\nUse: model | measure-cable | measure-air | plot")
