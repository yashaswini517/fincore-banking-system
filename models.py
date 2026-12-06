"""Realistic Core Banking Models: Customer, Branch-Prefixed Account (with ATM & Cheque Book), and Transaction."""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import uuid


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


def generate_customer_id() -> str:
    """Generate a unique CIF / Customer ID such as CIF-8F3A12."""
    return f"CIF-{uuid.uuid4().hex[:6].upper()}"


def generate_branch_account_number(branch_code: str, account_type: str) -> str:
    """Generate a realistic 14-digit Indian bank account number:
    [4-digit Branch Code] + [2-digit Product Code] + [8-digit Unique Serial]
    Example: 0402 10 48291044 -> 04021048291044
    """
    b_code = branch_code if branch_code in BRANCH_DIRECTORY else "0402"
    p_code = PRODUCT_TYPE_CODES.get(account_type, "10")
    serial = int(uuid.uuid4().hex[:8], 16) % 100_000_000
    return f"{b_code}{p_code}{serial:08d}"


def generate_atm_card_details() -> Tuple[str, str]:
    """Generate a 16-digit RuPay/Visa debit card number (starting 4591) and 4-digit PIN."""
    part1 = (int(uuid.uuid4().hex[:6], 16) % 9000) + 1000
    part2 = (int(uuid.uuid4().hex[6:12], 16) % 9000) + 1000
    part3 = (int(uuid.uuid4().hex[12:18], 16) % 9000) + 1000
    card_num = f"4591{part1:04d}{part2:04d}{part3:04d}"
    pin = f"{(int(uuid.uuid4().hex[:4], 16) % 9000) + 1000:04d}"
    return card_num, pin


def generate_cheque_book(branch_code: str) -> Tuple[str, int, int]:
    """Generate a 25-leaf cheque book range for Savings/Current accounts."""
    start_no = ((int(uuid.uuid4().hex[:6], 16) % 800) + 100) * 1000 + 1  # e.g., 245001
    end_no = start_no + 24
    return f"CHQ-{branch_code}", start_no, end_no


def generate_reference_id() -> str:
    """Generate a unique UTR / Transaction Reference ID such as UTR20261206A91C4E."""
    stamp = datetime.now().strftime("%Y%m%d")
    token = uuid.uuid4().hex[:6].upper()
    return f"UTR{stamp}{token}"


def calculate_returns(
    account_type: str,
    principal: float,
    interest_rate: float,
    tenure_months: int = 12,
    date_opened: Optional[str] = None,
) -> Tuple[float, float, str]:
    """Calculate realistic interest earned, maturity/projected value, and maturity date.

    - FD: Quarterly compounding A = P * (1 + r/4)^(4*t)
    - Savings: Annual simple/quarterly payout estimate over 12 months
    - MutualFund: Compounded annual growth (CAGR) over 12 months (or selected horizon)
    - Current: 0% interest
    """
    p = float(principal)
    r = float(interest_rate) / 100.0
    base_dt = datetime.strptime(date_opened, "%Y-%m-%d") if date_opened else datetime.now()

    if account_type == "FD":
        months = tenure_months if tenure_months > 0 else 12
        years = months / 12.0
        maturity = p * ((1.0 + r / 4.0) ** (4.0 * years))
        interest = maturity - p
        mat_date = (base_dt + timedelta(days=int(round(30.4375 * months)))).strftime("%Y-%m-%d")
        return round(interest, 2), round(maturity, 2), mat_date

    if account_type == "Savings":
        # 1-year estimated interest with quarterly compounding
        maturity = p * ((1.0 + r / 4.0) ** 4.0)
        interest = maturity - p
        mat_date = (base_dt + timedelta(days=365)).strftime("%Y-%m-%d")
        return round(interest, 2), round(maturity, 2), mat_date

    if account_type == "MutualFund":
        months = tenure_months if tenure_months > 0 else 12
        years = months / 12.0
        maturity = p * ((1.0 + r) ** years)
        gain = maturity - p
        mat_date = (base_dt + timedelta(days=int(round(30.4375 * months)))).strftime("%Y-%m-%d")
        return round(gain, 2), round(maturity, 2), mat_date

    return 0.0, round(p, 2), "-"


@dataclass
class Customer:
    """Represents a bank customer profile."""

    customer_id: str
    name: str
    phone: str
    email: str
    address: str
    dob: str  # YYYY-MM-DD
    branch_code: str = "0402"
    kyc_status: str = "Verified"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "Customer":
        return cls(
            customer_id=str(data["customer_id"]),
            name=str(data["name"]),
            phone=str(data["phone"]),
            email=str(data["email"]),
            address=str(data["address"]),
            dob=str(data["dob"]),
            branch_code=str(data.get("branch_code", "0402")),
            kyc_status=str(data.get("kyc_status", "Verified")),
            created_at=str(data.get("created_at", datetime.now().isoformat(timespec="seconds"))),
        )


@dataclass
class Account:
    """Represents a Branch-Prefixed Savings, Current, FD, or Mutual Fund account with ATM & Cheque instruments."""

    account_number: str
    customer_id: str
    customer_name: str
    account_type: str  # "Savings", "Current", "FD", "MutualFund"
    balance: float
    branch_code: str = "0402"
    ifsc_code: str = "FINC0000402"
    date_opened: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d"))
    status: str = "Active"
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
        raw_type = self.account_type.strip().lower()
        if raw_type in ("savings", "savings a/c"):
            self.account_type = "Savings"
            if self.min_balance == 0.0:
                self.min_balance = 1000.0
            if self.interest_rate == 0.0:
                self.interest_rate = 3.5
        elif raw_type in ("current", "current a/c"):
            self.account_type = "Current"
            self.min_balance = 0.0
            self.interest_rate = 0.0
        elif raw_type in ("fd", "fixed deposit"):
            self.account_type = "FD"
            if self.min_balance == 0.0:
                self.min_balance = 5000.0
            if self.interest_rate == 0.0:
                self.interest_rate = 7.1
            if self.tenure_months == 0:
                self.tenure_months = 12
        elif raw_type in ("mutualfund", "mutual fund", "mutual_fund", "mf"):
            self.account_type = "MutualFund"
            if self.min_balance == 0.0:
                self.min_balance = 500.0
            if self.interest_rate == 0.0:
                self.interest_rate = 12.4
            if not self.scheme_name:
                self.scheme_name = "Bluechip Equity Growth Fund"
        else:
            self.account_type = self.account_type.capitalize()

        if self.branch_code not in BRANCH_DIRECTORY:
            self.branch_code = "0402"
        self.ifsc_code = BRANCH_DIRECTORY[self.branch_code]["ifsc"]
        self.balance = round(float(self.balance), 2)

        # Auto-compute interest & maturity returns
        interest, maturity, mat_date = calculate_returns(
            self.account_type,
            self.balance,
            self.interest_rate,
            self.tenure_months,
            self.date_opened,
        )
        self.interest_earned = interest
        self.maturity_amount = maturity
        self.maturity_date = mat_date

        # Issue ATM Card & Cheque Book for transactional accounts (Savings & Current)
        if self.account_type in ("Savings", "Current"):
            if not self.atm_card_number:
                card, pin = generate_atm_card_details()
                self.atm_card_number = card
                self.atm_pin = pin
            if self.cheque_start_no == 0:
                prefix, s_no, e_no = generate_cheque_book(self.branch_code)
                self.cheque_book_prefix = prefix
                self.cheque_start_no = s_no
                self.cheque_end_no = e_no

    def recalculate_returns(self) -> None:
        """Refresh projected interest & maturity value whenever balance changes."""
        interest, maturity, mat_date = calculate_returns(
            self.account_type,
            self.balance,
            self.interest_rate,
            self.tenure_months,
            self.date_opened,
        )
        self.interest_earned = interest
        self.maturity_amount = maturity
        self.maturity_date = mat_date

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "Account":
        used = data.get("used_cheques", [])
        if isinstance(used, str):
            import json
            try:
                used = json.loads(used)
            except Exception:
                used = []
        return cls(
            account_number=str(data["account_number"]),
            customer_id=str(data["customer_id"]),
            customer_name=str(data.get("customer_name", "Unknown")),
            account_type=str(data.get("account_type", "Savings")),
            balance=float(data.get("balance", 0.0)),
            branch_code=str(data.get("branch_code", "0402")),
            ifsc_code=str(data.get("ifsc_code", "FINC0000402")),
            date_opened=str(data.get("date_opened", datetime.now().strftime("%Y-%m-%d"))),
            status=str(data.get("status", "Active")),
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
            used_cheques=[int(x) for x in (used or [])],
        )


@dataclass
class Transaction:
    """Represents a financial transaction with channel (Branch Cash / ATM Card / Cheque / NEFT-IMPS)."""

    reference_id: str
    timestamp: str
    tx_type: str  # "Deposit", "Withdrawal", "Transfer"
    amount: float
    source_account: Optional[str]
    destination_account: Optional[str]
    channel: str = "Branch Cash"
    instrument_number: str = ""
    account_holder_name: str = ""
    status: str = "Success"
    description: str = ""
    flag_reasons: List[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.amount = round(float(self.amount), 2)
        self.tx_type = self.tx_type.capitalize()

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "Transaction":
        reasons = data.get("flag_reasons", [])
        if isinstance(reasons, str):
            reasons = [r.strip() for r in reasons.split(";") if r.strip()]
        return cls(
            reference_id=str(data["reference_id"]),
            timestamp=str(data["timestamp"]),
            tx_type=str(data["tx_type"]),
            amount=float(data["amount"]),
            source_account=data.get("source_account"),
            destination_account=data.get("destination_account"),
            channel=str(data.get("channel", "Branch Cash")),
            instrument_number=str(data.get("instrument_number", "")),
            account_holder_name=str(data.get("account_holder_name", "")),
            status=str(data.get("status", "Success")),
            description=str(data.get("description", "")),
            flag_reasons=list(reasons),
        )
