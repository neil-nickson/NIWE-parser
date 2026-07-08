"""
template_new_decoder.py
--------------------------
This is a SKELETON / TEMPLATE, not a real, validated decoder. It exists to
demonstrate -- and let you smoke-test -- the plugin architecture: dropping
in a new file that implements BaseLoggerDecoder and registering it in
decoders/__init__.py is all that's needed for main.py to pick it up via
auto-detection, with zero changes to main.py, the exporters, or the
existing Nomad decoder.

To build a REAL decoder for a new brand (Campbell Scientific, Ammonit,
Kintech, Second Wind, ...):
    1. Copy this file to e.g. decoders/campbell_dat.py
    2. Follow the same reverse-engineering workflow used for Nomad:
         - analysis/binary_scanner.py to dump structure & find text
         - analysis/structure_detector.py to confirm record boundaries
         - analysis/channel_detector.py to locate sensor/channel metadata
         - cross-validate every field against a reference export before
           marking it CONFIRMED in your docstring (see nomad_ndf.py for
           the documentation style to follow)
    3. Implement sniff() with real magic-byte / structural checks for
       that brand -- not just "return True".
    4. Register an instance in decoders/__init__.py's DECODER_REGISTRY.

This stub deliberately never matches any real file (sniff() always
returns False) so it cannot accidentally hijack detection of real Nomad
files if left registered.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from decoders.base_decoder import BaseLoggerDecoder
from parsers.metadata_parser import LoggerInfo, LoggerMetadata
from parsers.record_parser import RecordStream


class TemplateNewDecoder(BaseLoggerDecoder):
    format_name = "template_new_format"
    typical_extensions = ()

    def sniff(self, data: bytes) -> bool:
        # Deliberately always False -- replace with real magic-byte /
        # structural checks for the new brand before registering this for
        # real use.
        return False

    def parse_metadata(self, data: bytes) -> LoggerMetadata:
        return LoggerMetadata(logger_info=LoggerInfo(logger_model=self.format_name))

    def parse_records(self, data: bytes, metadata: LoggerMetadata,
                       start_time: Optional[datetime] = None,
                       interval_minutes: Optional[int] = None) -> RecordStream:
        raise NotImplementedError("Template decoder: implement parse_records() for the real format.")
