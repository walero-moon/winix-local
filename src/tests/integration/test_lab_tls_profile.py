"""Preserve the certificate and setup behavior observed in the local lab.

Use generated test identities only. No device keys or packet captures belong here.
"""

import io
import ipaddress
import json
from pathlib import Path
import ssl
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit
import zipfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from winix_local import backend, pki, provision
from winix_local.certificate_setup import export_artifact
from winix_local.prepare_broker import export_broker_files
from winix_local.setup_protocol import crypt


def server_certificates(context):
    """Read the TLS 1.2 Certificate message, rather than a bundle on disk."""
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    server = context.wrap_bio(incoming, outgoing, server_side=True)
    client_in, client_out = ssl.MemoryBIO(), ssl.MemoryBIO()
    client_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client_context.check_hostname = False
    client_context.verify_mode = ssl.CERT_NONE
    client_context.minimum_version = ssl.TLSVersion.TLSv1_2
    client_context.maximum_version = ssl.TLSVersion.TLSv1_2
    client_context.set_ciphers("AES256-SHA256")
    client = client_context.wrap_bio(client_in, client_out, server_hostname="ha.test")

    with unittest.TestCase().assertRaises(ssl.SSLWantReadError):
        client.do_handshake()
    incoming.write(client_out.read())
    with unittest.TestCase().assertRaises(ssl.SSLWantReadError):
        server.do_handshake()

    flight = outgoing.read()
    handshake = bytearray()
    offset = 0
    while offset < len(flight):
        record_type = flight[offset]
        length = int.from_bytes(flight[offset + 3 : offset + 5], "big")
        if record_type == 22:
            handshake.extend(flight[offset + 5 : offset + 5 + length])
        offset += 5 + length

    offset = 0
    while offset < len(handshake):
        message_type = handshake[offset]
        length = int.from_bytes(handshake[offset + 1 : offset + 4], "big")
        body = handshake[offset + 4 : offset + 4 + length]
        if message_type == 11:
            assert int.from_bytes(body[:3], "big") == len(body) - 3
            certificates = []
            cursor = 3
            while cursor < len(body):
                size = int.from_bytes(body[cursor : cursor + 3], "big")
                cursor += 3
                certificates.append(
                    x509.load_der_x509_certificate(bytes(body[cursor : cursor + size]))
                )
                cursor += size
            return certificates
        offset += 4 + length
    raise AssertionError("Server did not send a TLS Certificate message")


def certificate_profile(certificate):
    constraints = certificate.extensions.get_extension_for_class(
        x509.BasicConstraints
    ).value
    usage = certificate.extensions.get_extension_for_class(x509.KeyUsage).value
    try:
        purposes = [
            oid.dotted_string
            for oid in certificate.extensions.get_extension_for_class(
                x509.ExtendedKeyUsage
            ).value
        ]
    except x509.ExtensionNotFound:
        purposes = []
    return {
        "key_type": type(certificate.public_key()).__name__.lstrip("_"),
        "key_bits": certificate.public_key().key_size,
        "signature_algorithm": certificate.signature_algorithm_oid.dotted_string,
        "extensions": [
            [e.oid.dotted_string, e.critical] for e in certificate.extensions
        ],
        "ca": constraints.ca,
        "path_length": constraints.path_length,
        "key_usage": {
            name: getattr(usage, name)
            for name in (
                "digital_signature",
                "content_commitment",
                "key_encipherment",
                "data_encipherment",
                "key_agreement",
                "key_cert_sign",
                "crl_sign",
            )
        },
        "purposes": purposes,
        "not_before": certificate.not_valid_before_utc.isoformat(),
        "not_after": certificate.not_valid_after_utc.isoformat(),
    }


class LabTLSProfileTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "bundle"
        self.config = pki.create_bundle(
            self.root, "AABBCCDDEEFF", "192.0.2.10", "192.0.2.11", model="5520_US"
        )
        self.public = json.loads((self.root / "provision.json").read_text())
        self.ca = x509.load_pem_x509_certificate((self.root / "ca.pem").read_bytes())

    def test_generated_certificates_match_normalized_public_lab_metadata(self):
        fixture = Path(__file__).resolve().parents[1] / "fixtures/lab_tls_profile.json"
        expected = json.loads(fixture.read_text())
        for role in ("ca", "auth", "broker", "device"):
            with self.subTest(certificate=role):
                certificate = x509.load_pem_x509_certificate(
                    (self.root / (role + ".pem")).read_bytes()
                )
                self.assertEqual(certificate_profile(certificate), expected[role])

    def test_generated_server_certificates_match_the_lab_profile(self):
        self.assertEqual(self.ca.public_key().key_size, 2048)
        self.assertEqual(self.ca.signature_hash_algorithm.name, "sha256")
        self.assertIsNone(
            self.ca.extensions.get_extension_for_class(
                x509.BasicConstraints
            ).value.path_length
        )

        for name, host in [("auth", "192.0.2.10"), ("broker", "192.0.2.11")]:
            with self.subTest(certificate=name):
                certificate = x509.load_pem_x509_certificate(
                    (self.root / (name + ".pem")).read_bytes()
                )
                self.assertEqual(certificate.public_key().key_size, 2048)
                self.assertEqual(certificate.signature_hash_algorithm.name, "sha256")
                usage = certificate.extensions.get_extension_for_class(x509.KeyUsage)
                self.assertTrue(usage.critical)
                self.assertTrue(usage.value.digital_signature)
                self.assertTrue(usage.value.key_encipherment)
                self.assertFalse(usage.value.key_cert_sign)
                names = certificate.extensions.get_extension_for_class(
                    x509.SubjectAlternativeName
                ).value
                self.assertIn(
                    ipaddress.ip_address(host),
                    names.get_values_for_type(x509.IPAddress),
                )
                self.assertIn(host, names.get_values_for_type(x509.DNSName))
                certificate.verify_directly_issued_by(self.ca)

    def test_registration_uses_lab_device_key_encoding_without_rotating_the_key(self):
        server = backend.RegistrationServer(self.root, self.config)
        before = (self.root / "device.key").read_bytes()
        server.prepare()
        self.assertTrue(server.device_key.startswith("-----BEGIN RSA PRIVATE KEY-----"))
        sent_key = serialization.load_pem_private_key(server.device_key.encode(), None)
        stored_key = serialization.load_pem_private_key(before, None)
        self.assertEqual(
            sent_key.public_key().public_numbers(),
            stored_key.public_key().public_numbers(),
        )
        self.assertEqual((self.root / "device.key").read_bytes(), before)

    def test_certificate_extension_order_matches_the_lab(self):
        names = lambda cert: [extension.oid._name for extension in cert.extensions]
        self.assertEqual(
            names(self.ca),
            [
                "basicConstraints",
                "keyUsage",
                "subjectKeyIdentifier",
                "authorityKeyIdentifier",
            ],
        )
        for role in ("auth", "broker", "device"):
            certificate = x509.load_pem_x509_certificate(
                (self.root / (role + ".pem")).read_bytes()
            )
            self.assertEqual(
                names(certificate),
                [
                    "basicConstraints",
                    "keyUsage",
                    "extendedKeyUsage",
                    "subjectAltName",
                    "subjectKeyIdentifier",
                    "authorityKeyIdentifier",
                ],
            )

    def test_registration_sends_leaf_then_ca_in_the_actual_tls_handshake(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        server = backend.RegistrationServer(self.root, self.config)
        server.prepare()
        chain = server_certificates(server.context)
        self.assertEqual(len(chain), 2)
        self.assertEqual(
            chain[0].subject, x509.load_pem_x509_certificate(before["auth.pem"]).subject
        )
        self.assertEqual(
            chain[1].fingerprint(hashes.SHA256()), self.ca.fingerprint(hashes.SHA256())
        )
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, before)

    def test_legacy_bundle_with_an_existing_chain_does_not_duplicate_its_ca(self):
        path = self.root / "auth.pem"
        path.write_bytes(path.read_bytes() + (self.root / "ca.pem").read_bytes())
        before = path.read_bytes()
        server = backend.RegistrationServer(self.root, self.config)
        server.prepare()
        self.assertEqual(len(server_certificates(server.context)), 2)
        self.assertEqual(path.read_bytes(), before)

    def test_both_broker_exports_include_the_full_chain(self):
        body, _, _ = export_artifact(self.root, "broker")
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            exported = archive.read("broker.pem")
        destination = self.root.parent / "broker"
        export_broker_files(self.root, destination)
        for pem in (exported, (destination / "broker.pem").read_bytes()):
            with self.subTest(export=pem == exported):
                chain = x509.load_pem_x509_certificates(pem)
                self.assertEqual(len(chain), 2)
                chain[0].verify_directly_issued_by(chain[1])
                self.assertEqual(
                    chain[1].fingerprint(hashes.SHA256()),
                    self.ca.fingerprint(hashes.SHA256()),
                )
                self.assertNotIn(b"PRIVATE KEY", pem)
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.set_ciphers("AES256-SHA256")
                chain_path = self.root.parent / "broker-chain.pem"
                chain_path.write_bytes(pem)
                context.load_cert_chain(chain_path, self.root / "broker.key")
                self.assertEqual(len(server_certificates(context)), 2)

    def test_provisioning_sends_separate_versioned_ca_paths_in_the_correct_fields(self):
        connection = Mock()
        key = bytes(16)
        with (
            patch.object(provision, "read_response", return_value=b""),
            patch.object(provision, "decrypt_response", return_value=b"\x00"),
        ):
            provision.configure_servers(connection, key, self.public)
        packet = connection.sendall.call_args.args[0]
        body = crypt(packet[20:], key, decrypt=True)
        count = struct.unpack_from("<H", body)[0]
        self.assertEqual(count, 4)
        urls = []
        cursor = 2
        for _ in range(count):
            size = struct.unpack_from("<H", body, cursor)[0]
            cursor += 2
            urls.append(body[cursor : cursor + size].decode())
            cursor += size

        fingerprint = self.public["ca_sha256"]
        self.assertEqual(urlsplit(urls[0]).path, "/mqtt-ca-" + fingerprint + ".pem")
        self.assertEqual(urlsplit(urls[1]).path, "/auth-ca-" + fingerprint + ".pem")
        self.assertNotEqual(urls[0], urls[1])
        self.assertEqual(urls[2], "https://192.0.2.10:18443/auth")
        self.assertEqual(urls[3], "192.0.2.11")


if __name__ == "__main__":
    unittest.main()
