"""Validated shared air-purifier messages, scoped to the device model."""

from dataclasses import dataclass
import json
import re
from datetime import datetime, timezone
from typing import Mapping, Union

# Bundles created before product group discovery always used Air01.
LEGACY_GROUP = "Air01"
SLEEP_MODELS = {"5510_US", "5520_US"}


def validate_group(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", value
    ):
        raise ValueError("Expected a single ASCII product group")
    return value


@dataclass(frozen=True)
class DeviceIdentity:
    model: str
    product_group: str
    last_status: int
    mcu_version: str
    wifi_version: str

    @classmethod
    def parse(cls, data: bytes) -> "DeviceIdentity":
        """Decode the five fixed-width fields of the GEN2 DP0101 response."""
        if len(data) != 81:
            raise ValueError("Expected the 81-byte GEN2 device identity")

        def field(start: int, end: int) -> str:
            value = data[start:end].split(bytes(1), 1)[0].decode("ascii")
            if not value.isprintable():
                raise ValueError("Invalid device identity field")
            return value

        return cls(
            validate_model(field(0, 16)),
            validate_group(field(16, 48)),
            data[48],
            field(49, 65),
            field(65, 81),
        )


# Preserve the incoming payload length limit for both text and byte messages.
MAX_TELEMETRY_LENGTH = 65536
ALLOWED = {
    "A02": {"0", "1"},
    "A03": {"01", "02"},
    "A04": {"01", "02", "03", "05"},
    "A07": {"0", "1"},
}


def validate_model(value: str) -> str:
    """Keep the device's exact model identifier within one MQTT topic segment."""
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value
    ):
        raise ValueError("Expected an ASCII model identifier without topic delimiters")

    return value


def parse_device_model(identity: bytes) -> str:
    """Read only the model from legacy identity samples."""
    if len(identity) == 81:
        return DeviceIdentity.parse(identity).model
    return validate_model(identity.split(bytes(1), 1)[0].decode("ascii"))


def mac_id(value: str) -> str:
    value = value.replace(":", "").replace("-", "").upper()
    if not re.fullmatch(r"[0-9A-F]{12}", value):
        raise ValueError("Expected a twelve-digit MAC address")
    return value


def device_id(mac: str, token: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9]{10}", token):
        raise ValueError("Expected ten alphanumeric token characters")
    return mac_id(mac) + "_" + token


def topic(
    kind: str, identity: str, model: str, product_group: str = LEGACY_GROUP
) -> str:
    if kind not in ("Control", "Conn", "Event"):
        raise ValueError("Unknown topic kind")

    model = validate_model(model)
    mac, token = identity.split("_")
    device_id(mac, token)

    return f"Winix/{kind}/{validate_group(product_group)}/{model}/{identity}"


def control(
    identity: str,
    attributes: Mapping[str, str],
    model: str,
    product_group: str = LEGACY_GROUP,
) -> dict:
    model = validate_model(model)

    if not attributes or any(
        value not in ALLOWED.get(key, set())
        and not (key == "A04" and value == "06" and model in SLEEP_MODELS)
        for key, value in attributes.items()
    ):
        raise ValueError("Unsupported control attribute/value")

    device_id(*identity.split("_"))

    return {
        "header": {
            "deviceId": identity,
            "sndDate": datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")[:17],
        },
        "values": {
            "apiNo": "A211",
            "apiGroup": "001",
            "deviceGroup": validate_group(product_group),
            "modelId": model,
            "attributes": dict(attributes),
        },
    }


def telemetry(
    payload: Union[str, bytes],
    identity: str,
    model: str,
    product_group: str = LEGACY_GROUP,
) -> dict:
    model = validate_model(model)

    if len(payload) > MAX_TELEMETRY_LENGTH:
        raise ValueError("Telemetry too large")

    data = json.loads(payload)
    if data["header"]["deviceId"] != identity:
        raise ValueError("Unexpected device identity")

    values = data["values"]
    if (
        values["deviceGroup"] != validate_group(product_group)
        or values["modelId"] != model
    ):
        raise ValueError("Unexpected model")
    if values["apiNo"] not in ("A100", "A210", "A220", "A230", "A240"):
        raise ValueError("Unsupported event")

    attributes = values.get("attributes", {})
    if not isinstance(attributes, dict) or any(
        not isinstance(value, (str, int, float)) for value in attributes.values()
    ):
        raise ValueError("Invalid attributes")

    result = {key: str(value) for key, value in attributes.items()}
    if "rssi" in values:
        result["rssi"] = str(values["rssi"])

    return result
