"""Validate certificate bootstrap with an unset purifier clock."""

from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

from cryptography import x509
from cryptography.x509.verification import PolicyBuilder, Store, VerificationError

from winix_local.pki import create_bundle


class BootstrapClockTests(unittest.TestCase):
    def test_registration_can_bootstrap_before_network_time_is_available(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            create_bundle(root, "AABBCCDDEEFF", "ha.test", "mqtt.test", model="5520_US")
            certificates = {
                name: x509.load_pem_x509_certificate(
                    (root / (name + ".pem")).read_bytes()
                )
                for name in ("ca", "auth", "broker", "device")
            }
            startup = datetime.fromtimestamp(133, timezone.utc)
            policy = PolicyBuilder().store(Store([certificates["ca"]])).time(startup)
            policy.build_server_verifier(x509.DNSName("ha.test")).verify(
                certificates["auth"], []
            )

            # Only registration bootstraps at the epoch. MQTT still needs NTP.
            with self.assertRaises(VerificationError):
                policy.build_server_verifier(x509.DNSName("mqtt.test")).verify(
                    certificates["broker"], []
                )
            self.assertLessEqual(certificates["device"].not_valid_before_utc, startup)
            PolicyBuilder().store(Store([certificates["ca"]])).time(
                datetime.now(timezone.utc)
            ).build_server_verifier(x509.DNSName("mqtt.test")).verify(
                certificates["broker"], []
            )


if __name__ == "__main__":
    unittest.main()
