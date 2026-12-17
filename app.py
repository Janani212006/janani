import os
import time
from datetime import datetime
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

# In-memory bus route data (simple starter state for EC2 deployment)
ROUTES = [
    {
        "bus_id": "BUS-101",
        "route_name": "Route 101 - Downtown Express",
        "stops": ["Central Station", "City Hall", "Tech Park", "University Gate", "Airport Terminal"],
        "stop_index": 0,
        "eta_minutes": 4,
        "status": "On Time",
    },
    {
        "bus_id": "BUS-204",
        "route_name": "Route 204 - Crosstown Loop",
        "stops": ["North Market", "Civic Center", "General Hospital", "Riverfront", "East Mall"],
        "stop_index": 1,
        "eta_minutes": 7,
        "status": "Delayed",
    },
    {
        "bus_id": "BUS-309",
        "route_name": "Route 309 - Metro Connector",
        "stops": ["West Depot", "Oak Avenue", "Library Square", "Main Plaza", "South Harbor"],
        "stop_index": 2,
        "eta_minutes": 2,
        "status": "Arriving Soon",
    },
]

ALERTS = [
    {
        "id": 1,
        "bus_id": "BUS-204",
        "message": "Minor traffic congestion near Civic Center (+3 min delay).",
        "severity": "warning",
        "timestamp": datetime.utcnow().strftime("%H:%M:%S UTC"),
    }
]

SUBSCRIPTIONS = []
_last_tick = time.time()


def _advance_simulation():
    """Advance bus positions every 5 seconds to simulate live tracking."""
    global _last_tick
    now = time.time()
    if now - _last_tick < 5:
        return
    _last_tick = now

    for bus in ROUTES:
        if bus["eta_minutes"] > 1:
            bus["eta_minutes"] -= 1
        else:
            bus["stop_index"] = (bus["stop_index"] + 1) % len(bus["stops"])
            bus["eta_minutes"] = 5 if bus["status"] != "Delayed" else 8

        if bus["status"] != "Delayed":
            bus["status"] = "Arriving Soon" if bus["eta_minutes"] <= 2 else "On Time"


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    """Health check endpoint for AWS EC2 / Load Balancer."""
    return jsonify({"status": "healthy"}), 200


@app.route("/api/buses", methods=["GET"])
def get_buses():
    _advance_simulation()
    buses_payload = []
    triggered_notifications = []

    for bus in ROUTES:
        stops = bus["stops"]
        idx = bus["stop_index"]
        next_idx = (idx + 1) % len(stops)
        progress = int(((idx + 1) / len(stops)) * 100)

        buses_payload.append({
            "bus_id": bus["bus_id"],
            "route_name": bus["route_name"],
            "current_stop": stops[idx],
            "next_stop": stops[next_idx],
            "eta_minutes": bus["eta_minutes"],
            "status": bus["status"],
            "progress": progress,
        })

        for sub in SUBSCRIPTIONS:
            if sub["bus_id"] == bus["bus_id"] and bus["eta_minutes"] <= sub["threshold_minutes"]:
                triggered_notifications.append(
                    f"Alert for {sub['contact']}: {bus['bus_id']} is {bus['eta_minutes']} min away from {stops[next_idx]}!"
                )

    return jsonify({
        "buses": buses_payload,
        "alerts": ALERTS[-10:][::-1],
        "notifications": triggered_notifications,
        "updated_at": datetime.utcnow().strftime("%H:%M:%S UTC"),
    })


@app.route("/api/alerts", methods=["POST"])
def create_alert():
    data = request.get_json(silent=True) or {}
    bus_id = data.get("bus_id", "").strip()
    message = data.get("message", "").strip()
    severity = data.get("severity", "warning").strip()

    if not bus_id or not message:
        return jsonify({"error": "bus_id and message are required"}), 400

    for bus in ROUTES:
        if bus["bus_id"] == bus_id and severity == "danger":
            bus["status"] = "Delayed"
            bus["eta_minutes"] += 3

    alert = {
        "id": len(ALERTS) + 1,
        "bus_id": bus_id,
        "message": message,
        "severity": severity,
        "timestamp": datetime.utcnow().strftime("%H:%M:%S UTC"),
    }
    ALERTS.append(alert)
    return jsonify(alert), 201


@app.route("/api/subscribe", methods=["POST"])
def subscribe_alert():
    data = request.get_json(silent=True) or {}
    bus_id = data.get("bus_id", "").strip()
    contact = data.get("contact", "").strip()
    try:
        threshold = int(data.get("threshold_minutes", 3))
    except (TypeError, ValueError):
        return jsonify({"error": "threshold_minutes must be a valid integer"}), 400

    if not bus_id or not contact:
        return jsonify({"error": "bus_id and contact are required"}), 400

    subscription = {
        "bus_id": bus_id,
        "contact": contact,
        "threshold_minutes": max(1, threshold),
    }
    SUBSCRIPTIONS.append(subscription)
    return jsonify({"message": "Subscribed successfully", "subscription": subscription}), 201


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
