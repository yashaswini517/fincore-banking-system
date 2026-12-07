"""Unified core banking service supporting Supabase Cloud DB (with Local JSON/CSV fallback).

Combines:
- Branch-prefixed 14-digit accounts, IFSC codes, Savings/Current/FD/MutualFund products
- ATM Card + PIN and 25-leaf Cheque Book withdrawal verification
- FIFO pending queue, LIFO undo stack, O(1) hash map directory, Linked List per-account ledger
- Rule-based + NumPy 3-sigma fraud detection
- Supabase PostgREST persistence with automatic local JSON/CSV fallback when `.env` is absent
"""

import os
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from data_structures import (
    AccountDirectory,
    TransactionLinkedList,
    TransactionQueue,
    TransactionStack,
)
from database import (
    LocalFileBankingDatabase,
    SupabaseBankingDatabase,
    create_database_backend,
    save_supabase_env,
)
from exceptions import (
    InsufficientBalanceError,
    InvalidAccountError,
    InvalidAmountError,
    InvalidCustomerError,
    MinimumBalanceViolationError,
    TransactionUndoError,
    ValidationError,
)
from fraud_detection import FraudDetector
from models import (
    Account,
    BRANCH_DIRECTORY,
    Customer,
    FD_RATE_BY_TENURE,
    Transaction,
    generate_branch_account_number,
    generate_customer_id,
    generate_reference_id,
)
from validators import (
    validate_account_exists,
    validate_account_type,
    validate_active_account,
    validate_address,
    validate_amount,
    validate_atm_withdrawal,
    validate_branch_code,
    validate_cheque_withdrawal,
    validate_dob_and_age,
    validate_email,
    validate_name,
    validate_phone,
    validate_reference_id,
)

SAVINGS_MINIMUM_BALANCE = 1000.0


class BankingService:
    """Coordinates customers, accounts, transactions, fraud checks, and Supabase/local storage."""

    def __init__(
        self,
        data_dir: str = "data",
        fraud_detector: Optional[FraudDetector] = None,
        db: Optional[Any] = None,
    ) -> None:
        self.data_dir = data_dir
        os.makedirs(self.data_dir, exist_ok=True)
        self.db = db or create_database_backend(data_dir=data_dir)

        self.customers: Dict[str, Customer] = {}
        self.account_directory = AccountDirectory()
        self.account_map = self.account_directory  # Compatibility alias for web_server.py
        self.account_histories: Dict[str, TransactionLinkedList] = {}
        self.pending_queue = TransactionQueue()
        self.recent_stack = TransactionStack()
        self.transactions: List[Transaction] = []
        self.reference_ids: Set[str] = set()
        self.fraud_detector = fraud_detector or FraudDetector()

        self.load_all_data()

    @property
    def db_mode(self) -> str:
        """Return 'supabase' when connected to Supabase Cloud, or 'local' for JSON/CSV."""
        return getattr(self.db, "mode", "local")

    def load_all_data(self) -> None:
        """Load customers, accounts, and transactions from the active database backend."""
        self.customers.clear()
        self.account_directory = AccountDirectory()
        self.account_map = self.account_directory
        self.account_histories.clear()
        self.recent_stack = TransactionStack()
        self.transactions.clear()
        self.reference_ids.clear()

        custs = self.db.fetch_all_customers()
        accs = self.db.fetch_all_accounts()
        txs = self.db.fetch_all_transactions()

        # Auto-seed realistic dataset on first run if using local fallback and completely empty
        if self.db_mode == "local" and not custs and not accs and not txs:
            self.seed_sample_data()
            return

        for cust in custs:
            self.customers[cust.customer_id] = cust

        for acc in accs:
            if not acc.customer_name or acc.customer_name == "Unknown":
                holder = self.customers.get(acc.customer_id)
                if holder:
                    acc.customer_name = holder.name
            self.account_directory.add(acc)
            self.account_histories[acc.account_number] = TransactionLinkedList()

        for tx in sorted(txs, key=lambda t: t.timestamp):
            self._index_loaded_transaction(tx)

    def _index_loaded_transaction(self, tx: Transaction) -> None:
        self.transactions.append(tx)
        self.reference_ids.add(tx.reference_id)
        for acc_num in (tx.source_account, tx.destination_account):
            if acc_num:
                self.account_histories.setdefault(acc_num, TransactionLinkedList()).append(tx)
        if tx.status in {"Success", "Flagged"}:
            self.recent_stack.push(tx)

    def connect_supabase(
        self,
        supabase_url: str,
        api_key: str,
        save_to_env: bool = True,
        env_path: Optional[Path] = None,
    ) -> None:
        """Test and switch the active backend to Supabase Cloud PostgreSQL."""
        candidate = SupabaseBankingDatabase(supabase_url=supabase_url, api_key=api_key)
        candidate.test_connection()
        if save_to_env:
            target_env = env_path or (Path(__file__).resolve().parent / ".env")
            save_supabase_env(target_env, supabase_url, api_key)
        self.db = candidate
        self.load_all_data()

    def sync_current_data_to_supabase(self) -> Dict[str, int]:
        """Push all currently loaded customers, accounts, and transactions to Supabase."""
        if self.db_mode != "supabase":
            raise ValidationError("Connect to Supabase first before syncing data.")
        for c in self.customers.values():
            self.db.upsert_customer(c)
        for a in self.account_directory.all_accounts():
            self.db.upsert_account(a)
        for tx in self.transactions:
            self.db.upsert_transaction(tx)
        return {
            "customers": len(self.customers),
            "accounts": len(self.account_directory),
            "transactions": len(self.transactions),
        }

    # ------------------------------------------------------------------
    # ID & Reference Generators
    # ------------------------------------------------------------------
    def _new_unique_customer_id(self) -> str:
        cid = generate_customer_id()
        while cid in self.customers:
            cid = generate_customer_id()
        return cid

    def _new_unique_account_number(self, branch_code: str, account_type: str) -> str:
        acc_num = generate_branch_account_number(branch_code, account_type)
        while self.account_directory.exists(acc_num):
            acc_num = generate_branch_account_number(branch_code, account_type)
        return acc_num

    def generate_reference_id(self, custom_ref: Optional[str] = None) -> str:
        if custom_ref and custom_ref.strip():
            return validate_reference_id(custom_ref, self.reference_ids)
        ref = generate_reference_id()
        while ref in self.reference_ids:
            ref = generate_reference_id()
        return ref

    # ------------------------------------------------------------------
    # Customer Management (CRUD)
    # ------------------------------------------------------------------
    def create_customer_with_account(
        self,
        name: str,
        phone: str,
        email: str,
        address: str,
        dob: str,
        primary_account_type: str = "Savings",
        branch_code: str = "0402",
    ) -> Dict[str, Any]:
        """Create a customer profile and open their primary Savings or Current account."""
        valid_name = validate_name(name)
        valid_phone = validate_phone(phone)
        valid_email = validate_email(email)
        valid_address = validate_address(address)
        valid_dob = validate_dob_and_age(dob, min_age=18)
        valid_branch = validate_branch_code(branch_code)
        valid_type = validate_account_type(primary_account_type)
        if valid_type not in ("Savings", "Current"):
            raise InvalidAccountError("Primary account at onboarding must be 'Savings' or 'Current'.")

        customer = Customer(
            customer_id=self._new_unique_customer_id(),
            name=valid_name,
            phone=valid_phone,
            email=valid_email,
            address=valid_address,
            dob=valid_dob,
            branch_code=valid_branch,
        )

        acc_num = self._new_unique_account_number(valid_branch, valid_type)
        rate = 3.50 if valid_type == "Savings" else 0.0
        account = Account(
            account_number=acc_num,
            customer_id=customer.customer_id,
            customer_name=customer.name,
            account_type=valid_type,
            balance=0.0,
            branch_code=valid_branch,
            interest_rate=rate,
        )

        self.db.upsert_customer(customer)
        self.db.upsert_account(account)
        self.customers[customer.customer_id] = customer
        self.account_directory.add(account)
        self.account_histories[acc_num] = TransactionLinkedList()
        return {"customer": customer, "account": account}

    def create_customer(
        self,
        name: str,
        phone: str,
        email: str,
        address: str,
        dob: str,
        branch_code: str = "0402",
    ) -> Customer:
        """Create a standalone customer profile."""
        customer = Customer(
            customer_id=self._new_unique_customer_id(),
            name=validate_name(name),
            phone=validate_phone(phone),
            email=validate_email(email),
            address=validate_address(address),
            dob=validate_dob_and_age(dob, min_age=18),
            branch_code=validate_branch_code(branch_code),
        )
        self.db.upsert_customer(customer)
        self.customers[customer.customer_id] = customer
        return customer

    def get_customer(self, customer_id: str) -> Customer:
        cid = (customer_id or "").strip().upper()
        customer = self.customers.get(cid)
        if customer is None:
            raise InvalidCustomerError(f"Customer ID '{customer_id}' not found.")
        return customer

    def list_customers(self) -> List[Customer]:
        return sorted(self.customers.values(), key=lambda c: c.customer_id)

    def update_customer(
        self,
        customer_id: str,
        name: Optional[str] = None,
        phone: Optional[str] = None,
        email: Optional[str] = None,
        address: Optional[str] = None,
        dob: Optional[str] = None,
    ) -> Customer:
        customer = self.get_customer(customer_id)
        if name is not None and name.strip():
            customer.name = validate_name(name)
        if phone is not None and phone.strip():
            customer.phone = validate_phone(phone)
        if email is not None and email.strip():
            customer.email = validate_email(email)
        if address is not None and address.strip():
            customer.address = validate_address(address)
        if dob is not None and dob.strip():
            customer.dob = validate_dob_and_age(dob, min_age=18)

        self.db.upsert_customer(customer)
        return customer

    def delete_customer(self, customer_id: str) -> Customer:
        customer = self.get_customer(customer_id)
        accounts = self.account_directory.by_customer(customer.customer_id)
        active_or_funded = [
            acc for acc in accounts if (acc.status == "Active" and acc.balance > 0) or acc.balance > 0
        ]
        if active_or_funded:
            nums = ", ".join(acc.account_number for acc in active_or_funded)
            raise ValidationError(
                f"Cannot delete customer '{customer.customer_id}': funded accounts exist ({nums}). "
                "Withdraw or close accounts first."
            )

        for acc in accounts:
            self.account_directory.remove(acc.account_number)
            self.account_histories.pop(acc.account_number, None)
        self.db.delete_customer(customer.customer_id)
        del self.customers[customer.customer_id]
        return customer

    def delete_customer_verified(self, customer_name: str, account_number: str) -> Customer:
        """Delete a customer only after verifying holder name + owned account number."""
        account = self.get_account(account_number)
        provided_name = " ".join((customer_name or "").strip().split()).lower()
        if not provided_name or provided_name != account.customer_name.strip().lower():
            raise InvalidCustomerError(
                f"Verification failed: Account {account.account_number} belongs to '{account.customer_name}', "
                f"not '{customer_name}'."
            )
        return self.delete_customer(account.customer_id)

    # ------------------------------------------------------------------
    # Account Management (Savings, Current, FD, MutualFund)
    # ------------------------------------------------------------------
    def _find_funded_funding_account(
        self,
        customer_id: str,
        required_amount: float,
        funding_account_number: Optional[str] = None,
    ) -> Account:
        cust_accounts = [
            a
            for a in self.account_directory.by_customer(customer_id)
            if a.account_type in ("Savings", "Current") and a.status == "Active"
        ]
        if not cust_accounts:
            raise InsufficientBalanceError(
                "Customer must have an active Savings or Current account before booking an FD or Mutual Fund."
            )

        if funding_account_number:
            src = validate_active_account(self.get_account(funding_account_number), "Funding account")
            if src.customer_id != customer_id:
                raise InvalidAccountError("Selected funding account does not belong to this customer.")
            if src.account_type not in ("Savings", "Current"):
                raise InvalidAccountError("FD or Mutual Fund can only be funded from Savings or Current.")
            avail = round(src.balance - src.min_balance, 2)
            if avail < required_amount:
                raise InsufficientBalanceError(
                    f"Insufficient funds in {src.account_type} A/C {src.account_number}: "
                    f"available above min balance is {avail:,.2f}, required {required_amount:,.2f}."
                )
            return src

        for acc in cust_accounts:
            if round(acc.balance - acc.min_balance, 2) >= required_amount:
                return acc

        total_avail = sum(max(0.0, round(a.balance - a.min_balance, 2)) for a in cust_accounts)
        raise InsufficientBalanceError(
            f"Customer's Savings/Current available balance is {total_avail:,.2f}, "
            f"but {required_amount:,.2f} is required. Deposit funds first."
        )

    def create_account(
        self,
        customer_id: str,
        account_type: str,
        initial_deposit: Any = 0.0,
        tenure_months: int = 0,
        scheme_name: str = "",
        branch_code: Optional[str] = None,
        funding_account_number: Optional[str] = None,
    ) -> Account:
        """Open Savings/Current account, or book FD/MutualFund funded by transfer."""
        customer = self.get_customer(customer_id)
        valid_type = validate_account_type(account_type)
        allow_zero = valid_type == "Current"
        amount = validate_amount(initial_deposit, allow_zero=allow_zero)
        chosen_branch = validate_branch_code(branch_code) if branch_code else customer.branch_code

        tenure = int(tenure_months or 0)
        rate = 0.0
        if valid_type == "FD":
            tenure = tenure if tenure > 0 else 12
            rate = FD_RATE_BY_TENURE.get(tenure, 7.10)
        elif valid_type == "Savings":
            rate = 3.50
        elif valid_type == "MutualFund":
            tenure = tenure if tenure > 0 else 12
            rate = 12.40

        temp_acc = Account(
            account_number="00000000000000",
            customer_id=customer.customer_id,
            customer_name=customer.name,
            account_type=valid_type,
            balance=0.0,
            branch_code=chosen_branch,
            interest_rate=rate,
            tenure_months=tenure,
            scheme_name=scheme_name or "",
        )
        if amount < temp_acc.min_balance:
            raise MinimumBalanceViolationError(
                f"Amount ({amount:,.2f}) must meet {valid_type} minimum balance ({temp_acc.min_balance:,.2f})."
            )

        funding_acc: Optional[Account] = None
        if valid_type in ("FD", "MutualFund"):
            funding_acc = self._find_funded_funding_account(
                customer_id=customer.customer_id,
                required_amount=amount,
                funding_account_number=funding_account_number,
            )

        acc_num = self._new_unique_account_number(chosen_branch, valid_type)
        account = Account(
            account_number=acc_num,
            customer_id=customer.customer_id,
            customer_name=customer.name,
            account_type=valid_type,
            balance=amount,
            branch_code=chosen_branch,
            interest_rate=rate,
            tenure_months=tenure,
            scheme_name=scheme_name or "",
        )

        self.db.upsert_account(account)
        self.account_directory.add(account)
        self.account_histories[acc_num] = TransactionLinkedList()

        if funding_acc is not None:
            funding_acc.balance = round(funding_acc.balance - amount, 2)
            funding_acc.recalculate_returns()
            self.db.upsert_account(funding_acc)
            self.account_directory.add(funding_acc)

            label = "FD Booking Transfer" if valid_type == "FD" else "Mutual Fund Investment Transfer"
            desc = (
                f"FD booked ({account.tenure_months}m @ {account.interest_rate}% | Maturity {account.maturity_amount:,.2f})"
                if valid_type == "FD"
                else f"Mutual Fund ({account.scheme_name} | Est. Gain {account.interest_earned:,.2f})"
            )
            transfer_tx = Transaction(
                reference_id=self.generate_reference_id(),
                timestamp=datetime.now().isoformat(timespec="seconds"),
                tx_type="Transfer",
                channel=label,
                instrument_number=funding_acc.account_number[-6:],
                amount=amount,
                source_account=funding_acc.account_number,
                destination_account=acc_num,
                account_holder_name=customer.name,
                status="Success",
                description=desc,
            )
            self._record_transaction(transfer_tx)
        elif amount > 0:
            opening_tx = Transaction(
                reference_id=self.generate_reference_id(),
                timestamp=datetime.now().isoformat(timespec="seconds"),
                tx_type="Deposit",
                channel="Branch Opening",
                instrument_number=account.atm_card_number[-4:] if account.atm_card_number else "",
                amount=amount,
                source_account=None,
                destination_account=acc_num,
                account_holder_name=customer.name,
                status="Success",
                description=f"{valid_type} opening deposit",
            )
            self._record_transaction(opening_tx)

        return account

    def open_account(
        self,
        customer_id: str,
        account_type: str,
        initial_deposit: Any = 0.0,
        tenure_months: int = 0,
        scheme_name: str = "",
        branch_code: Optional[str] = None,
        funding_account_number: Optional[str] = None,
    ) -> Account:
        """Alias for create_account()."""
        return self.create_account(
            customer_id=customer_id,
            account_type=account_type,
            initial_deposit=initial_deposit,
            tenure_months=tenure_months,
            scheme_name=scheme_name,
            branch_code=branch_code,
            funding_account_number=funding_account_number,
        )

    def get_account(self, account_number: str, require_active: bool = False) -> Account:
        return validate_account_exists(
            account_number,
            self.account_directory.as_dict(),
            require_active=require_active,
        )

    def search_accounts(self, query: str) -> List[Account]:
        q = (query or "").strip().lower()
        if not q:
            return self.list_accounts()
        return [
            acc
            for acc in self.account_directory.all_accounts()
            if q in acc.account_number.lower()
            or q in acc.customer_name.lower()
            or q in acc.customer_id.lower()
        ]

    def get_customer_accounts(self, customer_id: str) -> List[Account]:
        customer = self.get_customer(customer_id)
        return self.account_directory.by_customer(customer.customer_id)

    def list_accounts(self) -> List[Account]:
        return sorted(self.account_directory.all_accounts(), key=lambda a: a.account_number)

    def update_account_status(self, account_number: str, new_status: str) -> Account:
        account = self.get_account(account_number, require_active=False)
        cleaned = (new_status or "").strip().title()
        if cleaned not in {"Active", "Frozen", "Closed"}:
            raise ValidationError("Account status must be 'Active', 'Frozen', or 'Closed'.")
        if cleaned == "Closed" and account.balance > 0:
            raise ValidationError(
                f"Cannot close account '{account.account_number}' while balance is {account.balance:,.2f}."
            )
        account.status = cleaned
        self.db.upsert_account(account)
        return account

    def close_account_verified(self, customer_name: str, account_number: str) -> Account:
        account = self.get_account(account_number)
        provided_name = " ".join((customer_name or "").strip().split()).lower()
        if not provided_name or provided_name != account.customer_name.strip().lower():
            raise InvalidCustomerError(
                f"Verification failed: Account {account.account_number} does not belong to '{customer_name}'."
            )
        if account.balance > 0:
            raise InsufficientBalanceError(
                f"Cannot close account {account.account_number} with remaining balance {account.balance:,.2f}."
            )
        self.db.delete_account(account.account_number)
        self.account_directory.remove(account.account_number)
        self.account_histories.pop(account.account_number, None)
        return account

    def balance_enquiry(self, account_number: str) -> Dict[str, Any]:
        account = self.get_account(account_number, require_active=False)
        customer = self.customers.get(account.customer_id)
        history_len = len(self.account_histories.get(account.account_number, []))
        return {
            "account_number": account.account_number,
            "customer_id": account.customer_id,
            "customer_name": customer.name if customer else account.customer_name,
            "account_type": account.account_type,
            "branch_code": account.branch_code,
            "ifsc_code": account.ifsc_code,
            "balance": account.balance,
            "status": account.status,
            "date_opened": account.date_opened,
            "atm_card_number": account.atm_card_number,
            "cheque_range": f"{account.cheque_start_no}-{account.cheque_end_no}" if account.cheque_start_no else "-",
            "transaction_count": history_len,
        }

    # ------------------------------------------------------------------
    # Transaction Execution, FIFO Queue, LIFO Stack Undo, Linked History
    # ------------------------------------------------------------------
    def _record_transaction(self, tx: Transaction) -> None:
        self.db.insert_transaction(tx)
        self.transactions.append(tx)
        self.reference_ids.add(tx.reference_id)
        for acc_num in (tx.source_account, tx.destination_account):
            if acc_num:
                self.account_histories.setdefault(acc_num, TransactionLinkedList()).append(tx)
        if tx.status in {"Success", "Flagged"}:
            self.recent_stack.push(tx)

    def _record_failed_attempt(
        self,
        tx_type: str,
        amount: float,
        source_account: Optional[str],
        destination_account: Optional[str],
        reason: str,
        reference_id: Optional[str] = None,
    ) -> None:
        ref = reference_id or self.generate_reference_id()
        if ref in self.reference_ids:
            ref = self.generate_reference_id()
        failed_tx = Transaction(
            reference_id=ref,
            timestamp=datetime.now().isoformat(timespec="seconds"),
            tx_type=tx_type,
            amount=amount,
            source_account=source_account,
            destination_account=destination_account,
            status="Failed",
            description=f"Failed: {reason}",
        )
        self._record_transaction(failed_tx)

    def _check_debit_eligibility(self, account: Account, amount: float) -> None:
        if account.balance < amount:
            raise InsufficientBalanceError(
                f"Insufficient balance in '{account.account_number}'. "
                f"Available: {account.balance:,.2f}, Requested: {amount:,.2f}."
            )
        remaining = round(account.balance - amount, 2)
        if remaining < account.min_balance:
            raise MinimumBalanceViolationError(
                f"{account.account_type} account '{account.account_number}' must retain a minimum balance of "
                f"{account.min_balance:,.2f}. Remaining would be {remaining:,.2f}."
            )

    def deposit(
        self,
        account_number: str,
        amount: Any,
        reference_id: Optional[str] = None,
        description: str = "",
        channel: str = "Branch Cash",
        custom_ref: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> Transaction:
        self.enqueue_transaction(
            tx_type="Deposit",
            amount=amount,
            destination_account=account_number,
            reference_id=reference_id or custom_ref,
            description=description,
            channel=channel,
            timestamp=timestamp,
        )
        return self.process_pending_queue()[-1]

    def withdrawal(
        self,
        account_number: str,
        amount: Any,
        reference_id: Optional[str] = None,
        description: str = "",
        channel: str = "Branch Slip",
        atm_card_number: str = "",
        atm_pin: str = "",
        cheque_number: str = "",
        custom_ref: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> Transaction:
        self.enqueue_transaction(
            tx_type="Withdrawal",
            amount=amount,
            source_account=account_number,
            reference_id=reference_id or custom_ref,
            description=description,
            channel=channel,
            atm_card_number=atm_card_number,
            atm_pin=atm_pin,
            cheque_number=cheque_number,
            timestamp=timestamp,
        )
        return self.process_pending_queue()[-1]

    def withdraw(self, account_number: str, amount_input: Any, **kwargs: Any) -> Transaction:
        """Alias for withdrawal() used by web_server.py."""
        return self.withdrawal(account_number, amount_input, **kwargs)

    def transfer(
        self,
        source_account: str,
        destination_account: str,
        amount: Any,
        reference_id: Optional[str] = None,
        description: str = "",
        channel: str = "IMPS / NEFT",
        custom_ref: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> Transaction:
        self.enqueue_transaction(
            tx_type="Transfer",
            amount=amount,
            source_account=source_account,
            destination_account=destination_account,
            reference_id=reference_id or custom_ref,
            description=description,
            channel=channel,
            timestamp=timestamp,
        )
        return self.process_pending_queue()[-1]

    def enqueue_transaction(
        self,
        tx_type: str,
        amount: Any,
        source_account: Optional[str] = None,
        destination_account: Optional[str] = None,
        reference_id: Optional[str] = None,
        description: str = "",
        channel: str = "Branch Cash",
        atm_card_number: str = "",
        atm_pin: str = "",
        cheque_number: str = "",
        timestamp: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_type = (tx_type or "").strip().title()
        if clean_type not in {"Deposit", "Withdrawal", "Transfer"}:
            raise ValidationError("Transaction type must be Deposit, Withdrawal, or Transfer.")

        clean_amount = validate_amount(amount)
        clean_ref = self.generate_reference_id(reference_id)
        queued_refs = {item["reference_id"] for item in self.pending_queue.list_pending()}
        if clean_ref in queued_refs:
            clean_ref = self.generate_reference_id()

        if clean_type == "Deposit":
            dst_acct = self.get_account(destination_account or "", require_active=True)
            src_num, dst_num = None, dst_acct.account_number
        elif clean_type == "Withdrawal":
            src_acct = self.get_account(source_account or "", require_active=True)
            if src_acct.account_type in ("FD", "MutualFund"):
                raise InvalidAccountError(f"Direct withdrawal is not allowed on {src_acct.account_type} accounts.")
            src_num, dst_num = src_acct.account_number, None
        else:
            src_acct = self.get_account(source_account or "", require_active=True)
            dst_acct = self.get_account(destination_account or "", require_active=True)
            if src_acct.account_number == dst_acct.account_number:
                raise InvalidAccountError("Source and destination accounts cannot be the same.")
            if src_acct.account_type in ("FD", "MutualFund"):
                raise InvalidAccountError(f"Direct outward transfer is not allowed from {src_acct.account_type}.")
            src_num, dst_num = src_acct.account_number, dst_acct.account_number

        payload = {
            "tx_type": clean_type,
            "amount": clean_amount,
            "source_account": src_num,
            "destination_account": dst_num,
            "reference_id": clean_ref,
            "description": (description or "").strip(),
            "channel": channel,
            "atm_card_number": atm_card_number,
            "atm_pin": atm_pin,
            "cheque_number": cheque_number,
            "timestamp": timestamp,
        }
        self.pending_queue.enqueue(payload)
        return payload

    def enqueue_pending_transaction(self, request: Dict[str, Any]) -> int:
        self.enqueue_transaction(
            tx_type=request.get("tx_type", ""),
            amount=request.get("amount", 0),
            source_account=request.get("source_account"),
            destination_account=request.get("destination_account"),
            reference_id=request.get("reference_id"),
            description=request.get("description", ""),
            channel=request.get("channel", "Branch Cash"),
            atm_card_number=request.get("atm_card_number", ""),
            atm_pin=request.get("atm_pin", ""),
            cheque_number=request.get("cheque_number", ""),
        )
        return len(self.pending_queue)

    def process_next_pending_transaction(self) -> Optional[Transaction]:
        req = self.pending_queue.dequeue()
        if req is None:
            return None
        return self._execute_request(req)

    def process_pending_queue(self) -> List[Transaction]:
        processed: List[Transaction] = []
        while not self.pending_queue.is_empty():
            req = self.pending_queue.dequeue()
            if req is None:
                break
            processed.append(self._execute_request(req))
        return processed

    def _execute_request(self, req: Dict[str, Any]) -> Transaction:
        tx_type = req["tx_type"]
        amount = req["amount"]
        src_num = req["source_account"]
        dst_num = req["destination_account"]
        ref_id = req["reference_id"]
        desc = req["description"]
        ts = req.get("timestamp") or datetime.now().isoformat(timespec="seconds")

        if tx_type == "Deposit":
            dst_acct = self.get_account(dst_num, require_active=True)
            tx = Transaction(
                reference_id=ref_id,
                timestamp=ts,
                tx_type="Deposit",
                channel=req.get("channel") or "Branch Cash",
                amount=amount,
                source_account=None,
                destination_account=dst_acct.account_number,
                account_holder_name=dst_acct.customer_name,
                status="Success",
                description=desc or "Account Deposit",
            )
            reasons = self.fraud_detector.evaluate_transaction(tx, self.transactions)
            if reasons:
                tx.status = "Flagged"
                tx.flag_reasons = reasons

            dst_acct.balance = round(dst_acct.balance + amount, 2)
            dst_acct.recalculate_returns()
            self.db.upsert_account(dst_acct)
            self.account_directory.add(dst_acct)
            self._record_transaction(tx)
            return tx

        if tx_type == "Withdrawal":
            src_acct = self.get_account(src_num, require_active=True)
            norm_channel = (req.get("channel") or "Branch Slip").strip()
            instrument = "SLIP"
            used_cheque: Optional[int] = None

            if norm_channel.lower() in ("atm", "atm card"):
                norm_channel = "ATM Card"
                instrument = validate_atm_withdrawal(
                    src_acct, req.get("atm_card_number", ""), req.get("atm_pin", "")
                )
                if amount > 40000:
                    raise InvalidAmountError("ATM single-withdrawal limit is 40,000.00.")
            elif norm_channel.lower() in ("cheque", "cheque book"):
                norm_channel = "Cheque"
                used_cheque = validate_cheque_withdrawal(src_acct, req.get("cheque_number", ""))
                instrument = f"CHQ#{used_cheque}"
            else:
                norm_channel = "Branch Slip"

            try:
                self._check_debit_eligibility(src_acct, amount)
            except InsufficientBalanceError as exc:
                self._record_failed_attempt(tx_type, amount, src_num, None, str(exc), ref_id)
                raise

            tx = Transaction(
                reference_id=ref_id,
                timestamp=ts,
                tx_type="Withdrawal",
                channel=norm_channel,
                instrument_number=instrument,
                amount=amount,
                source_account=src_acct.account_number,
                destination_account=None,
                account_holder_name=src_acct.customer_name,
                status="Success",
                description=desc or "Account Withdrawal",
            )
            reasons = self.fraud_detector.evaluate_transaction(tx, self.transactions)
            if reasons:
                tx.status = "Flagged"
                tx.flag_reasons = reasons

            src_acct.balance = round(src_acct.balance - amount, 2)
            if used_cheque is not None:
                src_acct.used_cheques.append(used_cheque)
            src_acct.recalculate_returns()
            self.db.upsert_account(src_acct)
            self.account_directory.add(src_acct)
            self._record_transaction(tx)
            return tx

        # Transfer
        src_acct = self.get_account(src_num, require_active=True)
        dst_acct = self.get_account(dst_num, require_active=True)
        try:
            self._check_debit_eligibility(src_acct, amount)
        except InsufficientBalanceError as exc:
            self._record_failed_attempt(tx_type, amount, src_num, dst_num, str(exc), ref_id)
            raise

        tx = Transaction(
            reference_id=ref_id,
            timestamp=ts,
            tx_type="Transfer",
            channel=req.get("channel") or "IMPS / NEFT",
            amount=amount,
            source_account=src_acct.account_number,
            destination_account=dst_acct.account_number,
            account_holder_name=f"{src_acct.customer_name} -> {dst_acct.customer_name}",
            status="Success",
            description=desc or f"Transfer to {dst_acct.account_number}",
        )
        reasons = self.fraud_detector.evaluate_transaction(tx, self.transactions)
        if reasons:
            tx.status = "Flagged"
            tx.flag_reasons = reasons

        src_acct.balance = round(src_acct.balance - amount, 2)
        dst_acct.balance = round(dst_acct.balance + amount, 2)
        src_acct.recalculate_returns()
        dst_acct.recalculate_returns()
        self.db.upsert_account(src_acct)
        self.db.upsert_account(dst_acct)
        self.account_directory.add(src_acct)
        self.account_directory.add(dst_acct)
        self._record_transaction(tx)
        return tx

    def undo_last_transaction(self) -> Transaction:
        """Pop the most recent completed transaction from the Stack and reverse its effect."""
        while not self.recent_stack.is_empty():
            last_tx = self.recent_stack.pop()
            if last_tx is None or last_tx.status == "Reversed":
                continue

            if last_tx.tx_type == "Deposit":
                dst = self.get_account(last_tx.destination_account or "", require_active=False)
                if dst.balance < last_tx.amount:
                    self.recent_stack.push(last_tx)
                    raise InsufficientBalanceError(
                        f"Cannot undo deposit '{last_tx.reference_id}': "
                        f"current balance ({dst.balance:,.2f}) is lower than {last_tx.amount:,.2f}."
                    )
                dst.balance = round(dst.balance - last_tx.amount, 2)
                dst.recalculate_returns()
                self.db.upsert_account(dst)

            elif last_tx.tx_type == "Withdrawal":
                src = self.get_account(last_tx.source_account or "", require_active=False)
                src.balance = round(src.balance + last_tx.amount, 2)
                if last_tx.instrument_number.startswith("CHQ#"):
                    try:
                        chq_no = int(last_tx.instrument_number.replace("CHQ#", ""))
                        if chq_no in src.used_cheques:
                            src.used_cheques.remove(chq_no)
                    except ValueError:
                        pass
                src.recalculate_returns()
                self.db.upsert_account(src)

            elif last_tx.tx_type == "Transfer":
                src = self.get_account(last_tx.source_account or "", require_active=False)
                dst = self.get_account(last_tx.destination_account or "", require_active=False)
                if dst.balance < last_tx.amount:
                    self.recent_stack.push(last_tx)
                    raise InsufficientBalanceError(
                        f"Cannot undo transfer '{last_tx.reference_id}': "
                        f"destination balance ({dst.balance:,.2f}) is lower than {last_tx.amount:,.2f}."
                    )
                dst.balance = round(dst.balance - last_tx.amount, 2)
                src.balance = round(src.balance + last_tx.amount, 2)
                src.recalculate_returns()
                dst.recalculate_returns()
                self.db.upsert_account(src)
                self.db.upsert_account(dst)

            last_tx.status = "Reversed"
            last_tx.description = f"{last_tx.description} [Reversed]".strip()
            self.db.upsert_transaction(last_tx)
            return last_tx

        raise TransactionUndoError("No completed transactions available on the stack to undo.")

    def view_recent_stack(self, count: int = 10) -> List[Transaction]:
        return self.recent_stack.view_recent(count)

    def get_account_history(self, account_number: str) -> List[Transaction]:
        account = self.get_account(account_number, require_active=False)
        linked_list = self.account_histories.get(account.account_number)
        return linked_list.to_list() if linked_list else []

    def run_fraud_scan(self) -> List[Transaction]:
        flagged = self.fraud_detector.scan_all_transactions(self.transactions)
        for tx in flagged:
            self.db.upsert_transaction(tx)
        return flagged

    # ------------------------------------------------------------------
    # Sample Data Seeding (Works for both Local and Supabase)
    # ------------------------------------------------------------------
    def seed_sample_data(self) -> None:
        """Populate 6 customers, 8 accounts (Savings/Current/FD/MF), and 85+ transactions."""
        random.seed(42)

        if self.db_mode == "local" and isinstance(self.db, LocalFileBankingDatabase):
            for f in (self.db.customers_file, self.db.accounts_file, self.db.transactions_file):
                if f.exists():
                    f.unlink()

        self.customers.clear()
        self.account_directory = AccountDirectory()
        self.account_map = self.account_directory
        self.account_histories.clear()
        self.transactions.clear()
        self.reference_ids.clear()
        self.recent_stack = TransactionStack()

        sample_customers = [
            Customer("CIF-1001A1", "Aarav Sharma", "9876543210", "aarav.sharma@example.com", "14 MG Road, Bengaluru", "1992-04-15", "0402"),
            Customer("CIF-1002B2", "Priya Nair", "9823456781", "priya.nair@example.com", "22 Marine Drive, Kochi", "1995-09-10", "0118"),
            Customer("CIF-1003C3", "Rohan Verma", "9811223344", "rohan.verma@example.com", "78 Park Street, Kolkata", "1988-11-23", "0205"),
            Customer("CIF-1004D4", "Sneha Kulkarni", "9765432109", "sneha.k@example.com", "5 FC Road, Pune", "1997-01-30", "0310"),
            Customer("CIF-1005E5", "Vikram Malhotra", "9900112233", "vikram.m@example.com", "31 Connaught Place, Delhi", "1985-07-04", "0512"),
            Customer("CIF-1006F6", "Ananya Iyer", "9845098450", "ananya.iyer@example.com", "9 Adyar Main Rd, Chennai", "1994-12-12", "0310"),
        ]
        for c in sample_customers:
            self.customers[c.customer_id] = c
            self.db.upsert_customer(c)

        sample_accounts = [
            Account("04021000000001", "CIF-1001A1", "Savings", 42500.00, "2024-01-10", "Active", "Aarav Sharma", "0402"),
            Account("04022000000002", "CIF-1001A1", "Current", 88000.00, "2024-02-01", "Active", "Aarav Sharma", "0402"),
            Account("01181000000003", "CIF-1002B2", "Savings", 54000.00, "2024-03-12", "Active", "Priya Nair", "0118"),
            Account("02052000000004", "CIF-1003C3", "Current", 120000.00, "2024-04-18", "Active", "Rohan Verma", "0205"),
            Account("03101000000005", "CIF-1004D4", "Savings", 31500.00, "2024-06-05", "Active", "Sneha Kulkarni", "0310"),
            Account("05122000000006", "CIF-1005E5", "Current", 95000.00, "2025-01-15", "Active", "Vikram Malhotra", "0512"),
            Account("03103000000007", "CIF-1006F6", "FD", 75000.00, "2025-02-20", "Active", "Ananya Iyer", "0310", tenure_months=24),
            Account("02054000000008", "CIF-1003C3", "MutualFund", 50000.00, "2025-05-09", "Active", "Rohan Verma", "0205", tenure_months=12, scheme_name="Nifty 50 Index Growth"),
        ]
        for a in sample_accounts:
            self.account_directory.add(a)
            self.account_histories[a.account_number] = TransactionLinkedList()
            self.db.upsert_account(a)

        transactional_nums = [a.account_number for a in sample_accounts[:6]]
        generated_txs: List[Transaction] = []
        base_dates = [
            datetime(2024, 3, 15, 10, 0, 0),
            datetime(2024, 7, 20, 14, 30, 0),
            datetime(2024, 11, 5, 11, 15, 0),
            datetime(2025, 2, 14, 9, 45, 0),
            datetime(2025, 6, 18, 16, 20, 0),
            datetime(2025, 10, 22, 13, 10, 0),
            datetime(2026, 3, 10, 10, 30, 0),
            datetime(2026, 7, 15, 15, 0, 0),
            datetime(2026, 10, 28, 12, 0, 0),
            datetime(2026, 11, 18, 11, 0, 0),
            datetime(2026, 12, 1, 9, 30, 0),
            datetime(2026, 12, 3, 14, 15, 0),
            datetime(2026, 12, 5, 10, 45, 0),
        ]

        tx_counter = 1
        for i in range(75):
            base_dt = base_dates[i % len(base_dates)] + timedelta(
                days=random.randint(0, 4),
                hours=random.randint(0, 5),
                minutes=random.randint(0, 55),
            )
            tx_type = random.choices(["Deposit", "Withdrawal", "Transfer"], weights=[0.38, 0.30, 0.32])[0]
            amount = round(random.uniform(500, 9500), 2)
            src = None
            dst = None
            channel = "Branch Cash"
            if tx_type == "Deposit":
                dst = random.choice(transactional_nums)
                desc = random.choice(["Salary credit", "Cash deposit", "Client payment", "Refund credit"])
            elif tx_type == "Withdrawal":
                src = random.choice(transactional_nums)
                channel = random.choice(["ATM Card", "Branch Slip"])
                desc = random.choice(["ATM withdrawal", "Utility bill", "Branch cash withdrawal", "POS purchase"])
            else:
                src, dst = random.sample(transactional_nums, 2)
                channel = "IMPS / NEFT"
                desc = random.choice(["Rent transfer", "Family support", "Vendor settlement", "Invoice payment"])

            ref = f"UTR{base_dt.strftime('%Y%m%d')}{tx_counter:04d}"
            tx_counter += 1
            generated_txs.append(
                Transaction(
                    reference_id=ref,
                    timestamp=base_dt.isoformat(timespec="seconds"),
                    tx_type=tx_type,
                    channel=channel,
                    amount=amount,
                    source_account=src,
                    destination_account=dst,
                    status="Success",
                    description=desc,
                )
            )

        anomaly_specs = [
            Transaction("UTR202612049001", "2026-12-04T11:10:00", "Transfer", 78500.00, "02052000000004", "05122000000006", "Success", "High-value wire transfer", channel="RTGS"),
            Transaction("UTR202612059002", "2026-12-05T14:01:00", "Withdrawal", 2200.00, "04022000000002", None, "Success", "Quick ATM withdrawal 1", channel="ATM Card"),
            Transaction("UTR202612059003", "2026-12-05T14:03:00", "Withdrawal", 2400.00, "04022000000002", None, "Success", "Quick ATM withdrawal 2", channel="ATM Card"),
            Transaction("UTR202612059004", "2026-12-05T14:05:00", "Withdrawal", 2100.00, "04022000000002", None, "Success", "Quick ATM withdrawal 3", channel="ATM Card"),
            Transaction("UTR202612059005", "2026-12-05T14:07:00", "Withdrawal", 2500.00, "04022000000002", None, "Success", "Quick ATM withdrawal 4", channel="ATM Card"),
            Transaction("UTR202612059006", "2026-12-05T16:00:00", "Transfer", 12500.00, "05122000000006", "03101000000005", "Success", "Structured transfer 1", channel="IMPS / NEFT"),
            Transaction("UTR202612059007", "2026-12-05T16:25:00", "Transfer", 12500.00, "05122000000006", "03101000000005", "Success", "Structured transfer 2", channel="IMPS / NEFT"),
            Transaction("UTR202612059008", "2026-12-05T16:50:00", "Transfer", 12500.00, "05122000000006", "03101000000005", "Success", "Structured transfer 3", channel="IMPS / NEFT"),
            Transaction("UTR202612069009", "2026-12-06T09:00:00", "Deposit", 40000.00, None, "01181000000003", "Success", "Large cash deposit", channel="Branch Cash"),
            Transaction("UTR202612069010", "2026-12-06T09:15:00", "Withdrawal", 35000.00, "01181000000003", None, "Success", "Immediate cash withdrawal", channel="Branch Slip"),
        ]
        generated_txs.extend(anomaly_specs)

        generated_txs.sort(key=lambda t: t.timestamp)
        self.fraud_detector.scan_all_transactions(generated_txs)

        for tx in generated_txs:
            self._index_loaded_transaction(tx)
            self.db.upsert_transaction(tx)
