# 06_live_demo.py — watch the rectenna work, live. Made for recording a demo video.
#
# One window, three pictures that move while you watch:
#   left          one bar per detector (mV), plus a bar for their sum
#   top right     the last 30 seconds as a scrolling trace
#   bottom right  a power sweep that builds up point by point when you press s
#
# USAGE:  python 06_live_demo.py                       (four detectors on A0-A3, 22 kΩ loads)
#         python 06_live_demo.py --channels 0,3        (show only some of the detectors)
#         python 06_live_demo.py --load 4700           (your load resistor, in ohms)
#         python 06_live_demo.py --dry-run             (no hardware: the logger's pretend Arduino)
#
# KEYS (click the window first):
#   space   transmitter on / off        0 1 2 3   power step (-4, -1, +2, +5 dBm)
#   z       re-zero (measure the OFF level again)
#   s       power sweep: steps P 0..3 and plots total DC power against transmit power
#   f       full screen                 q         quit (always switches the transmitter off)
#
# It reuses connect(), send_command() and read_mV() from 03_sweep_logger.py, so the Arduino
# is driven exactly the way the logger drives it. Close the Arduino IDE's Serial Monitor first.

import argparse
import importlib.util
import time
from collections import deque
from pathlib import Path
from statistics import mean

import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

from config import SERIAL_PORT

CH_COLORS = ["#22d3ee", "#4ade80", "#a78bfa", "#f472b6"]   # A0..A3
SUM_COLOR = "#fbbf24"
TX_COLOR = "#fb923c"
ZERO_READS = 5             # OFF readings averaged for the zero level
MIN_TOP_MV = 5.0           # the voltage axes never zoom in closer than this


def load_logger():
    """Import 03_sweep_logger.py (its name starts with a digit, so a plain `import` can't)."""
    spec = importlib.util.spec_from_file_location("logger", Path(__file__).with_name("03_sweep_logger.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fmt_power(p_w):
    """2.9e-6 -> '2.90 µW'. Picks the unit so the number stays readable."""
    for scale, unit in ((1e-3, "mW"), (1e-6, "µW"), (1e-9, "nW"), (1e-12, "pW")):
        if p_w >= scale:
            return f"{p_w / scale:.2f} {unit}"
    return "0 pW"


class LiveDemo:
    def __init__(self, lg, ser, channels, r_load, power_step=3, window_s=30.0):
        self.lg, self.ser = lg, ser
        self.channels = channels
        self.r_load = r_load
        self.window_s = window_s
        self.step = power_step
        self.tx_on = False
        self.zero = [0.0, 0.0, 0.0, 0.0]         # OFF level of A0..A3, subtracted from every reading
        self.history = deque()                   # (time, [mV per shown channel])
        self.job = None                          # the running power sweep, if any
        self.sweep_points = []                   # (transmit dBm, total DC power in W)
        self.sweep_done = False
        self.status = ""                         # what is happening right now (sweep progress, errors)
        self.note = ""                           # shown whenever there is no status
        self.closed = False

    # ---- talking to the Arduino ---------------------------------------------------------------
    def cmd(self, text):
        return self.lg.send_command(self.ser, text)

    def settle(self):
        time.sleep(self.lg.SETTLE_S)

    def set_tx(self, on):
        self.cmd("ON" if on else "OFF")          # ERR,NOLOCK raises ArduinoError here
        self.tx_on = on

    def set_step(self, step):
        self.cmd(f"P {step}")
        self.step = step

    def take_zero(self):
        """Transmitter off, average a few readings: that is 'nothing'. Then back to how it was."""
        was_on = self.tx_on
        self.set_tx(False)
        self.settle()
        reads = [self.lg.read_mV(self.ser) for _ in range(ZERO_READS)]
        self.zero = [mean(r[ch] for r in reads) for ch in range(4)]
        if was_on:
            self.set_tx(True)
            self.settle()

    def read(self):
        """One reading of the shown channels, in mV above the zero level."""
        raw = self.lg.read_mV(self.ser)
        return [raw[ch] - self.zero[ch] for ch in self.channels]

    def dc_power(self, values_mV):
        """Each detector drives its own load resistor: P = V² / R, added up. Negative = noise = 0."""
        return sum((max(v, 0.0) * 1e-3) ** 2 / self.r_load for v in values_mV)

    # ---- the power sweep, one OFF/ON pair per screen update so the window never freezes ---------
    def sweep_job(self):
        lg = self.lg
        was_step, was_on = self.step, self.tx_on
        self.sweep_points, self.sweep_done = [], False
        try:
            for step, dbm in enumerate(lg.POWER_DBM):
                self.set_step(step)
                pairs = []
                for i in range(lg.REPEATS):
                    self.status = f"power sweep: P {step} ({dbm:+d} dBm), reading {i + 1} of {lg.REPEATS}"
                    self.set_tx(False); self.settle()
                    off = lg.read_mV(self.ser)           # a fresh zero for every reading, like the logger
                    self.set_tx(True); self.settle()
                    on = lg.read_mV(self.ser)
                    pairs.append([on[ch] - off[ch] for ch in self.channels])
                    yield pairs[-1]                      # hand the screen something to draw
                v = [mean(p[k] for p in pairs) for k in range(len(self.channels))]
                self.sweep_points.append((dbm, self.dc_power(v)))
            self.sweep_done = True
        finally:
            self.status = ""
            if not self.closed:
                try:
                    self.set_step(was_step)
                    self.set_tx(was_on)
                except Exception:
                    pass

    # ---- the window ---------------------------------------------------------------------------
    def build_figure(self):
        plt.style.use("dark_background")
        for key in ("keymap.save", "keymap.quit", "keymap.quit_all"):
            plt.rcParams[key] = []                       # s and q are ours
        self.fig = plt.figure(figsize=(13, 7.3))
        try:
            self.fig.canvas.manager.set_window_title("Rectenna live demo")
        except Exception:
            pass
        grid = self.fig.add_gridspec(2, 2, width_ratios=[1, 1.25], left=0.07, right=0.97,
                                     top=0.80, bottom=0.17, hspace=0.42, wspace=0.22)
        self.ax_bar = self.fig.add_subplot(grid[:, 0])
        self.ax_trace = self.fig.add_subplot(grid[0, 1])
        self.ax_sweep = self.fig.add_subplot(grid[1, 1])

        self.fig.text(0.07, 0.94, "2.4 GHz rectenna, live", fontsize=22, weight="bold", va="center")
        self.txt_tx = self.fig.text(0.07, 0.875, "", fontsize=15, va="center")
        self.txt_power = self.fig.text(0.97, 0.94, "", fontsize=24, weight="bold", ha="right",
                                       va="center", color=SUM_COLOR)
        self.txt_sub = self.fig.text(0.97, 0.875, "", fontsize=12, ha="right", va="center", color="0.7")
        self.txt_status = self.fig.text(0.5, 0.068, "", fontsize=12, ha="center", color=TX_COLOR)
        self.fig.text(0.5, 0.02, "space: transmitter on/off     0 1 2 3: power     z: re-zero     "
                      "s: power sweep     f: full screen     q: quit",
                      fontsize=10, ha="center", color="0.6")

        # bars: one per detector, and their sum when there are several
        names = [f"A{ch}" for ch in self.channels]
        colors = [CH_COLORS[ch] for ch in self.channels]
        self.has_sum = len(self.channels) > 1
        if self.has_sum:
            names.append("sum"); colors.append(SUM_COLOR)
        self.bars = self.ax_bar.bar(names, [0.0] * len(names), color=colors, width=0.62)
        self.bar_labels = [self.ax_bar.text(b.get_x() + b.get_width() / 2, 0, "", ha="center",
                                            va="bottom", fontsize=13, weight="bold", color=c)
                           for b, c in zip(self.bars, colors)]
        self.ax_bar.set_ylabel("DC voltage out of each detector (mV)", fontsize=12)
        self.ax_bar.set_title("right now", fontsize=13, loc="left")
        self.ax_bar.tick_params(labelsize=13)
        self.ax_bar.grid(axis="y", alpha=0.2)

        # scrolling trace
        self.lines = [self.ax_trace.plot([], [], color=c, lw=1.6, label=nm)[0]
                      for nm, c in zip(names, colors)]
        if self.has_sum:
            self.lines[-1].set_linewidth(2.6)
        self.ax_trace.set_xlim(-self.window_s, 0)
        self.ax_trace.set_xlabel("seconds ago", fontsize=10)
        self.ax_trace.set_ylabel("mV", fontsize=11)
        self.ax_trace.set_title(f"the last {self.window_s:.0f} seconds", fontsize=13, loc="left")
        self.ax_trace.grid(alpha=0.2)
        self.ax_trace.legend(loc="upper left", ncol=len(names), fontsize=9, frameon=False)

        # power sweep
        dbm = list(self.lg.POWER_DBM)
        self.sweep_dots, = self.ax_sweep.plot([], [], "o", color=SUM_COLOR, ms=10, zorder=3,
                                              label="measured")
        self.sweep_ref, = self.ax_sweep.plot([], [], "--", color="0.6", lw=1.3,
                                             label="square law: ×4 for every +3 dB")
        self.ax_sweep.set_yscale("log")
        self.ax_sweep.set_xlim(dbm[0] - 1.5, dbm[-1] + 1.5)
        self.ax_sweep.set_xticks(dbm)
        self.ax_sweep.set_xticklabels([f"{d:+d}" for d in dbm])
        self.ax_sweep.set_ylim(0.01, 100)
        self.ax_sweep.set_xlabel("transmit power (dBm)", fontsize=10)
        self.ax_sweep.set_ylabel("total DC power (nW)", fontsize=11)
        self.ax_sweep.set_title("power sweep", fontsize=13, loc="left")
        self.ax_sweep.grid(True, which="both", alpha=0.15)
        self.sweep_hint = self.ax_sweep.text(0.5, 0.5, "press s to run a power sweep", ha="center",
                                             va="center", transform=self.ax_sweep.transAxes,
                                             fontsize=13, color="0.55")

        self.fig.canvas.mpl_connect("key_press_event", self.on_key)
        self.fig.canvas.mpl_connect("close_event", self.on_close)
        return self.fig

    def on_key(self, event):
        key = event.key
        if key == "q":
            plt.close(self.fig)
            return
        if self.job is not None:                 # keys wait until the sweep has finished
            return
        try:
            if key == " ":
                self.set_tx(not self.tx_on)
            elif key in ("0", "1", "2", "3"):
                self.set_step(int(key))
            elif key == "z":
                self.take_zero()
            elif key == "s":
                self.job = self.sweep_job()
        except self.lg.ArduinoError as e:
            self.status = f"Arduino: {e}"

    def on_close(self, _event=None):
        """Never leave the transmitter on."""
        if self.closed:
            return
        self.closed = True
        if self.job is not None:
            self.job.close()
            self.job = None
        try:
            self.cmd("OFF")
        except Exception:
            pass
        try:
            self.ser.close()
        except Exception:
            pass

    def update(self, _frame=None):
        """One screen update: get a reading (or one sweep step), then redraw the numbers."""
        if self.closed:
            return
        try:
            if self.job is not None:
                try:
                    values = next(self.job)
                except StopIteration:
                    self.job = None
                    values = self.read()
            else:
                values = self.read()
        except Exception as e:                   # no reply, ERR,..., or the USB cable came out
            self.job = None
            self.status = f"Arduino: {e}"
            self.txt_status.set_text(self.status)
            return

        now = time.monotonic()
        shown = values + [sum(values)] if self.has_sum else list(values)
        self.history.append((now, shown))
        while self.history and now - self.history[0][0] > self.window_s:
            self.history.popleft()

        # One shared voltage scale for the bars and the trace, from the biggest value on screen.
        peak = max(max(row) for _, row in self.history)
        low = min(min(row) for _, row in self.history)
        top = max(MIN_TOP_MV, 1.25 * peak)
        bottom = min(-0.05 * top, 1.25 * low)

        for bar, label, v in zip(self.bars, self.bar_labels, shown):
            bar.set_height(v)
            label.set_position((bar.get_x() + bar.get_width() / 2, max(v, 0) + 0.015 * top))
            label.set_text(f"{v:.1f}")
        self.ax_bar.set_ylim(bottom, top)

        ts = [t - now for t, _ in self.history]
        for k, line in enumerate(self.lines):
            line.set_data(ts, [row[k] for _, row in self.history])
        self.ax_trace.set_ylim(bottom, top)

        if self.sweep_points:
            self.sweep_hint.set_text("")
            xs = [d for d, _ in self.sweep_points]
            ys = [max(p * 1e9, 1e-6) for _, p in self.sweep_points]      # nW, kept above zero
            self.sweep_dots.set_data(xs, ys)
            self.ax_sweep.set_ylim(min(ys) / 4, max(ys) * 4)
            if self.sweep_done:
                # Square law: DC power goes as (RF power)², so 2 dB of DC for every 1 dB of RF.
                # Draw that slope through the lowest-power point and see where yours bends away.
                x0, y0 = xs[0], ys[0]
                self.sweep_ref.set_data(xs, [y0 * 10 ** (2 * (x - x0) / 10) for x in xs])
                self.ax_sweep.set_ylim(min(ys) / 4, max(max(ys), self.sweep_ref.get_ydata()[-1]) * 4)
                self.ax_sweep.legend(loc="upper left", fontsize=9, frameon=False)
            else:
                self.sweep_ref.set_data([], [])

        dbm = self.lg.POWER_DBM[self.step]
        self.txt_tx.set_text(f"transmitter {'ON' if self.tx_on else 'OFF'}   ·   P {self.step} ({dbm:+d} dBm)")
        self.txt_tx.set_color(TX_COLOR if self.tx_on else "0.55")
        self.txt_power.set_text(f"DC power: {fmt_power(self.dc_power(values))}")
        n = len(self.channels)
        self.txt_sub.set_text(f"{n} detector{'s' if n > 1 else ''}, each into {self.r_load / 1e3:g} kΩ")
        self.txt_status.set_text(self.status or self.note)


def build(argv=None):
    """Connect, zero, switch on, and build the window. Returns (demo, fig)."""
    ap = argparse.ArgumentParser(description="Live display of the rectenna detectors.")
    ap.add_argument("--port", default=SERIAL_PORT, help=f"serial port (default {SERIAL_PORT})")
    ap.add_argument("--dry-run", action="store_true", help="no hardware: simulated Arduino, fake data")
    ap.add_argument("--channels", default="0,1,2,3", help="channels to show, e.g. 0,1,2,3 or 0")
    ap.add_argument("--load", type=float, default=22000.0, help="load resistor on each detector, ohms")
    ap.add_argument("--power", type=int, default=3, choices=[0, 1, 2, 3], help="starting power step")
    ap.add_argument("--window", type=float, default=30.0, help="seconds of history in the trace")
    args = ap.parse_args(argv)

    channels = [int(c) for c in args.channels.split(",")]
    if not channels or any(c not in (0, 1, 2, 3) for c in channels) or len(set(channels)) != len(channels):
        ap.error("--channels takes different numbers from 0 to 3, e.g. 0,1,2,3")
    if args.load <= 0:
        ap.error("--load must be a positive number of ohms")

    lg = load_logger()
    ser = lg.connect(args.port, dry_run=args.dry_run)
    demo = LiveDemo(lg, ser, channels, args.load, args.power, args.window)
    try:
        demo.set_step(args.power)
        demo.take_zero()                         # leaves the transmitter off
        print("Zero level (mV):", ", ".join(f"A{ch} {demo.zero[ch]:.2f}" for ch in channels))
        demo.set_tx(True)
    except lg.ArduinoError as e:
        try:
            lg.send_command(ser, "OFF")
        except Exception:
            pass
        ser.close()
        raise SystemExit(f"The Arduino refused: {e}")
    fig = demo.build_figure()
    if args.dry_run:
        demo.note = "DRY RUN: simulated data, no hardware"
    return demo, fig


def main(argv=None):
    demo, fig = build(argv)
    anim = FuncAnimation(fig, demo.update, interval=60, cache_frame_data=False)   # keep `anim` alive
    try:
        plt.show()
    finally:
        demo.on_close()
    del anim
    print("Transmitter off. Bye.")


if __name__ == "__main__":
    main()
