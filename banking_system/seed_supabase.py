"""One-step helper script to connect and push local or sample banking records into Supabase."""

import getpass
from pathlib import Path

from database import LocalFileBankingDatabase, resolve_supabase_credentials
from transaction_service import BankingService

DEFAULT_SUPABASE_URL = "https://blqglhypqeaujvxjarqz.supabase.co"


def main() -> None:
    print("=" * 68)
    print("  Supabase Cloud Database Sync & Seeder (FinVault + FinCore)")
    print("=" * 68)

    # 1. Load any existing local records from data/ first
    local_db = LocalFileBankingDatabase(data_dir="data")
    local_customers = local_db.fetch_all_customers()
    local_accounts = local_db.fetch_all_accounts()
    local_txs = local_db.fetch_all_transactions()

    # 2. Resolve Supabase URL & API Key
    url, key = resolve_supabase_credentials(base_dir=Path(__file__).resolve().parent)
    if not url or "YOUR_PROJECT_ID" in url:
        entered = input(f"Supabase URL [{DEFAULT_SUPABASE_URL}]: ").strip()
        url = entered or DEFAULT_SUPABASE_URL
    else:
        print(f"Using Supabase URL: {url}")

    if not key or "PASTE_" in key or "YOUR_" in key:
        key = getpass.getpass("Paste Supabase API Key (from Project Settings -> API Keys): ").strip()

    service = BankingService(data_dir="data", db=local_db)
    service.connect_supabase(url, key, save_to_env=True)
    print("Connected to Supabase!")

    # 3. Push existing local records if present, otherwise seed fresh sample data
    if local_customers or local_accounts or local_txs:
        print(
            f"Pushing {len(local_customers)} customers, {len(local_accounts)} accounts, "
            f"and {len(local_txs)} transactions to Supabase..."
        )
        for c in local_customers:
            service.db.upsert_customer(c)
        for a in local_accounts:
            service.db.upsert_account(a)
        for tx in local_txs:
            service.db.upsert_transaction(tx)
        service.load_all_data()
    else:
        print("Local data/ is empty. Seeding fresh sample dataset into Supabase...")
        service.seed_sample_data()

    print(
        f"[SUCCESS] Supabase now holds {len(service.customers)} customers, "
        f"{len(service.account_directory)} accounts, and {len(service.transactions)} transactions!"
    )


if __name__ == "__main__":
    main()
