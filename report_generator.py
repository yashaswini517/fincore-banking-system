"""Report and chart generation module (Account Statements, Financial Summaries, Fraud Reports)."""

import csv
import os
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from analysis import (
    FinancialAnalyzer,
    compare_transaction_types,
    get_period_statistics,
    overall_numpy_summary,
    top_accounts_by_volume,
    transactions_to_dataframe,
)
from exceptions import DataStorageError
from models import Account, Transaction
from validators import validate_date_str


class ReportGenerator:
    """Generates CSV, TXT, PDF reports and Matplotlib charts without mutating pyplot backend."""

    def __init__(
        self,
        reports_dir: str = os.path.join("data", "reports"),
        output_dir: Optional[str] = None,
    ) -> None:
        self.reports_dir = output_dir or reports_dir
        try:
            os.makedirs(self.reports_dir, exist_ok=True)
        except OSError as exc:
            raise DataStorageError(f"Could not create reports directory: {exc}") from exc

    @staticmethod
    def _parse_bound(bound: Optional[Union[str, date]], field_name: str) -> Optional[date]:
        if bound is None:
            return None
        if isinstance(bound, date):
            return bound
        return validate_date_str(str(bound), field_name=field_name, allow_empty=True)

    def generate_account_statement(
        self,
        service: Any,
        account_number: str,
        start_date_str: Optional[Union[str, date]] = None,
        end_date_str: Optional[Union[str, date]] = None,
        export_pdf: bool = True,
    ) -> Dict[str, Any]:
        """Export an account statement for a date range to CSV, TXT, and optional PDF."""
        account = service.get_account(account_number, require_active=False)
        customer = service.customers.get(account.customer_id)
        start_dt = self._parse_bound(start_date_str, "Start Date")
        end_dt = self._parse_bound(end_date_str, "End Date")
        if start_dt and end_dt and end_dt < start_dt:
            raise ValueError("End date cannot be earlier than start date.")

        history = service.get_account_history(account.account_number)
        filtered: List[Transaction] = []
        for tx in history:
            try:
                tx_day = datetime.strptime(tx.timestamp[:10], "%Y-%m-%d").date()
            except ValueError:
                continue
            if start_dt and tx_day < start_dt:
                continue
            if end_dt and tx_day > end_dt:
                continue
            filtered.append(tx)

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = f"statement_{account.account_number}_{stamp}"
        csv_path = os.path.join(self.reports_dir, f"{base_name}.csv")
        txt_path = os.path.join(self.reports_dir, f"{base_name}.txt")
        pdf_path = os.path.join(self.reports_dir, f"{base_name}.pdf")

        fieldnames = [
            "reference_id",
            "timestamp",
            "tx_type",
            "channel",
            "amount",
            "source_account",
            "destination_account",
            "status",
            "description",
        ]
        try:
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for tx in filtered:
                    row = tx.to_csv_dict()
                    writer.writerow({k: row.get(k, "") for k in fieldnames})

            total_credits = sum(
                tx.amount
                for tx in filtered
                if tx.status in {"Success", "Flagged"}
                and tx.destination_account == account.account_number
            )
            total_debits = sum(
                tx.amount
                for tx in filtered
                if tx.status in {"Success", "Flagged"}
                and tx.source_account == account.account_number
            )

            holder_label = customer.name if customer else account.customer_name
            lines = [
                "=" * 86,
                "                  FINVAULT BANKING TRANSACTION & FINANCIAL ANALYSIS",
                "                                 ACCOUNT STATEMENT",
                "=" * 86,
                f"Account Number : {account.account_number} ({account.account_type}) | IFSC: {account.ifsc_code}",
                f"Account Status : {account.status} | Branch: {account.branch_code}",
                f"Customer Name  : {holder_label} ({account.customer_id})",
                f"Period         : {start_dt or 'Beginning'} to {end_dt or 'Latest'}",
                f"Current Balance: {account.balance:,.2f}",
                f"Total Credits  : {total_credits:,.2f}   |   Total Debits: {total_debits:,.2f}",
                "-" * 86,
                f"{'Ref ID':<18} {'Timestamp':<19} {'Type':<10} {'Amount':>11} {'Status':<9} {'Description'}",
                "-" * 86,
            ]
            if not filtered:
                lines.append("No transactions found in the selected date range.")
            else:
                for tx in filtered:
                    lines.append(
                        f"{tx.reference_id:<18} {tx.timestamp[:19]:<19} {tx.tx_type:<10} "
                        f"{tx.amount:>11,.2f} {tx.status:<9} {tx.description[:25]}"
                    )
            lines.append("=" * 86)
            statement_text = "\n".join(lines)

            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(statement_text)

            generated_files = {"csv": csv_path, "txt": txt_path}

            if export_pdf:
                fig = Figure(figsize=(8.5, 11))
                FigureCanvasAgg(fig)
                fig.text(
                    0.05,
                    0.95,
                    statement_text,
                    va="top",
                    ha="left",
                    family="monospace",
                    fontsize=7.3,
                )
                with PdfPages(pdf_path) as pdf:
                    pdf.savefig(fig, bbox_inches="tight")
                generated_files["pdf"] = pdf_path

        except OSError as exc:
            raise DataStorageError(f"Failed to export account statement: {exc}") from exc

        return {
            "account_number": account.account_number,
            "transaction_count": len(filtered),
            "files": generated_files,
            "preview": statement_text,
        }

    def generate_financial_summary_report(
        self,
        service: Any,
        period: str = "M",
        include_charts: bool = True,
    ) -> Dict[str, Any]:
        """Generate daily/monthly/yearly financial summary TXT report and Matplotlib charts."""
        df = transactions_to_dataframe(service.transactions)
        kpis = overall_numpy_summary(df)
        period_df = get_period_statistics(df, period=period)
        type_df = compare_transaction_types(df)
        top_df = top_accounts_by_volume(df, top_n=5)

        key = period.upper().strip()
        period_label = {
            "D": "Daily",
            "DAILY": "Daily",
            "M": "Monthly",
            "MONTHLY": "Monthly",
            "Y": "Yearly",
            "YEARLY": "Yearly",
        }.get(key, "Monthly")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        txt_path = os.path.join(self.reports_dir, f"financial_summary_{period_label.lower()}_{stamp}.txt")

        lines = [
            "=" * 78,
            f"            FINANCIAL SUMMARY REPORT ({period_label.upper()} BREAKDOWN)",
            "=" * 78,
            f"Generated At       : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Total Records      : {kpis['total_records']} "
            f"(Completed: {kpis['completed_count']}, Flagged: {kpis['flagged_count']}, "
            f"Failed: {kpis['failed_count']}, Reversed: {kpis['reversed_count']})",
            f"Total Volume       : {kpis['total_volume']:,.2f}",
            f"Mean / Median      : {kpis['mean_amount']:,.2f} / {kpis['median_amount']:,.2f}",
            f"Std Dev / 95th Pct : {kpis['std_amount']:,.2f} / {kpis['p95_amount']:,.2f}",
            f"Min / Max Amount   : {kpis['min_amount']:,.2f} / {kpis['max_amount']:,.2f}",
            "",
            f"--- {period_label} Statistics ---",
            period_df.to_string(index=False) if not period_df.empty else "No data available.",
            "",
            "--- Deposits vs Withdrawals vs Transfers ---",
            type_df.to_string(index=False) if not type_df.empty else "No data available.",
            "",
            "--- Top 5 Accounts by Transaction Volume ---",
            top_df.to_string(index=False) if not top_df.empty else "No data available.",
            "=" * 78,
        ]
        report_text = "\n".join(lines)

        try:
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(report_text)
        except OSError as exc:
            raise DataStorageError(f"Failed to write financial summary report: {exc}") from exc

        files: Dict[str, str] = {"txt": txt_path}

        if include_charts and not period_df.empty:
            chart_period_path = os.path.join(
                self.reports_dir, f"chart_volume_{period_label.lower()}_{stamp}.png"
            )
            fig = Figure(figsize=(9, 4.5))
            FigureCanvasAgg(fig)
            ax = fig.add_subplot(111)
            ax.bar([str(x) for x in period_df["period"]], period_df["total_amount"], color="#2563eb")
            ax.set_title(f"{period_label} Transaction Volume")
            ax.set_xlabel("Period")
            ax.set_ylabel("Total Amount")
            ax.tick_params(axis="x", rotation=45)
            fig.tight_layout()
            fig.savefig(chart_period_path, dpi=120)
            files["period_chart"] = chart_period_path

        if include_charts and not type_df.empty:
            chart_type_path = os.path.join(self.reports_dir, f"chart_tx_types_{stamp}.png")
            fig = Figure(figsize=(7, 4.5))
            FigureCanvasAgg(fig)
            ax = fig.add_subplot(111)
            ax.bar(
                type_df["tx_type"],
                type_df["total_amount"],
                color=["#10b981", "#f43f5e", "#3b82f6"][: len(type_df)],
            )
            ax.set_title("Transaction Volume by Type (Deposits vs Withdrawals vs Transfers)")
            ax.set_xlabel("Transaction Type")
            ax.set_ylabel("Total Amount")
            fig.tight_layout()
            fig.savefig(chart_type_path, dpi=120)
            files["type_chart"] = chart_type_path

        return {"files": files, "preview": report_text}

    def generate_suspicious_report(self, service: Any) -> Dict[str, Any]:
        """Generate TXT and CSV reports of all suspicious/flagged transactions."""
        flagged = service.run_fraud_scan()
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        txt_path = os.path.join(self.reports_dir, f"suspicious_transactions_{stamp}.txt")
        csv_path = os.path.join(self.reports_dir, f"suspicious_transactions_{stamp}.csv")

        lines = [
            "=" * 84,
            "                       SUSPICIOUS TRANSACTION MONITORING REPORT",
            "=" * 84,
            f"Generated At       : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Total Transactions : {len(service.transactions)}",
            f"Flagged Count      : {len(flagged)}",
            "-" * 84,
        ]
        if not flagged:
            lines.append("No suspicious transactions detected.")
        else:
            for tx in flagged:
                lines.append(
                    f"[{tx.reference_id}] {tx.timestamp} | {tx.tx_type:<10} | "
                    f"Amount: {tx.amount:>10,.2f} | Src: {tx.source_account or '-':<14} | "
                    f"Dst: {tx.destination_account or '-':<14}"
                )
                for reason in tx.flag_reasons:
                    lines.append(f"    -> Flag Reason: {reason}")
        lines.append("=" * 84)
        report_text = "\n".join(lines)

        try:
            with open(txt_path, "w", encoding="utf-8") as f:
                f.write(report_text)

            fieldnames = [
                "reference_id",
                "timestamp",
                "tx_type",
                "amount",
                "source_account",
                "destination_account",
                "status",
                "flag_reasons",
            ]
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for tx in flagged:
                    row = tx.to_csv_dict()
                    writer.writerow({k: row[k] for k in fieldnames})
        except OSError as exc:
            raise DataStorageError(f"Failed to write suspicious transaction report: {exc}") from exc

        return {
            "flagged_count": len(flagged),
            "files": {"txt": txt_path, "csv": csv_path},
            "preview": report_text,
        }

    # ------------------------------------------------------------------
    # Compatibility helpers for Web Portal (web_server.py)
    # ------------------------------------------------------------------
    def export_account_statement(
        self,
        account: Account,
        transactions: List[Transaction],
        start_date: Optional[Union[str, date]] = None,
        end_date: Optional[Union[str, date]] = None,
    ) -> Dict[str, Path]:
        class _Shim:
            customers = {account.customer_id: None}

            @staticmethod
            def get_account(_acc, require_active=False):
                return account

            @staticmethod
            def get_account_history(acc_no):
                return [
                    t for t in transactions if t.source_account == acc_no or t.destination_account == acc_no
                ]

        res = self.generate_account_statement(_Shim(), account.account_number, start_date, end_date, export_pdf=True)
        return {k: Path(v) for k, v in res["files"].items()}

    def export_financial_summary(
        self,
        analyzer: FinancialAnalyzer,
        period: str = "monthly",
    ) -> Dict[str, Optional[Path]]:
        class _Shim:
            transactions = analyzer.transactions

        res = self.generate_financial_summary_report(_Shim(), period=period, include_charts=True)
        return {k: Path(v) for k, v in res["files"].items()}

    def export_suspicious_report(self, flagged_records: List[Dict[str, Any]]) -> Path:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = Path(self.reports_dir) / f"suspicious_transactions_{stamp}.txt"
        lines = [f"SUSPICIOUS TRANSACTION REPORT (Count: {len(flagged_records)})", "=" * 72]
        for rec in flagged_records:
            lines.append(
                f"{rec['reference_id']} | {rec['timestamp']} | {rec['tx_type']} | "
                f"{rec['amount']:,.2f} | Reasons: {'; '.join(rec.get('reasons', []))}"
            )
        out_path.write_text("\n".join(lines), encoding="utf-8")
        return out_path