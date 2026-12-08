// ESP32-S3 (XIAO): receives laptop mic audio over UDP, runs an Edge Impulse
// keyword model, and sends motion commands to the UNO over UART.
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <string.h>

#include <Embedded_ML_Clone_inferencing.h>

// ---- Config ----
static const char *AP_SSID = "robocar";
static const char *AP_PASS = "robocar123";
static const uint16_t UDP_PORT = 4210;
static const float CONF_MOVE = 0.70f;
static const float CONF_STOP = 0.60f;
static const uint32_t WAKE_WINDOW_MS = 10000;
static const uint32_t LURCH_MS = 180;
static const uint32_t FORWARD_HEARTBEAT_MS = 200;

// ---- Audio ring buffer ----
#define RING_SIZE 16384
static int16_t ring[RING_SIZE];
static size_t head = 0, tail = 0;
static inline size_t ringCount() { return (head + RING_SIZE - tail) % RING_SIZE; }
static inline void ringPush(int16_t s) {
  ring[head] = s;
  head = (head + 1) % RING_SIZE;
  if (head == tail) tail = (tail + 1) % RING_SIZE;  // drop oldest on overflow
}

static int16_t slice[EI_CLASSIFIER_SLICE_SIZE];
static int getData(size_t offset, size_t length, float *out) {
  ei::numpy::int16_to_float(&slice[offset], out, length);
  return 0;
}

static WiFiUDP udp;

enum class TimedAction {
  None,
  AhoyLurch,
  Forward
};

static TimedAction timedAction = TimedAction::None;
static uint32_t actionDeadlineMs = 0;
static bool wakeArmed = false;
static uint32_t wakeDeadlineMs = 0;
static const char *latchedLabel = nullptr;

static bool deadlineReached(uint32_t deadline) {
  return static_cast<int32_t>(millis() - deadline) >= 0;
}

static void sendCommand(char command) {
  Serial1.write(command);
}

static void startLurch() {
  timedAction = TimedAction::AhoyLurch;
  sendCommand('F');
  actionDeadlineMs = millis() + LURCH_MS;
}

static void updateMotion() {
  if (timedAction == TimedAction::None || !deadlineReached(actionDeadlineMs))
    return;

  if (timedAction == TimedAction::Forward) {
    sendCommand('F');
    actionDeadlineMs = millis() + FORWARD_HEARTBEAT_MS;
    return;
  }

  sendCommand('S');
  timedAction = TimedAction::None;
}

static void updateWakeWindow() {
  if (wakeArmed && deadlineReached(wakeDeadlineMs)) {
    wakeArmed = false;
    timedAction = TimedAction::None;
    sendCommand('S');
    Serial.println("Wake window expired; stopped and disarmed");
  }
}

static void handlePrediction(const char *label, float confidence) {
  const bool neutral = strcmp(label, "unknown") == 0 ||
                      strcmp(label, "unkown") == 0 ||
                      strcmp(label, "noise") == 0;
  if (neutral) {
    latchedLabel = nullptr;
    return;
  }
  Serial.printf("Prediction: %s (%.2f)\n", label, confidence);

  const bool isStop = strcmp(label, "anchors") == 0;
  if (confidence < (isStop ? CONF_STOP : CONF_MOVE)) {
    latchedLabel = nullptr;
    return;
  }
  if (latchedLabel != nullptr && strcmp(latchedLabel, label) == 0)
    return;
  latchedLabel = label;

  if (strcmp(label, "ahoy") == 0) {
    wakeArmed = true;
    wakeDeadlineMs = millis() + WAKE_WINDOW_MS;
    startLurch();
    Serial.println("Ahoy: forward lurch; commands armed for 10 seconds");
  } else if (isStop) {
    timedAction = TimedAction::None;
    wakeArmed = false;
    sendCommand('S');
    Serial.println("Anchors: stopped and disarmed");
  } else if (!wakeArmed) {
    Serial.printf("%s ignored; say ahoy to arm commands\n", label);
  } else if (strcmp(label, "starboard") == 0) {
    timedAction = TimedAction::None;
    wakeDeadlineMs = millis() + WAKE_WINDOW_MS;
    sendCommand('R');
    Serial.println("Starboard: turning right");
  } else if (strcmp(label, "port") == 0) {
    timedAction = TimedAction::None;
    wakeDeadlineMs = millis() + WAKE_WINDOW_MS;
    sendCommand('L');
    Serial.println("Port: turning left");
  } else if (strcmp(label, "hoist") == 0) {
    timedAction = TimedAction::Forward;
    sendCommand('F');
    actionDeadlineMs = millis() + FORWARD_HEARTBEAT_MS;
    wakeDeadlineMs = millis() + WAKE_WINDOW_MS;
    Serial.println("Hoist: moving forward");
  } else if (strcmp(label, "shiver") == 0) {
    timedAction = TimedAction::None;
    wakeDeadlineMs = millis() + WAKE_WINDOW_MS;
    sendCommand('T');
    Serial.println("Shiver: shaking");
  }
}

void setup() {
  Serial.begin(115200);
  Serial.setTxTimeoutMs(0);
  delay(1000);
  // XIAO: D6 = TX, D7 = RX. Only TX is wired (one-way link to the UNO).
  Serial1.begin(9600, SERIAL_8N1, D7, D6);

  if (!WiFi.mode(WIFI_AP)) {
    Serial.println("ERROR: failed to set Wi-Fi AP mode");
    while (true) delay(1000);
  }
  if (!WiFi.softAP(AP_SSID, AP_PASS)) {
    Serial.println("ERROR: failed to start Wi-Fi AP");
    while (true) delay(1000);
  }
  WiFi.setSleep(false);
  udp.begin(UDP_PORT);
  Serial.printf("AP up: %s  IP %s  UDP %u  channel 1\n", AP_SSID,
                WiFi.softAPIP().toString().c_str(), UDP_PORT);

  run_classifier_init();
  Serial.printf("Model ready. slice=%d samples, slices/window=%d\n",
                EI_CLASSIFIER_SLICE_SIZE, EI_CLASSIFIER_SLICES_PER_MODEL_WINDOW);
}

void loop() {
  updateMotion();
  updateWakeWindow();

  // 1) Drain UDP packets into the ring buffer
  static uint8_t pkt[1500];
  while (udp.parsePacket() > 0) {
    int n = udp.read(pkt, sizeof(pkt));
    for (int i = 0; i + 1 < n; i += 2) {
      int16_t s;
      memcpy(&s, &pkt[i], 2);
      ringPush(s);
    }
  }
  if (ringCount() > 2 * EI_CLASSIFIER_SLICE_SIZE)
    tail = (head + RING_SIZE - EI_CLASSIFIER_SLICE_SIZE) % RING_SIZE;

  // 2) Run the classifier whenever a full slice is available
  while (ringCount() >= EI_CLASSIFIER_SLICE_SIZE) {
    updateMotion();
    updateWakeWindow();
    for (size_t i = 0; i < EI_CLASSIFIER_SLICE_SIZE; i++) {
      slice[i] = ring[tail];
      tail = (tail + 1) % RING_SIZE;
    }
    signal_t signal;
    signal.total_length = EI_CLASSIFIER_SLICE_SIZE;
    signal.get_data = &getData;

    ei_impulse_result_t result = {0};
    EI_IMPULSE_ERROR error = run_classifier_continuous(&signal, &result, false);
    if (error != EI_IMPULSE_OK) {
      Serial.printf("Classifier error: %d\n", error);
      continue;
    }

    size_t best = 0;
    for (size_t i = 1; i < EI_CLASSIFIER_LABEL_COUNT; i++)
      if (result.classification[i].value > result.classification[best].value) best = i;

    const char *label = result.classification[best].label;
    float conf = result.classification[best].value;
    handlePrediction(label, conf);
  }
}
