# FINCORE Banking & Financial Intelligence System (Online Supabase Edition)

## Step-by-Step Supabase Setup (Takes ~2 Minutes)

1. **Create a Supabase Project:**
   - Go to [supabase.com](https://supabase.com), sign in, and click **New project**.
   - Choose a project name and database password, then wait for provisioning to finish.
2. **Create the Tables in SQL Editor:**
   - In your Supabase project sidebar, open **SQL Editor**.
   - Paste the contents of `supabase_schema.sql` and click **Run** to create `customers`, `accounts`, and `transactions`.
3. **Configure `.env`:**
   - Copy `.env.example` to `.env`.
   - Open **Project Settings -> API Keys** (or **Connect**) in Supabase and paste your `SUPABASE_URL` and `SUPABASE_SECRET_KEY` (`sb_secret_...`).
4. **Run the App:**
   ```powershell
   python web_server.py
   ```
   Open **http://127.0.0.1:8000** in your browser. Every customer, Savings/Current/FD/Mutual Fund account, and transaction you add is stored directly in your online Supabase database.
