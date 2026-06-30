from __future__ import annotations

import logging
import threading
from typing import Any

from flask import Flask, jsonify, render_template, request

from fan_controller import (
    QuietCoolError,
    get_status,
    set_high,
    set_low,
    set_smart_mode,
    turn_off,
)


app = Flask(__name__)

# QuietCool only accepts one BLE connection at a time.
ble_lock = threading.Lock()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


def error_response(message: str, status_code: int = 500):
    return jsonify(
        {
            "success": False,
            "error": message,
        }
    ), status_code


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def api_status():
    try:
        with ble_lock:
            status = get_status()

        return jsonify(
            {
                "success": True,
                "data": status,
            }
        )

    except QuietCoolError as exc:
        app.logger.warning("QuietCool status error: %s", exc)
        return error_response(str(exc), 503)

    except Exception as exc:
        app.logger.exception("Unexpected status error")
        return error_response(str(exc))


@app.post("/api/control")
def api_control():
    payload: dict[str, Any] = request.get_json(silent=True) or {}

    action = str(payload.get("action", "")).lower()
    duration = payload.get("duration_minutes", 120)

    try:
        duration_minutes = int(duration)
    except (TypeError, ValueError):
        return error_response("Invalid duration", 400)

    try:
        with ble_lock:
            if action == "low":
                set_low(duration_minutes)
                message = f"Fan started on low for {duration_minutes} minutes"

            elif action == "high":
                set_high(duration_minutes)
                message = f"Fan started on high for {duration_minutes} minutes"

            elif action == "smart":
                set_smart_mode()
                message = "Fan switched to smart temperature/humidity mode"

            elif action == "off":
                turn_off()
                message = "Fan turned off"

            else:
                return error_response("Unknown control action", 400)

        return jsonify(
            {
                "success": True,
                "message": message,
            }
        )

    except QuietCoolError as exc:
        app.logger.warning("QuietCool control error: %s", exc)
        return error_response(str(exc), 503)

    except Exception as exc:
        app.logger.exception("Unexpected control error")
        return error_response(str(exc))


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=5001,
        debug=False,
        threaded=True,
    )
