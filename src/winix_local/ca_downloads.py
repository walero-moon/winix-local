"""Distinct CA download locations for registration and MQTT trust stores."""

import re


def ca_download_paths(fingerprint: object = None) -> tuple[str, str]:
    """Return MQTT and registration paths, versioned when a CA pin is available."""
    if fingerprint is None:
        return "/mqtt-ca.pem", "/auth-ca.pem"

    if not isinstance(fingerprint, str) or not re.fullmatch(
        r"[a-fA-F0-9]{64}", fingerprint
    ):
        raise ValueError("Invalid CA fingerprint")

    suffix = fingerprint.lower() + ".pem"
    return "/mqtt-ca-" + suffix, "/auth-ca-" + suffix
