#include "audio_features.h"
#include "feature_scaler.h"
#include <math.h>

static const int kNumSamples = 16000;
static const int kNumChunks  = 16;
static const int kChunkSize  = 1000;

float ComputeRawRms(const int16_t* buf, int n) {
  double sum = 0;
  for (int i = 0; i < n; i++) sum += (double)buf[i] * buf[i];
  return (float)sqrt(sum / n);
}

void ExtractFeatures(const int16_t* buf, float* features) {
  // ── Global features — single pass, no large float array needed ──────────
  double gsum = 0;
  for (int i = 0; i < kNumSamples; i++) gsum += buf[i];
  float gmean = (float)(gsum / kNumSamples);

  double grms = 0;
  int    gzcr = 0;
  float  gprev = (float)buf[0] - gmean;
  float  gmax  = (float)buf[0];
  float  gmin  = (float)buf[0];

  for (int i = 0; i < kNumSamples; i++) {
    float v = (float)buf[i] - gmean;
    grms += (double)v * v;
    if (i > 0) {
      if ((v >= 0) != (gprev >= 0)) gzcr++;
      gprev = v;
    }
    if ((float)buf[i] > gmax) gmax = (float)buf[i];
    if ((float)buf[i] < gmin) gmin = (float)buf[i];
  }

  features[0] = (float)sqrt(grms / kNumSamples);   // Global RMS
  features[1] = features[0];                        // Global Std
  features[2] = gmax - gmin;                        // Peak-to-peak
  features[3] = (float)gzcr / (kNumSamples - 1);   // Global ZCR

  // ── Chunk features — process one chunk at a time, no large buffer ────────
  for (int c = 0; c < kNumChunks; c++) {
    const int16_t* chunk = buf + c * kChunkSize;

    // Chunk mean
    double csum = 0;
    for (int i = 0; i < kChunkSize; i++) csum += chunk[i];
    float cmean = (float)(csum / kChunkSize);

    // Chunk RMS + ZCR
    double crms = 0;
    int    czcr = 0;
    float  cprev = (float)chunk[0] - cmean;
    for (int i = 0; i < kChunkSize; i++) {
      float v = (float)chunk[i] - cmean;
      crms += (double)v * v;
      if (i > 0) {
        if ((v >= 0) != (cprev >= 0)) czcr++;
        cprev = v;
      }
    }
    features[4 + c*2]     = (float)sqrt(crms / kChunkSize);
    features[4 + c*2 + 1] = (float)czcr / (kChunkSize - 1);
  }

  // ── StandardScaler ───────────────────────────────────────────────────────
  for (int i = 0; i < 36; i++) {
    features[i] = (features[i] - kScalerMean[i]) / kScalerScale[i];
  }
}