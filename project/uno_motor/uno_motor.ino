
#include <Arduino.h>
#include <SoftwareSerial.h>

// TB6612 pins on Elegoo V4 shield
// A = right motor, B = left motor
const uint8_t PWMA = 5;
const uint8_t PWMB = 6;
const uint8_t AIN1 = 7;
const uint8_t BIN1 = 8;
const uint8_t STBY = 3;

// ESP32 serial connection
const uint8_t RX_PIN = 12;
const uint8_t TX_PIN = 13;

SoftwareSerial esp(RX_PIN, TX_PIN);

// Motor speeds
const uint8_t SPEED = 120;
const uint8_t TURN_SPEED = 110;
const uint32_t MOTOR_TIMEOUT_MS = 1000;
const uint32_t FORWARD_TIMEOUT_MS = 500;

// Motor directions
const uint8_t FWD_A = HIGH;
const uint8_t FWD_B = HIGH;
static uint32_t motorDeadlineMs = 0;
static char lastCommand = 0;
static const bool SHIVER_A_FWD[] = {false, true, false, true, false, true};
static const bool SHIVER_B_FWD[] = {true, false, true, false, true, false};
static const uint16_t SHIVER_STEP_MS[] = {250, 500, 500, 500, 500, 250};
static uint8_t shiverStep = 0;
static uint32_t actionDeadlineMs = 0;
static bool shiverActive = false;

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
    motorDeadlineMs = 0;
    actionDeadlineMs = 0;
    shiverActive = false;
    lastCommand = 0;
}

void startShiver() {
    shiverActive = true;
    shiverStep = 0;
    motorDeadlineMs = 0;
    drive(SHIVER_A_FWD[shiverStep], TURN_SPEED,
          SHIVER_B_FWD[shiverStep], TURN_SPEED);
    actionDeadlineMs = millis() + SHIVER_STEP_MS[shiverStep];
}

void updateMotion() {
    if (shiverActive) {
        if (static_cast<int32_t>(millis() - actionDeadlineMs) < 0) {
            return;
        }

        shiverStep++;
        if (shiverStep >= sizeof(SHIVER_STEP_MS) / sizeof(SHIVER_STEP_MS[0])) {
            stopMotors();
            return;
        }

        drive(SHIVER_A_FWD[shiverStep], TURN_SPEED,
              SHIVER_B_FWD[shiverStep], TURN_SPEED);
        actionDeadlineMs = millis() + SHIVER_STEP_MS[shiverStep];
        return;
    }

    if (motorDeadlineMs != 0 &&
        static_cast<int32_t>(millis() - motorDeadlineMs) >= 0) {
        stopMotors();
    }
}

void handle(char c) {
    switch (c) {

        case 'F':
            shiverActive = false;
            drive(true, SPEED, true, SPEED);
            motorDeadlineMs = millis() + FORWARD_TIMEOUT_MS;
            break;

        case 'B':
            shiverActive = false;
            drive(false, SPEED, false, SPEED);
            motorDeadlineMs = millis() + MOTOR_TIMEOUT_MS;
            break;

        case 'L':
            shiverActive = false;
            drive(true, TURN_SPEED, false, TURN_SPEED);
            motorDeadlineMs = millis() + MOTOR_TIMEOUT_MS;
            break;

        case 'R':
            shiverActive = false;
            drive(false, TURN_SPEED, true, TURN_SPEED);
            motorDeadlineMs = millis() + MOTOR_TIMEOUT_MS;
            break;
        case 'A':
            stopMotors();
            break;
        case 'T':
            startShiver();
            break;
        case 'S':
            stopMotors();
            break;

        default:
            return;
    }

    if (c != lastCommand) {
        Serial.print("Command received: ");
        Serial.println(c);
    }
    lastCommand = c;
}

void setup() {
    pinMode(PWMA, OUTPUT);
    pinMode(PWMB, OUTPUT);
    pinMode(AIN1, OUTPUT);
    pinMode(BIN1, OUTPUT);
    pinMode(STBY, OUTPUT);

    stopMotors();

    Serial.begin(9600);
    esp.begin(9600);

    Serial.println("Motor controller ready");
}

void loop() {
    // Receive commands from ESP32
    while (esp.available()) {
        char c = esp.read();
        handle(c);
    }

    // Allow USB Serial Monitor testing
    while (Serial.available()) {
        char c = Serial.read();
        handle(c);
    }

    updateMotion();
}
