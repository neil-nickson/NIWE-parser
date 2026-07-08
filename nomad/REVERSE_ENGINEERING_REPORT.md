# Nomad NDF — Reverse-Engineering Findings Report

**File analyzed:** `data_source` (108,312 bytes, no file extension on disk)
**Cross-reference used:** `somagudda_460_10_min_Exported.txt` — a Windographer 6.0.9
text export of the same dataset (125 rows × 40 columns, 10-minute averages,
site "somagudda_460", logger serial 8772, elevation 599 m)
**Supporting document:** site installation / calibration report PDF (sensor
heights, serial numbers, calibration certificates)

This report documents what was found, how it was confirmed, and — just as
importantly — what was **not** resolved, so the decoder is not mistaken for
more complete than it is.

---

## 1. Methodology

Reverse engineering here followed a strict evidence discipline:

1. **Hex dump + printable-string scan** of the whole file to locate
   embedded metadata text.
2. **Tag-frequency / stride analysis**: find the most common short byte
   sequences, then histogram the gaps between repeated occurrences. A
   dominant gap is strong evidence of a fixed record size.
3. **Column-wise variability scan**: once a candidate record size was
   proposed, sample many consecutive records and check, byte-by-byte,
   which positions are constant (markers/padding) and which vary (data
   fields).
4. **Ground-truth cross-validation**: wherever a known engineering value
   existed (a calibration slope from a certificate, a sensor height from
   the install report, a 10-minute average from the Windographer export),
   search for that exact value as a float32 in the binary. Exact or
   near-exact matches confirm both the field's byte offset *and* its
   semantic meaning simultaneously — this was the single most powerful
   technique used.

Every claim below is labeled **CONFIRMED** (independently verified against
ground truth) or **INFERRED** (structurally well-supported but not
independently checked). This labeling is also embedded directly in the
decoder source code (`decoders/nomad_ndf.py`).

---

## 2. Overall File Layout

```
0x0000 .. 0x0040   File preamble record            (64 bytes,   1 record)
0x0040 .. 0x0410   Channel definition table        (multiple records,
                                                      88 or 68 bytes each)
0x0410 .. 0x0908   Per-channel "live value" stubs  (24 bytes each, all-NaN)
0x0908 .. EOF      Dense time-series data region   (16 bytes/value,
                                                      53 values/scan,
                                                      uniform 10-min step)
```

**CONFIRMED**: `0x908 + (53 slots × 125 scans × 16 bytes) = 108,312 bytes`
— this is an *exact* match to the file size, with zero leftover or
unaccounted-for bytes. This kind of clean closure across the entire file is
strong corroborating evidence that the layout above is correct, not a
coincidental partial match.

---

## 3. File Preamble (offset 0x0000, 64 bytes)

| Offset | Field | Value | Status |
|---|---|---|---|
| 0–2 | Record type tag | `0xD102` | CONFIRMED constant |
| 2–8 | "Session" field (2 bytes varying + 4-byte constant tail) | — | INFERRED |
| 8–12 | uint32 LE | **8772** | **CONFIRMED** — matches logger serial 08772 from install report |
| 12–16 | uint32 LE | 934918 | INFERRED — unknown, possibly build/firmware ID |
| 16–20 | uint32 LE | 5018843 | INFERRED — unknown, same caveats |
| 20–24 | float32 LE | **599.0** | **CONFIRMED** — matches site elevation 599 m |
| 24–28 | uint32 LE | 330 | INFERRED — unknown |
| 28–64 | ASCII text | **"somagudda\_460"** | **CONFIRMED** — exact site name match (after stripping a stray leading text fragment — see §6) |

No field in this preamble decodes to a sensible date/time under Unix
seconds, Unix milliseconds, or any other common epoch tried. **The file's
start timestamp is not recoverable from these bytes with the evidence
available.**

---

## 4. Channel Definition Table (offset 0x0040–0x0410)

Two record shapes, identified by structural position and a leading 2-byte
type tag:

### 4a. External sensor records — 88 bytes each

Covers the four anemometers, two wind vanes, the thermistor, and the
pyranometer (8 sensors total).

| Offset | Field | Status |
|---|---|---|
| 0–2 | Record type tag (`0xD201` / `0xD301`-family — varies slightly by sensor type) | CONFIRMED constant per-type |
| 2–8 | Session field, same shape as preamble | INFERRED |
| 8 | **Channel index** | **CONFIRMED**: 0–3 = anemometers, 16–19 = vane/thermistor/pyranometer |
| 9–12 | `0xFFFFFF` padding | INFERRED |
| 12–16 | float32: **calibration slope** | **CONFIRMED** — exact match to manufacturer calibration certificates (e.g. 0.7675, 0.76691, 0.76438, 0.76931 for the four anemometers) |
| 16–20 | float32: **calibration offset** | **CONFIRMED** — these exact values reappear verbatim in the Windographer export as placeholder values |
| 20–24 | float32: **mounting height (m)** | **CONFIRMED** — 80/78/50/20 m for anemometers, 80/50 m for vanes, 10 m for thermistor; exact match to install report |
| 24–28 | float32: per-type "range" constant | INFERRED — 180.0 for anemometers/thermistor, 360.0 for vanes; plausible full-scale range, not independently confirmed |
| 28–88 | ASCII text: type \| model \| measurement \| serial \| unit | **CONFIRMED** via direct string read |

### 4b. Internal channel records — 68 bytes each

Covers internal temperature and the three voltage channels (battery 1,
battery 2, 12 V supply) — 4 sensors total.

| Offset | Field | Status |
|---|---|---|
| 0–2 | Record type tag `0xD401` | CONFIRMED constant |
| 8 | Channel index | CONFIRMED: 32–35 (0x20–0x23), sequential after external sensors |
| 12–16 | float32: small scale factor (~0.0163 for batteries) | INFERRED — plausible ADC/voltage-divider scale, not independently confirmed against a known voltage reading |
| 20–68 | ASCII text: type \| label \| measurement \| unit | CONFIRMED via direct string read |

**Total: 12 channels declared** (8 external sensors + 4 internal channels).

---

## 5. Per-Channel "Live Value" Stub Records (offset 0x0410–0x0908)

53 records of 24 bytes each, immediately following the channel table.
Structurally very clear (CONFIRMED): each has a `0xD701` tag, a channel
index byte, and a value field that is always `0xFFFFFFFF` (NaN). The count
— 53 — exactly matches the number of value "slots" per scan in the dense
data region below, which is a strong internal consistency check.

**INFERRED interpretation**: this looks like a "last known value" cache
the firmware initializes once at file creation and never updates inside
the exported file itself. Not required for decoding; used here only as a
structural cross-check.

---

## 6. Dense Time-Series Data Region (offset 0x0908 onward)

The entire remainder of the file is one continuous, **unbroken** stream of
16-byte records tagged `0xD801` — confirmed by scanning all 6,625 records
in the sample file with zero deviations from the tag.

| Offset | Field | Status |
|---|---|---|
| 0–2 | Record type tag `0xD801` | CONFIRMED constant, 0 breaks in 6,625 records |
| 2–6 | Varying 4-byte field | INFERRED to be a per-sample checksum/hash, **not a timestamp** — verified non-monotonic and does not decode to any sensible date |
| 6–8 | Locally-constant 2-byte field | INFERRED — part of the same "session" pattern seen elsewhere |
| 8 | uint8 sequence counter, +1 every record, wraps at 256 | CONFIRMED structurally |
| 9–12 | Constant marker bytes (`0x01 0x44 0x22`) | CONFIRMED — `0x4422` LE doubles as the logger serial 8772 reused as a fixed marker |
| 12–16 | **float32 LE: the actual sensor value, already in final engineering units** | **CONFIRMED** — every mapped slot matched the Windographer reference export to better than 1% relative tolerance across all 125 scans (commonly matching to the 4th–5th decimal digit) |

**Important finding**: the values stored are *already calibrated* (m/s,
degrees, °C, W/m², V) — **not** raw ADC counts or frequencies requiring
the calibration slope/offset from §4 to be applied. The Nomad logger
itself performs calibration before writing the file; the calibration table
is retained as documentation/metadata, not as a transform you need to
apply during decoding.

Each scan = exactly 53 consecutive 16-byte records. The slot → meaning
mapping (`SLOT_LAYOUT` in `decoders/nomad_ndf.py`) was derived by brute-force
matching every one of the 53 raw values, across all 125 scans, against
all 40 columns of the reference export, and was independently re-verified
for every direction/temperature/insolation channel by direct inspection.
13 of the 53 slots per scan are internal/diagnostic values with **no**
corresponding column in the reference export (battery voltages, internal
temperature, and a handful of raw diagnostic fields for the vanes,
thermistor, and pyranometer) — these are decoded and exported, but without
a reference cross-check, and are labeled accordingly.

---

## 7. Timestamps

**Not found in the binary.** Despite an extensive search (every preamble
field, every per-record varying field, multiple epoch interpretations),
no field in the file decodes to a sensible date/time for this 2012-era
dataset. The decoder therefore reconstructs the time axis from a supplied
**start time + fixed interval** rather than from embedded bytes:

- Default start time: `2012-03-13 03:10:00` (confirmed against the
  reference export's first row)
- Default interval: 10 minutes (confirmed uniform across all 125 reference
  rows, zero gaps)

Both are overridable via `main.py --start-time` / `--interval-minutes` for
other Nomad files, since the true start time is logger/download-session
specific and cannot be derived from the file alone with current evidence.

---

## 8. Known Limitations / Honesty Notes

- Several fields are labeled INFERRED rather than CONFIRMED — in
  particular, two unidentified uint32 fields in the preamble, the
  per-record "session" fields scattered throughout the file, the per-type
  "range" constant in sensor records, and the small scale factor on the
  internal voltage channels. These did not block successful decoding (the
  confirmed fields were sufficient), but they represent real unknowns.
- The per-record 4-byte varying field in the data region (offset 2–6 of
  each 16-byte record) is confidently ruled out as a timestamp, but its
  true purpose (most likely a checksum) was not independently confirmed.
- This decoder was built and validated against **one** file from **one**
  site. Field widths, channel counts, and especially the slot layout
  (`SLOT_LAYOUT`) are specific to a 4-anemometer / 2-vane / 1-thermistor /
  1-pyranometer / 4-internal-channel configuration. A Nomad file with a
  different sensor configuration (e.g. 3 anemometers, no pyranometer)
  will very likely have a different number of slots per scan and will
  need its slot mapping re-derived — the decoder does not yet generalize
  this automatically (see §9).

---

## 9. Suggestions for Improving Accuracy

If additional reference data becomes available, accuracy and robustness
can be improved as follows, roughly in order of expected payoff:

1. **A second `.ndf` file with a different sensor configuration**, ideally
   with its own Windographer/reference export. This would let the slot
   layout be derived as a *function* of the channel table (e.g. "N
   anemometer channels × 7 slots each, then M vane channels × 6 slots
   each...") rather than the current fixed, hand-confirmed table for this
   one configuration — directly enabling the "universal decoder" goal.
2. **A reference export that includes the currently-unmapped internal
   channels** (battery voltages, internal temperature) would let those 13
   currently-unverified slots be confirmed the same way the other 40
   were.
3. **Any documentation, even partial, of the Nomad firmware's file format**
   (from Vaisala/NRG/Second Wind support, or a firmware/SDK changelog)
   would let the several INFERRED-only fields (build IDs, range constants,
   the per-record "session"/checksum field) be resolved with certainty
   instead of structural guesswork.
4. **A file with a *known* logger clock start time recorded independently**
   (e.g. from a field technician's download log) would let us test the
   two unidentified preamble uint32 fields against that exact value,
   potentially recovering an embedded timestamp encoding we have not yet
   guessed correctly (different epoch, different units, or a non-obvious
   bit-packing).
5. **A file spanning a flagged/invalid data period with known cause**
   (e.g. a logged sensor fault) would let us confirm whether the
   `TimeOfMax`/`TimeOfMin` slots are sample-index values (current working
   assumption, based on their integer-like values such as 117.0, 104.0)
   or something else, and confirm the invalid-data placeholder behavior
   noted in §6.

---

## 10. Update: Generalization Findings from a Second Site (ROJMAL-2)

A second, independently sourced file became available after the initial
report above was written: an Inox Wind Ltd. installation report for site
**ROJMAL-2** (logger serial **9601**, GJ-11/Rojmal-2), its raw `.NDF`
binary (`01-00001.NDF`, 82,480 bytes), and **three** independent reference
exports: a 144-row/36-column 10-minute Windographer export, a
1440-row/1-column 1-minute Windographer export, and matching CSVs. This
section documents what changed, what was confirmed, and — critically —
what this second file proves does **NOT** generalize from the first.

### 10.1 What generalized perfectly

- **Overall file layout** (preamble → channel table → stub records →
  dense data region) is structurally identical between the two files.
- **Preamble fields**: logger serial number at the same byte offset
  (CONFIRMED: 9601, matching the install report), site name text region
  at the same offset (with the same stray leading-fragment quirk seen in
  the first file — now confirmed to be a structural property of the
  format, not a Somagudda-specific artifact).
- **External sensor record fields** (88 bytes: tag, channel index,
  calibration slope, calibration offset, height, "range", text) are at
  identical byte offsets and decode correctly for entirely new sensor
  types not seen in the first file — **Barometer** (slope=100.0,
  offset=590.0, exact match to the install report's Table 2) and
  **Humidity/RH sensor**.
- **Internal channel scale factors are IDENTICAL across both files**
  (0.01632 for both battery channels, 0.02187 for the 12V channel in
  *both* Somagudda and Rojmal-2) despite being different sites, different
  installation dates (2010 vs ~2012), and different logger serials. This
  strongly suggests these are fixed Nomad 2 hardware constants (e.g. a
  voltage-divider ratio baked into the logger's analog front-end), not
  per-site calibration values — upgraded from INFERRED to a
  well-supported INFERRED-but-cross-confirmed status.
- **Dense data region values are already in final engineering units**,
  confirmed again via direct cross-validation against three independent
  reference exports (10-min export: 13 channels checked across all 144
  scans, max deviation < 0.05, consistent with display rounding; 1-min
  export: see §10.3).

### 10.2 What did NOT generalize — the key finding

**The number of data slots a channel occupies per scan is not a fixed
property of sensor type.** Somagudda's anemometers each used 7 slots
(Avg, SD, Gust, TimeOfMax, Raw, TimeOfMin, Sample); Rojmal-2's anemometers
each used only 3 slots (Avg, SD, Gust). This is a deployment/firmware
configuration choice, not a Nomad-wide constant — which is why the
decoder was refactored (see `decoders/nomad_ndf.py`,
`DeploymentLayout`/`KNOWN_DEPLOYMENT_LAYOUTS`) from a single hardcoded
slot table into a **fingerprint-keyed registry** of independently
confirmed layouts, selected automatically per file, with a clearly-labeled
UNCONFIRMED fallback for any future configuration that matches neither.

A partially-useful structural clue was tested: the count of 24-byte
"stub" records per channel (immediately preceding the dense data region)
often equals that channel's true slot count. This held for 13 of 14
channels in the Rojmal-2 file but **overstated by 1** for one wind vane
(stub count 2, true slot count 1 — that vane's "SD" stub apparently
exists structurally but is genuinely a 1-minute-only metric, not exported
at 10-minute resolution at all — see §10.3). The stub count is therefore
used only as a fingerprint/disambiguation aid, never as the sole source
of truth for a layout's statistic labels.

### 10.3 A resolved mystery: ten previously "unknown raw" slots

The Rojmal-2 file's dense data region has 10 leading slots per scan (out
of 35) that could not be matched to any column in the 10-minute reference
export and were not integer-like (ruling out a TimeOfMax/TimeOfMin
sample-index interpretation). They were initially exported as
`Raw_Unknown_0` .. `Raw_Unknown_9`.

The companion **1-minute** Windographer export — a single column,
"A6-NRG 200P Vector StdDev [°]", 1440 rows — resolved this completely.
Its first 10 values matched the file's 10 previously-unidentified slots
to **full float32 precision** for the first 10-minute scan:

```
1-min export row 0-9:  0.33385  0.34080  0.57722  2.9644  1.5338
                        0.79151  1.3636   0.52171  0.29663 0.29198
decoded slots 0-9:     0.333847 0.340803 0.577225 2.964396 1.533836
                        0.791510 1.363642 0.521711 0.296631 0.291980
```

**Confirmed finding**: these 10 slots are the ten individual *1-minute*
samples of wind vane #2's (channel 19, "Dir 48m SE", serial 6233, model
NRG 200P) vector standard deviation, stored raw inside each 10-minute
scan rather than being pre-aggregated by the logger. This also explains
the one stub-count mismatch noted in §10.2: vane #2's apparent "2 stub
slots" correspond to its normal 10-minute Avg+SD pair, while these 10
extra 1-minute sub-samples belong structurally to the same channel but
are a separate, higher-resolution data stream interleaved into the same
scan. This was only discoverable because a 1-minute reference export
happened to be available — a good illustration of why the suggestion in
§9.1 (multiple resolutions of reference export per file) is high-value
for future reverse-engineering work on this format.

### 10.4 New parsing edge cases discovered and fixed

Direct byte-level comparison between the two files' text fields surfaced
several format quirks that the original (Somagudda-only) text parser
did not handle, all fixed in `decoders/nomad_ndf.py`:

- **Inconsistent field padding**: most fields are separated by 2+ spaces,
  but the internal "Inner Temp" channel separates its type and label
  fields with only a single space, and its measurement and unit fields
  the same way. Fixed via explicit known-vocabulary matching
  (`_split_internal_channel_text`) rather than relying purely on
  whitespace width.
- **Glued placeholder + unit fields**: a sensor with no assigned serial
  number (the RH/humidity sensor) has its serial-placeholder dots and
  its unit string concatenated with zero separating space
  (`"..........%RH"`). Fixed via `_split_placeholder_serial_and_unit`.
- **Stray control bytes in padding**: the barometer record has a single
  stray `0x01` byte between its unit text and the `0xFF` padding run,
  which the original `0xFF`-only split missed. Fixed via
  `_strip_trailing_control_chars`.
- **Two sensors at the same height**: Rojmal-2 has two anemometers both
  at 80m (pointed SE and NW respectively). The exporter now detects
  column-name collisions and disambiguates using the sensor's serial
  number (e.g. `WindSpeed_80m_SN13077` / `WindSpeed_80m_SN13082`) rather
  than silently overwriting one channel's data with another's in
  wide-format export — this was a real bug caught only by testing
  against a file with this sensor configuration.
- **Decimal heights truncated**: a 33.5m anemometer's height was being
  truncated to "33m" in column names due to an `int()` cast; fixed to
  preserve the decimal (`WindSpeed_33.5m`).
- **Unexplained vocabulary**: the anemometer "model" field reads
  literally as `"Maximum #40"` in the Rojmal-2 file rather than a
  recognizable model string like Somagudda's `"SWI C3"`. This was
  preserved faithfully rather than guessed at — it may be an
  unconfigured firmware default for that field, but this is NOT
  confirmed and is flagged here as an open question rather than
  resolved.

### 10.5 Updated suggestions for further accuracy improvements

Given the above, the highest-value next steps are now:

1. **A third file with yet another sensor configuration** (ideally one
   with more anemometers/vanes than either current layout, to stress-test
   the fingerprint registry and the generic fallback path) — this is the
   single most valuable input, exactly as predicted in the original §9.1.
2. **A 1-minute reference export for the Somagudda file**, if one can be
   regenerated, to check whether Somagudda's own currently-unconfirmed
   "Raw1/Raw2/Raw3" slots have a similar 1-minute-sub-sample explanation
   to the one found here for Rojmal-2.
3. **Confirming or refuting the "Maximum #40" anemometer model-field
   finding** against Nomad/SecondWind firmware documentation or a
   technician familiar with this logger's configuration utility, since it
   currently sits as faithfully-preserved-but-unexplained raw data.
