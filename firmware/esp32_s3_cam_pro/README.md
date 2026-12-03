# SYNERGY Rover A — ESP32-S3 CAM Pro N16R8 Firmware Guide

## Hardware Specifications
- **Microcontroller**: ESP32-S3 dual-core Xtensa LX7 @ 240MHz
- **Flash**: 16MB Quad-SPI
- **PSRAM**: 8MB Octal-SPI (OPI)
- **Sensor**: OV2640 2.0MP CMOS camera
- **Wi-Fi**: 2.4 GHz 802.11 b/g/n Station Mode
- **Hotspot Target**: `SYNERGY_ROVERS` (Gateway: `192.168.137.1`)

---

## Arduino IDE 2.x Board Configuration

When flashing the ESP32-S3 CAM Pro in Arduino IDE, ensure the following Tools menu settings:

| Setting | Value |
| :--- | :--- |
| **Board** | `ESP32S3 Dev Module` |
| **Flash Size** | `16MB (128Mb)` |
| **Partition Scheme** | `16M Flash (3MB APP/9.9MB FATFS)` or `Huge APP (3MB No OTA/1MB SPIFFS)` |
| **PSRAM** | `OPI PSRAM` (Essential for 8MB Octal PSRAM) |
| **CPU Frequency** | `240MHz (WiFi)` |
| **Flash Mode** | `QIO 80MHz` |
| **Upload Speed** | `921600` |
| **USB CDC On Boot** | `Enabled` |
| **USB DFU On Boot** | `Disabled` |
| **Upload Mode** | `UART0 / Hardware CDC` |

---

## Pinout Definitions

The firmware includes pre-configured pin mapping for the **ESP32-S3 CAM Pro N16R8**:

| Signal | ESP32-S3 GPIO | Description |
| :--- | :--- | :--- |
| **XCLK** | `GPIO 15` | Master Clock (20 MHz) |
| **PCLK** | `GPIO 13` | Pixel Clock |
| **VSYNC** | `GPIO 6` | Vertical Sync |
| **HREF** | `GPIO 7` | Horizontal Reference |
| **SIOD** | `GPIO 4` | SCCB / I2C Data |
| **SIOC** | `GPIO 5` | SCCB / I2C Clock |
| **Y2 - Y9** | `11, 9, 8, 10, 12, 18, 17, 16` | 8-bit Parallel Video Bus |
| **PWDN** | `-1` (Not connected) | Power Down |
| **RESET** | `-1` (Not connected) | Hardware Reset |

Alternative board pinouts (Ai-Thinker ESP32-S3, Xiao ESP32S3) can be selected in lines 30–75 of `esp32_s3_cam_pro.ino`.

---

## Firmware HTTP Endpoints

| Endpoint | Method | Format | Description |
| :--- | :--- | :--- | :--- |
| `http://<camera_ip>/` | `GET` | `text/html` | Rover A landing page with live video preview & diagnostic links |
| `http://<camera_ip>/stream` | `GET` | `multipart/x-mixed-replace` | Continuous MJPEG stream (Target: 24 FPS, Boundary: `--frame`) |
| `http://<camera_ip>/photo` | `GET` | `image/jpeg` | High-quality single snapshot for Evidence Library archiving |
| `http://<camera_ip>/status` | `GET` | `application/json` | Real-time diagnostics: measured FPS, RSSI, free PSRAM/heap, uptime |
| `http://<camera_ip>/fps` | `GET` | `application/json` | Dedicated FPS metric endpoint (`{"fps": 23.4, ...}`) |

---

## Verification Steps
1. Power the ESP32-S3 CAM Pro with 5V 2A micro-USB.
2. Turn on the Windows Mobile Hotspot named `SYNERGY_ROVERS`.
3. Open the Arduino Serial Monitor at `115200` baud.
4. Verify output:
   ```
   [CAMERA] 8MB PSRAM detected: Double-buffering enabled (fb_count=2, quality=12)
   [CAMERA] OV2640 hardware sensor initialized successfully.
   [WIFI] Connected successfully!
   [WIFI] Rover A IP Address : 192.168.137.xx
   [SERVER] Camera HTTP Server listening on port 80.
   ```
5. In browser or dashboard, access `http://192.168.137.1:5000` to view the live MJPEG video stream.
