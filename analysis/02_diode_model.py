# 02_diode_model.py — model how the Schottky diode turns microwaves into DC, and predict the
# efficiency curve before you measure it.
#
# WHY: this is the heart of the project, and of the whole rectenna field. The same physics
# explains why microwave rectennas reach 60-80% at high power, but collapse at low power, and why
# optical rectennas (your reading list) are stuck below 1%. You want to SEE that collapse in your
# own model first, so when the hardware shows it you recognise it.
#
# THE PHYSICS:
#   Shockley diode equation:   I(V) = I_s · ( exp( V / (n V_T) ) − 1 )
#   Near V = 0, expand in a Taylor series:
#       I(v) ≈ I'·v + ½ I''·v² + ...      with I' = I_s/(n V_T) and I'' = I_s/(n V_T)²
#   Drive it with v = V0·cos(ωt). The linear term averages to zero over a cycle. cos² averages to
#   ½. So the DC current is about ¼ · I'' · V0².
#   => At small signals DC output goes as V0², i.e. proportional to INPUT POWER. "Square law."
#   => Then efficiency = P_DC / P_in goes as P_DC ∝ P_in², so η ∝ P_in. Tiny power, tiny η.
#   At large signals the diode acts like a switch ("linear" or "peak detector" region), DC output
#   tracks V0 itself, and η flattens out high. Until V0 hits breakdown B_v, then it falls again.
#
#   Analogy: walking back and forth across a bowl-shaped valley. You always start at the bottom,
#   but your AVERAGE height is above it. The curvature of the bowl is I''. A flat floor (no
#   curvature) would give zero average, i.e. zero DC.
#
# ---------------------------------------------------------------------------------------------
# PART A. The square-law picture (pen and paper first, then code)
import numpy as np
from config import I_s, n, V_T, R_j0
from scipy.optimize import brentq
from scipy.integrate import solve_ivp
import matplotlib.pyplot as plt
from config import DATA_DIR
import math
import sys
from config import R_LOADS, C_j0
# ---------------------------------------------------------------------------------------------
# STEP A1. Derive ¼ I'' V0² yourself on paper. Then write a function that returns the predicted
#   small-signal DC current for a given V0.

nVT = n * V_T
I1 = I_s / nVT
I2 = I_s / nVT ** 2

def i_dc_small_signal(V0):
    return .25 * I2 * V0 ** 2


#
# STEP A2. "Voltage sensitivity" is how datasheets describe detectors: DC millivolts out per
#   microwatt in. For an open circuit (huge load) the DC voltage is the DC current times the
#   junction resistance R_j0. Write a function for open-circuit voltage vs input power.
#

R0 = 50

def v0_matched(P_in):
    return np.sqrt(2 * P_in * R_j0)

def v0_unmatched(P_in, r_source = R0):
    return 2 * np.sqrt(2 * P_in * r_source)

def v0_open_circuit(P_in, matched = True):
    V0 = v0_matched(P_in) if matched else v0_unmatched(P_in)
    return i_dc_small_signal(V0) * R_j0

# ---------------------------------------------------------------------------------------------
# PART B. Full time-domain simulation (this one shows the efficiency curve)
# ---------------------------------------------------------------------------------------------
# The Taylor series only works for small V0. To cover all powers, simulate the circuit in time.
#
# STEP B1. Draw the voltage doubler on paper: source (V0 cos ωt in series with 50 Ω),
#   series coupling cap, diode D1 to ground, diode D2 to the output node, output cap C_out,
#   load R_L. Label the two node voltages.
#
# STEP B2. Write Kirchhoff's current law at each node. Each capacitor gives C dV/dt, each diode
#   gives the Shockley current (include R_s if you're brave; skip it first), the load gives V/R_L.
#   You end up with two coupled first-order ODEs. Write them in the form d(state)/dt = f(t, state).

R0 = 50
C1 = 100e-12
C_OUT = 100e-12

def diode_current(v):
    return I_s * (np.exp(min(v / nVT, 60)) - 1)

def node_a_voltage(v_s,v_c1,v_out):

    def kcl_a(v_a):
        i_src = (v_s - v_c1 - v_a) / R0
        return i_src - diode_current(v_a - v_out) + diode_current(-v_a)
    return brentq(kcl_a, -10,10,xtol=1e-12)

def doubler_rhs(t, state, V0, f, R_L):

    v_c1, v_out = state
    v_s = V0 * np.cos(2 * np.pi * f * t)
    v_a = node_a_voltage(v_s, v_c1, v_out)
    i_src = (v_s - v_c1 - v_a) / R0

    i_d2 = diode_current(v_a - v_out)
    dvc1_dt = i_src / C1

    dvout_dt = (i_d2 - v_out / R_L) / C_OUT

    return [dvc1_dt, dvout_dt]
#
# STEP B3. Integrate them with an ODE solver over enough cycles to reach steady state.
#   HINTS: the RC time constant of C_out·R_L is far longer than one 2.4 GHz period (0.42 ns), so
#   you need many thousands of cycles: use a "stiff" solver method, and/or simulate at a
#   pretend lower frequency (the ideal diode model has no frequency dependence once you drop C_j,
#   so 1 MHz gives the same answer and runs 2400x faster; say why that's allowed in a comment).

F_RF = 2.4e9

def simulate(V0, R_L, f = F_RF, n_cycles = 3000):

    T = 1 / f
    sol = solve_ivp(doubler_rhs, (0,n_cycles * T), [0.0,0.0],
                    args = (V0, f, R_L), method = "Radau",
                    max_step = T / 10, rtol = 1e-6, atol = 1e-10)
    return sol.t, sol.y[0], sol.y[1]

def steady_state_vdc(t, v_out, f=F_RF, window=50):
    """Average V_out over the last `window` cycles, and warn if it's still rising."""
    T = 1 / f
    last = v_out[t > t[-1] - window * T].mean()
    prev = v_out[(t > t[-1] - 2*window*T) & (t <= t[-1] - window*T)].mean()
    if abs(last - prev) > 1e-3 * abs(last):
        print("WARNING: not settled yet, run more cycles")
    return last

# Why the "simulate at 1 MHz" trick is allowed: without C_j nothing in the model has its own
# time scale, so dividing f by k and multiplying every capacitor by k leaves the equations
# unchanged (same answer). It doesn't make the solver faster though: the step size scales with
# the period, so the number of steps per cycle stays the same. What costs time is the number of
# cycles needed to settle.

def plot_transient(V0=1.0, R_L=4.7e3):
    t, v_c1, v_out = simulate(V0, R_L)
    print(f"V_DC = {steady_state_vdc(t, v_out):.4f} V")
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 6))
    ax1.plot(t * 1e6, v_out)
    ax1.set_xlabel("time (us)"); ax1.set_ylabel("V_out (V)")
    last3 = t > t[-1] - 3 / F_RF
    ax2.plot((t[last3] - t[last3][0]) * 1e9, v_out[last3])
    ax2.set_xlabel("last 3 RF cycles (ns)"); ax2.set_ylabel("V_out (V)")
    fig.tight_layout()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(DATA_DIR / "doubler_transient.png", dpi=150)
    plt.show()


#
# STEP B4. Wrap it in a function: input power P_in and R_L in, steady-state DC voltage out.
#   Efficiency η = (V_DC² / R_L) / P_in.

# STEP B4
def dbm_to_w(p_dbm):
    return 1e-3 * 10 ** (p_dbm / 10)

def source_amplitude(P_in, r_source=R0):
    """Peak open-circuit source voltage (V) that makes P_in (W) available."""
    return np.sqrt(8 * r_source * P_in)

def dc_output(P_in, R_L, f=F_RF, chunk_cycles=1000, max_chunks=20, tol=1e-3):
    """Run the doubler until V_out stops changing. Returns steady V_DC (V)."""
    T = 1 / f
    V0 = source_amplitude(P_in)
    state = [0.0, 0.0]
    t_start = 0.0
    v_prev = None
    for _ in range(max_chunks):
        t_end = t_start + chunk_cycles * T
        sol = solve_ivp(doubler_rhs, (t_start, t_end), state, args=(V0, f, R_L),
                        method="Radau", max_step=T / 10, rtol=1e-6, atol=1e-10)
        t, v_out = sol.t, sol.y[1]
        v_dc = v_out[t > t_end - 50 * T].mean()
        if v_prev is not None and abs(v_dc - v_prev) < tol * abs(v_dc):
            return v_dc
        v_prev = v_dc
        state = sol.y[:, -1]      # carry on from where this chunk ended
        t_start = t_end
    print(f"WARNING: not settled after {max_chunks * chunk_cycles} cycles")
    return v_dc

def efficiency(P_in, R_L):
    """Returns (eta, V_DC). eta = DC power in R_L / available RF power."""
    v_dc = dc_output(P_in, R_L)
    return (v_dc**2 / R_L) / P_in, v_dc


#
# STEP B5. Sweep P_in from −40 dBm to +10 dBm at one load (say 4.7 kΩ). Plot η (%) against
#   P_in (dBm). Mark where your bench powers sit (from file 01).

def square_law_vdc(P_in, R_L):
    """Part A prediction of V_DC for the doubler (small signals only)."""
    V0 = source_amplitude(P_in)
    v_oc = 2 * 0.25 * I2 * V0**2 * R_j0
    return v_oc * R_L / (R_L + 2 * R_j0)

def sweep_power(R_L=4.7e3, p_dbm=np.arange(-40, 10.1, 5)):
    eta = []
    for p in p_dbm:
        e, v = efficiency(dbm_to_w(p), R_L)
        eta.append(e)
        print(f"{p:+5.0f} dBm  V_DC = {v*1e3:9.3f} mV  eta = {e*100:7.3f} %")
    return p_dbm, np.array(eta)

def plot_efficiency_vs_power(R_L=4.7e3):
    p_dbm, eta = sweep_power(R_L)
    p_fine = np.linspace(-40, 10, 200)
    eta_sq = square_law_vdc(dbm_to_w(p_fine), R_L)**2 / R_L / dbm_to_w(p_fine)

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.semilogy(p_dbm, eta * 100, "o-", label="time-domain simulation")
    ax.semilogy(p_fine, eta_sq * 100, "--", label="square-law (Part A)")
    ax.axvspan(-47.6, -23.0, color="tab:green", alpha=0.15, label="your bench range (file 01)")
    ax.set_xlim(-41, 11); ax.set_ylim(1e-3, 100)
    ax.set_xlabel("available RF power P_in (dBm)")
    ax.set_ylabel("efficiency (%)")
    ax.set_title(f"Doubler efficiency vs input power, R_L = {R_L/1e3:.1f} kOhm")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(DATA_DIR / "efficiency_vs_power.png", dpi=150, bbox_inches="tight")
    plt.show()


# STEP B6. Sweep R_L at a fixed P_in. Find the load that gives max η. Write the optimum down;
#   file 04 will compare it with your measurement. Think about why the optimum is near R_j0-ish
#   at low power (power transfer from a source to a load is best when they're matched).

def sweep_load(P_in, loads):
    eta = []
    for R_L in loads:
        e, v = efficiency(P_in, R_L)
        eta.append(e)
        print(f"  R_L = {R_L/1e3:6.2f} kOhm  V_DC = {v*1e3:8.2f} mV  eta = {e*100:7.3f} %")
    return np.array(eta)

def plot_efficiency_vs_load():
    loads = np.array(sorted(set(R_LOADS + [330.0, 470.0, 15e3, 33e3])))
    fig, ax = plt.subplots(figsize=(8, 5))
    for p_dbm in (-23.0, 0.0):            # your bench, and a "high power" case
        print(f"P_in = {p_dbm:+.0f} dBm")
        eta = sweep_load(dbm_to_w(p_dbm), loads)
        best = loads[np.argmax(eta)]
        print(f"  best R_L = {best/1e3:.2f} kOhm, eta = {eta.max()*100:.2f} %")
        ax.semilogx(loads, eta / eta.max(), "o-",
                    label=f"{p_dbm:+.0f} dBm (peak {eta.max()*100:.2f} %)")
    ax.axvline(2 * R_j0, color="grey", ls="--",
               label=f"2 R_j0 = {2*R_j0/1e3:.0f} kOhm (square-law optimum)")
    ax.set_xlabel("load resistance R_L (Ohm)")
    ax.set_ylabel("efficiency / its peak")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(DATA_DIR / "efficiency_vs_load.png", dpi=150, bbox_inches="tight")
    plt.show()

# Optimum (simulated): about 15 kOhm at -23 dBm (eta 0.32 %), about 330-470 Ohm at 0 dBm
# (eta 38.5 %). For a DOUBLER the low-power optimum is near 2 R_j0, not R_j0: for DC the two
# diodes are in series, so the source resistance the load sees is about 2 R_j0 = 18 kOhm.
#
# ---------------------------------------------------------------------------------------------
# PART C. Connect to the reading list
# ---------------------------------------------------------------------------------------------
# STEP C1. Re-run B5 with a diode that is much less "curved" (bigger n, smaller I_s) and
#   with a much higher frequency where C_j shorts the diode out. Write 3-4 sentences in a comment
#   on what this says about why optical rectennas (100s of THz) are so inefficient. This is the
#   "speed problem" from rectenna-speed-problem-papers.md, seen in your own numbers.

# With C_j across each diode, node A gets a capacitor, so V_A becomes a third state and the
# brentq solve is no longer needed. state = [V_C1, V_A, V_out].
def make_rhs(I_s_d, n_d, C_j, C1_d, C_out_d):
    nVT_d = n_d * V_T
    def i_d(v):
        return I_s_d * (math.exp(min(v / nVT_d, 60.0)) - 1.0)
    def rhs(t, state, V0, f, R_L):
        v_c1, v_a, v_out = state
        v_s = V0 * math.cos(2 * math.pi * f * t)
        i_src = (v_s - v_c1 - v_a) / R0
        i_d1 = i_d(-v_a)
        i_d2 = i_d(v_a - v_out)
        q_a = i_src + i_d1 - i_d2          # current into A, apart from the C_j's
        q_o = i_d2 - v_out / R_L           # current into OUT, apart from the capacitors
        dvout = (2 * q_o + q_a) / (2 * C_out_d + C_j)
        dva = (q_a + C_j * dvout) / (2 * C_j)
        return [i_src / C1_d, dva, dvout]
    return rhs

def efficiency_c(P_in, R_L, f, I_s_d=I_s, n_d=n, C_j=C_j0,
                 chunk_cycles=1000, max_chunks=20, tol=1e-3):
    # Scale C1 and C_out with 1/f so they stay near-shorts and settle in the same number of
    # cycles at any f. Only C_j is held fixed: it's the physics under test.
    scale = 2.4e9 / f
    rhs = make_rhs(I_s_d, n_d, C_j, C1 * scale, C_OUT * scale)
    T = 1 / f
    V0 = math.sqrt(8 * R0 * P_in)
    state, t_start, v_prev = [0.0, 0.0, 0.0], 0.0, None
    for _ in range(max_chunks):
        t_end = t_start + chunk_cycles * T
        sol = solve_ivp(rhs, (t_start, t_end), state, args=(V0, f, R_L),
                        method="Radau", max_step=T / 10, rtol=1e-6, atol=1e-10)
        v_dc = sol.y[2][sol.t > t_end - 50 * T].mean()
        if v_prev is not None and abs(v_dc - v_prev) < tol * abs(v_dc):
            break
        v_prev, state, t_start = v_dc, sol.y[:, -1], t_end
    return (v_dc**2 / R_L) / P_in

def run_part_c():
    cases = {
        "HSMS-285x, 2.4 GHz":           dict(f=2.4e9),
        "HSMS-285x, 24 GHz":            dict(f=24e9),
        "HSMS-285x, 240 GHz":           dict(f=240e9),
        "flatter diode (n=2), 2.4 GHz": dict(f=2.4e9, n_d=2.0),
    }
    for name, kw in cases.items():
        etas = [efficiency_c(dbm_to_w(p), 4.7e3, **kw) for p in (-20.0, 0.0)]
        print(f"{name:32s} -20 dBm: {etas[0]*100:8.4f} %   0 dBm: {etas[1]*100:7.3f} %")

# Results (R_L = 4.7 kOhm):        -20 dBm     0 dBm
#   HSMS-285x, 2.4 GHz              0.46 %      12.8 %
#   HSMS-285x, 24 GHz               0.0072 %    0.73 %
#   HSMS-285x, 240 GHz              ~0          ~0
#   flatter diode (n=2), 2.4 GHz    0.044 %     6.8 %
#
# What it means: adding the junction capacitance C_j barely changes the efficiency at 2.4 GHz,
# but at 24 GHz it drops 20-70x and at 240 GHz it is essentially zero, because 1/(wC_j) shorts
# the RF around the nonlinear junction. Making the diode less curved (n = 2) cuts the low-power
# efficiency by 10x, since square-law rectification depends only on I''. Optical rectennas run
# at hundreds of THz with tunnel diodes of weak curvature, so both effects hit at once: the speed
# problem and the curvature problem multiply, which explains efficiencies below 1%.


if __name__ == "__main__":
    # Usage: python3 02_diode_model.py [a | b3 | b5 | b6 | c]
    # The sweeps are slow (each point is a full simulation, ~30-60 s):
    # b5 ~10 min, b6 ~25 min, c ~10 min. Leave them running.
    part = sys.argv[1] if len(sys.argv) > 1 else "a"
    if part == "a":
        print(f"I'  = {I1:.3e} A/V   (R_j0 = {1/I1/1e3:.2f} kOhm)")
        print(f"I'' = {I2:.3e} A/V^2")
        print(f"22 mV peak -> {i_dc_small_signal(0.022)*1e6:.2f} uA DC")
        print(f"sensitivity matched:   {v0_open_circuit(1e-6, True)*1e3:.1f} mV/uW")
        print(f"sensitivity unmatched: {v0_open_circuit(1e-6, False)*1e3:.1f} mV/uW")
    elif part == "b3":
        plot_transient()
    elif part == "b5":
        plot_efficiency_vs_power()
    elif part == "b6":
        plot_efficiency_vs_load()
    elif part == "c":
        run_part_c()
    else:
        print("choose one of: a, b3, b5, b6, c")
