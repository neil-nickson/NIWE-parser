"""
decoders/__init__.py
-----------------------
Plugin registry for logger decoders.

To add a new logger brand (Campbell, Ammonit, Kintech, Second Wind, ...):
    1. Create decoders/<brand>_<ext>.py implementing BaseLoggerDecoder
       (see base_decoder.py for the contract).
    2. Import it below and add an instance to DECODER_REGISTRY.

main.py (and any other caller) then auto-detects the right decoder via
`detect_decoder(data)` without needing to know in advance which brand
produced a given file -- exactly the requirement that future logger
formats can be added without changing the calling code.
"""
from __future__ import annotations

from typing import List, Optional

from decoders.base_decoder import BaseLoggerDecoder
from decoders.nomad_ndf import NomadNDFDecoder

# Register every available decoder here. Order matters only in that the
# first decoder whose sniff() returns True wins -- keep more specific /
# stricter sniffers earlier if formats could ever overlap.
DECODER_REGISTRY: List[BaseLoggerDecoder] = [
    NomadNDFDecoder(),
    # Future decoders go here, e.g.:
    # CampbellSciDecoder(),
    # AmmonitDecoder(),
    # KintechDecoder(),
    # SecondWindDecoder(),
]


def detect_decoder(data: bytes) -> Optional[BaseLoggerDecoder]:
    """Return the first registered decoder that claims to recognize `data`,
    or None if no decoder matches."""
    for decoder in DECODER_REGISTRY:
        try:
            if decoder.sniff(data):
                return decoder
        except Exception:
            # A buggy/incomplete decoder's sniff() should never crash the
            # whole detection pipeline; just skip it.
            continue
    return None


def get_decoder_by_name(format_name: str) -> Optional[BaseLoggerDecoder]:
    for decoder in DECODER_REGISTRY:
        if decoder.format_name == format_name:
            return decoder
    return None
