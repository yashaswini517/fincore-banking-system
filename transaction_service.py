"""Core banking service enforcing:
1) Customer creation with Savings or Current account selection (starts at ₹0.00 balance until deposit)
2) Funding Savings or Current account before booking FD or Mutual Fund
3) Funding FD or Mutual Fund by transferring money from the customer's funded Savings or Current account
4) ATM card & Cheque book withdrawals, verified Name + Account deletion, and Supabase storage
"""

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set
from data_structures import (
    AccountLookupMap,
    PendingTransactionQueue,
    RecentTransactionStack,
    TransactionLinkedList,
)
from database import SupabaseBankingDatabase
from exceptions import (
    InsufficientBalanceError,
    InvalidAccountError,
    InvalidCustomerError,
)
from fraud_detection import FraudDetector
from models import (
    Account,
    Customer,
    Transaction,
    generate_branch_account_number,
    generate_customer_id,
    generate_reference_id,
)
from validators import (
    validate_account_number_format,
    validate_account_type,
    validate_active_account,
    validate_address,
    validate_amount,
    validate_atm_withdrawal,
    validate_branch_code,
    validate_cheque_withdrawal,
    validate_dob,
    validate_email,
    validate_name,
    validate_phone,
    validate_reference_id,
)


FD_RATE_BY_TENURE: Dict[int, float] = {
    6: 6.50,
    12: 7.10,
    24: 7.25,
    36: 7.40,
    60: 7.50,
}


class BankingService:
    """Coordinates customers, primary Savings/Current accounts, FD/MF funding via transfer, and Supabase."""

    def __init__(
        self,
        data_dir: str = "data",
        fraud_detector: Optional[FraudDetector] = None,
        db: Optional[SupabaseBankingDatabase] = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db = db or SupabaseBankingDatabase()

        self.customers: Dict[str, Customer] = {}
        self.account_map = AccountLookupMap()
        self.account_histories: Dict[str, TransactionLinkedList] = {}
        self.pending_queue = PendingTransactionQueue()
        self.recent_stack = RecentTransactionStack()
        self.transactions: List[Transaction] = []
        self._reference_ids: Set[str] = set()
        self.fraud_detector = fraud_detector or FraudDetector()

        self.load_data()

    def load_data(self) -> None:
        self.customers.clear()
        self.account_map = AccountLookupMap()
        self.account_histories.clear()
        self.recent_stack = RecentTransactionStack()
        self.transactions.clear()
        self._reference_ids.clear()

        for cust in self.db.fetch_all_customers():
            self.customers[cust.customer_id] = cust

        for acc in self.db.fetch_all_accounts():
            if not acc.customer_name or acc.customer_name == "Unknown":
                holder = self.customers.get(acc.customer_id)
                if holder:
                    acc.customer_name = holder.name
            self.account_map.add_or_update(acc)
            self.account_histories[acc.account_number] = TransactionLinkedList()

        for tx in self.db.fetch_all_transactions():
            self.transactions.append(tx)
            self._reference_ids.add(tx.reference_id)
            self.recent_stack.push(tx)
            for acc_num in (tx.source_account, tx.destination_account):
                if acc_num:
                    self.account_histories.setdefault(acc_num, TransactionLinkedList()).append(tx)

    # --- Step 1: Customer Registration + Primary Savings or Current Account (₹0.00 initial) ---

    def create_customer_with_account(
        self,
        name: str,
        phone: str,
        email: str,
        address: str,
        dob: str,
        primary_account_type: str = "Savings",
        branch_code: str = "0402",
    ) -> Dict:
        """Create a customer profile and open their primary Savings or Current account (₹0.00 until funded)."""
        valid_name = validate_name(name)
        valid_phone = validate_phone(phone)
        valid_email = validate_email(email)
        valid_address = validate_address(address)
        valid_dob = validate_dob(dob)
        valid_branch = validate_branch_code(branch_code)
        valid_type = validate_account_type(primary_account_type)
        if valid_type not in ("Savings", "Current"):
            raise InvalidAccountError("Primary account at customer onboarding must be 'Savings' or 'Current'.")

        cust_id = generate_customer_id()
        while cust_id in self.customers:
            cust_id = generate_customer_id()

        customer = Customer(
            customer_id=cust_id,
            name=valid_name,
            phone=valid_phone,
            email=valid_email,
            address=valid_address,
            dob=valid_dob,
            branch_code=valid_branch,
        )

        acc_num = generate_branch_account_number(valid_branch, valid_type)
        while self.account_map.exists(acc_num):
            acc_num = generate_branch_account_number(valid_branch, valid_type)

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
        self.account_map.add_or_update(account)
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
        primary_account_type: str = "Savings",
    ) -> Customer:
        return self.create_customer_with_account(
            name=name,
            phone=phone,
            email=email,
            address=address,
            dob=dob,
            primary_account_type=primary_account_type,
            branch_code=branch_code,
        )["customer"]

    def get_customer(self, customer_id: str) -> Customer:
        cid = customer_id.strip().upper()
        if cid not in self.customers:
            raise InvalidCustomerError(f"Customer '{cid}' not found.")
        return self.customers[cid]

    def list_customers(self) -> List[Customer]:
        return list(self.customers.values())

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
            customer.dob = validate_dob(dob)

        self.db.upsert_customer(customer)
        return customer

    def delete_customer(self, customer_id: str) -> None:
        customer = self.get_customer(customer_id)
        accounts = self.account_map.by_customer(customer.customer_id)
        for acc in accounts:
            if acc.status == "Active" and acc.balance > 0:
                raise InvalidCustomerError(
                    f"Cannot delete customer {customer.customer_id}: active account {acc.account_number} "
                    f"has balance ₹{acc.balance:,.2f}."
                )
        for acc in accounts:
            self.account_map.remove(acc.account_number)
            self.account_histories.pop(acc.account_number, None)
        self.db.delete_customer(customer.customer_id)
        del self.customers[customer.customer_id]

    def close_account_verified(self, customer_name: str, account_number: str) -> Account:
        account = self.get_account(account_number)
        provided_name = " ".join(customer_name.strip().split()).lower()
        if not provided_name or provided_name != account.customer_name.strip().lower():
            raise InvalidCustomerError(
                f"Verification failed: Account {account.account_number} does not belong to '{customer_name}'."
            )
        if account.balance > 0:
            raise InsufficientBalanceError(
                f"Cannot close account {account.account_number} with remaining balance ₹{account.balance:,.2f}. "
                "Withdraw or transfer the balance to ₹0.00 first."
            )
        self.db.delete_account(account.account_number)
        self.account_map.remove(account.account_number)
        self.account_histories.pop(account.account_number, None)
        return account

    def delete_customer_verified(self, customer_name: str, account_number: str) -> Customer:
        account = self.get_account(account_number)
        provided_name = " ".join(customer_name.strip().split()).lower()
        if not provided_name or provided_name != account.customer_name.strip().lower():
            raise InvalidCustomerError(
                f"Verification failed: Account {account.account_number} belongs to '{account.customer_name}', "
                f"not '{customer_name}'."
            )
        customer = self.get_customer(account.customer_id)
        accounts = self.account_map.by_customer(customer.customer_id)
        for acc in accounts:
            if acc.status == "Active" and acc.balance > 0:
                raise InvalidCustomerError(
                    f"Cannot delete customer '{customer.name}': account {acc.account_number} ({acc.account_type}) "
                    f"still holds ₹{acc.balance:,.2f}. Withdraw or close accounts first."
                )
        for acc in accounts:
            self.account_map.remove(acc.account_number)
            self.account_histories.pop(acc.account_number, None)
        self.db.delete_customer(customer.customer_id)
        del self.customers[customer.customer_id]
        return customer

    # --- Step 2 & 3: FD / Mutual Fund Creation Funded by Transfer from Savings/Current ---

    def _find_funded_funding_account(
        self,
        customer_id: str,
        required_amount: float,
        funding_account_number: Optional[str] = None,
    ) -> Account:
        """Verify customer has a Savings or Current account with enough available funds above min_balance."""
        cust_accounts = [
            a for a in self.account_map.by_customer(customer_id)
            if a.account_type in ("Savings", "Current") and a.status == "Active"
        ]
        if not cust_accounts:
            raise InsufficientBalanceError(
                "Customer must have an active Savings or Current account before creating an FD or Mutual Fund."
            )

        if funding_account_number:
            src = self.get_account(funding_account_number)
            src = validate_active_account(src, "Funding account")
            if src.customer_id != customer_id:
                raise InvalidAccountError("Selected funding account does not belong to this customer.")
            if src.account_type not in ("Savings", "Current"):
                raise InvalidAccountError("FD or Mutual Fund can only be funded from a Savings or Current account.")
            avail = round(src.balance - src.min_balance, 2)
            if avail < required_amount:
                raise InsufficientBalanceError(
                    f"Insufficient funds in {src.account_type} A/C {src.account_number}: "
                    f"available above min balance is ₹{avail:,.2f}, required ₹{required_amount:,.2f}. "
                    "Please deposit money into Savings or Current account first."
                )
            return src

        for acc in cust_accounts:
            avail = round(acc.balance - acc.min_balance, 2)
            if avail >= required_amount:
                return acc

        total_avail = sum(max(0.0, round(a.balance - a.min_balance, 2)) for a in cust_accounts)
        raise InsufficientBalanceError(
            f"Customer's Savings/Current balance has ₹{total_avail:,.2f} available above minimum balance, "
            f"but ₹{required_amount:,.2f} is required. Deposit money into Savings or Current account first."
        )

    def create_account(
        self,
        customer_id: str,
        account_type: str,
        initial_deposit: float,
        tenure_months: int = 0,
        scheme_name: str = "",
        branch_code: Optional[str] = None,
        funding_account_number: Optional[str] = None,
    ) -> Account:
        """Create an additional Savings/Current account, OR create an FD/MutualFund funded by transfer
        from the customer's funded Savings or Current account.
        """
        customer = self.get_customer(customer_id)
        valid_type = validate_account_type(account_type)
        amount = validate_amount(initial_deposit)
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
            raise InsufficientBalanceError(
                f"Amount (₹{amount:,.2f}) must meet {valid_type} minimum balance (₹{temp_acc.min_balance:,.2f})."
            )

        funding_acc: Optional[Account] = None
        if valid_type in ("FD", "MutualFund"):
            funding_acc = self._find_funded_funding_account(
                customer_id=customer.customer_id,
                required_amount=amount,
                funding_account_number=funding_account_number,
            )

        acc_num = generate_branch_account_number(chosen_branch, valid_type)
        while self.account_map.exists(acc_num):
            acc_num = generate_branch_account_number(chosen_branch, valid_type)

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
        self.account_map.add_or_update(account)
        self.account_histories[acc_num] = TransactionLinkedList()

        if funding_acc is not None:
            # Transfer funds from Savings/Current into the newly created FD or MutualFund account
            funding_acc.balance = round(funding_acc.balance - amount, 2)
            funding_acc.recalculate_returns()
            self.db.upsert_account(funding_acc)
            self.account_map.add_or_update(funding_acc)

            label = "FD Booking Transfer" if valid_type == "FD" else "Mutual Fund Investment Transfer"
            desc = (
                f"FD booked ({account.tenure_months}m @ {account.interest_rate}% | Maturity ₹{account.maturity_amount:,.2f})"
                if valid_type == "FD"
                else f"Mutual Fund ({account.scheme_name} | Est. Gain ₹{account.interest_earned:,.2f})"
            )
            transfer_tx = Transaction(
                reference_id=self._new_unique_ref(),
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
        else:
            opening_tx = Transaction(
                reference_id=self._new_unique_ref(),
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

    def get_account(self, account_number: str) -> Account:
        cleaned = validate_account_number_format(account_number)
        account = self.account_map.get(cleaned)
        if account is None:
            raise InvalidAccountError(f"Account '{cleaned}' not found.")
        return account

    def search_accounts(self, query: str) -> List[Account]:
        q = query.strip().lower()
        if not q:
            return self.list_accounts()
        results: List[Account] = []
        for acc in self.account_map.all_accounts():
            if (
                q in acc.account_number.lower()
                or q in acc.customer_name.lower()
                or q in acc.customer_id.lower()
            ):
                results.append(acc)
        return results

    def list_accounts(self) -> List[Account]:
        return self.account_map.all_accounts()

    # --- Transactions ---

    def _new_unique_ref(self, custom_ref: Optional[str] = None) -> str:
        if custom_ref:
            ref = validate_reference_id(custom_ref, self._reference_ids)
        else:
            ref = generate_reference_id()
            while ref in self._reference_ids:
                ref = generate_reference_id()
        return ref

    def _record_transaction(self, tx: Transaction) -> None:
        self.db.insert_transaction(tx)
        self.transactions.append(tx)
        self._reference_ids.add(tx.reference_id)
        self.recent_stack.push(tx)
        for acc_num in (tx.source_account, tx.destination_account):
            if acc_num:
                self.account_histories.setdefault(acc_num, TransactionLinkedList()).append(tx)

    def deposit(
        self,
        account_number: str,
        amount_input,
        description: str = "Cash / NEFT deposit",
        channel: str = "Branch Cash",
        custom_ref: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> Transaction:
        account = validate_active_account(self.get_account(account_number), "Destination account")
        amount = validate_amount(amount_input)
        ref_id = self._new_unique_ref(custom_ref)
        ts = timestamp or datetime.now().isoformat(timespec="seconds")

        tx = Transaction(
            reference_id=ref_id,
            timestamp=ts,
            tx_type="Deposit",
            channel=channel,
            amount=amount,
            source_account=None,
            destination_account=account.account_number,
            account_holder_name=account.customer_name,
            status="Success",
            description=description,
        )
        reasons = self.fraud_detector.evaluate_transaction(tx, self.transactions)
        if reasons:
            tx.status = "Flagged"
            tx.flag_reasons = reasons

        account.balance = round(account.balance + amount, 2)
        account.recalculate_returns()
        self.db.upsert_account(account)
        self.account_map.add_or_update(account)
        self._record_transaction(tx)
        return tx

    def withdraw(
        self,
        account_number: str,
        amount_input,
        description: str = "Account withdrawal",
        channel: str = "Branch Slip",
        atm_card_number: str = "",
        atm_pin: str = "",
        cheque_number: str = "",
        custom_ref: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> Transaction:
        account = validate_active_account(self.get_account(account_number), "Source account")
        if account.account_type in ("FD", "MutualFund"):
            raise InvalidAccountError(f"Direct cash withdrawal is not allowed on {account.account_type} accounts.")

        amount = validate_amount(amount_input)
        norm_channel = channel.strip() or "Branch Slip"
        instrument = ""
        used_cheque: Optional[int] = None

        if norm_channel.lower() in ("atm", "atm card"):
            norm_channel = "ATM Card"
            instrument = validate_atm_withdrawal(account, atm_card_number, atm_pin)
            if amount > 40000:
                raise InvalidAmountError("ATM single-withdrawal limit is ₹40,000.00.")
        elif norm_channel.lower() in ("cheque", "cheque book"):
            norm_channel = "Cheque"
            used_cheque = validate_cheque_withdrawal(account, cheque_number)
            instrument = f"CHQ#{used_cheque}"
        else:
            norm_channel = "Branch Slip"
            instrument = "SLIP"

        resulting_balance = round(account.balance - amount, 2)
        if resulting_balance < account.min_balance:
            raise InsufficientBalanceError(
                f"Withdrawal of ₹{amount:,.2f} would bring balance to ₹{resulting_balance:,.2f}, "
                f"below {account.account_type} minimum balance of ₹{account.min_balance:,.2f}."
            )

        ref_id = self._new_unique_ref(custom_ref)
        ts = timestamp or datetime.now().isoformat(timespec="seconds")

        tx = Transaction(
            reference_id=ref_id,
            timestamp=ts,
            tx_type="Withdrawal",
            channel=norm_channel,
            instrument_number=instrument,
            amount=amount,
            source_account=account.account_number,
            destination_account=None,
            account_holder_name=account.customer_name,
            status="Success",
            description=description,
        )
        reasons = self.fraud_detector.evaluate_transaction(tx, self.transactions)
        if reasons:
            tx.status = "Flagged"
            tx.flag_reasons = reasons

        account.balance = resulting_balance
        if used_cheque is not None:
            account.used_cheques.append(used_cheque)
        account.recalculate_returns()
        self.db.upsert_account(account)
        self.account_map.add_or_update(account)
        self._record_transaction(tx)
        return tx

    def transfer(
        self,
        source_account_number: str,
        destination_account_number: str,
        amount_input,
        description: str = "Fund transfer",
        channel: str = "IMPS / NEFT",
        custom_ref: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> Transaction:
        source = validate_active_account(self.get_account(source_account_number), "Source account")
        dest = validate_active_account(self.get_account(destination_account_number), "Destination account")
        if source.account_number == dest.account_number:
            raise InvalidAccountError("Source and destination accounts must be different.")
        if source.account_type in ("FD", "MutualFund"):
            raise InvalidAccountError(f"Direct outward transfer is not allowed from a {source.account_type} account.")

        amount = validate_amount(amount_input)
        resulting_source_bal = round(source.balance - amount, 2)
        if resulting_source_bal < source.min_balance:
            raise InsufficientBalanceError(
                f"Transfer of ₹{amount:,.2f} would leave ₹{resulting_source_bal:,.2f}, "
                f"below {source.account_type} minimum balance of ₹{source.min_balance:,.2f}."
            )

        ref_id = self._new_unique_ref(custom_ref)
        ts = timestamp or datetime.now().isoformat(timespec="seconds")

        tx = Transaction(
            reference_id=ref_id,
            timestamp=ts,
            tx_type="Transfer",
            channel=channel,
            amount=amount,
            source_account=source.account_number,
            destination_account=dest.account_number,
            account_holder_name=f"{source.customer_name} -> {dest.customer_name}",
            status="Success",
            description=description,
        )
        reasons = self.fraud_detector.evaluate_transaction(tx, self.transactions)
        if reasons:
            tx.status = "Flagged"
            tx.flag_reasons = reasons

        source.balance = resulting_source_bal
        dest.balance = round(dest.balance + amount, 2)
        source.recalculate_returns()
        dest.recalculate_returns()
        self.db.upsert_account(source)
        self.db.upsert_account(dest)
        self.account_map.add_or_update(source)
        self.account_map.add_or_update(dest)
        self._record_transaction(tx)
        return tx

    def balance_enquiry(self, account_number: str) -> Account:
        return self.get_account(account_number)

    def enqueue_pending_transaction(self, request: Dict) -> int:
        self.pending_queue.enqueue(request)
        return len(self.pending_queue)

    def process_next_pending_transaction(self) -> Optional[Transaction]:
        req = self.pending_queue.dequeue()
        if req is None:
            return None
        tx_type = req.get("tx_type", "").capitalize()
        if tx_type == "Deposit":
            return self.deposit(req["destination_account"], req["amount"], req.get("description", "Queued deposit"))
        if tx_type == "Withdrawal":
            return self.withdraw(
                req["source_account"],
                req["amount"],
                req.get("description", "Queued withdrawal"),
                channel=req.get("channel", "Branch Slip"),
                atm_card_number=req.get("atm_card_number", ""),
                atm_pin=req.get("atm_pin", ""),
                cheque_number=req.get("cheque_number", ""),
            )
        if tx_type == "Transfer":
            return self.transfer(
                req["source_account"],
                req["destination_account"],
                req["amount"],
                req.get("description", "Queued transfer"),
            )
        raise InvalidAccountError(f"Unsupported queued transaction type: {tx_type}")

    def undo_last_transaction(self) -> Optional[Transaction]:
        last_tx = self.recent_stack.pop()
        if last_tx is None:
            return None

        if last_tx.tx_type == "Deposit" and last_tx.destination_account:
            dest = self.account_map.get(last_tx.destination_account)
            if dest:
                dest.balance = round(dest.balance - last_tx.amount, 2)
                dest.recalculate_returns()
                self.db.upsert_account(dest)
                self.account_map.add_or_update(dest)
        elif last_tx.tx_type == "Withdrawal" and last_tx.source_account:
            src = self.account_map.get(last_tx.source_account)
            if src:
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
                self.account_map.add_or_update(src)
        elif last_tx.tx_type == "Transfer" and last_tx.source_account and last_tx.destination_account:
            src = self.account_map.get(last_tx.source_account)
            dest = self.account_map.get(last_tx.destination_account)
            if src:
                src.balance = round(src.balance + last_tx.amount, 2)
                src.recalculate_returns()
                self.db.upsert_account(src)
                self.account_map.add_or_update(src)
            if dest:
                dest.balance = round(dest.balance - last_tx.amount, 2)
                dest.recalculate_returns()
                self.db.upsert_account(dest)
                self.account_map.add_or_update(dest)

        self.db.delete_transaction(last_tx.reference_id)
        self.transactions = [t for t in self.transactions if t.reference_id != last_tx.reference_id]
        self._reference_ids.discard(last_tx.reference_id)
        for acc_num in (last_tx.source_account, last_tx.destination_account):
            if acc_num and acc_num in self.account_histories:
                self.account_histories[acc_num].remove_by_reference(last_tx.reference_id)

        return last_tx

    def get_account_history(self, account_number: str) -> List[Transaction]:
        cleaned = validate_account_number_format(account_number)
        if not self.account_map.exists(cleaned):
            raise InvalidAccountError(f"Account '{cleaned}' does not exist.")
        linked_list = self.account_histories.get(cleaned)
        return linked_list.to_list() if linked_list else []
