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


def read_report(data: bytes, filename: str) -> pd.DataFrame:
    """Read an uploaded .xls/.xlsx/.xlsm/.csv report into a DataFrame."""
    import io

    if filename.lower().endswith(".csv"):
        # carrier CSVs have shown up as utf-8 and as cp1252
        for encoding in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return pd.read_csv(io.BytesIO(data), encoding=encoding)
            except UnicodeDecodeError:
                continue
        return pd.read_csv(io.BytesIO(data), encoding="latin-1", errors="replace")
    return pd.read_excel(io.BytesIO(data))
