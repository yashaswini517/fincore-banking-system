"""Custom exception hierarchy for the Banking Transaction and Financial Analysis System."""


class BankingError(Exception):
    """Base exception for all banking domain errors."""


class InvalidCustomerError(BankingError):
    """Raised when customer profile data fails validation or a customer is not found."""


class InvalidAccountError(BankingError):
    """Raised when an account number is malformed, missing, or inactive."""


class InvalidAmountError(BankingError):
    """Raised when a transaction amount is non-numeric, zero, or negative."""


class InsufficientBalanceError(BankingError):
    """Raised when a withdrawal or transfer violates available or minimum balance rules."""


class DuplicateReferenceError(BankingError):
    """Raised when a transaction reference ID already exists."""


class DataPersistenceError(BankingError):
    """Raised when reading or writing to the SQLite database fails."""


class ExternalDataError(BankingError):
    """Raised when fetching external financial data fails or is disallowed."""
