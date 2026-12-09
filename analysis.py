"""Financial data analysis module using pure Python and NumPy (no Pandas DLLs)."""

from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np

from models import Transaction


class _RecordTable:
    """Lightweight DataFrame-like container compatible with web_server.py and report_generator.py."""

    def __init__(self, rows: List[Dict[str, Any]], columns: List[str]) -> None:
        self.columns = list(columns)
        self._rows: List[Dict[str, Any]] = [
            {col: row.get(col) for col in self.columns} for row in rows
        ]

    @property
    def empty(self) -> bool:
        return len(self._rows) == 0

    def __len__(self) -> int:
        return len(self._rows)

    def __getitem__(self, key: str) -> List[Any]:
        if key not in self.columns:
            raise KeyError(key)
        return [r.get(key) for r in self._rows]

    def tail(self, n: int) -> "_RecordTable":
        return _RecordTable(self._rows[-n:] if n > 0 else [], self.columns)

    def head(self, n: int) -> "_RecordTable":
        return _RecordTable(self._rows[:n] if n > 0 else [], self.columns)

    @property
    def iloc(self) -> "_IlocView":
        return _IlocView(self)

    def to_dict(self, orient: str = "records") -> List[Dict[str, Any]]:
        if orient != "records":
            raise ValueError(f"Unsupported orient: {orient}")
        return [dict(r) for r in self._rows]

    def to_string(self, index: bool = False) -> str:
        if not self._rows:
            return "No data available."
        headers = (["index"] if index else []) + self.columns
        str_rows: List[List[str]] = []
        for idx, r in enumerate(self._rows):
            vals = ([str(idx)] if index else []) + [str(r.get(c, "")) for c in self.columns]
            str_rows.append(vals)

        widths = [len(h) for h in headers]
        for sr in str_rows:
            for i, cell in enumerate(sr):
                widths[i] = max(widths[i], len(cell))

        sep = "  "
        header_line = sep.join(h.ljust(widths[i]) for i, h in enumerate(headers))
        body_lines = [
            sep.join(sr[i].ljust(widths[i]) for i in range(len(headers))) for sr in str_rows
        ]
        return "\n".join([header_line, *body_lines])


class _IlocView:
    def __init__(self, table: _RecordTable) -> None:
        self._table = table

    def __getitem__(self, slicer: slice) -> _RecordTable:
        return _RecordTable(self._table._rows[slicer], self._table.columns)


def _parse_amount(val: Any) -> float:
    try:
        num = float(val)
        return 0.0 if np.isnan(num) or np.isinf(num) else num
    except (TypeError, ValueError):
        return 0.0


def _normalize_row(raw: Dict[str, Any]) -> Dict[str, Any]:
    ts = str(raw.get("timestamp") or "").strip()
    return {
        "reference_id": str(raw.get("reference_id") or ""),
        "timestamp": ts if len(ts) >= 10 and ts[4:5] == "-" and ts[7:8] == "-" else None,
        "tx_type": str(raw.get("tx_type") or ""),
        "channel": str(raw.get("channel") or ""),
        "amount": _parse_amount(raw.get("amount")),
        "source_account": str(raw.get("source_account") or ""),
        "destination_account": str(raw.get("destination_account") or ""),
        "status": str(raw.get("status") or ""),
        "description": str(raw.get("description") or ""),
        "flag_reasons": str(raw.get("flag_reasons") or ""),
    }


def transactions_to_dataframe(transactions: List[Transaction]) -> _RecordTable:
    """Convert Transaction objects (or dicts) into a lightweight record table."""
    cols = [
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
    if not transactions:
        return _RecordTable([], cols)

    rows: List[Dict[str, Any]] = []
    for tx in transactions:
        if isinstance(tx, dict):
            rows.append(_normalize_row(tx))
        elif hasattr(tx, "to_csv_dict"):
            rows.append(_normalize_row(tx.to_csv_dict()))
        else:
            rows.append(
                _normalize_row(
                    {
                        "reference_id": getattr(tx, "reference_id", ""),
                        "timestamp": getattr(tx, "timestamp", ""),
                        "tx_type": getattr(tx, "tx_type", ""),
                        "amount": getattr(tx, "amount", 0.0),
                        "source_account": getattr(tx, "source_account", ""),
                        "destination_account": getattr(tx, "destination_account", ""),
                        "status": getattr(tx, "status", ""),
                        "description": getattr(tx, "description", ""),
                        "flag_reasons": getattr(tx, "flag_reasons", ""),
                    }
                )
            )
    return _RecordTable(rows, cols)


def _completed_rows(table: Any) -> List[Dict[str, Any]]:
    rows = table._rows if isinstance(table, _RecordTable) else [_normalize_row(r) for r in (table or [])]
    return [
        r for r in rows if r.get("status") in {"Success", "Flagged"} and r.get("timestamp")
    ]


def filter_df_for_period_scope(df: Any, period: str = "M") -> Tuple[_RecordTable, str]:
    """Scope transactions for Type Comparison & Top Accounts based on D/M/Y view."""
    all_rows = df._rows if isinstance(df, _RecordTable) else [_normalize_row(r) for r in (df or [])]
    cols = df.columns if isinstance(df, _RecordTable) else [
        "reference_id", "timestamp", "tx_type", "amount",
        "source_account", "destination_account", "status", "description", "flag_reasons",
    ]
    valid = _completed_rows(df)
    if not valid:
        return _RecordTable(all_rows, cols), "All-Time"

    raw = period.upper().strip()
    if raw in {"D", "DAILY"}:
        unique_days = sorted({str(r["timestamp"])[:10] for r in valid})
        recent_days = set(unique_days[-7:])
        scoped = [
            r for r in all_rows if r.get("timestamp") and str(r["timestamp"])[:10] in recent_days
        ]
        return _RecordTable(scoped, cols), "Latest 7 Active Days"
    if raw in {"M", "MONTHLY"}:
        latest_month = max(str(r["timestamp"])[:7] for r in valid)
        scoped = [
            r for r in all_rows if r.get("timestamp") and str(r["timestamp"])[:7] == latest_month
        ]
        return _RecordTable(scoped, cols), latest_month
    return _RecordTable(all_rows, cols), "All-Time"


def _period_key(ts_str: str, raw_period: str) -> str:
    if raw_period in {"D", "DAILY"}:
        return ts_str[:10]
    if raw_period in {"Y", "YEARLY"}:
        return ts_str[:4]
    return ts_str[:7]


def get_period_statistics(df: Any, period: str = "M") -> _RecordTable:
    """Compute transaction count, total, average, max, min, and std grouped by period."""
    cols = ["period", "tx_count", "total_amount", "avg_amount", "max_amount", "min_amount", "std_amount"]
    valid = _completed_rows(df)
    if not valid:
        return _RecordTable([], cols)

    raw = period.upper().strip()
    buckets: Dict[str, List[float]] = {}
    for r in valid:
        pkey = _period_key(str(r["timestamp"]), raw)
        buckets.setdefault(pkey, []).append(_parse_amount(r.get("amount")))

    out_rows: List[Dict[str, Any]] = []
    for pkey in sorted(buckets.keys()):
        arr = np.asarray(buckets[pkey], dtype=float)
        out_rows.append(
            {
                "period": pkey,
                "tx_count": int(arr.size),
                "total_amount": round(float(np.sum(arr)), 2),
                "avg_amount": round(float(np.mean(arr)), 2),
                "max_amount": round(float(np.max(arr)), 2),
                "min_amount": round(float(np.min(arr)), 2),
                "std_amount": round(float(np.std(arr, ddof=0)), 2),
            }
        )
    return _RecordTable(out_rows, cols)


def compare_transaction_types(df: Any) -> _RecordTable:
    """Compare Deposit, Withdrawal, and Transfer counts, totals, averages, and share."""
    cols = ["tx_type", "tx_count", "total_amount", "avg_amount", "max_amount", "min_amount", "share_pct"]
    valid = _completed_rows(df)
    if not valid:
        return _RecordTable([], cols)

    buckets: Dict[str, List[float]] = {}
    for r in valid:
        tx_type = str(r.get("tx_type") or "Unknown")
        buckets.setdefault(tx_type, []).append(_parse_amount(r.get("amount")))

    grand_total = sum(float(np.sum(np.asarray(vals, dtype=float))) for vals in buckets.values())
    rows: List[Dict[str, Any]] = []
    for tx_type, vals in buckets.items():
        arr = np.asarray(vals, dtype=float)
        tot = float(np.sum(arr))
        share = round((tot / grand_total) * 100.0, 2) if grand_total > 0 else 0.0
        rows.append(
            {
                "tx_type": tx_type,
                "tx_count": int(arr.size),
                "total_amount": round(tot, 2),
                "avg_amount": round(float(np.mean(arr)), 2),
                "max_amount": round(float(np.max(arr)), 2),
                "min_amount": round(float(np.min(arr)), 2),
                "share_pct": share,
            }
        )

    rows.sort(key=lambda x: x["total_amount"], reverse=True)
    return _RecordTable(rows, cols)


def top_accounts_by_volume(df: Any, top_n: int = 5) -> _RecordTable:
    """Rank accounts by combined inflow/outflow transaction volume."""
    cols = ["account_number", "tx_count", "total_volume", "avg_tx_amount"]
    valid = _completed_rows(df)
    if not valid:
        return _RecordTable([], cols)

    acct_amounts: Dict[str, List[float]] = {}
    for r in valid:
        src = str(r.get("source_account") or "").strip()
        dst = str(r.get("destination_account") or "").strip()
        amt = _parse_amount(r.get("amount"))
        if src:
            acct_amounts.setdefault(src, []).append(amt)
        if dst and dst != src:
            acct_amounts.setdefault(dst, []).append(amt)

    if not acct_amounts:
        return _RecordTable([], cols)

    ranked_rows: List[Dict[str, Any]] = []
    for acct, vals in acct_amounts.items():
        arr = np.asarray(vals, dtype=float)
        ranked_rows.append(
            {
                "account_number": acct,
                "tx_count": int(arr.size),
                "total_volume": round(float(np.sum(arr)), 2),
                "avg_tx_amount": round(float(np.mean(arr)), 2),
            }
        )

    ranked_rows.sort(key=lambda x: (x["total_volume"], x["tx_count"]), reverse=True)
    return _RecordTable(ranked_rows[:top_n], cols)


def overall_numpy_summary(df: Any) -> Dict[str, Any]:
    """Compute overall statistical KPIs across transactions using NumPy."""
    all_rows = df._rows if isinstance(df, _RecordTable) else [_normalize_row(r) for r in (df or [])]
    total_records = len(all_rows)
    failed_count = sum(1 for r in all_rows if r.get("status") == "Failed")
    flagged_count = sum(1 for r in all_rows if r.get("status") == "Flagged")
    reversed_count = sum(1 for r in all_rows if r.get("status") == "Reversed")

    valid = _completed_rows(df)
    if not valid:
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

    amounts = np.asarray([_parse_amount(r.get("amount")) for r in valid], dtype=float)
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
    """Object-oriented analytics wrapper for web API and report compatibility."""

    def __init__(self, transactions: Iterable[Transaction]) -> None:
        self.transactions = list(transactions)
        self.df = transactions_to_dataframe(self.transactions)

    def period_stats(self, period: str = "monthly") -> _RecordTable:
        stats = get_period_statistics(self.df, period=period)
        cols = ["period", "count", "total", "average", "max", "min"]
        if stats.empty:
            return _RecordTable([], cols)
        rows = [
            {
                "period": r["period"],
                "count": r["tx_count"],
                "total": r["total_amount"],
                "average": r["avg_amount"],
                "max": r["max_amount"],
                "min": r["min_amount"],
            }
            for r in stats.to_dict("records")
        ]
        return _RecordTable(rows, cols)

    def type_comparison(self) -> _RecordTable:
        comp = compare_transaction_types(self.df)
        cols = ["tx_type", "count", "total_amount", "average_amount"]
        if comp.empty:
            return _RecordTable([], cols)
        rows = [
            {
                "tx_type": r["tx_type"],
                "count": r["tx_count"],
                "total_amount": r["total_amount"],
                "average_amount": r["avg_amount"],
            }
            for r in comp.to_dict("records")
        ]
        return _RecordTable(rows, cols)

    def top_accounts_by_volume(self, top_n: int = 5) -> _RecordTable:
        top = top_accounts_by_volume(self.df, top_n=top_n)
        cols = ["account_number", "tx_count", "total_volume"]
        if top.empty:
            return _RecordTable([], cols)
        rows = [
            {
                "account_number": r["account_number"],
                "tx_count": r["tx_count"],
                "total_volume": r["total_volume"],
            }
            for r in top.to_dict("records")
        ]
        return _RecordTable(rows, cols)