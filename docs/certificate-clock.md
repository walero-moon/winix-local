# Certificate compatibility

The local lab used RSA-2048 certificates signed with SHA-256. Server certificates
included explicit digital-signature and key-encipherment permissions, DNS and IP
entries for numeric server addresses, and the CA after the leaf in the TLS chain.
The device key in the registration response used PKCS#1 PEM encoding.

The implementation now preserves that profile. Bundle files still hold individual
certificates, and imported keys stay unchanged. Registration builds its TLS chain
in a temporary file. Broker exports include the broker leaf followed by the CA.

Registration and MQTT use separate CA download paths. Each path includes the CA
fingerprint, so replacing a CA changes both locations. The server closes each
response after sending the certificate, matching the lab server. The setup tool
checks both routes before asking the user to join the purifier's setup Wi-Fi.

## Clock observations

Verified captures on November 17, 2026 showed a boot-time TLS timestamp followed
by a correct current timestamp on retry. DNS and NTP replies reached the purifier.
It still rejected the certificate after its clock advanced. Backdating alone did
not resolve that failure and is not evidence that time synchronization is broken.

Generated CA, registration and device certificates retain the lab's 1970 start
date. The broker certificate starts in 2020, so the purifier still needs network
time for MQTT server verification. Imported certificates keep their own validity
windows. Certificate signatures, hostname checks and TLS verification stay enabled.

## Verification and existing installations

Tests compare normalized public lab certificate metadata, inspect the actual TLS
Certificate message, exercise both CA downloads through real HTTP connections,
and decrypt the provisioning fixture's server-settings message to check URI order.
The built HACS ZIP is tested separately in an isolated Home Assistant runtime.
The metadata fixture contains no certificate keys, addresses, serials or captures.

These tests establish software behavior. Acceptance by a physical purifier is a
separate check. No individual certificate difference has been established as the
sole cause of the observed device rejection.

Existing certificates are not silently regenerated. Older bundles gain full-chain
serving and exports, but their signed certificate extensions remain unchanged.
Replacing an installation requires its certificate package and provisioning data
to be updated together. Preserve the existing installation backup first.
