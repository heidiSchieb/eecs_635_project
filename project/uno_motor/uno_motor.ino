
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
const uint8_t RX_PIN = A3;
const uint8_t TX_PIN = 13;

SoftwareSerial esp(RX_PIN, TX_PIN);

// Motor speeds
const uint8_t SPEED = 120;
const uint8_t TURN_SPEED = 110;
const uint32_t MOTOR_TIMEOUT_MS = 1000;

// Motor directions
const uint8_t FWD_A = HIGH;
const uint8_t FWD_B = HIGH;
static uint32_t motorDeadlineMs = 0;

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
}

void handle(char c) {
    switch (c) {

        case 'F':
            drive(true, SPEED, true, SPEED);
            motorDeadlineMs = millis() + MOTOR_TIMEOUT_MS;
            break;

        case 'B':
            drive(false, SPEED, false, SPEED);
            motorDeadlineMs = millis() + MOTOR_TIMEOUT_MS;
            break;

        case 'L':
            drive(true, TURN_SPEED, false, TURN_SPEED);
            motorDeadlineMs = millis() + MOTOR_TIMEOUT_MS;
            break;

        case 'R':
            drive(false, TURN_SPEED, true, TURN_SPEED);
            motorDeadlineMs = millis() + MOTOR_TIMEOUT_MS;
            break;
        case 'A':
            drive(false, 50, true, 50);
            delay(250);
            drive(true, 50, false, 50);
            delay(500);
            drive(false, 50, true, 50);
            delay(250);
            stopMotors();
            break;
        case 'T':
            drive(false, TURN_SPEED, true, TURN_SPEED);
            delay(250);
            drive(true, TURN_SPEED, false, TURN_SPEED);
            delay(500);
            drive(false, TURN_SPEED, true, TURN_SPEED);
            delay(500);
            drive(true, TURN_SPEED, false, TURN_SPEED);
            delay(500);
            drive(false, TURN_SPEED, true, TURN_SPEED);
            delay(500);
            drive(true, TURN_SPEED, false, TURN_SPEED);
            delay(250);
            stopMotors();
            break;
        case 'S':
            stopMotors();
            break;

        default:
            return;
    }

    Serial.print("Command received: ");
    Serial.println(c);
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

    if (motorDeadlineMs != 0 &&
        static_cast<int32_t>(millis() - motorDeadlineMs) >= 0) {
        stopMotors();
    }
}
