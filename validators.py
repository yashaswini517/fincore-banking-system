"""Unified input and domain validation helpers for customers, accounts, ATM, cheques, and references."""

import math
import re
from datetime import date, datetime
from typing import Any, Dict, Iterable, Optional, Set

from exceptions import (
    DuplicateReferenceError,
    InvalidAccountError,
    InvalidAmountError,
    InvalidReferenceError,
    ValidationError,
)
from models import Account, BRANCH_DIRECTORY

# Accepts both legacy ACC######## and branch-prefixed 8-16 digit account numbers
ACCOUNT_NUMBER_PATTERN = re.compile(r"^(ACC\d{8}|\d{8,16})$")
REFERENCE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{6,32}$")
PHONE_PATTERN = re.compile(r"^\d{10}$")
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
ATM_CARD_PATTERN = re.compile(r"^\d{16}$")
ATM_PIN_PATTERN = re.compile(r"^\d{4}$")


def validate_name(name: str) -> str:
    """Validate that a customer name is non-empty and contains alphabetic characters."""
    cleaned = " ".join((name or "").strip().split())
    if len(cleaned) < 2:
        raise ValidationError("Customer name must be at least 2 characters long.")
    if not any(ch.isalpha() for ch in cleaned):
        raise ValidationError("Customer name must contain alphabetic characters.")
    return cleaned


def validate_phone(phone: str) -> str:
    """Validate that a phone number consists of exactly 10 digits."""
    cleaned = re.sub(r"[\s\-()]", "", (phone or "").strip())
    if not PHONE_PATTERN.match(cleaned):
        raise ValidationError("Phone number must be a valid 10-digit number (digits only).")
    return cleaned


def validate_email(email: str) -> str:
    """Validate email format."""
    cleaned = (email or "").strip().lower()
    if not EMAIL_PATTERN.match(cleaned):
        raise ValidationError("Email address format is invalid (example: user@example.com).")
    return cleaned


def validate_address(address: str) -> str:
    """Validate that address is at least 5 characters long."""
    cleaned = " ".join((address or "").strip().split())
    if len(cleaned) < 5:
        raise ValidationError("Address must be at least 5 characters long.")
    return cleaned


def validate_dob_and_age(dob_str: str, min_age: int = 18) -> str:
    """Validate date of birth (YYYY-MM-DD) and verify customer is at least `min_age` years old."""
    cleaned = (dob_str or "").strip()
    try:
        dob = datetime.strptime(cleaned, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationError("Date of birth must follow YYYY-MM-DD format (e.g., 1998-05-20).") from exc

    today = date.today()
    if dob >= today:
        raise ValidationError("Date of birth cannot be in the future or today.")

    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    if age < min_age:
        raise ValidationError(f"Customer must be at least {min_age} years old (current age: {age}).")
    return dob.strftime("%Y-%m-%d")


def validate_dob(dob_str: str, min_age: int = 18) -> str:
    """Alias for validate_dob_and_age."""
    return validate_dob_and_age(dob_str, min_age=min_age)


def validate_branch_code(branch_code: str) -> str:
    """Validate branch code against the bank branch directory."""
    code = (branch_code or "").strip()
    if code not in BRANCH_DIRECTORY:
        raise InvalidAccountError(f"Unsupported branch code '{code}'. Choose a valid branch.")
    return code


def validate_account_type(account_type: str) -> str:
    """Normalize and validate account type as Savings, Current, FD, or MutualFund."""
    raw = (account_type or "").strip().lower()
    mapping = {
        "savings": "Savings",
        "savings a/c": "Savings",
        "current": "Current",
        "current a/c": "Current",
        "fd": "FD",
        "fixed deposit": "FD",
        "mutualfund": "MutualFund",
        "mutual fund": "MutualFund",
        "mutual_fund": "MutualFund",
        "mf": "MutualFund",
    }
    if raw not in mapping:
        raise ValidationError("Account type must be 'Savings', 'Current', 'FD', or 'MutualFund'.")
    return mapping[raw]


def validate_account_number_format(account_number: str) -> str:
    """Verify the account number matches ACC######## or 8-16 digit branch-prefixed format."""
    cleaned = (account_number or "").strip().upper()
    if not ACCOUNT_NUMBER_PATTERN.match(cleaned):
        raise InvalidAccountError(
            f"Invalid account number format '{account_number}'. Expected 14-digit branch A/C or ACC########."
        )
    return cleaned


def validate_active_account(account: Optional[Account], label: str = "Account") -> Account:
    """Verify an account object exists and has Active status."""
    if account is None:
        raise InvalidAccountError(f"{label} does not exist.")
    if account.status.lower() != "active":
        raise InvalidAccountError(f"{label} ({account.account_number}) is '{account.status}' and cannot transact.")
    return account


def validate_account_exists(
    account_number: str,
    account_map: Dict[str, Any],
    require_active: bool = True,
) -> Any:
    """Validate account format, check existence in the hash map, and optionally check Active status."""
    cleaned = validate_account_number_format(account_number)
    account = account_map.get(cleaned)
    if account is None:
        raise InvalidAccountError(f"Account '{cleaned}' does not exist.")
    if require_active and getattr(account, "status", "Active") != "Active":
        raise InvalidAccountError(f"Account '{cleaned}' is currently '{account.status}' and cannot transact.")
    return account


def validate_amount(amount: Any, allow_zero: bool = False) -> float:
    """Validate that an amount is numeric, finite, and positive (or >= 0 if allow_zero=True)."""
    if isinstance(amount, bool):
        raise InvalidAmountError("Amount must be a valid number, not a boolean.")
    try:
        value = float(amount)
    except (TypeError, ValueError) as exc:
        raise InvalidAmountError(f"Invalid amount '{amount}': must be numeric.") from exc

    if math.isnan(value) or math.isinf(value):
        raise InvalidAmountError("Amount must be a finite number.")
    if allow_zero:
        if value < 0:
            raise InvalidAmountError("Amount cannot be negative.")
    elif value <= 0:
        raise InvalidAmountError("Amount must be greater than zero.")

    return round(value, 2)


def validate_atm_withdrawal(account: Account, card_number: str, pin: str) -> str:
    """Verify 16-digit ATM card belongs to this customer's account and 4-digit PIN matches."""
    if account.account_type not in ("Savings", "Current") or not account.atm_card_number:
        raise InvalidAccountError(f"ATM withdrawal is not permitted on {account.account_type} accounts.")
    clean_card = (card_number or "").replace(" ", "").strip()
    clean_pin = (pin or "").strip()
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
    """Verify cheque leaf is within the account's issued cheque book and not already used."""
    if account.account_type not in ("Savings", "Current") or account.cheque_start_no == 0:
        raise InvalidAccountError(f"Cheque book facility is not available for {account.account_type} accounts.")
    cleaned = (cheque_number_raw or "").strip()
    if not cleaned.isdigit():
        raise InvalidAccountError("Cheque leaf number must be numeric (e.g. 245001).")
    cheque_no = int(cleaned)
    if not (account.cheque_start_no <= cheque_no <= account.cheque_end_no):
        raise InvalidAccountError(
            f"Cheque #{cheque_no} is outside issued cheque book range "
            f"({account.cheque_start_no}-{account.cheque_end_no})."
        )
    if cheque_no in account.used_cheques:
        raise InvalidAccountError(f"Cheque #{cheque_no} has already been cleared/used.")
    return cheque_no


def validate_reference_id(
    reference_id: str,
    existing_references: Optional[Iterable[str]] = None,
) -> str:
    """Validate transaction reference format and uniqueness."""
    cleaned = (reference_id or "").strip().upper()
    if not REFERENCE_ID_PATTERN.match(cleaned):
        raise InvalidReferenceError(
            f"Invalid transaction reference '{reference_id}'. Must be 6-32 alphanumeric characters."
        )
    if existing_references is not None:
        ref_set: Set[str] = (
            existing_references if isinstance(existing_references, set) else set(existing_references)
        )
        if cleaned in ref_set:
            raise DuplicateReferenceError(f"Duplicate transaction reference '{cleaned}' already exists.")
    return cleaned


def validate_date_str(
    date_str: Optional[str],
    field_name: str = "Date",
    allow_empty: bool = False,
) -> Optional[date]:
    """Validate and parse YYYY-MM-DD date string."""
    if date_str is None or not str(date_str).strip():
        if allow_empty:
            return None
        raise ValidationError(f"{field_name} cannot be empty. Expected YYYY-MM-DD format.")
    cleaned = str(date_str).strip()
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationError(f"Invalid {field_name} '{date_str}'. Expected YYYY-MM-DD format.") from exc
