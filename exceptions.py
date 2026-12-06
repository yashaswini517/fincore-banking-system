"""Custom exception classes for the Banking Transaction and Financial Analysis System."""


class BankingError(Exception):
    """Base exception for all banking application errors."""


class ValidationError(BankingError):
    """Raised when input validation fails (customer details, dates, formats)."""


class InvalidCustomerError(BankingError):
    """Raised when a customer ID is not found or customer data is invalid."""


class InvalidAccountError(BankingError):
    """Raised when an account number is invalid, inactive, or does not exist."""


class InvalidAmountError(BankingError):
    """Raised when a transaction amount is non-numeric, zero, or negative."""


class InsufficientBalanceError(BankingError):
    """Raised when an account does not have enough balance for a transaction."""


class MinimumBalanceViolationError(InsufficientBalanceError):
    """Raised when a withdrawal or transfer breaches an account's minimum balance."""


class InvalidReferenceError(BankingError):
    """Raised when a transaction reference ID has an invalid format."""


class DuplicateReferenceError(BankingError):
    """Raised when a transaction reference ID already exists in the system."""


class DataStorageError(BankingError):
    """Raised when reading from or writing to Supabase or local storage fails."""


# Compatibility aliases
DataPersistenceError = DataStorageError


class NetworkScrapeError(BankingError):
    """Raised when web data extraction fails or is blocked by robots.txt."""


ExternalDataError = NetworkScrapeError


class TransactionUndoError(BankingError):
    """Raised when there are no eligible transactions to undo."""
