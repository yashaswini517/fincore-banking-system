-- Run this complete script inside Supabase Dashboard -> SQL Editor
-- Creates or upgrades `customers`, `accounts`, and `transactions` for the Banking System.

CREATE TABLE IF NOT EXISTS public.customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT NOT NULL,
    address TEXT NOT NULL,
    dob TEXT NOT NULL,
    branch_code TEXT NOT NULL DEFAULT '0402',
    kyc_status TEXT NOT NULL DEFAULT 'Verified',
    created_at TEXT NOT NULL
);

ALTER TABLE public.customers ADD COLUMN IF NOT EXISTS branch_code TEXT NOT NULL DEFAULT '0402';
ALTER TABLE public.customers ADD COLUMN IF NOT EXISTS kyc_status TEXT NOT NULL DEFAULT 'Verified';
ALTER TABLE public.customers ADD COLUMN IF NOT EXISTS created_at TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS public.accounts (
    account_number TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES public.customers(customer_id) ON DELETE CASCADE,
    customer_name TEXT NOT NULL DEFAULT '',
    branch_code TEXT NOT NULL DEFAULT '0402',
    ifsc_code TEXT NOT NULL DEFAULT 'FINC0000402',
    account_type TEXT NOT NULL,
    balance DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    date_opened TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Active',
    min_balance DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    interest_rate DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    tenure_months INTEGER NOT NULL DEFAULT 0,
    maturity_amount DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    interest_earned DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    maturity_date TEXT NOT NULL DEFAULT '',
    scheme_name TEXT NOT NULL DEFAULT '',
    atm_card_number TEXT NOT NULL DEFAULT '',
    atm_pin TEXT NOT NULL DEFAULT '',
    cheque_book_prefix TEXT NOT NULL DEFAULT '',
    cheque_start_no INTEGER NOT NULL DEFAULT 100001,
    cheque_end_no INTEGER NOT NULL DEFAULT 100025,
    used_cheques JSONB NOT NULL DEFAULT '[]'::jsonb
);

ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS customer_name TEXT NOT NULL DEFAULT '';
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS branch_code TEXT NOT NULL DEFAULT '0402';
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS ifsc_code TEXT NOT NULL DEFAULT 'FINC0000402';
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS min_balance DOUBLE PRECISION NOT NULL DEFAULT 0.0;
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS interest_rate DOUBLE PRECISION NOT NULL DEFAULT 0.0;
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS tenure_months INTEGER NOT NULL DEFAULT 0;
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS maturity_amount DOUBLE PRECISION NOT NULL DEFAULT 0.0;
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS interest_earned DOUBLE PRECISION NOT NULL DEFAULT 0.0;
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS maturity_date TEXT NOT NULL DEFAULT '';
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS scheme_name TEXT NOT NULL DEFAULT '';
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS atm_card_number TEXT NOT NULL DEFAULT '';
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS atm_pin TEXT NOT NULL DEFAULT '';
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS cheque_book_prefix TEXT NOT NULL DEFAULT '';
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS cheque_start_no INTEGER NOT NULL DEFAULT 100001;
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS cheque_end_no INTEGER NOT NULL DEFAULT 100025;
ALTER TABLE public.accounts ADD COLUMN IF NOT EXISTS used_cheques JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE TABLE IF NOT EXISTS public.transactions (
    reference_id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    tx_type TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'Branch Cash',
    instrument_number TEXT NOT NULL DEFAULT '',
    amount DOUBLE PRECISION NOT NULL,
    source_account TEXT,
    destination_account TEXT,
    account_holder_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Success',
    description TEXT NOT NULL DEFAULT '',
    flag_reasons JSONB NOT NULL DEFAULT '[]'::jsonb
);

ALTER TABLE public.transactions ADD COLUMN IF NOT EXISTS channel TEXT NOT NULL DEFAULT 'Branch Cash';
ALTER TABLE public.transactions ADD COLUMN IF NOT EXISTS instrument_number TEXT NOT NULL DEFAULT '';
ALTER TABLE public.transactions ADD COLUMN IF NOT EXISTS account_holder_name TEXT NOT NULL DEFAULT '';
ALTER TABLE public.transactions ADD COLUMN IF NOT EXISTS flag_reasons JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE INDEX IF NOT EXISTS idx_accounts_customer_id ON public.accounts(customer_id);
CREATE INDEX IF NOT EXISTS idx_accounts_customer_name ON public.accounts(customer_name);
CREATE INDEX IF NOT EXISTS idx_transactions_timestamp ON public.transactions(timestamp);

ALTER TABLE public.customers DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.accounts DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.transactions DISABLE ROW LEVEL SECURITY;

-- Refresh PostgREST schema cache immediately
NOTIFY pgrst, 'reload schema';
