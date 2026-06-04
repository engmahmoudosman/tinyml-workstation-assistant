#include "command_responder.h"
#include <Arduino.h>

static const char* kLabels[]    = {"focus","meeting","done","leave","status","silence"};
static const char* kFsmLabels[] = {"IDLE","FOCUS","MEETING","BREAK"};

static const float        kConfidenceThresh = 0.85f;
static const unsigned long kDebounceMs      = 3000;

static FsmState       g_state        = FSM_IDLE;
static unsigned long  g_last_trigger = 0;
static unsigned long  g_timer_end    = 0;
static Adafruit_SSD1306* g_display   = nullptr;

// ── Display ───────────────────────────────────────────────────────────────────

void displayMessage(const char* line1, const char* line2) {
  if (!g_display) return;
  g_display->clearDisplay();
  g_display->setTextColor(SSD1306_WHITE);
  g_display->setTextSize(2);
  g_display->setCursor(0, 0);
  g_display->println(line1);
  g_display->setTextSize(1);
  g_display->setCursor(0, 48);
  g_display->println(line2);
  g_display->display();
}

static void refreshDisplay() {
  if (!g_display) return;
  g_display->clearDisplay();
  g_display->setTextColor(SSD1306_WHITE);

  switch (g_state) {

    case FSM_IDLE:
      g_display->setTextSize(2);
      g_display->setCursor(0, 0);
      g_display->println("IDLE");
      g_display->setTextSize(1);
      g_display->setCursor(0, 48);
      g_display->println("Say a command");
      break;

    case FSM_FOCUS: {
      long rem = max(0L, (long)(g_timer_end - millis()) / 1000);
      long mins = rem / 60;
      long secs = rem % 60;
      g_display->setTextSize(2);
      g_display->setCursor(0, 0);
      g_display->println("FOCUS");
      g_display->setTextSize(1);
      g_display->setCursor(0, 20);
      g_display->println("Pomodoro timer:");
      g_display->setTextSize(2);
      g_display->setCursor(0, 32);
      // Print MM:SS
      if (mins < 10) g_display->print("0");
      g_display->print(mins);
      g_display->print(":");
      if (secs < 10) g_display->print("0");
      g_display->print(secs);
      break;
    }

    case FSM_MEETING:
      g_display->setTextSize(2);
      g_display->setCursor(0, 0);
      g_display->println("MEETING");
      g_display->setTextSize(1);
      g_display->setCursor(0, 48);
      g_display->println("In progress...");
      break;

    case FSM_BREAK: {
      long rem  = max(0L, (long)(g_timer_end - millis()) / 1000);
      long mins = rem / 60;
      long secs = rem % 60;
      g_display->setTextSize(2);
      g_display->setCursor(0, 0);
      g_display->println("BREAK");
      g_display->setTextSize(1);
      g_display->setCursor(0, 20);
      g_display->println("Back in:");
      g_display->setTextSize(2);
      g_display->setCursor(0, 32);
      if (mins < 10) g_display->print("0");
      g_display->print(mins);
      g_display->print(":");
      if (secs < 10) g_display->print("0");
      g_display->print(secs);
      break;
    }
  }

  g_display->display();
}

// ── FSM ───────────────────────────────────────────────────────────────────────

void FsmInit(Adafruit_SSD1306* disp) {
  g_display = disp;
  g_state   = FSM_IDLE;
  refreshDisplay();
}

void FsmUpdate() {
  // Refresh timer display every second when counting down
  static unsigned long lastRefresh = 0;
  if ((g_state == FSM_FOCUS || g_state == FSM_BREAK) &&
      (millis() - lastRefresh > 1000)) {
    lastRefresh = millis();
    refreshDisplay();
  }

  // Timer expiry
  if (g_timer_end > 0 && millis() >= g_timer_end) {
    if (g_state == FSM_FOCUS) {
      g_state     = FSM_BREAK;
      g_timer_end = millis() + 5UL * 60 * 1000;
      Serial.println("FSM: FOCUS->BREAK (timer)");
      refreshDisplay();
    } else if (g_state == FSM_BREAK) {
      g_state     = FSM_IDLE;
      g_timer_end = 0;
      Serial.println("FSM: BREAK->IDLE (timer)");
      refreshDisplay();
    }
  }
}

static void handleKeyword(int kw) {
  FsmState prev = g_state;

  switch (kw) {
    case 0: // focus → start 25 min Pomodoro from IDLE or BREAK
      if (g_state == FSM_IDLE || g_state == FSM_BREAK) {
        g_state     = FSM_FOCUS;
        g_timer_end = millis() + 25UL * 60 * 1000;
      }
      break;

    case 1: // meeting → enter meeting from IDLE
      if (g_state == FSM_IDLE) {
        g_state     = FSM_MEETING;
        g_timer_end = 0;
      }
      break;

    case 2: // done → always go to IDLE
      g_state     = FSM_IDLE;
      g_timer_end = 0;
      // Show brief LEAVING-style message then refresh
      displayMessage("DONE", "Going idle...");
      delay(1000);
      break;

    case 3: // leave → go to IDLE, show LEAVING briefly
      displayMessage("LEAVING", "");
      delay(1200);
      g_state     = FSM_IDLE;
      g_timer_end = 0;
      break;

    case 4: // status → flash current state on display, no FSM change
      switch (g_state) {
        case FSM_IDLE:    displayMessage("STATUS", "Idle"); break;
        case FSM_FOCUS:   displayMessage("STATUS", "Focusing"); break;
        case FSM_MEETING: displayMessage("STATUS", "In meeting"); break;
        case FSM_BREAK:   displayMessage("STATUS", "On break"); break;
      }
      delay(1500);
      break;

    case 5: // silence
      break;
  }

  if (g_state != prev) {
    Serial.print("FSM: "); Serial.print(kFsmLabels[prev]);
    Serial.print(" -> ");  Serial.print(kFsmLabels[g_state]);
    Serial.print(" (kw="); Serial.print(kLabels[kw]); Serial.println(")");
  } else {
    Serial.print("KW: "); Serial.print(kLabels[kw]);
    Serial.println(" — no transition");
  }

  refreshDisplay();
}

// ── Decision ──────────────────────────────────────────────────────────────────

bool RespondToCommand(const float* scores, int num_classes) {
  if ((millis() - g_last_trigger) < kDebounceMs) return false;

  int best = 0;
  for (int i = 1; i < num_classes; i++) {
    if (scores[i] > scores[best]) best = i;
  }

  if (scores[best] < kConfidenceThresh) return false;
  if (best == 5) return false;  // silence — never trigger

  Serial.print("Detected: "); Serial.print(kLabels[best]);
  Serial.print(" ("); Serial.print(scores[best]); Serial.println(")");

  g_last_trigger = millis();
  handleKeyword(best);
  return true;
}