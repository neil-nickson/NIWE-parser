"""
base_decoder.py
------------------
Abstract interface that every logger-format decoder (Nomad, Campbell,
Ammonit, Kintech, Second Wind, ...) must implement. main.py and the
exporters only ever talk to this interface, never to a specific decoder
class directly -- that's what makes the system pluggable.

To add a new format:
    1. Subclass BaseLoggerDecoder.
    2. Implement `sniff()`, `parse_metadata()`, and `parse_records()`.
    3. Register an instance (or the class) in decoders/__init__.py's
       DECODER_REGISTRY, or pass it explicitly to main.py.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from parsers.metadata_parser import LoggerMetadata
from parsers.record_parser import RecordStream


class BaseLoggerDecoder(ABC):
    """Contract every concrete logger decoder must satisfy."""

    #: Short machine-readable name, e.g. "nomad_ndf". Used in registries/logs.
    format_name: str = "base"

    #: Typical file extensions this decoder might handle (informational; not
    #: relied upon for dispatch -- `sniff()` is the real test).
    typical_extensions: tuple = ()

    @abstractmethod
    def sniff(self, data: bytes) -> bool:
        """Return True if `data` looks like this decoder's format.

        Should be cheap and based on structural evidence (magic bytes,
        characteristic constants, etc.), not just the file extension --
        the whole point of this project is that the Nomad file we
        reverse-engineered did NOT carry a `.ndf` extension on disk.
        """
        raise NotImplementedError

    @abstractmethod
    def parse_metadata(self, data: bytes) -> LoggerMetadata:
        """Extract site/logger/sensor metadata from the raw bytes."""
        raise NotImplementedError

    @abstractmethod
    def parse_records(self, data: bytes, metadata: LoggerMetadata,
                       start_time=None, interval_minutes: Optional[int] = None) -> RecordStream:
        """Decode the time-series data region into a RecordStream.

        `start_time` / `interval_minutes` are accepted because some formats
        (confirmed for Nomad NDF in this project) do not encode an explicit
        per-record timestamp and require this information to be supplied
        externally. Decoders that DO find a true embedded timestamp should
        ignore these and decode it directly -- and should say so clearly in
        their docstring/report.
        """
        raise NotImplementedError

    def describe_findings(self, data: bytes) -> str:
        """Optional: return a free-text reverse-engineering findings report
        for this format. Default implementation returns a stub; concrete
        decoders are encouraged to override with real findings."""
        return f"No findings report implemented for format '{self.format_name}'."

    @classmethod
    def from_file(cls, path: Path) -> bytes:
        return Path(path).read_bytes()
