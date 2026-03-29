"""
WireGuard key generation and config helpers.
Used by setup_server.sh and the Flask app.
"""

import subprocess
import ipaddress
from dataclasses import dataclass, field


@dataclass
class WGKeys:
    private_key: str
    public_key: str
    preshared_key: str = ""


def generate_keypair() -> WGKeys:
    priv = subprocess.check_output(["wg", "genkey"]).decode().strip()
    pub = subprocess.check_output(["wg", "pubkey"], input=priv.encode()).decode().strip()
    psk = subprocess.check_output(["wg", "genpsk"]).decode().strip()
    return WGKeys(private_key=priv, public_key=pub, preshared_key=psk)


def server_config(
    server_private_key: str,
    server_address: str,   # e.g. "10.8.0.1/24"
    listen_port: int,
    peers: list[dict],     # [{"public_key": ..., "psk": ..., "allowed_ips": ...}, ...]
    post_up: str = "",
    pre_down: str = "",
) -> str:
    iface = server_address.split("/")[0]
    # Default iptables rules for NAT
    if not post_up:
        post_up = (
            "iptables -A FORWARD -i %i -j ACCEPT; "
            "iptables -A FORWARD -o %i -j ACCEPT; "
            "iptables -t nat -A POSTROUTING -o eth0 -j MASQUERADE"
        )
    if not pre_down:
        pre_down = (
            "iptables -D FORWARD -i %i -j ACCEPT; "
            "iptables -D FORWARD -o %i -j ACCEPT; "
            "iptables -t nat -D POSTROUTING -o eth0 -j MASQUERADE"
        )

    lines = [
        "[Interface]",
        f"PrivateKey = {server_private_key}",
        f"Address = {server_address}",
        f"ListenPort = {listen_port}",
        f"PostUp = {post_up}",
        f"PreDown = {pre_down}",
        "",
    ]

    for p in peers:
        lines += [
            "[Peer]",
            f"PublicKey = {p['public_key']}",
        ]
        if p.get("psk"):
            lines.append(f"PresharedKey = {p['psk']}")
        lines.append(f"AllowedIPs = {p.get('allowed_ips', '0.0.0.0/0, ::/0')}")
        lines.append("")

    return "\n".join(lines)


def client_config(
    client_private_key: str,
    client_address: str,    # e.g. "10.8.0.2/32"
    dns: str,
    server_public_key: str,
    server_endpoint: str,   # e.g. "1.2.3.4:51820"
    psk: str = "",
    allowed_ips: str = "0.0.0.0/0, ::/0",
    keepalive: int = 25,
) -> str:
    lines = [
        "[Interface]",
        f"PrivateKey = {client_private_key}",
        f"Address = {client_address}",
        f"DNS = {dns}",
        "",
        "[Peer]",
        f"PublicKey = {server_public_key}",
    ]
    if psk:
        lines.append(f"PresharedKey = {psk}")
    lines += [
        f"AllowedIPs = {allowed_ips}",
        f"Endpoint = {server_endpoint}",
        f"PersistentKeepalive = {keepalive}",
        "",
    ]
    return "\n".join(lines)


def next_client_ip(base: str, existing: list[str], index: int) -> str:
    """Given base subnet e.g. '10.8.0.0/24', return next available client IP."""
    net = ipaddress.ip_network(base, strict=False)
    hosts = list(net.hosts())
    # Skip .1 (server)
    for h in hosts[1:]:
        ip = str(h)
        if ip not in existing:
            return ip + "/32"
    raise ValueError("No available IPs in subnet")


if __name__ == "__main__":
    import sys
    import json

    if len(sys.argv) > 1 and sys.argv[1] == "keygen":
        keys = generate_keypair()
        print(json.dumps({
            "private_key": keys.private_key,
            "public_key": keys.public_key,
            "preshared_key": keys.preshared_key,
        }, indent=2))
