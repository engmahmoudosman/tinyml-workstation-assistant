#pragma once
#include <stdint.h>

float ComputeRawRms(const int16_t* buf, int n);
void  ExtractFeatures(const int16_t* buf, float* features);