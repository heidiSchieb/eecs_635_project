# Bench Test Plan (VS Code + PlatformIO)

Goal: verify the UNO motor controller, then the ESP32-to-UNO wiring, before adding the speech model. **Keep the wheels lifted until every test passes.**

## Part 1: Set up the UNO project

The UNO needs its own PlatformIO project, separate from the ESP32 project, because each project has its own `platformio.ini`. The existing ESP32 PlatformIO project is `project/`; the UNO Arduino sketch is `project/uno_motor/uno_motor.ino`.

1. Create this structure in the repo:

   ```
   uno/
   ├── platformio.ini
   └── src/
       └── main.cpp
   ```

2. `uno/platformio.ini`:

   ```ini
   [env:uno]
   platform = atmelavr
   board = uno
   framework = arduino
   monitor_speed = 9600
   ```

3. `uno/src/main.cpp`: copy in the contents of `project/uno_motor/uno_motor.ino` and add `#include <Arduino.h>` as the first line. `SoftwareSerial` is included with the Arduino AVR framework; no extra library dependency is needed.

4. **Avoid flashing the wrong board.** Do not rely on the active editor file to choose the PlatformIO project. From the repository root, target a project explicitly with `-d uno` for the UNO or `-d project` for the ESP32. In the VS Code UI, verify the selected project/environment and board before uploading. Separate VS Code windows for `uno/` and `project/` are another clear option.

5. If both boards are plugged in at once, set both `upload_port` and `monitor_port` in each project's `platformio.ini` to that board's actual serial port. Examples: `COM5` on Windows, `/dev/ttyUSB0` on Linux, or `/dev/cu.usbmodem...` on macOS. Confirm the port in the OS or PlatformIO device list; do not copy these example names blindly.

## Part 2: Test the UNO and motors alone

1. **Lift the car.** Flip it upside down or prop it on a box so all wheels spin freely. Keep fingers and loose wires clear of the wheels.
2. **Upload the sketch.** Plug the UNO into your computer by USB, then from the repository root run:

   ```powershell
   .\.venv\Scripts\platformio.exe run -d uno -t upload
   ```

   Alternatively, activate `.venv`, change directory to `uno/`, and run `pio run -t upload`. The repository root itself is not a PlatformIO project. In VS Code, upload only after confirming the UNO project and `env:uno` are selected.
   - If the upload fails, unplug the Bluetooth module from the shield and make sure nothing is wired to pins 0/1.
3. **Power the motors.** USB can power the UNO logic but is not intended to supply motor current. Switch on the car's battery pack according to the Elegoo manual.
4. **Open the serial monitor.** From the repository root run:

   ```powershell
   .\.venv\Scripts\platformio.exe device monitor -d uno -b 9600
   ```

   If more than one serial device is connected, set `monitor_port` in `uno/platformio.ini` or pass the correct port with `-p COMx`. Close the monitor before uploading if it holds the port. Press `Ctrl+C` to quit.
5. **Send commands one at a time:** `F`, `B`, `L`, `R`, `S`. PlatformIO's CLI monitor forwards typed characters; if using another monitor, configure it to send without line endings. The sketch ignores stray newline characters.

### Expected results

| Command | Serial output | Wheels |
|---|---|---|
| `F` | `cmd F` | Both forward, about 1 s, then stop |
| `B` | `cmd B` | Both backward, about 1 s, then stop |
| `L` | `cmd L` | Spin left, about 0.4 s, then stop |
| `R` | `cmd R` | Spin right, about 0.4 s, then stop |
| `S` | `cmd S` | Stops immediately |

Each move should stop on its own even if you send nothing else.

### If something is wrong

- **No `cmd ...` printed:** check the selected port, the baud rate (9600), and that the sketch uploaded.
- **Command prints but a wheel doesn't move, or moves the wrong way:** stop and write down exactly what happened (which side, which command, which direction). The shield pins and directions in the sketch were written from memory, so compare them to the pin definitions in Elegoo's example code before changing anything. Don't change pins at random. If a motor just spins backwards, flip `FWD_A` or `FWD_B` from `HIGH` to `LOW`.

Record your observations for each command before moving on.

## Part 3: Wire the ESP32 to the UNO

Only start this after every Part 2 test passes.

1. **Power everything off.**
2. Connect:
   - XIAO **D6 (TX)** to UNO **A3** (RX)
   - XIAO **GND** to UNO **GND**
3. Leave XIAO D7 (RX) disconnected.
4. Do **not** connect the boards' 5 V pins.
5. Power the XIAO from its own USB power bank.
6. The firmware uses the XIAO's `D6`/`D7` pin macros for TX/RX. Verify those map to the intended header pins for the selected Seeed board variant before wiring. If nothing arrives later, verify the UNO `RX_PIN` is connected to that TX pin. Change `RX_PIN` only after checking the shield pinout, and update the wiring to match.

### Test the link without the model

The full ESP32 firmware can't be built until the Edge Impulse library exists. Until then, flash a temporary XIAO sketch that sends `F`, `B`, `L`, `R`, `S` on `Serial1` at 9600 baud (D7 as RX, D6 as TX) and confirm the car responds (wheels lifted). This isolates wiring problems from speech and WiFi problems.

For example, use this temporary sketch in the Arduino IDE with the Seeed XIAO ESP32S3 board selected:

```cpp
#include <Arduino.h>

void setup() {
  Serial1.begin(9600, SERIAL_8N1, D7, D6);
}

void loop() {
  Serial1.write('F'); delay(1400);
  Serial1.write('B'); delay(1400);
  Serial1.write('L'); delay(700);
  Serial1.write('R'); delay(200);
  Serial1.write('S');
  while (true) delay(1000);
}
```

Power-cycle or reset the XIAO to repeat this sequence. Keep the wheels lifted throughout.

## Part 4: After the model is ready

1. Decide and collect the deployment vocabulary, then train in Edge Impulse. The current firmware maps only `go`, `back`, `left`, `right`, and `stop` to motor commands; other labels are ignored. The repository currently contains 16 pirate-phrase classes with one original recording and 50 augmented variants per phrase. Those labels do not match the firmware mapping, and the augmented variants are not new speaker recordings. Do not deploy a model until the team has agreed on the command labels and label-to-motion mapping. See the dataset note in `README.md`.
2. Export the Arduino library and unzip it into `project/lib/`.
3. In `project/src/main.cpp`, replace the placeholder `#include <YOUR_PROJECT_NAME_inferencing.h>` with the real header name.
4. From the repository root, build and flash the ESP32 with `.\.venv\Scripts\platformio.exe run -d project` and `.\.venv\Scripts\platformio.exe run -d project -t upload`. Confirm in its serial monitor (`.\.venv\Scripts\platformio.exe device monitor -d project -b 115200`) that the `robocar` access point is up and the model initializes.
5. Join the laptop to the `robocar` WiFi (password `robocar123`) and run `.\.venv\Scripts\python.exe project\streamer.py`. Watch the level meter (speech should peak around 8000 to 20000) and adjust `--gain` if needed.
6. Say a command and confirm the ESP32 log prints the matching label and command, then test the full chain on the floor.

## Quick checklist

- [ ] `uno/` PlatformIO project created; its `platformio.ini` has correct upload and monitor ports if needed
- [ ] Sketch uploaded; `cmd` messages appear in the monitor
- [ ] `F`, `B`, `L`, `R`, `S` all behave as expected (wheels lifted)
- [ ] Observations recorded for any wheel or direction problems
- [ ] ESP32 wired (D6 to A3, GND to GND) with power off
- [ ] Temporary sender sketch drives the car over the UART link
- [ ] Edge Impulse library added and model flashed
- [ ] Training labels agree with the firmware command mapping
- [ ] Laptop audio streaming; labels appear on the ESP32 monitor
- [ ] End-to-end test on the floor
