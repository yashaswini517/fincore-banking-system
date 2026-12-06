"""Command-line menu-driven entry point backed by SQLite database persistence."""

from typing import List
from analysis import FinancialAnalyzer
from exceptions import BankingError
from fraud_detection import FraudDetector
from report_generator import ReportGenerator
from transaction_service import BankingService
from validators import validate_date_str
from web_scraper import FinancialWebExtractor


def print_table(headers: List[str], rows: List[List[str]]) -> None:
    if not rows:
        print("  (No records in database)")
        return
    widths = [len(h) for h in headers]
    for r in rows:
        for idx, val in enumerate(r):
            widths[idx] = max(widths[idx], len(str(val)))

    sep = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    header_line = "|" + "|".join(f" {headers[i]:<{widths[i]}} " for i in range(len(headers))) + "|"
    print(sep)
    print(header_line)
    print(sep)
    for r in rows:
        print("|" + "|".join(f" {str(r[i]):<{widths[i]}} " for i in range(len(headers))) + "|")
    print(sep)


def display_menu() -> None:
    print("\n" + "=" * 62)
    print(" FINCORE BANKING & FINANCIAL ANALYSIS SYSTEM (SQLite DB)")
    print("=" * 62)
    print(" 1. Add New Customer Profile")
    print(" 2. View / Update / Delete Customer")
    print(" 3. Open Account (Savings / Current / FD / MutualFund)")
    print(" 4. View All Accounts / Balance Enquiry")
    print(" 5. Deposit Funds")
    print(" 6. Withdraw Funds")
    print(" 7. Fund Transfer Between Accounts")
    print(" 8. Pending Queue (FIFO) & Recent Stack (LIFO Undo)")
    print(" 9. View Account Transaction History (Linked List)")
    print("10. Detect Suspicious Transactions")
    print("11. Financial Analysis (Pandas & NumPy)")
    print("12. Fetch Public Financial / Exchange Rates")
    print("13. Export Reports (Statement / Summary / Suspicious)")
    print(" 0. Exit")
    print("=" * 62)


def handle_customer_manage(service: BankingService) -> None:
    customers = service.list_customers()
    rows = [
        [c.customer_id, c.name, c.phone, c.email, c.dob, c.address]
        for c in customers
    ]
    print_table(["Cust ID", "Name", "Phone", "Email", "DOB", "Address"], rows)

    action = input("Enter [U] to update, [D] to delete, or [Enter] to return: ").strip().upper()
    if action == "U":
        cid = input("Customer ID: ").strip()
        name = input("New Name (leave blank to keep): ").strip() or None
        phone = input("New 10-digit Phone (leave blank to keep): ").strip() or None
        email = input("New Email (leave blank to keep): ").strip() or None
        address = input("New Address (leave blank to keep): ").strip() or None
        dob = input("New DOB YYYY-MM-DD (leave blank to keep): ").strip() or None
        updated = service.update_customer(cid, name=name, phone=phone, email=email, address=address, dob=dob)
        print(f"Updated customer {updated.customer_id} in SQLite database.")
    elif action == "D":
        cid = input("Customer ID to delete: ").strip()
        service.delete_customer(cid)
        print(f"Customer {cid} deleted from SQLite database.")


def handle_queue_and_stack(service: BankingService) -> None:
    print(f"Pending Queue size: {len(service.pending_queue)} | Recent Stack size: {len(service.recent_stack)}")
    print(" [E] Enqueue pending transaction   [P] Process next queued item")
    print(" [S] View last 5 transactions (LIFO)   [U] Undo last transaction")
    choice = input("Select option or [Enter] to return: ").strip().upper()

    if choice == "E":
        tx_type = input("Type (Deposit/Withdrawal/Transfer): ").strip().capitalize()
        amount = input("Amount: ").strip()
        src = input("Source Account (or blank): ").strip() or None
        dst = input("Destination Account (or blank): ").strip() or None
        size = service.enqueue_pending_transaction(
            {"tx_type": tx_type, "amount": amount, "source_account": src, "destination_account": dst}
        )
        print(f"Queued request. Current FIFO queue length: {size}")
    elif choice == "P":
        tx = service.process_next_pending_transaction()
        if tx:
            print(f"Processed queued transaction {tx.reference_id} ({tx.tx_type} {tx.amount:,.2f}) -> {tx.status}")
        else:
            print("Pending queue is empty.")
    elif choice == "S":
        recent = service.recent_stack.recent(5)
        rows = [[t.reference_id, t.timestamp, t.tx_type, f"{t.amount:,.2f}", t.status] for t in recent]
        print_table(["Ref ID", "Timestamp", "Type", "Amount", "Status"], rows)
    elif choice == "U":
        undone = service.undo_last_transaction()
        if undone:
            print(f"Undid transaction {undone.reference_id} ({undone.tx_type} of {undone.amount:,.2f}).")
        else:
            print("No transactions on stack to undo.")


def handle_analysis(service: BankingService) -> None:
    analyzer = FinancialAnalyzer(service.transactions)
    period = input("Period for stats (daily / monthly / yearly) [monthly]: ").strip().lower() or "monthly"
    if period not in {"daily", "monthly", "yearly"}:
        period = "monthly"

    stats_df = analyzer.period_stats(period)
    print(f"\n--- {period.capitalize()} Transaction Statistics ---")
    if stats_df.empty:
        print("No transaction data available.")
    else:
        print(stats_df.to_string(index=False))

    type_df = analyzer.type_comparison()
    print("\n--- Deposits vs Withdrawals vs Transfers ---")
    if not type_df.empty:
        print(type_df.to_string(index=False))

    top_df = analyzer.top_accounts_by_volume(5)
    print("\n--- Top Accounts by Volume ---")
    if not top_df.empty:
        print(top_df.to_string(index=False))


def handle_reports(service: BankingService, reporter: ReportGenerator) -> None:
    print(" [1] Export Account Statement (CSV & TXT)")
    print(" [2] Export Financial Summary Report & Chart")
    print(" [3] Export Suspicious Transaction Report")
    sub = input("Choose report type: ").strip()

    if sub == "1":
        acc_num = input("Account Number: ").strip()
        account = service.get_account(acc_num)
        start_d = validate_date_str(input("Start Date YYYY-MM-DD (optional): ").strip(), "Start date")
        end_d = validate_date_str(input("End Date YYYY-MM-DD (optional): ").strip(), "End date")
        paths = reporter.export_account_statement(account, service.transactions, start_d, end_d)
        for fmt, p in paths.items():
            print(f"Exported {fmt.upper()}: {p}")
    elif sub == "2":
        period = input("Summary period (daily / monthly / yearly) [monthly]: ").strip().lower() or "monthly"
        analyzer = FinancialAnalyzer(service.transactions)
        out = reporter.export_financial_summary(analyzer, period=period)
        for key, path_val in out.items():
            if path_val is not None:
                print(f"Exported {key}: {path_val}")
    elif sub == "3":
        flagged = service.fraud_detector.scan_all_transactions(service.transactions)
        out_path = reporter.export_suspicious_report(flagged)
        print(f"Suspicious transaction report saved to: {out_path}")
    else:
        print("Invalid report option.")


def run_cli() -> None:
    detector = FraudDetector()
    service = BankingService(data_dir="data", fraud_detector=detector)
    reporter = ReportGenerator(output_dir="data")
    scraper = FinancialWebExtractor()
    print(f"Connected to SQLite database: {service.db_path}")

    while True:
        display_menu()
        choice = input("Enter choice: ").strip()

        try:
            if choice == "1":
                name = input("Full Name: ")
                phone = input("10-digit Phone: ")
                email = input("Email: ")
                address = input("Address: ")
                dob = input("Date of Birth (YYYY-MM-DD): ")
                cust = service.create_customer(name, phone, email, address, dob)
                print(f"Customer stored in database. ID: {cust.customer_id}")

            elif choice == "2":
                handle_customer_manage(service)

            elif choice == "3":
                cid = input("Customer ID: ")
                acc_type = input("Account Type (Savings / Current / FD / MutualFund): ")
                deposit_amt = input("Initial Deposit Amount: ")
                tenure = input("FD Tenure in months (0 if not FD) [0]: ").strip() or "0"
                scheme = input("Mutual Fund Scheme (optional): ").strip()
                acc = service.create_account(cid, acc_type, float(deposit_amt), int(tenure), scheme)
                print(f"Account opened: {acc.account_number} ({acc.account_type}) | Balance: {acc.balance:,.2f}")

            elif choice == "4":
                acc_num = input("Enter Account Number for balance enquiry (or press Enter for all): ").strip()
                if acc_num:
                    acc = service.balance_enquiry(acc_num)
                    print(
                        f"Account {acc.account_number} | Holder: {acc.customer_id} | "
                        f"Type: {acc.account_type} | Balance: {acc.balance:,.2f} | Status: {acc.status}"
                    )
                else:
                    accs = service.list_accounts()
                    rows = [
                        [a.account_number, a.customer_id, a.account_type, f"{a.balance:,.2f}", a.min_balance, a.status]
                        for a in accs
                    ]
                    print_table(["Account No", "Customer ID", "Type", "Balance", "Min Bal", "Status"], rows)

            elif choice == "5":
                acc_num = input("Destination Account Number: ")
                amt = input("Deposit Amount: ")
                desc = input("Description [Deposit]: ").strip() or "Deposit"
                tx = service.deposit(acc_num, amt, description=desc)
                print(f"Transaction {tx.reference_id} -> {tx.status} | Saved to database.")
                if tx.flag_reasons:
                    print("Flags:", "; ".join(tx.flag_reasons))

            elif choice == "6":
                acc_num = input("Source Account Number: ")
                amt = input("Withdrawal Amount: ")
                desc = input("Description [Withdrawal]: ").strip() or "Withdrawal"
                tx = service.withdraw(acc_num, amt, description=desc)
                print(f"Transaction {tx.reference_id} -> {tx.status}.")
                if tx.flag_reasons:
                    print("Flags:", "; ".join(tx.flag_reasons))

            elif choice == "7":
                src = input("Source Account Number: ")
                dst = input("Destination Account Number: ")
                amt = input("Transfer Amount: ")
                desc = input("Description [Fund Transfer]: ").strip() or "Fund Transfer"
                tx = service.transfer(src, dst, amt, description=desc)
                print(f"Transfer {tx.reference_id} -> {tx.status}.")
                if tx.flag_reasons:
                    print("Flags:", "; ".join(tx.flag_reasons))

            elif choice == "8":
                handle_queue_and_stack(service)

            elif choice == "9":
                acc_num = input("Account Number: ")
                history = service.get_account_history(acc_num)
                rows = [
                    [
                        t.reference_id,
                        t.timestamp,
                        t.tx_type,
                        f"{t.amount:,.2f}",
                        t.source_account or "-",
                        t.destination_account or "-",
                        t.status,
                    ]
                    for t in history
                ]
                print_table(["Ref ID", "Timestamp", "Type", "Amount", "From", "To", "Status"], rows)

            elif choice == "10":
                flagged = detector.scan_all_transactions(service.transactions)
                rows = [
                    [
                        f["reference_id"],
                        f["timestamp"],
                        f["tx_type"],
                        f"{f['amount']:,.2f}",
                        " | ".join(f["reasons"]),
                    ]
                    for f in flagged
                ]
                print_table(["Ref ID", "Timestamp", "Type", "Amount", "Flag Reasons"], rows)

            elif choice == "11":
                handle_analysis(service)

            elif choice == "12":
                rates, mode = scraper.fetch_market_rates()
                print(f"\nMarket Rates ({mode}):")
                rows = [[r["Pair"], r["Rate"], r["Source"], r["Updated"]] for r in rates]
                print_table(["Instrument / Pair", "Rate", "Source", "Updated"], rows)

            elif choice == "13":
                handle_reports(service, reporter)

            elif choice == "0":
                print("Exiting Banking System. Goodbye.")
                break

            else:
                print("Invalid menu selection. Please choose a valid option from 0 to 13.")

        except BankingError as exc:
            print(f"[Banking Error] {exc}")
        except ValueError as exc:
            print(f"[Input Error] {exc}")
        except Exception as exc:
            print(f"[Unexpected Error] {exc}")


if __name__ == "__main__":
    run_cli()
