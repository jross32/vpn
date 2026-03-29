#!/usr/bin/env bash
# =============================================================================
# setup_server.sh — Automated WireGuard VPN server setup
# Run on a fresh Ubuntu/Debian VPS as root.
#
# Usage:
#   sudo bash setup_server.sh [OPTIONS]
#
# Options:
#   --port PORT        WireGuard listen port (default: 51820)
#   --subnet SUBNET    VPN subnet (default: 10.8.0.0/24)
#   --dns DNS          DNS for clients (default: 1.1.1.1,1.0.0.1)
#   --clients N        Number of client configs to generate (default: 5)
#   --iface IFACE      WAN interface (default: auto-detect)
#   --no-start         Don't start WireGuard after setup
# =============================================================================
set -euo pipefail

# --- Defaults ----------------------------------------------------------------
WG_PORT=51820
WG_SUBNET="10.8.0.0/24"
WG_DNS="1.1.1.1,1.0.0.1"
WG_CLIENTS=5
WG_IFACE=""
WG_START=true
WG_DIR="/etc/wireguard"
OUTPUT_DIR="./vpn-configs"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
info()    { echo -e "${BLUE}[INFO]${NC}  $*"; }
success() { echo -e "${GREEN}[OK]${NC}    $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error()   { echo -e "${RED}[ERR]${NC}   $*"; exit 1; }

# --- Argument parsing --------------------------------------------------------
while [[ $# -gt 0 ]]; do
  case $1 in
    --port)     WG_PORT="$2";    shift 2 ;;
    --subnet)   WG_SUBNET="$2";  shift 2 ;;
    --dns)      WG_DNS="$2";     shift 2 ;;
    --clients)  WG_CLIENTS="$2"; shift 2 ;;
    --iface)    WG_IFACE="$2";   shift 2 ;;
    --no-start) WG_START=false;  shift ;;
    *) error "Unknown argument: $1" ;;
  esac
done

# --- Pre-flight checks -------------------------------------------------------
[[ $EUID -eq 0 ]] || error "Run as root: sudo bash $0"

if [[ -z "$WG_IFACE" ]]; then
  WG_IFACE=$(ip route show default | awk '/default/ {print $5}' | head -1)
  [[ -n "$WG_IFACE" ]] || error "Could not detect WAN interface. Pass --iface <name>"
fi

SERVER_IP=$(curl -sf https://api4.ipify.org || curl -sf https://ifconfig.me || error "Cannot determine public IP")
SERVER_ADDR="${SERVER_IP}:${WG_PORT}"

info "Server public IP : $SERVER_IP"
info "WAN interface    : $WG_IFACE"
info "WireGuard port   : $WG_PORT"
info "VPN subnet       : $WG_SUBNET"
info "Clients to create: $WG_CLIENTS"
echo

# --- Install dependencies ----------------------------------------------------
info "Installing WireGuard..."
if command -v apt-get &>/dev/null; then
  apt-get update -qq
  apt-get install -y -qq wireguard wireguard-tools iptables
elif command -v yum &>/dev/null; then
  yum install -y epel-release
  yum install -y wireguard-tools iptables
elif command -v dnf &>/dev/null; then
  dnf install -y wireguard-tools iptables
else
  error "Unsupported package manager. Install WireGuard manually."
fi
success "WireGuard installed."

# --- Enable IP forwarding ----------------------------------------------------
info "Enabling IP forwarding..."
sysctl -w net.ipv4.ip_forward=1 > /dev/null
sysctl -w net.ipv6.conf.all.forwarding=1 > /dev/null
grep -qxF "net.ipv4.ip_forward=1" /etc/sysctl.conf || echo "net.ipv4.ip_forward=1" >> /etc/sysctl.conf
grep -qxF "net.ipv6.conf.all.forwarding=1" /etc/sysctl.conf || echo "net.ipv6.conf.all.forwarding=1" >> /etc/sysctl.conf
success "IP forwarding enabled."

# --- Generate server keys ----------------------------------------------------
SERVER_PRIV=$(wg genkey)
SERVER_PUB=$(echo "$SERVER_PRIV" | wg pubkey)
SERVER_IP_ADDR=$(echo "$WG_SUBNET" | sed 's|\.0/.*|.1|')

info "Generated server keypair."

# --- Generate client configs --------------------------------------------------
mkdir -p "$OUTPUT_DIR"
mkdir -p "$WG_DIR"
chmod 700 "$WG_DIR"

PEERS_CONF=""
declare -a CLIENT_IPS=()

for i in $(seq 1 "$WG_CLIENTS"); do
  CLIENT_PRIV=$(wg genkey)
  CLIENT_PUB=$(echo "$CLIENT_PRIV" | wg pubkey)
  CLIENT_PSK=$(wg genpsk)
  CLIENT_OCTET=$((i + 1))
  CLIENT_IP="$(echo "$WG_SUBNET" | sed "s|\.0/.*|.${CLIENT_OCTET}|")"
  CLIENT_ADDR="${CLIENT_IP}/32"

  CLIENT_IPS+=("$CLIENT_IP")

  # Append to server peers
  PEERS_CONF+="
[Peer]
# client${i}
PublicKey = ${CLIENT_PUB}
PresharedKey = ${CLIENT_PSK}
AllowedIPs = ${CLIENT_ADDR}
"

  # Write client config
  cat > "${OUTPUT_DIR}/client${i}.conf" <<CONF
[Interface]
PrivateKey = ${CLIENT_PRIV}
Address = ${CLIENT_ADDR}
DNS = ${WG_DNS}

[Peer]
PublicKey = ${SERVER_PUB}
PresharedKey = ${CLIENT_PSK}
AllowedIPs = 0.0.0.0/0, ::/0
Endpoint = ${SERVER_ADDR}
PersistentKeepalive = 25
CONF
  chmod 600 "${OUTPUT_DIR}/client${i}.conf"
  success "Client ${i} config: ${OUTPUT_DIR}/client${i}.conf  (IP: ${CLIENT_IP})"
done

# --- Write server config -----------------------------------------------------
cat > "${WG_DIR}/wg0.conf" <<CONF
[Interface]
PrivateKey = ${SERVER_PRIV}
Address = ${SERVER_IP_ADDR}/24
ListenPort = ${WG_PORT}
PostUp   = iptables -A FORWARD -i %i -j ACCEPT; iptables -A FORWARD -o %i -j ACCEPT; iptables -t nat -A POSTROUTING -o ${WG_IFACE} -j MASQUERADE
PreDown  = iptables -D FORWARD -i %i -j ACCEPT; iptables -D FORWARD -o %i -j ACCEPT; iptables -t nat -D POSTROUTING -o ${WG_IFACE} -j MASQUERADE
${PEERS_CONF}
CONF
chmod 600 "${WG_DIR}/wg0.conf"
success "Server config written to ${WG_DIR}/wg0.conf"

# --- Enable & start WireGuard ------------------------------------------------
systemctl enable wg-quick@wg0
if $WG_START; then
  systemctl start wg-quick@wg0 || systemctl restart wg-quick@wg0
  success "WireGuard started (wg0)."
fi

# --- Open firewall port -------------------------------------------------------
if command -v ufw &>/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow "${WG_PORT}/udp" > /dev/null
  success "UFW: allowed port ${WG_PORT}/udp"
fi

# --- Print summary -----------------------------------------------------------
echo
echo "=================================================================="
echo "  VPN Server Setup Complete!"
echo "=================================================================="
echo "  Server public key : $SERVER_PUB"
echo "  Endpoint          : $SERVER_ADDR"
echo "  Client configs    : $OUTPUT_DIR/"
echo ""
echo "  Copy a client config to your machine and import it into the"
echo "  VPN Manager app via the 'Add Server' page."
echo "=================================================================="
