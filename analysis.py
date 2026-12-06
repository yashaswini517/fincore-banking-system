"""Financial analysis engine using Pandas and NumPy."""

from typing import Dict, List
import numpy as np
import pandas as pd
from models import Transaction


class FinancialAnalyzer:
    """Computes summary statistics, type comparisons, and top accounts using Pandas & NumPy."""

    def __init__(self, transactions: List[Transaction]) -> None:
        self.transactions = transactions
        self.df = self._build_dataframe(transactions)

    @staticmethod
    def _build_dataframe(transactions: List[Transaction]) -> pd.DataFrame:
        """Convert Transaction objects into a clean Pandas DataFrame."""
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
                    "date",
                    "month",
                    "year",
                ]
            )

        rows = [t.to_dict() for t in transactions]
        df = pd.DataFrame(rows)
        df["dt"] = pd.to_datetime(df["timestamp"], errors="coerce")
        df = df.dropna(subset=["dt"])
        df["amount"] = pd.to_numeric(df["amount"], errors="coerce").fillna(0.0)
        df["date"] = df["dt"].dt.strftime("%Y-%m-%d")
        df["month"] = df["dt"].dt.strftime("%Y-%m")
        df["year"] = df["dt"].dt.strftime("%Y")
        return df

    def period_stats(self, period: str = "daily") -> pd.DataFrame:
        """Compute count, total, mean, max, and min grouped by 'daily', 'monthly', or 'yearly'."""
        if self.df.empty:
            return pd.DataFrame(columns=["period", "count", "total", "average", "max", "min"])

        col_map = {"daily": "date", "monthly": "month", "yearly": "year"}
        group_col = col_map.get(period.lower(), "date")

        grouped = self.df.groupby(group_col)["amount"].agg(
            count="count",
            total="sum",
            average="mean",
            max="max",
            min="min",
        ).reset_index()
        grouped.rename(columns={group_col: "period"}, inplace=True)

        grouped["total"] = np.round(grouped["total"].to_numpy(dtype=float), 2)
        grouped["average"] = np.round(grouped["average"].to_numpy(dtype=float), 2)
        grouped["max"] = np.round(grouped["max"].to_numpy(dtype=float), 2)
        grouped["min"] = np.round(grouped["min"].to_numpy(dtype=float), 2)
        return grouped

    def type_comparison(self) -> pd.DataFrame:
        """Compare Deposit vs Withdrawal vs Transfer volumes and counts."""
        if self.df.empty:
            return pd.DataFrame(columns=["tx_type", "count", "total_amount", "average_amount"])

        summary = (
            self.df.groupby("tx_type")["amount"]
            .agg(count="count", total_amount="sum", average_amount="mean")
            .reset_index()
        )
        summary["total_amount"] = np.round(summary["total_amount"].to_numpy(dtype=float), 2)
        summary["average_amount"] = np.round(summary["average_amount"].to_numpy(dtype=float), 2)
        return summary.sort_values(by="total_amount", ascending=False)

    def top_accounts_by_volume(self, top_n: int = 5) -> pd.DataFrame:
        """Rank accounts by total transaction volume (source + destination activity)."""
        if self.df.empty:
            return pd.DataFrame(columns=["account_number", "tx_count", "total_volume"])

        records: List[Dict] = []
        for _, row in self.df.iterrows():
            if row.get("source_account"):
                records.append({"account_number": row["source_account"], "amount": float(row["amount"])})
            if row.get("destination_account"):
                records.append({"account_number": row["destination_account"], "amount": float(row["amount"])})

        if not records:
            return pd.DataFrame(columns=["account_number", "tx_count", "total_volume"])

        acc_df = pd.DataFrame(records)
        ranked = (
            acc_df.groupby("account_number")["amount"]
            .agg(tx_count="count", total_volume="sum")
            .reset_index()
        )
        ranked["total_volume"] = np.round(ranked["total_volume"].to_numpy(dtype=float), 2)
        return ranked.sort_values(by="total_volume", ascending=False).head(top_n)
