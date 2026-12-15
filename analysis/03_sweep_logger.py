# 03_sweep_logger.py — the laptop side of the instrument: send commands to the Arduino,
# collect readings, save them to CSV with everything you'd need to reproduce the measurement.
#
# WHY: good experimental data records its CONDITIONS, not just its numbers. Six weeks from now
# you won't remember which load resistor or distance a column came from. Each CSV row should
# answer "what exactly was set when this was measured?" on its own.
#
# WSL NOTE: WSL can't see USB serial ports by default. Either run this script with Windows
# Python (it can open "COM3" directly), or forward the USB device into WSL with usbipd-win.
# Windows Python is the easy path; your video harness already uses it.
#
# The questions it asks default to the four-antenna bench: four detectors on A0..A3, a 22 kΩ
# load on each. Press Enter to keep a default, or type your own value.
#
# USAGE:  python 03_sweep_logger.py                  (real Uno on the port set in config.py)
#         python 03_sweep_logger.py --port COM5      (another port)
#         python 03_sweep_logger.py --check          (just test the link: "?" and one "R 16")
#         python 03_sweep_logger.py --dry-run        (no hardware: simulated Arduino, fake data
#                                                     saved under data/dry_run/)
#
# ---------------------------------------------------------------------------------------------
# STEP 1. Connect.
# ---------------------------------------------------------------------------------------------
import sys
import time
import serial                          # the pyserial package ("pip install pyserial")
from config import SERIAL_PORT, BAUD   # e.g. "COM5", 115200


def connect(port=SERIAL_PORT, max_empty_reads=5, dry_run=False):
    """Open the serial port and wait until the Arduino says READY."""
    if dry_run:
        ser = FakeArduino()                  # no hardware: a pretend Uno (see below)
        port = "fake Arduino"
    else:
        try:
            ser = serial.Serial(port, BAUD, timeout=2)   # readline() gives up after 2 s
        except serial.SerialException as e:
            sys.exit(f"Could not open {port}: {e}\n"
                     "Is the Uno plugged in, and is the Arduino IDE's Serial Monitor closed?")

    print(f"Opened {port}, waiting for the Arduino to reboot...")

    empty = 0
    while empty < max_empty_reads:
        raw = ser.readline()                 # bytes, e.g. b'READY\r\n', or b'' on timeout
        line = raw.decode(errors="ignore").strip()   # bytes -> str, drop \r\n
        if line == "":
            empty += 1                       # nothing arrived in 2 s; still rebooting?
            continue
        if line == "READY":
            print("Arduino is READY")
            return ser                       # hand the open port to the rest of the script
        print(f"(ignoring boot text: {line!r})")     # anything printed before READY

    ser.close()
    sys.exit(f"No READY from the Arduino on {port} after "
             f"{max_empty_reads * 2} s. Wrong port, or sketch not uploaded?")


# (Step 1 test, now done by main() at the bottom:)
#   ser = connect()
#
# STEP 2. A send-command helper.
class ArduinoError(RuntimeError):
    """The Arduino answered ERR,... or didn't answer at all."""


def send_command(ser, command):
    """Send one command, return its one reply line (OK,... or DATA,...)."""
    ser.reset_input_buffer()                  # throw away any stale bytes left on the line
    ser.write((command + "\n").encode())      # str -> bytes; the sketch waits for \n
    reply = ser.readline().decode(errors="ignore").strip()

    if reply == "":
        raise ArduinoError(f"No reply to {command!r} within {ser.timeout} s")
    if reply.startswith("ERR"):
        raise ArduinoError(f"{command!r} -> {reply}")   # e.g. 'ON' -> ERR,NOLOCK
    return reply


def parse_data(line):
    """'DATA,48213,7.4,2.1,3.0,1.6' -> {'ms': 48213, 'mV': [7.4, 2.1, 3.0, 1.6]}"""
    parts = line.split(",")                   # ['DATA', '48213', '7.4', '2.1', '3.0', '1.6']
    if parts[0] != "DATA" or len(parts) != 6:
        raise ArduinoError(f"Not a DATA line: {line!r}")
    ms = int(parts[1])                        # Arduino's millis() when it read
    mV = [float(x) for x in parts[2:]]        # channels A0..A3, in millivolts
    return {"ms": ms, "mV": mV}


# (Step 2 test, now `--check` in main() at the bottom:)
#   ser = connect()
#   print(send_command(ser, "?"))             # help text: proves the round trip works
#   data = parse_data(send_command(ser, "R 16"))
#   print(data)                               # inputs grounded -> all about 0 mV
# A pretend Uno for `--dry-run`: same replies as rectenna_bench.ino, made-up voltages
# (roughly square law: V_dc doubles per +3 dB step). Lets you test this script with no hardware.
class FakeArduino:
    timeout = 0.0

    def __init__(self):
        import random
        self.rand = random.Random(0)
        self.f_mhz, self.step, self.on = 2400.0, 0, False
        self.out = [b"READY\r\n"]
        self.t0 = time.time()

    def reset_input_buffer(self):
        pass

    def readline(self):
        return self.out.pop(0) if self.out else b""

    def close(self):
        pass

    def write(self, data):
        words = data.decode().split()
        cmd, arg = (words[0].upper() if words else ""), (words[1] if len(words) > 1 else None)
        if cmd == "F" and arg:
            self.f_mhz = float(arg); reply = f"OK,F,{self.f_mhz:.3f}"
        elif cmd == "P" and arg in ("0", "1", "2", "3"):
            self.step = int(arg); reply = f"OK,P,{self.step}"
        elif cmd in ("ON", "OFF"):
            self.on = cmd == "ON"; reply = f"OK,{cmd}"
        elif cmd == "L":
            reply = "OK,L,1"
        elif cmd == "?":
            reply = "OK,HELP,F <MHz>|P <0-3>|ON|OFF|R <n>|L|?"
        elif cmd == "R":
            sig = [2.0, 1.4, 1.0, 0.7]                                   # mV at P 3, per channel
            mv = [0.8 + self.rand.gauss(0, 0.05) +
                  (s * 2 ** (self.step - 3) if self.on else 0.0) for s in sig]
            ms = int((time.time() - self.t0) * 1000)
            reply = "DATA," + str(ms) + "," + ",".join(f"{v:.2f}" for v in mv)
        else:
            reply = "ERR,UNKNOWN"
        self.out.append((reply + "\r\n").encode())
        return len(data)


#
# STEP 3. Describe the run.
#
def ask(prompt, default, convert=str):
    """Ask one question; Enter keeps the default; re-ask if the answer won't convert."""
    while True:
        try:
            answer = input(f"{prompt} [{default}]: ").strip()
        except EOFError:                         # no keyboard (stdin piped/closed): keep default
            print()
            return default
        if answer == "":
            return default
        try:
            return convert(answer)
        except ValueError:
            print(f"  couldn't read {answer!r}, try again")


def describe_run():
    """Collect the run's conditions once. Every CSV row will carry a copy."""
    print("\nDescribe this run (press Enter to keep the value in brackets):")
    run = {
        "distance_m": ask("Distance TX to RX antenna, metres", 0.279, float),   # 11 in, the array bench
        "channels":   ask("Channels with an antenna/detector connected (e.g. 0,1)", [0, 1, 2, 3],
                          lambda s: [int(c) for c in s.split(",")]),
        "R_load_ohm": ask("Load resistor, ohms", 22000.0, float),               # best load from file 04
        "notes":      ask("Notes (antenna orientation, room, anything odd)", ""),
    }
    print("Run:", run)
    return run


# (Step 3 test:)
#   ser = connect()
#   run = describe_run()
# STEP 4. The sweep.
import time
from statistics import mean, stdev

POWER_DBM = [-4, -1, 2, 5]     # ADF4351 output power for P 0..3 (move to config.py if it's there)
FREQ_MHZ = 2400                # the sketch's default after READY
N_AVG = 16                     # samples the Arduino averages per R command
REPEATS = 5                    # OFF/ON pairs per power step
SETTLE_S = 0.1                 # let the detector's output settle after ON


def read_mV(ser):
    """One averaged reading of all four channels, in mV."""
    return parse_data(send_command(ser, f"R {N_AVG}"))["mV"]


def sweep(ser, run, write_row):
    """For each power step: tare (OFF, read), weigh (ON, read), repeat. One row per channel per step."""
    try:
        for step, dBm in enumerate(POWER_DBM):
            send_command(ser, f"P {step}")
            offs, ons = [], []                       # one list entry per repeat, each holding 4 channels
            for _ in range(REPEATS):
                send_command(ser, "OFF")
                time.sleep(SETTLE_S)
                offs.append(read_mV(ser))            # the zero, taken fresh every time
                send_command(ser, "ON")              # ERR,NOLOCK raises here and stops the sweep
                time.sleep(SETTLE_S)
                ons.append(read_mV(ser))

            for ch in run["channels"]:
                v_off = [o[ch] for o in offs]
                v_on  = [o[ch] for o in ons]
                v_dc  = [on - off for on, off in zip(v_on, v_off)]   # each ON minus ITS OWN zero
                row = {
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "frequency_MHz": FREQ_MHZ,
                    "power_step": step,
                    "power_dBm": dBm,
                    "channel": ch,
                    "V_off_mV": round(mean(v_off), 3),
                    "V_on_mV": round(mean(v_on), 3),
                    "V_dc_mV": round(mean(v_dc), 3),
                    "std_mV": round(stdev(v_dc), 3),
                    "repeats": REPEATS,
                    **run,                           # distance, R_load, notes: the label on the jar
                }
                write_row(row)
            print(f"P {step} ({dBm:+d} dBm) done")
    finally:
        try:
            send_command(ser, "OFF")                 # never leave the transmitter on
        except Exception:
            pass


# (Step 4 test:)
#   ser = connect()
#   run = describe_run()
#   sweep(ser, run, write_row=print)                 # for now each row just prints; Step 5 makes it a CSV
#
# STEP 5. The CSV.
import csv
from pathlib import Path
from config import DATA_DIR

COLUMNS = ["timestamp", "frequency_MHz", "power_step", "power_dBm", "distance_m",
           "R_load_ohm", "channel", "V_off_mV", "V_on_mV", "V_dc_mV", "std_mV",
           "repeats", "notes"]


def open_csv(label, folder=DATA_DIR):
    """Create a new dated CSV in DATA_DIR. Returns (path, write_row, close)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)            # make the data folder if it isn't there
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in label)
    path = folder / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{safe}.csv"

    f = open(path, "w", newline="")                      # newline="" stops blank lines on Windows
    writer = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
    writer.writeheader()                                 # first line: the column names
    f.flush()

    def write_row(row):
        writer.writerow(row)                             # dict -> one comma-separated line
        f.flush()                                        # push it to disk NOW, not "later"

    return path, write_row, f.close


# (Step 5 test, now mode 1 of main() at the bottom:)
#   ser = connect()
#   run = describe_run()
#   label = ask("Short label for the file name", "sweep")
#   path, write_row, close = open_csv(label)
#   print(f"Writing to {path}")
#   try:
#       sweep(ser, run, write_row)                       # same sweep as before, now saving rows
#   finally:
#       close()                                          # always close the file...
#       ser.close()                                      # ...and release COM3
#   print(f"Saved {path}")
#
# STEP 6. Distance sweep mode (optional but satisfying).
#
DISTANCES_M = [0.40, 0.50, 0.75, 1.00, 1.50, 2.00]   # start beyond 3λ ≈ 0.375 m (far field, file 01)


def distance_sweep(ser, run, write_row, distances=DISTANCES_M):
    """Prompt for each distance, then do a full power sweep there. Same CSV, same columns."""
    for i, d in enumerate(distances, start=1):
        try:
            answer = input(f"\n[{i}/{len(distances)}] Move RX antenna to {d:.2f} m, then press Enter "
                           f"(s = skip, q = quit): ").strip().lower()
        except EOFError:
            answer = ""
        if answer == "q":
            print("Stopping distance sweep.")
            break
        if answer == "s":
            continue
        here = {**run, "distance_m": d}          # copy of run with this distance; run itself unchanged
        sweep(ser, here, write_row)              # its finally sends OFF, so RF is off while you move


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Drive the rectenna bench Arduino and log a CSV.")
    ap.add_argument("--port", default=SERIAL_PORT, help=f"serial port (default {SERIAL_PORT})")
    ap.add_argument("--dry-run", action="store_true",
                    help="no hardware: talk to a simulated Arduino (data is fake)")
    ap.add_argument("--check", action="store_true",
                    help="only test the link: send '?' and one 'R 16', then exit")
    args = ap.parse_args(argv)

    ser = connect(args.port, dry_run=args.dry_run)
    if args.check:
        print(send_command(ser, "?"))
        print(parse_data(send_command(ser, f"R {N_AVG}")))
        ser.close()
        return
    run = describe_run()
    if args.dry_run:
        run["notes"] = ("DRY RUN, simulated data. " + run["notes"]).strip()
    mode = ask("Mode: 1 = one sweep here, 2 = distance sweep", 1, int)
    label = ask("Short label for the file name", "distance" if mode == 2 else "sweep")
    # fake data goes in data/dry_run/ so 04 and 05 never mistake it for a measurement
    path, write_row, close = open_csv(label, Path(DATA_DIR) / "dry_run" if args.dry_run else DATA_DIR)
    print(f"Writing to {path}")
    try:
        if mode == 2:
            distance_sweep(ser, run, write_row)
        else:
            sweep(ser, run, write_row)
    finally:
        close()
        ser.close()
    print(f"Saved {path}")


if __name__ == "__main__":
    main()

