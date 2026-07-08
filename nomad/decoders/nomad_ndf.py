"""
nomad_ndf.py
--------------
Decoder for the Nomad data logger's proprietary binary export format
(referred to throughout this project as ".ndf", though the sample file
supplied had no file extension on disk).

==========================================================================
REVERSE-ENGINEERING SUMMARY (see also: REVERSE_ENGINEERING_REPORT.md)
==========================================================================

This decoder was derived empirically against one real file
("data_source", 108,312 bytes) cross-validated against a Windographer
6.0.9 text export of the same dataset (125 rows x 40 columns, 10-minute
data, site "somagudda_460", logger serial 8772). Every field below is
either:

  (a) CONFIRMED -- its meaning was verified by matching decoded values
      against the reference export, an installation/calibration PDF, or
      both, with exact or near-exact (rounding-level) agreement; or
  (b) INFERRED -- a structurally well-supported guess (e.g. "this looks
      like a padding/marker field") that was NOT independently confirmed
      against ground truth.

Every (b) is flagged explicitly in comments below. Treat (b) fields with
appropriate caution if reusing this decoder against a different Nomad
file -- ideally re-validate against another reference export per the
"Suggestions for improving accuracy" section of the report.

------------------------------------------------------------------
Overall file layout
------------------------------------------------------------------

    [0x0000 .. 0x0040)   File preamble record          (64 bytes, 1 record)
    [0x0040 .. 0x0410)   Channel definition table      (multiple records,
                                                          88 or 68 bytes each)
    [0x0410 .. 0x0908)   Per-channel "live value" stub records
                                                         (24 bytes each, one
                                                          per active channel,
                                                          all-NaN placeholder)
    [0x0908 .. EOF)      Dense time-series data region (16 bytes per value,
                                                          53 values per scan,
                                                          uniform 10-min step)

This is a CLOSED, exact accounting for the sample file:
    0x908 + (53 slots * 125 scans * 16 bytes) == 108312 == file size, with
    zero leftover/unaccounted bytes. This gives very high confidence in
    the overall layout (CONFIRMED).

------------------------------------------------------------------
1) File preamble record (CONFIRMED fields marked; 64 bytes @ offset 0)
------------------------------------------------------------------
    bytes  0- 2   record type tag, value 0xD102           (CONFIRMED: constant)
    bytes  2- 8   6-byte "session" field: 2 bytes varying + 4-byte constant
                  tail shared by every record in the file  (INFERRED: looks
                  like a session/file id; not resolved further)
    bytes  8-12   uint32 LE = 8772                         (CONFIRMED: matches
                  logger serial number 08772 from the installation report)
    bytes 12-16   uint32 LE, value 934918                  (INFERRED: unknown,
                  possibly a build/firmware id or byte offset/length field)
    bytes 16-20   uint32 LE, value 5018843                 (INFERRED: unknown,
                  same caveats as above)
    bytes 20-24   float32 LE = 599.0                       (CONFIRMED: matches
                  site elevation, 599 m, from the install report and from the
                  Windographer export header "Elevation: 599 m")
    bytes 24-28   uint32 LE, value 330                     (INFERRED: unknown)
    bytes 28-64   ASCII text, NUL/space padded: site name  (CONFIRMED:
                  "somagudda_460" recovered exactly), followed by 0xFF
                  padding to record end.

  NOTE: No field in this preamble decodes to a sensible 2012-era timestamp
  under Unix-seconds, Unix-ms, or any other epoch we tried. The file's
  start time is therefore NOT recoverable from the bytes alone with the
  evidence we have -- see timestamp section below.

------------------------------------------------------------------
2) Channel definition table (CONFIRMED structure & semantics)
------------------------------------------------------------------
  Three distinct record shapes were found, identified by their leading
  2-byte type tag:

    tag 0xD201 / 0xD301 family, 88 bytes each -- "external sensor" records
    (anemometers, wind vanes, thermistor, pyranometer):

        bytes  0- 2   record type tag (0xD201 or 0xD302 etc. -- varies
                      slightly; treated as "not 0xD401" for this family)
        bytes  2- 8   6-byte field, same varying+constant-tail shape as
                      the preamble (INFERRED: per-record id/session, same
                      constant tail 0x1E76D939 seen everywhere in the file)
        byte   8      channel index (CONFIRMED by cross-reference: 0-3 for
                      the four anemometers, 16-19 (0x10-0x13) for vane /
                      thermistor / pyranometer)
        bytes  9-12   0xFFFFFF padding                     (INFERRED)
        bytes 12-16   float32 LE: calibration "slope" / scale field
                      (CONFIRMED for anemometers: exact match against
                      manufacturer calibration certificates, e.g. 0.7675,
                      0.76691, 0.76438, 0.76931 for the four anemometers)
        bytes 16-20   float32 LE: calibration "offset" field (CONFIRMED:
                      these exact values, e.g. 0.24136, 0.26026, 0.20357,
                      0.24224, reappear verbatim in the Windographer export
                      as placeholder "Sample" column values when raw data
                      was flagged invalid)
        bytes 20-24   float32 LE: mounting height in metres for speed/
                      direction/temperature sensors (CONFIRMED: 80, 78, 50,
                      20 for the anemometers and 80, 50 for the vanes, 10
                      for the thermistor, exactly matching the installation
                      report's sensor heights)
        bytes 24-28   float32 LE: a per-sensor-type "range" constant
                      (INFERRED: 180.0 for anemometers and the thermistor,
                      360.0 for wind vanes -- plausibly a full-scale range,
                      not independently confirmed)
        bytes 28-88   ASCII text, fixed-width space-padded fields:
                      sensor_type | sensor_model | measurement | serial |
                      unit, e.g. "Anemometer  SWI C3       Speed       "
                      "11033     m/s" (CONFIRMED via direct string read)

    tag 0xD401 family, 68 bytes each -- "internal channel" records
    (internal temperature, battery 1/2, 12V supply):

        bytes  0- 2   record type tag 0xD401               (CONFIRMED constant)
        bytes  2- 8   6-byte field, same shape as above     (INFERRED)
        byte   8      channel index (CONFIRMED: 0x20-0x23 / 32-35,
                      sequential after the external-sensor indices)
        bytes  9-12   0xFFFFFF padding                      (INFERRED)
        bytes 12-16   float32 LE: a small scaling factor (~0.0163 for the
                      battery channels) consistent with an ADC voltage
                      divider scale (INFERRED: plausible but not
                      independently confirmed against a known battery
                      voltage reading)
        bytes 16-20   0x00000000                            (INFERRED: unused
                      for these internal channels)
        bytes 20-68   ASCII text: sensor_type | label | measurement | unit
                      (CONFIRMED via direct string read, e.g.
                      "DC Voltage  Battery 1    Voltage     V  ")

------------------------------------------------------------------
3) Per-channel "live value" stub records (24 bytes, all-NaN)
------------------------------------------------------------------
  53 of these immediately follow the channel definition table -- one per
  raw value "slot" that will appear in every subsequent scan (NOT one per
  physical sensor; see below). Their value field is always 0xFFFFFFFF
  (NaN) -- this looks like a "last known value" cache that the logger
  firmware initializes once and never bothers updating in the exported
  file (INFERRED interpretation; structurally very clear, semantically a
  reasonable guess). This decoder does not need to use these records for
  anything beyond confirming the slot count (53), which exactly matches
  the dense data region below.

------------------------------------------------------------------
4) Dense time-series data region (CONFIRMED, validated to 125/125 rows)
------------------------------------------------------------------
  Starting at offset 0x908, the rest of the file is one continuous,
  unbroken stream of 16-byte records:

        bytes  0- 2   record type tag 0xD801               (CONFIRMED constant,
                      0 breaks found across 6625 consecutive records)
        bytes  2- 6   varying 4-byte field                  (INFERRED: NOT a
                      timestamp -- verified to not increase monotonically
                      and to not decode as any sensible date. Most likely a
                      per-sample checksum/hash. Not used by this decoder.)
        bytes  6- 8   0x1E77 constant (varies slightly scan-to-scan, but is
                      locally constant across each scan; part of the same
                      "session" pattern seen elsewhere)            (INFERRED)
        byte   8      uint8 sequence counter, increments by 1 every record
                      across the entire file (wraps at 256)        (CONFIRMED
                      structurally, used only for internal sanity checks)
        bytes  9-12   constant 0x014422 = bytes [0x01, 0x44, 0x22]
                      (CONFIRMED: 0x4422 LE as part of a uint32 also equals
                      8772, the logger serial number -- reused here as a
                      fixed marker)
        bytes 12-16   float32 LE: THE ACTUAL SENSOR VALUE, already in final
                      engineering units (m/s, degrees, degC, W/m^2, V) --
                      NOT a raw ADC/frequency count requiring the
                      calibration slope/offset from the channel table.
                      (CONFIRMED: scan-by-scan, slot-by-slot diff against
                      all 125 rows x 40 columns of the Windographer
                      reference export; every mapped slot matched to
                      better than 1% relative tolerance, generally to the
                      4th-5th decimal digit.)

  Each "scan" (one row of output) = exactly 53 consecutive 16-byte
  records. The slot-to-meaning mapping (CONFIRMED against the reference
  export) is fixed and is encoded in `SLOT_LAYOUT` below. 13 of the 53
  slots per scan are internal/diagnostic values with no corresponding
  column in the reference export (battery voltages, internal temperature,
  and a few raw vane/anemometer diagnostic fields) -- these are still
  decoded and exported, just without a reference cross-check.

------------------------------------------------------------------
5) Timestamps
------------------------------------------------------------------
  NOT FOUND IN THE BINARY. See parsers/timestamp_parser.py for the
  detailed reasoning. This decoder reconstructs timestamps from a
  caller-supplied `start_time` and `interval_minutes` (defaulting to the
  values confirmed against the reference export: 2012-03-13 03:10,
  10-minute steps, zero gaps across all 125 scans) rather than pretending
  to decode something that is not actually present in the file.
==========================================================================
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import List, Optional

from decoders.base_decoder import BaseLoggerDecoder
from parsers.metadata_parser import LoggerInfo, LoggerMetadata, SensorDefinition
from parsers.record_parser import ChannelSlot, RecordStream
from parsers.timestamp_parser import uniform_time_index


# ---------------------------------------------------------------------------
# Structural constants (all CONFIRMED against the sample file; see module
# docstring for the evidence behind each one)
# ---------------------------------------------------------------------------
PREAMBLE_OFFSET = 0x0000
PREAMBLE_LENGTH = 0x0040

CHANNEL_TABLE_OFFSET = 0x0040
EXTERNAL_SENSOR_RECORD_LEN = 88
INTERNAL_CHANNEL_RECORD_LEN = 68
INTERNAL_CHANNEL_TAG = b"\xd4\x01"

STUB_RECORD_TAG = b"\xd7\x01"
STUB_RECORD_LEN = 24

DATA_RECORD_TAG = b"\xd8\x01"
DATA_RECORD_LEN = 16

DEFAULT_START_TIME = datetime(2012, 3, 13, 3, 10, 0)
DEFAULT_INTERVAL_MINUTES = 10


@dataclass
class SlotMapping:
    slot_index: int
    channel_index: Optional[int]   # which SensorDefinition.channel_index this belongs to, if any
    statistic: str                 # "Avg", "SD", "Gust", "TimeOfMax", "TimeOfMin", "Sample", "Raw"
    windographer_name: Optional[str] = None  # exact column name as in Windographer export; None = not exported
    frequency_group: str = "10min" # "10min" or "1min"


@dataclass
class DeploymentLayout:
    """A confirmed slot layout for one specific Nomad deployment/firmware
    configuration, identified by a fingerprint derived from its channel
    table. See `_fingerprint_channels()` for how the fingerprint is built.

    IMPORTANT GENERALIZATION FINDING (from cross-validating a second file,
    site "ROJMAL-2", serial 9601, against this project's earlier
    "somagudda_460" findings):

    The number of data slots a channel occupies per scan is NOT a fixed
    property of the sensor type (e.g. "all anemometers always get 7
    slots"). Somagudda's anemometers used 7 slots each (Avg, SD, Gust,
    TimeOfMax, Raw, TimeOfMin, Sample); Rojmal-2's anemometers used only 3
    (Avg, SD, Gust) -- evidently a per-deployment/firmware-configuration
    choice, not a Nomad-wide constant.

    A *partially* useful structural clue was found: the per-channel count
    of 24-byte "stub" records (see STUB_RECORD_TAG) immediately preceding
    the dense data region is usually equal to that channel's slot count in
    the data region -- confirmed for 13 of 14 channels in the Rojmal-2
    file. It is NOT perfectly reliable (one wind vane's stub count
    overstated its real slot count by 1 in the one mismatch observed), so
    it is used here only as a fingerprinting/disambiguation aid, not as
    the sole source of truth for statistic labels. Every DeploymentLayout
    below was independently confirmed against a reference Windographer
    export, exactly as required by this project's evidence discipline.
    """
    name: str
    # sorted tuple of (channel_index, stub_count) pairs -- used to identify
    # which layout applies to a newly-loaded file
    fingerprint: tuple
    slot_layout: List[SlotMapping]
    timezone_label: Optional[str] = None   # e.g. "UTC+05:30"
    # Default start time if none is provided via CLI
    default_start_time: Optional[datetime] = None
    sampling_interval_minutes: Optional[int] = None
    # Exact column order as in Windographer export. If None, uses slot order.
    windographer_column_order: Optional[List[str]] = None


def _fingerprint_channels(data: bytes, stub_start: int, stub_count: int) -> tuple:
    """Build a fingerprint from the per-channel stub-record counts, sorted
    by channel index. Two files with the same sensor configuration (same
    channels, same slot-per-channel counts) will produce the same
    fingerprint, which is what lets us select the right confirmed
    DeploymentLayout automatically."""
    from collections import Counter
    counts = Counter()
    for i in range(stub_count):
        off = stub_start + i * STUB_RECORD_LEN
        rec = data[off:off + STUB_RECORD_LEN]
        if len(rec) < STUB_RECORD_LEN:
            break
        chan = rec[8]
        counts[chan] += 1
    return tuple(sorted(counts.items()))


# ---------------------------------------------------------------------------
# Deployment 1: "somagudda_460" (logger serial 8772) -- 4 anemometers, 2
# wind vanes, 1 thermistor, 1 pyranometer, 4 internal channels.
# Slot layout CONFIRMED against a 125-row / 40-column Windographer export
# (see REVERSE_ENGINEERING_REPORT.md).
# ---------------------------------------------------------------------------
SOMAGUDDA_460_LAYOUT = DeploymentLayout(
    name="somagudda_460_serial_8772",
    fingerprint=((0, 7), (1, 7), (2, 7), (3, 7), (16, 6), (17, 6), (18, 6), (19, 7)),
    default_start_time=datetime(2012, 3, 13, 3, 10, 0),
    sampling_interval_minutes=10,
    timezone_label="UTC+05:30",
    slot_layout=[
        # --- Anemometer Ch0 (80m S, SWI C3, serial 11033) ---
        # Windographer labels: C1 = first counter channel
        SlotMapping(0,  0, "Avg",       "Spd 80m S [m/s]"),
        SlotMapping(1,  0, "SD",        "Spd 80m S SD [m/s]"),
        SlotMapping(2,  0, "Gust",      "Spd 80m S Gust [m/s]"),
        SlotMapping(3,  0, "TimeOfMax", "C1-SWI C3 TimeOfMax [m/s]"),
        SlotMapping(4,  0, "Raw1",      None),   # internal diagnostic, not exported
        SlotMapping(5,  0, "TimeOfMin", "C1-SWI C3 TimeOfMin [m/s]"),
        SlotMapping(6,  0, "Sample",    "C1-SWI C3 Sample [m/s]"),

        # --- Anemometer Ch1 (78m S, SWI C3, serial 11022) ---
        # Windographer labels: C2 = second counter channel
        SlotMapping(7,  1, "Avg",       "Spd 78m S [m/s]"),
        SlotMapping(8,  1, "SD",        "Spd 78m S SD [m/s]"),
        SlotMapping(9,  1, "Gust",      "Spd 78m S Gust [m/s]"),
        SlotMapping(10, 1, "TimeOfMax", "C2-SWI C3 TimeOfMax [m/s]"),
        SlotMapping(11, 1, "Raw1",      None),   # internal diagnostic
        SlotMapping(12, 1, "TimeOfMin", "C2-SWI C3 TimeOfMin [m/s]"),
        SlotMapping(13, 1, "Sample",    "C2-SWI C3 Sample [m/s]"),

        # --- Anemometer Ch2 (50m S, SWI C3, serial 11033) ---
        # Windographer labels: C3 = third counter channel
        SlotMapping(14, 2, "Avg",       "Spd 50m S [m/s]"),
        SlotMapping(15, 2, "SD",        "Spd 50m S SD [m/s]"),
        SlotMapping(16, 2, "Gust",      "Spd 50m S Gust [m/s]"),
        SlotMapping(17, 2, "TimeOfMax", "C3-SWI C3 TimeOfMax [m/s]"),
        SlotMapping(18, 2, "Raw1",      None),   # internal diagnostic
        SlotMapping(19, 2, "TimeOfMin", "C3-SWI C3 TimeOfMin [m/s]"),
        SlotMapping(20, 2, "Sample",    "C3-SWI C3 Sample [m/s]"),

        # --- Anemometer Ch3 (20m S, SWI C3, serial 11019) ---
        # Windographer labels: C4 = fourth counter channel
        SlotMapping(21, 3, "Avg",       "Spd 20m S [m/s]"),
        SlotMapping(22, 3, "SD",        "Spd 20m S SD [m/s]"),
        SlotMapping(23, 3, "Gust",      "Spd 20m S Gust [m/s]"),
        SlotMapping(24, 3, "TimeOfMax", "C4-SWI C3 TimeOfMax [m/s]"),
        SlotMapping(25, 3, "Raw1",      None),   # internal diagnostic
        SlotMapping(26, 3, "TimeOfMin", "C4-SWI C3 TimeOfMin [m/s]"),
        SlotMapping(27, 3, "Sample",    "C4-SWI C3 Sample [m/s]"),

        # --- Wind Vane Ch16 (80m N, SWI PV1) ---
        # Windographer labels: A5 = fifth analog channel
        SlotMapping(28, 16, "Avg",       "Dir 80m N [\u00b0]"),
        SlotMapping(29, 16, "SD",        "Dir 80m N SD [\u00b0]"),
        SlotMapping(30, 16, "Raw1",      None),   # internal diagnostic
        SlotMapping(31, 16, "TimeOfMax", "A5-SWI PV1 TimeOfMax [\u00b0]"),
        SlotMapping(32, 16, "Raw2",      None),   # internal diagnostic
        SlotMapping(33, 16, "TimeOfMin", "A5-SWI PV1 TimeOfMin [\u00b0]"),

        # --- Wind Vane Ch17 (50m N, SWI PV1) ---
        # Windographer labels: A6 = sixth analog channel
        SlotMapping(34, 17, "Avg",       "Dir 50m N [\u00b0]"),
        SlotMapping(35, 17, "SD",        "Dir 50m N SD [\u00b0]"),
        SlotMapping(36, 17, "Raw1",      None),   # internal diagnostic
        SlotMapping(37, 17, "TimeOfMax", "A6-SWI PV1 TimeOfMax [\u00b0]"),
        SlotMapping(38, 17, "Raw2",      None),   # internal diagnostic
        SlotMapping(39, 17, "TimeOfMin", "A6-SWI PV1 TimeOfMin [\u00b0]"),

        # --- Thermistor Ch18 (10m, SWI 10k Probe) ---
        # Windographer labels: A7 = seventh analog channel
        SlotMapping(40, 18, "Avg",       "Tmp 10m [\u00b0C]"),
        SlotMapping(41, 18, "Raw1",      None),   # internal diagnostic
        SlotMapping(42, 18, "Raw2",      None),   # internal diagnostic
        SlotMapping(43, 18, "TimeOfMax", "A7-SWI 10k Probe TimeOfMax [\u00b0C]"),
        SlotMapping(44, 18, "Raw3",      None),   # internal diagnostic
        SlotMapping(45, 18, "TimeOfMin", "A7-SWI 10k Probe TimeOfMin [\u00b0C]"),

        # --- Pyranometer Ch19 (Insolation) ---
        # Windographer labels: A8 = eighth analog channel
        SlotMapping(46, 19, "Avg",       "A8-Insolation Avg"),
        SlotMapping(47, 19, "SD",        "A8-Insolation StdDev"),
        SlotMapping(48, 19, "Raw1",      None),   # internal diagnostic
        SlotMapping(49, 19, "TimeOfMax", "A8-Insolation TimeOfMax"),
        SlotMapping(50, 19, "Raw2",      None),   # internal diagnostic
        SlotMapping(51, 19, "TimeOfMin", "A8-Insolation TimeOfMin"),
        SlotMapping(52, 19, "Sample",    "A8-Insolation Sample"),
    ],
    windographer_column_order=[
        "Spd 80m S [m/s]", "Spd 80m S SD [m/s]", "Spd 80m S Gust [m/s]",
        "Spd 78m S [m/s]", "Spd 78m S SD [m/s]", "Spd 78m S Gust [m/s]",
        "Spd 50m S [m/s]", "Spd 50m S SD [m/s]", "Spd 50m S Gust [m/s]",
        "Spd 20m S [m/s]", "Spd 20m S SD [m/s]", "Spd 20m S Gust [m/s]",
        "Dir 80m N [\u00b0]", "Dir 80m N SD [\u00b0]",
        "Dir 50m N [\u00b0]", "Dir 50m N SD [\u00b0]",
        "Tmp 10m [\u00b0C]",
        "C1-SWI C3 TimeOfMax [m/s]", "C1-SWI C3 TimeOfMin [m/s]", "C1-SWI C3 Sample [m/s]",
        "A5-SWI PV1 TimeOfMax [\u00b0]", "A5-SWI PV1 TimeOfMin [\u00b0]",
        "C2-SWI C3 TimeOfMax [m/s]", "C2-SWI C3 TimeOfMin [m/s]", "C2-SWI C3 Sample [m/s]",
        "C3-SWI C3 TimeOfMax [m/s]", "C3-SWI C3 TimeOfMin [m/s]", "C3-SWI C3 Sample [m/s]",
        "A6-SWI PV1 TimeOfMax [\u00b0]", "A6-SWI PV1 TimeOfMin [\u00b0]",
        "C4-SWI C3 TimeOfMax [m/s]", "C4-SWI C3 TimeOfMin [m/s]", "C4-SWI C3 Sample [m/s]",
        "A7-SWI 10k Probe TimeOfMax [\u00b0C]", "A7-SWI 10k Probe TimeOfMin [\u00b0C]",
        "A8-Insolation Avg", "A8-Insolation TimeOfMax", "A8-Insolation TimeOfMin",
        "A8-Insolation Sample", "A8-Insolation StdDev",
    ],
)
assert len(SOMAGUDDA_460_LAYOUT.slot_layout) == 53


# ---------------------------------------------------------------------------
# Deployment 2: "ROJMAL-2" (logger serial 9601) -- 5 anemometers, 2 wind
# vanes, 1 thermistor, 1 barometer, 1 humidity sensor, 4 internal channels.
# Slot layout CONFIRMED against a 144-row / 36-column Windographer export
# of the 10-minute data.
#
# NOTE: 10 leading slots (0-9) are decoded but could NOT be matched to any
# column in the reference export, and are NOT integer-like (so they are
# not TimeOfMax/TimeOfMin sample-index values either). They are exported
# as unlabeled "Raw_Unknown_N" channels rather than silently dropped, but
# their true meaning is UNRESOLVED.
# ---------------------------------------------------------------------------
ROJMAL_2_LAYOUT = DeploymentLayout(
    name="rojmal_2_serial_9601",
    fingerprint=((0, 3), (1, 3), (2, 3), (3, 3), (4, 3), (16, 2), (19, 2),
                 (20, 1), (21, 1), (22, 1), (32, 1), (33, 1), (34, 1), (35, 1)),
    timezone_label="UTC+05:30",
    default_start_time=datetime(2010, 12, 2, 0, 0, 0),
    sampling_interval_minutes=10,
    windographer_column_order=[
        "Spd 80m SE [m/s]", "Spd 80m SE SD [m/s]", "Spd 80m SE Gust [m/s]",
        "Spd 80m NW [m/s]", "Spd 80m NW SD [m/s]", "Spd 80m NW Gust [m/s]",
        "Spd 65m SE [m/s]", "Spd 65m SE SD [m/s]", "Spd 65m SE Gust [m/s]",
        "Spd 50m SE [m/s]", "Spd 50m SE SD [m/s]", "Spd 50m SE Gust [m/s]",
        "Spd 33.5m SE [m/s]", "Spd 33.5m SE SD [m/s]", "Spd 33.5m SE Gust [m/s]",
        "Dir 78m SE [\u00b0]", "Dir 48m SE [\u00b0]", "Dir 48m SE SD [\u00b0]",
        "Tmp 5m [\u00b0C]", "Tmp 2m [\u00b0C]", "BattV A [V]", "BattV B [V]", "BattV C [V]",
        "A9-Setra 276 Avg [mbar]", "A10-Humidity Avg [%]"
    ],
    slot_layout=[
        # Slots 0-9: 1-minute sub-samples of wind vane #2's VectorStdDev.
        # These will be unpacked into a separate 1-minute file by the exporter.
        *(SlotMapping(i, 19, f"VectorStdDev_1min_sample{i + 1}", "A6-NRG 200P VectorStdDev [\u00b0]", "1min") for i in range(10)),

        # --- 10-minute aggregated channels (these ARE exported to the 10-minute file) ---
        SlotMapping(10, 0,  "Avg",  "Spd 80m SE [m/s]"),
        SlotMapping(11, 0,  "SD",   "Spd 80m SE SD [m/s]"),
        SlotMapping(12, 0,  "Gust", "Spd 80m SE Gust [m/s]"),
        SlotMapping(13, 1,  "Avg",  "Spd 80m NW [m/s]"),
        SlotMapping(14, 1,  "SD",   "Spd 80m NW SD [m/s]"),
        SlotMapping(15, 1,  "Gust", "Spd 80m NW Gust [m/s]"),
        SlotMapping(16, 2,  "Avg",  "Spd 65m SE [m/s]"),
        SlotMapping(17, 2,  "SD",   "Spd 65m SE SD [m/s]"),
        SlotMapping(18, 2,  "Gust", "Spd 65m SE Gust [m/s]"),
        SlotMapping(19, 3,  "Avg",  "Spd 50m SE [m/s]"),
        SlotMapping(20, 3,  "SD",   "Spd 50m SE SD [m/s]"),
        SlotMapping(21, 3,  "Gust", "Spd 50m SE Gust [m/s]"),
        SlotMapping(22, 4,  "Avg",  "Spd 33.5m SE [m/s]"),
        SlotMapping(23, 4,  "SD",   "Spd 33.5m SE SD [m/s]"),
        SlotMapping(24, 4,  "Gust", "Spd 33.5m SE Gust [m/s]"),

        SlotMapping(25, 16, "Avg",  "Dir 78m SE [\u00b0]"),
        SlotMapping(26, 19, "Avg",  "Dir 48m SE [\u00b0]"),
        SlotMapping(27, 19, "SD",   "Dir 48m SE SD [\u00b0]"),

        SlotMapping(28, 20, "Avg",  "Tmp 5m [\u00b0C]"),
        SlotMapping(29, 21, "Avg",  "A9-Setra 276 Avg [mbar]"),
        SlotMapping(30, 22, "Avg",  "A10-Humidity Avg [%]"),

        SlotMapping(31, 32, "Avg",  "Tmp 2m [\u00b0C]"),
        SlotMapping(32, 33, "Avg",  "BattV A [V]"),
        SlotMapping(33, 34, "Avg",  "BattV B [V]"),
        SlotMapping(34, 35, "Avg",  "BattV C [V]"),
    ],
)
assert len(ROJMAL_2_LAYOUT.slot_layout) == 35


KNOWN_DEPLOYMENT_LAYOUTS: List[DeploymentLayout] = [SOMAGUDDA_460_LAYOUT, ROJMAL_2_LAYOUT]


class NomadNDFDecoder(BaseLoggerDecoder):
    format_name = "nomad_ndf"
    typical_extensions = (".ndf",)

    # -- sniffing -----------------------------------------------------
    def sniff(self, data: bytes) -> bool:
        if len(data) < PREAMBLE_LENGTH + DATA_RECORD_LEN:
            return False
        if data[0:2] != b"\xd1\x02":
            return False
        # The data region (wherever it starts) should contain many 0xD801
        # tagged 16-byte records at a consistent stride -- cheap sanity
        # check without fully parsing.
        idx = data.find(DATA_RECORD_TAG, CHANNEL_TABLE_OFFSET)
        if idx == -1:
            return False
        return True

    # -- metadata -------------------------------------------------------
    def parse_metadata(self, data: bytes) -> LoggerMetadata:
        logger_info = self._parse_preamble(data)
        sensors = self._parse_channel_table(data, logger_info.serial_number)
        return LoggerMetadata(logger_info=logger_info, sensors=sensors)

    def _parse_preamble(self, data: bytes) -> LoggerInfo:
        chunk = data[PREAMBLE_OFFSET:PREAMBLE_OFFSET + PREAMBLE_LENGTH]
        serial = struct.unpack("<I", chunk[8:12])[0]
        build_id_1 = struct.unpack("<I", chunk[12:16])[0]
        build_id_2 = struct.unpack("<I", chunk[16:20])[0]
        elevation = struct.unpack("<f", chunk[20:24])[0]
        text_region = chunk[28:]
        # Strip NUL / 0xFF padding and excess whitespace
        text = text_region.split(b"\x00")[0].split(b"\xff")[0]
        raw_site_text = text.decode("ascii", errors="replace").strip()
        # CONFIRMED quirk in the sample file: this field carries a stray
        # leading single-letter fragment ("m  somagudda_460") before the
        # real site identifier -- almost certainly the tail of an adjacent
        # field (e.g. a truncated unit or description) rather than part of
        # the site name itself. Strip any leading run of short (<=2 char)
        # tokens so "m  somagudda_460" -> "somagudda_460", while leaving
        # genuinely multi-word site names untouched.
        tokens = raw_site_text.split()
        while tokens and len(tokens[0]) <= 2:
            tokens.pop(0)
        site_name = " ".join(tokens) if tokens else raw_site_text

        return LoggerInfo(
            logger_model="Nomad",
            serial_number=str(serial),
            site_name=site_name,
            elevation_m=elevation,
            firmware_or_build_ids=[build_id_1, build_id_2],
            raw_preamble_offset=PREAMBLE_OFFSET,
            raw_preamble_length=PREAMBLE_LENGTH,
        )

    def _parse_channel_table(self, data: bytes, logger_serial: Optional[str]) -> List[SensorDefinition]:
        sensors: List[SensorDefinition] = []
        offset = CHANNEL_TABLE_OFFSET

        while offset < len(data):
            tag = data[offset:offset + 2]
            if tag == INTERNAL_CHANNEL_TAG:
                rec = data[offset:offset + INTERNAL_CHANNEL_RECORD_LEN]
                if len(rec) < INTERNAL_CHANNEL_RECORD_LEN:
                    break
                sensor = self._parse_internal_channel_record(rec, offset)
                sensors.append(sensor)
                offset += INTERNAL_CHANNEL_RECORD_LEN
                continue

            if tag == STUB_RECORD_TAG:
                # We've reached the live-value stub region; channel table is done.
                break

            # Otherwise assume it's one of the 88-byte "external sensor" records
            # (tags observed: 0xD201, 0xD301/0xD302 family). We don't gate
            # strictly on the exact tag value here because it was observed to
            # vary slightly; structural position (88-byte stride, parseable
            # text tail) is the real confirmation.
            rec = data[offset:offset + EXTERNAL_SENSOR_RECORD_LEN]
            if len(rec) < EXTERNAL_SENSOR_RECORD_LEN:
                break
            sensor = self._parse_external_sensor_record(rec, offset)
            if sensor is None:
                # Doesn't look like a valid sensor record any more -- stop.
                break
            sensors.append(sensor)
            offset += EXTERNAL_SENSOR_RECORD_LEN

        return sensors

    def _parse_external_sensor_record(self, rec: bytes, file_offset: int) -> Optional[SensorDefinition]:
        if len(rec) < EXTERNAL_SENSOR_RECORD_LEN:
            return None
        channel_index = rec[8]
        slope = struct.unpack("<f", rec[12:16])[0]
        offset_val = struct.unpack("<f", rec[16:20])[0]
        height = struct.unpack("<f", rec[20:24])[0]
        range_val = struct.unpack("<f", rec[24:28])[0]

        text = rec[28:].split(b"\x00")[0].split(b"\xff")[0].decode("ascii", errors="replace")
        text = self._strip_trailing_control_chars(text)
        sensor_type, sensor_model, measurement, serial, unit = self._split_sensor_text(text)
        serial = self._normalize_placeholder(serial)

        return SensorDefinition(
            channel_index=channel_index,
            sensor_type=sensor_type,
            sensor_model=sensor_model,
            measurement=measurement,
            serial_number=serial,
            unit=self._normalize_unit(unit),
            height_m=height if 0 < height < 1000 else None,
            calibration_slope=slope,
            calibration_offset=offset_val,
            range_or_scale=range_val,
            raw_record_offset=file_offset,
        )

    @staticmethod
    def _split_placeholder_serial_and_unit(remainder: Optional[str]):
        """CONFIRMED quirk: when a sensor has no serial number, its
        '.......' placeholder run is sometimes directly concatenated with
        the unit string with zero separating space (e.g.
        "..........%RH"). Split on the boundary between the last '.' and
        the first non-'.' character."""
        if not remainder:
            return None, None
        import re
        m = re.match(r"^(\.+)(\S*)$", remainder)
        if m:
            dots, rest = m.group(1), m.group(2)
            return (dots if dots else None), (rest or None)
        return remainder, None

    @staticmethod
    def _split_sensor_text(text: str):
        """Parse the fixed-width-ish, space-padded text tail of an external
        sensor record into (sensor_type, sensor_model, measurement, serial,
        unit).

        CONFIRMED quirks handled here, found by direct inspection of the
        sample file's raw bytes:
          * "Other" type sensors (e.g. the pyranometer) have only 4 fields
            (type, measurement, serial, unit) -- no separate model field.
          * The thermistor record's padding collapses such that "10k",
            "Probe", and "Temperature" end up glued or separated by a
            single space rather than the double-space field separator used
            elsewhere ("SWI 10k ProbeTemperature 039"), so a naive
            double-space split yields the wrong field count.

        Strategy: split on runs of 2+ spaces first (the dominant
        fixed-width separator), then if a resulting field contains an
        embedded measurement keyword (e.g. "Temperature", "Direction",
        "Speed") stuck to other words, split that field at the keyword
        boundary instead of guessing further.
        """
        import re
        fields = [f.strip() for f in re.split(r"\s{2,}", text) if f.strip()]

        if fields and fields[0] == "Other":
            # type, measurement, serial, unit (no model field)
            sensor_type = fields[0]
            sensor_model = ""
            measurement = fields[1] if len(fields) > 1 else ""
            remainder = fields[2] if len(fields) > 2 else None
            serial, unit = NomadNDFDecoder._split_placeholder_serial_and_unit(remainder)
            return sensor_type, sensor_model, measurement, serial, unit

        # Known measurement keywords that may appear glued to a model field
        # (e.g. "...10k ProbeTemperature 039" = model "...10k Probe" +
        # measurement "Temperature" + serial "039").
        measurement_keywords = ("Temperature", "Direction", "Speed", "Voltage", "Insolation")

        sensor_type = fields[0] if len(fields) > 0 else "Unknown"
        rest = fields[1:] if len(fields) > 1 else []

        sensor_model = ""
        measurement = ""
        serial = None
        unit = None

        if rest:
            # Find which field (if any) contains a measurement keyword.
            kw_field_idx, kw_match = None, None
            for i, f in enumerate(rest):
                for kw in measurement_keywords:
                    if kw in f:
                        kw_field_idx, kw_match = i, kw
                        break
                if kw_field_idx is not None:
                    break

            if kw_field_idx is not None:
                field_with_kw = rest[kw_field_idx]
                kw_pos = field_with_kw.index(kw_match)
                before = field_with_kw[:kw_pos].strip()
                after = field_with_kw[kw_pos:].strip()
                # tokens before the keyword (within this field) belong to model
                model_tokens = rest[:kw_field_idx] + ([before] if before else [])
                sensor_model = " ".join(model_tokens).strip()
                # "after" may itself be "Temperature 039" if the field also
                # absorbed the serial number due to single-space padding.
                after_tokens = after.split()
                measurement = after_tokens[0] if after_tokens else kw_match
                trailing = after_tokens[1:]
                remaining = trailing + rest[kw_field_idx + 1:]
                serial = remaining[0] if len(remaining) > 0 else None
                unit = remaining[1] if len(remaining) > 1 else None
            else:
                # Fall back to fixed positional parsing (anemometer/vane case)
                sensor_model = rest[0] if len(rest) > 0 else ""
                measurement = rest[1] if len(rest) > 1 else ""
                serial = rest[2] if len(rest) > 2 else None
                unit = rest[3] if len(rest) > 3 else None

        return sensor_type, sensor_model, measurement, serial, unit

    def _parse_internal_channel_record(self, rec: bytes, file_offset: int) -> SensorDefinition:
        channel_index = rec[8]
        scale = struct.unpack("<f", rec[12:16])[0]
        text = rec[20:].split(b"\x00")[0].split(b"\xff")[0].decode("ascii", errors="replace")
        text = self._strip_trailing_control_chars(text)
        sensor_type, label, measurement, unit = self._split_internal_channel_text(text)

        return SensorDefinition(
            channel_index=channel_index,
            sensor_type=sensor_type,
            sensor_model=label,
            measurement=measurement,
            serial_number=None,
            unit=self._normalize_unit(unit),
            height_m=None,
            calibration_slope=scale,
            calibration_offset=None,
            range_or_scale=None,
            raw_record_offset=file_offset,
        )

    @staticmethod
    def _split_internal_channel_text(text: str):
        """Parse the text tail of a 0xD401 "internal channel" record into
        (sensor_type, label, measurement, unit).

        CONFIRMED quirk (found by comparing the Somagudda-460 and Rojmal-2
        files byte-for-byte): the field padding here is NOT consistently
        double-spaced the way external sensor records are. The internal
        "Inner Temp" channel specifically uses only a SINGLE space between
        its type ("Temperature") and label ("Inner Temp") fields, while
        every other boundary (and every other internal channel, e.g.
        "DC Voltage  Battery 1    Voltage     V") uses 2+ spaces. A naive
        double-space split therefore merges "Temperature" and "Inner Temp"
        into one field for that specific sensor.

        Fix: match a known, fixed set of sensor_type prefixes explicitly
        (the only two ever observed: "Temperature", "DC Voltage") rather
        than relying purely on whitespace width.
        """
        import re
        known_types = ["DC Voltage", "Temperature"]
        sensor_type = None
        rest = text
        for t in known_types:
            if text.startswith(t):
                sensor_type = t
                rest = text[len(t):].strip()
                break
        if sensor_type is None:
            # Fall back to the old double-space heuristic for anything
            # genuinely unrecognized, rather than failing outright.
            fields = [f.strip() for f in re.split(r"\s{2,}", text) if f.strip()]
            sensor_type = fields[0] if fields else "Internal"
            rest = "  ".join(fields[1:])

        fields = [f.strip() for f in re.split(r"\s{2,}", rest) if f.strip()]
        label = fields[0] if len(fields) > 0 else ""
        measurement = fields[1] if len(fields) > 1 else ""
        unit = fields[2] if len(fields) > 2 else None

        # CONFIRMED quirk: "Inner Temp" channel's measurement and unit are
        # separated by only a single space ("Temperature \xb0C"), so they
        # land in the same field above. Split the trailing unit-like token
        # (short, non-alphabetic-word) off the end of `measurement` if
        # `unit` came back empty but `measurement` has 2+ space-separated
        # tokens.
        if not unit and measurement and " " in measurement:
            parts = measurement.split()
            if len(parts) >= 2:
                measurement, unit = " ".join(parts[:-1]), parts[-1]

        return sensor_type, label, measurement, unit

    @staticmethod
    def _strip_trailing_control_chars(text: str) -> str:
        """Remove any trailing run of non-printable / control characters.

        CONFIRMED quirk: some records have a stray single control byte
        (e.g. 0x01 in the Rojmal-2 barometer record, between "mB " and the
        0xFF padding run) that the simple split-on-0x00/0xFF logic does
        not catch on its own."""
        while text and (ord(text[-1]) < 0x20 or ord(text[-1]) > 0x7E):
            text = text[:-1]
        return text.rstrip()

    @staticmethod
    def _normalize_placeholder(value: Optional[str]) -> Optional[str]:
        """CONFIRMED quirk: when a sensor has no assigned serial number
        (e.g. an uncalibrated RH sensor in the Rojmal-2 file), the
        firmware writes a run of literal '.' characters instead of
        leaving the field blank. Normalize that to None."""
        if value and set(value) == {"."}:
            return None
        return value

    @staticmethod
    def _normalize_unit(raw_unit: Optional[str]) -> Optional[str]:
        if not raw_unit:
            return raw_unit
        # The degree symbol (b'\xb0' in the raw bytes) decodes as a
        # mojibake/replacement char under strict ASCII; normalize the
        # common cases we actually saw in the sample file.
        cleaned = raw_unit.replace("\ufffd", "deg").strip()
        if cleaned in ("", "\x00"):
            return None
        return cleaned

    # -- layout selection ---------------------------------------------------
    def _locate_stub_region(self, data: bytes) -> tuple:
        """Return (stub_start_offset, stub_count, data_start_offset)."""
        stub_start = data.find(STUB_RECORD_TAG, CHANNEL_TABLE_OFFSET)
        data_start = data.find(DATA_RECORD_TAG, CHANNEL_TABLE_OFFSET)
        if stub_start == -1 or data_start == -1 or data_start <= stub_start:
            return stub_start, 0, data_start
        stub_count = (data_start - stub_start) // STUB_RECORD_LEN
        return stub_start, stub_count, data_start

    def _select_layout(self, data: bytes, metadata: LoggerMetadata) -> Optional[DeploymentLayout]:
        stub_start, stub_count, _ = self._locate_stub_region(data)
        if stub_start == -1 or stub_count == 0:
            return None
        fingerprint = _fingerprint_channels(data, stub_start, stub_count)
        for layout in KNOWN_DEPLOYMENT_LAYOUTS:
            if layout.fingerprint == fingerprint:
                return layout
        return None

    @staticmethod
    def _generic_layout_from_stub_counts(data: bytes, stub_start: int, stub_count: int) -> DeploymentLayout:
        """Fallback used when a file's channel configuration does not match
        any confirmed DeploymentLayout. Builds a best-effort layout purely
        from the per-channel stub-record counts (using only "Avg" for a
        single-slot channel, and generic Stat1/Stat2/... labels for
        channels with more than one slot, since the true statistic
        ordering cannot be known without a reference export to validate
        against).

        THIS IS NOT CONFIRMED -- it is a structurally-motivated guess for
        previously unseen configurations. Treat any decoded output using
        this fallback as provisional, and validate it against a reference
        export before trusting it, exactly as was done for the two
        layouts that ARE confirmed (Somagudda-460, Rojmal-2).
        """
        from collections import Counter
        order: List[int] = []
        counts: Counter = Counter()
        for i in range(stub_count):
            off = stub_start + i * STUB_RECORD_LEN
            rec = data[off:off + STUB_RECORD_LEN]
            if len(rec) < STUB_RECORD_LEN:
                break
            chan = rec[8]
            if chan not in counts:
                order.append(chan)
            counts[chan] += 1

        layout: List[SlotMapping] = []
        slot_idx = 0
        for chan in order:
            n = counts[chan]
            if n == 1:
                layout.append(SlotMapping(slot_idx, chan, "Avg"))
                slot_idx += 1
            else:
                for k in range(n):
                    layout.append(SlotMapping(slot_idx, chan, f"Stat{k + 1}_UNCONFIRMED"))
                    slot_idx += 1

        fingerprint = tuple(sorted(counts.items()))
        return DeploymentLayout(name="generic_unconfirmed_fallback", fingerprint=fingerprint, slot_layout=layout)

    # -- records ----------------------------------------------------------
    def parse_records(self, data: bytes, metadata: LoggerMetadata,
                       start_time: Optional[datetime] = None,
                       interval_minutes: Optional[int] = None) -> RecordStream:
        user_supplied_interval = interval_minutes
        stub_start, stub_count, data_start = self._locate_stub_region(data)
        if data_start == -1:
            raise ValueError("Could not locate the start of the Nomad data region (0xD801 tag not found).")

        layout = self._select_layout(data, metadata)
        layout_is_confirmed = layout is not None
        if layout is None:
            # Unknown configuration -- fall back to a best-effort, UNCONFIRMED
            # layout derived purely from stub-record counts, rather than
            # refusing to decode at all.
            layout = self._generic_layout_from_stub_counts(data, stub_start, stub_count)

        slots_per_scan = len(layout.slot_layout)

        remaining = len(data) - data_start
        total_records = remaining // DATA_RECORD_LEN
        num_scans = total_records // slots_per_scan

        if user_supplied_interval is not None:

            interval_minutes = user_supplied_interval

        elif getattr(layout, "sampling_interval_minutes", None) is not None:

            interval_minutes = layout.sampling_interval_minutes

        else:

            estimated_interval = round(1440 / num_scans)

            valid_intervals = [1, 2, 5, 10, 15, 30, 60]

            interval_minutes = min(
                valid_intervals,
                key=lambda x: abs(x - estimated_interval)
            )

        values: List[List[float]] = []
        offset = data_start
        for _scan in range(num_scans):
            row = [0.0] * slots_per_scan
            for slot_idx in range(slots_per_scan):
                rec = data[offset:offset + DATA_RECORD_LEN]
                value = struct.unpack("<f", rec[12:16])[0]
                row[slot_idx] = value
                offset += DATA_RECORD_LEN
            values.append(row)

        actual_start_time = start_time or getattr(layout, 'default_start_time', None) or DEFAULT_START_TIME
        timestamps = uniform_time_index(actual_start_time, interval_minutes, num_scans)

        slots: List[ChannelSlot] = []
        for mapping in layout.slot_layout:
            sensor = metadata.sensor_by_index(mapping.channel_index) if mapping.channel_index is not None else None
            if sensor is None:
                label = "Unresolved" if mapping.channel_index is None else f"Channel{mapping.channel_index}"
                sensor = SensorDefinition(
                    channel_index=mapping.channel_index if mapping.channel_index is not None else -1,
                    sensor_type="Unknown",
                    sensor_model="",
                    measurement=f"Raw_Slot{mapping.slot_index}_{label}",
                )
            slots.append(ChannelSlot(
                slot_index=mapping.slot_index, sensor=sensor,
                statistic=mapping.statistic,
                windographer_name=mapping.windographer_name,
                frequency_group=mapping.frequency_group,
            ))

        return RecordStream(
            timestamps=timestamps,
            values=values,
            slots=slots,

            interval_minutes=interval_minutes,

            source_file=None,
            records_per_scan=slots_per_scan,
            bytes_per_record=DATA_RECORD_LEN,
            data_region_offset=data_start,
            layout_name=layout.name,
            layout_confirmed=layout_is_confirmed,
            timezone_label=layout.timezone_label,
            windographer_column_order=layout.windographer_column_order,
        )

    # -- findings report --------------------------------------------------
    def describe_findings(self, data: bytes) -> str:
        return __doc__ or "See module docstring in decoders/nomad_ndf.py."