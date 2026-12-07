-- FINCORE incremental Supabase migration
-- Safe to run against an existing project. Run in Supabase SQL Editor.

ALTER TABLE public.customers
  ADD COLUMN IF NOT EXISTS branch_code TEXT NOT NULL DEFAULT '0402',
  ADD COLUMN IF NOT EXISTS kyc_status TEXT NOT NULL DEFAULT 'Verified',
  ADD COLUMN IF NOT EXISTS ekyc_type TEXT NOT NULL DEFAULT 'PAN',
  ADD COLUMN IF NOT EXISTS ekyc_number TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS signature_data TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS created_at TEXT NOT NULL DEFAULT '';

ALTER TABLE public.accounts
  ADD COLUMN IF NOT EXISTS customer_name TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS branch_code TEXT NOT NULL DEFAULT '0402',
  ADD COLUMN IF NOT EXISTS ifsc_code TEXT NOT NULL DEFAULT 'FINC0000402',
  ADD COLUMN IF NOT EXISTS min_balance DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS is_zero_balance BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS daily_tx_limit DOUBLE PRECISION NOT NULL DEFAULT 100000,
  ADD COLUMN IF NOT EXISTS monthly_free_atm_limit INTEGER NOT NULL DEFAULT 5,
  ADD COLUMN IF NOT EXISTS monthly_atm_withdrawals INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS interest_rate DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS tenure_months INTEGER NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS installment_amount DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS maturity_amount DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS interest_earned DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS maturity_date TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS scheme_name TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS auto_pay_enabled BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS auto_pay_day INTEGER NOT NULL DEFAULT 5,
  ADD COLUMN IF NOT EXISTS auto_pay_source_account TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS last_auto_pay_date TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS last_interest_posted_on DATE,
  ADD COLUMN IF NOT EXISTS atm_card_number TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS atm_pin TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS cheque_book_prefix TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS cheque_start_no INTEGER NOT NULL DEFAULT 100001,
  ADD COLUMN IF NOT EXISTS cheque_end_no INTEGER NOT NULL DEFAULT 100025,
  ADD COLUMN IF NOT EXISTS used_cheques JSONB NOT NULL DEFAULT '[]'::jsonb;

ALTER TABLE public.transactions
  ADD COLUMN IF NOT EXISTS channel TEXT NOT NULL DEFAULT 'Branch Cash',
  ADD COLUMN IF NOT EXISTS instrument_number TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS fee_amount DOUBLE PRECISION NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS account_holder_name TEXT NOT NULL DEFAULT '',
  ADD COLUMN IF NOT EXISTS flag_reasons JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE TABLE IF NOT EXISTS public.fraud_watchlist (
  identifier TEXT PRIMARY KEY,
  category TEXT NOT NULL DEFAULT 'Spam / Fraud Account',
  reason TEXT NOT NULL DEFAULT 'Reported suspicious counterparty',
  risk_level TEXT NOT NULL DEFAULT 'High',
  added_at TEXT NOT NULL DEFAULT now()::text
);

CREATE INDEX IF NOT EXISTS idx_accounts_customer_id ON public.accounts(customer_id);
CREATE INDEX IF NOT EXISTS idx_transactions_timestamp ON public.transactions(timestamp);
CREATE INDEX IF NOT EXISTS idx_fraud_watchlist_identifier_upper
  ON public.fraud_watchlist (upper(identifier));

-- Server-side access is expected to use the service-role/secret key, never a browser key.
ALTER TABLE public.customers ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fraud_watchlist ENABLE ROW LEVEL SECURITY;

CREATE OR REPLACE FUNCTION public.prevent_account_number_change()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.account_number IS DISTINCT FROM OLD.account_number THEN
    RAISE EXCEPTION 'Account number is permanent and cannot be changed';
  END IF;
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_account_number_immutable ON public.accounts;
CREATE TRIGGER trg_account_number_immutable
BEFORE UPDATE OF account_number ON public.accounts
FOR EACH ROW EXECUTE FUNCTION public.prevent_account_number_change();

NOTIFY pgrst, 'reload schema';
