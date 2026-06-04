#pragma once
#include <Adafruit_SSD1306.h>

enum FsmState { FSM_IDLE, FSM_FOCUS, FSM_MEETING, FSM_BREAK };

void FsmInit(Adafruit_SSD1306* disp);
void FsmUpdate();
bool RespondToCommand(const float* scores, int num_classes);
void displayMessage(const char* line1, const char* line2 = "");