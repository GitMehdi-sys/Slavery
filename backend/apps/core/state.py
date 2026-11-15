"""
apps/core/state.py — Thread-safe in-memory state, MJPEG cache, and Watchdog.
Ensures zero-latency real-time video streaming, auto-assignment, and watchdog alerts.
"""

import time
import logging
import threading
from pathlib import Path
from collections import defaultdict
from typing import Dict, List, Optional, Any
from django.conf import settings
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

log = logging.getLogger("cctv.state")

cfg = getattr(settings, 'CCTV_CONFIG', {})
HEARTBEAT_TIMEOUT  = cfg.get('HEARTBEAT_TIMEOUT', 10.0)
RECORDING_ENABLED  = cfg.get('RECORDING_ENABLED', False)
RECORDING_DIR      = Path(cfg.get('RECORDING_DIR', 'recordings'))

CPU_HIGH_THRESHOLD  = cfg.get('CPU_HIGH_THRESHOLD', 80.0)
RAM_HIGH_THRESHOLD  = cfg.get('RAM_HIGH_THRESHOLD', 88.0)
FPS_DROP_THRESHOLD  = cfg.get('FPS_DROP_THRESHOLD', 0.5)
NO_FRAME_TIMEOUT    = cfg.get('NO_FRAME_TIMEOUT', 8.0)
COOLDOWN_NODE_CPU   = cfg.get('COOLDOWN_NODE_CPU', 30.0)
COOLDOWN_NODE_RAM   = cfg.get('COOLDOWN_NODE_RAM', 30.0)
COOLDOWN_STREAM     = cfg.get('COOLDOWN_STREAM', 15.0)
COOLDOWN_FPS        = cfg.get('COOLDOWN_FPS', 20.0)
SUMMARY_INTERVAL    = cfg.get('SUMMARY_INTERVAL', 60.0)

if RECORDING_ENABLED:
    RECORDING_DIR.mkdir(parents=True, exist_ok=True)

# ── Global In-Memory Fast State ────────────────────────────────────────────────
_lock = threading.RLock()

nodes:             Dict[str, dict] = {}      # node_id -> node info dict
stream_pool:       Dict[str, Optional[str]] = {} # stream_url -> node_id or None
latest_frames:     Dict[str, bytes] = {}     # "node_id:stream_id" -> jpeg bytes
latest_detections: Dict[str, list] = {}      # "node_id:stream_id" -> list of detections
stream_stats:      Dict[str, dict] = {}      # "node_id:stream_id" -> stats dict
stream_name_cache: Dict[str, str] = {}       # "node_id:stream_id" -> stream filename
alerts:            List[dict] = []           # Last 100 alerts
alert_cooldowns:   Dict[str, float] = {}     # key -> last_alert_time
detection_counts:  Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
last_summary_time: float = time.time()

# ── Alert Helpers ─────────────────────────────────────────────────────────────

def _can_alert(key: str, cooldown: float) -> bool:
    now = time.time()
    with _lock:
        if now - alert_cooldowns.get(key, 0) >= cooldown:
            alert_cooldowns[key] = now
            return True
        return False


def get_stream_name(node_id: str, stream_id: Any) -> str:
    """Return real stream filename for a given node+stream_id."""
    key = f"{node_id}:{stream_id}"
    with _lock:
        assigned = [u for u, nid in stream_pool.items() if nid == node_id]
        try:
            url = assigned[int(stream_id)]
            name = url.replace("\\", "/").replace("\\\\", "/").rstrip("/").split("/")[-1]
            result = name if name else url
            stream_name_cache[key] = result
            return result
        except (IndexError, ValueError, TypeError):
            pass
        return stream_name_cache.get(key, f"stream{stream_id}")


def push_alert(category: str, level: str, title: str,
               message: str, node_id: Optional[str] = None,
               stream_id: Optional[Any] = None, suggestion: Optional[str] = None) -> dict:
    alert = {
        "category":   category,
        "level":      level,
        "title":      title,
        "message":    message,
        "node_id":    node_id,
        "stream_id":  stream_id,
        "suggestion": suggestion,
        "time":       time.strftime("%H:%M:%S"),
        "timestamp":  time.time(),
    }
    with _lock:
        alerts.append(alert)
        if len(alerts) > 100:
            alerts.pop(0)

    log.info(f"[{level.upper()}] {title} — {message}")
    
    # Broadcast to WebSocket channel group for real-time Next.js and Flutter dashboards
    try:
        channel_layer = get_channel_layer()
        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                "dashboard",
                {
                    "type": "alert_message",
                    "data": alert
                }
            )
    except Exception as e:
        log.debug(f"WebSocket broadcast skipped: {e}")

    return alert


def check_node_health(node_id: str, info: dict):
    cpu = info.get("cpu_pct", 0)
    ram = info.get("ram_pct", 0)

    if cpu > CPU_HIGH_THRESHOLD:
        key = f"cpu_high:{node_id}"
        if _can_alert(key, COOLDOWN_NODE_CPU):
            with _lock:
                others = [
                    (nid, n) for nid, n in nodes.items()
                    if nid != node_id and n.get("status") == "online"
                    and n.get("cpu_pct", 100) < 60
                ]
                suggestion = None
                if others:
                    lightest = min(others, key=lambda x: x[1].get("cpu_pct", 100))
                    my_streams = [u for u, nid in stream_pool.items() if nid == node_id]
                    if my_streams:
                        suggestion = f"Consider moving a stream to {lightest[0]} (CPU: {lightest[1].get('cpu_pct',0):.0f}%)"

            push_alert(
                "node_health", "warning",
                f"High CPU on {node_id}",
                f"CPU at {cpu:.0f}% (threshold: {CPU_HIGH_THRESHOLD}%)",
                node_id=node_id,
                suggestion=suggestion,
            )

    if ram > RAM_HIGH_THRESHOLD:
        key = f"ram_high:{node_id}"
        if _can_alert(key, COOLDOWN_NODE_RAM):
            push_alert(
                "node_health", "critical",
                f"High RAM on {node_id}",
                f"RAM at {ram:.0f}% — pipeline may degrade soon",
                node_id=node_id,
                suggestion="Reduce number of streams on this node",
            )


def check_stream_health():
    now = time.time()
    with _lock:
        items = list(stream_pool.items())
        nodes_copy = dict(nodes)

    for url, node_id in items:
        if not node_id:
            continue
        if nodes_copy.get(node_id, {}).get("status") == "offline":
            continue

        assigned = [u for u, nid in items if nid == node_id]
        for stream_id, u in enumerate(assigned):
            if u != url:
                continue

            key = f"{node_id}:{stream_id}"
            s = stream_stats.get(key, {})
            ts = s.get("timestamp", 0)
            fps = s.get("fps", 0)

            if ts > 0 and (now - ts) > NO_FRAME_TIMEOUT:
                ckey = f"no_frame:{key}"
                if _can_alert(ckey, COOLDOWN_STREAM):
                    push_alert(
                        "stream_health", "critical",
                        f"Stream offline: {get_stream_name(node_id, stream_id)}",
                        f"No frames received for {NO_FRAME_TIMEOUT}s on {node_id}",
                        node_id=node_id,
                        stream_id=stream_id,
                        suggestion=f"Check camera/source: {url}",
                    )

            if fps > 0 and fps < 10:
                ckey = f"fps_low:{key}"
                if _can_alert(ckey, COOLDOWN_FPS):
                    push_alert(
                        "performance", "warning",
                        f"Low FPS on {node_id}/{get_stream_name(node_id, stream_id)}",
                        f"FPS dropped to {fps:.1f} on {get_stream_name(node_id, stream_id)} (expected ~25)",
                        node_id=node_id,
                        stream_id=stream_id,
                        suggestion="Node may be overloaded — check CPU usage",
                    )


def check_detection_summary():
    global last_summary_time
    now = time.time()
    if now - last_summary_time < SUMMARY_INTERVAL:
        return
    last_summary_time = now

    with _lock:
        counts_snapshot = {k: dict(v) for k, v in detection_counts.items()}
        detection_counts.clear()

    for key, counts in counts_snapshot.items():
        if not counts:
            continue
        try:
            node_id, stream_id = key.split(":", 1)
        except ValueError:
            continue

        objects = {k: v for k, v in counts.items() if not k.startswith("action_")}
        actions = {k.replace("action_", ""): v for k, v in counts.items() if k.startswith("action_")}

        parts = []
        if objects:
            obj_parts = ", ".join(f"{label}: {cnt}" for label, cnt in
                                  sorted(objects.items(), key=lambda x: -x[1]))
            parts.append(obj_parts)
        if actions:
            act_parts = ", ".join(f"{action}: {cnt}" for action, cnt in
                                  sorted(actions.items(), key=lambda x: -x[1]))
            parts.append(f"Activities: {act_parts}")

        message = " | ".join(parts) if parts else "Activity monitored"

        push_alert(
            "summary", "info",
            f"60s Summary — {node_id}/{get_stream_name(node_id, stream_id)}",
            message,
            node_id=node_id,
            stream_id=stream_id,
        )


def watchdog_tick():
    """Single tick of watchdog health checks."""
    now = time.time()
    with _lock:
        nodes_snapshot = dict(nodes)

    for nid, info in nodes_snapshot.items():
        if now - info.get("last_seen", 0) > HEARTBEAT_TIMEOUT:
            if info.get("status") != "offline":
                with _lock:
                    if nid in nodes:
                        nodes[nid]["status"] = "offline"
                log.warning(f"Node {nid} went offline")
                push_alert(
                    "node_health", "critical",
                    f"Node offline: {nid}",
                    f"No heartbeat received for {HEARTBEAT_TIMEOUT}s",
                    node_id=nid,
                    suggestion="Check network connection or restart edge agent",
                )
        elif info.get("status") == "online":
            check_node_health(nid, info)

    check_stream_health()
    check_detection_summary()


_watchdog_started = False

def start_watchdog():
    """Start background watchdog thread."""
    global _watchdog_started
    if _watchdog_started:
        return
    _watchdog_started = True

    def _loop():
        log.info("CCTV Central Watchdog thread active.")
        while True:
            try:
                watchdog_tick()
            except Exception as e:
                log.error(f"Watchdog error: {e}")
            time.sleep(3.0)

    t = threading.Thread(target=_loop, daemon=True, name="cctv-watchdog")
    t.start()
