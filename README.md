# VPN Manager

A fast, reliable WireGuard-based VPN manager with a web UI for choosing your apparent location.

## Features

- **Location picker** — 25+ countries across North America, Europe, Asia Pacific, and more
- **One-click connect/disconnect** — WireGuard tunnels managed via `wg-quick`
- **Real-time IP display** — shows your current public IP and geo info
- **Self-hosted server setup** — automated script to deploy your own VPN server on any VPS
- **BYO configs** — works with any WireGuard-compatible provider (Mullvad, ProtonVPN, etc.)

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
# WireGuard must be installed: apt install wireguard-tools
```

### 2. Run the web UI

```bash
python app.py
# Open http://localhost:5000
```

> **Root required** to bring WireGuard interfaces up/down. Run with `sudo` or configure `sudoers`.

### 3. Add a server config

1. Open **Add Server** in the nav
2. Choose a location (e.g. London, UK)
3. Paste your WireGuard `.conf` file contents
4. Click **Save Configuration**
5. Go to **Locations** and click **Connect**

## Self-Hosted Server Setup

Run on a fresh Ubuntu/Debian VPS:

```bash
sudo bash setup_server.sh --clients 5
```

This will:
- Install WireGuard
- Generate server + client keypairs
- Write `/etc/wireguard/wg0.conf`
- Output `./vpn-configs/client1.conf` … `client5.conf`
- Start the WireGuard service

Copy a client config, import it into the app, and connect.

**Options:**
```
--port PORT       Listen port (default: 51820)
--subnet SUBNET   VPN subnet (default: 10.8.0.0/24)
--dns DNS         Client DNS (default: 1.1.1.1,1.0.0.1)
--clients N       Number of client configs (default: 5)
--iface IFACE     WAN interface (auto-detected)
--no-start        Don't start WireGuard after setup
```

## Environment Variables

| Variable        | Default              | Description                        |
|-----------------|----------------------|------------------------------------|
| `WG_CONFIG_DIR` | `/etc/wireguard`     | Where `.conf` files are written    |
| `PEERS_FILE`    | `peers.json`         | Local peer config store            |
| `SECRET_KEY`    | `change-me-...`      | Flask session secret               |
| `PORT`          | `5000`               | Web UI port                        |
| `DEBUG`         | `false`              | Flask debug mode                   |

## Using a VPN Provider

Any WireGuard-compatible provider works. Just download their `.conf` file and paste it in **Add Server**:

- **Mullvad** — Account → WireGuard configuration → Generate config
- **ProtonVPN** — Downloads → WireGuard configuration
- **IVPN** — Account → WireGuard → Download config

## API

| Endpoint              | Method | Description                          |
|-----------------------|--------|--------------------------------------|
| `/api/status`         | GET    | Connection status + current IP info  |
| `/api/locations`      | GET    | All locations + configured status    |
| `/connect/<id>`       | POST   | Connect to a location                |
| `/disconnect`         | POST   | Disconnect active tunnel             |
