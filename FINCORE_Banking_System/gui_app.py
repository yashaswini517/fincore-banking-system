"""Modern Fintech-styled Tkinter Desktop GUI for FinVault + FinCore Banking (Supabase + Local)."""

import os
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Callable, Dict, List, Optional, Tuple

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from analysis import (
    compare_transaction_types,
    filter_df_for_period_scope,
    get_period_statistics,
    overall_numpy_summary,
    top_accounts_by_volume,
    transactions_to_dataframe,
)
from database import LocalFileBankingDatabase, resolve_supabase_credentials
from exceptions import BankingError, DataStorageError
from models import BRANCH_DIRECTORY
from report_generator import ReportGenerator
from transaction_service import BankingService
from web_scraper import fetch_financial_rates

PALETTE = {
    "sidebar_bg": "#0b1120",
    "sidebar_hover": "#1e293b",
    "sidebar_active": "#1d4ed8",
    "sidebar_text": "#cbd5e1",
    "sidebar_muted": "#64748b",
    "accent_cyan": "#38bdf8",
    "bg_canvas": "#f1f5f9",
    "card_bg": "#ffffff",
    "card_border": "#e2e8f0",
    "text_primary": "#0f172a",
    "text_muted": "#475569",
    "primary": "#2563eb",
    "primary_hover": "#1d4ed8",
    "emerald": "#059669",
    "emerald_hover": "#047857",
    "amber": "#d97706",
    "amber_hover": "#b45309",
    "danger": "#dc2626",
    "danger_hover": "#b91c1c",
    "slate_btn": "#334155",
    "slate_btn_hover": "#1e293b",
    "row_even": "#f8fafc",
    "row_odd": "#ffffff",
    "row_flag_bg": "#ffe4e6",
    "row_flag_fg": "#9f1239",
    "row_warn_bg": "#fef3c7",
    "row_warn_fg": "#92400e",
}


class BankingDesktopApp(tk.Tk):
    """Modern sidebar-driven Tkinter desktop application connected to Supabase / Local DB."""

    def __init__(self) -> None:
        super().__init__()
        self.title("FinVault Core | Banking, Fraud Shield & Supabase Analytics")
        self.geometry("1340x840")
        self.minsize(1120, 720)
        self.configure(bg=PALETTE["bg_canvas"])

        try:
            self.service = BankingService(data_dir="data")
        except DataStorageError as exc:
            messagebox.showwarning(
                "Supabase Connection Warning",
                f"Could not connect to Supabase:\n{exc}\n\nStarting in Local JSON/CSV mode. "
                "Click 'Configure Supabase' in the sidebar to reconnect.",
                parent=self,
            )
            self.service = BankingService(data_dir="data", db=LocalFileBankingDatabase(data_dir="data"))
        self.reporter = ReportGenerator(reports_dir=os.path.join("data", "reports"))

        self.active_page_key = "dashboard"
        self.nav_buttons: Dict[str, Tuple[tk.Frame, tk.Frame, tk.Button]] = {}
        self.pages: Dict[str, tk.Frame] = {}

        self._configure_ttk_styles()
        self._build_layout()
        self.switch_page("dashboard")
        self.refresh_all_views()

    # ------------------------------------------------------------------
    # Theme & Layout Scaffolding
    # ------------------------------------------------------------------
    def _configure_ttk_styles(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        style.configure("TFrame", background=PALETTE["bg_canvas"])
        style.configure("Card.TFrame", background=PALETTE["card_bg"])
        style.configure(
            "TLabel",
            background=PALETTE["card_bg"],
            foreground=PALETTE["text_primary"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview",
            background="#ffffff",
            fieldbackground="#ffffff",
            foreground=PALETTE["text_primary"],
            rowheight=28,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background="#e2e8f0",
            foreground="#0f172a",
            relief="flat",
            padding=(8, 6),
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "Treeview",
            background=[("selected", "#dbeafe")],
            foreground=[("selected", "#1e3a8a")],
        )
        style.configure("TCombobox", padding=4, font=("Segoe UI", 9))

    def _make_button(
        self,
        parent: tk.Widget,
        text: str,
        command: Callable[[], Any],
        bg: str = PALETTE["primary"],
        hover_bg: str = PALETTE["primary_hover"],
        fg: str = "#ffffff",
        padx: int = 12,
        pady: int = 6,
    ) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=hover_bg,
            activeforeground=fg,
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
            padx=padx,
            pady=pady,
        )
        btn.bind("<Enter>", lambda _e: btn.configure(bg=hover_bg))
        btn.bind("<Leave>", lambda _e: btn.configure(bg=bg))
        return btn

    def _make_card(
        self,
        parent: tk.Widget,
        title: Optional[str] = None,
        subtitle: Optional[str] = None,
        padding: int = 14,
    ) -> Tuple[tk.Frame, tk.Frame]:
        outer = tk.Frame(
            parent,
            bg=PALETTE["card_bg"],
            highlightbackground=PALETTE["card_border"],
            highlightthickness=1,
            bd=0,
        )
        inner = tk.Frame(outer, bg=PALETTE["card_bg"], padx=padding, pady=padding)
        inner.pack(fill="both", expand=True)

        if title:
            hdr = tk.Frame(inner, bg=PALETTE["card_bg"])
            hdr.pack(fill="x", pady=(0, 8))
            tk.Label(
                hdr,
                text=title,
                bg=PALETTE["card_bg"],
                fg=PALETTE["text_primary"],
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left")
            if subtitle:
                tk.Label(
                    hdr,
                    text=f"  •  {subtitle}",
                    bg=PALETTE["card_bg"],
                    fg=PALETTE["text_muted"],
                    font=("Segoe UI", 9),
                ).pack(side="left", pady=(2, 0))
        return outer, inner

    def _build_layout(self) -> None:
        self.sidebar = tk.Frame(self, bg=PALETTE["sidebar_bg"], width=245)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self._build_sidebar()

        right_shell = tk.Frame(self, bg=PALETTE["bg_canvas"])
        right_shell.pack(side="left", fill="both", expand=True)

        self._build_topbar(right_shell)

        self.page_container = tk.Frame(right_shell, bg=PALETTE["bg_canvas"], padx=16, pady=14)
        self.page_container.pack(fill="both", expand=True)
        self.page_container.grid_rowconfigure(0, weight=1)
        self.page_container.grid_columnconfigure(0, weight=1)

        for key in ["dashboard", "accounts", "transactions", "fraud", "analytics", "reports"]:
            frame = tk.Frame(self.page_container, bg=PALETTE["bg_canvas"])
            frame.grid(row=0, column=0, sticky="nsew")
            self.pages[key] = frame

        self._init_dashboard_page()
        self._init_accounts_page()
        self._init_transactions_page()
        self._init_fraud_page()
        self._init_analytics_page()
        self._init_reports_page()

    def _build_sidebar(self) -> None:
        brand_frame = tk.Frame(self.sidebar, bg=PALETTE["sidebar_bg"], padx=16, pady=18)
        brand_frame.pack(fill="x")

        logo = tk.Canvas(
            brand_frame, width=38, height=38, bg=PALETTE["sidebar_bg"], highlightthickness=0
        )
        logo.pack(side="left", padx=(0, 10))
        logo.create_oval(2, 2, 36, 36, fill="#1d4ed8", outline="#38bdf8", width=2)
        logo.create_text(19, 19, text="FV", fill="#ffffff", font=("Segoe UI", 12, "bold"))

        title_col = tk.Frame(brand_frame, bg=PALETTE["sidebar_bg"])
        title_col.pack(side="left")
        tk.Label(
            title_col,
            text="FinVault Core",
            bg=PALETTE["sidebar_bg"],
            fg="#ffffff",
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text="Supabase + Branch Banking",
            bg=PALETTE["sidebar_bg"],
            fg=PALETTE["accent_cyan"],
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w")

        tk.Frame(self.sidebar, bg="#1e293b", height=1).pack(fill="x", padx=14, pady=(0, 12))

        tk.Label(
            self.sidebar,
            text="NAVIGATION",
            bg=PALETTE["sidebar_bg"],
            fg=PALETTE["sidebar_muted"],
            font=("Segoe UI", 8, "bold"),
            padx=18,
        ).pack(anchor="w", pady=(0, 6))

        nav_items = [
            ("dashboard", "◈  Dashboard Overview"),
            ("accounts", "◉  Customers, A/C & FD/MF"),
            ("transactions", "⇄  Transactions, ATM & Cheque"),
            ("fraud", "⚑  Fraud Shield"),
            ("analytics", "▦  Analytics & Charts"),
            ("reports", "⎙  Web Rates & Reports"),
        ]

        for key, label in nav_items:
            row = tk.Frame(self.sidebar, bg=PALETTE["sidebar_bg"])
            row.pack(fill="x", padx=10, pady=2)

            indicator = tk.Frame(row, bg=PALETTE["sidebar_bg"], width=4)
            indicator.pack(side="left", fill="y")

            btn = tk.Button(
                row,
                text=label,
                anchor="w",
                command=lambda k=key: self.switch_page(k),
                bg=PALETTE["sidebar_bg"],
                fg=PALETTE["sidebar_text"],
                activebackground=PALETTE["sidebar_hover"],
                activeforeground="#ffffff",
                relief="flat",
                bd=0,
                cursor="hand2",
                font=("Segoe UI", 10),
                padx=12,
                pady=10,
            )
            btn.pack(side="left", fill="x", expand=True)
            btn.bind("<Enter>", lambda _e, k=key: self._on_nav_hover(k, True))
            btn.bind("<Leave>", lambda _e, k=key: self._on_nav_hover(k, False))
            self.nav_buttons[key] = (row, indicator, btn)

        footer = tk.Frame(self.sidebar, bg="#111c33", padx=12, pady=12)
        footer.pack(side="bottom", fill="x", padx=12, pady=14)
        tk.Label(
            footer,
            text="CONNECTED STACK",
            bg="#111c33",
            fg=PALETTE["accent_cyan"],
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w")
        tk.Label(
            footer,
            text="• Supabase Cloud / Local Fallback\n• Branch IFSC + ATM/Cheque\n• Savings, Current, FD, MutualFund\n• Queue, Stack, Linked List, HashMap",
            bg="#111c33",
            fg="#94a3b8",
            justify="left",
            font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(4, 8))
        self._make_button(
            footer,
            "⚙ Configure Supabase",
            self._dialog_supabase_config,
            bg="#1d4ed8",
            hover_bg="#2563eb",
            padx=8,
            pady=5,
        ).pack(fill="x")

    def _on_nav_hover(self, key: str, entering: bool) -> None:
        if key == self.active_page_key:
            return
        _row, _ind, btn = self.nav_buttons[key]
        btn.configure(bg=PALETTE["sidebar_hover"] if entering else PALETTE["sidebar_bg"])

    def switch_page(self, key: str) -> None:
        self.active_page_key = key
        self.pages[key].tkraise()

        meta = {
            "dashboard": ("Executive Dashboard", "Assets Under Management, product mix, and real-time activity"),
            "accounts": ("Customers, Branches & Products", "KYC onboarding, Savings/Current/FD/MutualFund & ATM/Cheque details"),
            "transactions": ("Transactions, ATM & Cheque", "Branch/ATM/Cheque withdrawals, FIFO Queue, LIFO Stack Undo & Ledger"),
            "fraud": ("Fraud Shield & Anomaly Monitor", "5-rule + NumPy 3-sigma suspicious activity scanner"),
            "analytics": ("Financial Analytics & Charts", "Pandas & NumPy daily, monthly, and yearly statistical insights"),
            "reports": ("Market Exchange Rates & Exports", "Ethical ECB web scraper, PDF/CSV/TXT statements, and PNG charts"),
        }
        title, sub = meta[key]
        self.page_title_var.set(title)
        self.page_subtitle_var.set(sub)

        for k, (row, indicator, btn) in self.nav_buttons.items():
            if k == key:
                row.configure(bg=PALETTE["sidebar_active"])
                indicator.configure(bg=PALETTE["accent_cyan"])
                btn.configure(bg=PALETTE["sidebar_active"], fg="#ffffff", font=("Segoe UI", 10, "bold"))
            else:
                row.configure(bg=PALETTE["sidebar_bg"])
                indicator.configure(bg=PALETTE["sidebar_bg"])
                btn.configure(bg=PALETTE["sidebar_bg"], fg=PALETTE["sidebar_text"], font=("Segoe UI", 10))

    def _build_topbar(self, parent: tk.Widget) -> None:
        topbar = tk.Frame(
            parent,
            bg="#ffffff",
            highlightbackground=PALETTE["card_border"],
            highlightthickness=1,
            padx=20,
            pady=12,
        )
        topbar.pack(fill="x")

        left = tk.Frame(topbar, bg="#ffffff")
        left.pack(side="left", fill="x", expand=True)
        self.page_title_var = tk.StringVar(value="Executive Dashboard")
        self.page_subtitle_var = tk.StringVar(value="")
        tk.Label(
            left,
            textvariable=self.page_title_var,
            bg="#ffffff",
            fg=PALETTE["text_primary"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            left,
            textvariable=self.page_subtitle_var,
            bg="#ffffff",
            fg=PALETTE["text_muted"],
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        right = tk.Frame(topbar, bg="#ffffff")
        right.pack(side="right")

        self.db_pill_var = tk.StringVar(value="● Local JSON/CSV")
        self.db_pill_lbl = tk.Label(
            right,
            textvariable=self.db_pill_var,
            bg="#fef3c7",
            fg="#92400e",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.db_pill_lbl.pack(side="left", padx=4)
        self.db_pill_lbl.bind("<Button-1>", lambda _e: self._dialog_supabase_config())

        self.pill_status_var = tk.StringVar(value="6 Customers | 8 Accounts")
        tk.Label(
            right,
            textvariable=self.pill_status_var,
            bg="#e0f2fe",
            fg="#0369a1",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=5,
        ).pack(side="left", padx=4)

        self.pill_flag_var = tk.StringVar(value="⚑ 5 Flagged")
        tk.Label(
            right,
            textvariable=self.pill_flag_var,
            bg="#ffe4e6",
            fg="#be123c",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=5,
        ).pack(side="left", padx=4)

        self._make_button(
            right, "↻ Refresh", self.refresh_all_views, bg=PALETTE["slate_btn"], hover_bg=PALETTE["slate_btn_hover"]
        ).pack(side="left", padx=(6, 4))
        self._make_button(
            right, "↺ Seed Demo", self._reset_sample_data, bg=PALETTE["amber"], hover_bg=PALETTE["amber_hover"]
        ).pack(side="left", padx=4)

    # ------------------------------------------------------------------
    # Shared Widgets & Supabase Config Dialog
    # ------------------------------------------------------------------
    def _create_treeview(
        self,
        parent: tk.Widget,
        columns: List[Tuple[str, str, int, str]],
        height: int = 10,
    ) -> ttk.Treeview:
        container = tk.Frame(parent, bg=PALETTE["card_bg"])
        container.pack(fill="both", expand=True)

        col_ids = [c[0] for c in columns]
        tree = ttk.Treeview(container, columns=col_ids, show="headings", height=height)
        for col_id, heading, width, anchor in columns:
            tree.heading(col_id, text=heading)
            tree.column(col_id, width=width, anchor=anchor)  # type: ignore[arg-type]

        tree.tag_configure("even", background=PALETTE["row_even"])
        tree.tag_configure("odd", background=PALETTE["row_odd"])
        tree.tag_configure("flagged", background=PALETTE["row_flag_bg"], foreground=PALETTE["row_flag_fg"])
        tree.tag_configure("reversed", background=PALETTE["row_warn_bg"], foreground=PALETTE["row_warn_fg"])

        vsb = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)

        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure(0, weight=1)
        return tree

    def _run_safely(self, action: Callable[[], Any]) -> None:
        try:
            action()
        except (BankingError, ValueError) as exc:
            messagebox.showerror("Operation Failed", str(exc), parent=self)
        except Exception as exc:
            messagebox.showerror("Unexpected Error", str(exc), parent=self)

    def _dialog_supabase_config(self) -> None:
        dlg = tk.Toplevel(self)
        dlg.title("Supabase Cloud Database Configuration")
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)
        dlg.configure(bg="#ffffff")

        hdr = tk.Frame(dlg, bg=PALETTE["sidebar_bg"], padx=16, pady=12)
        hdr.pack(fill="x")
        tk.Label(hdr, text="Connect to Supabase PostgreSQL", bg=PALETTE["sidebar_bg"], fg="#ffffff", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        tk.Label(hdr, text="Run supabase_schema.sql in Supabase SQL Editor first.", bg=PALETTE["sidebar_bg"], fg=PALETTE["accent_cyan"], font=("Segoe UI", 8)).pack(anchor="w")

        body = tk.Frame(dlg, bg="#ffffff", padx=16, pady=14)
        body.pack(fill="both", expand=True)

        cur_url, cur_key = resolve_supabase_credentials()
        if not cur_url:
            cur_url = "https://blqglhypqeaujvxjarqz.supabase.co"
        url_var = tk.StringVar(value=cur_url)
        key_var = tk.StringVar(value=cur_key)

        tk.Label(body, text="Supabase Project URL:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", pady=5)
        ttk.Entry(body, textvariable=url_var, width=48).grid(row=0, column=1, sticky="ew", pady=5, padx=(8, 0))

        tk.Label(body, text="Supabase Secret / API Key:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w", pady=5)
        ttk.Entry(body, textvariable=key_var, width=48, show="*").grid(row=1, column=1, sticky="ew", pady=5, padx=(8, 0))

        mode_msg = f"Current Backend: {self.service.db_mode.upper()} ({self.service.db.url})"
        tk.Label(body, text=mode_msg, bg="#ffffff", fg=PALETTE["text_muted"], font=("Segoe UI", 8)).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))

        def do_connect(seed_after: bool = False) -> None:
            try:
                old_customers = list(self.service.customers.values())
                old_accounts = self.service.list_accounts()
                old_txs = list(self.service.transactions)

                self.service.connect_supabase(url_var.get(), key_var.get(), save_to_env=True)
                if seed_after:
                    if self.service.customers:
                        counts = self.service.sync_current_data_to_supabase()
                    else:
                        for c in old_customers:
                            self.service.db.upsert_customer(c)
                        for a in old_accounts:
                            self.service.db.upsert_account(a)
                        for tx in old_txs:
                            self.service.db.upsert_transaction(tx)
                        self.service.load_all_data()
                        counts = {
                            "customers": len(self.service.customers),
                            "accounts": len(self.service.account_directory),
                            "transactions": len(self.service.transactions),
                        }
                    messagebox.showinfo(
                        "Synced to Supabase",
                        f"Connected & synced {counts['customers']} customers, {counts['accounts']} accounts, "
                        f"and {counts['transactions']} transactions to Supabase!",
                        parent=dlg,
                    )
                else:
                    messagebox.showinfo("Connected", "Successfully connected to Supabase Cloud!", parent=dlg)
                self.refresh_all_views()
                dlg.destroy()
            except Exception as exc:
                messagebox.showerror("Supabase Connection Error", str(exc), parent=dlg)

        btns = tk.Frame(body, bg="#ffffff")
        btns.grid(row=3, column=0, columnspan=2, sticky="e", pady=(14, 0))
        self._make_button(btns, "Cancel", dlg.destroy, bg=PALETTE["slate_btn"], hover_bg=PALETTE["slate_btn_hover"]).pack(side="left", padx=4)
        self._make_button(btns, "Connect & Save .env", lambda: do_connect(False), bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]).pack(side="left", padx=4)
        self._make_button(btns, "Connect & Push Local Data", lambda: do_connect(True), bg=PALETTE["emerald"], hover_bg=PALETTE["emerald_hover"]).pack(side="left", padx=4)

    def _reset_sample_data(self) -> None:
        target = "Supabase Cloud" if self.service.db_mode == "supabase" else "local data/"
        if messagebox.askyesno(
            "Confirm Seed / Reset",
            f"Seed realistic sample customers, accounts (Savings/Current/FD/MF), and 85 transactions into {target}?",
            parent=self,
        ):
            self._run_safely(lambda: (self.service.seed_sample_data(), self.refresh_all_views()))
            messagebox.showinfo("Seed Complete", f"Sample dataset populated in {target}.", parent=self)

    def refresh_all_views(self) -> None:
        if self.service.db_mode == "supabase":
            self.db_pill_var.set("● Supabase Cloud")
            self.db_pill_lbl.configure(bg="#d1fae5", fg="#065f46")
        else:
            self.db_pill_var.set("● Local Fallback (Click to Connect Supabase)")
            self.db_pill_lbl.configure(bg="#fef3c7", fg="#92400e")

        flagged_count = sum(
            1 for tx in self.service.transactions if tx.status == "Flagged" or tx.flag_reasons
        )
        self.pill_status_var.set(
            f"{len(self.service.customers)} Customers  |  {len(self.service.account_directory)} Accounts  |  {len(self.service.transactions)} Txns"
        )
        self.pill_flag_var.set(f"⚑ {flagged_count} Flagged")

        self._refresh_dashboard_page()
        self._refresh_accounts_tab()
        self._refresh_transactions_tab()
        self._refresh_fraud_tab()
        self._refresh_analytics_tab()

    # ------------------------------------------------------------------
    # Page 1: Executive Dashboard
    # ------------------------------------------------------------------
    def _init_dashboard_page(self) -> None:
        page = self.pages["dashboard"]

        kpi_strip = tk.Frame(page, bg=PALETTE["bg_canvas"])
        kpi_strip.pack(fill="x", pady=(0, 12))

        self.dash_kpis: Dict[str, tk.StringVar] = {}
        card_specs = [
            ("total_balance", "Total Assets Under Mgmt (AUM)", "#059669", "Savings, Current, FD & Mutual Funds"),
            ("total_volume", "Total Transaction Volume", "#2563eb", "Completed & flagged flow"),
            ("mean_amount", "Average Transaction Size", "#7c3aed", "NumPy arithmetic mean"),
            ("flagged_count", "Fraud Alerts Flagged", "#e11d48", "Rule + 3-sigma anomalies"),
        ]
        for idx, (key, title, accent, sub) in enumerate(card_specs):
            card = tk.Frame(
                kpi_strip,
                bg="#ffffff",
                highlightbackground=PALETTE["card_border"],
                highlightthickness=1,
            )
            card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else 6, 0 if idx == 3 else 6))
            kpi_strip.grid_columnconfigure(idx, weight=1)

            tk.Frame(card, bg=accent, height=4).pack(fill="x")
            body = tk.Frame(card, bg="#ffffff", padx=14, pady=12)
            body.pack(fill="both", expand=True)
            tk.Label(body, text=title, bg="#ffffff", fg=PALETTE["text_muted"], font=("Segoe UI", 9, "bold")).pack(anchor="w")
            var = tk.StringVar(value="0")
            self.dash_kpis[key] = var
            tk.Label(body, textvariable=var, bg="#ffffff", fg=PALETTE["text_primary"], font=("Segoe UI", 18, "bold")).pack(anchor="w", pady=(4, 2))
            tk.Label(body, text=sub, bg="#ffffff", fg="#64748b", font=("Segoe UI", 8)).pack(anchor="w")

        mid = tk.Frame(page, bg=PALETTE["bg_canvas"])
        mid.pack(fill="both", expand=True)
        mid.grid_columnconfigure(0, weight=3)
        mid.grid_columnconfigure(1, weight=2)
        mid.grid_rowconfigure(0, weight=1)

        chart_card, chart_inner = self._make_card(mid, "Transaction Volume & Product Mix", "Live Pandas + Matplotlib")
        chart_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.dash_figure = Figure(figsize=(6.2, 4.0), dpi=95, facecolor="#ffffff")
        self.dash_canvas = FigureCanvasTkAgg(self.dash_figure, master=chart_inner)
        self.dash_canvas.get_tk_widget().pack(fill="both", expand=True)

        right_col = tk.Frame(mid, bg=PALETTE["bg_canvas"])
        right_col.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right_col.grid_rowconfigure(0, weight=0)
        right_col.grid_rowconfigure(1, weight=1)
        right_col.grid_columnconfigure(0, weight=1)

        qa_card, qa_inner = self._make_card(right_col, "Quick Actions")
        qa_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        qa_btns = tk.Frame(qa_inner, bg="#ffffff")
        qa_btns.pack(fill="x")
        self._make_button(qa_btns, "+ Customer + A/C", lambda: (self.switch_page("accounts"), self._dialog_create_customer()), bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]).pack(side="left", padx=(0, 6))
        self._make_button(qa_btns, "⇄ Transfer", lambda: (self.switch_page("transactions"), self.tx_type_var.set("Transfer"), self._toggle_tx_account_fields()), bg=PALETTE["emerald"], hover_bg=PALETTE["emerald_hover"]).pack(side="left", padx=6)
        self._make_button(qa_btns, "⚑ Fraud Scan", lambda: (self.switch_page("fraud"), self._run_fraud_scan_ui()), bg=PALETTE["danger"], hover_bg=PALETTE["danger_hover"]).pack(side="left", padx=6)

        feed_card, feed_inner = self._make_card(right_col, "Latest Activity (LIFO Stack)", "Most recent transactions")
        feed_card.grid(row=1, column=0, sticky="nsew")
        self.dash_recent_tree = self._create_treeview(
            feed_inner,
            [
                ("ref", "Ref ID", 130, "w"),
                ("type", "Type", 80, "center"),
                ("amount", "Amount", 90, "e"),
                ("status", "Status", 75, "center"),
            ],
            height=9,
        )

    def _refresh_dashboard_page(self) -> None:
        accounts = self.service.list_accounts()
        total_bal = sum(a.balance for a in accounts)
        df = transactions_to_dataframe(self.service.transactions)
        kpis = overall_numpy_summary(df)

        self.dash_kpis["total_balance"].set(f"{total_bal:,.2f}")
        self.dash_kpis["total_volume"].set(f"{kpis['total_volume']:,.2f}")
        self.dash_kpis["mean_amount"].set(f"{kpis['mean_amount']:,.2f}")
        self.dash_kpis["flagged_count"].set(str(kpis["flagged_count"]))

        self.dash_figure.clear()
        type_df = compare_transaction_types(df)
        ax1 = self.dash_figure.add_subplot(121)
        ax2 = self.dash_figure.add_subplot(122)

        if not type_df.empty:
            palette_map = {"Deposit": "#10b981", "Withdrawal": "#f43f5e", "Transfer": "#3b82f6"}
            colors = [palette_map.get(t, "#64748b") for t in type_df["tx_type"]]
            _wedges, _texts, autotexts = ax1.pie(
                type_df["total_amount"],
                labels=type_df["tx_type"],
                autopct="%1.1f%%",
                startangle=140,
                colors=colors,
                wedgeprops={"width": 0.45, "edgecolor": "white", "linewidth": 2},
                textprops={"fontsize": 8.5},
            )
            for at in autotexts:
                at.set_color("#0f172a")
                at.set_fontweight("bold")
            ax1.set_title("Volume Share by Type", fontsize=10, fontweight="bold", color="#0f172a")

            yearly_df = get_period_statistics(df, "Y")
            bars = ax2.bar(yearly_df["period"].astype(str), yearly_df["total_amount"], color="#2563eb", width=0.52)
            ax2.set_title("Yearly Volume Growth", fontsize=10, fontweight="bold", color="#0f172a")
            ax2.spines["top"].set_visible(False)
            ax2.spines["right"].set_visible(False)
            ax2.grid(axis="y", linestyle="--", alpha=0.35)
            ax2.tick_params(axis="both", labelsize=8.5)
            for bar in bars:
                h = bar.get_height()
                ax2.annotate(
                    f"{h/1000:.0f}k" if h >= 1000 else f"{h:.0f}",
                    xy=(bar.get_x() + bar.get_width() / 2, h),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8,
                    color="#334155",
                )
        else:
            ax1.text(0.5, 0.5, "No Data", ha="center", va="center")

        self.dash_figure.tight_layout()
        self.dash_canvas.draw()

        self.dash_recent_tree.delete(*self.dash_recent_tree.get_children())
        for idx, tx in enumerate(self.service.view_recent_stack(12)):
            tag = "flagged" if tx.status == "Flagged" else ("even" if idx % 2 == 0 else "odd")
            self.dash_recent_tree.insert(
                "",
                "end",
                values=(tx.reference_id, tx.tx_type, f"{tx.amount:,.2f}", tx.status),
                tags=(tag,),
            )

    # ------------------------------------------------------------------
    # Page 2: Customers, Branches & Products (Savings/Current/FD/MF)
    # ------------------------------------------------------------------
    def _init_accounts_page(self) -> None:
        page = self.pages["accounts"]

        search_card, search_inner = self._make_card(page, padding=10)
        search_card.pack(fill="x", pady=(0, 10))
        tk.Label(search_inner, text="Search Customers / Accounts:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
        self.acct_search_var = tk.StringVar()
        self.acct_search_var.trace_add("write", lambda *_a: self._refresh_accounts_tab())
        ttk.Entry(search_inner, textvariable=self.acct_search_var, width=32).pack(side="left")
        tk.Label(search_inner, text="  (Filter by CIF, Name, Phone, Email, Branch, or Account No)", bg="#ffffff", fg=PALETTE["text_muted"], font=("Segoe UI", 8)).pack(side="left")

        paned = ttk.PanedWindow(page, orient="vertical")
        paned.pack(fill="both", expand=True)

        cust_card, cust_inner = self._make_card(paned, "Customer KYC Profiles", "Age 18+ validated • Auto-issues primary Savings/Current A/C")
        paned.add(cust_card, weight=1)

        cust_btn_bar = tk.Frame(cust_inner, bg="#ffffff")
        cust_btn_bar.pack(fill="x", pady=(0, 8))
        self._make_button(cust_btn_bar, "+ New Customer (+ Primary A/C)", self._dialog_create_customer, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]).pack(side="left", padx=(0, 6))
        self._make_button(cust_btn_bar, "✎ Edit Selected", self._dialog_update_customer, bg=PALETTE["slate_btn"], hover_bg=PALETTE["slate_btn_hover"]).pack(side="left", padx=4)
        self._make_button(cust_btn_bar, "✕ Delete Selected", self._delete_selected_customer, bg=PALETTE["danger"], hover_bg=PALETTE["danger_hover"]).pack(side="left", padx=4)

        self.customer_tree = self._create_treeview(
            cust_inner,
            [
                ("customer_id", "Customer ID", 105, "w"),
                ("name", "Full Name", 165, "w"),
                ("phone", "Phone", 100, "w"),
                ("email", "Email", 190, "w"),
                ("branch", "Branch", 70, "center"),
                ("dob", "DOB", 95, "center"),
                ("address", "Address", 250, "w"),
            ],
            height=6,
        )

        acct_card, acct_inner = self._make_card(paned, "Accounts & Investment Products", "Savings, Current, Fixed Deposit (FD) & Mutual Funds")
        paned.add(acct_card, weight=1)

        acct_btn_bar = tk.Frame(acct_inner, bg="#ffffff")
        acct_btn_bar.pack(fill="x", pady=(0, 8))
        self._make_button(acct_btn_bar, "+ Open A/C / Book FD / MF", self._dialog_open_account, bg=PALETTE["emerald"], hover_bg=PALETTE["emerald_hover"]).pack(side="left", padx=(0, 6))
        self._make_button(acct_btn_bar, "ⓘ Balance, ATM & Cheque Info", self._show_selected_balance, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]).pack(side="left", padx=4)
        self._make_button(acct_btn_bar, "⚙ Change Status", self._dialog_change_account_status, bg=PALETTE["amber"], hover_bg=PALETTE["amber_hover"]).pack(side="left", padx=4)

        self.account_tree = self._create_treeview(
            acct_inner,
            [
                ("account_number", "Account Number", 140, "w"),
                ("customer_id", "Customer ID", 100, "w"),
                ("customer_name", "Holder Name", 150, "w"),
                ("account_type", "Product", 95, "center"),
                ("ifsc", "IFSC", 105, "center"),
                ("balance", "Balance", 110, "e"),
                ("rate", "Rate %", 70, "e"),
                ("maturity", "Est. Maturity", 110, "e"),
                ("status", "Status", 80, "center"),
            ],
            height=7,
        )

    def _refresh_accounts_tab(self) -> None:
        q = self.acct_search_var.get().strip().lower() if hasattr(self, "acct_search_var") else ""

        self.customer_tree.delete(*self.customer_tree.get_children())
        cust_idx = 0
        for c in self.service.list_customers():
            blob = f"{c.customer_id} {c.name} {c.phone} {c.email} {c.branch_code} {c.address}".lower()
            if q and q not in blob:
                continue
            tag = "even" if cust_idx % 2 == 0 else "odd"
            cust_idx += 1
            self.customer_tree.insert(
                "", "end", values=(c.customer_id, c.name, c.phone, c.email, c.branch_code, c.dob, c.address), tags=(tag,)
            )

        self.account_tree.delete(*self.account_tree.get_children())
        acct_idx = 0
        for a in self.service.list_accounts():
            cust = self.service.customers.get(a.customer_id)
            cname = cust.name if cust else a.customer_name
            blob = f"{a.account_number} {a.customer_id} {cname} {a.account_type} {a.ifsc_code} {a.status}".lower()
            if q and q not in blob:
                continue
            tag = "flagged" if a.status in {"Frozen", "Closed"} else ("even" if acct_idx % 2 == 0 else "odd")
            acct_idx += 1
            self.account_tree.insert(
                "",
                "end",
                values=(
                    a.account_number,
                    a.customer_id,
                    cname,
                    a.account_type,
                    a.ifsc_code,
                    f"{a.balance:,.2f}",
                    f"{a.interest_rate:.2f}%",
                    f"{a.maturity_amount:,.2f}",
                    a.status,
                ),
                tags=(tag,),
            )

    def _selected_customer_id(self) -> Optional[str]:
        sel = self.customer_tree.selection()
        if not sel:
            messagebox.showinfo("Select Customer", "Please select a customer row first.", parent=self)
            return None
        return str(self.customer_tree.item(sel[0], "values")[0])

    def _selected_account_number(self) -> Optional[str]:
        sel = self.account_tree.selection()
        if not sel:
            messagebox.showinfo("Select Account", "Please select an account row first.", parent=self)
            return None
        return str(self.account_tree.item(sel[0], "values")[0])

    def _open_form_dialog(
        self,
        title: str,
        fields: List[Tuple[str, str, str]],
        on_submit: Callable[[Dict[str, str]], None],
    ) -> None:
        dlg = tk.Toplevel(self)
        dlg.title(title)
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)
        dlg.configure(bg="#ffffff")

        hdr = tk.Frame(dlg, bg=PALETTE["sidebar_bg"], padx=16, pady=10)
        hdr.pack(fill="x")
        tk.Label(hdr, text=title, bg=PALETTE["sidebar_bg"], fg="#ffffff", font=("Segoe UI", 11, "bold")).pack(anchor="w")

        frame = tk.Frame(dlg, bg="#ffffff", padx=16, pady=14)
        frame.pack(fill="both", expand=True)

        vars_map: Dict[str, tk.StringVar] = {}
        for row_idx, (key, label, default_val) in enumerate(fields):
            tk.Label(frame, text=label, bg="#ffffff", fg=PALETTE["text_primary"], font=("Segoe UI", 9, "bold")).grid(
                row=row_idx, column=0, sticky="w", pady=5, padx=(0, 12)
            )
            var = tk.StringVar(value=default_val)
            ttk.Entry(frame, textvariable=var, width=36).grid(row=row_idx, column=1, sticky="ew", pady=5)
            vars_map[key] = var

        def submit() -> None:
            values = {k: v.get().strip() for k, v in vars_map.items()}
            try:
                on_submit(values)
                dlg.destroy()
            except (BankingError, ValueError) as exc:
                messagebox.showerror("Validation Error", str(exc), parent=dlg)

        btn_row = tk.Frame(frame, bg="#ffffff")
        btn_row.grid(row=len(fields), column=0, columnspan=2, pady=(12, 0), sticky="e")
        self._make_button(btn_row, "Cancel", dlg.destroy, bg=PALETTE["slate_btn"], hover_bg=PALETTE["slate_btn_hover"]).pack(side="left", padx=4)
        self._make_button(btn_row, "Save", submit, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]).pack(side="left")

    def _dialog_create_customer(self) -> None:
        def save(vals: Dict[str, str]) -> None:
            res = self.service.create_customer_with_account(
                name=vals["name"],
                phone=vals["phone"],
                email=vals["email"],
                address=vals["address"],
                dob=vals["dob"],
                primary_account_type=vals["primary_type"],
                branch_code=vals["branch_code"],
            )
            cust = res["customer"]
            acct = res["account"]
            self.refresh_all_views()
            messagebox.showinfo(
                "Onboarding Complete",
                f"Created Customer {cust.customer_id} ({cust.name})\n"
                f"Opened {acct.account_type} A/C: {acct.account_number} (IFSC {acct.ifsc_code})\n"
                f"ATM Card: {acct.atm_card_number} (PIN: {acct.atm_pin})\n"
                f"Cheque Book: {acct.cheque_start_no}-{acct.cheque_end_no}",
                parent=self,
            )

        branches_hint = ", ".join(BRANCH_DIRECTORY.keys())
        self._open_form_dialog(
            "Create Customer Profile + Primary Account",
            [
                ("name", "Full Name:", ""),
                ("phone", "10-digit Phone:", ""),
                ("email", "Email:", ""),
                ("address", "Address:", ""),
                ("dob", "DOB (YYYY-MM-DD, 18+):", "1995-01-01"),
                ("branch_code", f"Branch Code ({branches_hint}):", "0402"),
                ("primary_type", "Primary A/C (Savings / Current):", "Savings"),
            ],
            save,
        )

    def _dialog_update_customer(self) -> None:
        cid = self._selected_customer_id()
        if not cid:
            return
        cust = self.service.get_customer(cid)

        def save(vals: Dict[str, str]) -> None:
            self.service.update_customer(cid, vals["name"], vals["phone"], vals["email"], vals["address"])
            self.refresh_all_views()
            messagebox.showinfo("Success", f"Updated Customer {cid}.", parent=self)

        self._open_form_dialog(
            f"Update Customer {cid}",
            [
                ("name", "Full Name:", cust.name),
                ("phone", "10-digit Phone:", cust.phone),
                ("email", "Email:", cust.email),
                ("address", "Address:", cust.address),
            ],
            save,
        )

    def _delete_selected_customer(self) -> None:
        cid = self._selected_customer_id()
        if not cid:
            return
        if messagebox.askyesno("Confirm Delete", f"Delete customer '{cid}'?", parent=self):
            def do_delete() -> None:
                self.service.delete_customer(cid)
                self.refresh_all_views()
                messagebox.showinfo("Deleted", f"Customer '{cid}' deleted.", parent=self)

            self._run_safely(do_delete)

    def _dialog_open_account(self) -> None:
        sel_cid = ""
        sel = self.customer_tree.selection()
        if sel:
            sel_cid = str(self.customer_tree.item(sel[0], "values")[0])

        def save(vals: Dict[str, str]) -> None:
            acct = self.service.create_account(
                customer_id=vals["customer_id"],
                account_type=vals["account_type"],
                initial_deposit=vals["initial_deposit"],
                tenure_months=int(vals["tenure_months"] or 0),
                scheme_name=vals["scheme_name"],
                funding_account_number=vals["funding_account"] or None,
            )
            self.refresh_all_views()
            messagebox.showinfo(
                "Account Created",
                f"Opened {acct.account_type} A/C {acct.account_number} (IFSC {acct.ifsc_code})\n"
                f"Balance: {acct.balance:,.2f} | Est. Maturity: {acct.maturity_amount:,.2f}",
                parent=self,
            )

        self._open_form_dialog(
            "Open Account / Book FD / Mutual Fund",
            [
                ("customer_id", "Customer ID:", sel_cid),
                ("account_type", "Product (Savings / Current / FD / MutualFund):", "Savings"),
                ("initial_deposit", "Amount (Min 1000 Sav / 5000 FD / 500 MF):", "5000"),
                ("tenure_months", "Tenure Months (for FD/MF, e.g. 12):", "12"),
                ("scheme_name", "MF Scheme Name (optional):", ""),
                ("funding_account", "Funding Savings/Current A/C (required for FD/MF):", ""),
            ],
            save,
        )

    def _show_selected_balance(self) -> None:
        acc_no = self._selected_account_number()
        if not acc_no:
            return
        def show() -> None:
            acct = self.service.get_account(acc_no)
            info = self.service.balance_enquiry(acc_no)
            msg = (
                f"Account Number : {info['account_number']}\n"
                f"Product Type   : {info['account_type']}\n"
                f"Branch / IFSC  : {info['branch_code']} / {info['ifsc_code']}\n"
                f"Holder         : {info['customer_name']} ({info['customer_id']})\n"
                f"Status         : {info['status']} | Opened: {info['date_opened']}\n"
                f"Current Balance: {info['balance']:,.2f}\n"
                f"Interest Rate  : {acct.interest_rate:.2f}% | Maturity: {acct.maturity_amount:,.2f} ({acct.maturity_date})\n"
                f"ATM Card / PIN : {acct.atm_card_number or '-'} / {acct.atm_pin or '-'}\n"
                f"Cheque Range   : {info['cheque_range']} (Used: {acct.used_cheques})\n"
                f"History Count  : {info['transaction_count']}"
            )
            messagebox.showinfo(f"Account Details - {acc_no}", msg, parent=self)

        self._run_safely(show)

    def _dialog_change_account_status(self) -> None:
        acc_no = self._selected_account_number()
        if not acc_no:
            return
        acct = self.service.get_account(acc_no)

        def save(vals: Dict[str, str]) -> None:
            updated = self.service.update_account_status(acc_no, vals["status"])
            self.refresh_all_views()
            messagebox.showinfo(
                "Status Updated",
                f"Account {updated.account_number} is now '{updated.status}'.",
                parent=self,
            )

        self._open_form_dialog(
            f"Update Status - {acc_no}",
            [("status", "Status (Active / Frozen / Closed):", acct.status)],
            save,
        )

    # ------------------------------------------------------------------
    # Page 3: Transactions, Channels (ATM / Cheque), Queue, Stack, Ledger
    # ------------------------------------------------------------------
    def _init_transactions_page(self) -> None:
        page = self.pages["transactions"]

        form_card, form_inner = self._make_card(page, "Execute or Queue Transaction", "Supports Branch, ATM Card+PIN, Cheque Leaf, and IMPS/NEFT")
        form_card.pack(fill="x", pady=(0, 10))

        self.tx_type_var = tk.StringVar(value="Deposit")
        self.tx_channel_var = tk.StringVar(value="Branch Cash")
        self.tx_src_var = tk.StringVar()
        self.tx_dst_var = tk.StringVar()
        self.tx_amt_var = tk.StringVar()
        self.tx_ref_var = tk.StringVar()
        self.tx_desc_var = tk.StringVar()
        self.tx_card_var = tk.StringVar()
        self.tx_pin_var = tk.StringVar()
        self.tx_cheque_var = tk.StringVar()

        grid = tk.Frame(form_inner, bg="#ffffff")
        grid.pack(fill="x")

        tk.Label(grid, text="Type:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", padx=4, pady=4)
        type_cb = ttk.Combobox(grid, textvariable=self.tx_type_var, values=["Deposit", "Withdrawal", "Transfer"], state="readonly", width=13)
        type_cb.grid(row=0, column=1, sticky="w", padx=4, pady=4)
        type_cb.bind("<<ComboboxSelected>>", lambda _e: self._toggle_tx_account_fields())

        tk.Label(grid, text="Channel:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=0, column=2, sticky="w", padx=(10, 4), pady=4)
        self.channel_combo = ttk.Combobox(grid, textvariable=self.tx_channel_var, values=["Branch Cash", "Branch Slip", "ATM Card", "Cheque", "IMPS / NEFT"], state="readonly", width=14)
        self.channel_combo.grid(row=0, column=3, sticky="w", padx=4, pady=4)
        self.channel_combo.bind("<<ComboboxSelected>>", lambda _e: self._toggle_tx_account_fields())

        tk.Label(grid, text="Source A/C:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=0, column=4, sticky="w", padx=(10, 4), pady=4)
        self.src_combo = ttk.Combobox(grid, textvariable=self.tx_src_var, width=18)
        self.src_combo.grid(row=0, column=5, sticky="w", padx=4, pady=4)

        tk.Label(grid, text="Destination A/C:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=0, column=6, sticky="w", padx=(10, 4), pady=4)
        self.dst_combo = ttk.Combobox(grid, textvariable=self.tx_dst_var, width=18)
        self.dst_combo.grid(row=0, column=7, sticky="w", padx=4, pady=4)

        tk.Label(grid, text="Amount:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=1, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(grid, textvariable=self.tx_amt_var, width=16).grid(row=1, column=1, sticky="w", padx=4, pady=4)

        tk.Label(grid, text="Ref ID (opt):", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=1, column=2, sticky="w", padx=(10, 4), pady=4)
        ttk.Entry(grid, textvariable=self.tx_ref_var, width=17).grid(row=1, column=3, sticky="w", padx=4, pady=4)

        tk.Label(grid, text="Description:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=1, column=4, sticky="w", padx=(10, 4), pady=4)
        ttk.Entry(grid, textvariable=self.tx_desc_var, width=42).grid(row=1, column=5, columnspan=3, sticky="ew", padx=4, pady=4)

        # Conditional ATM / Cheque verification row
        self.instrument_row = tk.Frame(form_inner, bg="#f8fafc", padx=8, pady=6)
        tk.Label(self.instrument_row, text="ATM Card (16-digit):", bg="#f8fafc", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 4))
        self.card_entry = ttk.Entry(self.instrument_row, textvariable=self.tx_card_var, width=20)
        self.card_entry.pack(side="left", padx=(0, 10))
        tk.Label(self.instrument_row, text="PIN:", bg="#f8fafc", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 4))
        self.pin_entry = ttk.Entry(self.instrument_row, textvariable=self.tx_pin_var, width=8, show="*")
        self.pin_entry.pack(side="left", padx=(0, 14))
        tk.Label(self.instrument_row, text="Cheque Leaf #:", bg="#f8fafc", font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 4))
        self.cheque_entry = ttk.Entry(self.instrument_row, textvariable=self.tx_cheque_var, width=12)
        self.cheque_entry.pack(side="left")

        btn_row = tk.Frame(form_inner, bg="#ffffff")
        btn_row.pack(fill="x", pady=(10, 0))
        self._make_button(btn_row, "▶ Execute Now", self._execute_tx_now, bg=PALETTE["emerald"], hover_bg=PALETTE["emerald_hover"]).pack(side="left", padx=(0, 6))
        self._make_button(btn_row, "+ Add to FIFO Queue", self._enqueue_tx, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]).pack(side="left", padx=4)
        self._make_button(btn_row, "⚙ Process Pending Queue", self._process_queue, bg=PALETTE["slate_btn"], hover_bg=PALETTE["slate_btn_hover"]).pack(side="left", padx=4)
        self._make_button(btn_row, "↶ Undo Last Transaction (Stack)", self._undo_last_tx, bg=PALETTE["amber"], hover_bg=PALETTE["amber_hover"]).pack(side="left", padx=4)

        self._toggle_tx_account_fields()

        bottom = ttk.PanedWindow(page, orient="horizontal")
        bottom.pack(fill="both", expand=True)

        left_pane = ttk.PanedWindow(bottom, orient="vertical")
        bottom.add(left_pane, weight=1)

        q_card, q_inner = self._make_card(left_pane, "Pending Transactions", "FIFO Queue (collections.deque)")
        left_pane.add(q_card, weight=1)
        self.queue_tree = self._create_treeview(
            q_inner,
            [
                ("ref", "Ref ID", 130, "w"),
                ("type", "Type", 85, "center"),
                ("amount", "Amount", 90, "e"),
                ("src", "Source", 115, "w"),
                ("dst", "Destination", 115, "w"),
            ],
            height=5,
        )

        s_card, s_inner = self._make_card(left_pane, "Recent Completed", "LIFO Stack (Undo Target at Top)")
        left_pane.add(s_card, weight=1)
        self.stack_tree = self._create_treeview(
            s_inner,
            [
                ("ref", "Ref ID", 130, "w"),
                ("ts", "Timestamp", 135, "w"),
                ("type", "Type", 85, "center"),
                ("amount", "Amount", 90, "e"),
                ("status", "Status", 80, "center"),
            ],
            height=6,
        )

        h_card, h_inner = self._make_card(bottom, "Account Ledger History", "Per-Account Singly Linked List")
        bottom.add(h_card, weight=1)

        filter_bar = tk.Frame(h_inner, bg="#ffffff")
        filter_bar.pack(fill="x", pady=(0, 8))
        tk.Label(filter_bar, text="Account:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.hist_acct_var = tk.StringVar()
        self.hist_acct_combo = ttk.Combobox(filter_bar, textvariable=self.hist_acct_var, state="readonly", width=20)
        self.hist_acct_combo.pack(side="left", padx=4)
        self.hist_acct_combo.bind("<<ComboboxSelected>>", lambda _e: self._refresh_account_history_view())
        self._make_button(filter_bar, "Load Ledger", self._refresh_account_history_view, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"], pady=4).pack(side="left", padx=6)

        self.history_tree = self._create_treeview(
            h_inner,
            [
                ("ref", "Ref ID", 130, "w"),
                ("ts", "Timestamp", 135, "w"),
                ("type", "Type", 85, "center"),
                ("channel", "Channel", 95, "center"),
                ("amount", "Amount", 90, "e"),
                ("status", "Status", 80, "center"),
                ("desc", "Description", 160, "w"),
            ],
            height=12,
        )

    def _toggle_tx_account_fields(self) -> None:
        tx_type = self.tx_type_var.get()
        if tx_type == "Deposit":
            self.src_combo.configure(state="disabled")
            self.dst_combo.configure(state="normal")
            self.instrument_row.pack_forget()
        elif tx_type == "Withdrawal":
            self.src_combo.configure(state="normal")
            self.dst_combo.configure(state="disabled")
            if self.tx_channel_var.get() in {"ATM Card", "Cheque"}:
                self.instrument_row.pack(fill="x", pady=(6, 0))
            else:
                self.instrument_row.pack_forget()
        else:
            self.src_combo.configure(state="normal")
            self.dst_combo.configure(state="normal")
            self.instrument_row.pack_forget()

    def _refresh_transactions_tab(self) -> None:
        acct_numbers = [a.account_number for a in self.service.list_accounts()]
        self.src_combo["values"] = acct_numbers
        self.dst_combo["values"] = acct_numbers
        self.hist_acct_combo["values"] = acct_numbers
        if acct_numbers and not self.hist_acct_var.get():
            self.hist_acct_var.set(acct_numbers[0])

        self.queue_tree.delete(*self.queue_tree.get_children())
        for idx, item in enumerate(self.service.pending_queue.list_pending()):
            self.queue_tree.insert(
                "",
                "end",
                values=(
                    item["reference_id"],
                    item["tx_type"],
                    f"{item['amount']:,.2f}",
                    item["source_account"] or "-",
                    item["destination_account"] or "-",
                ),
                tags=("even" if idx % 2 == 0 else "odd",),
            )

        self.stack_tree.delete(*self.stack_tree.get_children())
        for idx, tx in enumerate(self.service.view_recent_stack(15)):
            tag = "flagged" if tx.status == "Flagged" else ("reversed" if tx.status == "Reversed" else ("even" if idx % 2 == 0 else "odd"))
            self.stack_tree.insert(
                "",
                "end",
                values=(tx.reference_id, tx.timestamp, tx.tx_type, f"{tx.amount:,.2f}", tx.status),
                tags=(tag,),
            )

        self._refresh_account_history_view()

    def _refresh_account_history_view(self) -> None:
        self.history_tree.delete(*self.history_tree.get_children())
        acc_no = self.hist_acct_var.get().strip()
        if not acc_no or not self.service.account_directory.exists(acc_no):
            return
        for idx, tx in enumerate(self.service.get_account_history(acc_no)):
            tag = "flagged" if tx.status == "Flagged" else ("reversed" if tx.status == "Reversed" else ("even" if idx % 2 == 0 else "odd"))
            self.history_tree.insert(
                "",
                "end",
                values=(tx.reference_id, tx.timestamp, tx.tx_type, tx.channel, f"{tx.amount:,.2f}", tx.status, tx.description),
                tags=(tag,),
            )

    def _enqueue_tx(self) -> None:
        def do_enqueue() -> None:
            payload = self.service.enqueue_transaction(
                tx_type=self.tx_type_var.get(),
                amount=self.tx_amt_var.get(),
                source_account=self.tx_src_var.get() or None,
                destination_account=self.tx_dst_var.get() or None,
                reference_id=self.tx_ref_var.get() or None,
                description=self.tx_desc_var.get(),
                channel=self.tx_channel_var.get(),
                atm_card_number=self.tx_card_var.get(),
                atm_pin=self.tx_pin_var.get(),
                cheque_number=self.tx_cheque_var.get(),
            )
            self.tx_amt_var.set("")
            self.tx_ref_var.set("")
            self.tx_desc_var.set("")
            self.refresh_all_views()
            messagebox.showinfo(
                "Queued (FIFO)",
                f"Queued {payload['tx_type']} {payload['reference_id']} for {payload['amount']:,.2f}.",
                parent=self,
            )

        self._run_safely(do_enqueue)

    def _process_queue(self) -> None:
        def do_process() -> None:
            if self.service.pending_queue.is_empty():
                messagebox.showinfo("Queue Empty", "No pending transactions in the queue.", parent=self)
                return
            processed = self.service.process_pending_queue()
            self.refresh_all_views()
            flagged = [t for t in processed if t.status == "Flagged"]
            msg = f"Processed {len(processed)} queued transaction(s) in FIFO order."
            if flagged:
                msg += f"\nWarning: {len(flagged)} transaction(s) flagged for review!"
            messagebox.showinfo("Queue Processed", msg, parent=self)

        self._run_safely(do_process)
        self.refresh_all_views()

    def _execute_tx_now(self) -> None:
        def do_exec() -> None:
            tx_type = self.tx_type_var.get()
            amt = self.tx_amt_var.get()
            ref = self.tx_ref_var.get() or None
            desc = self.tx_desc_var.get()
            chan = self.tx_channel_var.get()
            if tx_type == "Deposit":
                tx = self.service.deposit(self.tx_dst_var.get(), amt, ref, desc, channel=chan)
            elif tx_type == "Withdrawal":
                tx = self.service.withdrawal(
                    self.tx_src_var.get(),
                    amt,
                    ref,
                    desc,
                    channel=chan,
                    atm_card_number=self.tx_card_var.get(),
                    atm_pin=self.tx_pin_var.get(),
                    cheque_number=self.tx_cheque_var.get(),
                )
            else:
                tx = self.service.transfer(self.tx_src_var.get(), self.tx_dst_var.get(), amt, ref, desc, channel=chan)

            self.tx_amt_var.set("")
            self.tx_ref_var.set("")
            self.tx_desc_var.set("")
            self.refresh_all_views()
            msg = f"{tx.tx_type} via {tx.channel} ({tx.reference_id}) completed ({tx.amount:,.2f}). Status: {tx.status}"
            if tx.flag_reasons:
                msg += "\n\nFraud Flags:\n- " + "\n- ".join(tx.flag_reasons)
            messagebox.showinfo("Transaction Result", msg, parent=self)

        self._run_safely(do_exec)
        self.refresh_all_views()

    def _undo_last_tx(self) -> None:
        def do_undo() -> None:
            undone = self.service.undo_last_transaction()
            self.refresh_all_views()
            messagebox.showinfo(
                "Undo Complete",
                f"Reversed {undone.tx_type} {undone.reference_id} ({undone.amount:,.2f}).",
                parent=self,
            )

        self._run_safely(do_undo)

    # ------------------------------------------------------------------
    # Page 4: Fraud Detection
    # ------------------------------------------------------------------
    def _init_fraud_page(self) -> None:
        page = self.pages["fraud"]

        top_card, top_inner = self._make_card(page, "Suspicious Transaction Monitor", "5 Rules + NumPy 3-Sigma Z-Score")
        top_card.pack(fill="both", expand=True)

        bar = tk.Frame(top_inner, bg="#ffffff")
        bar.pack(fill="x", pady=(0, 10))
        self._make_button(bar, "⚑ Run Full Fraud Scan", self._run_fraud_scan_ui, bg=PALETTE["danger"], hover_bg=PALETTE["danger_hover"]).pack(side="left")
        self.fraud_summary_var = tk.StringVar(value="")
        tk.Label(bar, textvariable=self.fraud_summary_var, bg="#ffffff", fg="#9f1239", font=("Segoe UI", 10, "bold")).pack(side="left", padx=14)

        self.fraud_tree = self._create_treeview(
            top_inner,
            [
                ("ref", "Ref ID", 135, "w"),
                ("ts", "Timestamp", 140, "w"),
                ("type", "Type", 90, "center"),
                ("amount", "Amount", 100, "e"),
                ("src", "Source", 115, "w"),
                ("dst", "Destination", 115, "w"),
                ("reasons", "Flag Reasons", 470, "w"),
            ],
            height=13,
        )
        self.fraud_tree.bind("<<TreeviewSelect>>", self._on_fraud_select)

        detail_card, detail_inner = self._make_card(page, "Selected Alert Details", padding=10)
        detail_card.pack(fill="x", pady=(10, 0))
        self.fraud_detail_var = tk.StringVar(value="Select a flagged row above to inspect detailed trigger reasons.")
        tk.Label(
            detail_inner,
            textvariable=self.fraud_detail_var,
            bg="#ffffff",
            fg=PALETTE["text_primary"],
            justify="left",
            font=("Consolas", 9),
        ).pack(anchor="w")

    def _on_fraud_select(self, _event: Any) -> None:
        sel = self.fraud_tree.selection()
        if not sel:
            return
        vals = self.fraud_tree.item(sel[0], "values")
        self.fraud_detail_var.set(
            f"Reference: {vals[0]}  |  Time: {vals[1]}  |  Type: {vals[2]}  |  Amount: {vals[3]}\n"
            f"Accounts : {vals[4]} -> {vals[5]}\n"
            f"Triggers : {vals[6]}"
        )

    def _refresh_fraud_tab(self) -> None:
        self.fraud_tree.delete(*self.fraud_tree.get_children())
        flagged = [
            tx for tx in self.service.transactions if tx.status == "Flagged" or tx.flag_reasons
        ]
        self.fraud_summary_var.set(
            f"{len(flagged)} suspicious transaction(s) flagged out of {len(self.service.transactions)} records"
        )
        for tx in flagged:
            self.fraud_tree.insert(
                "",
                "end",
                values=(
                    tx.reference_id,
                    tx.timestamp,
                    tx.tx_type,
                    f"{tx.amount:,.2f}",
                    tx.source_account or "-",
                    tx.destination_account or "-",
                    " | ".join(tx.flag_reasons),
                ),
                tags=("flagged",),
            )

    def _run_fraud_scan_ui(self) -> None:
        def scan() -> None:
            flagged = self.service.run_fraud_scan()
            self.refresh_all_views()
            messagebox.showinfo(
                "Fraud Scan Complete",
                f"Detected {len(flagged)} suspicious transaction(s).",
                parent=self,
            )

        self._run_safely(scan)

    # ------------------------------------------------------------------
    # Page 5: Pandas / NumPy Analytics & Charts
    # ------------------------------------------------------------------
    def _init_analytics_page(self) -> None:
        page = self.pages["analytics"]

        ctrl_card, ctrl_inner = self._make_card(page, padding=10)
        ctrl_card.pack(fill="x", pady=(0, 10))

        tk.Label(ctrl_inner, text="Period Grouping:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.period_var = tk.StringVar(value="M")
        period_cb = ttk.Combobox(ctrl_inner, textvariable=self.period_var, values=["D", "M", "Y"], state="readonly", width=6)
        period_cb.pack(side="left", padx=4)
        period_cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_analytics_tab())

        tk.Label(ctrl_inner, text="Table View:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(18, 6))
        self.table_mode_var = tk.StringVar(value="Period Statistics")
        mode_cb = ttk.Combobox(
            ctrl_inner,
            textvariable=self.table_mode_var,
            values=["Period Statistics", "Transaction Type Comparison", "Top Accounts by Volume"],
            state="readonly",
            width=28,
        )
        mode_cb.pack(side="left", padx=4)
        mode_cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_analytics_tab())

        self.kpi_frame = tk.Frame(page, bg=PALETTE["bg_canvas"])
        self.kpi_frame.pack(fill="x", pady=(0, 10))
        self.kpi_vars: Dict[str, tk.StringVar] = {}
        kpi_defs = [
            ("total_volume", "Total Volume", "#2563eb"),
            ("mean_amount", "Mean Amount", "#059669"),
            ("median_amount", "Median Amount", "#0891b2"),
            ("std_amount", "Std Deviation", "#7c3aed"),
            ("max_amount", "Max Amount", "#d97706"),
            ("p95_amount", "95th Percentile", "#e11d48"),
        ]
        for idx, (key, title, accent) in enumerate(kpi_defs):
            card = tk.Frame(
                self.kpi_frame,
                bg="#ffffff",
                highlightbackground=PALETTE["card_border"],
                highlightthickness=1,
            )
            card.grid(row=0, column=idx, sticky="nsew", padx=4)
            self.kpi_frame.grid_columnconfigure(idx, weight=1)
            tk.Frame(card, bg=accent, height=3).pack(fill="x")
            inner = tk.Frame(card, bg="#ffffff", padx=10, pady=8)
            inner.pack(fill="both", expand=True)
            tk.Label(inner, text=title, bg="#ffffff", fg=PALETTE["text_muted"], font=("Segoe UI", 8, "bold")).pack(anchor="w")
            var = tk.StringVar(value="0.00")
            self.kpi_vars[key] = var
            tk.Label(inner, textvariable=var, bg="#ffffff", fg=PALETTE["text_primary"], font=("Segoe UI", 12, "bold")).pack(anchor="w")

        charts_card, charts_inner = self._make_card(page, "Visual Financial Breakdown", "Matplotlib + Pandas")
        charts_card.pack(fill="both", expand=True, pady=(0, 10))
        self.analytics_figure = Figure(figsize=(10.5, 3.2), dpi=95, facecolor="#ffffff")
        self.analytics_canvas = FigureCanvasTkAgg(self.analytics_figure, master=charts_inner)
        self.analytics_canvas.get_tk_widget().pack(fill="both", expand=True)

        table_card, table_inner = self._make_card(page, "Detailed Metrics Table")
        table_card.pack(fill="both", expand=True)
        self.analytics_tree = self._create_treeview(
            table_inner,
            [
                ("c1", "Col 1", 140, "w"),
                ("c2", "Col 2", 110, "e"),
                ("c3", "Col 3", 120, "e"),
                ("c4", "Col 4", 120, "e"),
                ("c5", "Col 5", 120, "e"),
                ("c6", "Col 6", 120, "e"),
                ("c7", "Col 7", 120, "e"),
            ],
            height=6,
        )

    def _refresh_analytics_tab(self) -> None:
        df = transactions_to_dataframe(self.service.transactions)
        kpis = overall_numpy_summary(df)
        for key, var in self.kpi_vars.items():
            var.set(f"{kpis[key]:,.2f}")

        period_code = self.period_var.get() or "M"
        period_df = get_period_statistics(df, period=period_code)
        scoped_df, scope_label = filter_df_for_period_scope(df, period=period_code)
        type_df = compare_transaction_types(scoped_df)
        top_df = top_accounts_by_volume(scoped_df, top_n=8)

        self.analytics_figure.clear()
        ax1 = self.analytics_figure.add_subplot(131)
        ax2 = self.analytics_figure.add_subplot(132)
        ax3 = self.analytics_figure.add_subplot(133)

        for ax in (ax1, ax2, ax3):
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.grid(axis="y", linestyle="--", alpha=0.35)

        if not period_df.empty:
            plot_df = period_df.tail(20) if period_code == "D" else period_df
            labels = plot_df["period"].astype(str).tolist()
            x_pos = list(range(len(labels)))
            ax1.bar(x_pos, plot_df["total_amount"], color="#2563eb")
            p_name = {"D": "Daily", "M": "Monthly", "Y": "Yearly"}.get(period_code, "Monthly")
            ax1.set_title(f"{p_name} Volume", fontsize=9.5, fontweight="bold")
            step = max(1, (len(labels) + 5) // 6)
            tick_idx = x_pos[::step]
            ax1.set_xticks(tick_idx)
            ax1.set_xticklabels([labels[i] for i in tick_idx], rotation=35, ha="right", fontsize=7.5)
            ax1.tick_params(axis="y", labelsize=8)

        if not type_df.empty:
            colors = ["#10b981", "#f43f5e", "#3b82f6"][: len(type_df)]
            ax2.bar(type_df["tx_type"], type_df["total_amount"], color=colors, width=0.52)
            ax2.set_title(f"Type Comparison ({scope_label})", fontsize=9.5, fontweight="bold")
            ax2.tick_params(axis="both", labelsize=8)

        if not top_df.empty:
            top5 = top_df.head(5).iloc[::-1]
            ax3.barh(top5["account_number"], top5["total_volume"], color="#7c3aed", height=0.55)
            ax3.set_title(f"Top 5 Accounts ({scope_label})", fontsize=9.5, fontweight="bold")
            ax3.grid(axis="x", linestyle="--", alpha=0.35)
            ax3.grid(axis="y", visible=False)
            ax3.tick_params(axis="both", labelsize=8)

        self.analytics_figure.tight_layout(pad=1.6)
        self.analytics_canvas.draw()

        mode = self.table_mode_var.get()
        if mode == "Transaction Type Comparison":
            target_df = type_df
        elif mode == "Top Accounts by Volume":
            target_df = top_df
        else:
            target_df = period_df

        self.analytics_tree.delete(*self.analytics_tree.get_children())
        cols = list(target_df.columns)
        for i in range(7):
            col_id = f"c{i + 1}"
            if i < len(cols):
                self.analytics_tree.heading(col_id, text=cols[i].replace("_", " ").title())
                self.analytics_tree.column(col_id, width=130, stretch=True)
            else:
                self.analytics_tree.heading(col_id, text="")
                self.analytics_tree.column(col_id, width=30, stretch=False)

        for idx, (_, row) in enumerate(target_df.iterrows()):
            vals = [row[c] for c in cols] + [""] * (7 - len(cols))
            self.analytics_tree.insert("", "end", values=vals, tags=("even" if idx % 2 == 0 else "odd",))

    # ------------------------------------------------------------------
    # Page 6: Ethical Web Scraper & Reports
    # ------------------------------------------------------------------
    def _init_reports_page(self) -> None:
        page = self.pages["reports"]

        paned = ttk.PanedWindow(page, orient="horizontal")
        paned.pack(fill="both", expand=True)

        web_card, web_inner = self._make_card(paned, "Live Market Exchange Rates", "Ethical Scraper (robots.txt + Fallback)")
        paned.add(web_card, weight=1)

        web_top = tk.Frame(web_inner, bg="#ffffff")
        web_top.pack(fill="x", pady=(0, 8))
        self._make_button(web_top, "🌐 Fetch Exchange Rates", self._fetch_rates_ui, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]).pack(side="left")

        self.rates_source_var = tk.StringVar(value="Click 'Fetch Exchange Rates' to load ECB / fallback currency table.")
        tk.Label(web_inner, textvariable=self.rates_source_var, bg="#ffffff", fg=PALETTE["text_muted"], wraplength=420, justify="left").pack(anchor="w", pady=(0, 8))

        self.rates_tree = self._create_treeview(
            web_inner,
            [
                ("code", "Code", 65, "center"),
                ("name", "Currency Name", 170, "w"),
                ("rate", "Per 1 EUR", 95, "e"),
                ("inr", "1 Unit in INR (₹)", 115, "e"),
            ],
            height=15,
        )

        rep_card, rep_inner = self._make_card(paned, "Reports & Exports", "CSV, TXT, PDF Statements & PNG Charts")
        paned.add(rep_card, weight=1)

        form = tk.Frame(rep_inner, bg="#ffffff")
        form.pack(fill="x", pady=(0, 8))

        first_acct = self.service.list_accounts()[0].account_number if self.service.list_accounts() else "04021000000001"
        self.rep_acct_var = tk.StringVar(value=first_acct)
        self.rep_start_var = tk.StringVar(value="2024-01-01")
        self.rep_end_var = tk.StringVar(value="2026-12-31")

        tk.Label(form, text="Account:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=0, column=0, sticky="w", padx=3, pady=3)
        ttk.Entry(form, textvariable=self.rep_acct_var, width=18).grid(row=0, column=1, sticky="w", padx=3, pady=3)
        tk.Label(form, text="From:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=0, column=2, sticky="w", padx=3, pady=3)
        ttk.Entry(form, textvariable=self.rep_start_var, width=12).grid(row=0, column=3, sticky="w", padx=3, pady=3)
        tk.Label(form, text="To:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(row=0, column=4, sticky="w", padx=3, pady=3)
        ttk.Entry(form, textvariable=self.rep_end_var, width=12).grid(row=0, column=5, sticky="w", padx=3, pady=3)

        btn_bar = tk.Frame(rep_inner, bg="#ffffff")
        btn_bar.pack(fill="x", pady=(0, 10))
        self._make_button(btn_bar, "📄 Statement (CSV/TXT/PDF)", self._export_statement_ui, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]).pack(side="left", padx=(0, 4))
        self._make_button(btn_bar, "📊 Summary + Charts", self._export_summary_ui, bg=PALETTE["emerald"], hover_bg=PALETTE["emerald_hover"]).pack(side="left", padx=4)
        self._make_button(btn_bar, "⚑ Fraud Report", self._export_fraud_ui, bg=PALETTE["danger"], hover_bg=PALETTE["danger_hover"]).pack(side="left", padx=4)
        self._make_button(btn_bar, "📂 Open Folder", self._open_reports_folder, bg=PALETTE["slate_btn"], hover_bg=PALETTE["slate_btn_hover"]).pack(side="left", padx=4)

        preview_wrap = tk.Frame(rep_inner, bg="#0f172a", padx=6, pady=6)
        preview_wrap.pack(fill="both", expand=True)
        self.report_preview = tk.Text(
            preview_wrap,
            wrap="none",
            font=("Consolas", 9),
            bg="#0f172a",
            fg="#e2e8f0",
            insertbackground="#38bdf8",
            relief="flat",
            height=18,
        )
        ysb = ttk.Scrollbar(preview_wrap, orient="vertical", command=self.report_preview.yview)
        self.report_preview.configure(yscrollcommand=ysb.set)
        self.report_preview.pack(side="left", fill="both", expand=True)
        ysb.pack(side="right", fill="y")

    def _fetch_rates_ui(self) -> None:
        def load() -> None:
            payload = fetch_financial_rates()
            self.rates_source_var.set(
                f"Source: {payload.get('source')} | Updated: {payload.get('fetched_at')}"
            )
            self.rates_tree.delete(*self.rates_tree.get_children())
            for idx, item in enumerate(payload.get("rates", [])):
                inr_val = float(item.get("inr_value", 0.0))
                self.rates_tree.insert(
                    "",
                    "end",
                    values=(
                        item["currency"],
                        item["name"],
                        f"{float(item['rate_per_eur']):.4f}",
                        f"₹{inr_val:,.2f}",
                    ),
                    tags=("even" if idx % 2 == 0 else "odd",),
                )

        self._run_safely(load)

    def _set_preview_text(self, text: str) -> None:
        self.report_preview.delete("1.0", tk.END)
        self.report_preview.insert("1.0", text)

    def _export_statement_ui(self) -> None:
        def run() -> None:
            res = self.reporter.generate_account_statement(
                self.service,
                self.rep_acct_var.get(),
                self.rep_start_var.get(),
                self.rep_end_var.get(),
                export_pdf=True,
            )
            self._set_preview_text(res["preview"])
            files_list = "\n".join(f"{k.upper()}: {v}" for k, v in res["files"].items())
            messagebox.showinfo("Statement Exported", f"Generated files:\n{files_list}", parent=self)

        self._run_safely(run)

    def _export_summary_ui(self) -> None:
        def run() -> None:
            res = self.reporter.generate_financial_summary_report(
                self.service, period=self.period_var.get() or "M", include_charts=True
            )
            self._set_preview_text(res["preview"])
            files_list = "\n".join(f"{k}: {v}" for k, v in res["files"].items())
            messagebox.showinfo("Summary Exported", f"Generated files:\n{files_list}", parent=self)

        self._run_safely(run)

    def _export_fraud_ui(self) -> None:
        def run() -> None:
            res = self.reporter.generate_suspicious_report(self.service)
            self._set_preview_text(res["preview"])
            self.refresh_all_views()
            files_list = "\n".join(f"{k.upper()}: {v}" for k, v in res["files"].items())
            messagebox.showinfo("Fraud Report Exported", f"Generated files:\n{files_list}", parent=self)

        self._run_safely(run)

    def _open_reports_folder(self) -> None:
        path = os.path.abspath(self.reporter.reports_dir)
        os.makedirs(path, exist_ok=True)
        try:
            os.startfile(path)  # type: ignore[attr-defined]
        except Exception as exc:
            messagebox.showinfo("Reports Folder", f"Reports are saved in:\n{path}\n({exc})", parent=self)


def main() -> None:
    """Launch the modernized Tkinter Desktop GUI application."""
    app = BankingDesktopApp()
    app.mainloop()


if __name__ == "__main__":
    main()
