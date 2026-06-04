# AWI — Ambient Workstation Intelligence
## Project Build Log & Progress Report

**Course:** Artificial Intelligence of Things
**Student:** Mahmoud Esamleldin Osman (io25m032)
**Board:** Arduino Nano 33 BLE Sense Rev2
**Development Machine:** Ubuntu (fresh install)
**Date Started:** May 2026

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Environment Setup](#2-environment-setup)
3. [Project Structure](#3-project-structure)
4. [Hardware](#4-hardware)
5. [Data Collection](#5-data-collection)
6. [Model Training](#6-model-training)
7. [Embedded Deployment](#7-embedded-deployment)
8. [Problems Encountered & Solutions](#8-problems-encountered--solutions)
9. [Current Status](#9-current-status)
10. [Remaining Work](#10-remaining-work)

---

## 1. Project Overview

Ambient Workstation Intelligence (AWI) is a TinyML keyword-spotting system that runs entirely on an Arduino Nano 33 BLE Sense Rev2. The user speaks one of five voice commands and the device updates a productivity finite state machine (FSM), reflecting the current working context on a local OLED display. No cloud connectivity is used — all audio processing and inference happens on-device.

### Voice Commands

| Keyword | FSM Role |
|---------|----------|
| `focus` | Start a 25-minute Pomodoro session |
| `meeting` | Enter open-ended meeting mode |
| `done` | End session, return to idle |
| `leave` | Exit meeting mode to idle |
| `status` | Query current state (no FSM transition) |
| `silence` | Background/no-speech class |

### FSM States

| State | Description |
|-------|-------------|
| `IDLE` | Waiting for a command |
| `FOCUS` | 25-minute Pomodoro timer running |
| `MEETING` | Open-ended meeting in progress |
| `BREAK` | 5-minute break timer running |

---

## 2. Environment Setup

### Ubuntu System Packages

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3 python3-pip python3-venv git curl wget \
    build-essential unzip screen
```

### VS Code

Installed via Microsoft apt repository. Extensions installed:
- Arduino (Microsoft)
- C/C++ (Microsoft)
- Python (Microsoft)

### Arduino IDE 2

Downloaded AppImage from arduino.cc, made executable and launched directly.

**Board package installed:** Arduino Mbed OS Nano Boards

**Serial port access:**
```bash
sudo usermod -a -G dialout $USER
```

### Arduino Libraries Installed

| Library | Purpose |
|---------|---------|
| ArduTFLite (by Chirale) | TFLite Micro runtime wrapper |
| Chirale_TensorFlowLite | TFLite Micro backend (required by ArduTFLite) |
| Arduino_PDM | PDM microphone driver |
| Adafruit SSD1306 | OLED display |
| Adafruit GFX Library | OLED dependency |

> **Note:** `ArduTFLite` is a wrapper around `Chirale_TensorFlowLite`, which is an updated port of the official TFLite Micro library. The older `Arduino_TensorFlowLite` library from 2019 is deprecated and was avoided.

### Python Virtual Environment

```bash
mkdir ~/AWI && cd ~/AWI
python3 -m venv venv
source venv/bin/activate
pip install numpy scipy scikit-learn tensorflow pyserial sounddevice soundfile
```

---

## 3. Project Structure

```
AWI/
├── firmware/
│   ├── pdm_recorder/
│   │   └── pdm_recorder.ino        # Audio capture sketch
│   └── keyword_spotting/
│       ├── keyword_spotting.ino    # Main inference loop
│       ├── audio_features.h/.cpp   # 36-dim feature extractor
│       ├── command_responder.h/.cpp # FSM + display logic
│       ├── kws_model.h             # TFLite model (generated)
│       └── feature_scaler.h       # StandardScaler params (generated)
├── scripts/
│   ├── data_collection/
│   │   └── record_samples_pdm.py   # Auto-recording tool
│   └── utils/
│       ├── diagnose_serial.py      # Serial port diagnostics
│       └── verify_recording.py     # Waveform inspection
├── data/
│   ├── raw/                        # 600 .wav clips (100 per class)
│   │   ├── focus/
│   │   ├── meeting/
│   │   ├── done/
│   │   ├── leave/
│   │   ├── status/
│   │   └── silence/
│   ├── processed/                  # Feature arrays (.npy)
│   └── augmented/                  # Augmented feature arrays
├── models/
│   ├── checkpoints/                # Keras model saves
│   ├── tflite/
│   │   └── kws_model.tflite
│   └── headers/
│       ├── kws_model.h
│       └── feature_scaler.h
├── notebooks/
│   └── AWI_Training.ipynb
└── docs/
    ├── AWI_build_log.md            # This file
    └── results/
        └── confusion_matrix.png
```

---

## 4. Hardware

| Component | Part | Specification |
|-----------|------|---------------|
| Microcontroller | Arduino Nano 33 BLE Sense Rev2 | nRF52840, Cortex-M4F @ 64 MHz |
| Flash / SRAM | nRF52840 on-chip | 1 MB Flash, 256 KB SRAM |
| Microphone | MP34DT06JTR (on-board PDM) | 16 kHz mono |
| Display | SSD1306 OLED (I2C) | 128×64, 0.96 inch, address 0x3C |

The Cortex-M4F includes a hardware FPU which enables efficient FLOAT32 inference without quantisation.

---

## 5. Data Collection

### Recording Protocol

Audio was recorded directly from the Arduino's PDM microphone using a custom firmware sketch (`pdm_recorder.ino`) to ensure training data matches inference conditions exactly — including PDM decimation filter artefacts and the on-board amplifier response.

**Serial protocol between Arduino and PC:**

```
PC  →  Arduino : single byte 'r'
Arduino → PC   :
    "RECORDING\n"
    "BEGIN_SAMPLE:16000:16000\n"
    <32000 bytes raw int16 PCM, little-endian>
    "END_SAMPLE\n"
    "READY\n"
```

The sketch also sends a `READY` heartbeat every 2 seconds so the Python script can reliably detect board availability regardless of connection timing.

### Recording Script

`scripts/data_collection/record_samples_pdm.py` — automated recording tool with:
- Auto-detection of Arduino serial port
- RMS-based voice activity detection (auto-saves if RMS ≥ 500)
- 2-second gap between recordings
- 3-second countdown before each class starts
- Automatic break prompt after 50 clips per class
- Resume support (counts existing `.wav` files and continues)

### Dataset

| Attribute | Value |
|-----------|-------|
| Total clips | 600 |
| Classes | 6 (balanced) |
| Clips per class | 100 |
| Sample rate | 16,000 Hz |
| Duration per clip | 1 second |
| Bit depth | 16-bit PCM (int16) |
| Speaker | Single speaker |
| Environment | Standard office/lab |

---

## 6. Model Training

Training was performed in Google Colab (`notebooks/AWI_Training.ipynb`).

### Feature Extraction

Each 1-second audio clip is converted to a 36-dimensional time-domain feature vector:

| Index | Feature | Scope |
|-------|---------|-------|
| 0 | Global RMS | Full 1s window (DC-removed) |
| 1 | Global Std | Full 1s window |
| 2 | Global Peak-to-peak | Full 1s window (raw int16) |
| 3 | Global ZCR | Full 1s window (DC-removed) |
| 4–35 | Chunk RMS + ZCR | 16 × 62.5ms non-overlapping chunks |

The feature extractor is implemented identically in Python (for training) and C++ (for inference) to ensure numerical consistency.

### Data Pipeline

- **Train/test split:** 85% / 15% stratified (510 train, 90 test)
- **Augmentation:** 5× Gaussian noise in feature space (σ = 5% of per-feature std) → 2550 augmented training samples
- **Normalisation:** `StandardScaler` fitted on augmented training set only; parameters serialised to `feature_scaler.h`

### Model Architecture

Three-layer fully-connected network — 1,266 parameters total:

```
Input(36) → Dense(24, ReLU) → Dense(12, ReLU) → Dense(6, Softmax)
```

### Training Configuration

| Hyperparameter | Value |
|----------------|-------|
| Optimizer | Adam, lr = 1e-3 |
| Loss | Sparse categorical cross-entropy |
| Batch size | 32 |
| Max epochs | 150 |
| Early stopping | val_accuracy, patience = 15 |
| Random seed | 42 |

### Results

**Test accuracy: 91.1%** (90-sample held-out test set)

| Class | Precision | Recall | F1 |
|-------|-----------|--------|----|
| focus | 0.92 | 0.80 | 0.86 |
| meeting | 0.82 | 0.93 | 0.88 |
| done | 1.00 | 0.80 | 0.89 |
| leave | 0.83 | 1.00 | 0.91 |
| status | 0.93 | 0.93 | 0.93 |
| silence | 1.00 | 1.00 | 1.00 |
| **macro avg** | **0.92** | **0.91** | **0.91** |

**Notable confusions:**
- `focus → meeting` (2 samples): both words have similar global energy profile
- `done → leave` (3 samples): single-syllable words with similar ZCR behaviour
- `meeting → focus` (1 sample): minor

### TFLite Conversion

| Property | Value |
|----------|-------|
| Precision | FLOAT32 (no quantisation) |
| Model size | ~7 KB |
| Input shape | (1, 36) |
| Output shape | (1, 6) |
| Ops required | FullyConnected, Relu, Softmax |

---

## 7. Embedded Deployment

### Inference Pipeline (500ms cycle)

1. PDM interrupt fills a 16,000-sample ring buffer continuously
2. Every 500ms: compute raw RMS over the buffer
3. If RMS < 1500 → classify as silence, skip inference
4. Extract 36-dimensional feature vector
5. Apply StandardScaler normalisation
6. Run TFLite inference → 6 softmax scores
7. If top score ≥ 0.85 and same word confirmed twice within 2s → trigger FSM

### Memory Footprint

| Region | Size | % Used |
|--------|------|--------|
| Flash (firmware + model) | 366,800 bytes | 37% |
| SRAM (global variables) | ~180 KB | ~70% |

> **Note:** SRAM was initially at 84% due to two `static float[16000]` arrays in the feature extractor (128KB total). Fixed by rewriting feature extraction to operate directly on the `int16_t` ring buffer with no intermediate float copies.

### Double-Trigger Protection

A two-stage confirmation gate prevents false triggers:
- Inner debounce: 3 seconds after any confirmed trigger
- Outer confirmation: same word must be detected twice within 2 seconds before the FSM acts

---

## 8. Problems Encountered & Solutions

### P1 — Serial Protocol Mismatch

**Problem:** Initial recording script (`START`/`END__` binary markers) did not match the Arduino sketch protocol (`BEGIN_SAMPLE`/`END_SAMPLE` text lines). Python received no START marker and timed out on every attempt.

**Solution:** Rewrote both the Arduino sketch and Python script to use a consistent text-line protocol with a `READY` heartbeat.

---

### P2 — READY Heartbeat Timing Race

**Problem:** Python opened the serial port and immediately started listening, but the Arduino had already sent its boot-time `READY` before Python was ready. The script reported "No READY received" and fell through to a warning.

**Solution:** Added `time.sleep(2.5)` after port open to let the boot `READY` pass, then cleared the buffer and waited up to 8 seconds for the next heartbeat (sent every 2 seconds by the sketch).

---

### P3 — SyntaxError: global declaration

**Problem:** `global RMS_SPEECH_MIN` inside `main()` caused a `SyntaxError` because the variable was referenced before the global declaration in the same function scope.

**Solution:** Removed the global reassignment and passed the threshold as a parameter to `record_class_auto()` instead.

---

### P4 — ArduTFLite API mismatch

**Problem:** Firmware used `modelRun()` and `modelInvoke()` which do not exist in ArduTFLite. Also used `modelSetInput(array, size)` but the actual API takes one value at a time.

**Correct ArduTFLite API:**
```cpp
for (int i = 0; i < 36; i++) modelSetInput(g_features[i], i);
modelRunInference();
float score = modelGetOutput(i);
```

---

### P5 — `printf` not available on nRF52840 UART/Display

**Problem:** `Serial.printf()` and `display->printf()` caused compile errors — neither `arduino::UART` nor `Adafruit_SSD1306` implement `printf` on this board.

**Solution:** Replaced all `printf` calls with chained `Serial.print()` / `display->print()` calls.

---

### P6 — High SRAM usage (84%) causing instability

**Problem:** Feature extractor declared two `static float[16000]` arrays inside the function body, consuming 128KB of SRAM as globals. Board showed instability and USB disconnection under load.

**Solution:** Rewrote `ExtractFeatures()` to compute all features in a single pass directly from the `int16_t` ring buffer, eliminating both large float arrays entirely.

---

### P7 — Continuous USB disconnection after upload

**Problem:** After flashing the inference firmware, the board repeatedly connected and disconnected. Serial Monitor was unusable.

**Solution:** Added `delay(10)` at the top of `loop()` to yield to the system and prevent USB watchdog resets. Also identified the SRAM issue (P6) as a contributing factor.

---

### P8 — False detections in inference

**Problem:** The deployed model produces frequent false detections — words are triggered by ambient noise, partial utterances, or misclassified as the wrong keyword. The 500ms sliding window catches word fragments and background sounds above the VAD threshold.

**Root causes identified:**
1. Simple time-domain features (RMS + ZCR) cannot distinguish frequency content — a loud sound and a spoken word look similar
2. Single-speaker dataset with limited session diversity
3. Sliding window may capture noise mixed with word tails
4. No "rejection" class for out-of-vocabulary sounds

**Mitigations applied so far:**
- Raised VAD threshold from 400 → 1500 RMS
- Raised confidence threshold from 0.55 → 0.85
- Added two-stage confirmation gate (same word twice in 2s)

**Planned fix:** Retrain with MFCC features instead of time-domain features. MFCCs capture frequency shape of words and are significantly more robust to ambient noise — this is the standard feature set for production keyword spotting systems.

---

## 9. Current Status

| Component | Status |
|-----------|--------|
| Hardware setup | ✓ Complete |
| PDM recording firmware | ✓ Complete |
| Dataset (600 clips) | ✓ Complete |
| Feature extraction (Python) | ✓ Complete |
| Model training | ✓ Complete — 91.1% test accuracy |
| TFLite conversion | ✓ Complete — ~7KB FLOAT32 |
| Inference firmware | ✓ Compiles and runs |
| FSM logic | ✓ Correct state transitions |
| OLED display | ✓ Shows state + countdown timer |
| On-device accuracy | ⚠ Acceptable but false detections present |
| Feature pipeline (MFCC) | ✗ Not yet implemented |

---

## 10. Remaining Work

### Short term
- [ ] Implement two-stage confirmation gate to reduce false triggers (firmware only, no retraining)
- [ ] Validate on-device accuracy with a structured test: say each word 10 times, record correct/incorrect

### Medium term
- [ ] Retrain with MFCC features (13 coefficients × 32 frames = 416-dimensional input)
- [ ] Rewrite `audio_features.cpp` MFCC extractor in C++ to match Python training
- [ ] Record additional sessions with voice/distance variation to improve generalisation

### Long term
- [ ] Apply INT8 quantisation to reduce model footprint
- [ ] Consider replacing `status` with a phonetically more distinct word
- [ ] Add speaker verification or wake-word gate for single-user robustness