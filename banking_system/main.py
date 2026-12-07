"""Command-line menu-driven entry point for the FinVault + FinCore Banking System (Supabase + Local)."""

from typing import Optional

from analysis import (
    compare_transaction_types,
    get_period_statistics,
    overall_numpy_summary,
    top_accounts_by_volume,
    transactions_to_dataframe,
)
from exceptions import BankingError
from report_generator import ReportGenerator
from transaction_service import BankingService
from web_scraper import fetch_financial_rates, format_rates_table


def _prompt(label: str) -> str:
    try:
        return input(label).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nInput cancelled.")
        return ""


def _print_header(title: str) -> None:
    print("\n" + "=" * 72)
    print(f"  {title}")
    print("=" * 72)


def handle_customer_menu(service: BankingService) -> None:
    while True:
        _print_header("CUSTOMER & ACCOUNT MANAGEMENT")
        print("1. Create Customer Profile (+ Primary Savings/Current Account)")
        print("2. View All Customers")
        print("3. Update Customer Profile")
        print("4. Delete Customer Profile")
        print("5. Open Account / Book FD / Mutual Fund")
        print("6. View All Accounts / Customer Accounts")
        print("7. Update Account Status (Active/Frozen/Closed)")
        print("0. Back to Main Menu")

        choice = _prompt("Select option: ")
        try:
            if choice == "1":
                name = _prompt("Full Name: ")
                phone = _prompt("10-digit Phone: ")
                email = _prompt("Email: ")
                address = _prompt("Address: ")
                dob = _prompt("Date of Birth (YYYY-MM-DD, age 18+): ")
                branch = _prompt("Branch Code (0402/0118/0205/0310/0512) [0402]: ") or "0402"
                ptype = _prompt("Primary Account Type (Savings / Current) [Savings]: ") or "Savings"
                res = service.create_customer_with_account(name, phone, email, address, dob, ptype, branch)
                cust, acct = res["customer"], res["account"]
                print(
                    f"\n[SUCCESS] Created {cust.customer_id}: {cust.name}\n"
                    f"  Primary {acct.account_type} A/C: {acct.account_number} (IFSC: {acct.ifsc_code})\n"
                    f"  ATM Card: {acct.atm_card_number} (PIN: {acct.atm_pin}) | Cheque: {acct.cheque_start_no}-{acct.cheque_end_no}"
                )

            elif choice == "2":
                customers = service.list_customers()
                if not customers:
                    print("No customers found.")
                else:
                    print(f"\n{'ID':<12} {'Name':<20} {'Phone':<12} {'Branch':<7} {'DOB':<12} {'Email'}")
                    print("-" * 82)
                    for c in customers:
                        print(f"{c.customer_id:<12} {c.name[:19]:<20} {c.phone:<12} {c.branch_code:<7} {c.dob:<12} {c.email}")

            elif choice == "3":
                cid = _prompt("Customer ID to update: ")
                print("(Leave any field blank to keep existing value)")
                name = _prompt("New Name: ")
                phone = _prompt("New 10-digit Phone: ")
                email = _prompt("New Email: ")
                address = _prompt("New Address: ")
                cust = service.update_customer(cid, name or None, phone or None, email or None, address or None)
                print(f"\n[SUCCESS] Updated Customer {cust.customer_id}: {cust.name}")

            elif choice == "4":
                cid = _prompt("Customer ID to delete: ")
                cust = service.delete_customer(cid)
                print(f"\n[SUCCESS] Deleted Customer {cust.customer_id} ({cust.name}).")

            elif choice == "5":
                cid = _prompt("Customer ID: ")
                acc_type = _prompt("Product Type (Savings / Current / FD / MutualFund): ")
                init_dep = _prompt("Deposit / Investment Amount: ")
                tenure = int(_prompt("Tenure Months (for FD/MF, e.g. 12) [12]: ") or "12")
                scheme = _prompt("Mutual Fund Scheme (optional): ")
                funding = _prompt("Funding Savings/Current A/C (required for FD/MF): ") or None
                acct = service.create_account(cid, acc_type, init_dep, tenure, scheme, funding_account_number=funding)
                print(
                    f"\n[SUCCESS] Opened {acct.account_type} A/C {acct.account_number} (IFSC {acct.ifsc_code}) "
                    f"Balance: {acct.balance:,.2f} | Est. Maturity: {acct.maturity_amount:,.2f}"
                )

            elif choice == "6":
                cid = _prompt("Enter Customer ID to filter (or press Enter for ALL accounts): ")
                accounts = service.get_customer_accounts(cid) if cid else service.list_accounts()
                if not accounts:
                    print("No accounts found.")
                else:
                    print(f"\n{'Account No':<16} {'Cust ID':<12} {'Type':<11} {'IFSC':<12} {'Balance':>12} {'Status'}")
                    print("-" * 78)
                    for a in accounts:
                        print(
                            f"{a.account_number:<16} {a.customer_id:<12} {a.account_type:<11} "
                            f"{a.ifsc_code:<12} {a.balance:>12,.2f} {a.status}"
                        )

            elif choice == "7":
                acc_no = _prompt("Account Number: ")
                status = _prompt("New Status (Active / Frozen / Closed): ")
                acct = service.update_account_status(acc_no, status)
                print(f"\n[SUCCESS] Account {acct.account_number} status is now '{acct.status}'.")

            elif choice == "0":
                return
            else:
                print("[ERROR] Invalid menu option.")
        except (BankingError, ValueError) as exc:
            print(f"\n[BANKING ERROR] {exc}")
        except Exception as exc:
            print(f"\n[UNEXPECTED ERROR] {exc}")


def handle_transaction_menu(service: BankingService) -> None:
    while True:
        _print_header("TRANSACTIONS & DATA STRUCTURES")
        print("1. Deposit Money")
        print("2. Withdraw Money (Branch Slip / ATM Card / Cheque)")
        print("3. Fund Transfer")
        print("4. Balance, ATM & Cheque Enquiry")
        print("5. View Account Transaction History (Linked List)")
        print("6. Queue a Pending Transaction (FIFO Queue)")
        print(f"7. Process Pending Transaction Queue ({len(service.pending_queue)} pending)")
        print("8. View Recent Completed Transactions (LIFO Stack)")
        print("9. Undo Last Transaction (LIFO Stack)")
        print("0. Back to Main Menu")

        choice = _prompt("Select option: ")
        try:
            if choice == "1":
                acc = _prompt("Destination Account Number: ")
                amt = _prompt("Amount: ")
                ref = _prompt("Reference ID (blank to auto-generate): ")
                desc = _prompt("Description: ")
                tx = service.deposit(acc, amt, ref or None, desc)
                print(f"\n[SUCCESS] Deposit {tx.reference_id} | Amount: {tx.amount:,.2f} | Status: {tx.status}")

            elif choice == "2":
                acc = _prompt("Source Account Number: ")
                amt = _prompt("Amount: ")
                channel = _prompt("Channel (Branch Slip / ATM Card / Cheque) [Branch Slip]: ") or "Branch Slip"
                card = _prompt("ATM Card (16-digit, if ATM): ") if channel.lower().startswith("atm") else ""
                pin = _prompt("ATM PIN (4-digit, if ATM): ") if channel.lower().startswith("atm") else ""
                cheque = _prompt("Cheque Leaf # (if Cheque): ") if channel.lower().startswith("cheque") else ""
                ref = _prompt("Reference ID (blank to auto-generate): ")
                desc = _prompt("Description: ")
                tx = service.withdrawal(acc, amt, ref or None, desc, channel=channel, atm_card_number=card, atm_pin=pin, cheque_number=cheque)
                print(f"\n[SUCCESS] Withdrawal {tx.reference_id} ({tx.channel}) | Amount: {tx.amount:,.2f} | Status: {tx.status}")

            elif choice == "3":
                src = _prompt("Source Account Number: ")
                dst = _prompt("Destination Account Number: ")
                amt = _prompt("Amount: ")
                ref = _prompt("Reference ID (blank to auto-generate): ")
                desc = _prompt("Description: ")
                tx = service.transfer(src, dst, amt, ref or None, desc)
                print(f"\n[SUCCESS] Transfer {tx.reference_id} | Amount: {tx.amount:,.2f} | Status: {tx.status}")

            elif choice == "4":
                acc = _prompt("Account Number: ")
                info = service.balance_enquiry(acc)
                print(
                    f"\nAccount : {info['account_number']} ({info['account_type']}) | IFSC: {info['ifsc_code']}\n"
                    f"Holder  : {info['customer_name']} ({info['customer_id']})\n"
                    f"Status  : {info['status']} | Opened: {info['date_opened']}\n"
                    f"Balance : {info['balance']:,.2f} | ATM: {info['atm_card_number'] or '-'} | Cheque: {info['cheque_range']}"
                )

            elif choice == "5":
                acc = _prompt("Account Number: ")
                history = service.get_account_history(acc)
                if not history:
                    print("No transactions recorded for this account.")
                else:
                    print(f"\n{'Ref ID':<18} {'Timestamp':<19} {'Type':<10} {'Channel':<12} {'Amount':>11} {'Status':<9}")
                    print("-" * 84)
                    for tx in history:
                        print(f"{tx.reference_id:<18} {tx.timestamp[:19]:<19} {tx.tx_type:<10} {tx.channel[:11]:<12} {tx.amount:>11,.2f} {tx.status:<9}")

            elif choice == "6":
                tx_type = _prompt("Type (Deposit / Withdrawal / Transfer): ")
                src: Optional[str] = _prompt("Source Account Number: ") if tx_type.strip().title() in {"Withdrawal", "Transfer"} else None
                dst: Optional[str] = _prompt("Destination Account Number: ") if tx_type.strip().title() in {"Deposit", "Transfer"} else None
                amt = _prompt("Amount: ")
                desc = _prompt("Description: ")
                queued = service.enqueue_transaction(tx_type, amt, src, dst, description=desc)
                print(f"\n[QUEUED] {queued['reference_id']} added to FIFO queue. Size: {len(service.pending_queue)}")

            elif choice == "7":
                if service.pending_queue.is_empty():
                    print("Pending transaction queue is empty.")
                else:
                    results = service.process_pending_queue()
                    print(f"\n[PROCESSED] Executed {len(results)} queued transaction(s) in FIFO order.")

            elif choice == "8":
                for idx, tx in enumerate(service.view_recent_stack(10), start=1):
                    print(f"  {idx:>2}. {tx.reference_id} | {tx.timestamp} | {tx.tx_type:<10} | {tx.amount:>10,.2f} | {tx.status}")

            elif choice == "9":
                undone = service.undo_last_transaction()
                print(f"\n[UNDO SUCCESS] Reversed {undone.tx_type} {undone.reference_id} ({undone.amount:,.2f}).")

            elif choice == "0":
                return
            else:
                print("[ERROR] Invalid menu option.")
        except BankingError as exc:
            print(f"\n[BANKING ERROR] {exc}")
        except Exception as exc:
            print(f"\n[UNEXPECTED ERROR] {exc}")


def handle_fraud_and_analysis(service: BankingService) -> None:
    while True:
        _print_header("FRAUD DETECTION & FINANCIAL ANALYSIS")
        print("1. Run Suspicious Transaction Scan")
        print("2. Overall NumPy Statistical Summary")
        print("3. Daily / Monthly / Yearly Transaction Statistics")
        print("4. Deposits vs Withdrawals vs Transfers Comparison")
        print("5. Top Accounts by Transaction Volume")
        print("0. Back to Main Menu")

        choice = _prompt("Select option: ")
        try:
            df = transactions_to_dataframe(service.transactions)
            if choice == "1":
                flagged = service.run_fraud_scan()
                print(f"\nScan complete: {len(flagged)} suspicious transaction(s) flagged out of {len(service.transactions)}.")
                for tx in flagged:
                    print(f"\n* {tx.reference_id} | {tx.timestamp} | {tx.tx_type} | Amount: {tx.amount:,.2f}")
                    for r in tx.flag_reasons:
                        print(f"    Reason: {r}")

            elif choice == "2":
                kpis = overall_numpy_summary(df)
                for key, val in kpis.items():
                    label = key.replace("_", " ").title()
                    formatted = f"{val:,.2f}" if isinstance(val, float) else str(val)
                    print(f"  {label:<20}: {formatted}")

            elif choice == "3":
                p = _prompt("Choose period - D (Daily), M (Monthly), Y (Yearly): ") or "M"
                stats = get_period_statistics(df, period=p)
                print("\n" + (stats.to_string(index=False) if not stats.empty else "No data available."))

            elif choice == "4":
                comp = compare_transaction_types(df)
                print("\n" + (comp.to_string(index=False) if not comp.empty else "No data available."))

            elif choice == "5":
                top_n = max(1, int(_prompt("Top accounts count [5]: ") or "5"))
                top = top_accounts_by_volume(df, top_n=top_n)
                print("\n" + (top.to_string(index=False) if not top.empty else "No data available."))

            elif choice == "0":
                return
            else:
                print("[ERROR] Invalid menu option.")
        except (BankingError, ValueError) as exc:
            print(f"\n[ERROR] {exc}")


def handle_reports_menu(service: BankingService, reporter: ReportGenerator) -> None:
    while True:
        _print_header("REPORTS & EXPORTS")
        print("1. Generate Account Statement (CSV, TXT & PDF)")
        print("2. Generate Financial Summary Report + Charts (TXT & PNG)")
        print("3. Generate Suspicious Transaction Report (TXT & CSV)")
        print("0. Back to Main Menu")

        choice = _prompt("Select option: ")
        try:
            if choice == "1":
                acc = _prompt("Account Number: ")
                start_d = _prompt("Start Date (YYYY-MM-DD): ")
                end_d = _prompt("End Date (YYYY-MM-DD): ")
                res = reporter.generate_account_statement(service, acc, start_d, end_d, export_pdf=True)
                print("\n" + res["preview"])
                for fmt, path in res["files"].items():
                    print(f"  {fmt.upper()}: {path}")

            elif choice == "2":
                period = _prompt("Summary Period (D / M / Y, default M): ") or "M"
                res = reporter.generate_financial_summary_report(service, period=period, include_charts=True)
                print("\n" + res["preview"])
                for kind, path in res["files"].items():
                    print(f"  {kind}: {path}")

            elif choice == "3":
                res = reporter.generate_suspicious_report(service)
                print("\n" + res["preview"])
                for fmt, path in res["files"].items():
                    print(f"  {fmt.upper()}: {path}")

            elif choice == "0":
                return
        except (BankingError, ValueError) as exc:
            print(f"\n[ERROR] {exc}")


def main() -> None:
    service = BankingService(data_dir="data")
    reporter = ReportGenerator(reports_dir="data/reports")

    while True:
        _print_header("FINVAULT BANKING & FINANCIAL ANALYSIS SYSTEM")
        print(f"DB Mode: {service.db_mode.upper()} ({service.db.url})")
        print(f"Loaded : {len(service.customers)} Customers | {len(service.account_directory)} Accounts | {len(service.transactions)} Transactions")
        print("1. Customer & Account Management (Savings / Current / FD / MF)")
        print("2. Banking Transactions (Branch / ATM / Cheque / Queue / Undo)")
        print("3. Fraud Detection & Pandas/NumPy Financial Analysis")
        print("4. Live Web Financial Rates (Ethical Scraper + Fallback)")
        print("5. Generate Reports & Charts (CSV / TXT / PDF / PNG)")
        print("6. Connect / Configure Supabase Database")
        print("7. Seed / Reset Sample Dataset")
        print("0. Exit")

        choice = _prompt("Enter your choice: ")
        try:
            if choice == "1":
                handle_customer_menu(service)
            elif choice == "2":
                handle_transaction_menu(service)
            elif choice == "3":
                handle_fraud_and_analysis(service)
            elif choice == "4":
                _print_header("PUBLIC FINANCIAL EXCHANGE RATES")
                print(format_rates_table(fetch_financial_rates()))
            elif choice == "5":
                handle_reports_menu(service, reporter)
            elif choice == "6":
                url = _prompt("Supabase URL (https://xxxx.supabase.co): ")
                key = _prompt("Supabase Secret / API Key: ")
                service.connect_supabase(url, key, save_to_env=True)
                print(f"[SUCCESS] Connected to Supabase ({service.db.url}).")
            elif choice == "7":
                confirm = _prompt(f"Seed sample dataset into {service.db_mode.upper()}? (yes/no): ").lower()
                if confirm in {"y", "yes"}:
                    service.seed_sample_data()
                    print("\n[SUCCESS] Sample dataset populated.")
            elif choice == "0":
                print("Thank you for using FinVault Banking System. Goodbye!")
                break
            else:
                print("[ERROR] Invalid choice.")
        except BankingError as exc:
            print(f"\n[BANKING ERROR] {exc}")
        except Exception as exc:
            print(f"\n[UNEXPECTED ERROR] {exc}")


if __name__ == "__main__":
    main()
