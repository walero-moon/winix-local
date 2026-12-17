#!/usr/bin/env python3
"""Prepare an installation bundle, then configure a stock Winix air purifier.

No automatic Wi-Fi switching or router changes.
"""

import argparse
import getpass
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sys
from typing import Optional

from .ca_downloads import ca_download_paths
from .installation import ProvisioningConfig
from .setup_protocol import (
    handshake,
    secret_key,
    encrypted_request,
    read_response,
    decrypt_response,
    server_body,
    wifi_body,
)
from .wire import DeviceIdentity, LEGACY_GROUP, mac_id, validate_group, validate_model

SETUP_TIMEOUT_SECONDS = 10
HANDSHAKE_COMMAND = 1
SERVER_SETTINGS_COMMAND = 2
WIFI_SETTINGS_COMMAND = 4


def validate_hostname(value: str) -> str:
    """Accept a LAN host without a scheme, port or config-file delimiters."""
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", value):
        raise ValueError("Use a LAN IPv4 address or DNS hostname (no scheme or port)")

    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    init_parser = commands.add_parser(
        "init", help="Generate private CA, credentials and broker configuration once"
    )
    init_parser.add_argument("--mac", required=True)
    init_parser.add_argument(
        "--model",
        help="Exact device model; omit to discover it over the purifier setup hotspot",
    )
    init_parser.add_argument(
        "--product-group", help="Product group from identify, e.g. Air06"
    )
    init_parser.add_argument("--setup-host", default="192.168.43.1")
    init_parser.add_argument("--setup-port", type=int, default=47000)
    init_parser.add_argument("--server-host", required=True)
    init_parser.add_argument("--mqtt-host", required=True)
    init_parser.add_argument("--mqtt-port", type=int, default=8883)
    init_parser.add_argument("--http-port", type=int, default=18080)
    init_parser.add_argument("--https-port", type=int, default=18443)
    init_parser.add_argument("--out", type=Path, required=True)
    init_parser.add_argument(
        "--offline-device-ip",
        help="Optional: enable device-only DNS/NTP listeners in HA; requires UDP 53/123 access",
    )

    provision_parser = commands.add_parser(
        "provision",
        help="Send setup over purifier hotspot; password prompted, never logged",
    )
    provision_parser.add_argument(
        "--config",
        type=Path,
        required=True,
        help="Public provision.json exported by init",
    )
    provision_parser.add_argument("--ssid", required=True)
    provision_parser.add_argument(
        "--bssid", required=True, help="Target 2.4 GHz access point BSSID"
    )
    provision_parser.add_argument("--setup-host", default="192.168.43.1")
    provision_parser.add_argument("--setup-port", type=int, default=47000)
    provision_parser.add_argument(
        "--check-only",
        action="store_true",
        help="Identify device without changing its settings",
    )

    setup_parser = commands.add_parser(
        "setup", help="Guided purifier setup; HA and MQTT installation stay manual"
    )
    setup_parser.add_argument(
        "--config", type=Path, help="Existing public provision.json"
    )
    setup_parser.add_argument(
        "--directory", type=Path, help="Private directory for new setup files"
    )
    setup_parser.add_argument(
        "--mac", help="Optional MAC override if automatic discovery is unavailable"
    )
    setup_parser.add_argument("--setup-host", default="192.168.43.1")
    setup_parser.add_argument("--setup-port", type=int, default=47000)
    setup_parser.add_argument(
        "--prepare-only",
        action="store_true",
        help="Prepare certificates/files without changing the purifier",
    )

    identify_parser = commands.add_parser(
        "identify",
        help="Read MAC, model, product group and firmware without changing settings",
    )
    identify_parser.add_argument("--mac", help="Optional full MAC fallback")
    identify_parser.add_argument("--setup-host", default="192.168.43.1")
    identify_parser.add_argument("--setup-port", type=int, default=47000)
    identify_parser.add_argument(
        "--no-prompt",
        action="store_true",
        help="Already connected to the setup hotspot",
    )

    return parser


def initialize_installation(args: argparse.Namespace) -> None:
    """Validate all inputs before generating any private installation files."""
    print(PROVISION_WARNING)
    mac = mac_id(args.mac)
    validate_hostname(args.server_host)
    validate_hostname(args.mqtt_host)

    for port in (args.mqtt_port, args.http_port, args.https_port):
        if not 1024 <= port <= 65535:
            raise ValueError("Use unprivileged listener ports 1024..65535")

    if args.http_port == args.https_port:
        raise ValueError("HTTP and HTTPS ports must differ")

    if args.offline_device_ip:
        ipaddress.IPv4Address(args.server_host)
        ipaddress.IPv4Address(args.offline_device_ip)

    if args.model is None:
        device = discover_device_identity(mac, args.setup_host, args.setup_port)
        model = device.model
        group = device.product_group
        if args.product_group is not None and args.product_group != group:
            raise ValueError("Device product group differs from --product-group")
    else:
        model = validate_model(args.model)
        group = validate_group(
            args.product_group if args.product_group is not None else LEGACY_GROUP
        )

    # Bundle creation is imported here so command parsing stays lightweight.
    from .pki import create_bundle

    create_bundle(
        args.out,
        mac,
        args.server_host,
        args.mqtt_host,
        mqtt_port=args.mqtt_port,
        http_port=args.http_port,
        https_port=args.https_port,
        model=model,
        product_group=group,
    )

    if args.offline_device_ip:
        bundle_path = args.out / "bundle.json"
        config = json.loads(bundle_path.read_text())
        config["offline_device_ip"] = args.offline_device_ip
        bundle_path.write_text(json.dumps(config, indent=2) + "\n")

    print(
        "Private bundle created. Back it up securely; do not regenerate it on upgrades."
    )
    print(
        "Copy bundle to HA /config/winix_local/"
        + mac
        + "/; provision.json alone may be copied to the setup laptop."
    )


def load_provisioning_config(path: Path) -> ProvisioningConfig:
    config: ProvisioningConfig = json.loads(path.read_text())
    mac_id(config["mac"])
    validate_hostname(config["server_host"])
    validate_hostname(config["mqtt_host"])

    validate_model(config["model"])
    validate_group(config.get("product_group", LEGACY_GROUP))

    return config


def verify_device(
    connection: socket.socket,
    key: bytes,
    nonce: bytes,
    expected_model: Optional[str] = None,
) -> DeviceIdentity:
    """Identify the peer before any configuration messages are sent."""
    connection.sendall(handshake(nonce))
    device_identity = decrypt_response(
        read_response(connection), key, HANDSHAKE_COMMAND
    )
    device = DeviceIdentity.parse(device_identity)
    model = device.model

    if expected_model is not None and model != expected_model:
        raise ValueError(
            f"Device model {model!r} does not match installation model {expected_model!r}; "
            "nothing was configured"
        )

    print(f"{model} identity verified.")
    return device


def discover_device_identity(
    mac: str, setup_host: str, setup_port: int
) -> DeviceIdentity:
    """Use the read-only setup handshake to discover the model for a new bundle."""
    nonce = secrets.token_bytes(4)
    key = secret_key(nonce, mac)

    with socket.create_connection(
        (setup_host, setup_port), timeout=SETUP_TIMEOUT_SECONDS
    ) as connection:
        return verify_device(connection, key, nonce)


def configure_servers(
    connection: socket.socket, key: bytes, config: ProvisioningConfig
) -> None:
    """DP0200 must succeed before Wi-Fi credentials change the connection."""
    download_base_url = f"http://{config['server_host']}:{config['http_port']}"
    auth_url = f"https://{config['server_host']}:{config['https_port']}/auth"
    mqtt_ca_path, auth_ca_path = ca_download_paths(config.get("ca_sha256"))

    body = server_body(
        download_base_url + mqtt_ca_path,
        auth_url,
        config["mqtt_host"],
        config["mqtt_port"],
        auth_ca_url=download_base_url + auth_ca_path,
    )
    connection.sendall(encrypted_request(SERVER_SETTINGS_COMMAND, body, key))
    reply = decrypt_response(read_response(connection), key, SERVER_SETTINGS_COMMAND)

    if reply != b"\x00":
        raise ValueError("Server settings rejected; Wi-Fi not sent")


def configure_wifi(connection: socket.socket, key: bytes, credentials: bytes) -> None:
    """DP0400 may close the socket as the purifier joins its target Wi-Fi."""
    connection.sendall(encrypted_request(WIFI_SETTINGS_COMMAND, credentials, key))

    try:
        reply = decrypt_response(read_response(connection), key, WIFI_SETTINGS_COMMAND)
        if not reply or reply[0] != 0:
            raise ValueError("Wi-Fi configuration rejected")
    except (EOFError, OSError):
        print(
            "Setup connection closed during Wi-Fi transition; this is not proof of success."
        )


def provision_device(args: argparse.Namespace) -> None:
    config = load_provisioning_config(args.config)

    # Validate credential structure before changing any server settings.
    credentials = b""
    if not args.check_only:
        print(PROVISION_WARNING)
        password = getpass.getpass("Target Wi-Fi password: ")
        credentials = wifi_body(args.ssid, password, args.bssid)

    apply_configuration(
        config,
        credentials,
        args.setup_host,
        args.setup_port,
        check_only=args.check_only,
    )


PROVISION_WARNING = (
    "Warning: The purifier may keep this CA across Wi-Fi resets and stop accepting "
    "official pairing. Back up the original bundle and signing key. "
    "Have DNS and NTP ready before joining Wi-Fi."
)


def check_product_group(device: DeviceIdentity, config: ProvisioningConfig) -> None:
    if device.product_group != config.get("product_group", LEGACY_GROUP):
        raise ValueError(
            f"Purifier reports {device.product_group}. Check the installation product group "
            "before provisioning. No settings were sent."
        )


def apply_configuration(
    config: ProvisioningConfig,
    credentials: bytes,
    setup_host: str,
    setup_port: int,
    *,
    check_only: bool = False,
) -> None:
    """Verify identity, then send server settings before the Wi-Fi handoff."""
    nonce = secrets.token_bytes(4)
    key = secret_key(nonce, mac_id(config["mac"]))

    with socket.create_connection(
        (setup_host, setup_port), timeout=SETUP_TIMEOUT_SECONDS
    ) as connection:
        device = verify_device(connection, key, nonce, expected_model=config["model"])
        check_product_group(device, config)

        if check_only:
            return

        configure_servers(connection, key, config)
        configure_wifi(connection, key, credentials)

        print(
            "Setup messages sent. Rejoin your normal network and confirm live telemetry in HA."
        )


def main(argv=None) -> None:
    os.umask(0o077)
    args = build_parser().parse_args(argv)

    if args.command in ("setup", "init") or (
        args.command == "provision" and not args.check_only
    ):
        print(
            "WARNING: Hold off on new pairings. Firmware 7596 may keep the first CA "
            "after a Wi-Fi reset, preventing official pairing. Back up your original "
            "installation and do not generate a replacement CA.\n"
            "https://github.com/walero-moon/winix-local/issues/2",
            file=sys.stderr,
        )

    if args.command == "identify":
        from .discovery import identify_device

        if not args.no_prompt:
            input(
                "Put the purifier in pairing mode, join its WINIX SMART Wi-Fi, "
                "then press Enter: "
            )
        mac, device = identify_device(args.setup_host, args.setup_port, mac=args.mac)
        print(
            f"MAC: {mac}\nModel: {device.model}\nProduct group: {device.product_group}"
        )
        print(
            f"Last status: {device.last_status}\nMCU firmware: {device.mcu_version}\nWi-Fi firmware: {device.wifi_version}"
        )
    elif args.command == "init":
        initialize_installation(args)
    elif args.command == "setup":
        from .setup import run_setup

        run_setup(args)
    else:
        provision_device(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        print("Setup failed: " + str(error), file=sys.stderr)
        sys.exit(1)
