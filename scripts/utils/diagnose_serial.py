"""
AWI — Serial Diagnostic Tool
=============================
Run this BEFORE the recording script to see exactly what
the Arduino is sending over Serial.

Usage:
    cd ~/AWI
    source venv/bin/activate
    python scripts/utils/diagnose_serial.py

Press Ctrl+C to stop.
"""

import serial
import serial.tools.list_ports
import time
import sys

PORT = "/dev/ttyACM0"
BAUD = 115200

# ── Step 1: Show all available serial ports ───────────────────────────────────
print("\n══════════════════════════════════════════")
print("  STEP 1 — Available serial ports")
print("══════════════════════════════════════════")
ports = list(serial.tools.list_ports.comports())
if not ports:
    print("  ✗ No serial ports found at all.")
    print("    → Is the USB cable plugged in?")
    print("    → Try a different cable (some are charge-only)")
else:
    for p in ports:
        marker = "  ◀ will use this" if p.device == PORT else ""
        print(f"  {p.device}  —  {p.description}{marker}")

print()

# ── Step 2: Try to open the port ─────────────────────────────────────────────
print("══════════════════════════════════════════")
print(f"  STEP 2 — Opening {PORT} at {BAUD} baud")
print("══════════════════════════════════════════")
try:
    ser = serial.Serial(PORT, BAUD, timeout=3)
    print(f"  ✓ Port opened successfully")
except serial.SerialException as e:
    print(f"  ✗ Failed to open port: {e}")
    print()
    print("  Possible fixes:")
    print("  1. Wrong port — edit PORT at the top of this script")
    print("     Run:  ls /dev/ttyACM*  or  ls /dev/ttyUSB*")
    print("  2. Permission denied — run:  sudo usermod -a -G dialout $USER")
    print("     Then log out and back in")
    print("  3. Arduino IDE Serial Monitor is open — close it first")
    sys.exit(1)

# ── Step 3: Wait for Arduino to reset ────────────────────────────────────────
print()
print("══════════════════════════════════════════")
print("  STEP 3 — Waiting 3s for Arduino reset")
print("══════════════════════════════════════════")
print("  (Opening serial port triggers a board reset)")
for i in range(3, 0, -1):
    print(f"  {i}...", flush=True)
    time.sleep(1)
ser.reset_input_buffer()
print("  Ready.\n")

# ── Step 4: Listen for any spontaneous output ─────────────────────────────────
print("══════════════════════════════════════════")
print("  STEP 4 — Listening for spontaneous output (3s)")
print("══════════════════════════════════════════")
deadline = time.time() + 3
got_any = False
while time.time() < deadline:
    n = ser.in_waiting
    if n > 0:
        raw = ser.read(n)
        got_any = True
        print(f"  Arduino sent {n} bytes unprompted:")
        print(f"    raw  : {raw!r}")
        try:
            print(f"    text : {raw.decode('utf-8', errors='replace').strip()}")
        except Exception:
            pass

if not got_any:
    print("  (nothing received unprompted — that's normal for pdm_recorder)")

# ── Step 5: Send 'r' and watch the response ───────────────────────────────────
print()
print("══════════════════════════════════════════")
print("  STEP 5 — Sending 'r' command")
print("══════════════════════════════════════════")
ser.reset_input_buffer()
ser.write(b'r')
print("  Sent: b'r'")
print("  Waiting up to 6 seconds for response...\n")

buf = b""
deadline = time.time() + 6
while time.time() < deadline:
    n = ser.in_waiting
    if n > 0:
        chunk = ser.read(n)
        buf += chunk
        print(f"  +{len(chunk)} bytes  (total so far: {len(buf)})")

        # Show first 20 bytes as hex + ascii
        preview = buf[:min(len(buf), 40)]
        hex_str = " ".join(f"{b:02x}" for b in preview)
        try:
            asc_str = "".join(chr(b) if 32 <= b < 127 else "." for b in preview)
        except Exception:
            asc_str = "?"
        print(f"    hex  : {hex_str}")
        print(f"    ascii: {asc_str}")

        if len(buf) > 200:
            print("  (got enough data, stopping early)")
            break
    time.sleep(0.05)

# ── Step 6: Diagnose what we got ─────────────────────────────────────────────
print()
print("══════════════════════════════════════════")
print("  STEP 6 — Diagnosis")
print("══════════════════════════════════════════")

if len(buf) == 0:
    print("  ✗ Received NOTHING after sending 'r'")
    print()
    print("  Most likely causes:")
    print("  A) Wrong sketch uploaded — Arduino is not running pdm_recorder.ino")
    print("     → In Arduino IDE: open pdm_recorder.ino and click Upload")
    print("  B) Board is in bootloader mode (orange LED breathing)")
    print("     → Press the reset button once, then re-run this script")
    print("  C) Serial.begin() missing or wrong baud in the sketch")
    print("     → Check pdm_recorder.ino has: Serial.begin(115200)")
    print("     → Check pdm_recorder.ino has: while (!Serial);")

elif b"START" in buf:
    idx = buf.index(b"START")
    print(f"  ✓ Found START marker at byte {idx}")
    audio_bytes = len(buf) - idx - 5
    print(f"  ✓ Audio bytes received so far: {audio_bytes}")
    print(f"  ✓ Expected: {16000 * 2} bytes")
    if audio_bytes >= 16000 * 2:
        print("  ✓ Looks complete — your pdm_recorder.ino is working correctly!")
        print("    The recording script should work. Re-run it.")
    else:
        print("  △ Partial data — script stopped early, that's okay for diagnosis")
        print("    pdm_recorder.ino appears to be working.")

else:
    print(f"  ✗ Got {len(buf)} bytes but NO 'START' marker found")
    print(f"    First bytes: {buf[:60]!r}")
    print()
    print("  This usually means:")
    print("  A) Wrong sketch — a different sketch is running that also uses Serial")
    print("     → Upload pdm_recorder.ino again")
    print("  B) PDM.begin() is failing silently")
    print("     → Check the Serial output: if it prints 'PDM init failed!'")
    print("        the microphone is not initialising")
    print("  C) The sketch is waiting on  while (!Serial)  indefinitely")
    print("     → Try pressing the reset button on the board, then re-run this")

ser.close()
print()
print("  Done. Share the output above if you need further help.")
print()