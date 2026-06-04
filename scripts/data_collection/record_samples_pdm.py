"""
AWI — PDM Recording Script (Auto Mode)
========================================
Automatically records and saves clips when it detects you spoke.
No need to press Enter for every clip.

How it works:
  1. Sends 'r' to Arduino, gets a 1-second recording
  2. Checks RMS — if above threshold, assumes you spoke and saves it
  3. Waits 2 seconds, then records the next clip automatically
  4. Pauses for a break after 50 clips per class
  5. Skips and retries if the clip was too quiet (silence/noise)

Usage (from ~/AWI):
    source venv/bin/activate

    # Record all 6 classes automatically:
    python scripts/data_collection/record_samples_pdm.py

    # Record one class:
    python scripts/data_collection/record_samples_pdm.py --class focus

    # Check progress:
    python scripts/data_collection/record_samples_pdm.py --status

    # Find port:
    python scripts/data_collection/record_samples_pdm.py --list-ports
"""

import argparse
import struct
import sys
import time
import wave
from pathlib import Path

# ── Config ────────────────────────────────────────────────────────────────────

SAMPLE_RATE       = 16000
NUM_SAMPLES       = 16000
BYTES_PER_CLIP    = NUM_SAMPLES * 2
BAUD_RATE         = 115200
CLIPS_PER_CLASS   = 100
BREAK_AFTER       = 50
GAP_BETWEEN       = 2.0    # seconds between recordings
COUNTDOWN_SECS    = 3      # countdown before first clip of each class

# RMS thresholds
RMS_SPEECH_MIN    = 500    # below this = too quiet, skip and retry
RMS_SILENCE_MAX   = 300    # for silence class: skip if louder than this

DATA_DIR = Path(__file__).parent.parent.parent / "data" / "raw"
CLASSES  = ["focus", "meeting", "done", "leave", "status", "silence"]


# ── Serial ────────────────────────────────────────────────────────────────────

def find_arduino_port():
    try:
        import serial.tools.list_ports
    except ImportError:
        return None
    ports = list(serial.tools.list_ports.comports())
    for p in ports:
        if "arduino" in (p.description or "").lower() or "acm" in p.device.lower():
            return p.device
    return ports[0].device if ports else None


def list_ports():
    try:
        import serial.tools.list_ports
    except ImportError:
        sys.exit("pyserial not installed — run: pip install pyserial")
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        print("  No serial ports found.")
        return
    print(f"\n  {'Port':<14} Description")
    print("  " + "─" * 44)
    for p in ports:
        print(f"  {p.device:<14} {p.description}")
    print()


def open_port(port: str):
    try:
        import serial
    except ImportError:
        sys.exit("pyserial not installed — run: pip install pyserial")

    print(f"  Connecting to {port} at {BAUD_RATE} baud...")
    try:
        ser = serial.Serial(port, BAUD_RATE, timeout=8)
    except Exception as e:
        print(f"\n  ✗ Cannot open {port}: {e}")
        print("  → Run with --list-ports to find your port")
        print("  → Make sure Arduino IDE Serial Monitor is CLOSED")
        sys.exit(1)

    # Boot READY comes at ~1.5s; sleep 2.5s so it's gone, then
    # wait up to 8s for the next 2-second heartbeat
    time.sleep(2.5)
    ser.reset_input_buffer()

    print("  Listening for READY heartbeat (up to 8s)...", end="", flush=True)
    deadline = time.time() + 8
    while time.time() < deadline:
        try:
            line = ser.readline().decode(errors="replace").strip()
        except Exception:
            line = ""
        if "READY" in line:
            print(" ✓ Arduino ready.\n")
            return ser
        if "ERROR" in line:
            print(f"\n  ✗ Arduino error: {line}")
            sys.exit(1)

    print("\n  △ No READY — will try anyway (press reset if it fails).\n")
    return ser


def read_line(ser) -> str:
    return ser.readline().decode(errors="replace").strip()


def record_clip(ser) -> bytes:
    import serial as _serial

    ser.reset_input_buffer()
    ser.write(b"r")
    ser.flush()

    # Wait for BEGIN_SAMPLE
    deadline = time.time() + 6
    n_bytes  = BYTES_PER_CLIP
    while time.time() < deadline:
        line = read_line(ser)
        if not line:
            continue
        if line.startswith("ERROR"):
            raise RuntimeError(f"Arduino: {line}")
        if line.startswith("BEGIN_SAMPLE"):
            parts = line.split(":")
            if len(parts) >= 2:
                n_bytes = int(parts[1]) * 2
            break
    else:
        raise RuntimeError("Timeout — no BEGIN_SAMPLE received")

    # Read PCM bytes
    data     = b""
    deadline = time.time() + 8
    try:
        while len(data) < n_bytes:
            chunk = ser.read(n_bytes - len(data))
            if not chunk:
                if time.time() > deadline:
                    raise RuntimeError("Timeout reading audio bytes")
                continue
            data += chunk
    except (_serial.SerialException, OSError) as e:
        raise RuntimeError(f"Serial error: {e}")

    read_line(ser)  # drain END_SAMPLE
    return data


# ── Audio ─────────────────────────────────────────────────────────────────────

def rms_of(data: bytes) -> float:
    if len(data) < 2:
        return 0.0
    samples = struct.unpack(f"<{len(data)//2}h", data)
    return (sum(s * s for s in samples) / len(samples)) ** 0.5


def save_wav(data: bytes, class_dir: Path, class_name: str, index: int) -> Path:
    class_dir.mkdir(parents=True, exist_ok=True)
    out = class_dir / f"{class_name}_{index:03d}.wav"
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(data)
    return out


def count_existing(class_name: str) -> int:
    d = DATA_DIR / class_name
    return len(list(d.glob("*.wav"))) if d.exists() else 0


# ── UI ────────────────────────────────────────────────────────────────────────

def progress_bar(current, total, width=24):
    filled = int(width * current / total)
    return "[" + "█" * filled + "░" * (width - filled) + f"] {current}/{total}"


def print_status():
    print("\n  ══════════════════════════════════════════════")
    print("    DATASET STATUS")
    print("  ══════════════════════════════════════════════")
    total = 0
    for cls in CLASSES:
        n    = count_existing(cls)
        total += n
        done = "✓" if n >= CLIPS_PER_CLASS else " "
        bar  = progress_bar(n, CLIPS_PER_CLASS, width=20)
        print(f"  {done} {cls:<10} {bar}")
    print("  ──────────────────────────────────────────────")
    print(f"    Total : {total} / {CLIPS_PER_CLASS * len(CLASSES)}")
    print("  ══════════════════════════════════════════════\n")


def countdown(label: str, secs: int):
    """Print a live countdown before recording starts."""
    for i in range(secs, 0, -1):
        print(f"\r  {label} in {i}s... ", end="", flush=True)
        time.sleep(1)
    print(f"\r  {label} — GO!          ", flush=True)


# ── Auto recording loop ────────────────────────────────────────────────────────

def record_class_auto(ser, class_name: str):
    class_dir = DATA_DIR / class_name
    start_at  = count_existing(class_name)
    is_silence = (class_name == "silence")

    if start_at >= CLIPS_PER_CLASS:
        print(f"  '{class_name}' already complete ({start_at} clips). Skipping.\n")
        return

    # Instructions
    print()
    if is_silence:
        print(f"  SILENCE class — stay quiet, let the mic pick up background noise.")
        print(f"  Recording will auto-save if the clip is quiet enough.")
    else:
        print(f"  Say  ›› {class_name.upper()} ‹‹  clearly each time you hear the beep.")
        print(f"  Clip auto-saves if your voice is detected (RMS ≥ {RMS_SPEECH_MIN}).")
        print(f"  Say nothing / wait if a clip was an accident — it will be skipped.")

    print(f"  {CLIPS_PER_CLASS - start_at} clips needed. {GAP_BETWEEN}s gap between recordings.\n")

    if start_at > 0:
        print(f"  Resuming from clip {start_at + 1}/{CLIPS_PER_CLASS}")

    input("  Press ENTER to start (then just keep saying the word)... ")

    countdown(f"First recording", COUNTDOWN_SECS)

    i          = start_at
    skipped    = 0          # consecutive quiet skips
    MAX_SKIP   = 8          # pause and warn after this many consecutive skips

    while i < CLIPS_PER_CLASS:

        # ── Mid-class break ───────────────────────────────────────────────────
        if i == BREAK_AFTER and i > start_at:
            print()
            print("  ┌──────────────────────────────────────────────┐")
            print(f"  │  ☕  BREAK — {BREAK_AFTER} clips done for '{class_name}'")
            print( "  │  Rest your voice. Take your time.")
            print(f"  │  {CLIPS_PER_CLASS - BREAK_AFTER} clips remaining.")
            print("  └──────────────────────────────────────────────┘")
            input("\n  ▶  Press ENTER when ready to continue... ")
            countdown("Resuming", COUNTDOWN_SECS)

        # ── Record ────────────────────────────────────────────────────────────
        bar = progress_bar(i, CLIPS_PER_CLASS)
        print(f"  {bar}  Recording...", end="", flush=True)

        try:
            data = record_clip(ser)
        except RuntimeError as e:
            print(f"\n  ✗ {e}")
            print("  Retrying in 2s...")
            time.sleep(2)
            continue

        rms = rms_of(data)

        # ── Decision: save or skip ─────────────────────────────────────────────
        if is_silence:
            if rms > RMS_SILENCE_MAX:
                print(f"  RMS {rms:5.0f}  ✗ Too loud for silence — skipping")
                skipped += 1
            else:
                out = save_wav(data, class_dir, class_name, i)
                print(f"  RMS {rms:5.0f}  ✓ Saved → {out.name}")
                i      += 1
                skipped = 0
        else:
            if rms < RMS_SPEECH_MIN:
                print(f"  RMS {rms:5.0f}  ✗ Too quiet — say '{class_name}' louder")
                skipped += 1
            else:
                out = save_wav(data, class_dir, class_name, i)
                print(f"  RMS {rms:5.0f}  ✓ Saved → {out.name}")
                i      += 1
                skipped = 0

        # ── Too many consecutive skips — pause and check ───────────────────────
        if skipped >= MAX_SKIP:
            print()
            print("  ⚠  8 clips in a row were skipped.")
            if is_silence:
                print("  The room may be too noisy for silence samples.")
                print("  Try moving somewhere quieter, or lower RMS_SILENCE_MAX in the script.")
            else:
                print("  Possible causes:")
                print("  → Speaking too quietly or too far from the board")
                print("  → Board microphone gain needs adjustment (PDM_GAIN in sketch)")
                print("  → Wrong word / hesitating before speaking")
            choice = input("\n  Continue anyway? [Y/n]: ").strip().lower()
            if choice == "n":
                print("  Stopping this class.\n")
                return
            skipped = 0
            countdown("Resuming", COUNTDOWN_SECS)

        # ── Gap before next recording ──────────────────────────────────────────
        if i < CLIPS_PER_CLASS:
            time.sleep(GAP_BETWEEN)

    print(f"\n  ✓ '{class_name}' complete — {CLIPS_PER_CLASS} clips saved.\n")


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="AWI keyword auto-recording tool")
    parser.add_argument("--port",       help="Serial port, e.g. /dev/ttyACM0")
    parser.add_argument("--class",      dest="class_name",
                        help="Record one class only (default: all)")
    parser.add_argument("--status",     action="store_true",
                        help="Show clip counts and exit")
    parser.add_argument("--list-ports", action="store_true",
                        help="List available serial ports and exit")
    parser.add_argument("--rms-min",    type=float, default=RMS_SPEECH_MIN,
                        help=f"RMS threshold for speech detection (default {RMS_SPEECH_MIN})")
    args = parser.parse_args()

    if args.list_ports:
        list_ports()
        return
    if args.status:
        print_status()
        return


    # Allow overriding threshold from command line
    if args.rms_min != RMS_SPEECH_MIN:
        import builtins
        builtins.__dict__['RMS_SPEECH_MIN'] = args.rms_min

    print()
    print("  ╔══════════════════════════════════════════════╗")
    print("  ║  AWI — Auto Keyword Recording Tool          ║")
    print(f"  ║  {CLIPS_PER_CLASS} clips × {len(CLASSES)} classes = {CLIPS_PER_CLASS * len(CLASSES)} total             ║")
    print("  ╚══════════════════════════════════════════════╝")
    print_status()

    port = args.port or find_arduino_port()
    if not port:
        print("  ✗ Could not auto-detect Arduino port.")
        print("  Run with --list-ports and pass --port /dev/ttyACMx\n")
        sys.exit(1)
    if not args.port:
        print(f"  Auto-detected port: {port}")

    ser = open_port(port)

    targets = [args.class_name.lower()] if args.class_name else CLASSES
    if args.class_name and args.class_name.lower() not in CLASSES:
        print(f"  ✗ Unknown class '{args.class_name}'. Valid: {', '.join(CLASSES)}")
        sys.exit(1)

    for cls in targets:
        print(f"  ══════════════════════════════════════════════")
        print(f"  CLASS: {cls.upper()}")
        print(f"  ══════════════════════════════════════════════")
        record_class_auto(ser, cls)

    ser.close()
    print_status()
    print("  All done! Next: open notebooks/AWI_Training.ipynb in Colab\n")


if __name__ == "__main__":
    main()