/*
 * PDM Audio Recorder — Dataset Collection Sketch
 * Arduino Nano 33 BLE Sense Rev2  (MP34DT06JTR microphone)
 *
 * Protocol (115200 baud):
 *   Idle:     Arduino sends "READY\n" every 2 s
 *   PC → 'r': Arduino replies "RECORDING\n", captures 1 s, then sends:
 *               "BEGIN_SAMPLE:16000:16000\n"
 *               <32000 raw bytes — int16 PCM little-endian>
 *               "END_SAMPLE\n"
 *               "READY\n"
 *
 * Use with: python scripts/record_samples_pdm.py --port COM4 --class focus --count 50
 */

#include <PDM.h>

const int SAMPLE_RATE  = 16000;
const int SAMPLE_COUNT = 16000;   // 1 second

short   pdmBuffer[512];
int16_t recording[SAMPLE_COUNT];

volatile int  recordIndex = 0;
volatile bool isRecording = false;
bool          sampleReady = false;
unsigned long lastReadyMs = 0;

void onPDMdata() {
    int bytes = PDM.available();
    if (bytes <= 0) return;
    PDM.read(pdmBuffer, bytes);
    if (!isRecording) return;
    int n = bytes / 2;
    for (int i = 0; i < n && recordIndex < SAMPLE_COUNT; i++) {
        recording[recordIndex++] = pdmBuffer[i];
    }
    if (recordIndex >= SAMPLE_COUNT) {
        isRecording = false;
        sampleReady = true;
    }
}

void setup() {
    Serial.begin(115200);
    delay(1500);   // let USB CDC enumerate; do NOT use while(!Serial)

    PDM.onReceive(onPDMdata);
    PDM.setGain(40);
    if (!PDM.begin(1, SAMPLE_RATE)) {
        while (true) {
            Serial.println("ERROR_PDM_BEGIN_FAILED");
            delay(1000);
        }
    }
    Serial.println("READY");
    lastReadyMs = millis();
}

void loop() {
    // Periodic heartbeat so Python can detect the board is alive
    if (!isRecording && !sampleReady && (millis() - lastReadyMs) > 2000) {
        Serial.println("READY");
        lastReadyMs = millis();
    }

    // Command handling
    if (Serial.available()) {
        char cmd = Serial.read();
        while (Serial.available()) Serial.read();  // flush extras

        if (cmd == 'r' && !isRecording && !sampleReady) {
            recordIndex = 0;
            sampleReady = false;
            isRecording = true;
            Serial.println("RECORDING");
        }
    }

    // Send completed recording
    if (sampleReady) {
        sampleReady = false;

        // Header line
        Serial.print("BEGIN_SAMPLE:");
        Serial.print(SAMPLE_COUNT);
        Serial.print(":");
        Serial.println(SAMPLE_RATE);

        // Raw binary PCM (int16, little-endian)
        Serial.write((uint8_t*)recording, SAMPLE_COUNT * 2);
        Serial.flush();

        Serial.println("END_SAMPLE");
        Serial.println("READY");
        lastReadyMs = millis();
    }
}