/**
 * ============================================================================
 * SYNERGY OPERATIONS PLATFORM — ROVER A CAMERA FIRMWARE
 * Hardware: ESP32-S3 CAM Pro N16R8 (16MB Flash, 8MB Octal PSRAM, OV2640)
 * Mode: Continuous Live MJPEG Video Streaming + On-Demand JPEG Snapshots
 * Network: Wi-Fi Station (STA) connected to SYNERGY_ROVERS hotspot
 * Endpoints:
 *   GET /        - Rover A diagnostic landing page with live preview
 *   GET /stream  - High-performance continuous MJPEG live video stream
 *   GET /photo   - Single authentic JPEG capture for Evidence Library
 *   GET /status  - Real-time hardware diagnostics (JSON: FPS, RSSI, PSRAM)
 *   GET /fps     - Dedicated FPS metrics endpoint (JSON)
 * ============================================================================
 */

#include "esp_camera.h"
#include <WiFi.h>
#include "esp_timer.h"
#include "esp_http_server.h"

// ============================================================================
// 1. WI-FI CREDENTIALS
// ============================================================================
// Station mode: connects to the SYNERGY_ROVERS Windows hotspot (192.168.137.1)
const char* WIFI_SSID = "SYNERGY_ROVERS";
const char* WIFI_PASS = "synergy2026"; // Update if your hotspot password differs

// Rover Identifier
const char* ROVER_ID = "ROVER_A";

// ============================================================================
// 2. CAMERA HARDWARE PIN MAPPING
// Select your board variant below (Default: ESP32-S3 CAM Pro / Freenove / Generic S3)
// ============================================================================
#define CAMERA_MODEL_ESP32S3_CAM_PRO 1

#if defined(CAMERA_MODEL_ESP32S3_CAM_PRO)
  // Standard ESP32-S3 CAM Pro / Freenove / S3-WROOM-1 N16R8 pinout
  #define PWDN_GPIO_NUM     -1
  #define RESET_GPIO_NUM    -1
  #define XCLK_GPIO_NUM     15
  #define SIOD_GPIO_NUM      4
  #define SIOC_GPIO_NUM      5

  #define Y9_GPIO_NUM       16
  #define Y8_GPIO_NUM       17
  #define Y7_GPIO_NUM       18
  #define Y6_GPIO_NUM       12
  #define Y5_GPIO_NUM       10
  #define Y4_GPIO_NUM        8
  #define Y3_GPIO_NUM        9
  #define Y2_GPIO_NUM       11
  #define VSYNC_GPIO_NUM     6
  #define HREF_GPIO_NUM      7
  #define PCLK_GPIO_NUM     13

#elif defined(CAMERA_MODEL_AI_THINKER_S3)
  // Ai-Thinker ESP32-S3-CAM pinout
  #define PWDN_GPIO_NUM     -1
  #define RESET_GPIO_NUM    -1
  #define XCLK_GPIO_NUM     10
  #define SIOD_GPIO_NUM     21
  #define SIOC_GPIO_NUM     14

  #define Y9_GPIO_NUM       11
  #define Y8_GPIO_NUM        9
  #define Y7_GPIO_NUM        8
  #define Y6_GPIO_NUM        6
  #define Y5_GPIO_NUM        4
  #define Y4_GPIO_NUM        2
  #define Y3_GPIO_NUM        3
  #define Y2_GPIO_NUM        5
  #define VSYNC_GPIO_NUM    13
  #define HREF_GPIO_NUM     12
  #define PCLK_GPIO_NUM     18

#elif defined(CAMERA_MODEL_XIAO_ESP32S3)
  // Seeed Studio XIAO ESP32S3 Sense pinout
  #define PWDN_GPIO_NUM     -1
  #define RESET_GPIO_NUM    -1
  #define XCLK_GPIO_NUM     10
  #define SIOD_GPIO_NUM     40
  #define SIOC_GPIO_NUM     39

  #define Y9_GPIO_NUM       48
  #define Y8_GPIO_NUM       11
  #define Y7_GPIO_NUM       12
  #define Y6_GPIO_NUM       14
  #define Y5_GPIO_NUM       16
  #define Y4_GPIO_NUM       18
  #define Y3_GPIO_NUM       17
  #define Y2_GPIO_NUM       15
  #define VSYNC_GPIO_NUM    38
  #define HREF_GPIO_NUM     47
  #define PCLK_GPIO_NUM     13
#endif

// ============================================================================
// 3. MJPEG STREAM DEFINITIONS & BOUNDARY
// ============================================================================
#define PART_BOUNDARY "frame"
static const char* _STREAM_CONTENT_TYPE = "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char* _STREAM_BOUNDARY = "\r\n--" PART_BOUNDARY "\r\n";
static const char* _STREAM_PART = "Content-Type: image/jpeg\r\nContent-Length: %u\r\nX-FPS: %.1f\r\n\r\n";

// HTTP Server Handle
httpd_handle_t camera_httpd = NULL;

// Real measured FPS tracking
static volatile float current_measured_fps = 0.0f;
static unsigned long fps_window_start_ms = 0;
static unsigned long frames_sent_in_window = 0;
static unsigned long total_frames_sent = 0;

// ============================================================================
// 4. CAMERA INITIALIZATION
// ============================================================================
esp_err_t initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;
  config.pin_d0       = Y2_GPIO_NUM;
  config.pin_d1       = Y3_GPIO_NUM;
  config.pin_d2       = Y4_GPIO_NUM;
  config.pin_d3       = Y5_GPIO_NUM;
  config.pin_d4       = Y6_GPIO_NUM;
  config.pin_d5       = Y7_GPIO_NUM;
  config.pin_d6       = Y8_GPIO_NUM;
  config.pin_d7       = Y9_GPIO_NUM;
  config.pin_xclk     = XCLK_GPIO_NUM;
  config.pin_pclk     = PCLK_GPIO_NUM;
  config.pin_vsync    = VSYNC_GPIO_NUM;
  config.pin_href     = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn     = PWDN_GPIO_NUM;
  config.pin_reset    = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;             // 20MHz clock for full sensor throughput

  // Resolution and format tuning:
  // QVGA (320x240) provides the optimal balance of resolution, Wi-Fi bandwidth,
  // and sustained 20-25+ FPS frame rate without DMA starvation.
  config.frame_size   = FRAMESIZE_QVGA;
  config.pixel_format = PIXFORMAT_JPEG;       // Native hardware JPEG from OV2640
  config.grab_mode    = CAMERA_GRAB_LATEST;   // Drop stale buffer, always grab latest real-time frame
  config.fb_location  = CAMERA_FB_IN_PSRAM;   // Allocate frame buffers in 8MB Octal PSRAM

  if (psramFound()) {
    config.jpeg_quality = 12;                 // 10-12: High visual quality at low byte size (~6-12KB/frame)
    config.fb_count     = 2;                  // Double-buffering: DMA captures next while Wi-Fi sends current
    Serial.println("[CAMERA] 8MB PSRAM detected: Double-buffering enabled (fb_count=2, quality=12)");
  } else {
    config.jpeg_quality = 14;
    config.fb_count     = 1;
    config.frame_size   = FRAMESIZE_QQVGA;
    Serial.println("[CAMERA] WARNING: PSRAM not found! Reduced frame size to QQVGA.");
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[CAMERA] Initialization failed with error 0x%x\n", err);
    return err;
  }

  // Sensor adjustments for clean indoor/outdoor rover robotics lighting
  sensor_t *s = esp_camera_sensor_get();
  if (s != NULL) {
    s->set_brightness(s, 1);     // -2 to 2
    s->set_contrast(s, 0);       // -2 to 2
    s->set_saturation(s, 0);     // -2 to 2
    s->set_whitebal(s, 1);       // 0 = disable, 1 = enable
    s->set_awb_gain(s, 1);       // 0 = disable, 1 = enable
    s->set_wb_mode(s, 0);        // 0 to 4 - 0: Auto
    s->set_vflip(s, 0);          // Flip if mounted upside down (1 to flip)
    s->set_hmirror(s, 0);        // Mirror if required (1 to mirror)
  }

  Serial.println("[CAMERA] OV2640 hardware sensor initialized successfully.");
  return ESP_OK;
}

// ============================================================================
// 5. HTTP HANDLER: CONTINUOUS LIVE MJPEG STREAM (/stream)
// ============================================================================
static esp_err_t stream_handler(httpd_req_t *req) {
  camera_fb_t *fb = NULL;
  esp_err_t res = ESP_OK;
  char part_buf[128];

  // Set multipart/x-mixed-replace response headers
  res = httpd_resp_set_type(req, _STREAM_CONTENT_TYPE);
  if (res != ESP_OK) {
    return res;
  }

  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "Cache-Control", "no-cache, no-store, must-revalidate");
  httpd_resp_set_hdr(req, "X-Rover-Id", ROVER_ID);

  Serial.println("[STREAM] Client connected to live MJPEG stream.");
  fps_window_start_ms = millis();
  frames_sent_in_window = 0;

  while (true) {
    // Acquire the latest available hardware frame
    fb = esp_camera_fb_get();
    if (!fb) {
      Serial.println("[STREAM] Camera frame acquisition failed, retrying...");
      delay(5);
      continue;
    }

    // Measure rolling FPS every 1000ms
    frames_sent_in_window++;
    total_frames_sent++;
    unsigned long now = millis();
    unsigned long elapsed = now - fps_window_start_ms;
    if (elapsed >= 1000) {
      current_measured_fps = ((float)frames_sent_in_window * 1000.0f) / (float)elapsed;
      frames_sent_in_window = 0;
      fps_window_start_ms = now;
    }

    // 1. Send frame boundary
    res = httpd_resp_send_chunk(req, _STREAM_BOUNDARY, strlen(_STREAM_BOUNDARY));
    if (res != ESP_OK) {
      esp_camera_fb_return(fb);
      break;
    }

    // 2. Send JPEG header (Content-Type, Content-Length, X-FPS)
    size_t hlen = snprintf(part_buf, sizeof(part_buf), _STREAM_PART, (unsigned int)fb->len, current_measured_fps);
    res = httpd_resp_send_chunk(req, part_buf, hlen);
    if (res != ESP_OK) {
      esp_camera_fb_return(fb);
      break;
    }

    // 3. Send JPEG payload
    res = httpd_resp_send_chunk(req, (const char *)fb->buf, fb->len);
    esp_camera_fb_return(fb);
    fb = NULL;

    if (res != ESP_OK) {
      // Client disconnected or pipe broke
      break;
    }

    // Yield CPU to prevent Wi-Fi stack and FreeRTOS task starvation
    taskYIELD();
  }

  Serial.println("[STREAM] Client disconnected from live MJPEG stream.");
  return res;
}

// ============================================================================
// 6. HTTP HANDLER: SINGLE ON-DEMAND SNAPSHOT (/photo)
// ============================================================================
static esp_err_t photo_handler(httpd_req_t *req) {
  camera_fb_t *fb = NULL;
  esp_err_t res = ESP_OK;

  // Flush buffer to get pristine latest frame
  fb = esp_camera_fb_get();
  if (fb) {
    esp_camera_fb_return(fb);
  }
  fb = esp_camera_fb_get();
  if (!fb) {
    Serial.println("[PHOTO] Capture failed!");
    httpd_resp_send_500(req);
    return ESP_FAIL;
  }

  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "Content-Disposition", "inline; filename=capture.jpg");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "Cache-Control", "no-cache, no-store, must-revalidate");
  httpd_resp_set_hdr(req, "X-Rover-Id", ROVER_ID);

  char fps_hdr[16];
  snprintf(fps_hdr, sizeof(fps_hdr), "%.1f", current_measured_fps);
  httpd_resp_set_hdr(req, "X-FPS", fps_hdr);

  res = httpd_resp_send(req, (const char *)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  return res;
}

// ============================================================================
// 7. HTTP HANDLER: HARDWARE STATUS JSON (/status)
// ============================================================================
static esp_err_t status_handler(httpd_req_t *req) {
  char json_buf[384];
  int rssi = WiFi.RSSI();
  uint32_t free_psram = ESP.getFreePsram();
  uint32_t free_heap  = ESP.getFreeHeap();
  uint32_t uptime_sec = millis() / 1000;

  snprintf(json_buf, sizeof(json_buf),
    "{"
      "\"rover_id\":\"%s\","
      "\"status\":\"online\","
      "\"fps\":%.1f,"
      "\"target_fps\":24,"
      "\"frame_size\":\"QVGA (320x240)\","
      "\"rssi\":%d,"
      "\"psram_free\":%u,"
      "\"heap_free\":%u,"
      "\"total_frames\":%lu,"
      "\"uptime_seconds\":%u,"
      "\"ip\":\"%s\""
    "}",
    ROVER_ID, current_measured_fps, rssi, (unsigned int)free_psram,
    (unsigned int)free_heap, total_frames_sent, (unsigned int)uptime_sec,
    WiFi.localIP().toString().c_str()
  );

  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  httpd_resp_set_hdr(req, "Cache-Control", "no-cache");
  return httpd_resp_send(req, json_buf, strlen(json_buf));
}

// ============================================================================
// 8. HTTP HANDLER: FPS METRICS JSON (/fps)
// ============================================================================
static esp_err_t fps_handler(httpd_req_t *req) {
  char json_buf[128];
  snprintf(json_buf, sizeof(json_buf),
    "{\"rover_id\":\"%s\",\"fps\":%.1f,\"target_fps\":24,\"uptime\":%u}",
    ROVER_ID, current_measured_fps, (unsigned int)(millis() / 1000)
  );

  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  return httpd_resp_send(req, json_buf, strlen(json_buf));
}

// ============================================================================
// 9. HTTP HANDLER: LANDING PAGE (/)
// ============================================================================
static esp_err_t index_handler(httpd_req_t *req) {
  const char* html =
    "<!DOCTYPE html><html><head><meta charset='utf-8'><title>SYNERGY Rover A Camera</title>"
    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
    "<style>"
    "body{margin:0;font-family:system-ui,-apple-system,sans-serif;background:#05090f;color:#e6edf3;display:flex;flex-direction:column;align-items:center;padding:20px}"
    ".card{background:#0d1522;border:1px solid #1f2c3f;border-radius:12px;padding:24px;max-width:680px;width:100%;box-shadow:0 8px 24px rgba(0,0,0,0.5)}"
    "h1{margin:0 0 8px;font-size:22px;color:#38bdf8;display:flex;align-items:center;gap:10px}"
    ".badge{background:#0e4429;color:#3fb950;border:1px solid #238636;padding:3px 10px;border-radius:12px;font-size:12px;font-weight:700}"
    "p{color:#8b949e;font-size:13px;margin:4px 0 16px}"
    ".stream-box{background:#000;border:1px solid #1f2c3f;border-radius:8px;overflow:hidden;display:flex;justify-content:center;align-items:center;min-height:240px}"
    "img{width:100%;max-width:640px;height:auto;display:block}"
    ".links{margin-top:18px;display:flex;gap:10px;flex-wrap:wrap}"
    "a{background:#162235;color:#38bdf8;text-decoration:none;padding:8px 14px;border-radius:6px;font-size:12px;font-weight:600;border:1px solid #1f2c3f}"
    "a:hover{background:#1f314d}"
    "</style></head><body>"
    "<div class='card'>"
    "<h1>SYNERGY Rover A <span class='badge'>MJPEG 24 FPS LIVE</span></h1>"
    "<p>ESP32-S3 CAM Pro N16R8 · Direct Camera HTTP Interface</p>"
    "<div class='stream-box'><img src='/stream' alt='Rover A Live Stream'></div>"
    "<div class='links'>"
    "<a href='/stream' target='_blank'>▶ Open Raw MJPEG Stream</a>"
    "<a href='/photo' target='_blank'>📷 Capture Snapshot</a>"
    "<a href='/status' target='_blank'>📊 Hardware Status (JSON)</a>"
    "<a href='/fps' target='_blank'>⚡ FPS Metrics</a>"
    "</div></div></body></html>";

  httpd_resp_set_type(req, "text/html");
  return httpd_resp_send(req, html, strlen(html));
}

// ============================================================================
// 10. HTTP SERVER INITIALIZATION
// ============================================================================
void startCameraServer() {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  config.server_port = 80;
  config.max_uri_handlers = 8;
  config.stack_size = 8192; // Ensure sufficient stack for chunked transfers

  httpd_uri_t stream_uri = {
    .uri       = "/stream",
    .method    = HTTP_GET,
    .handler   = stream_handler,
    .user_ctx  = NULL
  };

  httpd_uri_t photo_uri = {
    .uri       = "/photo",
    .method    = HTTP_GET,
    .handler   = photo_handler,
    .user_ctx  = NULL
  };

  httpd_uri_t status_uri = {
    .uri       = "/status",
    .method    = HTTP_GET,
    .handler   = status_handler,
    .user_ctx  = NULL
  };

  httpd_uri_t fps_uri = {
    .uri       = "/fps",
    .method    = HTTP_GET,
    .handler   = fps_handler,
    .user_ctx  = NULL
  };

  httpd_uri_t index_uri = {
    .uri       = "/",
    .method    = HTTP_GET,
    .handler   = index_handler,
    .user_ctx  = NULL
  };

  if (httpd_start(&camera_httpd, &config) == ESP_OK) {
    httpd_register_uri_handler(camera_httpd, &stream_uri);
    httpd_register_uri_handler(camera_httpd, &photo_uri);
    httpd_register_uri_handler(camera_httpd, &status_uri);
    httpd_register_uri_handler(camera_httpd, &fps_uri);
    httpd_register_uri_handler(camera_httpd, &index_uri);
    Serial.println("[SERVER] Camera HTTP Server listening on port 80.");
  } else {
    Serial.println("[SERVER] ERROR: Failed to start Camera HTTP Server!");
  }
}

// ============================================================================
// 11. SETUP & MAIN LOOP
// ============================================================================
void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println("\n\n========================================================");
  Serial.println("  SYNERGY OPERATIONS PLATFORM — ROVER A CAMERA BOOT");
  Serial.println("========================================================");

  // Initialize camera hardware
  if (initCamera() != ESP_OK) {
    Serial.println("[FATAL] Camera hardware initialization failed! Halting.");
    while (true) {
      delay(1000);
    }
  }

  // Connect to Wi-Fi in Station Mode
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false); // Disable Wi-Fi modem sleep for consistent low-latency streaming
  WiFi.begin(WIFI_SSID, WIFI_PASS);

  Serial.printf("[WIFI] Connecting to hotspot '%s'...", WIFI_SSID);
  int attempts = 0;
  while (WiFi.status() != WL_CONNECTED && attempts < 30) {
    delay(500);
    Serial.print(".");
    attempts++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\n[WIFI] Connected successfully!");
    Serial.printf("[WIFI] Rover A IP Address : %s\n", WiFi.localIP().toString().c_str());
    Serial.printf("[WIFI] Hotspot Gateway    : %s\n", WiFi.gatewayIP().toString().c_str());
    Serial.printf("[WIFI] Signal Strength    : %d dBm\n", WiFi.RSSI());
    Serial.printf("[WIFI] Stream Endpoint    : http://%s/stream\n", WiFi.localIP().toString().c_str());
    Serial.printf("[WIFI] Photo Endpoint     : http://%s/photo\n", WiFi.localIP().toString().c_str());
    Serial.printf("[WIFI] Diagnostics        : http://%s/status\n", WiFi.localIP().toString().c_str());
  } else {
    Serial.println("\n[WIFI] Connection timed out! Please verify hotspot is active.");
  }

  // Start HTTP Server
  startCameraServer();
  Serial.println("========================================================");
  Serial.println("  ROVER A LIVE CAMERA STREAMING READY");
  Serial.println("========================================================\n");
}

void loop() {
  // Check Wi-Fi connection health and auto-reconnect if hotspot drops
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WIFI] Disconnected! Attempting reconnection...");
    WiFi.reconnect();
    delay(5000);
  }

  // esp_http_server runs asynchronously in its own FreeRTOS task,
  // leaving the main loop free for telemetry or watchdog management.
  delay(1000);
}
