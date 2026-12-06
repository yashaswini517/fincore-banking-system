"""Database persistence layer: Supabase Cloud PostgreSQL (PostgREST) with Local JSON/CSV fallback."""

import csv
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from exceptions import DataStorageError
from models import Account, Customer, Transaction


def _load_dotenv_if_present(env_path: Path, override: bool = False) -> None:
    """Load key=value pairs from `.env` into `os.environ`."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and (override or key not in os.environ):
            os.environ[key] = val


def save_supabase_env(env_path: Path, supabase_url: str, api_key: str) -> None:
    """Write Supabase credentials cleanly to `.env` and update active process env."""
    clean_url = supabase_url.strip().rstrip("/")
    clean_key = api_key.strip()
    content = (
        "# Supabase Cloud Configuration\n"
        f"SUPABASE_URL={clean_url}\n"
        f"SUPABASE_SECRET_KEY={clean_key}\n"
    )
    env_path.write_text(content, encoding="utf-8")
    os.environ["SUPABASE_URL"] = clean_url
    os.environ["SUPABASE_SECRET_KEY"] = clean_key


def resolve_supabase_credentials(
    base_dir: Optional[Path] = None,
    supabase_url: Optional[str] = None,
    api_key: Optional[str] = None,
) -> tuple[str, str]:
    """Read Supabase URL and API key from arguments, `.env`, or environment variables."""
    root = base_dir or Path(__file__).resolve().parent
    _load_dotenv_if_present(root / ".env")

    url = (
        supabase_url
        or os.environ.get("SUPABASE_URL")
        or os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
        or ""
    ).strip().rstrip("/")

    key = (
        api_key
        or os.environ.get("SUPABASE_SECRET_KEY")
        or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        or os.environ.get("SUPABASE_PUBLISHABLE_KEY")
        or os.environ.get("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")
        or os.environ.get("SUPABASE_ANON_KEY")
        or ""
    ).strip()

    return url, key


def has_valid_supabase_config(base_dir: Optional[Path] = None) -> bool:
    """Return True when non-placeholder Supabase credentials are configured."""
    url, key = resolve_supabase_credentials(base_dir=base_dir)
    if not url or "YOUR_PROJECT_ID" in url or not url.startswith("http"):
        return False
    if not key or "YOUR_" in key:
        return False
    return True


class SupabaseBankingDatabase:
    """Persists customers, branch-prefixed accounts, and transactions to Supabase PostgREST."""

    mode = "supabase"

    def __init__(
        self,
        supabase_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: int = 12,
        base_dir: Optional[Path] = None,
    ) -> None:
        url, key = resolve_supabase_credentials(
            base_dir=base_dir,
            supabase_url=supabase_url,
            api_key=api_key,
        )
        self.url = url
        self.api_key = key
        self.timeout = timeout

        if not self.url or "YOUR_PROJECT_ID" in self.url:
            raise DataStorageError(
                "Missing SUPABASE_URL. Configure `.env` with SUPABASE_URL and SUPABASE_SECRET_KEY."
            )
        if not self.api_key or "YOUR_" in self.api_key:
            raise DataStorageError(
                "Missing Supabase API key. Set SUPABASE_SECRET_KEY or SUPABASE_ANON_KEY in `.env`."
            )

    def _rest_url(self, table: str) -> str:
        return f"{self.url}/rest/v1/{table}"

    def _headers(self, prefer: Optional[str] = None) -> Dict[str, str]:
        hdrs = {
            "apikey": self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "FinVault-CoreBanking-Python/3.0",
        }
        if self.api_key.startswith("eyJ"):
            hdrs["Authorization"] = f"Bearer {self.api_key}"
        if prefer:
            hdrs["Prefer"] = prefer
        return hdrs

    def _request(
        self,
        method: str,
        table: str,
        params: Optional[Dict[str, str]] = None,
        payload: Optional[Any] = None,
        prefer: Optional[str] = None,
    ) -> Any:
        try:
            resp = requests.request(
                method=method,
                url=self._rest_url(table),
                headers=self._headers(prefer=prefer),
                params=params,
                data=json.dumps(payload) if payload is not None else None,
                timeout=self.timeout,
            )
            resp.raise_for_status()
            if not resp.text.strip():
                return None
            return resp.json()
        except requests.RequestException as exc:
            detail = ""
            if getattr(exc, "response", None) is not None:
                detail = f" — {exc.response.text}"
            if "PGRST204" in detail or "PGRST205" in detail:
                raise DataStorageError(
                    f"Supabase schema mismatch on '{table}': {detail}. "
                    "Open Supabase Dashboard -> SQL Editor and run `supabase_schema.sql`."
                ) from exc
            raise DataStorageError(f"Supabase error on '{table}': {exc}{detail}") from exc
        except ValueError as exc:
            raise DataStorageError(f"Invalid JSON from Supabase '{table}': {exc}") from exc

    def test_connection(self) -> bool:
        """Verify tables exist and credentials are accepted by Supabase."""
        self._request("GET", "customers", params={"select": "customer_id", "limit": "1"})
        return True

    def fetch_all_customers(self) -> List[Customer]:
        rows = self._request("GET", "customers", params={"select": "*", "order": "created_at.desc"}) or []
        return [Customer.from_dict(r) for r in rows]

    def upsert_customer(self, customer: Customer) -> None:
        self._request(
            "POST",
            "customers",
            params={"on_conflict": "customer_id"},
            payload=customer.to_dict(),
            prefer="resolution=merge-duplicates,return=minimal",
        )

    def delete_customer(self, customer_id: str) -> None:
        self._request(
            "DELETE",
            "accounts",
            params={"customer_id": f"eq.{customer_id}"},
            prefer="return=minimal",
        )
        self._request(
            "DELETE",
            "customers",
            params={"customer_id": f"eq.{customer_id}"},
            prefer="return=minimal",
        )

    def fetch_all_accounts(self) -> List[Account]:
        rows = self._request("GET", "accounts", params={"select": "*", "order": "date_opened.desc"}) or []
        return [Account.from_dict(r) for r in rows]

    def upsert_account(self, account: Account) -> None:
        self._request(
            "POST",
            "accounts",
            params={"on_conflict": "account_number"},
            payload=account.to_dict(),
            prefer="resolution=merge-duplicates,return=minimal",
        )

    def delete_account(self, account_number: str) -> None:
        self._request(
            "DELETE",
            "accounts",
            params={"account_number": f"eq.{account_number}"},
            prefer="return=minimal",
        )

    def fetch_all_transactions(self) -> List[Transaction]:
        rows = self._request("GET", "transactions", params={"select": "*", "order": "timestamp.asc"}) or []
        return [Transaction.from_dict(r) for r in rows]

    def insert_transaction(self, tx: Transaction) -> None:
        self._request(
            "POST",
            "transactions",
            params={"on_conflict": "reference_id"},
            payload=tx.to_dict(),
            prefer="resolution=merge-duplicates,return=minimal",
        )

    def upsert_transaction(self, tx: Transaction) -> None:
        self.insert_transaction(tx)

    def delete_transaction(self, reference_id: str) -> None:
        self._request(
            "DELETE",
            "transactions",
            params={"reference_id": f"eq.{reference_id}"},
            prefer="return=minimal",
        )


class LocalFileBankingDatabase:
    """Local JSON/CSV fallback storage used when Supabase credentials are not configured."""

    mode = "local"

    def __init__(self, data_dir: str = "data") -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.url = f"local://{self.data_dir.resolve()}"
        self.customers_file = self.data_dir / "customers.json"
        self.accounts_file = self.data_dir / "accounts.json"
        self.transactions_file = self.data_dir / "transactions.csv"

    def fetch_all_customers(self) -> List[Customer]:
        if not self.customers_file.exists():
            return []
        try:
            raw = json.loads(self.customers_file.read_text(encoding="utf-8"))
            return [Customer.from_dict(r) for r in raw]
        except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
            raise DataStorageError(f"Failed reading local customers: {exc}") from exc

    def _save_customers(self, customers: List[Customer]) -> None:
        self.customers_file.write_text(
            json.dumps([c.to_dict() for c in customers], indent=2), encoding="utf-8"
        )

    def upsert_customer(self, customer: Customer) -> None:
        items = {c.customer_id: c for c in self.fetch_all_customers()}
        items[customer.customer_id] = customer
        self._save_customers(list(items.values()))

    def delete_customer(self, customer_id: str) -> None:
        accounts = [a for a in self.fetch_all_accounts() if a.customer_id != customer_id]
        self._save_accounts(accounts)
        customers = [c for c in self.fetch_all_customers() if c.customer_id != customer_id]
        self._save_customers(customers)

    def fetch_all_accounts(self) -> List[Account]:
        if not self.accounts_file.exists():
            return []
        try:
            raw = json.loads(self.accounts_file.read_text(encoding="utf-8"))
            return [Account.from_dict(r) for r in raw]
        except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
            raise DataStorageError(f"Failed reading local accounts: {exc}") from exc

    def _save_accounts(self, accounts: List[Account]) -> None:
        self.accounts_file.write_text(
            json.dumps([a.to_dict() for a in accounts], indent=2), encoding="utf-8"
        )

    def upsert_account(self, account: Account) -> None:
        items = {a.account_number: a for a in self.fetch_all_accounts()}
        items[account.account_number] = account
        self._save_accounts(list(items.values()))

    def delete_account(self, account_number: str) -> None:
        accounts = [a for a in self.fetch_all_accounts() if a.account_number != account_number]
        self._save_accounts(accounts)

    def fetch_all_transactions(self) -> List[Transaction]:
        if not self.transactions_file.exists():
            return []
        try:
            with open(self.transactions_file, "r", encoding="utf-8", newline="") as f:
                return [Transaction.from_dict(row) for row in csv.DictReader(f)]
        except (OSError, KeyError, ValueError) as exc:
            raise DataStorageError(f"Failed reading local transactions: {exc}") from exc

    def _save_transactions(self, txs: List[Transaction]) -> None:
        fieldnames = [
            "reference_id",
            "timestamp",
            "tx_type",
            "channel",
            "instrument_number",
            "amount",
            "source_account",
            "destination_account",
            "account_holder_name",
            "status",
            "description",
            "flag_reasons",
        ]
        with open(self.transactions_file, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for tx in txs:
                writer.writerow(tx.to_csv_dict())

    def insert_transaction(self, tx: Transaction) -> None:
        items = {t.reference_id: t for t in self.fetch_all_transactions()}
        items[tx.reference_id] = tx
        ordered = sorted(items.values(), key=lambda t: t.timestamp)
        self._save_transactions(ordered)

    def upsert_transaction(self, tx: Transaction) -> None:
        self.insert_transaction(tx)

    def delete_transaction(self, reference_id: str) -> None:
        txs = [t for t in self.fetch_all_transactions() if t.reference_id != reference_id]
        self._save_transactions(txs)


def create_database_backend(data_dir: str = "data", base_dir: Optional[Path] = None) -> Any:
    """Connect to Supabase if `.env`/env credentials exist; otherwise use local JSON/CSV fallback."""
    if has_valid_supabase_config(base_dir=base_dir):
        return SupabaseBankingDatabase(base_dir=base_dir)
    return LocalFileBankingDatabase(data_dir=data_dir)
