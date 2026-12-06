"""Input and domain validation helpers including ATM Card & Cheque Leaf verification."""

from datetime import date, datetime
import re
from typing import Optional, Set
from exceptions import InvalidAccountError, InvalidAmountError, InvalidCustomerError
from models import Account, BRANCH_DIRECTORY


ACCOUNT_NUMBER_PATTERN = re.compile(r"^\d{8,16}$")
PHONE_PATTERN = re.compile(r"^\d{10}$")
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
REF_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{6,32}$")
ATM_CARD_PATTERN = re.compile(r"^\d{16}$")
ATM_PIN_PATTERN = re.compile(r"^\d{4}$")


def validate_name(name: str) -> str:
    cleaned = " ".join(name.strip().split())
    if len(cleaned) < 2:
        raise InvalidCustomerError("Customer name must be at least 2 characters long.")
    return cleaned


def validate_phone(phone: str) -> str:
    cleaned = phone.strip()
    if not PHONE_PATTERN.match(cleaned):
        raise InvalidCustomerError("Phone number must be exactly 10 digits.")
    return cleaned


def validate_email(email: str) -> str:
    cleaned = email.strip()
    if not EMAIL_PATTERN.match(cleaned):
        raise InvalidCustomerError("Invalid email address format.")
    return cleaned


def validate_address(address: str) -> str:
    cleaned = " ".join(address.strip().split())
    if len(cleaned) < 5:
        raise InvalidCustomerError("Address must be at least 5 characters long.")
    return cleaned


def validate_dob(dob_str: str, min_age: int = 18) -> str:
    cleaned = dob_str.strip()
    try:
        dob_date = datetime.strptime(cleaned, "%Y-%m-%d").date()
    except ValueError as exc:
        raise InvalidCustomerError("Date of birth must be in YYYY-MM-DD format.") from exc

    today = date.today()
    if dob_date > today:
        raise InvalidCustomerError("Date of birth cannot be in the future.")

    age = today.year - dob_date.year - ((today.month, today.day) < (dob_date.month, dob_date.day))
    if age < min_age:
        raise InvalidCustomerError(f"Customer must be at least {min_age} years old (calculated age: {age}).")
    return cleaned


def validate_branch_code(branch_code: str) -> str:
    code = branch_code.strip()
    if code not in BRANCH_DIRECTORY:
        raise InvalidAccountError(f"Unsupported branch code '{code}'. Choose a valid branch.")
    return code


def validate_account_type(account_type: str) -> str:
    raw = account_type.strip().lower()
    mapping = {
        "savings": "Savings",
        "current": "Current",
        "fd": "FD",
        "fixed deposit": "FD",
        "mutualfund": "MutualFund",
        "mutual fund": "MutualFund",
        "mf": "MutualFund",
    }
    if raw not in mapping:
        raise InvalidAccountError("Account type must be 'Savings', 'Current', 'FD', or 'MutualFund'.")
    return mapping[raw]


def validate_account_number_format(account_number: str) -> str:
    cleaned = account_number.strip()
    if not ACCOUNT_NUMBER_PATTERN.match(cleaned):
        raise InvalidAccountError("Account number must contain 8 to 16 digits.")
    return cleaned


def validate_active_account(account: Optional[Account], label: str = "Account") -> Account:
    if account is None:
        raise InvalidAccountError(f"{label} does not exist.")
    if account.status.lower() != "active":
        raise InvalidAccountError(f"{label} ({account.account_number}) is not active (status: {account.status}).")
    return account


def validate_amount(amount_value) -> float:
    if isinstance(amount_value, bool):
        raise InvalidAmountError("Amount cannot be a boolean.")
    try:
        amount = float(amount_value)
    except (TypeError, ValueError) as exc:
        raise InvalidAmountError("Amount must be a valid number.") from exc

    if amount != amount or amount in (float("inf"), float("-inf")):
        raise InvalidAmountError("Amount must be a finite number.")
    if amount <= 0:
        raise InvalidAmountError("Amount must be greater than zero.")
    return round(amount, 2)


def validate_atm_withdrawal(account: Account, card_number: str, pin: str) -> str:
    """Verify ATM card belongs to this customer's account and PIN matches."""
    if account.account_type not in ("Savings", "Current") or not account.atm_card_number:
        raise InvalidAccountError(
            f"ATM withdrawal is not permitted on {account.account_type} accounts."
        )
    clean_card = card_number.replace(" ", "").strip()
    clean_pin = pin.strip()
    if not ATM_CARD_PATTERN.match(clean_card):
        raise InvalidAccountError("ATM Card Number must be 16 digits.")
    if not ATM_PIN_PATTERN.match(clean_pin):
        raise InvalidAccountError("ATM PIN must be 4 digits.")
    if clean_card != account.atm_card_number:
        raise InvalidAccountError("ATM Card Number is not registered to this customer account.")
    if clean_pin != account.atm_pin:
        raise InvalidAccountError("Incorrect 4-digit ATM PIN.")
    return f"****{clean_card[-4:]}"


def validate_cheque_withdrawal(account: Account, cheque_number_raw: str) -> int:
    """Verify cheque leaf is within the account's issued cheque book and has not been cleared earlier."""
    if account.account_type not in ("Savings", "Current") or account.cheque_start_no == 0:
        raise InvalidAccountError(
            f"Cheque book facility is not available for {account.account_type} accounts."
        )
    cleaned = cheque_number_raw.strip()
    if not cleaned.isdigit():
        raise InvalidAccountError("Cheque leaf number must be numeric (e.g. 245001).")
    cheque_no = int(cleaned)
    if not (account.cheque_start_no <= cheque_no <= account.cheque_end_no):
        raise InvalidAccountError(
            f"Cheque #{cheque_no} is outside issued cheque book range "
            f"({account.cheque_start_no}–{account.cheque_end_no})."
        )
    if cheque_no in account.used_cheques:
        raise InvalidAccountError(f"Cheque #{cheque_no} has already been cleared/used.")
    return cheque_no


def validate_reference_id(ref_id: str, existing_refs: Set[str]) -> str:
    cleaned = ref_id.strip()
    if not REF_ID_PATTERN.match(cleaned):
        raise InvalidAccountError("Reference ID must be 6-32 alphanumeric/underscore/hyphen characters.")
    if cleaned in existing_refs:
        from exceptions import DuplicateReferenceError
        raise DuplicateReferenceError(f"Duplicate transaction reference ID: {cleaned}")
    return cleaned


def validate_date_str(date_str: Optional[str], field_name: str = "Date") -> Optional[str]:
    if date_str is None or not date_str.strip():
        return None
    cleaned = date_str.strip()
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"{field_name} must be in YYYY-MM-DD format.") from exc
    return cleaned
