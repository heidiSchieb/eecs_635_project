# Handoff: Voice-Controlled Elegoo Car (XIAO ESP32-S3)

This document summarizes the project goals, decisions, current state, and next steps so an agent (or teammate) can take over. Read the "Status" and "Unverified assumptions" sections before changing anything.

## 1. Project summary

A 3-person student hardware project: a tiny ML keyword-spotting model turns spoken commands into movement on an **ELEGOO Smart Robot Car Kit V4** chassis. Team goal: **minimize total effort** while meeting requirements.

**Hard requirement:** the ML model must run **on the ESP32-S3** (not on the laptop).

**Hardware:**
- ELEGOO Smart Robot Car V4 (Arduino UNO + shield with TB6612 motor driver, motors, sensors, a Bluetooth module on UNO pins 0/1)
- **Seeed XIAO ESP32-S3** (BLE 5 only, no Bluetooth Classic; has PSRAM on the standard board)
- Laptop microphone as the audio source (chosen to avoid motor noise and skip buying an I2S mic)

**Tooling:** PlatformIO for the ESP32, Arduino IDE for the UNO sketch, Python for the laptop streamer, Edge Impulse for model training.

## 2. Key decisions (and why)

| Decision | Rationale |
|---|---|
| Keep the stock **UNO as the motor controller** | The kit already includes the motor driver and wiring; actual shield pins and motor directions still need bench verification. |
| **Edge Impulse** for the model (not ESP-SR) | Classifier takes a plain int16 buffer, so audio source doesn't matter. ESP-SR's pipeline is built around I2S and harder to adapt. Also yields a model the team actually trained. |
| **Laptop mic streamed over WiFi UDP** | BLE bandwidth is poor for audio; 16 kHz/16-bit mono is only 32 KB/s, easy for WiFi. Laptop acts as a dumb microphone. |
| ESP32 runs as a **WiFi SoftAP** (`robocar`, `192.168.4.1`) | Avoids campus WiFi client isolation. A phone hotspot also works as an alternative. |
| **UDP** transport | Dropped packets cost only milliseconds of audio. |
| **One-way UART** ESP32 TX -> UNO RX (SoftwareSerial) | UNO never needs to send anything back, so no level shifter is required. (UNO treats 3.3 V as HIGH.) |
| Turn bursts, forward heartbeat + UNO-side timeout | Failsafe: the car stops itself even if the link or ESP32 dies. |

Rejected/alternatives considered: Laptop-only recognition over the car's Bluetooth (violates the on-ESP32 requirement); ESP-SR with INMP441 I2S mic (viable if the laptop-mic approach is dropped); streaming audio over BLE (bandwidth).

## 3. Architecture

```
Laptop mic -> Python (sounddevice) -> UDP/WiFi, 16 kHz int16 mono, 256-sample packets
                                          |
                                          v   192.168.4.1:4210
                     XIAO ESP32-S3: ring buffer -> Edge Impulse classifier -> label actions
                                          |  UART commands
                                          v
                     Elegoo UNO + shield (TB6612) -> motors
```

The model classifies rolling 1-second audio windows. `ahoy` makes a short forward
lurch and arms commands for 10 seconds. While armed, `starboard` turns right,
`port` turns left, `shiver` performs a short left-right shake, `hoist` drives
forward until another command, `anchors`, or the wake window ends, and `anchors` stops the car and disarms commands until the next `ahoy`. Each accepted command restarts the 10 s wake window. `noise` and `unknown` do nothing; the
wake-window timeout stops and disarms the car.

## 4. Repository contents

| File | Purpose |
|---|---|
| `README.md` | Setup order, wiring, tuning tips |
| `project/streamer.py` | Captures laptop mic, applies `--gain`, shows level meter, sends UDP to ESP32. Flags: `--list`, `--device`, `--gain`, `--ip`, `--port`. Requires `sounddevice`, `numpy`. |
| `project/platformio.ini` | Board `seeed_xiao_esp32s3`, Arduino framework, `ARDUINO_USB_CDC_ON_BOOT=1`, 115200 monitor |
| `project/src/main.cpp` | SoftAP + UDP receiver -> ring buffer (16384 samples) -> `run_classifier_continuous()` -> label actions and UART commands |
| `project/lib/Embedded_ML_Clone_inferencing/` | Edge Impulse Arduino library and trained model, export version 1.0.83 |
| `project/uno_motor/uno_motor.ino` | Reads motor commands from SoftwareSerial or USB serial; drives TB6612; non-blocking shake and auto-stop failsafe |
| `training/` | Audio augmentation and an optional TensorFlow/TFLite experiment (not compatible with the Edge Impulse firmware). |
| `requirements.txt` | Shared Python dependencies and PlatformIO; create a `.venv` before installing. |

### Command protocol
`F` drives forward, `B` backward, `L` left, and `R` right. `F` is resent by the ESP32 as a 200 ms heartbeat while driving forward, and the UNO stops if no `F` arrives within 0.5 s; `L`, `R`, and `B` run 1-second bursts. `S` stops immediately, and legacy command `A` is also treated as stop. `T` runs the shiver sequence non-blockingly so the UNO continues reading commands and can stop immediately.

### ESP32 behavior details
- The current model labels are `ahoy, anchors, hoist, noise, port, shiver, starboard, unknown`.
- The firmware prints the top prediction and confidence, requires 0.70 confidence for movement and 0.60 for `anchors`, and triggers each detected label once until confidence drops or a neutral label appears.
- Ring buffer drops oldest samples on overflow to keep latency bounded.
- WiFi: SSID `robocar`, password `robocar123`, UDP port `4210`, `WiFi.setSleep(false)`.

## 5. Wiring

Only three wires between boards:
- XIAO **D6 (TX, GPIO43)** -> UNO **D12** (SoftwareSerial RX)
- XIAO **GND** -> UNO **GND**
- (XIAO D7/RX is configured in code but intentionally not wired)

Power the XIAO from a **separate USB power bank** initially to avoid brownouts and regulator contention with the car's battery. Don't power it from the motor supply until everything else works.

UNO notes: pins 0/1 are shared with USB and the Elegoo Bluetooth module, which is why the ESP32 link uses SoftwareSerial on other pins.

## 6. Edge Impulse model spec

- Model settings: audio, **16 kHz**, **1 s window**, MFCC processing, 4 slices per window (continuous mode)
- Labels: `ahoy, anchors, hoist, noise, port, shiver, starboard, unknown`
- Recommended data: ~50 original samples per keyword from **each of the 3 team members** (more voice diversity), plus noise and unknown samples. Record with the **laptop mic** via the browser ("Use your computer") so training matches runtime audio.
- Current uploads: 16 pirate-phrase recordings, with one original recording and 50 augmented variants per phrase. Augmented variants do not replace speaker-diverse original recordings. The included model is trained and integrated, but the team must decide how its labels map to UNO commands before enabling movement.
- Target: ~90%+ on the test set in the browser before deploying
- Exported library: `project/lib/Embedded_ML_Clone_inferencing/`, included via `<Embedded_ML_Clone_inferencing.h>`.

## 7. Status

- [x] Architecture and component choices finalized
- [x] First-draft code written for all three components
- [x] Repository layout and the shared Python virtual environment are prepared; Python CLIs and an audio augmentation smoke test pass.
- [x] ESP32 and UNO firmware compile successfully with PlatformIO.
- [x] ESP32 flashed; AP and Edge Impulse model initialization confirmed over serial.
- [x] Classifier actions and UNO command reception confirmed over serial.
- [x] Edge Impulse Arduino model export is included and integrated. The uploaded recordings are under `training/recordings/` and their 50-per-phrase augmentations are under `training/custom_recordings/`; speaker diversity remains unresolved.
- [ ] UNO pins and motor directions not verified against hardware
- [ ] Physical motor response and full movement sequence not yet confirmed.

## 8. Unverified assumptions (check these first)

These came from memory, not from running code or reading the user's actual files:

1. **TB6612 pins on the Elegoo V4 shield:** `PWMA=5, PWMB=6, AIN1=7, BIN1=8, STBY=3` (A = right motor, B = left). Verify against the pin definitions in Elegoo's official example code that ships with the kit. If a motor runs backwards, flip `FWD_A` / `FWD_B`.
2. **`D12` for SoftwareSerial RX:** confirmed working on the car. `A3` did not receive commands.
3. **XIAO ESP32-S3 pin macros `D6`/`D7`** map to TX/RX GPIO43/44 in the Arduino-ESP32 board variant. This is confirmed by the successful PlatformIO build.
4. The current Arduino export provides the Edge Impulse classifier API used by `project/src/main.cpp`; the ESP32-S3 PlatformIO build passes.
5. **Elegoo's onboard Bluetooth module type** (BLE vs classic) was never confirmed. It is not used in the current design.
6. The standard XIAO ESP32-S3 should have PSRAM, but whether the user's unit is the "Sense" variant was not confirmed. The current code doesn't need PSRAM, but a larger model might.

## 9. Recommended next steps

1. **UNO bench test:** upload `uno_motor.ino`, open Serial Monitor at 9600, send `F/B/L/R/S/T` with the car's wheels off the ground. Fix pins/directions.
2. **Build the ESP32** from the repository root using `.\.venv\Scripts\platformio.exe run -d project`. Confirm the AP comes up and the model initializes before flashing.
3. **Flash and test voice actions** using `.\.venv\Scripts\platformio.exe run -d project -t upload`, then `.\.venv\Scripts\platformio.exe device monitor -d project`. Keep the wheels lifted while checking the wake window and mapped commands.
4. **Run `project/streamer.py`** with the laptop on WiFi `robocar`. Check the level meter (speech should peak ~8000 to 20000; adjust `--gain`). Confirm the ESP32 monitor prints matched labels.
5. **Wire the UART** and run end to end on the floor.
6. **Tune:** microphone gain from the streamer and speeds/durations in the UNO sketch.
7. **Report/demo:** record a demo video and write up (owned by the "glue and docs" team member).

## 10. Known gotchas

- **Laptop loses internet** while joined to the `robocar` AP. Plan accordingly (or switch to a phone hotspot and read the ESP32's IP from the serial log, updating `--ip`).
- **Mic gain varies** widely across laptops. Use the level meter and `--gain`; a mismatch with training volume hurts accuracy.
- **Unreliable predictions:** retrain with more samples/voices or adjust microphone gain. Short, distinct words work best.
- **Brownouts / resets:** keep the ESP32 on its own power bank.
- **Upload conflicts:** if the UNO ever uses pins 0/1 for the ESP32 link, uploads will fail while it's connected. The current SoftwareSerial design avoids this.
- **Safety:** always bench-test with wheels lifted; the UNO failsafe stops the car if commands stop arriving.

The scripts under `training/` use paths anchored to their own directory. The
TensorFlow trainer is a separate experiment and is not the Edge Impulse model
pipeline used by the ESP32 firmware.

## 11. Fallback options if blocked

- **ESP-SR (MultiNet) + INMP441 I2S mic:** pretrained offline commands, no training, but requires buying the mic and mounting it away from the motors. Only valid if the course allows not training a model.
- **Laptop recognition over the car's BLE module:** simplest overall, but does **not** satisfy the on-ESP32 requirement.
- If WiFi AP mode is unreliable: use a phone hotspot with the ESP32 as a station and send the laptop the ESP32's IP.
