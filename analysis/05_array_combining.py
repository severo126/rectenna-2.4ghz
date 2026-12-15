# 05_array_combining.py — four antennas, four detectors: how much does each one catch, and what
# do they add up to?
#
# Each antenna feeds its own Schottky detector (built dead-bug on the SMA connector). The diode
# turns the 2.4 GHz wave into a small DC voltage across that detector's load resistor, and the
# Uno reads the four voltages on A0..A3. "Combining" here is adding the four DC outputs. There is
# no phase to match, because every detector has already turned its wave into DC.
#
#   V_sum = V0 + V1 + V2 + V3                 (mV, the four outputs added)
#   P_DC  = V0²/R_L + V1²/R_L + V2²/R_L + V3²/R_L      (each detector into its own load)
#   P_RF  per antenna from Friis (file 01) at the run's distance and power step
#   η     = P_DC / (N · P_RF)                 (N = number of antennas)
#
# The data come from 03_sweep_logger.py runs that logged several channels (answer 0,1,2,3 at
# the channels prompt). Single-channel runs are file 04's job and are ignored here.
#
# USAGE:  python 05_array_combining.py                  (the latest four-antenna run)
#         python 05_array_combining.py --file dccomb    (the latest run with this in its file name)
#         python 05_array_combining.py --list           (show the array runs it can see)
#         python 05_array_combining.py --no-show        (save the figure, open no window)

import argparse
import glob
import math
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from config import lam, G_TX_DBI, G_RX_DBI, DATA_DIR

CH_COLORS = ["#22d3ee", "#4ade80", "#a78bfa", "#f472b6"]   # A0..A3, same as 06_live_demo.py
SUM_COLOR = "#f59e0b"
FIG_DIR = Path(DATA_DIR).parent / "figures"


# ---------------------------------------------------------------------------------------------
# Physics helpers
# ---------------------------------------------------------------------------------------------
def friis_dbm(d_m, p_tx_dbm):
    """Received power (dBm) at distance d: P_t + G_t + G_r + 20 log10(λ / 4πd)."""
    return p_tx_dbm + G_TX_DBI + G_RX_DBI + 20 * np.log10(lam / (4 * math.pi * np.asarray(d_m)))


def dbm_to_w(p_dbm):
    return 1e-3 * 10 ** (np.asarray(p_dbm) / 10)


# ---------------------------------------------------------------------------------------------
# STEP 1. Find the four-antenna runs
# ---------------------------------------------------------------------------------------------
def array_runs():
    """Every CSV in DATA_DIR that logged more than one channel, oldest first.
    File names start with the date and time, so sorting by name sorts by time."""
    runs = []
    for path in sorted(glob.glob(str(Path(DATA_DIR) / "*.csv"))):
        d = pd.read_csv(path)
        if {"channel", "V_dc_mV", "power_step"} <= set(d.columns) and d["channel"].nunique() > 1:
            runs.append((Path(path), d))
    return runs


def pick_run(runs, name_part=None):
    if name_part:
        runs = [r for r in runs if name_part.lower() in r[0].name.lower()]
    if not runs:
        raise SystemExit("No four-antenna run found. Run 03_sweep_logger.py and answer 0,1,2,3 "
                         "at the channels prompt." if not name_part else
                         f"No four-antenna run has {name_part!r} in its file name (try --list).")
    return runs[-1]                              # the latest one


# ---------------------------------------------------------------------------------------------
# STEP 2. One row per power step: the four voltages, their sum, the DC power, the efficiency
# ---------------------------------------------------------------------------------------------
def per_step(d):
    """Wide table: index = transmit power (dBm), one voltage column per channel, plus totals."""
    channels = sorted(d["channel"].unique())
    volts = d.pivot_table(index="power_dBm", columns="channel", values="V_dc_mV", aggfunc="mean")
    noise = d.pivot_table(index="power_dBm", columns="channel", values="std_mV", aggfunc="mean")
    r_load = d.groupby("power_dBm")["R_load_ohm"].first()
    dist = d.groupby("power_dBm")["distance_m"].first()

    t = pd.DataFrame(index=volts.index)
    for ch in channels:
        t[f"A{ch}_mV"] = volts[ch]
        # A negative ON − OFF is noise, not power, so it counts as zero.
        t[f"A{ch}_nW"] = 1e9 * (volts[ch].clip(lower=0) * 1e-3) ** 2 / r_load
    t["sum_mV"] = volts.sum(axis=1)
    t["P_DC_nW"] = t[[f"A{ch}_nW" for ch in channels]].sum(axis=1)
    t["P_RF_each_uW"] = 1e6 * dbm_to_w(friis_dbm(dist, t.index.values))
    t["eta_pct"] = 100 * (t["P_DC_nW"] * 1e-9) / (len(channels) * t["P_RF_each_uW"] * 1e-6)
    return t, noise, channels


def growth_per_step(volts):
    """How much the voltage grows for each +3 dB of transmit power.
    ×2 is the diode's square law (small signals). ×1.41 is a linear detector (large signals)."""
    v = np.asarray(volts, dtype=float)
    ratios = [b / a for a, b in zip(v[:-1], v[1:]) if a > 0.5 and b > 0.5]   # skip the ADC floor
    return float(np.median(ratios)) if ratios else float("nan")


# ---------------------------------------------------------------------------------------------
# STEP 3. The figure
# ---------------------------------------------------------------------------------------------
def plot_four(t, noise, channels, title):
    fig, (ax_v, ax_p) = plt.subplots(1, 2, figsize=(12, 4.8))
    dbm = t.index.values

    # Left: the voltage out of each detector, and their sum, against transmit power.
    for ch in channels:
        v = t[f"A{ch}_mV"]
        seen = v > 0                             # a log axis cannot show zero or below
        err = np.minimum(noise[ch][seen], v[seen] * 0.9)
        ax_v.errorbar(dbm[seen], v[seen], yerr=err, fmt="o-", color=CH_COLORS[ch % 4],
                      capsize=3, label=f"A{ch}")
    ax_v.plot(dbm, t["sum_mV"], "s-", color=SUM_COLOR, lw=2.4, ms=7, label="sum")
    ref = t["sum_mV"].iloc[0] * 2 ** ((dbm - dbm[0]) / 3)
    ax_v.plot(dbm, ref, "--", color="0.5", lw=1, label="square law: ×2 per +3 dB")
    ax_v.set_yscale("log")
    ax_v.set_xticks(dbm)
    ax_v.set_xticklabels([f"{d:+g}" for d in dbm])
    ax_v.set_xlabel("transmit power (dBm)")
    ax_v.set_ylabel("DC voltage (mV)")
    ax_v.set_title("what each detector puts out")
    ax_v.grid(True, which="both", alpha=0.3)
    ax_v.legend(fontsize=9)

    # Right: the DC power at each step, stacked by detector, so you see who contributes what.
    base = np.zeros(len(dbm))
    for ch in channels:
        part = t[f"A{ch}_nW"].values
        ax_p.bar(range(len(dbm)), part, bottom=base, color=CH_COLORS[ch % 4], label=f"A{ch}")
        base += part
    for i, total in enumerate(t["P_DC_nW"].values):
        ax_p.text(i, total, f"{total:,.0f} nW" if total >= 10 else f"{total:.2f} nW",
                  ha="center", va="bottom", fontsize=10)
    ax_p.set_xticks(range(len(dbm)))
    ax_p.set_xticklabels([f"{d:+g}" for d in dbm])
    ax_p.set_ylim(0, base.max() * 1.15 if base.max() > 0 else 1)
    ax_p.set_xlabel("transmit power (dBm)")
    ax_p.set_ylabel("DC power, all detectors added (nW)")
    ax_p.set_title("what they add up to")
    ax_p.grid(axis="y", alpha=0.3)
    ax_p.legend(fontsize=9, loc="upper left")

    fig.suptitle(title)
    fig.tight_layout()
    return fig


def save(fig, name):
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        path = FIG_DIR / f"{name}.{ext}"
        fig.savefig(path, dpi=200)
        print(f"Saved {path}")


# ---------------------------------------------------------------------------------------------
# STEP 4. Run it
# ---------------------------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Four antennas, four detectors: voltages and their sum.")
    ap.add_argument("--file", default=None, help="use the latest run with this text in its file name")
    ap.add_argument("--list", action="store_true", help="list the array runs and stop")
    ap.add_argument("--no-show", action="store_true", help="save the figure, open no window")
    args = ap.parse_args(argv)

    runs = array_runs()
    if args.list:
        for path, d in runs:
            print(f"{path.name}   channels {','.join(str(int(c)) for c in sorted(d['channel'].unique()))}   "
                  f"{d['distance_m'].iloc[0]:g} m   {d['R_load_ohm'].iloc[0] / 1e3:g} kΩ")
        if not runs:
            print(f"No four-antenna runs in {DATA_DIR}")
        return

    path, d = pick_run(runs, args.file)
    t, noise, channels = per_step(d)
    distance, r_load = d["distance_m"].iloc[0], d["R_load_ohm"].iloc[0]
    print(f"Run: {path.name}   ({len(channels)} detectors, {distance:g} m, {r_load / 1e3:g} kΩ loads)\n")

    show = t[[f"A{ch}_mV" for ch in channels] + ["sum_mV", "P_DC_nW", "P_RF_each_uW", "eta_pct"]]
    print(show.rename_axis("P_tx_dBm").round(3).to_string())

    top = t.iloc[-1]                              # the highest power step
    print(f"\nAt {t.index[-1]:+g} dBm:")
    for ch in channels:
        share = 100 * top[f"A{ch}_nW"] / top["P_DC_nW"] if top["P_DC_nW"] > 0 else 0.0
        print(f"  A{ch}: {top[f'A{ch}_mV']:7.2f} mV   {top[f'A{ch}_nW']:9.2f} nW   {share:5.1f} % of the DC power"
              f"   grows ×{growth_per_step(t[f'A{ch}_mV']):.2f} per +3 dB")
    print(f"  Sum: {top['sum_mV']:.1f} mV, {top['P_DC_nW']:.1f} nW of DC from {len(channels)} antennas")
    print(f"  Friis says about {top['P_RF_each_uW']:.1f} µW of RF reaches each antenna, so "
          f"η ≈ {top['eta_pct']:.2f} %  (P_RF is only good to about ±2 dB)")
    print("  Growth per +3 dB: ×2 is the diode's square law, ×1.41 is a linear detector.")

    title = f"Four antennas at {distance:g} m, {r_load / 1e3:g} kΩ loads   ({path.name})"
    save(plot_four(t, noise, channels, title), "four_antennas")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
