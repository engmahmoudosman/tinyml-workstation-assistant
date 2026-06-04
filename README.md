# TinyML Workstation Assistant (AWI)

> Ambient Workstation Intelligence — an always-on, offline keyword spotter
> running entirely on an Arduino Nano 33 BLE Sense Rev2.

---

## What it does

AWI listens for five voice commands and updates a productivity state machine
displayed on a local OLED screen. No cloud, no network, no privacy concerns —
all audio processing and neural network inference happen on the microcontroller.

| Say this | What happens |
|----------|-------------|
| `focus` | Starts a 25-minute Pomodoro timer |
| `meeting` | Enters open-ended meeting mode |
| `done` | Ends the current session, returns to idle |
| `leave` | Exits meeting mode back to idle |
| `status` | Displays the current state |

### FSM States

```
        focus                    meeting
IDLE ──────────► FOCUS      IDLE ──────────► MEETING
                   │                             │
          25min    │ done/timer        done/leave │
          timer    ▼                             ▼
               BREAK ◄──────────────────────── IDLE
                        5min timer
```

---

## Hardware

| Component | Part |
|-----------|------|
| Microcontroller | Arduino Nano 33 BLE Sense Rev2 (nRF52840, Cortex-M4F @ 64 MHz) |
| Microphone | MP34DT06JTR on-board PDM mic (16 kHz mono) |
| Display | SSD1306 128×64 OLED over I2C |
| Flash / SRAM | 1 MB / 256 KB |

---

## How it works

### Pipeline

```
PDM mic (16 kHz)
      │
      ▼
Ring buffer (1s, 16000 samples)
      │
      ▼
VAD — RMS threshold check
      │  (below threshold → skip)
      ▼
Feature extraction (36-dim: RMS + ZCR, global + 16 chunks)
      │
      ▼
StandardScaler normalisation
      │
      ▼
TFLite Dense NN (36 → 24 → 12 → 6)
      │
      ▼
Two-stage confidence gate (score ≥ 0.85, confirmed twice in 2s)
      │
      ▼
FSM transition + OLED update
```

### Model

- **Architecture:** 3-layer fully-connected network, 1,266 parameters
- **Input:** 36-dimensional time-domain feature vector
- **Output:** 6-class softmax (focus / meeting / done / leave / status / silence)
- **Format:** FLOAT32 TFLite, ~7 KB flash
- **Test accuracy:** 91.1% on 90-sample held-out test set

---

## Repository Structure

```
tinyml-workstation-assistant/
├── firmware/
│   ├── pdm_recorder/
│   │   └── pdm_recorder.ino        # Data collection sketch
│   └── keyword_spotting/
│       ├── keyword_spotting.ino    # Main inference loop
│       ├── audio_features.h/.cpp   # Feature extractor (mirrors Python)
│       ├── command_responder.h/.cpp # FSM + OLED display logic
│       ├── kws_model.h             # TFLite model as C array
│       └── feature_scaler.h       # StandardScaler parameters
├── scripts/
│   ├── data_collection/
│   │   └── record_samples_pdm.py   # Automated recording tool
│   └── utils/
│       ├── diagnose_serial.py      # Serial port diagnostics
│       └── verify_recording.py     # Waveform inspection
├── models/
│   └── headers/
│       ├── kws_model.h
│       └── feature_scaler.h
├── notebooks/
│   └── AWI_Training.ipynb          # Colab training notebook
├── docs/
│   └── logs/
│       └── AWI_build_log.md        # Full build log and problem report
├── .gitignore
└── README.md
```

> **Note:** `data/raw/` (600 wav clips, ~70 MB) and model checkpoints are
> excluded from the repository via `.gitignore`. The compiled headers
> (`kws_model.h`, `feature_scaler.h`) are included so the firmware can be
> built directly.

---

## Getting Started

### Requirements

- Arduino Nano 33 BLE Sense Rev2
- Arduino IDE 2 with these libraries:
  - `ArduTFLite` (by Chirale)
  - `Chirale_TensorFlowLite`
  - `Arduino_PDM`
  - `Adafruit SSD1306`
  - `Adafruit GFX Library`
- Python 3 with: `numpy scipy scikit-learn tensorflow pyserial soundfile`

### Flash the firmware

1. Open `firmware/keyword_spotting/keyword_spotting.ino` in Arduino IDE
2. Select board: **Arduino Nano 33 BLE**
3. Upload
4. Open Serial Monitor at **115200 baud**
5. Say `focus` — you should see `Detected: focus` and the OLED switches to FOCUS

### Collect your own data

```bash
# Upload firmware/pdm_recorder/pdm_recorder.ino to the board first
cd ~/AWI
source venv/bin/activate
python scripts/data_collection/record_samples_pdm.py
```

Records 100 clips per class (600 total) automatically — saves when it detects
your voice, skips silence, pauses for a break at 50 clips per class.

### Retrain the model

Open `notebooks/AWI_Training.ipynb` in Google Colab, upload your `data/raw/`
folder, and run all cells. Download the generated `kws_model.h` and
`feature_scaler.h` into `firmware/keyword_spotting/`.

---

## Known Limitations

| Limitation | Impact | Planned fix |
|------------|--------|-------------|
| Time-domain features (RMS + ZCR) | Cannot distinguish frequency content — loud ambient sounds can trigger false detections | Retrain with MFCC features |
| Single-speaker dataset | Reduced robustness to other voices or distances | Record diverse sessions |
| `done` ↔ `leave` confusion | 3/15 test errors | Phonetically more distinct vocabulary |
| No speaker verification | Anyone near the device can trigger commands | Out of scope for prototype |
| FLOAT32 (no quantisation) | Slightly larger model than necessary | INT8 quantisation deferred |

---

## Author

Mahmoud Esameldin Osman