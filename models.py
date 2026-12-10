"""Unified core banking models: Customer, Branch-Prefixed Account (Savings/Current/FD/MF), and Transaction."""

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


BRANCH_DIRECTORY: Dict[str, Dict[str, str]] = {
    "0402": {"name": "Bengaluru MG Road Main", "ifsc": "FINC0000402", "city": "Bengaluru"},
    "0118": {"name": "Kolar Town Branch", "ifsc": "FINC0000118", "city": "Kolar"},
    "0205": {"name": "Indiranagar 100ft Road", "ifsc": "FINC0000205", "city": "Bengaluru"},
    "0310": {"name": "Chennai Anna Salai", "ifsc": "FINC0000310", "city": "Chennai"},
    "0512": {"name": "Mumbai Fort Corporate", "ifsc": "FINC0000512", "city": "Mumbai"},
}

PRODUCT_TYPE_CODES: Dict[str, str] = {
    "Savings": "10",
    "Current": "20",
    "FD": "30",
    "MutualFund": "40",
}

FD_RATE_BY_TENURE: Dict[int, float] = {
    6: 6.50,
    12: 7.10,
    24: 7.25,
    36: 7.40,
    60: 7.50,
}


def generate_customer_id() -> str:
    """Generate a unique CIF / Customer ID such as CIF-8F3A12."""
    # Build a 6-character uppercase hex suffix from a random UUID
    return f"CIF-{uuid.uuid4().hex[:6].upper()}"


def generate_branch_account_number(branch_code: str, account_type: str) -> str:
    """Generate a 14-digit branch-prefixed bank account number: [4-branch][2-product][8-serial]."""
    # Fall back to default branch "0402" and Savings product code "10" if unrecognized
    resolved_branch = branch_code if branch_code in BRANCH_DIRECTORY else "0402"
    product_code = PRODUCT_TYPE_CODES.get(account_type, "10")
    serial_num = int(uuid.uuid4().hex[:8], 16) % 100_000_000
    return f"{resolved_branch}{product_code}{serial_num:08d}"


def generate_atm_card_details() -> Tuple[str, str]:
    """Generate a 16-digit debit card number (starting 4591) and 4-digit PIN."""
    # Generate three 4-digit groups in range 1000..9999 after the 4591 BIN prefix
    seg1 = (int(uuid.uuid4().hex[:6], 16) % 9000) + 1000
    seg2 = (int(uuid.uuid4().hex[6:12], 16) % 9000) + 1000
    seg3 = (int(uuid.uuid4().hex[12:18], 16) % 9000) + 1000
    card_number = f"4591{seg1:04d}{seg2:04d}{seg3:04d}"
    card_pin = f"{(int(uuid.uuid4().hex[:4], 16) % 9000) + 1000:04d}"
    return card_number, card_pin


def generate_cheque_book(branch_code: str) -> Tuple[str, int, int]:
    """Generate a 25-leaf cheque book range for Savings/Current accounts."""
    # Compute starting leaf number and inclusive 25-leaf range (start_no through start_no + 24)
    first_leaf = ((int(uuid.uuid4().hex[:6], 16) % 800) + 100) * 1000 + 1
    last_leaf = first_leaf + 24
    return f"CHQ-{branch_code}", first_leaf, last_leaf


def generate_reference_id() -> str:
    """Generate a unique UTR / Transaction Reference ID such as UTR20261206A91C4E."""
    # Combine current YYYYMMDD date stamp with a 6-character uppercase hex token
    date_stamp = datetime.now().strftime("%Y%m%d")
    unique_token = uuid.uuid4().hex[:6].upper()
    return f"UTR{date_stamp}{unique_token}"


def calculate_returns(
    account_type: str,
    principal: float,
    interest_rate: float,
    tenure_months: int = 12,
    date_opened: Optional[str] = None,
) -> Tuple[float, float, str]:
    """Calculate projected interest/gain, maturity value, and maturity date."""
    # Parse base opening date or fall back to current date
    principal_amt = float(principal)
    annual_rate = float(interest_rate) / 100.0
    try:
        anchor_dt = datetime.strptime(date_opened[:10], "%Y-%m-%d") if date_opened else datetime.now()
    except ValueError:
        anchor_dt = datetime.now()

    if account_type == "FD":
        # Quarterly compounding over the configured FD tenure in months
        active_months = tenure_months if tenure_months > 0 else 12
        tenure_years = active_months / 12.0
        maturity_val = principal_amt * ((1.0 + annual_rate / 4.0) ** (4.0 * tenure_years))
        earned_interest = maturity_val - principal_amt
        maturity_dt = (anchor_dt + timedelta(days=int(round(30.4375 * active_months)))).strftime("%Y-%m-%d")
        return round(earned_interest, 2), round(maturity_val, 2), maturity_dt

    if account_type == "Savings":
        # Estimate 1-year quarterly compounded interest for Savings accounts
        maturity_val = principal_amt * ((1.0 + annual_rate / 4.0) ** 4.0)
        earned_interest = maturity_val - principal_amt
        maturity_dt = (anchor_dt + timedelta(days=365)).strftime("%Y-%m-%d")
        return round(earned_interest, 2), round(maturity_val, 2), maturity_dt

    if account_type == "MutualFund":
        # Project annual growth over tenure_months for Mutual Fund holdings
        active_months = tenure_months if tenure_months > 0 else 12
        tenure_years = active_months / 12.0
        maturity_val = principal_amt * ((1.0 + annual_rate) ** tenure_years)
        projected_gain = maturity_val - principal_amt
        maturity_dt = (anchor_dt + timedelta(days=int(round(30.4375 * active_months)))).strftime("%Y-%m-%d")
        return round(projected_gain, 2), round(maturity_val, 2), maturity_dt

    return 0.0, round(principal_amt, 2), "-"


@dataclass
class Customer:
    """Represents a bank customer KYC profile."""

    customer_id: str
    name: str
    phone: str
    email: str
    address: str
    dob: str  # Format: YYYY-MM-DD
    branch_code: str = "0402"
    kyc_status: str = "Verified"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> Dict[str, Any]:
        # Serialize Customer dataclass fields into a dictionary
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Customer":
        # Hydrate a Customer instance from dictionary or database row data
        return cls(
            customer_id=str(data["customer_id"]),
            name=str(data["name"]),
            phone=str(data["phone"]),
            email=str(data["email"]),
            address=str(data["address"]),
            dob=str(data["dob"]),
            branch_code=str(data.get("branch_code", "0402") or "0402"),
            kyc_status=str(data.get("kyc_status", "Verified") or "Verified"),
            created_at=str(data.get("created_at") or datetime.now().isoformat(timespec="seconds")),
        )


@dataclass
class Account:
    """Represents a Savings, Current, FD, or MutualFund account with ATM & Cheque instruments."""

    account_number: str
    customer_id: str
    account_type: str  # "Savings", "Current", "FD", "MutualFund"
    balance: float
    date_opened: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d"))
    status: str = "Active"
    customer_name: str = "Unknown"
    branch_code: str = "0402"
    ifsc_code: str = "FINC0000402"
    min_balance: float = 0.0
    interest_rate: float = 0.0
    tenure_months: int = 0
    maturity_amount: float = 0.0
    interest_earned: float = 0.0
    maturity_date: str = ""
    scheme_name: str = ""
    atm_card_number: str = ""
    atm_pin: str = ""
    cheque_book_prefix: str = ""
    cheque_start_no: int = 0
    cheque_end_no: int = 0
    used_cheques: List[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        # Normalize account type aliases and assign default product parameters
        normalized_type = self.account_type.strip().lower()
        if normalized_type in ("savings", "savings a/c"):
            self.account_type = "Savings"
            if self.min_balance == 0.0:
                self.min_balance = 1000.0
            if self.interest_rate == 0.0:
                self.interest_rate = 3.5
        elif normalized_type in ("current", "current a/c"):
            self.account_type = "Current"
            self.min_balance = 0.0
            self.interest_rate = 0.0
        elif normalized_type in ("fd", "fixed deposit"):
            self.account_type = "FD"
            if self.min_balance == 0.0:
                self.min_balance = 5000.0
            if self.interest_rate == 0.0:
                self.interest_rate = 7.1
            if self.tenure_months == 0:
                self.tenure_months = 12
        elif normalized_type in ("mutualfund", "mutual fund", "mutual_fund", "mf"):
            self.account_type = "MutualFund"
            if self.min_balance == 0.0:
                self.min_balance = 500.0
            if self.interest_rate == 0.0:
                self.interest_rate = 12.4
            if not self.scheme_name:
                self.scheme_name = "Bluechip Equity Growth Fund"
        else:
            self.account_type = self.account_type.capitalize()

        # Resolve branch IFSC code, round balance, and compute interest/maturity values
        if self.branch_code not in BRANCH_DIRECTORY:
            self.branch_code = "0402"
        self.ifsc_code = BRANCH_DIRECTORY[self.branch_code]["ifsc"]
        self.balance = round(float(self.balance), 2)

        self.recalculate_returns()

        # Issue ATM card/PIN and cheque book range for Savings and Current accounts
        if self.account_type in ("Savings", "Current"):
            if not self.atm_card_number:
                issued_card, issued_pin = generate_atm_card_details()
                self.atm_card_number = issued_card
                self.atm_pin = issued_pin
            if self.cheque_start_no == 0:
                chq_prefix, start_leaf, end_leaf = generate_cheque_book(self.branch_code)
                self.cheque_book_prefix = chq_prefix
                self.cheque_start_no = start_leaf
                self.cheque_end_no = end_leaf

    def recalculate_returns(self) -> None:
        """Refresh projected interest and maturity value whenever balance changes."""
        # Recompute interest_earned, maturity_amount, and maturity_date from current balance
        calc_interest, calc_maturity, calc_mat_date = calculate_returns(
            self.account_type,
            self.balance,
            self.interest_rate,
            self.tenure_months,
            self.date_opened,
        )
        self.interest_earned = calc_interest
        self.maturity_amount = calc_maturity
        self.maturity_date = calc_mat_date

    def to_dict(self) -> Dict[str, Any]:
        # Serialize Account dataclass fields into a dictionary
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Account":
        # Parse used_cheques whether stored as a JSON string or list of integers
        raw_used = data.get("used_cheques", [])
        if isinstance(raw_used, str):
            try:
                raw_used = json.loads(raw_used)
            except Exception:
                raw_used = []
        return cls(
            account_number=str(data["account_number"]),
            customer_id=str(data["customer_id"]),
            customer_name=str(data.get("customer_name") or "Unknown"),
            account_type=str(data.get("account_type", "Savings")),
            balance=float(data.get("balance", 0.0)),
            branch_code=str(data.get("branch_code") or "0402"),
            ifsc_code=str(data.get("ifsc_code") or "FINC0000402"),
            date_opened=str(data.get("date_opened") or datetime.now().strftime("%Y-%m-%d")),
            status=str(data.get("status") or "Active"),
            min_balance=float(data.get("min_balance", 0.0)),
            interest_rate=float(data.get("interest_rate", 0.0)),
            tenure_months=int(data.get("tenure_months", 0)),
            maturity_amount=float(data.get("maturity_amount", 0.0)),
            interest_earned=float(data.get("interest_earned", 0.0)),
            maturity_date=str(data.get("maturity_date", "")),
            scheme_name=str(data.get("scheme_name", "")),
            atm_card_number=str(data.get("atm_card_number", "")),
            atm_pin=str(data.get("atm_pin", "")),
            cheque_book_prefix=str(data.get("cheque_book_prefix", "")),
            cheque_start_no=int(data.get("cheque_start_no", 0)),
            cheque_end_no=int(data.get("cheque_end_no", 0)),
            used_cheques=[int(leaf) for leaf in (raw_used or [])],
        )


@dataclass
class Transaction:
    """Represents a financial transaction with channel (Branch Cash / ATM Card / Cheque / NEFT-IMPS)."""

    reference_id: str
    timestamp: str
    tx_type: str  # "Deposit", "Withdrawal", "Transfer"
    amount: float
    source_account: Optional[str] = None
    destination_account: Optional[str] = None
    status: str = "Success"
    description: str = ""
    flag_reasons: List[str] = field(default_factory=list)
    channel: str = "Branch Cash"
    instrument_number: str = ""
    account_holder_name: str = ""

    def __post_init__(self) -> None:
        # Round transaction amount to 2 decimal places and normalize tx_type casing
        self.amount = round(float(self.amount), 2)
        self.tx_type = self.tx_type.strip().capitalize()

    def to_dict(self) -> Dict[str, Any]:
        """Return dictionary suitable for Supabase JSONB and API serialization."""
        return {
            "reference_id": self.reference_id,
            "timestamp": self.timestamp,
            "tx_type": self.tx_type,
            "channel": self.channel,
            "instrument_number": self.instrument_number,
            "amount": self.amount,
            "source_account": self.source_account,
            "destination_account": self.destination_account,
            "account_holder_name": self.account_holder_name,
            "status": self.status,
            "description": self.description,
            "flag_reasons": list(self.flag_reasons),
        }

    def to_csv_dict(self) -> Dict[str, Any]:
        """Return flat string-friendly dictionary for CSV export."""
        # Flatten None accounts and join flag reasons with semicolons for CSV rows
        csv_row = self.to_dict()
        csv_row["source_account"] = self.source_account or ""
        csv_row["destination_account"] = self.destination_account or ""
        csv_row["flag_reasons"] = "; ".join(self.flag_reasons) if self.flag_reasons else ""
        return csv_row

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Transaction":
        # Parse flag_reasons from JSON list, Python list, or semicolon-delimited string
        raw_reasons = data.get("flag_reasons", [])
        if isinstance(raw_reasons, str):
            try:
                parsed_reasons = json.loads(raw_reasons)
                reason_list = (
                    [str(item).strip() for item in parsed_reasons if str(item).strip()]
                    if isinstance(parsed_reasons, list)
                    else []
                )
            except json.JSONDecodeError:
                reason_list = [part.strip() for part in raw_reasons.split(";") if part.strip()]
        elif isinstance(raw_reasons, list):
            reason_list = [str(item).strip() for item in raw_reasons if str(item).strip()]
        else:
            reason_list = []

        src_acc = data.get("source_account") or None
        dst_acc = data.get("destination_account") or None
        return cls(
            reference_id=str(data["reference_id"]),
            timestamp=str(data["timestamp"]),
            tx_type=str(data["tx_type"]),
            amount=float(data["amount"]),
            source_account=str(src_acc) if src_acc else None,
            destination_account=str(dst_acc) if dst_acc else None,
            status=str(data.get("status") or "Success"),
            description=str(data.get("description") or ""),
            flag_reasons=reason_list,
            channel=str(data.get("channel") or "Branch Cash"),
            instrument_number=str(data.get("instrument_number") or ""),
            account_holder_name=str(data.get("account_holder_name") or ""),
        )
