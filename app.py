from flask import Flask, jsonify, request, render_template, send_from_directory, Response, make_response, stream_with_context
from flask_cors import CORS
from pathlib import Path
from datetime import datetime, timezone
import sqlite3, json, os, logging, socket, subprocess, re, time, urllib.request, urllib.error, uuid, math
from dotenv import load_dotenv
from supabase import create_client, Client

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

BASE = Path(__file__).resolve().parent
DB = BASE / "synergy.db"
UPLOADS = BASE / "uploads"
UPLOADS.mkdir(exist_ok=True)

# Load environment variables from local .env
load_dotenv(BASE / ".env")

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY")

# Rover A ESP32-S3 CAM Pro Configuration
ROVER_A_CAMERA_IP = os.getenv("ROVER_A_CAMERA_IP", "192.168.137.44")
CAMERA_TIMEOUT_SECONDS = float(os.getenv("CAMERA_TIMEOUT_SECONDS", "3.5"))
_cached_camera_ip = None

def resolve_camera_ip():
    """
    Resolves active IP for Rover A ESP32-S3 CAM Pro.
    Tries configured ROVER_A_CAMERA_IP first, and gracefully probes hotspot ARP table
    if Windows DHCP reassigned an address in 192.168.137.0/24.
    """
    global _cached_camera_ip
    configured = os.getenv("ROVER_A_CAMERA_IP", "192.168.137.44")
    
    candidates = []
    if _cached_camera_ip and _cached_camera_ip not in candidates:
        candidates.append(_cached_camera_ip)
    if configured not in candidates:
        candidates.append(configured)
        
    for ip in candidates:
        try:
            with socket.create_connection((ip, 80), timeout=0.5):
                _cached_camera_ip = ip
                return ip
        except Exception:
            pass

    try:
        out = subprocess.run(["arp", "-a", "-N", "192.168.137.1"], capture_output=True, text=True, timeout=1.5).stdout
        found_ips = re.findall(r"192\.168\.137\.(\d+)", out)
        for last_octet in found_ips:
            if last_octet in ("1", "255"):
                continue
            cand_ip = f"192.168.137.{last_octet}"
            try:
                with socket.create_connection((cand_ip, 80), timeout=0.5):
                    logging.info(f"Rover A camera auto-discovered at {cand_ip}")
                    _cached_camera_ip = cand_ip
                    return cand_ip
            except Exception:
                pass
    except Exception as e:
        logging.debug(f"Hotspot ARP camera discovery notice: {e}")

    return configured

# Initialize Supabase Client
supabase: Client = None
if SUPABASE_URL and SUPABASE_SECRET_KEY:
    try:
        supabase = create_client(SUPABASE_URL, SUPABASE_SECRET_KEY)
        logging.info("Supabase client initialized successfully.")
    except Exception as e:
        logging.error(f"Failed to initialize Supabase client: {e}")

def validate_supabase_config():
    """Validates Supabase configuration without exposing sensitive secret values."""
    missing = []
    if not SUPABASE_URL or "..." in SUPABASE_URL:
        missing.append("SUPABASE_URL")
    if not SUPABASE_PUBLISHABLE_KEY or "..." in SUPABASE_PUBLISHABLE_KEY:
        missing.append("SUPABASE_PUBLISHABLE_KEY")
    if not SUPABASE_SECRET_KEY or "..." in SUPABASE_SECRET_KEY:
        missing.append("SUPABASE_SECRET_KEY")
    if missing:
        return False, f"Supabase configuration incomplete in .env. Missing: {', '.join(missing)}"
    return True, "Supabase configuration valid"

app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
app.jinja_env.auto_reload = True
CORS(app)

@app.after_request
def add_no_cache_headers(response):
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

# --- SQLite Backup Helper (Preserved Intact) ---
def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS telemetry (
          rover_id TEXT PRIMARY KEY, x REAL, y REAL, heading REAL,
          state TEXT, battery REAL, updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS tasks (
          id INTEGER PRIMARY KEY AUTOINCREMENT, rover_id TEXT, name TEXT,
          zone TEXT, priority TEXT, status TEXT, notes TEXT, created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS observations (
          id INTEGER PRIMARY KEY AUTOINCREMENT, rover_id TEXT, category TEXT,
          x REAL, y REAL, severity TEXT, notes TEXT, image_name TEXT,
          created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS camera_snapshots (
          id INTEGER PRIMARY KEY AUTOINCREMENT, rover_id TEXT, filename TEXT,
          storage_path TEXT UNIQUE, captured_at TEXT, content_type TEXT,
          file_size INTEGER, notes TEXT, created_at TEXT
        );
        """)

# --- Primary Application Endpoints ---

@app.get("/")
def home():
    res = make_response(render_template("index.html"))
    res.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    res.headers["Pragma"] = "no-cache"
    res.headers["Expires"] = "0"
    return res

@app.get("/api/config/supabase")
def supabase_public_config():
    valid, message = validate_supabase_config()
    if not valid:
        return jsonify({"configured": False, "error": message}), 503
    # Exposes ONLY URL and publishable key; SUPABASE_SECRET_KEY is never exposed
    return jsonify({
        "configured": True,
        "supabase_url": SUPABASE_URL,
        "supabase_publishable_key": SUPABASE_PUBLISHABLE_KEY
    })

@app.get("/api/status")
def status():
    """
    Returns latest telemetry and status for Rover A.
    Rover A remains OFFLINE unless real telemetry exists in the telemetry table.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503

    try:
        rovers = {}
        res = supabase.table("telemetry") \
            .select("*") \
            .eq("rover_id", "ROVER_A") \
            .order("created_at", desc=True) \
            .limit(1) \
            .execute()
        if res.data and len(res.data) > 0:
            row = res.data[0]
            rovers["ROVER_A"] = {
                "rover_id": "ROVER_A",
                "x": row.get("x"),
                "y": row.get("y"),
                "heading": row.get("heading"),
                "state": row.get("rover_state"),
                "battery": row.get("battery_voltage"),
                "updated_at": row.get("created_at")
            }

        camera_ip = resolve_camera_ip()

        return jsonify({
            "rovers": rovers,
            "active_rover": "ROVER_A",
            "camera_ip": camera_ip,
            "architecture": "single_rover",
            "server_time": datetime.now(timezone.utc).isoformat()
        })
    except Exception as e:
        logging.error(f"Error querying telemetry from Supabase: {e}")
        return jsonify({"error": "Failed to retrieve telemetry status"}), 500

@app.post("/api/telemetry")
def telemetry():
    """
    Ingests authentic telemetry from Rover A ESP32-S3 into Supabase.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503

    data = request.get_json(force=True)
    rover_id = data.get("rover_id", "ROVER_A")
    if rover_id != "ROVER_A":
        return jsonify({
            "error": f"Invalid rover_id '{rover_id}'. This platform operates a single-rover architecture for ROVER_A only."
        }), 400

    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "rover_id": "ROVER_A",
        "x": data.get("x"),
        "y": data.get("y"),
        "heading": data.get("heading"),
        "rover_state": data.get("state"),
        "battery_voltage": data.get("battery"),
        "created_at": now_iso
    }

    try:
        supabase.table("telemetry").insert(record).execute()
        # Update online status in rovers table for ROVER_A
        try:
            supabase.table("rovers").update({
                "is_online": True,
                "last_seen": now_iso
            }).eq("rover_id", "ROVER_A").execute()
        except Exception as re:
            logging.warning(f"Could not update rover status: {re}")
        return jsonify({"ok": True, "rover_id": "ROVER_A"})
    except Exception as e:
        logging.error(f"Failed to record telemetry: {e}")
        return jsonify({"error": "Failed to record telemetry"}), 500

@app.get("/api/tasks")
def get_tasks():
    """
    Retrieves all tasks from Supabase ordered by creation.
    Preserves historical task assignments while clearly indicating active vs archived units.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503

    try:
        res = supabase.table("tasks").select("*").order("id", desc=True).execute()
        tasks = []
        for row in res.data:
            desc = row.get("description") or ""
            zone = ""
            notes = desc
            if desc.startswith("[Zone: ") and "]" in desc:
                zone = desc[7:desc.index("]")]
                notes = desc[desc.index("]") + 1:].strip()
            
            assigned = row.get("assigned_rover") or "ROVER_A"
            rover_display = "Rover B (Archived)" if assigned == "ROVER_B" else "Rover A"

            tasks.append({
                "id": row["id"],
                "rover_id": assigned,
                "rover": rover_display,
                "name": row.get("title") or "",
                "zone": zone,
                "priority": row.get("priority") or "Normal",
                "status": row.get("status") or "Assigned",
                "notes": notes,
                "created_at": row.get("created_at") or ""
            })
        return jsonify(tasks)
    except Exception as e:
        logging.error(f"Error querying tasks from Supabase: {e}")
        return jsonify({"error": "Failed to retrieve tasks"}), 500

@app.post("/api/tasks")
def create_task():
    """
    Allocates a new mission task into Supabase for Rover A.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503

    d = request.get_json(force=True)
    # Single-rover architecture: Rover A is the only active operational rover
    assigned_rover = "ROVER_A"
    zone = d.get("zone", "")
    notes = d.get("notes") or d.get("instructions") or ""
    description = f"[Zone: {zone}] {notes}".strip() if zone else notes
    now_iso = datetime.now(timezone.utc).isoformat()

    task_data = {
        "assigned_rover": assigned_rover,
        "title": d.get("name") or "Search task",
        "description": description,
        "priority": d.get("priority", "Normal"),
        "status": "Assigned",
        "created_at": now_iso
    }

    try:
        res = supabase.table("tasks").insert(task_data).execute()
        task_id = res.data[0]["id"] if res.data else None
        return jsonify({"ok": True, "task_id": task_id}), 201
    except Exception as e:
        logging.error(f"Error creating task in Supabase: {e}")
        return jsonify({"error": "Failed to allocate task"}), 500

@app.post("/api/observations")
def create_observation():
    """
    Records an observation in Supabase and stores snapshot in private storage.
    Single-rover architecture: Rover A is the primary operational unit.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503

    rover_id = "ROVER_A"
    image = request.files.get("image")
    filename = None
    image_url = None

    if image and image.filename:
        safe_name = f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{Path(image.filename).name}"
        image_bytes = image.read()
        # Save local backup copy
        try:
            (UPLOADS / safe_name).write_bytes(image_bytes)
        except Exception as le:
            logging.warning(f"Local backup failed: {le}")

        # Upload to private Supabase storage bucket synergy-images
        try:
            mime = image.content_type or "image/jpeg"
            supabase.storage.from_("synergy-images").upload(
                path=safe_name,
                file=image_bytes,
                file_options={"content-type": mime}
            )
            # Create temporary 1-hour signed URL
            signed = supabase.storage.from_("synergy-images").create_signed_url(safe_name, 3600)
            image_url = signed.get("signedURL") or signed.get("signedUrl")
        except Exception as se:
            logging.error(f"Supabase storage upload error: {se}")
        filename = safe_name

    x_val = request.form.get("x")
    y_val = request.form.get("y")

    obs_data = {
        "rover_id": rover_id,
        "category": request.form.get("category"),
        "severity": request.form.get("severity"),
        "x": float(x_val) if x_val else None,
        "y": float(y_val) if y_val else None,
        "notes": request.form.get("notes"),
        "image_path": filename,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    try:
        res = supabase.table("observations").insert(obs_data).execute()
        obs_id = res.data[0]["id"] if res.data else None
        return jsonify({
            "ok": True,
            "observation_id": obs_id,
            "image": filename,
            "image_url": image_url
        }), 201
    except Exception as e:
        logging.error(f"Error recording observation in Supabase: {e}")
        return jsonify({"error": "Failed to record observation"}), 500

@app.get("/api/images/<path:filename>")
def get_image(filename):
    """
    Securely serves images from local backup or private Supabase storage.
    """
    local_path = UPLOADS / filename
    if local_path.is_file():
        return send_from_directory(UPLOADS, filename)

    if supabase:
        try:
            data = supabase.storage.from_("synergy-images").download(filename)
            return Response(data, mimetype="image/jpeg")
        except Exception as e:
            logging.error(f"Storage image fetch error: {e}")

    return jsonify({"error": "Image not found"}), 404

# --- Rover A ESP32-S3 Live Camera Feed Endpoints ---

@app.get("/api/rovers/ROVER_A/camera")
def rover_a_camera_feed():
    """
    Proxies live JPEG captures from Rover A's ESP32-S3 CAM Pro (/photo endpoint).
    Delivers authentic sequential frames with no-cache headers.
    """
    camera_ip = resolve_camera_ip()
    camera_url = f"http://{camera_ip}/photo"
    req = urllib.request.Request(
        camera_url,
        headers={"User-Agent": "SYNERGY-Platform/1.0", "Connection": "close"}
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=CAMERA_TIMEOUT_SECONDS) as resp:
            if resp.status == 200:
                img_data = resp.read()
                now_iso = datetime.now(timezone.utc).isoformat()
                latency_ms = round((time.time() - t0) * 1000)
                flask_resp = Response(img_data, mimetype="image/jpeg", status=200)
                flask_resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
                flask_resp.headers["Pragma"] = "no-cache"
                flask_resp.headers["Expires"] = "0"
                flask_resp.headers["X-Camera-Rover"] = "ROVER_A"
                flask_resp.headers["X-Camera-IP"] = camera_ip
                flask_resp.headers["X-Camera-Timestamp"] = now_iso
                flask_resp.headers["X-Camera-Latency-Ms"] = str(latency_ms)
                return flask_resp
            else:
                return jsonify({
                    "error": f"Camera returned HTTP {resp.status}",
                    "status": "offline",
                    "camera_ip": camera_ip,
                    "rover_id": "ROVER_A"
                }), 502
    except urllib.error.HTTPError as he:
        logging.warning(f"Rover A camera HTTP error: {he.code} {he.reason}")
        return jsonify({
            "error": f"Camera HTTP error: {he.code}",
            "status": "offline",
            "camera_ip": camera_ip,
            "rover_id": "ROVER_A"
        }), 502
    except (urllib.error.URLError, TimeoutError, socket.timeout) as ue:
        logging.warning(f"Rover A camera unreachable at {camera_url}: {ue}")
        return jsonify({
            "error": "Rover A camera timed out or unreachable",
            "status": "offline",
            "camera_ip": camera_ip,
            "rover_id": "ROVER_A"
        }), 504
    except Exception as e:
        logging.error(f"Rover A camera proxy error: {e}")
        return jsonify({
            "error": f"Camera proxy error: {str(e)}",
            "status": "error",
            "camera_ip": camera_ip,
            "rover_id": "ROVER_A"
        }), 500

@app.get("/api/rovers/ROVER_A/camera/stream")
def rover_a_camera_mjpeg_stream():
    """
    Continuous MJPEG streaming proxy for Rover A ESP32-S3 CAM Pro.
    Forwards multipart/x-mixed-replace stream from http://<camera_ip>/stream
    directly to the browser client without buffering frames in server memory.
    Gracefully handles disconnection, client closes, and network timeouts.
    """
    camera_ip = resolve_camera_ip()
    host = camera_ip.split(":")[0] if ":" in camera_ip else camera_ip
    port = int(camera_ip.split(":")[1]) if ":" in camera_ip else 80
    camera_url = f"http://{camera_ip}/stream"

    # Pre-flight check: Ensure ESP32 camera port is reachable before initiating stream
    try:
        with socket.create_connection((host, port), timeout=0.8):
            pass
    except Exception as se:
        logging.warning(f"Rover A camera not reachable at {host}:{port} for streaming: {se}")
        return jsonify({
            "error": "Rover A camera is offline or unreachable",
            "status": "offline",
            "camera_ip": camera_ip,
            "rover_id": "ROVER_A"
        }), 504

    def generate_stream():
        req = urllib.request.Request(
            camera_url,
            headers={
                "User-Agent": "SYNERGY-Platform/1.0",
                "Accept": "multipart/x-mixed-replace; boundary=frame, image/jpeg, */*"
            }
        )
        upstream = None
        try:
            upstream = urllib.request.urlopen(req, timeout=8.0)
            while True:
                chunk = upstream.read(4096)
                if not chunk:
                    break
                yield chunk
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionResetError, BrokenPipeError) as e:
            logging.info(f"Rover A MJPEG stream connection closed: {e}")
        except GeneratorExit:
            logging.info("Browser client disconnected from MJPEG stream.")
        except Exception as ge:
            logging.warning(f"Rover A MJPEG stream proxy error: {ge}")
        finally:
            if upstream:
                try:
                    upstream.close()
                except Exception:
                    pass

    resp = Response(
        stream_with_context(generate_stream()),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        status=200
    )
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    resp.headers["X-Camera-Rover"] = "ROVER_A"
    resp.headers["X-Camera-IP"] = camera_ip
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp

@app.get("/api/rovers/ROVER_A/camera/status")
def rover_a_camera_status():
    """
    Checks reachability and live metrics of Rover A's ESP32-S3 CAM Pro.
    Returns JSON diagnostic state (including genuine measured FPS, RSSI, and latency).
    """
    camera_ip = resolve_camera_ip()
    status_url = f"http://{camera_ip}/status"
    t0 = time.time()
    
    # Try the rich diagnostics endpoint first
    try:
        req = urllib.request.Request(
            status_url,
            headers={"User-Agent": "SYNERGY-Platform/1.0", "Connection": "close"}
        )
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            latency_ms = round((time.time() - t0) * 1000)
            data = {}
            if resp.status == 200:
                try:
                    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                except Exception:
                    pass
            return jsonify({
                "online": True,
                "status": "online",
                "rover_id": "ROVER_A",
                "camera_ip": camera_ip,
                "stream_endpoint": f"/api/rovers/ROVER_A/camera/stream",
                "photo_endpoint": f"/api/rovers/ROVER_A/camera",
                "latency_ms": latency_ms,
                "fps": data.get("fps"),
                "target_fps": data.get("target_fps", 24),
                "rssi": data.get("rssi"),
                "psram_free": data.get("psram_free"),
                "heap_free": data.get("heap_free"),
                "checked_at": datetime.now(timezone.utc).isoformat()
            })
    except Exception:
        # Fallback to root path ping if /status is not yet available
        try:
            req_root = urllib.request.Request(
                f"http://{camera_ip}/",
                headers={"User-Agent": "SYNERGY-Platform/1.0", "Connection": "close"}
            )
            with urllib.request.urlopen(req_root, timeout=1.2) as resp_root:
                latency_ms = round((time.time() - t0) * 1000)
                return jsonify({
                    "online": resp_root.status == 200,
                    "status": "online" if resp_root.status == 200 else "offline",
                    "rover_id": "ROVER_A",
                    "camera_ip": camera_ip,
                    "stream_endpoint": f"/api/rovers/ROVER_A/camera/stream",
                    "photo_endpoint": f"/api/rovers/ROVER_A/camera",
                    "latency_ms": latency_ms,
                    "fps": None,
                    "checked_at": datetime.now(timezone.utc).isoformat()
                })
        except Exception as e:
            return jsonify({
                "online": False,
                "status": "offline",
                "rover_id": "ROVER_A",
                "camera_ip": camera_ip,
                "stream_endpoint": f"/api/rovers/ROVER_A/camera/stream",
                "photo_endpoint": f"/api/rovers/ROVER_A/camera",
                "fps": 0.0,
                "error": str(e),
                "checked_at": datetime.now(timezone.utc).isoformat()
            }), 200

# --- Permanent SYNERGY Evidence Library Endpoints ---

@app.post("/api/rovers/ROVER_A/camera/archive")
def archive_rover_a_photo():
    """
    Archives a fresh photograph from Rover A:
    1. Fetches a genuine JPEG frame from Rover A (/photo endpoint).
    2. Validates JPEG signature (FF D8 ... FF D9).
    3. Generates unique storage path: ROVER_A/YYYY/MM/DD/ROVER_A_{timestamp}_{uuid}.jpg
    4. Uploads to private Supabase Storage bucket 'synergy-images'.
    5. Saves a local backup copy in uploads/.
    6. Inserts metadata into Supabase table 'camera_snapshots'.
    7. Cleans up Storage object if database insertion fails.
    8. Generates a short-lived signed URL (3600s) and returns metadata.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503

    payload = request.get_json(silent=True) or {}
    notes_text = payload.get("notes") or request.form.get("notes") or ""

    camera_ip = resolve_camera_ip()
    camera_url = f"http://{camera_ip}/photo"
    req = urllib.request.Request(
        camera_url,
        headers={"User-Agent": "SYNERGY-Platform/1.0", "Connection": "close"}
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=CAMERA_TIMEOUT_SECONDS) as resp:
            if resp.status != 200:
                return jsonify({
                    "error": f"Camera returned HTTP {resp.status}",
                    "camera_ip": camera_ip
                }), 502
            img_bytes = resp.read()
    except (urllib.error.URLError, TimeoutError, socket.timeout) as ue:
        logging.warning(f"Rover A camera unreachable during archive: {ue}")
        return jsonify({
            "error": "Rover A camera timed out or unreachable. Check device power and Wi-Fi connection.",
            "camera_ip": camera_ip
        }), 504
    except Exception as e:
        logging.error(f"Failed to fetch photo from camera during archive: {e}")
        return jsonify({"error": f"Camera fetch failed: {str(e)}"}), 500

    # Validate JPEG magic bytes
    if len(img_bytes) < 100 or not (img_bytes.startswith(b"\xff\xd8") and img_bytes.endswith(b"\xff\xd9")):
        return jsonify({"error": "Received invalid or incomplete JPEG from camera"}), 502

    now = datetime.now(timezone.utc)
    captured_at_iso = now.isoformat()
    date_prefix = now.strftime("%Y/%m/%d")
    unique_suffix = uuid.uuid4().hex[:8]
    timestamp_slug = now.strftime("%Y%m%d_%H%M%S")
    filename = f"ROVER_A_{timestamp_slug}_{unique_suffix}.jpg"
    storage_path = f"ROVER_A/{date_prefix}/{filename}"

    # Save local backup copy
    try:
        (UPLOADS / filename).write_bytes(img_bytes)
    except Exception as le:
        logging.warning(f"Local backup copy failed: {le}")

    # Upload to private Supabase Storage
    try:
        supabase.storage.from_("synergy-images").upload(
            path=storage_path,
            file=img_bytes,
            file_options={"content-type": "image/jpeg"}
        )
    except Exception as se:
        logging.error(f"Supabase Storage upload error: {se}")
        return jsonify({"error": f"Failed to upload photograph to Storage: {str(se)}"}), 500

    # Insert metadata record into camera_snapshots
    snapshot_record = {
        "rover_id": "ROVER_A",
        "filename": filename,
        "storage_path": storage_path,
        "captured_at": captured_at_iso,
        "content_type": "image/jpeg",
        "file_size": len(img_bytes),
        "notes": notes_text,
        "created_at": now.isoformat()
    }

    try:
        res = supabase.table("camera_snapshots").insert(snapshot_record).execute()
        if not res.data:
            raise Exception("No data returned from database insert")
        created = res.data[0]
    except Exception as de:
        logging.error(f"Failed to insert snapshot record into Supabase: {de}")
        # Clean up orphaned storage object
        try:
            supabase.storage.from_("synergy-images").remove([storage_path])
            logging.info(f"Cleaned up orphaned storage object at {storage_path}")
        except Exception as ce:
            logging.warning(f"Failed to clean up orphaned storage object: {ce}")

        err_msg = str(de)
        if "PGRST205" in err_msg or "Could not find the table" in err_msg:
            return jsonify({
                "error": "Table 'camera_snapshots' does not exist in Supabase. Please apply migrations/001_create_camera_snapshots.sql in Supabase SQL Editor."
            }), 503
        return jsonify({"error": f"Database insertion failed: {err_msg}"}), 500

    # Generate 1-hour signed URL for immediate preview
    signed_url = None
    try:
        signed = supabase.storage.from_("synergy-images").create_signed_url(storage_path, 3600)
        signed_url = signed.get("signedURL") or signed.get("signedUrl")
    except Exception as ue:
        logging.warning(f"Signed URL creation error: {ue}")

    created["signed_url"] = signed_url
    return jsonify({"ok": True, "snapshot": created}), 201

@app.get("/api/camera-library")
def get_camera_library():
    """
    Retrieves archived photograph records from Supabase with pagination,
    rover filter, date filtering, and search.
    Generates short-lived signed URLs for retrieved photographs.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503

    try:
        page = max(1, int(request.args.get("page", 1)))
        limit = min(50, max(1, int(request.args.get("limit", 12))))
        rover_id = request.args.get("rover_id")
        from_date = request.args.get("from_date")
        to_date = request.args.get("to_date")
        q = request.args.get("q", "").strip()

        start = (page - 1) * limit
        end = start + limit - 1

        query = supabase.table("camera_snapshots").select("*", count="exact")

        if rover_id:
            query = query.eq("rover_id", rover_id)
        if from_date:
            query = query.gte("captured_at", from_date)
        if to_date:
            query = query.lte("captured_at", to_date)
        if q:
            query = query.or_(f"filename.ilike.%{q}%,notes.ilike.%{q}%")

        query = query.order("captured_at", desc=True).range(start, end)
        res = query.execute()

        snapshots = res.data or []
        total = res.count or len(snapshots)

        for snap in snapshots:
            spath = snap.get("storage_path")
            if spath:
                try:
                    signed = supabase.storage.from_("synergy-images").create_signed_url(spath, 3600)
                    snap["signed_url"] = signed.get("signedURL") or signed.get("signedUrl")
                except Exception:
                    snap["signed_url"] = None

        return jsonify({
            "snapshots": snapshots,
            "total": total,
            "page": page,
            "limit": limit,
            "total_pages": math.ceil(total / limit) if total > 0 else 1
        })
    except Exception as e:
        err_msg = str(e)
        if "PGRST205" in err_msg or "Could not find the table" in err_msg:
            return jsonify({
                "error": "Table 'camera_snapshots' does not exist in Supabase. Please apply migrations/001_create_camera_snapshots.sql in Supabase SQL Editor.",
                "snapshots": [],
                "total": 0,
                "page": 1,
                "total_pages": 1
            }), 200
        logging.error(f"Error retrieving camera library: {e}")
        return jsonify({"error": "Failed to retrieve camera library"}), 500

@app.get("/api/camera-library/<int:snapshot_id>")
def get_camera_snapshot(snapshot_id):
    """
    Retrieves metadata and a fresh signed URL for an individual photograph.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503
    try:
        res = supabase.table("camera_snapshots").select("*").eq("id", snapshot_id).execute()
        if not res.data:
            return jsonify({"error": "Snapshot not found"}), 404
        snap = res.data[0]
        spath = snap.get("storage_path")
        if spath:
            try:
                signed = supabase.storage.from_("synergy-images").create_signed_url(spath, 3600)
                snap["signed_url"] = signed.get("signedURL") or signed.get("signedUrl")
            except Exception:
                snap["signed_url"] = None
        return jsonify(snap)
    except Exception as e:
        logging.error(f"Error retrieving snapshot {snapshot_id}: {e}")
        return jsonify({"error": "Failed to retrieve snapshot"}), 500

@app.delete("/api/camera-library/<int:snapshot_id>")
def delete_camera_snapshot(snapshot_id):
    """
    Securely deletes a photograph from both Supabase Storage and PostgreSQL.
    Enforces two-phase deletion:
    1. Removes file from Supabase Storage 'synergy-images'.
    2. Deletes row from PostgreSQL table 'camera_snapshots'.
    If Storage deletion fails, the database record is retained to prevent orphans.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503
    try:
        res = supabase.table("camera_snapshots").select("*").eq("id", snapshot_id).execute()
        if not res.data:
            return jsonify({"error": "Snapshot not found"}), 404
        snap = res.data[0]
        storage_path = snap.get("storage_path")

        # Phase 1: Purge file from private Supabase Storage
        if storage_path:
            try:
                storage_res = supabase.storage.from_("synergy-images").remove([storage_path])
                if isinstance(storage_res, dict) and storage_res.get("error"):
                    raise Exception(storage_res["error"])
            except Exception as se:
                logging.error(f"Storage deletion failed for snapshot {snapshot_id} ({storage_path}): {se}")
                return jsonify({
                    "error": f"Failed to delete photograph from Storage: {str(se)}. Database record retained.",
                    "snapshot_id": snapshot_id
                }), 502

        # Phase 2: Delete database metadata record
        try:
            del_res = supabase.table("camera_snapshots").delete().eq("id", snapshot_id).execute()
            if not del_res.data:
                logging.warning(f"Database delete returned empty data for snapshot {snapshot_id}")
        except Exception as de:
            logging.critical(f"Partial failure: Storage object purged but database deletion failed for snapshot {snapshot_id}: {de}")
            return jsonify({
                "error": f"Storage object was purged, but database record removal failed: {str(de)}. Please retry deletion to clear the dangling metadata record.",
                "snapshot_id": snapshot_id
            }), 500

        # Phase 3: Clean up local disk backup if present
        fname = snap.get("filename")
        if fname and (UPLOADS / fname).is_file():
            try:
                (UPLOADS / fname).unlink()
            except Exception:
                pass

        return jsonify({"ok": True, "deleted_id": snapshot_id})
    except Exception as e:
        logging.error(f"Error during snapshot deletion workflow {snapshot_id}: {e}")
        return jsonify({"error": f"Failed to delete snapshot: {str(e)}"}), 500

@app.get("/api/camera-library/<int:snapshot_id>/download")
def download_camera_snapshot(snapshot_id):
    """
    Serves the genuine saved JPEG photograph as a file download.
    """
    if not supabase:
        return jsonify({"error": "Supabase client is not available"}), 503
    try:
        res = supabase.table("camera_snapshots").select("*").eq("id", snapshot_id).execute()
        if not res.data:
            return jsonify({"error": "Snapshot not found"}), 404
        snap = res.data[0]
        filename = snap.get("filename") or f"snapshot_{snapshot_id}.jpg"
        storage_path = snap.get("storage_path")

        local_file = UPLOADS / filename
        if local_file.is_file():
            data = local_file.read_bytes()
        elif storage_path:
            data = supabase.storage.from_("synergy-images").download(storage_path)
        else:
            return jsonify({"error": "Image data unavailable"}), 404

        resp = Response(data, mimetype="image/jpeg")
        resp.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        resp.headers["Content-Length"] = str(len(data))
        return resp
    except Exception as e:
        logging.error(f"Error downloading snapshot {snapshot_id}: {e}")
        return jsonify({"error": "Failed to download snapshot"}), 500

if __name__ == "__main__":
    init_db()  # Keeps local SQLite schema initialized as backup
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
