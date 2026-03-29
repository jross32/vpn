"""
VPN App - WireGuard-based VPN manager with location selection.
"""

import json
import os
import subprocess
import ipaddress
from pathlib import Path
from flask import Flask, render_template, jsonify, request, redirect, url_for, flash
import requests

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-me-in-production")

CONFIG_DIR = Path(os.environ.get("WG_CONFIG_DIR", "/etc/wireguard"))
PEERS_FILE = Path(os.environ.get("PEERS_FILE", "peers.json"))

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_peers() -> dict:
    """Load saved peer configurations from disk."""
    if PEERS_FILE.exists():
        with open(PEERS_FILE) as f:
            return json.load(f)
    return {}


def save_peers(peers: dict) -> None:
    with open(PEERS_FILE, "w") as f:
        json.dump(peers, f, indent=2)


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def active_interface() -> str | None:
    """Return the name of the currently active WireGuard interface, or None."""
    try:
        result = run(["wg", "show", "interfaces"], check=False)
        iface = result.stdout.strip().split()[0] if result.stdout.strip() else None
        return iface
    except FileNotFoundError:
        return None


def get_public_ip() -> dict:
    """Fetch current public IP and geo info."""
    try:
        r = requests.get("https://ipinfo.io/json", timeout=5)
        r.raise_for_status()
        return r.json()
    except Exception:
        return {"ip": "unknown", "city": "unknown", "country": "unknown", "org": "unknown"}


def wg_show() -> dict:
    """Return parsed `wg show` output as a dict."""
    try:
        result = run(["wg", "show"], check=False)
        return {"raw": result.stdout}
    except FileNotFoundError:
        return {"raw": ""}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    iface = active_interface()
    ip_info = get_public_ip()
    peers = load_peers()
    connected_location = None
    if iface:
        for loc_id, peer in peers.items():
            if peer.get("interface") == iface:
                connected_location = loc_id
                break
    return render_template(
        "index.html",
        ip_info=ip_info,
        active_iface=iface,
        connected_location=connected_location,
        wg_status=wg_show(),
    )


@app.route("/locations")
def locations():
    from locations import LOCATIONS
    peers = load_peers()
    iface = active_interface()
    connected_location = None
    if iface:
        for loc_id, peer in peers.items():
            if peer.get("interface") == iface:
                connected_location = loc_id
                break
    return render_template(
        "locations.html",
        locations=LOCATIONS,
        peers=peers,
        connected_location=connected_location,
    )


@app.route("/connect/<location_id>", methods=["POST"])
def connect(location_id: str):
    from locations import LOCATIONS

    if location_id not in LOCATIONS:
        flash(f"Unknown location: {location_id}", "error")
        return redirect(url_for("locations"))

    loc = LOCATIONS[location_id]
    peers = load_peers()

    if location_id not in peers:
        flash("No peer config for that location. Add one first.", "error")
        return redirect(url_for("locations"))

    peer = peers[location_id]
    config_path = CONFIG_DIR / f"{peer['interface']}.conf"

    # Write config if not already on disk
    if not config_path.exists():
        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(peer["config"])
            os.chmod(config_path, 0o600)
        except PermissionError:
            flash("Permission denied writing WireGuard config. Run as root or check WG_CONFIG_DIR.", "error")
            return redirect(url_for("locations"))

    # Disconnect any existing tunnel first
    current = active_interface()
    if current and current != peer["interface"]:
        run(["wg-quick", "down", current], check=False)

    result = run(["wg-quick", "up", peer["interface"]], check=False)
    if result.returncode == 0:
        flash(f"Connected to {loc['city']}, {loc['country']} ({loc['flag']})", "success")
    else:
        flash(f"Failed to connect: {result.stderr.strip() or result.stdout.strip()}", "error")

    return redirect(url_for("index"))


@app.route("/disconnect", methods=["POST"])
def disconnect():
    iface = active_interface()
    if not iface:
        flash("No active VPN connection.", "info")
        return redirect(url_for("index"))

    result = run(["wg-quick", "down", iface], check=False)
    if result.returncode == 0:
        flash("Disconnected.", "success")
    else:
        flash(f"Failed to disconnect: {result.stderr.strip()}", "error")

    return redirect(url_for("index"))


@app.route("/add_peer", methods=["GET", "POST"])
def add_peer():
    from locations import LOCATIONS

    if request.method == "POST":
        location_id = request.form.get("location_id", "").strip()
        interface = request.form.get("interface", "").strip()
        config_text = request.form.get("config", "").strip()

        if not location_id or not interface or not config_text:
            flash("All fields are required.", "error")
            return redirect(url_for("add_peer"))

        if location_id not in LOCATIONS:
            flash("Invalid location selected.", "error")
            return redirect(url_for("add_peer"))

        # Basic validation: must contain [Interface] section
        if "[Interface]" not in config_text:
            flash("Config must contain an [Interface] section.", "error")
            return redirect(url_for("add_peer"))

        peers = load_peers()
        peers[location_id] = {"interface": interface, "config": config_text}
        save_peers(peers)
        flash(f"Peer config saved for {LOCATIONS[location_id]['city']}.", "success")
        return redirect(url_for("locations"))

    from locations import LOCATIONS
    return render_template("add_peer.html", locations=LOCATIONS)


@app.route("/remove_peer/<location_id>", methods=["POST"])
def remove_peer(location_id: str):
    peers = load_peers()
    if location_id in peers:
        iface = peers[location_id].get("interface")
        # Bring down if active
        if iface and active_interface() == iface:
            run(["wg-quick", "down", iface], check=False)
        config_path = CONFIG_DIR / f"{iface}.conf"
        if config_path.exists():
            try:
                config_path.unlink()
            except PermissionError:
                pass
        del peers[location_id]
        save_peers(peers)
        flash("Peer removed.", "success")
    return redirect(url_for("locations"))


@app.route("/api/generate_keys")
def api_generate_keys():
    """Generate a WireGuard keypair server-side and return a ready-to-edit config template."""
    try:
        priv = subprocess.check_output(["wg", "genkey"], stderr=subprocess.DEVNULL).decode().strip()
        pub = subprocess.check_output(["wg", "pubkey"], input=priv.encode(), stderr=subprocess.DEVNULL).decode().strip()
    except (FileNotFoundError, subprocess.CalledProcessError) as e:
        return jsonify({"error": "wg not found — install wireguard-tools on the server"}), 500

    config_template = (
        "[Interface]\n"
        f"PrivateKey = {priv}\n"
        "Address = 10.0.0.2/32\n"
        "DNS = 1.1.1.1\n"
        "\n"
        "[Peer]\n"
        "# Replace with your server's public key\n"
        "PublicKey = <SERVER_PUBLIC_KEY>\n"
        "AllowedIPs = 0.0.0.0/0, ::/0\n"
        "# Replace with your server's IP:port\n"
        "Endpoint = <SERVER_IP>:51820\n"
        "PersistentKeepalive = 25\n"
    )

    return jsonify({
        "private_key": priv,
        "public_key": pub,
        "config": config_template,
    })


@app.route("/api/status")
def api_status():
    iface = active_interface()
    ip_info = get_public_ip()
    return jsonify({"connected": bool(iface), "interface": iface, "ip_info": ip_info})


@app.route("/api/locations")
def api_locations():
    from locations import LOCATIONS
    peers = load_peers()
    result = {}
    for loc_id, loc in LOCATIONS.items():
        result[loc_id] = {**loc, "configured": loc_id in peers}
    return jsonify(result)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
