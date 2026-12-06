"""Report exporter for account statements, financial summaries, and suspicious activity."""

from pathlib import Path
from typing import Dict, List, Optional
import pandas as pd
from analysis import FinancialAnalyzer
from models import Account, Transaction


class ReportGenerator:
    """Generates CSV, TXT, optional PDF, and optional matplotlib charts in the output directory."""

    def __init__(self, output_dir: str = "data") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def filter_transactions_for_account(
        transactions: List[Transaction],
        account_number: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> List[Transaction]:
        """Filter transactions touching `account_number` within optional [start_date, end_date] (YYYY-MM-DD)."""
        matched: List[Transaction] = []
        for tx in transactions:
            if tx.source_account != account_number and tx.destination_account != account_number:
                continue
            tx_day = tx.timestamp[:10]
            if start_date and tx_day < start_date:
                continue
            if end_date and tx_day > end_date:
                continue
            matched.append(tx)
        matched.sort(key=lambda t: t.timestamp)
        return matched

    def export_account_statement(
        self,
        account: Account,
        transactions: List[Transaction],
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Path]:
        """Export account statement to CSV and TXT (plus PDF if reportlab is installed)."""
        txs = self.filter_transactions_for_account(transactions, account.account_number, start_date, end_date)
        base_name = f"statement_{account.account_number}"
        csv_path = self.output_dir / f"{base_name}.csv"
        txt_path = self.output_dir / f"{base_name}.txt"

        rows = [
            {
                "Reference ID": t.reference_id,
                "Timestamp": t.timestamp,
                "Type": t.tx_type,
                "Amount": f"{t.amount:.2f}",
                "Source Account": t.source_account or "-",
                "Destination Account": t.destination_account or "-",
                "Status": t.status,
                "Description": t.description,
            }
            for t in txs
        ]
        pd.DataFrame(rows).to_csv(csv_path, index=False)

        lines = [
            "=" * 76,
            f"ACCOUNT STATEMENT - {account.account_number}",
            f"Type: {account.account_type} | Status: {account.status} | Current Balance: {account.balance:,.2f}",
            f"Date Range: {start_date or 'Beginning'} to {end_date or 'Latest'}",
            "=" * 76,
            f"{'Timestamp':<20} {'Type':<11} {'Amount':>12} {'Status':<8} {'Ref ID'}",
            "-" * 76,
        ]
        for t in txs:
            lines.append(
                f"{t.timestamp:<20} {t.tx_type:<11} {t.amount:>12,.2f} {t.status:<8} {t.reference_id}"
            )
        if not txs:
            lines.append("No transactions found for the selected period.")
        lines.append("=" * 76)
        txt_content = "\n".join(lines) + "\n"
        txt_path.write_text(txt_content, encoding="utf-8")

        exported: Dict[str, Path] = {"csv": csv_path, "txt": txt_path}

        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas

            pdf_path = self.output_dir / f"{base_name}.pdf"
            c = canvas.Canvas(str(pdf_path), pagesize=letter)
            _, height = letter
            y = height - 50
            for line in lines[:55]:
                c.setFont("Courier", 9)
                c.drawString(40, y, line[:95])
                y -= 14
                if y < 50:
                    c.showPage()
                    y = height - 50
            c.save()
            exported["pdf"] = pdf_path
        except ImportError:
            pass

        return exported

    def export_financial_summary(
        self,
        analyzer: FinancialAnalyzer,
        period: str = "monthly",
    ) -> Dict[str, Optional[Path]]:
        """Save financial summary report to TXT/CSV and generate an optional matplotlib chart."""
        stats_df = analyzer.period_stats(period)
        type_df = analyzer.type_comparison()
        top_df = analyzer.top_accounts_by_volume()

        txt_path = self.output_dir / f"financial_summary_{period}.txt"
        csv_path = self.output_dir / f"financial_summary_{period}.csv"
        stats_df.to_csv(csv_path, index=False)

        report_text = (
            f"FINANCIAL SUMMARY REPORT ({period.upper()})\n"
            + "=" * 60
            + "\n\n[Period Statistics]\n"
            + (stats_df.to_string(index=False) if not stats_df.empty else "No data")
            + "\n\n[Transaction Type Comparison]\n"
            + (type_df.to_string(index=False) if not type_df.empty else "No data")
            + "\n\n[Top Accounts by Volume]\n"
            + (top_df.to_string(index=False) if not top_df.empty else "No data")
            + "\n"
        )
        txt_path.write_text(report_text, encoding="utf-8")

        chart_path: Optional[Path] = None
        try:
            import matplotlib.pyplot as plt

            if not stats_df.empty:
                fig, ax = plt.subplots(figsize=(9, 4.5))
                ax.bar(stats_df["period"].astype(str), stats_df["total"].astype(float), color="#2b6cb0")
                ax.set_title(f"Transaction Volume ({period.capitalize()})")
                ax.set_xlabel("Period")
                ax.set_ylabel("Total Amount")
                plt.xticks(rotation=35, ha="right")
                plt.tight_layout()
                chart_path = self.output_dir / f"chart_{period}_volume.png"
                plt.savefig(chart_path, dpi=150)
                plt.close(fig)
        except ImportError:
            chart_path = None

        return {"txt": txt_path, "csv": csv_path, "chart": chart_path}

    def export_suspicious_report(self, flagged_records: List[Dict]) -> Path:
        """Write a suspicious transaction report to a text file and return its path."""
        report_path = self.output_dir / "suspicious_transactions_report.txt"
        lines = [
            "SUSPICIOUS TRANSACTION REPORT",
            "=" * 70,
            f"Total Flagged Transactions: {len(flagged_records)}",
            "-" * 70,
        ]
        for rec in flagged_records:
            lines.append(
                f"Ref: {rec['reference_id']} | Time: {rec['timestamp']} | Type: {rec['tx_type']} | "
                f"Amount: {rec['amount']:,.2f} | Src: {rec['source_account']} -> Dst: {rec['destination_account']}"
            )
            for reason in rec["reasons"]:
                lines.append(f"   - Reason: {reason}")
        if not flagged_records:
            lines.append("No suspicious transactions detected.")
        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return report_path
