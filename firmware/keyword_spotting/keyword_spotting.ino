/*
  AWI — Keyword Spotting Main Sketch
  ====================================
  Arduino Nano 33 BLE Sense Rev2
  Uses ArduTFLite + Chirale_TensorFlowLite
*/

#include <PDM.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <ArduTFLite.h>

#include "kws_model.h"
#include "feature_scaler.h"
#include "audio_features.h"
#include "command_responder.h"

// ── OLED ──────────────────────────────────────────────────────────────────────
#define SCREEN_W 128
#define SCREEN_H 64
Adafruit_SSD1306 display(SCREEN_W, SCREEN_H, &Wire, -1);

// ── TFLite ────────────────────────────────────────────────────────────────────
constexpr int kArenaSize = 8 * 1024;
byte tensorArena[kArenaSize];

// ── Audio ring buffer ─────────────────────────────────────────────────────────
static const int kAudioBufferSize = 16000;
static int16_t   g_audio_window[kAudioBufferSize];
static volatile int g_write_pos = 0;
static int g_last_write_pos = 0;

// ── Timing ────────────────────────────────────────────────────────────────────
static unsigned long g_last_inference_ms = 0;
static unsigned long g_cooldown_until_ms = 0;
static float         g_features[36];

// ── PDM callback ──────────────────────────────────────────────────────────────
void onPDMdata() {
  static int16_t tmp[256];
  int bytes = PDM.available();
  int got   = PDM.read(tmp, min(bytes, (int)sizeof(tmp)));
  int n     = got / 2;
  for (int i = 0; i < n; i++) {
    g_audio_window[g_write_pos % kAudioBufferSize] = tmp[i];
    g_write_pos++;
  }
}

// ── Setup ─────────────────────────────────────────────────────────────────────
void setup() {
  Serial.begin(115200);

  // OLED
  if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    Serial.println("OLED init failed");
  }
  displayMessage("AWI", "Starting...");

  // PDM
  PDM.onReceive(onPDMdata);
  PDM.setGain(40);
  if (!PDM.begin(1, 16000)) {
    displayMessage("PDM FAIL", "");
    while (1);
  }

  // TFLite — using ArduTFLite API
  if (!modelInit(kws_model_data, tensorArena, kArenaSize)) {
    displayMessage("TFLite FAIL", "");
    Serial.println("TFLite init failed!");
    while (1);
  }

  FsmInit(&display);
  displayMessage("IDLE", "Say a command");
  Serial.println("AWI ready.");
}

// ── Loop ──────────────────────────────────────────────────────────────────────
void loop() {
  delay(10);  // yield to system, prevents USB watchdog reset
  unsigned long now = millis();
  FsmUpdate();

  // Throttle to 500ms inference interval
  if ((now - g_last_inference_ms) < 500) return;
  // Respect cooldown after a trigger
  if (now < g_cooldown_until_ms)         return;
  // Only run if enough new samples have arrived (at least 8000 = 0.5s of fresh audio)
  int current_write = g_write_pos;
  if ((current_write - g_last_write_pos) < 8000) return;
  g_last_write_pos    = current_write;
  g_last_inference_ms = now;

  // Snapshot the ring buffer safely

  // Snapshot the ring buffer safely
  int16_t buf[kAudioBufferSize];
  noInterrupts();
  memcpy(buf, g_audio_window, sizeof(buf));
  interrupts();

  // VAD — skip if silence
  float rms = ComputeRawRms(buf, kAudioBufferSize);
  if (rms < 1500.0f) return;
  Serial.print("RMS: "); Serial.println(rms);

  // Extract features → run inference
  ExtractFeatures(buf, g_features);

  for (int i = 0; i < 36; i++) {
    modelSetInput(g_features[i], i);
  }
  if (!modelRunInference()) {
    Serial.println("Inference error");
    return;
  }

  // Collect output scores
  float scores[6];
  for (int i = 0; i < 6; i++) {
    scores[i] = modelGetOutput(i);
  }

  // Decision + FSM
  if (RespondToCommand(scores, 6)) {
    g_cooldown_until_ms = millis() + 3000;
  }
}