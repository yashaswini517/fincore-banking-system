from typing import Any, Dict, Iterable, List, Tuple
import numpy as np
from models import Transaction


class _RecordTable:
    """Lightweight DataFrame-like container compatible with web_server.py and report_generator.py."""

    def __init__(self, record_rows: List[Dict[str, Any]], column_names: List[str]) -> None:
        # Store ordered column names and project each row onto those columns
        self.columns = list(column_names)
        self._rows: List[Dict[str, Any]] = [
            {col: record.get(col) for col in self.columns} for record in record_rows
        ]

    @property
    def empty(self) -> bool:
        # Return True when no rows are stored in the table
        return len(self._rows) == 0

    def __len__(self) -> int:
        # Return total number of rows in the table
        return len(self._rows)

    def __getitem__(self, column_key: str) -> List[Any]:
        # Extract all values for a single column by name
        if column_key not in self.columns:
            raise KeyError(column_key)
        return [record.get(column_key) for record in self._rows]

    def tail(self, row_count: int) -> "_RecordTable":
        # Return a new table containing the last `row_count` rows
        return _RecordTable(self._rows[-row_count:] if row_count > 0 else [], self.columns)

    def head(self, row_count: int) -> "_RecordTable":
        # Return a new table containing the first `row_count` rows
        return _RecordTable(self._rows[:row_count] if row_count > 0 else [], self.columns)

    @property
    def iloc(self) -> "_IlocView":
        # Expose slice-based row access matching DataFrame.iloc
        return _IlocView(self)

    def to_dict(self, orient: str = "records") -> List[Dict[str, Any]]:
        # Convert rows into a list of shallow-copied dictionaries
        if orient != "records":
            raise ValueError(f"Unsupported orient: {orient}")
        return [dict(record) for record in self._rows]

    def to_string(self, index: bool = False) -> str:
        # Format table rows into an aligned plain-text table for reports
        if not self._rows:
            return "No data available."
        headers = (["index"] if index else []) + self.columns
        formatted_rows: List[List[str]] = []
        for row_idx, record in enumerate(self._rows):
            row_values = ([str(row_idx)] if index else []) + [
                str(record.get(col, "")) for col in self.columns
            ]
            formatted_rows.append(row_values)

        # Calculate maximum width per column across headers and cell values
        col_widths = [len(header) for header in headers]
        for row_values in formatted_rows:
            for col_idx, cell_text in enumerate(row_values):
                col_widths[col_idx] = max(col_widths[col_idx], len(cell_text))

        column_sep = "  "
        header_line = column_sep.join(
            header.ljust(col_widths[col_idx]) for col_idx, header in enumerate(headers)
        )
        body_lines = [
            column_sep.join(row_values[col_idx].ljust(col_widths[col_idx]) for col_idx in range(len(headers)))
            for row_values in formatted_rows
        ]
        return "\n".join([header_line, *body_lines])


class _IlocView:
    """Slice accessor helper for `_RecordTable`."""

    def __init__(self, parent_table: _RecordTable) -> None:
        # Hold reference to the parent record table
        self._table = parent_table

    def __getitem__(self, row_slice: slice) -> _RecordTable:
        # Return a sliced copy of `_RecordTable`
        return _RecordTable(self._table._rows[row_slice], self._table.columns)


def _parse_amount(raw_value: Any) -> float:
    # Safely parse numeric amounts and replace NaN/Inf with 0.0
    try:
        parsed_num = float(raw_value)
        return 0.0 if np.isnan(parsed_num) or np.isinf(parsed_num) else parsed_num
    except (TypeError, ValueError):
        return 0.0


def _normalize_row(raw_record: Dict[str, Any]) -> Dict[str, Any]:
    # Normalize raw transaction fields and validate basic YYYY-MM-DD timestamp format
    timestamp_str = str(raw_record.get("timestamp") or "").strip()
    return {
        "reference_id": str(raw_record.get("reference_id") or ""),
        "timestamp": (
            timestamp_str
            if len(timestamp_str) >= 10
            and timestamp_str[4:5] == "-"
            and timestamp_str[7:8] == "-"
            else None
        ),
        "tx_type": str(raw_record.get("tx_type") or ""),
        "channel": str(raw_record.get("channel") or ""),
        "amount": _parse_amount(raw_record.get("amount")),
        "source_account": str(raw_record.get("source_account") or ""),
        "destination_account": str(raw_record.get("destination_account") or ""),
        "status": str(raw_record.get("status") or ""),
        "description": str(raw_record.get("description") or ""),
        "flag_reasons": str(raw_record.get("flag_reasons") or ""),
    }


def transactions_to_dataframe(transactions: List[Transaction]) -> _RecordTable:
    """Convert Transaction objects (or dicts) into a lightweight record table."""
    schema_cols = [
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
        return _RecordTable([], schema_cols)

    # Convert each Transaction model/object/dict into a normalized row dictionary
    normalized_rows: List[Dict[str, Any]] = []
    for tx_item in transactions:
        if isinstance(tx_item, dict):
            normalized_rows.append(_normalize_row(tx_item))
        elif hasattr(tx_item, "to_csv_dict"):
            normalized_rows.append(_normalize_row(tx_item.to_csv_dict()))
        else:
            normalized_rows.append(
                _normalize_row(
                    {
                        "reference_id": getattr(tx_item, "reference_id", ""),
                        "timestamp": getattr(tx_item, "timestamp", ""),
                        "tx_type": getattr(tx_item, "tx_type", ""),
                        "amount": getattr(tx_item, "amount", 0.0),
                        "source_account": getattr(tx_item, "source_account", ""),
                        "destination_account": getattr(tx_item, "destination_account", ""),
                        "status": getattr(tx_item, "status", ""),
                        "description": getattr(tx_item, "description", ""),
                        "flag_reasons": getattr(tx_item, "flag_reasons", ""),
                    }
                )
            )
    return _RecordTable(normalized_rows, schema_cols)


def _completed_rows(table_data: Any) -> List[Dict[str, Any]]:
    # Filter to valid completed/flagged transactions that have a timestamp
    source_rows = (
        table_data._rows
        if isinstance(table_data, _RecordTable)
        else [_normalize_row(rec) for rec in (table_data or [])]
    )
    return [
        rec
        for rec in source_rows
        if rec.get("status") in {"Success", "Flagged"} and rec.get("timestamp")
    ]


def filter_df_for_period_scope(table_data: Any, period: str = "M") -> Tuple[_RecordTable, str]:
    """Scope transactions for Type Comparison & Top Accounts based on D/M/Y view."""
    all_records = (
        table_data._rows
        if isinstance(table_data, _RecordTable)
        else [_normalize_row(rec) for rec in (table_data or [])]
    )
    table_cols = (
        table_data.columns
        if isinstance(table_data, _RecordTable)
        else [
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
    valid_records = _completed_rows(table_data)
    if not valid_records:
        return _RecordTable(all_records, table_cols), "All-Time"

    normalized_period = period.upper().strip()
    if normalized_period in {"D", "DAILY"}:
        # Scope to the 7 most recent active calendar days
        active_days = sorted({str(rec["timestamp"])[:10] for rec in valid_records})
        recent_day_set = set(active_days[-7:])
        scoped_records = [
            rec
            for rec in all_records
            if rec.get("timestamp") and str(rec["timestamp"])[:10] in recent_day_set
        ]
        return _RecordTable(scoped_records, table_cols), "Latest 7 Active Days"
    if normalized_period in {"M", "MONTHLY"}:
        # Scope to the latest active month (YYYY-MM)
        latest_month_key = max(str(rec["timestamp"])[:7] for rec in valid_records)
        scoped_records = [
            rec
            for rec in all_records
            if rec.get("timestamp") and str(rec["timestamp"])[:7] == latest_month_key
        ]
        return _RecordTable(scoped_records, table_cols), latest_month_key
    return _RecordTable(all_records, table_cols), "All-Time"


def _period_key(timestamp_value: str, normalized_period: str) -> str:
    # Derive grouping bucket key for daily (YYYY-MM-DD), yearly (YYYY), or monthly (YYYY-MM)
    if normalized_period in {"D", "DAILY"}:
        return timestamp_value[:10]
    if normalized_period in {"Y", "YEARLY"}:
        return timestamp_value[:4]
    return timestamp_value[:7]


def get_period_statistics(table_data: Any, period: str = "M") -> _RecordTable:
    """Compute transaction count, total, average, max, min, and std grouped by period."""
    stat_cols = [
        "period",
        "tx_count",
        "total_amount",
        "avg_amount",
        "max_amount",
        "min_amount",
        "std_amount",
    ]
    valid_records = _completed_rows(table_data)
    if not valid_records:
        return _RecordTable([], stat_cols)

    normalized_period = period.upper().strip()
    period_buckets: Dict[str, List[float]] = {}
    for rec in valid_records:
        bucket_key = _period_key(str(rec["timestamp"]), normalized_period)
        period_buckets.setdefault(bucket_key, []).append(_parse_amount(rec.get("amount")))

    # Aggregate statistical metrics per period bucket using NumPy
    summary_rows: List[Dict[str, Any]] = []
    for bucket_key in sorted(period_buckets.keys()):
        amount_arr = np.asarray(period_buckets[bucket_key], dtype=float)
        summary_rows.append(
            {
                "period": bucket_key,
                "tx_count": int(amount_arr.size),
                "total_amount": round(float(np.sum(amount_arr)), 2),
                "avg_amount": round(float(np.mean(amount_arr)), 2),
                "max_amount": round(float(np.max(amount_arr)), 2),
                "min_amount": round(float(np.min(amount_arr)), 2),
                "std_amount": round(float(np.std(amount_arr, ddof=0)), 2),
            }
        )
    return _RecordTable(summary_rows, stat_cols)


def compare_transaction_types(table_data: Any) -> _RecordTable:
    """Compare Deposit, Withdrawal, and Transfer counts, totals, averages, and share."""
    type_cols = [
        "tx_type",
        "tx_count",
        "total_amount",
        "avg_amount",
        "max_amount",
        "min_amount",
        "share_pct",
    ]
    valid_records = _completed_rows(table_data)
    if not valid_records:
        return _RecordTable([], type_cols)

    type_buckets: Dict[str, List[float]] = {}
    for rec in valid_records:
        tx_category = str(rec.get("tx_type") or "Unknown")
        type_buckets.setdefault(tx_category, []).append(_parse_amount(rec.get("amount")))

    # Compute grand total across all transaction categories to calculate volume share %
    overall_total = sum(
        float(np.sum(np.asarray(amounts_list, dtype=float)))
        for amounts_list in type_buckets.values()
    )
    comparison_rows: List[Dict[str, Any]] = []
    for tx_category, amounts_list in type_buckets.items():
        amount_arr = np.asarray(amounts_list, dtype=float)
        category_total = float(np.sum(amount_arr))
        volume_share = (
            round((category_total / overall_total) * 100.0, 2) if overall_total > 0 else 0.0
        )
        comparison_rows.append(
            {
                "tx_type": tx_category,
                "tx_count": int(amount_arr.size),
                "total_amount": round(category_total, 2),
                "avg_amount": round(float(np.mean(amount_arr)), 2),
                "max_amount": round(float(np.max(amount_arr)), 2),
                "min_amount": round(float(np.min(amount_arr)), 2),
                "share_pct": volume_share,
            }
        )

    comparison_rows.sort(key=lambda item: item["total_amount"], reverse=True)
    return _RecordTable(comparison_rows, type_cols)


def top_accounts_by_volume(table_data: Any, top_n: int = 5) -> _RecordTable:
    """Rank accounts by combined inflow/outflow transaction volume."""
    account_cols = ["account_number", "tx_count", "total_volume", "avg_tx_amount"]
    valid_records = _completed_rows(table_data)
    if not valid_records:
        return _RecordTable([], account_cols)

    # Credit amounts to both source and destination accounts (avoiding double-count on self-transfer)
    account_flows: Dict[str, List[float]] = {}
    for rec in valid_records:
        src_acct = str(rec.get("source_account") or "").strip()
        dst_acct = str(rec.get("destination_account") or "").strip()
        tx_amount = _parse_amount(rec.get("amount"))
        if src_acct:
            account_flows.setdefault(src_acct, []).append(tx_amount)
        if dst_acct and dst_acct != src_acct:
            account_flows.setdefault(dst_acct, []).append(tx_amount)

    if not account_flows:
        return _RecordTable([], account_cols)

    ranked_accounts: List[Dict[str, Any]] = []
    for acct_no, flow_list in account_flows.items():
        flow_arr = np.asarray(flow_list, dtype=float)
        ranked_accounts.append(
            {
                "account_number": acct_no,
                "tx_count": int(flow_arr.size),
                "total_volume": round(float(np.sum(flow_arr)), 2),
                "avg_tx_amount": round(float(np.mean(flow_arr)), 2),
            }
        )

    ranked_accounts.sort(key=lambda item: (item["total_volume"], item["tx_count"]), reverse=True)
    return _RecordTable(ranked_accounts[:top_n], account_cols)


def overall_numpy_summary(table_data: Any) -> Dict[str, Any]:
    """Compute overall statistical KPIs across transactions using NumPy."""
    all_records = (
        table_data._rows
        if isinstance(table_data, _RecordTable)
        else [_normalize_row(rec) for rec in (table_data or [])]
    )
    record_total = len(all_records)
    failed_total = sum(1 for rec in all_records if rec.get("status") == "Failed")
    flagged_total = sum(1 for rec in all_records if rec.get("status") == "Flagged")
    reversed_total = sum(1 for rec in all_records if rec.get("status") == "Reversed")

    valid_records = _completed_rows(table_data)
    if not valid_records:
        return {
            "total_records": record_total,
            "completed_count": 0,
            "failed_count": failed_total,
            "flagged_count": flagged_total,
            "reversed_count": reversed_total,
            "total_volume": 0.0,
            "mean_amount": 0.0,
            "median_amount": 0.0,
            "std_amount": 0.0,
            "min_amount": 0.0,
            "max_amount": 0.0,
            "p95_amount": 0.0,
        }

    # Compute summary distribution KPIs across valid transaction amounts
    completed_amounts = np.asarray(
        [_parse_amount(rec.get("amount")) for rec in valid_records], dtype=float
    )
    return {
        "total_records": record_total,
        "completed_count": int(completed_amounts.size),
        "failed_count": failed_total,
        "flagged_count": flagged_total,
        "reversed_count": reversed_total,
        "total_volume": round(float(np.sum(completed_amounts)), 2),
        "mean_amount": round(float(np.mean(completed_amounts)), 2),
        "median_amount": round(float(np.median(completed_amounts)), 2),
        "std_amount": round(float(np.std(completed_amounts, ddof=0)), 2),
        "min_amount": round(float(np.min(completed_amounts)), 2),
        "max_amount": round(float(np.max(completed_amounts)), 2),
        "p95_amount": round(float(np.percentile(completed_amounts, 95)), 2),
    }


class FinancialAnalyzer:
    """Object-oriented analytics wrapper for web API and report compatibility."""

    def __init__(self, transactions: Iterable[Transaction]) -> None:
        # Materialize transactions and build the initial record table
        self.transactions = list(transactions)
        self.df = transactions_to_dataframe(self.transactions)

    def period_stats(self, period: str = "monthly") -> _RecordTable:
        # Return period statistics formatted with standard analyzer column names
        period_table = get_period_statistics(self.df, period=period)
        output_cols = ["period", "count", "total", "average", "max", "min"]
        if period_table.empty:
            return _RecordTable([], output_cols)
        mapped_rows = [
            {
                "period": row["period"],
                "count": row["tx_count"],
                "total": row["total_amount"],
                "average": row["avg_amount"],
                "max": row["max_amount"],
                "min": row["min_amount"],
            }
            for row in period_table.to_dict("records")
        ]
        return _RecordTable(mapped_rows, output_cols)

    def type_comparison(self) -> _RecordTable:
        # Return transaction-type comparison formatted with standard analyzer column names
        type_table = compare_transaction_types(self.df)
        output_cols = ["tx_type", "count", "total_amount", "average_amount"]
        if type_table.empty:
            return _RecordTable([], output_cols)
        mapped_rows = [
            {
                "tx_type": row["tx_type"],
                "count": row["tx_count"],
                "total_amount": row["total_amount"],
                "average_amount": row["avg_amount"],
            }
            for row in type_table.to_dict("records")
        ]
        return _RecordTable(mapped_rows, output_cols)

    def top_accounts_by_volume(self, top_n: int = 5) -> _RecordTable:
        # Return top accounts by volume formatted with standard analyzer column names
        top_table = top_accounts_by_volume(self.df, top_n=top_n)
        output_cols = ["account_number", "tx_count", "total_volume"]
        if top_table.empty:
            return _RecordTable([], output_cols)
        mapped_rows = [
            {
                "account_number": row["account_number"],
                "tx_count": row["tx_count"],
                "total_volume": row["total_volume"],
            }
            for row in top_table.to_dict("records")
        ]
        return _RecordTable(mapped_rows, output_cols)

