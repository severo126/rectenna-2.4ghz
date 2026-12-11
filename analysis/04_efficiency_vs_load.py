# 04_efficiency_vs_load.py — turn your CSVs into the classic rectenna plot: efficiency versus
# load resistance (and versus input power), with the square-law model drawn on top.
#
#   P_DC = V_DC² / R_L        (measured)
#   P_RF from Friis (file 01) at the row's distance and power step
#   η    = P_DC / P_RF

import glob
import math
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from config import lam, G_TX_DBI, G_RX_DBI, I_s, n, V_T, R_s, R_j0, DATA_DIR

# ---------------------------------------------------------------------------------------------
# Settings: which slice of your data the load plot uses
# ---------------------------------------------------------------------------------------------
DISTANCE_M = 0.50        # the load sweep was done at this distance
POWER_STEP = 3           # P 3 = +5 dBm
CHANNEL = 0              # which detector
P_RF_UNCERT_DB = 2.0     # honest uncertainty on P_RF: antenna gain, mismatch, reflections
Z0 = 50.0                # Ω, the antenna/cable impedance the diode is fed from
FIG_DIR = Path(DATA_DIR).parent / "figures"


# ---------------------------------------------------------------------------------------------
# Physics helpers
# ---------------------------------------------------------------------------------------------
def friis_dbm(d_m, p_tx_dbm):
    """Received power (dBm) at distance d: P_t + G_t + G_r + 20 log10(λ / 4πd)."""
    return p_tx_dbm + G_TX_DBI + G_RX_DBI + 20 * np.log10(lam / (4 * math.pi * d_m))


def dbm_to_w(p_dbm):
    return 1e-3 * 10 ** (np.asarray(p_dbm) / 10)


# Square-law model of the voltage doubler (file 02, Part A), as a Thevenin source:
#   I'' = I_s / (n V_T)²                     the diode's "bend"
#   V_s² = 8 Z0 P_RF                         source EMF the high-impedance diode sees (2 × V0)
#   one diode:  V_oc = ¼ I'' V_s² R_j0       doubler: two in series -> twice that
#   R_v = 2 (R_j0 + R_s)                     internal resistance of the doubler
#   P_DC = V_oc² R_L / (R_v + R_L)²          peaks at R_L = R_v with P_max = V_oc² / 4R_v
# Only valid while V_s is well under n V_T (about 27 mV), i.e. low input power.
I2 = I_s / (n * V_T) ** 2
R_V = 2 * (R_j0 + R_s)


def model_voc(p_rf_w):
    return 2 * 0.25 * I2 * (8 * Z0 * p_rf_w) * R_j0


def model_eta(r_load, p_rf_w):
    voc = model_voc(p_rf_w)
    p_dc = voc ** 2 * r_load / (R_V + r_load) ** 2
    return p_dc / p_rf_w


# ---------------------------------------------------------------------------------------------
# STEP 1. Load every CSV, then group
# ---------------------------------------------------------------------------------------------
def load_all():
    files = sorted(glob.glob(str(Path(DATA_DIR) / "*.csv")))
    if not files:
        raise SystemExit(f"No CSV files in {DATA_DIR}. Run 03_sweep_logger.py first.")
    df = pd.concat([pd.read_csv(p).assign(file=Path(p).name) for p in files], ignore_index=True)
    print(f"Loaded {len(df)} rows from {len(files)} files")
    return df


def summarize(rows, by):
    """Mean V_dc per group. Error bar: spread between runs if there are several, else the
    run's own std over its repeats."""
    g = rows.groupby(by)
    out = g.agg(V_mV=("V_dc_mV", "mean"),
                spread_mV=("V_dc_mV", "std"),
                repeat_std_mV=("std_mV", "mean"),
                runs=("V_dc_mV", "size"),
                P_dBm=("P_RF_dBm", "mean")).reset_index()
    out["sigma_mV"] = out["spread_mV"].where(out["runs"] > 1, out["repeat_std_mV"])
    return out


# ---------------------------------------------------------------------------------------------
# STEP 2. P_DC and η, with error bars
# ---------------------------------------------------------------------------------------------
def add_power_and_eta(t, r_col):
    V = t["V_mV"] * 1e-3
    sV = t["sigma_mV"] * 1e-3
    R = t[r_col]
    t["P_DC_W"] = V ** 2 / R
    t["sigma_P_W"] = 2 * (sV / V.abs()) * t["P_DC_W"]          # σ_P ≈ 2 (σ_V / V) P
    t["P_RF_W"] = dbm_to_w(t["P_dBm"])
    t["eta_pct"] = 100 * t["P_DC_W"] / t["P_RF_W"]
    t["sigma_eta_pct"] = 100 * t["sigma_P_W"] / t["P_RF_W"]
    return t
# P_RF ±2 dB scales η by 10^(∓0.2): ×0.63 to ×1.58. That dwarfs the voltage error bars, so it
# is drawn as a shaded band on the model instead of being folded into each point.


# ---------------------------------------------------------------------------------------------
# STEP 3. η against R_L
# ---------------------------------------------------------------------------------------------
def plot_eta_vs_load(t, p_rf_dbm):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    p_rf = dbm_to_w(p_rf_dbm)
    R = np.logspace(2, 6, 400)
    eta = 100 * model_eta(R, p_rf)
    lo, hi = 10 ** (-P_RF_UNCERT_DB / 10), 10 ** (P_RF_UNCERT_DB / 10)
    ax.plot(R, eta, color="C1", label=f"square-law model ({p_rf_dbm:.1f} dBm)")
    ax.fill_between(R, eta * lo, eta * hi, color="C1", alpha=0.15,
                    label=f"model, P_RF ±{P_RF_UNCERT_DB:.0f} dB")
    ax.axvline(R_V, color="0.5", ls="--", lw=1)
    ax.text(R_V, ax.get_ylim()[1] * 0.95, f"  R_v = {R_V/1e3:.1f} kΩ", color="0.4", va="top")
    ax.errorbar(t["R_load_ohm"], t["eta_pct"], yerr=t["sigma_eta_pct"], fmt="o", color="C0",
                capsize=3, label="measured")
    ax.set_xscale("log")
    ax.set_xlabel("load resistance R_L (Ω)")
    ax.set_ylabel("efficiency η (%)")
    ax.set_title(f"Efficiency vs load at {DISTANCE_M:.2f} m, power step {POWER_STEP}, ch {CHANNEL}")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend()
    fig.tight_layout()
    return fig


# ---------------------------------------------------------------------------------------------
# STEP 4. η against input power at the best load
# ---------------------------------------------------------------------------------------------
def plot_eta_vs_power(t, r_best):
    fig, ax = plt.subplots(figsize=(7, 4.5))
    p_dbm = np.linspace(-45, -20, 200)          # square law only holds at low power
    ax.plot(p_dbm, 100 * model_eta(r_best, dbm_to_w(p_dbm)), color="C1",
            label=f"square-law model, R_L = {r_best/1e3:g} kΩ")
    ax.errorbar(t["P_dBm"], t["eta_pct"], yerr=t["sigma_eta_pct"], fmt="o", color="C0",
                capsize=3, label="measured (all distances and power steps)")
    ax.set_yscale("log")
    ax.set_xlabel("RF power into the rectifier P_RF (dBm, from Friis)")
    ax.set_ylabel("efficiency η (%)")
    ax.set_title(f"Efficiency vs input power, ch {CHANNEL}")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend()
    fig.tight_layout()
    return fig


# ---------------------------------------------------------------------------------------------
# STEP 5. The gap between model and measurement (fill in your own estimates)
# ---------------------------------------------------------------------------------------------
# The model assumes every microwatt Friis delivers reaches the diode, perfectly matched. Losses it
# ignores, with starting estimates to check against your bench:
#   - impedance mismatch at the detector input (no matching network): often 3-10 dB
#   - cable + SMA connectors: RG316 is 1.4 dB/m, plus ~0.1-0.2 dB per connector
#   - antenna gain below the listed 3 dBi, and polarization misalignment: 0-3 dB
#   - room reflections: ripple of a few dB as distance changes
#   - junction capacitance C_j0 shunting: small at 2.4 GHz (the junction keeps 99.8 % of V)
#   - the Uno's ADC loading the output and its ~5 mV resolution at low V_dc
# Because the diode is square-law, every 1 dB lost before the diode costs 2 dB of DC power.


# ---------------------------------------------------------------------------------------------
# STEP 6. Save
# ---------------------------------------------------------------------------------------------
def save(fig, name):
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        path = FIG_DIR / f"{name}.{ext}"
        fig.savefig(path, dpi=200)
        print(f"Saved {path}")


if __name__ == "__main__":
    df = load_all()
    df = df[df["channel"] == CHANNEL].copy()
    df["P_RF_dBm"] = friis_dbm(df["distance_m"], df["power_dBm"])

    # Load sweep: one distance, one power step, grouped by resistor
    sel = df[np.isclose(df["distance_m"], DISTANCE_M) & (df["power_step"] == POWER_STEP)]
    if sel.empty:
        raise SystemExit(f"No rows at {DISTANCE_M} m, power step {POWER_STEP}, channel {CHANNEL}.")
    by_load = add_power_and_eta(summarize(sel, "R_load_ohm"), "R_load_ohm")
    p_rf_dbm = by_load["P_dBm"].iloc[0]
    print(by_load[["R_load_ohm", "V_mV", "sigma_mV", "runs", "P_DC_W", "eta_pct",
                   "sigma_eta_pct"]].to_string(index=False))

    best = by_load.loc[by_load["eta_pct"].idxmax()]
    r_best = best["R_load_ohm"]
    print(f"\nP_RF at {DISTANCE_M} m: {p_rf_dbm:.1f} dBm = {dbm_to_w(p_rf_dbm)*1e6:.2f} µW")
    print(f"Measured best load: {r_best/1e3:g} kΩ, η = {best['eta_pct']:.3f} %")
    print(f"Model best load: R_v = {R_V/1e3:.2f} kΩ, η_max = "
          f"{100*model_eta(R_V, dbm_to_w(p_rf_dbm)):.3f} %   (R_j0 = {R_j0/1e3:.2f} kΩ)")

    # Power sweep: every distance and power step, at one load. Use the load you did the distance
    # sweep with: the one with the most (distance, power step) points; ties go to the best load.
    points = df.groupby("R_load_ohm").apply(lambda g: len(g[["distance_m", "power_step"]]
                                                          .drop_duplicates()))
    r_power = max(points.index, key=lambda r: (points[r], -abs(math.log(r / r_best))))
    print(f"Power plot uses R_L = {r_power/1e3:g} kΩ ({points[r_power]} points)")
    at_load = df[np.isclose(df["R_load_ohm"], r_power)]
    by_power = add_power_and_eta(summarize(at_load, ["distance_m", "power_step", "R_load_ohm"]),
                                 "R_load_ohm")

    save(plot_eta_vs_load(by_load, p_rf_dbm), "eta_vs_load")
    save(plot_eta_vs_power(by_power, r_power), "eta_vs_power")
    plt.show()
