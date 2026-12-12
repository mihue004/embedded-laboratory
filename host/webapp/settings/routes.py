import sys
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "host" / "testbench"))

import device_manager
from device_communication import device_communication
from device_safety import DeviceSafety, DeviceSafetyError

settings_bp = Blueprint("settings", __name__)

device_safety = DeviceSafety(
    device_manager,
    device_communication,
)


@settings_bp.get("/")
def settings_page():
    return render_template("settings.html")


@settings_bp.get("/api/devices")
def devices_api():
    return jsonify(device_manager.get_device_overview())


@settings_bp.get("/api/devices/<device_id>/version")
def get_device_version_api(device_id):
    try:
        version = device_safety.connect_and_verify(device_id)

        return jsonify({
            "success": True,
            "device_id": device_id,
            "version": version,
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    except (RuntimeError, TimeoutError, OSError) as exc:
        return jsonify({"error": str(exc)}), 502


@settings_bp.get("/api/devices/<device_id>/config")
def get_device_config_api(device_id):
    try:
        config = device_safety.read_configuration(device_id)

        return jsonify({
            "success": True,
            "device_id": device_id,
            "config": config,
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    except (RuntimeError, TimeoutError, OSError) as exc:
        return jsonify({"error": str(exc)}), 502


@settings_bp.post("/api/devices/<device_id>/config")
def set_device_config_api(device_id):
    data = request.get_json(silent=True)

    if not isinstance(data, dict) or not isinstance(data.get("config"), dict):
        return jsonify({"error": "A configuration object is required"}), 400

    try:
        config = device_safety.apply_configuration(
            device_id,
            data["config"],
        )

        return jsonify({
            "success": True,
            "device_id": device_id,
            "config": config,
        })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    except (RuntimeError, TimeoutError, OSError) as exc:
        return jsonify({"error": str(exc)}), 502
