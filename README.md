# Voice-controlled Elegoo car (XIAO ESP32-S3)

Laptop microphone -> UDP/WiFi -> ESP32-S3 keyword classifier -> UART -> UNO -> motors

The Edge Impulse Arduino library and trained model are included under
`project/lib/Embedded_ML_Clone_inferencing/`. The model accepts 16 kHz mono audio
in 1-second windows and classifies `ahoy`, `anchors`, `hoist`, `noise`, `port`,
`shiver`, `starboard`, and `unknown`. Say `ahoy` to make a short forward lurch
and arm voice commands for 10 seconds. While armed, `starboard` turns right,
`port` turns left, `shiver` performs a short left-right shake, `hoist` drives
forward until another command, `anchors`, or the wake window ends. Each accepted
command restarts the 10 s wake window. `anchors` stops the car and disarms commands until the next `ahoy`, also outside the
wake window. `noise` and `unknown` do nothing; the car stops and disarms when
the wake window expires.

## Repository layout

- `project/platformio.ini`, `project/src/main.cpp`, `project/lib/`: ESP32 PlatformIO project.
- `project/uno_motor/uno_motor.ino`: UNO motor-controller sketch.
- `project/streamer.py`: laptop microphone UDP sender.
- `training/augment_audio.py`: recording cleanup and augmentation helper.
- `training/train_keywords.py`: separate TensorFlow/TFLite experiment; its output is
  not compatible with the Edge Impulse firmware.
- `requirements.txt`: shared Python tools and PlatformIO.
- `requirements-training.txt`: shared tools plus TensorFlow for the optional experiment.

## Python environment

Create the repository-local environment using the installed Python interpreter:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The optional TensorFlow trainer is also supported by the Python 3.14 environment
used for this project. Install its additional dependency with:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-training.txt
```

If activating the environment is preferred, use `.\.venv\Scripts\Activate.ps1`.
The shared environment provides `sounddevice`/NumPy for the streamer, NumPy/SciPy
for audio augmentation, and PlatformIO for the ESP32 project.

## Setup and staged tests

1. **UNO:** open `project/uno_motor/uno_motor.ino` in Arduino IDE, upload it, and test `F`,
   `L`, `R`, `B`, and `S` over USB serial at 9600 baud with the wheels lifted.
   The shield pin assignments and motor directions are hardware assumptions and
   still need checking on the actual car.
2. **Model:** the exported Edge Impulse Arduino library is already included in
   `project/lib/Embedded_ML_Clone_inferencing/`. To replace it with a newer model,
   export the Arduino library from Edge Impulse and replace that folder.
   The ESP32 sends `F`, `L`, `R`, `S`, and `T` commands to the UNO. `T` starts
   the non-blocking shake sequence, and `S` stops immediately.
3. **ESP32:** from the repository root, build/upload and open the monitor:

   ```powershell
   .\.venv\Scripts\platformio.exe run -d project
   .\.venv\Scripts\platformio.exe run -d project -t upload
   .\.venv\Scripts\platformio.exe device monitor -d project
   ```

4. **Laptop audio:** connect the laptop to WiFi `robocar` (password
   `robocar123`), then run:

   ```powershell
   .\.venv\Scripts\python.exe project\streamer.py
   ```

   Use `--list` to inspect devices or `--device N --gain 2.0` to choose and tune
   the microphone. The stream targets `192.168.4.1:4210`.
5. **UART and end-to-end:** connect XIAO D6 (TX) to UNO D12 and share GND. Test
   the wake word and each mapped action with the wheels lifted before driving
   on the floor.

## Recording helpers

Put original recordings under `training/recordings/`, either one audio file per
keyword or one folder per keyword. From the repository root:

```powershell
.\.venv\Scripts\python.exe training\augment_audio.py training\recordings -n 150
```

Augmented clips go to `training/custom_recordings/` by default. Relative paths
provided as command-line arguments are resolved from the current directory;
script defaults and the trainer's dataset paths are anchored to the scripts'
location, so the trainer can be launched from any working directory.

The uploaded dataset currently contains 16 original pirate-phrase recordings in
`training/recordings/` and 50 augmented versions per phrase in
`training/custom_recordings/`. The augmented clips are variations of one original
recording per phrase, not recordings from additional speakers. The included model
uses the eight classes `ahoy`, `anchors`, `hoist`, `noise`, `port`, `shiver`,
`starboard`, and `unknown`. The ESP32 firmware maps the labels to the UNO
commands as described above. Collect speaker-diverse recordings if the model
needs to be retrained for deployment.

The optional TensorFlow trainer expects the Speech Commands v0.02 dataset at
`training/speech_commands_v0.02/` and custom recordings at
`training/custom_recordings/`. It writes experimental Keras/TFLite outputs to
`training/model_outputs/`; these are not the model consumed by the ESP32 firmware.

## Wiring and tuning

- XIAO D6 (TX) -> UNO D12 (RX); XIAO GND -> UNO GND.
- Initially power the XIAO separately from a USB power bank.
- Tune mic gain with the streamer's level meter.
- Test the voice actions with the wheels lifted; `ahoy` arms commands for 10
  seconds and `anchors` stops the car and disarms commands until the next `ahoy`.
- Tune speed and fixed move durations in `project/uno_motor/uno_motor.ino`.
- Confirm actual shield pins and motor directions on hardware before floor testing.
