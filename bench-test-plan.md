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
| `F` | `Command received: F` | Both forward, about 1 s, then stop |
| `B` | `Command received: B` | Both backward, about 1 s, then stop |
| `L` | `Command received: L` | Spin left, up to 1 s, then stop |
| `R` | `Command received: R` | Spin right, up to 1 s, then stop |
| `S` | `Command received: S` | Stops immediately |
| `T` | `Command received: T` | Runs the non-blocking shake sequence; `S` can interrupt it |

Each move should stop on its own even if you send nothing else.

### If something is wrong

- **No `Command received: ...` printed:** check the selected port, the baud rate (9600), and that the sketch uploaded.
- **Command prints but a wheel doesn't move, or moves the wrong way:** stop and write down exactly what happened (which side, which command, which direction). The shield pins and directions in the sketch were written from memory, so compare them to the pin definitions in Elegoo's example code before changing anything. Don't change pins at random. If a motor just spins backwards, flip `FWD_A` or `FWD_B` from `HIGH` to `LOW`.

Record your observations for each command before moving on.

## Part 3: Wire the ESP32 to the UNO

Only start this after every Part 2 test passes.

1. **Power everything off.**
2. Connect:
   - XIAO **D6 (TX)** to UNO **D12** (RX)
   - XIAO **GND** to UNO **GND**
3. Leave XIAO D7 (RX) disconnected.
4. Do **not** connect the boards' 5 V pins.
5. Power the XIAO from its own USB power bank.
6. The firmware uses the XIAO's `D6`/`D7` pin macros for TX/RX. Verify those map to the intended header pins for the selected Seeed board variant before wiring. If nothing arrives later, verify the UNO `RX_PIN` is connected to that TX pin. Change `RX_PIN` only after checking the shield pinout, and update the wiring to match.

### Test the link without the model

The full ESP32 firmware now includes the Edge Impulse library and builds successfully. You can use the temporary sender below to isolate wiring before model testing. It sends `F`, `B`, `L`, `R`, `S` on `Serial1` at 9600 baud (D7 as RX, D6 as TX); confirm the car responds with the wheels lifted.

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

## Part 4: Model and end-to-end testing

1. The Edge Impulse Arduino library is included under `project/lib/Embedded_ML_Clone_inferencing/`. It expects 16 kHz mono audio and classifies `ahoy`, `anchors`, `hoist`, `noise`, `port`, `shiver`, `starboard`, and `unknown`. `Ahoy` makes a short forward lurch and arms commands for 10 seconds; `starboard` turns right, `port` turns left, `shiver` shakes, `hoist` moves forward, and `anchors` stops. `noise` and `unknown` do nothing.
2. From the repository root, build and flash the ESP32 with `.\.venv\Scripts\platformio.exe run -d project` and `.\.venv\Scripts\platformio.exe run -d project -t upload`. Confirm in its serial monitor (`.\.venv\Scripts\platformio.exe device monitor -d project -b 115200`) that the `robocar` access point is up and the model initializes.
3. Join the laptop to the `robocar` WiFi (password `robocar123`) and run `.\.venv\Scripts\python.exe project\streamer.py`. Watch the level meter (speech should peak around 8000 to 20000) and adjust `--gain` if needed.
4. With the wheels lifted, say `ahoy` and verify the lurch, then test each command while armed. Verify `anchors` stops the car, `noise` and `unknown` do nothing, and the car stops and disarms after 10 seconds.

## Quick checklist

- [ ] `uno/` PlatformIO project created; its `platformio.ini` has correct upload and monitor ports if needed
- [ ] Sketch uploaded; `cmd` messages appear in the monitor
- [ ] `F`, `B`, `L`, `R`, `S` all behave as expected (wheels lifted)
- [ ] Observations recorded for any wheel or direction problems
- [ ] ESP32 wired (D6 to D12, GND to GND) with power off
- [ ] Temporary sender sketch drives the car over the UART link
- [ ] Edge Impulse library added and model flashed
- [ ] Voice actions match the firmware mapping (wheels lifted)
- [ ] Laptop audio streaming; labels appear on the ESP32 monitor
- [ ] End-to-end test on the floor
