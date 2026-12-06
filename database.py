"""Supabase online PostgreSQL/PostgREST database client with automatic schema-cache compatibility."""

import json
import os
from pathlib import Path
from typing import Dict, List, Optional
import requests

from exceptions import DataPersistenceError
from models import Account, Customer, Transaction


def _load_dotenv_if_present(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


class SupabaseBankingDatabase:
    """Persists customers, branch-prefixed accounts, and transactions to Supabase."""

    def __init__(
        self,
        supabase_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: int = 12,
    ) -> None:
        _load_dotenv_if_present(Path(__file__).resolve().parent / ".env")
        self.url = (
            supabase_url
            or os.environ.get("SUPABASE_URL")
            or os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
            or ""
        ).strip().rstrip("/")
        self.api_key = (
            api_key
            or os.environ.get("SUPABASE_SECRET_KEY")
            or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
            or os.environ.get("SUPABASE_PUBLISHABLE_KEY")
            or os.environ.get("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")
            or os.environ.get("SUPABASE_ANON_KEY")
            or ""
        ).strip()
        self.timeout = timeout

        if not self.url or "YOUR_PROJECT_ID" in self.url:
            raise DataPersistenceError(
                "Missing SUPABASE_URL. Create a `.env` file with SUPABASE_URL and SUPABASE_SECRET_KEY."
            )
        if not self.api_key or "YOUR_KEY_HERE" in self.api_key:
            raise DataPersistenceError(
                "Missing Supabase API key. Set SUPABASE_SECRET_KEY or SUPABASE_PUBLISHABLE_KEY in `.env`."
            )

    def _rest_url(self, table: str) -> str:
        return f"{self.url}/rest/v1/{table}"

    def _headers(self, prefer: Optional[str] = None) -> Dict[str, str]:
        hdrs = {
            "apikey": self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "FINCORE-CoreBanking-Python/2.1",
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
        payload: Optional[Dict] = None,
        prefer: Optional[str] = None,
    ):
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
            if "PGRST204" in detail:
                raise DataPersistenceError(
                    f"Supabase schema mismatch on '{table}': {detail}. "
                    "Open Supabase Dashboard -> SQL Editor, paste and run `supabase_schema.sql` to add the new columns."
                ) from exc
            raise DataPersistenceError(f"Supabase error on '{table}': {exc}{detail}") from exc
        except ValueError as exc:
            raise DataPersistenceError(f"Invalid JSON from Supabase '{table}': {exc}") from exc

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
        txs: List[Transaction] = []
        for r in rows:
            reasons = r.get("flag_reasons")
            if isinstance(reasons, str):
                try:
                    reasons = json.loads(reasons)
                except json.JSONDecodeError:
                    reasons = [x.strip() for x in reasons.split(";") if x.strip()]
            r["flag_reasons"] = reasons if isinstance(reasons, list) else []
            txs.append(Transaction.from_dict(r))
        return txs

    def insert_transaction(self, tx: Transaction) -> None:
        self._request(
            "POST",
            "transactions",
            payload=tx.to_dict(),
            prefer="return=minimal",
        )

    def delete_transaction(self, reference_id: str) -> None:
        self._request(
            "DELETE",
            "transactions",
            params={"reference_id": f"eq.{reference_id}"},
            prefer="return=minimal",
        )
