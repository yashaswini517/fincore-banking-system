"""Financial data analysis module using Pandas and NumPy."""

from typing import Any, Dict, List

import numpy as np
import pandas as pd

from models import Transaction


def transactions_to_dataframe(transactions: List[Transaction]) -> pd.DataFrame:
    """Convert a list of Transaction objects into a typed Pandas DataFrame."""
    if not transactions:
        return pd.DataFrame(
            columns=[
                "reference_id",
                "timestamp",
                "tx_type",
                "amount",
                "source_account",
                "destination_account",
                "status",
                "description",
                "flag_reasons",
            ]
        )

    rows = [tx.to_csv_dict() for tx in transactions]
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"], format="mixed", errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
    return df


def _completed_transactions(df: pd.DataFrame) -> pd.DataFrame:
    """Filter DataFrame to valid monetary transactions (Success and Flagged)."""
    if df.empty:
        return df.copy()
    valid = df[df["status"].isin(["Success", "Flagged"])].copy()
    return valid.dropna(subset=["timestamp"])


def filter_df_for_period_scope(df: pd.DataFrame, period: str = "M") -> tuple[pd.DataFrame, str]:
    """Scope DataFrame for Type Comparison & Top Accounts based on D/M/Y view."""
    valid = _completed_transactions(df)
    if valid.empty:
        return df.copy(), "All-Time"

    raw = period.upper().strip()
    if raw in {"D", "DAILY"}:
        # Latest 7 active dates for meaningful daily breakdown
        unique_days = sorted(valid["timestamp"].dt.strftime("%Y-%m-%d").unique())
        recent_days = set(unique_days[-7:])
        scoped = df[df["timestamp"].dt.strftime("%Y-%m-%d").isin(recent_days)].copy()
        return scoped, "Latest 7 Active Days"
    if raw in {"M", "MONTHLY"}:
        latest_month = valid["timestamp"].dt.strftime("%Y-%m").max()
        scoped = df[df["timestamp"].dt.strftime("%Y-%m") == latest_month].copy()
        return scoped, str(latest_month)
    return df.copy(), "All-Time"


def get_period_statistics(df: pd.DataFrame, period: str = "M") -> pd.DataFrame:
    """Compute transaction count, total, average, max, and min grouped by D/M/Y or daily/monthly/yearly."""
    valid = _completed_transactions(df)
    if valid.empty:
        return pd.DataFrame(
            columns=["period", "tx_count", "total_amount", "avg_amount", "max_amount", "min_amount", "std_amount"]
        )

    raw = period.upper().strip()
    if raw in {"D", "DAILY"}:
        valid["period"] = valid["timestamp"].dt.strftime("%Y-%m-%d")
    elif raw in {"Y", "YEARLY"}:
        valid["period"] = valid["timestamp"].dt.strftime("%Y")
    else:
        valid["period"] = valid["timestamp"].dt.strftime("%Y-%m")

    grouped = (
        valid.groupby("period", as_index=False)["amount"]
        .agg(
            tx_count="count",
            total_amount="sum",
            avg_amount="mean",
            max_amount="max",
            min_amount="min",
            std_amount=lambda s: float(np.std(s.to_numpy(dtype=float), ddof=0)),
        )
        .sort_values("period")
        .reset_index(drop=True)
    )

    for col in ["total_amount", "avg_amount", "max_amount", "min_amount", "std_amount"]:
        grouped[col] = grouped[col].round(2)
    return grouped


def compare_transaction_types(df: pd.DataFrame) -> pd.DataFrame:
    """Compare Deposit, Withdrawal, and Transfer counts, totals, averages, and volume share."""
    valid = _completed_transactions(df)
    if valid.empty:
        return pd.DataFrame(
            columns=["tx_type", "tx_count", "total_amount", "avg_amount", "max_amount", "min_amount", "share_pct"]
        )

    summary = (
        valid.groupby("tx_type", as_index=False)["amount"]
        .agg(
            tx_count="count",
            total_amount="sum",
            avg_amount="mean",
            max_amount="max",
            min_amount="min",
        )
    )
    grand_total = float(np.sum(summary["total_amount"].to_numpy(dtype=float)))
    if grand_total > 0:
        summary["share_pct"] = (summary["total_amount"] / grand_total * 100.0).round(2)
    else:
        summary["share_pct"] = 0.0

    for col in ["total_amount", "avg_amount", "max_amount", "min_amount"]:
        summary[col] = summary[col].round(2)
    return summary.sort_values("total_amount", ascending=False).reset_index(drop=True)


def top_accounts_by_volume(df: pd.DataFrame, top_n: int = 5) -> pd.DataFrame:
    """Rank accounts by total transaction volume (combined inflows and outflows)."""
    valid = _completed_transactions(df)
    if valid.empty:
        return pd.DataFrame(columns=["account_number", "tx_count", "total_volume", "avg_tx_amount"])

    records: List[Dict[str, Any]] = []
    for _, row in valid.iterrows():
        src = str(row.get("source_account") or "").strip()
        dst = str(row.get("destination_account") or "").strip()
        amt = float(row["amount"])
        if src:
            records.append({"account_number": src, "amount": amt})
        if dst and dst != src:
            records.append({"account_number": dst, "amount": amt})

    if not records:
        return pd.DataFrame(columns=["account_number", "tx_count", "total_volume", "avg_tx_amount"])

    acct_df = pd.DataFrame(records)
    ranked = (
        acct_df.groupby("account_number", as_index=False)["amount"]
        .agg(tx_count="count", total_volume="sum", avg_tx_amount="mean")
        .sort_values(["total_volume", "tx_count"], ascending=[False, False])
        .head(top_n)
        .reset_index(drop=True)
    )
    ranked["total_volume"] = ranked["total_volume"].round(2)
    ranked["avg_tx_amount"] = ranked["avg_tx_amount"].round(2)
    return ranked


def overall_numpy_summary(df: pd.DataFrame) -> Dict[str, Any]:
    """Compute overall statistical KPIs across transactions using NumPy."""
    total_records = len(df)
    failed_count = int((df["status"] == "Failed").sum()) if not df.empty else 0
    flagged_count = int((df["status"] == "Flagged").sum()) if not df.empty else 0
    reversed_count = int((df["status"] == "Reversed").sum()) if not df.empty else 0

    valid = _completed_transactions(df)
    if valid.empty:
        return {
            "total_records": total_records,
            "completed_count": 0,
            "failed_count": failed_count,
            "flagged_count": flagged_count,
            "reversed_count": reversed_count,
            "total_volume": 0.0,
            "mean_amount": 0.0,
            "median_amount": 0.0,
            "std_amount": 0.0,
            "min_amount": 0.0,
            "max_amount": 0.0,
            "p95_amount": 0.0,
        }

    amounts = valid["amount"].to_numpy(dtype=float)
    return {
        "total_records": total_records,
        "completed_count": int(amounts.size),
        "failed_count": failed_count,
        "flagged_count": flagged_count,
        "reversed_count": reversed_count,
        "total_volume": round(float(np.sum(amounts)), 2),
        "mean_amount": round(float(np.mean(amounts)), 2),
        "median_amount": round(float(np.median(amounts)), 2),
        "std_amount": round(float(np.std(amounts, ddof=0)), 2),
        "min_amount": round(float(np.min(amounts)), 2),
        "max_amount": round(float(np.max(amounts)), 2),
        "p95_amount": round(float(np.percentile(amounts, 95)), 2),
    }


class FinancialAnalyzer:
    """Object-oriented wrapper around Pandas/NumPy analytics for web API and report compatibility."""

    def __init__(self, transactions: List[Transaction]) -> None:
        self.transactions = transactions
        self.df = transactions_to_dataframe(transactions)

    def period_stats(self, period: str = "monthly") -> pd.DataFrame:
        stats = get_period_statistics(self.df, period=period)
        if stats.empty:
            return pd.DataFrame(columns=["period", "count", "total", "average", "max", "min"])
        return stats.rename(
            columns={
                "tx_count": "count",
                "total_amount": "total",
                "avg_amount": "average",
                "max_amount": "max",
                "min_amount": "min",
            }
        )[["period", "count", "total", "average", "max", "min"]]

    def type_comparison(self) -> pd.DataFrame:
        comp = compare_transaction_types(self.df)
        if comp.empty:
            return pd.DataFrame(columns=["tx_type", "count", "total_amount", "average_amount"])
        return comp.rename(columns={"tx_count": "count", "avg_amount": "average_amount"})[
            ["tx_type", "count", "total_amount", "average_amount"]
        ]

    def top_accounts_by_volume(self, top_n: int = 5) -> pd.DataFrame:
        top = top_accounts_by_volume(self.df, top_n=top_n)
        if top.empty:
            return pd.DataFrame(columns=["account_number", "tx_count", "total_volume"])
        return top[["account_number", "tx_count", "total_volume"]]
