"""Read either carrier export format and normalise it to one set of column names.

The carrier changed its Spiff Dashboard export in Dec 2026. The columns the
audit needs were renamed, and ``Sub Type`` went from a mostly-blank column whose
only value was ``TWP`` to a column that names every row:

    Wireless Activation   an ordinary activation
    DeviceProtection      the protection line item (what TWP used to be)
    Upgrade Activation    a device upgrade - stated outright, no longer inferred

Everything downstream works off the OLD names, so this module renames the new
ones back and leaves an old-format file untouched. Add a new spelling to
COLUMN_ALIASES and the rest of the app needs no change.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import pandas as pd

#: canonical name -> the spellings seen in the wild, newest last.
COLUMN_ALIASES: Dict[str, Tuple[str, ...]] = {
    "Rebate": ("Rebate", "Device Promo Rebate"),
    "Activation Order": ("Activation Order", "Activation Order Number"),
    "Fee's Margin": ("Fee's Margin", "Fees Margin"),
    "Carrier Name": ("Carrier Name", "Carrier"),
    "Wallet Funding Amount": (
        "Wallet Funding Amount",
        "Activation Wallet Funding Amount",
    ),
    "BAN": ("BAN", "Customer ID (BAN)"),
    "BIN": ("BIN", "Commission Reference Number/BIN"),
    "POS Invoice": ("POS Invoice", "Activation Invoice", "POS TXN ID"),
    "Activation Type": ("Activation Type", "New/Add/or Upgrade"),
    "Additional Bonus Spiff": (
        "Additional Bonus Spiff",
        "Additional Bonus Spiff Month 1",
    ),
}

#: Sub Type values, lower-cased.
PROTECTION_SUB_TYPES: Tuple[str, ...] = ("twp", "deviceprotection", "device protection")
UPGRADE_SUB_TYPES: Tuple[str, ...] = ("upgrade activation",)
#: values that only the new export uses - their presence means Sub Type is
#: populated for every row, so it can be trusted to name upgrades.
NEW_FORMAT_SUB_TYPES: Tuple[str, ...] = ("wireless activation", "upgrade activation")

#: the column holding branded/byop is named differently in each export, so it is
#: found by its values rather than its name. These are checked first, in order.
ACTIVATION_TYPE_CANDIDATES: Tuple[str, ...] = (
    "Activation Type 2",
    "Device Type",
    "Activation Type",
)
ACTIVATION_TYPE_VALUES = {"byop", "branded"}

CANONICAL_ACTIVATION_COL = "Activation Type 2"


def sub_type_lower(frame: pd.DataFrame) -> pd.Series:
    if "Sub Type" not in frame.columns:
        return pd.Series("", index=frame.index, dtype=str)
    return frame["Sub Type"].fillna("").astype(str).str.strip().str.lower()


def find_activation_type_col(frame: pd.DataFrame) -> Optional[str]:
    """The column carrying branded/byop, wherever the carrier put it.

    Checks the known names first, then every remaining column, so a future
    rename is picked up without an edit here.
    """
    def carries_values(name: str) -> bool:
        return (
            name in frame.columns
            and frame[name]
            .astype(str)
            .str.strip()
            .str.lower()
            .isin(ACTIVATION_TYPE_VALUES)
            .any()
        )

    for candidate in ACTIVATION_TYPE_CANDIDATES:
        if carries_values(candidate):
            return candidate
    for candidate in frame.columns:
        if candidate not in ACTIVATION_TYPE_CANDIDATES and carries_values(candidate):
            return str(candidate)
    return None


def normalize_columns(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """Rename a report's columns to the canonical set.

    Returns the frame and a {canonical: original} map of what was renamed, so
    the app can show which export format it is looking at.
    """
    frame = df.copy()
    frame.columns = [str(c).strip() for c in frame.columns]
    renamed: Dict[str, str] = {}

    for canonical, spellings in COLUMN_ALIASES.items():
        if canonical in frame.columns:
            continue
        for spelling in spellings:
            if spelling in frame.columns:
                frame = frame.rename(columns={spelling: canonical})
                renamed[canonical] = spelling
                break

    # branded/byop: copy to the canonical name so the audit always finds it
    source = find_activation_type_col(frame)
    if source and source != CANONICAL_ACTIVATION_COL:
        frame[CANONICAL_ACTIVATION_COL] = frame[source]
        renamed[CANONICAL_ACTIVATION_COL] = source
    elif source is None and CANONICAL_ACTIVATION_COL not in frame.columns:
        # no branded/byop anywhere: leave an empty column so rules that read it
        # simply never match, instead of raising
        frame[CANONICAL_ACTIVATION_COL] = ""
        renamed[CANONICAL_ACTIVATION_COL] = "(not present)"

    return frame, renamed


def states_activation_sub_type(frame: pd.DataFrame) -> bool:
    """True when Sub Type uses the new vocabulary and names every row's kind."""
    return bool(sub_type_lower(frame).isin(NEW_FORMAT_SUB_TYPES).any())


def describe_format(frame: pd.DataFrame, renamed: Dict[str, str]) -> str:
    """One line naming which export this is, for the UI."""
    if states_activation_sub_type(frame):
        return "New export (Dec 2026) - Sub Type names each row's kind"
    if renamed:
        return "Renamed columns detected - mapped to the standard names"
    return "Original export format"


def _decode(data: bytes) -> str:
    """Bytes -> text. Carrier CSVs have shown up as utf-8 and as cp1252."""
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


#: words that identify the real header row, so preamble above it can be skipped
HEADER_MARKERS: Tuple[str, ...] = ("imei", "sku", "sub type", "user name", "date")


def find_header_row(lines: List[str], max_scan: int = 40) -> int:
    """Index of the row that looks like column headers.

    Carrier CSVs sometimes carry a title, a date and an account number above the
    table. The header is the first line in which several known column names
    appear, so a one-line title or a five-line block are handled the same way.
    """
    best_row, best_hits = 0, 0
    for i, line in enumerate(lines[:max_scan]):
        low = line.lower()
        hits = sum(marker in low for marker in HEADER_MARKERS)
        if hits > best_hits:
            best_row, best_hits = i, hits
        if hits >= 3:
            return i
    return best_row if best_hits >= 2 else 0


#: delimiters a "csv" from this carrier has actually used
DELIMITERS: Tuple[str, ...] = (",", "\t", ";", "|")


def sniff_delimiter(header_line: str) -> str:
    """Whichever delimiter the header row uses most - it has ~58 of them.

    More reliable here than csv.Sniffer, which guesses from a sample and has
    picked the wrong character on these files.
    """
    counts = {d: header_line.count(d) for d in DELIMITERS}
    best = max(counts, key=counts.get)
    return best if counts[best] else ","


#: file signatures, because the extension lies: the carrier's "CSV" download is
#: sometimes an xlsx workbook that merely ends in .csv.
ZIP_MAGIC = b"PK\x03\x04"              # .xlsx / .xlsm are ZIP archives
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # legacy .xls


def looks_like_excel(data: bytes) -> bool:
    """True when the bytes are a workbook, whatever the file is called."""
    return data.startswith(ZIP_MAGIC) or data.startswith(OLE2_MAGIC)


def read_report(data: bytes, filename: str) -> pd.DataFrame:
    """Read an uploaded report into a DataFrame, trusting content over name.

    The format is decided by the file's first bytes, not its extension - the
    carrier has shipped an xlsx workbook named ".csv", and a genuine CSV named
    ".xls" is just as possible. A real text file is then parsed with its own
    delimiter sniffed and any preamble rows above the header skipped.
    """
    import io

    if looks_like_excel(data):
        return pd.read_excel(io.BytesIO(data))

    text = _decode(data)
    lines = text.splitlines()
    start = find_header_row(lines)
    body = "\n".join(lines[start:])
    separator = sniff_delimiter(lines[start])
    return pd.read_csv(io.StringIO(body), sep=separator, engine="python")
