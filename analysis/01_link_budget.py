# 01_link_budget.py — predict how much microwave power reaches one receive antenna.
#
# WHY: before you can say "my rectenna is 20% efficient", you need to know the power going IN.
# You can't measure RF power directly (no power meter), so you calculate it from the Friis
# transmission equation and check it against what you see. This is exactly how real wireless
# power and Wi-Fi engineers plan a link.
#
# THE PHYSICS:
#   A transmitter radiates power P_t. Far away, that power is spread over a sphere of area
#   4π d². An antenna "catches" an effective area A_e = G λ² / (4π). Put those together:
#
#       P_r = P_t · G_t · G_r · ( λ / (4π d) )²          (Friis, all in linear units)
#
#   In decibels it becomes a sum, which is how you'll usually see it:
#       P_r[dBm] = P_t[dBm] + G_t[dBi] + G_r[dBi] − 20·log10(4π d / λ) − cable losses
#
#   Analogy: spray paint. The can (transmitter) sprays a fixed amount; the further the wall, the
#   thinner the paint per square cm, going as 1/d². Your antenna is a small card held up to it.
#
# ---------------------------------------------------------------------------------------------
# STEP 1. Import your constants from config.py and whatever you use for maths and plotting.
from config import c,k,q,T,V_T, lam, f, P_TX_DBM, G_TX_DBI, G_RX_DBI, RG316_LOSS_DB_PER_M, P_TX_DBM_STEPS
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from config import DATA_DIR

#
# STEP 2. Write a function that converts dBm to watts, and one that goes back.
def dBm_to_watts(dBm):
    W = .001* 10**(dBm/10)
    return W

def watts_to_dBm(W):
    dBm = 10 * np.log10(W/.001)     # log10, not np.log (natural log)
    return dBm
#
# STEP 3. Write a function for the free-space path loss in dB at a distance d.
def fspl(d, wavelength = lam):
    return 20 * np.log10(4 * np.pi * d / wavelength)
#
# STEP 4. Write a function that returns received power P_r (dBm and watts) for a given
#   transmit setting, distance, gains and cable loss.
def cable_loss_db(length_m, loss_per_m = RG316_LOSS_DB_PER_M):
    return length_m * loss_per_m

def received_power(d, p_tx_dbm=P_TX_DBM, g_tx_dbi=G_TX_DBI,
                   g_rx_dbi=G_RX_DBI, cable_db=0.0):
    pr_dbm = p_tx_dbm + g_tx_dbi + g_rx_dbi - fspl(d) - cable_db
    return pr_dbm, dBm_to_watts(pr_dbm)

# STEP 5. Check you're in the FAR FIELD. Friis is only valid when d is larger than about
#   2 D² / λ (D = antenna size) and several wavelengths. For a ~10 cm antenna at λ = 12.5 cm,
#   work out the minimum distance and print a warning for anything closer.
#   WHY: closer than that, the 1/d² law fails and your measurements will "disagree" with
#   the model for a reason that isn't your circuit.
d_ant = .1

def far_field_min(d = d_ant, wavelength = lam, n_lambda = 3):
    return max(2 * d**2 / wavelength, n_lambda * wavelength)

d_ff = far_field_min()
print(f"Far field starts at about {d_ff:.2f} m")
for d in [0.25, 0.5, 1, 1.5, 2, 3]:
    if d < d_ff:
        print(f"WARNING: {d} m is in the near field, so don't trust Friis here")

# STEP 6. Make a table: distances 0.25, 0.5, 1, 1.5, 2, 3 m against the four power settings.
#   Print P_r in dBm and in microwatts.
distances = [.25,.5,1,1.5,2,3]
d_ff = far_field_min()

print(" d (m)  P_tx (dBm)  P_r (dBm)  P_r (uW)    (* = near field)")

for d in distances:
    flag = "*" if d < d_ff else " "
    for p_tx in P_TX_DBM_STEPS:
        pr_dbm, pr_w = received_power(d, p_tx_dbm = p_tx)
        print(f"{d:5.2f}{flag}   {p_tx:+5.0f}      {pr_dbm:7.1f}    {pr_w*1e6:7.2f}")

# STEP 7. Also compute the peak RF voltage at the diode: if the antenna is a 50 Ω source
#   delivering P_r into a matched load, V_peak = sqrt(2 · P_r · 50 Ω).
r0 = 50

def v_peak(p_w, r = r0):
    return np.sqrt(2 * p_w * r)

pr_dbm, pr_w = received_power(.5)
print(f"{v_peak(pr_w)*1e3:.1f} mV peak")

# quick self-checks of the STEP 2 / STEP 3 checkpoints
print(f"+5 dBm = {dBm_to_watts(5)*1e3:.2f} mW, 1 uW = {watts_to_dBm(1e-6):.1f} dBm, "
      f"FSPL(1 m) = {fspl(1):.1f} dB, FSPL(2 m) - FSPL(1 m) = {fspl(2) - fspl(1):.2f} dB")

# STEP 8. Plot P_r (dBm) against distance on a log x-axis for all four power settings.
#   Save the figure to your data folder. You'll overlay measured points on it later.

d = np.logspace(np.log10(.2),np.log10(3),200)

fig, ax = plt.subplots(figsize=(7,4.5))
for p_tx in P_TX_DBM_STEPS:
    p_dbm, _ = received_power(d, p_tx_dbm = p_tx)
    ax.plot(d,p_dbm, label = f"P_tx = {p_tx:+.0f} (dBm)")

ax.axvspan(d.min(), d_ff, color="grey", alpha=0.2, label="near field (don't trust)")
ax.set_xscale("log")
ax.set_xlabel("distance d (m)")
ax.set_ylabel("received power P_r (dBm)")
ax.set_title("Friis prediction, 2.4 GHz, 3 dBi + 3 dBi")
ax.grid(True, which="both", alpha=0.3)
ax.legend()

DATA_DIR.mkdir(parents=True, exist_ok=True)
fig.savefig(DATA_DIR / "link_budget.png", dpi=150, bbox_inches="tight")

# STRETCH: real rooms have reflections (multipath). Put your setup near a wall vs in the middle
#   of a room and see if the measurement wiggles around the Friis line. Two-ray model:
#   the direct wave and a floor-bounce wave add with a phase difference, giving ripples.
