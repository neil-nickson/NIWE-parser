"""
full_validation.py
------------------
Comprehensive 5-phase validation of the Nomad parser against Windographer
reference exports. Covers ROJMAL-2 (10min + 1min) and somagudda_460 (10min).
"""
import pandas as pd
import numpy as np
import sys
import os


def load_windographer_ref(path, sep='\t'):
    """Load a Windographer reference export, skipping the 14-row metadata header."""
    df = pd.read_csv(path, sep=sep, skiprows=14)
    df.columns = df.columns.str.strip()
    return df


def load_parser_output(path):
    """Load our parser's Excel output, skipping the 14-row metadata header."""
    df = pd.read_excel(path, sheet_name="Data", skiprows=14)
    df.columns = df.columns.str.strip()
    return df


def compare_metadata(ref_path, gen_path, sep='\t'):
    """Compare the first 14 metadata lines."""
    with open(ref_path, 'r') as f:
        ref_lines = [f.readline().strip() for _ in range(14)]

    import openpyxl
    wb = openpyxl.load_workbook(gen_path)
    ws = wb['Data']
    gen_lines = []
    for r in range(1, 15):
        val = ws.cell(r, 1).value
        gen_lines.append(str(val).strip() if val else '')

    print("  METADATA COMPARISON")
    print("  " + "-" * 70)
    all_match = True
    for i, (r, g) in enumerate(zip(ref_lines, gen_lines), 1):
        status = "MATCH" if r == g else "DIFF"
        if status != "MATCH":
            all_match = False
        if status != "MATCH" or i <= 8:
            print(f"  Row {i:2d}: {status}")
            if status != "MATCH":
                print(f"         REF: {r}")
                print(f"         GEN: {g}")
    if all_match:
        print("  All 14 metadata rows MATCH ✓")
    print()


def validate_dataset(name, ref_path, gen_path, ref_sep='\t'):
    """Full validation of one dataset."""
    print("=" * 80)
    print(f"  DATASET: {name}")
    print("=" * 80)

    df_ref = load_windographer_ref(ref_path, sep=ref_sep)
    df_gen = load_parser_output(gen_path)

    # --- Row count ---
    print(f"\n  ROW COUNT")
    print(f"    Reference: {len(df_ref)}")
    print(f"    Parser:    {len(df_gen)}")
    row_match = len(df_ref) == len(df_gen)
    print(f"    Status:    {'MATCH ✓' if row_match else 'MISMATCH ✗'}")

    # --- Column count ---
    print(f"\n  COLUMN COUNT")
    print(f"    Reference: {len(df_ref.columns)}")
    print(f"    Parser:    {len(df_gen.columns)}")

    # --- Column names ---
    ref_cols = list(df_ref.columns)
    gen_cols = list(df_gen.columns)

    missing = set(ref_cols) - set(gen_cols)
    extra = set(gen_cols) - set(ref_cols)

    print(f"\n  COLUMN NAME CHECK")
    if not missing and not extra:
        print(f"    Column names: EXACT MATCH ✓")
    else:
        if missing:
            print(f"    MISSING from parser ({len(missing)}):")
            for c in sorted(missing):
                print(f"      - {c}")
        if extra:
            print(f"    EXTRA in parser ({len(extra)}):")
            for c in sorted(extra):
                print(f"      + {c}")

    # --- Column order ---
    print(f"\n  COLUMN ORDER CHECK")
    common_ordered_ref = [c for c in ref_cols if c in set(gen_cols)]
    common_ordered_gen = [c for c in gen_cols if c in set(ref_cols)]
    if common_ordered_ref == common_ordered_gen:
        print(f"    Column order: EXACT MATCH ✓")
    else:
        print(f"    Column order: MISMATCH ✗")
        for i, (r, g) in enumerate(zip(common_ordered_ref, common_ordered_gen)):
            if r != g:
                print(f"      Col {i+1}: REF='{r}' vs GEN='{g}'")

    # --- Timestamp check ---
    ts_col_ref = ref_cols[0]
    ts_col_gen = gen_cols[0]
    print(f"\n  TIMESTAMP CHECK")
    print(f"    Reference header: '{ts_col_ref}'")
    print(f"    Parser header:    '{ts_col_gen}'")
    print(f"    Header match:     {'MATCH ✓' if ts_col_ref == ts_col_gen else 'MISMATCH ✗'}")

    # Compare first/last timestamps
    min_rows = min(len(df_ref), len(df_gen))
    ref_ts_first = str(df_ref.iloc[0, 0]).strip()
    gen_ts_first = str(df_gen.iloc[0, 0]).strip()
    ref_ts_last = str(df_ref.iloc[min_rows-1, 0]).strip()
    gen_ts_last = str(df_gen.iloc[min_rows-1, 0]).strip()
    print(f"    First timestamp:")
    print(f"      REF: {ref_ts_first}")
    print(f"      GEN: {gen_ts_first}")
    print(f"      {'MATCH ✓' if ref_ts_first == gen_ts_first else 'MISMATCH ✗'}")
    print(f"    Last timestamp:")
    print(f"      REF: {ref_ts_last}")
    print(f"      GEN: {gen_ts_last}")
    print(f"      {'MATCH ✓' if ref_ts_last == gen_ts_last else 'MISMATCH ✗'}")

    # --- Per-column value comparison ---
    print(f"\n  PER-COLUMN DATA COMPARISON")
    print(f"  {'Column':<47s} {'MaxErr':>8s} {'MeanErr':>8s} {'%Match':>7s} {'Status'}")
    print(f"  {'-'*47} {'-'*8} {'-'*8} {'-'*7} {'-'*20}")

    common_cols = [c for c in ref_cols if c in set(gen_cols) and c != ref_cols[0]]

    all_statuses = []
    for col in common_cols:
        val_ref = pd.to_numeric(df_ref[col], errors='coerce').values[:min_rows]
        val_gen = pd.to_numeric(df_gen[col], errors='coerce').values[:min_rows]

        abs_err = np.abs(val_ref - val_gen)
        # Exclude NaN comparisons
        valid_mask = ~np.isnan(abs_err)
        if valid_mask.sum() == 0:
            print(f"  {col:<47s} {'N/A':>8s} {'N/A':>8s} {'N/A':>7s} NO VALID DATA")
            all_statuses.append("NO DATA")
            continue

        max_err = np.nanmax(abs_err)
        mean_err = np.nanmean(abs_err)
        pct_match = (abs_err[valid_mask] < 0.01).sum() / valid_mask.sum() * 100

        if max_err < 0.001:
            status = "MATCH"
        elif max_err < 0.01:
            status = "MATCH"
        elif max_err < 0.1:
            status = "ROUNDING DIFFERENCE"
        elif max_err < 1.0:
            status = "SCALING ERROR"
        else:
            status = "MAPPING ERROR"

        all_statuses.append(status)
        marker = "✓" if "MATCH" in status or "ROUNDING" in status else "✗"
        print(f"  {col:<47s} {max_err:>8.4f} {mean_err:>8.4f} {pct_match:>6.1f}% {status} {marker}")

    # --- Summary ---
    print()
    print(f"  {'='*80}")
    print(f"  SUMMARY for {name}")
    print(f"  {'='*80}")
    print(f"  Rows:            {'MATCH' if row_match else 'MISMATCH'}")
    print(f"  Column names:    {'MATCH' if not missing and not extra else 'ISSUES'}")
    print(f"  Column order:    {'MATCH' if common_ordered_ref == common_ordered_gen else 'MISMATCH'}")
    print(f"  Timestamp header:{'MATCH' if ts_col_ref == ts_col_gen else 'MISMATCH'}")

    match_count = sum(1 for s in all_statuses if s in ("MATCH",))
    rounding_count = sum(1 for s in all_statuses if s == "ROUNDING DIFFERENCE")
    error_count = sum(1 for s in all_statuses if s in ("SCALING ERROR", "MAPPING ERROR"))
    print(f"  Data columns:    {match_count} MATCH, {rounding_count} ROUNDING, {error_count} ERROR")

    overall = "PASS" if error_count == 0 and row_match and not missing and not extra else "NEEDS FIXING"
    print(f"  OVERALL:         {overall}")
    print()
    return overall


def main():
    basedir = os.path.dirname(os.path.abspath(__file__))

    results = {}

    # --- Somagudda 10-min ---
    ref = os.path.join(basedir, "ref_somagudda_10min.txt")
    gen = os.path.join(basedir, "outputs", "somagudda_10min.xlsx")
    if os.path.exists(ref) and os.path.exists(gen):
        results["somagudda_10min"] = validate_dataset(
            "somagudda_460 (10-min)", ref, gen, ref_sep='\t')
    else:
        print(f"SKIP somagudda_10min: ref={os.path.exists(ref)} gen={os.path.exists(gen)}")

    # --- ROJMAL-2 10-min ---
    ref = os.path.join(basedir, "ref_ROJMAL2_10min.txt")
    gen = os.path.join(basedir, "outputs", "02-00001_10min.xlsx")
    if os.path.exists(ref) and os.path.exists(gen):
        results["ROJMAL2_10min"] = validate_dataset(
            "ROJMAL-2 (10-min)", ref, gen, ref_sep='\t')
    else:
        print(f"SKIP ROJMAL2_10min: ref={os.path.exists(ref)} gen={os.path.exists(gen)}")

    # --- ROJMAL-2 1-min ---
    ref = os.path.join(basedir, "ref_ROJMAL2_1min.txt")
    gen = os.path.join(basedir, "outputs", "01-00001_1min.xlsx")
    if os.path.exists(ref) and os.path.exists(gen):
        results["ROJMAL2_1min"] = validate_dataset(
            "ROJMAL-2 (1-min)", ref, gen, ref_sep='\t')
    else:
        print(f"SKIP ROJMAL2_1min: ref={os.path.exists(ref)} gen={os.path.exists(gen)}")

    # --- Final verdict ---
    print("\n" + "=" * 80)
    print("  FINAL RESULTS")
    print("=" * 80)
    for name, result in results.items():
        print(f"  {name:<25s} {result}")


if __name__ == "__main__":
    main()
