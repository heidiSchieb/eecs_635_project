#include <Arduino.h>
// Elegoo Smart Robot Car V4 (UNO + TB6612 shield) motor controller.
// Receives F/B/L/R/S over SoftwareSerial (from ESP32) or USB serial (testing).
// Each move runs for a fixed time, then stops. Failsafe: always stops itself.
#include <SoftwareSerial.h>

// TB6612 pins on the Elegoo V4 shield (A = right motor, B = left motor)
const uint8_t PWMA = 5, PWMB = 6, AIN1 = 7, BIN1 = 8, STBY = 3;

// ESP32 link: only RX is used. Wire ESP32 D6 (TX) -> this RX pin, plus GND.
// Change if this pin isn't free on your shield (any unused pin works).
const uint8_t RX_PIN = A3, TX_PIN = 11;
SoftwareSerial esp(RX_PIN, TX_PIN);

const uint8_t SPEED = 120;           // 0-255, start low
const uint8_t TURN_SPEED = 110;
const unsigned long DRIVE_MS = 1000; // how long F/B runs per command
const unsigned long TURN_MS = 400;   // how long L/R runs per command

// If a motor spins the wrong way, flip these.
const uint8_t FWD_A = HIGH, FWD_B = HIGH;

unsigned long stopAt = 0;

void drive(bool aFwd, uint8_t aSpd, bool bFwd, uint8_t bSpd) {
  digitalWrite(STBY, HIGH);
  digitalWrite(AIN1, aFwd ? FWD_A : !FWD_A);
  digitalWrite(BIN1, bFwd ? FWD_B : !FWD_B);
  analogWrite(PWMA, aSpd);
  analogWrite(PWMB, bSpd);
}

void stopMotors() {
  analogWrite(PWMA, 0);
  analogWrite(PWMB, 0);
  digitalWrite(STBY, LOW);
  stopAt = 0;
}

void handle(char c) {
  switch (c) {
    case 'F': drive(true,  SPEED,      true,  SPEED);      stopAt = millis() + DRIVE_MS; break;
    case 'B': drive(false, SPEED,      false, SPEED);      stopAt = millis() + DRIVE_MS; break;
    case 'L': drive(true,  TURN_SPEED, false, TURN_SPEED); stopAt = millis() + TURN_MS;  break;
    case 'R': drive(false, TURN_SPEED, true,  TURN_SPEED); stopAt = millis() + TURN_MS;  break;
    case 'S': stopMotors(); break;
    default: return;
  }
  Serial.print("cmd ");
  Serial.println(c);
}

void setup() {
  pinMode(PWMA, OUTPUT); pinMode(PWMB, OUTPUT);
  pinMode(AIN1, OUTPUT); pinMode(BIN1, OUTPUT);
  pinMode(STBY, OUTPUT);
  stopMotors();
  Serial.begin(9600);
  esp.begin(9600);
}

void loop() {
  while (esp.available())    handle((char)esp.read());
  while (Serial.available()) handle((char)Serial.read());
  if (stopAt && (long)(millis() - stopAt) >= 0) stopMotors();  // failsafe timeout
}
