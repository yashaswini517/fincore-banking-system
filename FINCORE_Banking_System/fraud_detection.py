"""Rule-based and statistical suspicious transaction detection module."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import numpy as np

from models import Transaction

DEFAULT_HIGH_AMOUNT_THRESHOLD = 50000.0
DEFAULT_RAPID_TX_LIMIT = 3
DEFAULT_RAPID_WINDOW_MINUTES = 10
DEFAULT_REPEATED_TRANSFER_COUNT = 2
DEFAULT_LARGE_DEPOSIT_THRESHOLD = 25000.0
DEFAULT_WITHDRAW_AFTER_DEPOSIT_MINUTES = 30
DEFAULT_STD_DEV_MULTIPLIER = 3.0
MIN_HISTORY_FOR_ZSCORE = 5


@dataclass
class FraudConfig:
    """Configuration thresholds for suspicious transaction rules."""

    high_amount_threshold: float = DEFAULT_HIGH_AMOUNT_THRESHOLD
    rapid_tx_limit: int = DEFAULT_RAPID_TX_LIMIT
    rapid_window_minutes: int = DEFAULT_RAPID_WINDOW_MINUTES
    repeated_transfer_prior_count: int = DEFAULT_REPEATED_TRANSFER_COUNT
    large_deposit_threshold: float = DEFAULT_LARGE_DEPOSIT_THRESHOLD
    withdraw_after_deposit_minutes: int = DEFAULT_WITHDRAW_AFTER_DEPOSIT_MINUTES
    std_dev_multiplier: float = DEFAULT_STD_DEV_MULTIPLIER


def _parse_timestamp(ts: str) -> datetime:
    """Parse either 'YYYY-MM-DD HH:MM:SS' or ISO 'YYYY-MM-DDTHH:MM:SS'."""
    cleaned = (ts or "").strip().replace(" ", "T")
    return datetime.fromisoformat(cleaned)


def _primary_account(tx: Transaction) -> Optional[str]:
    if tx.tx_type == "Deposit":
        return tx.destination_account
    return tx.source_account


def _account_related(tx: Transaction, account_number: str) -> bool:
    return tx.source_account == account_number or tx.destination_account == account_number


class FraudDetector:
    """Evaluates individual transactions and full ledgers for suspicious activity."""

    def __init__(self, config: Optional[FraudConfig] = None) -> None:
        self.config = config or FraudConfig()

    def evaluate_transaction(
        self,
        candidate: Transaction,
        historical_transactions: List[Transaction],
    ) -> List[str]:
        """Evaluate a candidate transaction against prior transactions and return flag reasons."""
        reasons: List[str] = []
        prior = [
            tx
            for tx in historical_transactions
            if tx.reference_id != candidate.reference_id and tx.status not in {"Failed", "Reversed"}
        ]
        try:
            candidate_dt = _parse_timestamp(candidate.timestamp)
        except ValueError:
            return reasons

        acct = _primary_account(candidate)

        # Rule 1: Single transaction above high-value threshold
        if candidate.amount > self.config.high_amount_threshold:
            reasons.append(
                f"High single transaction amount ({candidate.amount:,.2f} > "
                f"{self.config.high_amount_threshold:,.2f})"
            )

        if acct:
            acct_history = [tx for tx in prior if _account_related(tx, acct)]

            # Rule 2: Rapid burst (> N transactions within short time window)
            window_start = candidate_dt - timedelta(minutes=self.config.rapid_window_minutes)
            recent_in_window = []
            for tx in acct_history:
                try:
                    dt = _parse_timestamp(tx.timestamp)
                except ValueError:
                    continue
                if window_start <= dt <= candidate_dt:
                    recent_in_window.append(tx)

            if len(recent_in_window) + 1 > self.config.rapid_tx_limit:
                reasons.append(
                    f"High frequency: {len(recent_in_window) + 1} transactions within "
                    f"{self.config.rapid_window_minutes} minutes"
                )

            # Rule 3: Repeated transfers of the same amount to the same destination account
            if candidate.tx_type == "Transfer" and candidate.destination_account:
                lookback_start = candidate_dt - timedelta(hours=24)
                same_transfers = []
                for tx in prior:
                    if (
                        tx.tx_type == "Transfer"
                        and tx.source_account == candidate.source_account
                        and tx.destination_account == candidate.destination_account
                        and abs(tx.amount - candidate.amount) < 1e-6
                    ):
                        try:
                            dt = _parse_timestamp(tx.timestamp)
                        except ValueError:
                            continue
                        if lookback_start <= dt <= candidate_dt:
                            same_transfers.append(tx)
                if len(same_transfers) >= self.config.repeated_transfer_prior_count:
                    reasons.append(
                        f"Repeated transfer of {candidate.amount:,.2f} to "
                        f"{candidate.destination_account} ({len(same_transfers) + 1} times in 24h)"
                    )

            # Rule 4: Withdrawal immediately after a large deposit
            if candidate.tx_type == "Withdrawal":
                deposit_window_start = candidate_dt - timedelta(
                    minutes=self.config.withdraw_after_deposit_minutes
                )
                for tx in prior:
                    if (
                        tx.tx_type == "Deposit"
                        and tx.destination_account == acct
                        and tx.amount >= self.config.large_deposit_threshold
                    ):
                        try:
                            dt = _parse_timestamp(tx.timestamp)
                        except ValueError:
                            continue
                        if deposit_window_start <= dt <= candidate_dt and candidate.amount >= 0.5 * tx.amount:
                            reasons.append(
                                f"Rapid withdrawal ({candidate.amount:,.2f}) within "
                                f"{self.config.withdraw_after_deposit_minutes} mins of large deposit "
                                f"({tx.amount:,.2f}, ref {tx.reference_id})"
                            )
                            break

            # Rule 5: NumPy Z-score statistical outlier (> 3 standard deviations)
            prior_vals = []
            for tx in acct_history:
                try:
                    if _parse_timestamp(tx.timestamp) <= candidate_dt:
                        prior_vals.append(tx.amount)
                except ValueError:
                    continue
            prior_amounts = np.array(prior_vals, dtype=float)
            if prior_amounts.size >= MIN_HISTORY_FOR_ZSCORE:
                mean_val = float(np.mean(prior_amounts))
                std_val = float(np.std(prior_amounts, ddof=0))
                if std_val > 0:
                    z_score = (candidate.amount - mean_val) / std_val
                    if z_score > self.config.std_dev_multiplier:
                        reasons.append(
                            f"Statistical outlier: amount {candidate.amount:,.2f} is "
                            f"{z_score:.2f} std devs above account mean ({mean_val:,.2f})"
                        )
                elif candidate.amount > mean_val * 3 and candidate.amount > 10000:
                    reasons.append(
                        f"Statistical outlier: amount {candidate.amount:,.2f} is >3x constant "
                        f"historical amount ({mean_val:,.2f})"
                    )

        return reasons

    def scan_all_transactions(self, transactions: List[Transaction]) -> List[Transaction]:
        """Re-evaluate all transactions chronologically and return flagged Transaction objects."""
        ordered = sorted(transactions, key=lambda t: t.timestamp)
        flagged: List[Transaction] = []
        seen_history: List[Transaction] = []

        for tx in ordered:
            if tx.status in {"Failed", "Reversed"}:
                continue
            reasons = self.evaluate_transaction(tx, seen_history)
            if reasons:
                tx.flag_reasons = reasons
                if tx.status == "Success":
                    tx.status = "Flagged"
                flagged.append(tx)
            elif tx.flag_reasons or tx.status == "Flagged":
                if not tx.flag_reasons:
                    tx.flag_reasons = ["Marked Flagged in transaction record"]
                flagged.append(tx)
            seen_history.append(tx)

        return flagged

    def scan_all_transactions_dicts(self, transactions: List[Transaction]) -> List[Dict]:
        """Return flagged transaction records as JSON-serializable dicts for web API consumers."""
        flagged_txs = self.scan_all_transactions(transactions)
        return [
            {
                "reference_id": tx.reference_id,
                "timestamp": tx.timestamp,
                "tx_type": tx.tx_type,
                "amount": tx.amount,
                "source_account": tx.source_account or "-",
                "destination_account": tx.destination_account or "-",
                "status": "Flagged",
                "reasons": list(tx.flag_reasons),
            }
            for tx in flagged_txs
        ]

    def summarize_flagged(self, transactions: List[Transaction]) -> Dict[str, int]:
        flagged = [tx for tx in transactions if tx.status == "Flagged" or tx.flag_reasons]
        return {
            "total_transactions": len(transactions),
            "total_flagged": len(flagged),
        }
