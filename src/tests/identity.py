"""Synthetic 81-byte GEN2 response used by offline fixtures."""

import struct


def identity_bytes(model="5520_US", group="Air01"):
    return struct.pack(
        "16s32sB16s16s",
        model.encode("ascii"),
        group.encode("ascii"),
        0,
        b"1.0.3",
        b"7596",
    )
