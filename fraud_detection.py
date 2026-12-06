"""Rule-based suspicious transaction detector using NumPy statistics."""

from datetime import datetime, timedelta
from typing import Dict, List
import numpy as np
from models import Transaction


class FraudDetector:
    """Evaluates transactions against rule-based and statistical anomaly rules."""

    def __init__(
        self,
        high_value_threshold: float = 50000.0,
        rapid_tx_count: int = 3,
        rapid_tx_window_minutes: int = 10,
        repeat_transfer_threshold: int = 3,
        large_deposit_threshold: float = 40000.0,
        post_deposit_window_minutes: int = 30,
        zscore_threshold: float = 3.0,
    ) -> None:
        self.high_value_threshold = high_value_threshold
        self.rapid_tx_count = rapid_tx_count
        self.rapid_tx_window_minutes = rapid_tx_window_minutes
        self.repeat_transfer_threshold = repeat_transfer_threshold
        self.large_deposit_threshold = large_deposit_threshold
        self.post_deposit_window_minutes = post_deposit_window_minutes
        self.zscore_threshold = zscore_threshold

    @staticmethod
    def _parse_ts(ts_str: str) -> datetime:
        """Parse ISO timestamp string safely."""
        return datetime.fromisoformat(ts_str)

    def evaluate_transaction(
        self,
        candidate: Transaction,
        historical_transactions: List[Transaction],
    ) -> List[str]:
        """Return a list of human-readable flag reasons for `candidate`."""
        reasons: List[str] = []
        cand_time = self._parse_ts(candidate.timestamp)

        if candidate.amount >= self.high_value_threshold:
            reasons.append(
                f"High-value transaction ({candidate.amount:,.2f} >= {self.high_value_threshold:,.2f})"
            )

        involved_accounts = {acc for acc in (candidate.source_account, candidate.destination_account) if acc}
        account_prior = [
            tx
            for tx in historical_transactions
            if tx.reference_id != candidate.reference_id
            and ({tx.source_account, tx.destination_account} & involved_accounts)
        ]

        window_start = cand_time - timedelta(minutes=self.rapid_tx_window_minutes)
        recent_count = 0
        for tx in account_prior:
            try:
                tx_time = self._parse_ts(tx.timestamp)
            except ValueError:
                continue
            if window_start <= tx_time <= cand_time:
                recent_count += 1
        if (recent_count + 1) > self.rapid_tx_count:
            reasons.append(
                f"Rapid transaction velocity ({recent_count + 1} txns within {self.rapid_tx_window_minutes} mins)"
            )

        if candidate.tx_type == "Transfer" and candidate.destination_account:
            matching_transfers = [
                tx
                for tx in historical_transactions
                if tx.tx_type == "Transfer"
                and tx.destination_account == candidate.destination_account
                and abs(tx.amount - candidate.amount) < 1e-6
            ]
            if (len(matching_transfers) + 1) >= self.repeat_transfer_threshold:
                reasons.append(
                    f"Repeated transfer of {candidate.amount:,.2f} to account {candidate.destination_account} "
                    f"({len(matching_transfers) + 1} times)"
                )

        if candidate.tx_type == "Withdrawal" and candidate.source_account:
            deposit_window_start = cand_time - timedelta(minutes=self.post_deposit_window_minutes)
            for tx in historical_transactions:
                if tx.tx_type == "Deposit" and tx.destination_account == candidate.source_account:
                    if tx.amount >= self.large_deposit_threshold:
                        try:
                            dep_time = self._parse_ts(tx.timestamp)
                        except ValueError:
                            continue
                        if deposit_window_start <= dep_time <= cand_time:
                            reasons.append(
                                f"Withdrawal shortly after large deposit of {tx.amount:,.2f} "
                                f"within {self.post_deposit_window_minutes} mins"
                            )
                            break

        amounts_arr = np.array([tx.amount for tx in account_prior], dtype=float)
        if amounts_arr.size >= 3:
            mean_val = float(np.mean(amounts_arr))
            std_val = float(np.std(amounts_arr, ddof=1))
            if std_val > 0:
                z_score = abs(candidate.amount - mean_val) / std_val
                if z_score > self.zscore_threshold:
                    reasons.append(
                        f"Statistical outlier ({z_score:.2f} std devs from account mean {mean_val:,.2f})"
                    )

        return reasons

    def scan_all_transactions(self, transactions: List[Transaction]) -> List[Dict]:
        """Scan a chronological list of transactions and return structured flag records."""
        sorted_txs = sorted(transactions, key=lambda t: t.timestamp)
        flagged_records: List[Dict] = []
        seen_so_far: List[Transaction] = []

        for tx in sorted_txs:
            reasons = list(tx.flag_reasons)
            evaluated = self.evaluate_transaction(tx, seen_so_far)
            for r in evaluated:
                if r not in reasons:
                    reasons.append(r)

            if reasons or tx.status == "Flagged":
                flagged_records.append(
                    {
                        "reference_id": tx.reference_id,
                        "timestamp": tx.timestamp,
                        "tx_type": tx.tx_type,
                        "amount": tx.amount,
                        "source_account": tx.source_account or "-",
                        "destination_account": tx.destination_account or "-",
                        "status": "Flagged",
                        "reasons": reasons if reasons else ["Marked Flagged in transaction record"],
                    }
                )
            seen_so_far.append(tx)

        return flagged_records
