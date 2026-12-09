# FinVault + FinCore Banking & Financial Analysis System (Supabase Edition)

A unified, full-stack Python 3 banking and financial intelligence system combining:
- **Supabase Cloud PostgreSQL (`database.py` + `supabase_schema.sql`)** with automatic **Local JSON/CSV Fallback** when `.env` is not configured
- **Desktop GUI (`gui_app.py`)** built with modern Tkinter (`FinVault Core` dark sidebar, KPI bento cards, embedded Matplotlib charts, and 1-click Supabase connection dialog)
- **Web Portal (`web_server.py` + `frontend/`)** serving a full HTML/CSS/JS banking portal at `http://127.0.0.1:8000`
- **Command-Line Interface (`main.py`)** for terminal-based operations
- **Core Banking Features**: Branch-prefixed 14-digit accounts & IFSC codes, Savings / Current / Fixed Deposit (FD) / Mutual Funds, 16-digit ATM Card + PIN, 25-leaf Cheque Books, FIFO Queue, LIFO Stack Undo, Singly Linked List ledgers, O(1) Hash Map directory, 5-rule + NumPy 3-sigma Fraud Detection, Pandas/NumPy Analytics, Ethical Web Scraper, and CSV/TXT/PDF/PNG Reports.

---

## 1. Setup & Installation

```powershell
cd FINCORE_Banking_System
pip install -r requirements.txt
```

---

## 2. Connect to Supabase (Cloud PostgreSQL)

1. Create a free project at [supabase.com](https://supabase.com).
2. Open **SQL Editor** in your Supabase Dashboard, paste the contents of `supabase_schema.sql`, and click **Run** to create `customers`, `accounts`, and `transactions`.
3. Copy `.env.example` to `.env` (or configure directly inside the Desktop GUI):
   ```env
   SUPABASE_URL=https://YOUR_PROJECT_ID.supabase.co
   SUPABASE_SECRET_KEY=YOUR_SERVER_SIDE_SECRET_KEY
   ```
   > **Tip:** In the Desktop GUI (`python gui_app.py`), click **⚙ Configure Supabase** in the sidebar to test your credentials, save `.env`, and push the sample dataset into Supabase with one click!
   > Without `.env`, the app runs seamlessly using local `data/` JSON/CSV storage.

---

## 3. How to Run

### Option A: Modern Desktop GUI (Recommended)
```powershell
python gui_app.py
```

### Option B: Web Banking Portal
```powershell
python web_server.py
```
Then open **http://127.0.0.1:8000** in your browser.

### Option C: Command-Line Menu Interface
```powershell
python main.py
```


## 4. Database refresh behavior

The web portal calls `GET /api/refresh` before loading dashboard data. The Python
server reloads customers, accounts, and transactions from the configured backend,
so records added directly in Supabase become visible after a browser refresh.
If the request fails, check the server terminal for the database/API error.

**Security:** this project handles banking-style personal and financial data.
Keep `.env` on the Python server only; never place a Supabase secret/service-role
key in browser JavaScript or commit `.env` to Git. Do not create unrestricted
public SELECT policies for customer/account/transaction tables. Configure access
for a trusted server-side role and appropriate authentication before real use.
