from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


QUARTERS = ("Q1", "Q2")
REPORT_DATES = {"2026-03-31": "Q1", "2026-06-30": "Q2"}
POSITION_KEY = ["issuer", "cusip", "put_call"]
ASSET_TYPES = ("Direct", "Call", "Put")
POSITION_ACTIONS = ("New", "Closed", "Added", "Trimmed", "Unchanged")
REQUIRED_COLUMNS = {
    "issuer",
    "cusip",
    "put_call",
    "shares_or_principal_amt",
    "value_usd",
    "report_date",
}


def load_positions(csv_path: str | Path) -> pd.DataFrame:
    """Load, aggregate, and match positions from the Q1/Q2 cleaned dataset."""
    data = pd.read_csv(csv_path, dtype={"cusip": "string"})
    missing_columns = REQUIRED_COLUMNS.difference(data.columns)
    if missing_columns:
        raise ValueError(f"Dataset is missing required columns: {', '.join(sorted(missing_columns))}")

    data = data.copy()
    data["quarter"] = data["report_date"].astype(str).map(REPORT_DATES)
    data = data.loc[data["quarter"].notna()].copy()
    if data.empty:
        raise ValueError("Dataset contains no positions for the requested 2026 quarter-ends.")

    for column in ("value_usd", "shares_or_principal_amt"):
        data[column] = pd.to_numeric(data[column], errors="raise")

    issuer_conflicts = (
        data.groupby(["quarter", "cusip", "put_call"], dropna=False)["issuer"]
        .nunique()
        .gt(1)
    )
    if issuer_conflicts.any():
        raise ValueError(
            "A quarter/CUSIP/asset-type group maps to multiple issuers; "
            "the position key cannot be matched unambiguously."
        )

    grouped = (
        data.groupby(["quarter", *POSITION_KEY], dropna=False, as_index=False)
        .agg(
            value_usd=("value_usd", "sum"),
            shares_or_principal_amt=("shares_or_principal_amt", "sum"),
        )
    )
    grouped["price_per_share"] = grouped["value_usd"].div(
        grouped["shares_or_principal_amt"].where(
            grouped["shares_or_principal_amt"].ne(0)
        )
    )

    positions = grouped.pivot(
        index=POSITION_KEY,
        columns="quarter",
        values=["value_usd", "shares_or_principal_amt", "price_per_share"],
    )
    positions.columns = [f"{quarter}_{metric}" for metric, quarter in positions.columns]
    present = grouped.assign(_present=True).pivot(
        index=POSITION_KEY, columns="quarter", values="_present"
    )

    for quarter in QUARTERS:
        for metric in ("value_usd", "shares_or_principal_amt", "price_per_share"):
            column = f"{quarter}_{metric}"
            if column not in positions.columns:
                positions[column] = pd.NA
        positions[f"{quarter}_present"] = (
            present[quarter].fillna(False).astype(bool)
            if quarter in present.columns
            else False
        )

    for quarter in QUARTERS:
        for metric in ("value_usd", "shares_or_principal_amt"):
            column = f"{quarter}_{metric}"
            positions[column] = positions[column].fillna(0)

    return positions.reset_index()


def filter_positions(
    positions: pd.DataFrame,
    asset_type: str = "All",
    issuer: str | None = None,
) -> pd.DataFrame:
    filtered = positions.loc[
        positions[[f"{quarter}_present" for quarter in QUARTERS]].any(axis=1)
    ]
    if asset_type != "All":
        filtered = filtered.loc[filtered["put_call"].eq(asset_type)]
    if issuer and issuer != "All":
        filtered = filtered.loc[filtered["issuer"].eq(issuer)]
    return filtered.copy()


def positions_in_quarter(positions: pd.DataFrame, quarter: str) -> pd.DataFrame:
    if quarter not in QUARTERS:
        raise ValueError(f"Unsupported quarter: {quarter}")
    return positions.loc[positions[f"{quarter}_present"]].copy()


def summarize_positions(filtered: pd.DataFrame, quarter: str) -> dict[str, float | int]:
    quarter_positions = positions_in_quarter(filtered, quarter)
    return {
        "total_value": float(quarter_positions[f"{quarter}_value_usd"].sum()),
        "position_count": int(len(quarter_positions)),
        "issuer_count": int(quarter_positions["issuer"].nunique()),
    }


def top_issuer_values(filtered: pd.DataFrame, limit: int = 10) -> pd.DataFrame:
    values = (
        filtered.groupby("issuer", as_index=False)[["Q1_value_usd", "Q2_value_usd"]]
        .sum()
        .sort_values(["Q2_value_usd", "issuer"], ascending=[False, True])
        .head(limit)
    )
    return values


def asset_type_mix(
    positions: pd.DataFrame,
    quarter: str,
    issuer: str | None = None,
) -> pd.DataFrame:
    quarter_positions = positions_in_quarter(
        filter_positions(positions, issuer=issuer),
        quarter,
    )
    values = (
        quarter_positions.groupby("put_call")[f"{quarter}_value_usd"]
        .sum()
        .reindex(["Direct", "Call", "Put"], fill_value=0)
        .rename("value_usd")
        .rename_axis("put_call")
        .reset_index()
    )
    total_value = values["value_usd"].sum()
    values["percent_of_total"] = (
        values["value_usd"].div(total_value).mul(100) if total_value else 0
    )
    return values


def position_change_counts(filtered: pd.DataFrame) -> pd.DataFrame:
    changes = filtered[
        [
            "put_call",
            "Q1_present",
            "Q2_present",
            "Q1_shares_or_principal_amt",
            "Q2_shares_or_principal_amt",
        ]
    ].copy()
    q1_present = changes["Q1_present"].astype(bool)
    q2_present = changes["Q2_present"].astype(bool)
    q1_shares = changes["Q1_shares_or_principal_amt"]
    q2_shares = changes["Q2_shares_or_principal_amt"]

    changes["action"] = pd.NA
    changes.loc[q2_present & ~q1_present, "action"] = "New"
    changes.loc[q1_present & ~q2_present, "action"] = "Closed"
    changes.loc[q1_present & q2_present & q2_shares.gt(q1_shares), "action"] = "Added"
    changes.loc[q1_present & q2_present & q2_shares.lt(q1_shares), "action"] = "Trimmed"
    changes.loc[q1_present & q2_present & q2_shares.eq(q1_shares), "action"] = "Unchanged"

    counts = (
        changes.dropna(subset=["action"])
        .groupby(["action", "put_call"])
        .size()
        .unstack(fill_value=0)
        .reindex(index=POSITION_ACTIONS, columns=ASSET_TYPES, fill_value=0)
    )
    return counts


def position_price_share_changes(filtered: pd.DataFrame) -> pd.DataFrame:
    matched = filtered.loc[filtered["Q1_present"] & filtered["Q2_present"]].copy()
    invalid_baseline = (
        matched["Q1_price_per_share"].isna()
        | matched["Q2_price_per_share"].isna()
        | matched["Q1_price_per_share"].eq(0)
        | matched["Q1_shares_or_principal_amt"].eq(0)
    )
    if invalid_baseline.any():
        raise ValueError(
            "Cannot calculate percentage changes for positions with a zero Q1 price or share count, or a missing quarter price."
        )

    matched["price_change_pct"] = (
        (matched["Q2_price_per_share"] - matched["Q1_price_per_share"])
        / matched["Q1_price_per_share"]
        * 100
    )
    matched["share_change_pct"] = (
        (matched["Q2_shares_or_principal_amt"] - matched["Q1_shares_or_principal_amt"])
        / matched["Q1_shares_or_principal_amt"]
        * 100
    )
    return matched


def value_bridge(filtered: pd.DataFrame) -> dict[str, float]:
    q1_present = filtered["Q1_present"].astype(bool)
    q2_present = filtered["Q2_present"].astype(bool)
    both = filtered.loc[q1_present & q2_present]
    new_positions = filtered.loc[q2_present & ~q1_present]
    closed_positions = filtered.loc[q1_present & ~q2_present]

    invalid_prices = (
        both["Q1_price_per_share"].isna()
        | both["Q2_price_per_share"].isna()
    )
    if invalid_prices.any():
        raise ValueError("Cannot calculate the value bridge for positions with a missing quarter price.")

    market_effect = (
        both["Q1_shares_or_principal_amt"]
        * (both["Q2_price_per_share"] - both["Q1_price_per_share"])
    ).sum()
    share_change = (
        both["Q2_shares_or_principal_amt"]
        - both["Q1_shares_or_principal_amt"]
    )
    added = both.loc[share_change.gt(0)]
    trimmed = both.loc[share_change.lt(0)]
    added_effect = (
        (
            added["Q2_shares_or_principal_amt"]
            - added["Q1_shares_or_principal_amt"]
        )
        * added["Q2_price_per_share"]
    ).sum()
    trimmed_effect = (
        (
            trimmed["Q2_shares_or_principal_amt"]
            - trimmed["Q1_shares_or_principal_amt"]
        )
        * trimmed["Q2_price_per_share"]
    ).sum()

    bridge = {
        "Q1 total": float(filtered.loc[q1_present, "Q1_value_usd"].sum()),
        "Market effect": float(market_effect),
        "New": float(new_positions["Q2_value_usd"].sum()),
        "Added": float(added_effect),
        "Trimmed": float(trimmed_effect),
        "Closed": float(-closed_positions["Q1_value_usd"].sum()),
        "Q2 total": float(filtered.loc[q2_present, "Q2_value_usd"].sum()),
    }
    reconciled_total = sum(bridge[label] for label in (
        "Q1 total",
        "Market effect",
        "New",
        "Added",
        "Trimmed",
        "Closed",
    ))
    if not math.isclose(reconciled_total, bridge["Q2 total"], rel_tol=1e-9, abs_tol=0.01):
        raise ValueError(
            "Value bridge does not reconcile: "
            f"calculated Q2 total ${reconciled_total:,.2f}, "
            f"dataset Q2 total ${bridge['Q2 total']:,.2f}."
        )
    return bridge
