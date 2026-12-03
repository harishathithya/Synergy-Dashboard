# SYNERGY Operations Dashboard

**SYNERGY** is an autonomous rover operations, live video telemetry, and persistent evidence management platform built for **Rover A** (`ROVER_A`), an **ESP32-S3 CAM Pro N16R8** robotic unit. It connects edge camera hardware over a dedicated Windows mobile hotspot to a **Python Flask** backend gateway and **Supabase** cloud infrastructure (PostgreSQL + private Storage).

---

## Table of Contents

1. [Project Overview and Objectives](#1-project-overview-and-objectives)
2. [System Architecture and Component Interactions](#2-system-architecture-and-component-interactions)
3. [Technology Stack and Dependencies](#3-technology-stack-and-dependencies)
4. [Implemented Dashboard Features](#4-implemented-dashboard-features)
5. [Project Folder Structure](#5-project-folder-structure)
6. [Flask API Documentation](#6-flask-api-documentation)
7. [ESP32-S3 Hardware and Communication Integration](#7-esp32-s3-hardware-and-communication-integration)
8. [Camera Monitoring and Image Handling](#8-camera-monitoring-and-image-handling)
9. [Sensor Data Collection and Visualization](#9-sensor-data-collection-and-visualization)
10. [Rover Status and Task Management](#10-rover-status-and-task-management)
11. [Supabase Database and Storage Integration](#11-supabase-database-and-storage-integration)
12. [Environment Configuration](#12-environment-configuration)
13. [Installation and Dependency Setup](#13-installation-and-dependency-setup)
14. [Running the Dashboard Locally](#14-running-the-dashboard-locally)
15. [Troubleshooting and Common Errors](#15-troubleshooting-and-common-errors)
16. [Current Development Status](#16-current-development-status)
17. [Future Development Roadmap](#17-future-development-roadmap)

---

## 1. Project Overview and Objectives

The SYNERGY Operations Platform serves as a single-rover mission control console (`ROVER_A`) for indoor autonomous exploration, live visual inspection, hazard reporting, and photographic evidence preservation.

### Core Objectives
- **Low-Latency Live Visual Monitoring:** Stream continuous hardware-compressed MJPEG video from the ESP32-S3 OV2640 camera through a non-buffering Flask proxy directly to the web dashboard.
- **Persistent Cloud Evidence Archival:** Capture verified JPEG snapshots on demand and preserve them in a private Supabase Storage bucket (`synergy-images`) indexed in PostgreSQL (`camera_snapshots`).
- **Dynamic Hotspot Device Discovery:** Automatically locate Rover A's ESP32-S3 IP address on the `192.168.137.0/24` Windows Mobile Hotspot subnet via ARP table inspection when DHCP leases change.
- **Centralized Mission Management:** Track rover coordinates, heading, battery telemetry, assigned sector tasks, and field hazard observations from a unified dark-navy operations console.
- **Strict Hardware & Security Integrity:** Keep Supabase service credentials strictly server-side, serve Storage objects exclusively via short-lived signed URLs, and avoid fabricating sensor readings.

---

## 2. System Architecture and Component Interactions

SYNERGY operates across three layers: the **ESP32-S3 edge unit**, the **laptop Flask gateway**, and **Supabase cloud services**.

```mermaid
flowchart LR
    subgraph Edge["Rover A Hardware (192.168.137.0/24)"]
        CAM["ESP32-S3 CAM Pro N16R8\nOV2640 Camera + HTTP Server :80\n(/stream, /photo, /status, /fps)"]
    end

    subgraph Gateway["Laptop Gateway (192.168.137.1:5000)"]
        FLASK["Flask Application (app.py)\n- Dynamic ARP IP Resolver\n- MJPEG & JPEG Proxy\n- Task / Telemetry / Observation APIs\n- Evidence Library Controller"]
        UI["Operations Console\n(templates/index.html)\nVanilla JS + HTML5 Canvas"]
        LOCAL["Local Backup\n(uploads/ & synergy.db)"]
    end

    subgraph Cloud["Supabase Cloud"]
        PG[("PostgreSQL\nrovers, telemetry, tasks,\nobservations, camera_snapshots")]
        ST[("Private Storage Bucket\nsynergy-images")]
    end

    CAM -- "Wi-Fi STA (SYNERGY_ROVERS)\nMJPEG / JPEG / JSON" --> FLASK
    FLASK <-- "HTTP REST / Multipart Stream" --> UI
    FLASK -- "Service Role Client" --> PG
    FLASK -- "Upload / Signed URLs / Delete" --> ST
    FLASK -. "Disk Backup" .-> LOCAL
```

### Interaction Flow
1. **Browser Console (`templates/index.html`)** renders the MJPEG feed directly via `<img src="/api/rovers/ROVER_A/camera/stream">` and polls `/api/status` (every 2.5s), `/api/rovers/ROVER_A/camera/status` (every 2.5s), and `/api/tasks` (every 5s).
2. **Flask Gateway (`app.py`)** resolves Rover A's active IP on port 80 (`resolve_camera_ip()`), streams chunks from `http://<camera_ip>/stream` without buffering whole frames in memory, and acts as the authenticated backend bridge to Supabase.
3. **Supabase Cloud** stores relational mission records and private JPEG artifacts, returning 1-hour (`3600s`) signed URLs for dashboard viewing and downloads.

---

## 3. Technology Stack and Dependencies

### Backend (`requirements.txt`)
| Package | Version Constraint | Role |
| :--- | :--- | :--- |
| `Flask` | `>=3.0,<4` | Web framework, REST API server, and chunked MJPEG proxy (`threaded=True`) |
| `flask-cors` | `>=4,<6` | Cross-Origin Resource Sharing support for API routes |
| `python-dotenv` | `>=1.0.0` | Loads environment configuration from `.env` |
| `supabase` | `>=2.34.0` | Official Python SDK for Supabase PostgreSQL (PostgREST) and Storage |

Python standard library modules used in `app.py`: `sqlite3`, `urllib.request`, `socket`, `subprocess`, `re`, `json`, `uuid`, `math`, `time`, `logging`, `pathlib`, `datetime`.

### Frontend
- **Single-Page Console (`templates/index.html`):** Self-contained HTML5, CSS3 (dark-navy theme with CSS custom properties), and Vanilla ES6+ JavaScript.
- **2D Arena Map:** HTML5 `<canvas>` rendering grid odometry, Rover A marker, and heading vector.
- **No external frontend build step or npm packages required.**

### Embedded Firmware
- **Platform:** Arduino C++ (`esp32` Arduino Core) targeting **ESP32S3 Dev Module** (`16MB Flash`, `OPI PSRAM`).
- **Libraries:** `esp_camera.h`, `WiFi.h`, `esp_timer.h`, `esp_http_server.h`.

---

## 4. Implemented Dashboard Features

The web console (`templates/index.html`) provides nine navigation views under a unified sidebar layout:

1. **Operations Overview (`view-overview`):**
   - Top KPI cards for Rover A status, active tasks count, hazard reports count, and archived evidence count.
   - 20x12 indoor grid exploration arena map (`<canvas id="map">`), Rover A hardware quick status, environmental summary card, active task preview, and recent mission events.
2. **Rover A Status & Diagnostics (`view-rover`):**
   - Hardware specification table (ESP32-S3 LX7 @ 240MHz, 16MB Flash / 8MB PSRAM, OV2640 port 80, `SYNERGY_ROVERS` hotspot), live battery voltage, heartbeat timestamp, and subsystem verification indicators.
3. **Live Camera & Manual Evidence Upload (`view-camera`):**
   - Continuous MJPEG stream display (`CAMERA CONNECTED` / `CAMERA OFFLINE` / `STREAM PAUSED`), measured stream rate (`fps`), latency (`ms`), resolved target IP, `Capture snapshot`, `Pause / Resume stream`, and `Save to archive`.
   - Manual multi-file photo upload (`input#imageUpload`) routed to `/api/observations`.
4. **Environmental Monitoring (`view-environment`):**
   - Dedicated telemetry cards for Temperature, Relative Humidity, Air Quality / Gas, and Barometric Pressure, plus transmission metadata table (currently in `STANDBY` / `AWAITING SENSOR PAYLOAD`).
5. **Navigation & Spatial Mapping (`view-tracking`):**
   - Enlarged 20x12 indoor grid canvas (`<canvas id="mapLarge">`) with live coordinate (`X`, `Y`), heading angle (`°`), and rover state display.
6. **Mission Task Management (`view-allocation`):**
   - Task assignment form locked to `ROVER_A` (Task name, Zone/Sector, Priority `Normal`/`High`/`Urgent`, Instructions) backed by Supabase `tasks` table, plus an Assignment Board with client-side completion toggle.
7. **Mission Activity Timeline (`view-activity`):**
   - Chronological in-session log of telemetry refreshes, camera stream events, archives, deletions, and task allocations.
8. **SYNERGY Evidence Library (`view-evidence`):**
   - Paginated card grid (`8` per page in UI, up to `50` in API) of archived photographs from `camera_snapshots`, with keyword search (filename/notes), date range filters (`from_date` / `to_date`), full-screen preview modal, JPEG download, and two-phase permanent delete.
9. **Hazard & Obstacle Register (`view-hazards`):**
   - Form to log conditions (`Obstacle`, `Blocked passage`, `High temperature zone`, `Other observation`) with Grid `(X, Y)`, severity, notes, and optional image attachment via `/api/observations`.
10. **Device & Network Connection (`view-connect`):**
    - Configurable local `apiBase` setting (`localStorage`) and architecture status checklist (`SINGLE ROVER (ROVER A)`).

---

## 5. Project Folder Structure

```text
synergy_operations_platform/
├── app.py                                      # Main Flask server, camera proxies, Supabase & SQLite logic
├── requirements.txt                            # Python runtime dependencies
├── .env.example                                # Template for required environment variables (no secrets)
├── .gitignore                                  # Excludes .env, venv, __pycache__, synergy.db, uploads/, backups/
├── LICENSE                                     # MIT License
├── README.md                                   # Project documentation (this file)
├── templates/
│   └── index.html                              # Full SYNERGY Operations Dashboard (HTML/CSS/JS)
├── migrations/
│   └── 001_create_camera_snapshots.sql         # Hardened Supabase PostgreSQL migration for camera_snapshots
├── firmware/
│   └── esp32_s3_cam_pro/
│       ├── esp32_s3_cam_pro.ino                # ESP32-S3 CAM Pro N16R8 Arduino MJPEG/JPEG server firmware
│       └── README.md                           # Arduino IDE board settings, GPIO pinout, and flash guide
└── (git-ignored local runtime files/folders)
    ├── .env                                    # Local Supabase credentials & camera config (never committed)
    ├── synergy.db                              # Local SQLite schema backup initialized by init_db()
    ├── uploads/                                # Local disk backup of captured/uploaded JPEG files
    └── backups/                                # Pre-edit local backups (.bak files)
```

---

## 6. Flask API Documentation

All endpoints are served by `app.py` (default `http://0.0.0.0:5000`) with `Cache-Control: no-cache, no-store, must-revalidate, max-age=0` applied via `@app.after_request`.

### Application & Configuration

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/` | Serves `templates/index.html` dashboard UI. |
| `GET` | `/api/config/supabase` | Validates `.env` configuration and returns `{ "configured": true, "supabase_url": "...", "supabase_publishable_key": "..." }`. Never exposes `SUPABASE_SECRET_KEY`. Returns `503` if incomplete. |

### Telemetry & Platform Status

#### `GET /api/status`
Returns the latest `ROVER_A` telemetry row from Supabase `telemetry`, dynamically resolved `camera_ip`, and server UTC timestamp.
```json
{
  "rovers": {
    "ROVER_A": {
      "rover_id": "ROVER_A",
      "x": 4.5,
      "y": 6.0,
      "heading": 180,
      "state": "EXPLORING",
      "battery": 8.1,
      "updated_at": "2026-11-27T06:11:30+00:00"
    }
  },
  "active_rover": "ROVER_A",
  "camera_ip": "192.168.137.44",
  "architecture": "single_rover",
  "server_time": "2026-11-27T06:11:34.069000+00:00"
}
```

#### `POST /api/telemetry`
Ingests telemetry JSON for `ROVER_A`, inserts a row into Supabase `telemetry`, and updates `rovers` (`is_online=true`, `last_seen`). Rejects any `rover_id != "ROVER_A"` with HTTP `400`.
- **Request Body:**
```json
{
  "rover_id": "ROVER_A",
  "x": 4.5,
  "y": 6.0,
  "heading": 180,
  "state": "EXPLORING",
  "battery": 8.1
}
```
- **Response (`200 OK`):** `{"ok": true, "rover_id": "ROVER_A"}`

### Camera Streaming & Diagnostics

| Method | Endpoint | Description | Response / Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/rovers/ROVER_A/camera/stream` | Continuous MJPEG streaming proxy from `http://<camera_ip>/stream`. Performs a `0.8s` TCP pre-flight check before streaming `4096`-byte chunks. | `200` (`multipart/x-mixed-replace; boundary=frame`), `504` JSON if offline |
| `GET` | `/api/rovers/ROVER_A/camera` | Fetches a single JPEG snapshot from `http://<camera_ip>/photo`. Sets `X-Camera-IP`, `X-Camera-Timestamp`, `X-Camera-Latency-Ms`. | `200` (`image/jpeg`), `502` on upstream HTTP error, `504` on timeout |
| `GET` | `/api/rovers/ROVER_A/camera/status` | Queries `http://<camera_ip>/status` (with fallback ping to `/`) and returns reachability, latency, and camera hardware metrics. | `200` JSON (`online`, `status`, `camera_ip`, `latency_ms`, `fps`, `target_fps`, `rssi`, `psram_free`, `heap_free`, `checked_at`) |

### Permanent Evidence Library & Image Archiving

#### `POST /api/rovers/ROVER_A/camera/archive`
Captures a fresh JPEG from `http://<camera_ip>/photo`, validates JPEG markers (`FF D8 ... FF D9` and size >= 100 bytes), saves a local backup to `uploads/`, uploads to private Supabase bucket `synergy-images` under `ROVER_A/YYYY/MM/DD/ROVER_A_<timestamp>_<uuid>.jpg`, inserts metadata into `camera_snapshots`, and returns a 1-hour signed URL. Rolls back the Storage upload if database insertion fails.
- **Request Body (optional JSON or form):** `{"notes": "Manual capture from dashboard"}`
- **Response (`201 Created`):**
```json
{
  "ok": true,
  "snapshot": {
    "id": 12,
    "rover_id": "ROVER_A",
    "filename": "ROVER_A_20261120_143840_ec3465ed.jpg",
    "storage_path": "ROVER_A/2026/11/20/ROVER_A_20261120_143840_ec3465ed.jpg",
    "captured_at": "2026-11-20T14:38:40.123456+00:00",
    "content_type": "image/jpeg",
    "file_size": 7035,
    "notes": "Manual capture from dashboard",
    "signed_url": "https://<project>.supabase.co/storage/v1/object/sign/..."
  }
}
```

#### `GET /api/camera-library`
Retrieves paginated records from `camera_snapshots` with 1-hour signed URLs.
- **Query Parameters:**
  - `page` (int, default `1`)
  - `limit` (int, default `12`, max `50`)
  - `rover_id` (string, optional, e.g. `ROVER_A`)
  - `from_date` / `to_date` (ISO/date string filter on `captured_at`)
  - `q` (case-insensitive substring search against `filename` and `notes`)
- **Response (`200 OK`):** `{"snapshots": [...], "total": 12, "page": 1, "limit": 12, "total_pages": 1}`

#### `GET /api/camera-library/<int:snapshot_id>`
Returns a single `camera_snapshots` record with a fresh 1-hour `signed_url` (`404` if not found).

#### `DELETE /api/camera-library/<int:snapshot_id>`
Enforces two-phase deletion to avoid orphaned Storage objects:
1. Deletes the object from `synergy-images` (aborts with `502` and keeps DB row if Storage deletion fails).
2. Deletes the metadata row from `camera_snapshots` (`500` on partial failure).
3. Removes local backup file from `uploads/` if present.
- **Response (`200 OK`):** `{"ok": true, "deleted_id": 12}`

#### `GET /api/camera-library/<int:snapshot_id>/download`
Downloads the archived JPEG file as an HTTP attachment (`Content-Disposition: attachment; filename="..."`) from `uploads/` or Supabase Storage.

### Task Management & Hazard Observations

| Method | Endpoint | Payload / Query | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/tasks` | — | Lists all tasks from Supabase `tasks` ordered by `id` desc; parses `[Zone: ...]` prefix from `description`. |
| `POST` | `/api/tasks` | JSON: `{"name": "...", "zone": "...", "priority": "Normal", "notes": "..."}` | Inserts a new task assigned to `ROVER_A` (`status: "Assigned"`). Returns `201` with `task_id`. |
| `POST` | `/api/observations` | `multipart/form-data`: `category`, `severity`, `x`, `y`, `notes`, optional `image` | Uploads optional image to `uploads/` and `synergy-images` (returning 1-hour `image_url`), and inserts row into Supabase `observations` for `ROVER_A`. Returns `201`. |
| `GET` | `/api/images/<path:filename>` | — | Serves observation/local image from `uploads/` or downloads it from `synergy-images`. |

---

## 7. ESP32-S3 Hardware and Communication Integration

### Hardware Specification (Rover A)
- **Board:** ESP32-S3 CAM Pro N16R8 (Xtensa dual-core LX7 @ 240 MHz)
- **Memory:** 16 MB Quad-SPI Flash, 8 MB Octal-SPI (OPI) PSRAM
- **Camera Module:** OV2640 CMOS sensor (`XCLK` at 20 MHz)
- **Wi-Fi Mode:** 2.4 GHz 802.11 b/g/n Station (`WIFI_STA`) with modem sleep disabled (`WiFi.setSleep(false)`) for consistent stream throughput, connecting to the laptop's hotspot SSID `SYNERGY_ROVERS` (`192.168.137.0/24`).

### GPIO Pin Assignment (`CAMERA_MODEL_ESP32S3_CAM_PRO`)
| Signal | GPIO | Signal | GPIO |
| :--- | :--- | :--- | :--- |
| `XCLK` | `15` | `Y2` / `Y3` | `11` / `9` |
| `PCLK` | `13` | `Y4` / `Y5` | `8` / `10` |
| `VSYNC` | `6` | `Y6` / `Y7` | `12` / `18` |
| `HREF` | `7` | `Y8` / `Y9` | `17` / `16` |
| `SIOD` (SDA) | `4` | `PWDN` | `-1` |
| `SIOC` (SCL) | `5` | `RESET` | `-1` |

*Alternative pinouts for `CAMERA_MODEL_AI_THINKER_S3` and `CAMERA_MODEL_XIAO_ESP32S3` are also defined in `firmware/esp32_s3_cam_pro/esp32_s3_cam_pro.ino`.*

### ESP32 HTTP Endpoints (Port 80)
| Endpoint | Format | Behavior |
| :--- | :--- | :--- |
| `GET /` | `text/html` | Diagnostic landing page embedding `/stream` and quick links |
| `GET /stream` | `multipart/x-mixed-replace;boundary=frame` | Continuous hardware JPEG stream (`QVGA` 320x240, quality `12`, `fb_count=2` in PSRAM, `CAMERA_GRAB_LATEST`) with per-part `Content-Length` and `X-FPS` headers |
| `GET /photo` | `image/jpeg` | Discards one buffered frame and captures a fresh JPEG frame with `X-FPS` and `X-Rover-Id` headers |
| `GET /status` | `application/json` | Reports `rover_id`, `status`, measured `fps`, `target_fps` (`24`), `frame_size`, `rssi`, `psram_free`, `heap_free`, `total_frames`, `uptime_seconds`, and `ip` |
| `GET /fps` | `application/json` | Lightweight JSON response with `fps`, `target_fps`, and `uptime` |

### Dynamic IP Resolution (`resolve_camera_ip()` in `app.py`)
Because Windows Mobile Hotspot DHCP leases can change across reboots:
1. `resolve_camera_ip()` tests the last known `_cached_camera_ip` and `ROVER_A_CAMERA_IP` (default `192.168.137.44`) on TCP port 80 (`0.5s` timeout).
2. If unreachable, it runs `arp -a -N 192.168.137.1` to discover active devices in `192.168.137.0/24` and probes port 80 until Rover A responds.

---

## 8. Camera Monitoring and Image Handling

- **Continuous Streaming vs. Snapshots:** The Live Camera panel connects `<img id="cameraImg">` directly to `/api/rovers/ROVER_A/camera/stream`. Flask forwards `4096`-byte chunks directly from the ESP32 `esp_http_server` without buffering frames server-side.
- **Pause & Resume:** Clicking **Pause stream** clears the `<img>` source to close the HTTP stream and release ESP32 Wi-Fi/DMA bandwidth; clicking **Resume stream** reconnects cleanly with an automatic 4-second retry loop on `onerror`.
- **On-Demand Snapshot (`Capture snapshot`):** Fetches `/api/rovers/ROVER_A/camera` to verify single-frame JPEG latency without disturbing the active stream.
- **FPS Measurement:** The ESP32 firmware calculates actual achieved frame transmission rate over 1-second rolling windows (`frames_sent_in_window * 1000 / elapsed_ms`) rather than hardcoding 24 FPS, and the dashboard displays this measured rate via `/api/rovers/ROVER_A/camera/status`.
- **JPEG Integrity Check:** When archiving to Supabase (`POST /api/rovers/ROVER_A/camera/archive`), `app.py` verifies both size (`>= 100` bytes) and SOI/EOI markers (`0xFF 0xD8` ... `0xFF 0xD9`) before storing.

---

## 9. Sensor Data Collection and Visualization

- **UI Telemetry Views:** The dashboard includes both an Overview Environmental Summary (`#summaryTemp`, `#summaryHum`) and a dedicated Environmental Monitoring view (`#view-environment`) displaying Temperature (`°C`), Relative Humidity (`%`), Air Quality / Gas (`VOC / Smoke`), Barometric Pressure (`hPa`), and transmission status.
- **No Synthetic Sensor Data:** By design, no fake environmental numbers are generated. All environmental panels currently remain in **`STANDBY (AWAITING PAYLOAD)`** until physical sensors (such as DHT22, BME280, or MQ-2) are wired to Rover A's GPIO expansion bus and `POST /api/telemetry` + the frontend are extended to store and render those fields.
- **Navigation & Localization Canvas:** The Overview map (`#map`) and Navigation map (`#mapLarge`) plot Rover A on a `20x12` indoor grid using `(x, y)` coordinates and `heading` (`0°–360°`).

---

## 10. Rover Status and Task Management

- **Single-Rover Architecture:** `ROVER_A` is the sole active operational rover. Historical `ROVER_B` records in the Supabase `tasks` table are preserved read-only and labeled `Rover B (Archived)` by `GET /api/tasks`.
- **Status Polling:** The frontend polls `/api/status` every `2.5s` and `/api/tasks` every `5s`.
  - *Implementation note:* In `templates/index.html`, `renderFleet()` currently keeps the Rover A dashboard status badge active (`ONLINE`) with fallback display values (`8.2 V`, `X: 4.5, Y: 6.0`, `90°`) when no live telemetry row is returned, whereas `/api/status` strictly returns real rows from the Supabase `telemetry` table. Camera connectivity (`CAMERA CONNECTED` / `CAMERA OFFLINE`) reflects real TCP/HTTP reachability from `/api/rovers/ROVER_A/camera/status` and stream `onload`/`onerror` events.
- **Task Allocation:** Tasks submitted from `#taskForm` are persisted in Supabase `tasks` with `[Zone: <zone>] <notes>` packed into `description` and `assigned_rover = "ROVER_A"`. Clicking **Complete / Reopen** on the Assignment Board toggles the task state locally in the current browser session.

---

## 11. Supabase Database and Storage Integration

### PostgreSQL Tables Used by `app.py`
- `rovers` — Rover registry (`rover_id`, `is_online`, `last_seen`).
- `telemetry` — Position/health history (`rover_id`, `x`, `y`, `heading`, `rover_state`, `battery_voltage`, `created_at`).
- `tasks` — Mission work allocation (`id`, `assigned_rover`, `title`, `description`, `priority`, `status`, `created_at`).
- `observations` — Field hazard reports (`id`, `rover_id`, `category`, `severity`, `x`, `y`, `notes`, `image_path`, `created_at`).
- `camera_snapshots` — Permanent Evidence Library index defined in `migrations/001_create_camera_snapshots.sql`.

### `camera_snapshots` Schema (`migrations/001_create_camera_snapshots.sql`)
- Columns: `id` (identity PK), `rover_id` (FK to `public.rovers(rover_id)` with `ON DELETE RESTRICT`), `filename`, `storage_path` (unique), `captured_at` (`TIMESTAMPTZ`), `content_type` (default `'image/jpeg'`), `file_size`, `notes`, `created_at` (`TIMESTAMPTZ NOT NULL DEFAULT NOW()`).
- Indexes: `(rover_id, captured_at DESC)`, `(captured_at DESC)`, `(created_at DESC)`.
- Security: Row Level Security (`ENABLE ROW LEVEL SECURITY`) is enabled with a policy allowing full access **only** to `service_role` (zero permissions granted to `anon` or `public`).

### Private Storage (`synergy-images`)
- Must remain a **private** Supabase Storage bucket.
- `app.py` uses `SUPABASE_SECRET_KEY` server-side to upload JPEGs, generate 1-hour (`3600s`) signed URLs for UI previews, stream downloads, and execute two-phase deletes.

---

## 12. Environment Configuration

Copy `.env.example` to `.env` in the project root and populate your own Supabase credentials and local network settings. **Never commit `.env` to Git.**

```env
# Supabase Configuration
# Replace these placeholder values with your project credentials in .env
SUPABASE_URL=https://your-project-id.supabase.co
SUPABASE_PUBLISHABLE_KEY=your-publishable-key-here
SUPABASE_SECRET_KEY=your-secret-key-here

# Rover A ESP32-S3 CAM Pro Configuration
ROVER_A_CAMERA_IP=192.168.137.44
CAMERA_TIMEOUT_SECONDS=3.5
```

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `SUPABASE_URL` | Yes | — | Your Supabase project API URL |
| `SUPABASE_PUBLISHABLE_KEY` | Yes | — | Supabase public/anon key (returned by `/api/config/supabase`) |
| `SUPABASE_SECRET_KEY` | Yes | — | Supabase `service_role` secret key (server-side only; never exposed to client) |
| `ROVER_A_CAMERA_IP` | No | `192.168.137.44` | Initial fallback IP for Rover A before ARP auto-discovery |
| `CAMERA_TIMEOUT_SECONDS` | No | `3.5` | HTTP timeout in seconds for `/photo` snapshot requests |

---

## 13. Installation and Dependency Setup

### Prerequisites
- **Python 3.10+**
- **Supabase project** with existing `rovers`, `telemetry`, `tasks`, `observations` tables and a private Storage bucket named `synergy-images`
- **Arduino IDE 2.x** with ESP32 board support (only if flashing Rover A firmware)

### Setup Steps
1. **Clone the repository:**
   ```bash
   git clone https://github.com/harishathithya/Synergy-Dashboard.git
   cd Synergy-Dashboard
   ```

2. **Create and activate a Python virtual environment:**
   - Windows PowerShell:
     ```powershell
     python -m venv venv
     .\venv\Scripts\Activate.ps1
     ```
   - Windows Command Prompt (`cmd`):
     ```bat
     python -m venv venv
     venv\Scripts\activate.bat
     ```
   - Linux / macOS:
     ```bash
     python3 -m venv venv
     source venv/bin/activate
     ```

3. **Install Python dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Apply the Supabase SQL migration:**
   - Open the **Supabase SQL Editor** for your project and execute `migrations/001_create_camera_snapshots.sql`.
   - Ensure the private Storage bucket `synergy-images` exists.

5. **Configure environment variables:**
   - Copy `.env.example` to `.env` and fill in `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, and `SUPABASE_SECRET_KEY`.

6. **(Optional) Flash the ESP32-S3 CAM Pro firmware:**
   - Open `firmware/esp32_s3_cam_pro/esp32_s3_cam_pro.ino` in Arduino IDE.
   - Update `WIFI_SSID` and `WIFI_PASS` to match your hotspot credentials.
   - Configure **Board**: `ESP32S3 Dev Module`, **PSRAM**: `OPI PSRAM`, **Flash Size**: `16MB (128Mb)`, **CPU Frequency**: `240MHz (WiFi)`, **USB CDC On Boot**: `Enabled`. See `firmware/esp32_s3_cam_pro/README.md` for full board settings.

---

## 14. Running the Dashboard Locally

1. **(If using hardware)** Turn on your Windows Mobile Hotspot (`SYNERGY_ROVERS`, gateway `192.168.137.1`) and power on Rover A.
2. Start the Flask backend server from the project root:
   ```bash
   python app.py
   ```
   The server binds to `0.0.0.0:5000` with multi-threaded request handling (`threaded=True`) so concurrent MJPEG streaming and API polling do not block one another.
3. Open the dashboard in your browser:
   - **Local machine:** `http://127.0.0.1:5000`
   - **Hotspot network:** `http://192.168.137.1:5000`

---

## 15. Troubleshooting and Common Errors

| Symptom / Error | Likely Cause | Resolution |
| :--- | :--- | :--- |
| **`CAMERA OFFLINE` or HTTP `504` on stream/photo** | ESP32-S3 is powered off, not connected to `SYNERGY_ROVERS`, or assigned a new DHCP IP. | Verify hotspot is active and ESP32 Serial Monitor shows `[WIFI] Connected successfully!`. Flask checks ARP automatically on `192.168.137.0/24`; restart stream or update `ROVER_A_CAMERA_IP` in `.env`. |
| **`Table 'camera_snapshots' does not exist` (`PGRST205`)** | Migration SQL has not been run in Supabase. | Run `migrations/001_create_camera_snapshots.sql` in the Supabase SQL Editor, then click **Refresh library**. |
| **`Supabase client is not available` (HTTP `503`)** | Missing or invalid `SUPABASE_URL` / `SUPABASE_SECRET_KEY` in `.env`. | Ensure `.env` exists in the project root with valid credentials from your Supabase project settings. |
| **Camera fails initialization (`initCamera` error / low resolution)** | `OPI PSRAM` was disabled in Arduino IDE when flashing N16R8 board. | Select `PSRAM: OPI PSRAM` in Arduino IDE Tools and re-upload `esp32_s3_cam_pro.ino`. |
| **Low MJPEG FPS or stream stuttering** | Weak Wi-Fi RSSI, interference on 2.4 GHz channel, or multiple browser tabs streaming simultaneously. | Keep Rover A within hotspot range (check `/api/rovers/ROVER_A/camera/status` for `rssi`), or pause the stream in inactive tabs. |
| **Task or Evidence queries fail on network** | Windows Firewall blocking port `5000` or no internet access to `*.supabase.co`. | Allow Python through Windows Firewall on private networks and verify outbound HTTPS connectivity to Supabase. |

---

## 16. Current Development Status

### Completed
- [x] Single-rover architecture focused on `ROVER_A` with legacy `ROVER_B` tasks preserved read-only as `Rover B (Archived)`.
- [x] ESP32-S3 CAM Pro N16R8 firmware (`esp32_s3_cam_pro.ino`) with `/stream` MJPEG endpoint, `/photo` snapshot endpoint, `/status` & `/fps` diagnostics, PSRAM double-buffering, and genuine rolling FPS measurement.
- [x] Flask non-buffering MJPEG proxy (`/api/rovers/ROVER_A/camera/stream`), snapshot proxy (`/api/rovers/ROVER_A/camera`), and camera status endpoint.
- [x] Dynamic Windows Mobile Hotspot ARP discovery (`resolve_camera_ip()`) across `192.168.137.0/24`.
- [x] Permanent Evidence Library (`camera_snapshots` + private `synergy-images` bucket) with pagination, search, date filters, signed URLs, full-screen modal preview, attachment download, and two-phase deletion.
- [x] Hardened PostgreSQL migration (`001_create_camera_snapshots.sql`) with `service_role`-only RLS and foreign-key integrity (`ON DELETE RESTRICT`).
- [x] Task creation (`POST /api/tasks`) and listing (`GET /api/tasks`) persisted in Supabase.
- [x] Observation & image upload endpoint (`POST /api/observations`) backed by Supabase Storage and PostgreSQL.

### Partially Implemented
- **Environmental Sensor Telemetry:** Dashboard cards and status tables (`#view-environment`) are implemented in `templates/index.html`, while `POST /api/telemetry` and hardware firmware do not yet transmit or store temperature, humidity, gas, or pressure fields.
- **Hazard Register Persistence:** `POST /api/observations` saves new hazard reports to Supabase, while the dashboard's `#hazardList` only keeps submissions in client-side memory for the active session (no `GET /api/observations` route yet).
- **Task Completion Persistence:** Clicking **Complete / Reopen** on the Assignment Board updates UI state locally, without a `PATCH /api/tasks/<id>` endpoint persisting status updates back to Supabase.
- **Telemetry Offline Representation:** While `/api/status` queries real Supabase `telemetry` rows, the frontend `renderFleet()` helper currently renders Rover A with default fallback coordinates/battery (`8.2 V`, `X: 4.5, Y: 6.0`) rather than showing an offline telemetry state when no row exists.

### Planned
- Physical environmental sensor payload integration and backend/UI telemetry parsing.
- Persistent retrieval of hazard observations (`GET /api/observations`) and task status updates (`PATCH /api/tasks/<id>`).
- Automated ESP32 telemetry reporting loop from Rover A to `/api/telemetry`.

---

## 17. Future Development Roadmap

1. **Environmental Hardware Payload:** Connect DHT22 / BME280 / MQ-2 sensors to Rover A's GPIO expansion header, extend `POST /api/telemetry` and Supabase `telemetry` schema for environmental columns, and wire live charts/cards in `#view-environment`.
2. **Full Two-Way Task & Observation Sync:** Add `PATCH /api/tasks/<id>` and `GET /api/observations` endpoints so task completions and historical hazards persist across browser reloads.
3. **True Telemetry Heartbeat Staleness Check:** Update `renderFleet()` to inspect `updated_at` staleness and display `OFFLINE` / `STALE` accurately when Rover A stops posting telemetry.
4. **Optical Localization / Fiducial Tracking:** Add indoor landmark / ArUco fiducial detection on captured frames to correct Rover A's `(X, Y)` grid odometry drift.
5. **Automated Test Suite in Repository:** Commit a pytest/unittest integration test suite (mocking ESP32 and Supabase responses) for CI regression checks.
