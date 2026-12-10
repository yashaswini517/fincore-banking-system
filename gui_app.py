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
        # Initialize main Tk window and configure base dimensions/theme
        super().__init__()
        self.title("FinVault Core | Banking, Fraud Shield & Supabase Analytics")
        self.geometry("1340x840")
        self.minsize(1120, 720)
        self.configure(bg=PALETTE["bg_canvas"])

        # Connect to Supabase if configured, falling back to local JSON/CSV storage
        try:
            self.service = BankingService(data_dir="data")
        except DataStorageError as storage_exc:
            messagebox.showwarning(
                "Supabase Connection Warning",
                f"Could not connect to Supabase:\n{storage_exc}\n\nStarting in Local JSON/CSV mode. "
                "Click 'Configure Supabase' in the sidebar to reconnect.",
                parent=self,
            )
            self.service = BankingService(data_dir="data", db=LocalFileBankingDatabase(data_dir="data"))
        self.reporter = ReportGenerator(reports_dir=os.path.join("data", "reports"))

        self.active_page_key = "dashboard"
        self.nav_buttons: Dict[str, Tuple[tk.Frame, tk.Frame, tk.Button]] = {}
        self.pages: Dict[str, tk.Frame] = {}

        # Build UI shell and load initial data across all tabs
        self._configure_ttk_styles()
        self._build_layout()
        self.switch_page("dashboard")
        self.refresh_all_views()

    # ------------------------------------------------------------------
    # Theme & Layout Scaffolding
    # ------------------------------------------------------------------
    def _configure_ttk_styles(self) -> None:
        # Configure ttk widget styles and Treeview row colors/selection states
        ttk_style = ttk.Style(self)
        if "clam" in ttk_style.theme_names():
            ttk_style.theme_use("clam")

        ttk_style.configure("TFrame", background=PALETTE["bg_canvas"])
        ttk_style.configure("Card.TFrame", background=PALETTE["card_bg"])
        ttk_style.configure(
            "TLabel",
            background=PALETTE["card_bg"],
            foreground=PALETTE["text_primary"],
            font=("Segoe UI", 9),
        )
        ttk_style.configure(
            "Treeview",
            background="#ffffff",
            fieldbackground="#ffffff",
            foreground=PALETTE["text_primary"],
            rowheight=28,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        ttk_style.configure(
            "Treeview.Heading",
            background="#e2e8f0",
            foreground="#0f172a",
            relief="flat",
            padding=(8, 6),
            font=("Segoe UI", 9, "bold"),
        )
        ttk_style.map(
            "Treeview",
            background=[("selected", "#dbeafe")],
            foreground=[("selected", "#1e3a8a")],
        )
        ttk_style.configure("TCombobox", padding=4, font=("Segoe UI", 9))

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
        # Create a flat styled Tk button with hover color transitions
        action_btn = tk.Button(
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
        action_btn.bind("<Enter>", lambda _evt: action_btn.configure(bg=hover_bg))
        action_btn.bind("<Leave>", lambda _evt: action_btn.configure(bg=bg))
        return action_btn

    def _make_card(
        self,
        parent: tk.Widget,
        title: Optional[str] = None,
        subtitle: Optional[str] = None,
        padding: int = 14,
    ) -> Tuple[tk.Frame, tk.Frame]:
        # Create a bordered card container with optional header title and subtitle
        card_outer = tk.Frame(
            parent,
            bg=PALETTE["card_bg"],
            highlightbackground=PALETTE["card_border"],
            highlightthickness=1,
            bd=0,
        )
        card_inner = tk.Frame(card_outer, bg=PALETTE["card_bg"], padx=padding, pady=padding)
        card_inner.pack(fill="both", expand=True)

        if title:
            header_row = tk.Frame(card_inner, bg=PALETTE["card_bg"])
            header_row.pack(fill="x", pady=(0, 8))
            tk.Label(
                header_row,
                text=title,
                bg=PALETTE["card_bg"],
                fg=PALETTE["text_primary"],
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left")
            if subtitle:
                tk.Label(
                    header_row,
                    text=f"  •  {subtitle}",
                    bg=PALETTE["card_bg"],
                    fg=PALETTE["text_muted"],
                    font=("Segoe UI", 9),
                ).pack(side="left", pady=(2, 0))
        return card_outer, card_inner

    def _build_layout(self) -> None:
        # Build left navigation sidebar, top status bar, and stacked page frames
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

        # Register all application views in a single stacked grid
        for page_key in ["dashboard", "accounts", "transactions", "fraud", "analytics", "reports"]:
            page_frame = tk.Frame(self.page_container, bg=PALETTE["bg_canvas"])
            page_frame.grid(row=0, column=0, sticky="nsew")
            self.pages[page_key] = page_frame

        self._init_dashboard_page()
        self._init_accounts_page()
        self._init_transactions_page()
        self._init_fraud_page()
        self._init_analytics_page()
        self._init_reports_page()

    def _build_sidebar(self) -> None:
        # Render branding header, page navigation buttons, and stack/Supabase footer
        brand_frame = tk.Frame(self.sidebar, bg=PALETTE["sidebar_bg"], padx=16, pady=18)
        brand_frame.pack(fill="x")

        brand_logo = tk.Canvas(
            brand_frame, width=38, height=38, bg=PALETTE["sidebar_bg"], highlightthickness=0
        )
        brand_logo.pack(side="left", padx=(0, 10))
        brand_logo.create_oval(2, 2, 36, 36, fill="#1d4ed8", outline="#38bdf8", width=2)
        brand_logo.create_text(19, 19, text="FV", fill="#ffffff", font=("Segoe UI", 12, "bold"))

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

        # Build each sidebar navigation row with an active accent indicator bar
        for nav_key, nav_label in nav_items:
            nav_row = tk.Frame(self.sidebar, bg=PALETTE["sidebar_bg"])
            nav_row.pack(fill="x", padx=10, pady=2)

            active_bar = tk.Frame(nav_row, bg=PALETTE["sidebar_bg"], width=4)
            active_bar.pack(side="left", fill="y")

            nav_btn = tk.Button(
                nav_row,
                text=nav_label,
                anchor="w",
                command=lambda k=nav_key: self.switch_page(k),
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
            nav_btn.pack(side="left", fill="x", expand=True)
            nav_btn.bind("<Enter>", lambda _evt, k=nav_key: self._on_nav_hover(k, True))
            nav_btn.bind("<Leave>", lambda _evt, k=nav_key: self._on_nav_hover(k, False))
            self.nav_buttons[nav_key] = (nav_row, active_bar, nav_btn)

        sidebar_footer = tk.Frame(self.sidebar, bg="#111c33", padx=12, pady=12)
        sidebar_footer.pack(side="bottom", fill="x", padx=12, pady=14)
        tk.Label(
            sidebar_footer,
            text="CONNECTED STACK",
            bg="#111c33",
            fg=PALETTE["accent_cyan"],
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w")
        tk.Label(
            sidebar_footer,
            text="• Supabase Cloud / Local Fallback\n• Branch IFSC + ATM/Cheque\n• Savings, Current, FD, MutualFund\n• Queue, Stack, Linked List, HashMap",
            bg="#111c33",
            fg="#94a3b8",
            justify="left",
            font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(4, 8))
        self._make_button(
            sidebar_footer,
            "⚙ Configure Supabase",
            self._dialog_supabase_config,
            bg="#1d4ed8",
            hover_bg="#2563eb",
            padx=8,
            pady=5,
        ).pack(fill="x")

    def _on_nav_hover(self, key: str, entering: bool) -> None:
        # Highlight inactive navigation items on mouse hover
        if key == self.active_page_key:
            return
        _row, _ind, nav_btn = self.nav_buttons[key]
        nav_btn.configure(bg=PALETTE["sidebar_hover"] if entering else PALETTE["sidebar_bg"])

    def switch_page(self, key: str) -> None:
        # Bring selected page frame to the front and update header/navigation states
        self.active_page_key = key
        self.pages[key].tkraise()

        page_meta = {
            "dashboard": ("Executive Dashboard", "Assets Under Management, product mix, and real-time activity"),
            "accounts": ("Customers, Branches & Products", "KYC onboarding, Savings/Current/FD/MutualFund & ATM/Cheque details"),
            "transactions": ("Transactions, ATM & Cheque", "Branch/ATM/Cheque withdrawals, FIFO Queue, LIFO Stack Undo & Ledger"),
            "fraud": ("Fraud Shield & Anomaly Monitor", "5-rule + NumPy 3-sigma suspicious activity scanner"),
            "analytics": ("Financial Analytics & Charts", "Pandas & NumPy daily, monthly, and yearly statistical insights"),
            "reports": ("Market Exchange Rates & Exports", "Ethical ECB web scraper, PDF/CSV/TXT statements, and PNG charts"),
        }
        header_title, header_subtitle = page_meta[key]
        self.page_title_var.set(header_title)
        self.page_subtitle_var.set(header_subtitle)

        for nav_key, (nav_row, active_bar, nav_btn) in self.nav_buttons.items():
            if nav_key == key:
                nav_row.configure(bg=PALETTE["sidebar_active"])
                active_bar.configure(bg=PALETTE["accent_cyan"])
                nav_btn.configure(bg=PALETTE["sidebar_active"], fg="#ffffff", font=("Segoe UI", 10, "bold"))
            else:
                nav_row.configure(bg=PALETTE["sidebar_bg"])
                active_bar.configure(bg=PALETTE["sidebar_bg"])
                nav_btn.configure(bg=PALETTE["sidebar_bg"], fg=PALETTE["sidebar_text"], font=("Segoe UI", 10))

    def _build_topbar(self, parent: tk.Widget) -> None:
        # Build top bar with page title, DB/entity/fraud pills, and refresh/seed controls
        topbar_frame = tk.Frame(
            parent,
            bg="#ffffff",
            highlightbackground=PALETTE["card_border"],
            highlightthickness=1,
            padx=20,
            pady=12,
        )
        topbar_frame.pack(fill="x")

        left_col = tk.Frame(topbar_frame, bg="#ffffff")
        left_col.pack(side="left", fill="x", expand=True)
        self.page_title_var = tk.StringVar(value="Executive Dashboard")
        self.page_subtitle_var = tk.StringVar(value="")
        tk.Label(
            left_col,
            textvariable=self.page_title_var,
            bg="#ffffff",
            fg=PALETTE["text_primary"],
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            left_col,
            textvariable=self.page_subtitle_var,
            bg="#ffffff",
            fg=PALETTE["text_muted"],
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        right_col = tk.Frame(topbar_frame, bg="#ffffff")
        right_col.pack(side="right")

        self.db_pill_var = tk.StringVar(value="● Local JSON/CSV")
        self.db_pill_lbl = tk.Label(
            right_col,
            textvariable=self.db_pill_var,
            bg="#fef3c7",
            fg="#92400e",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=5,
            cursor="hand2",
        )
        self.db_pill_lbl.pack(side="left", padx=4)
        self.db_pill_lbl.bind("<Button-1>", lambda _evt: self._dialog_supabase_config())

        self.pill_status_var = tk.StringVar(value="6 Customers | 8 Accounts")
        tk.Label(
            right_col,
            textvariable=self.pill_status_var,
            bg="#e0f2fe",
            fg="#0369a1",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=5,
        ).pack(side="left", padx=4)

        self.pill_flag_var = tk.StringVar(value="⚑ 5 Flagged")
        tk.Label(
            right_col,
            textvariable=self.pill_flag_var,
            bg="#ffe4e6",
            fg="#be123c",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=5,
        ).pack(side="left", padx=4)

        self._make_button(
            right_col, "↻ Refresh", self.refresh_all_views, bg=PALETTE["slate_btn"], hover_bg=PALETTE["slate_btn_hover"]
        ).pack(side="left", padx=(6, 4))
        self._make_button(
            right_col, "↺ Seed Demo", self._reset_sample_data, bg=PALETTE["amber"], hover_bg=PALETTE["amber_hover"]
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
        # Build a scrollable Treeview table with alternating row and status tags
        tree_container = tk.Frame(parent, bg=PALETTE["card_bg"])
        tree_container.pack(fill="both", expand=True)

        col_ids = [col_spec[0] for col_spec in columns]
        tree_widget = ttk.Treeview(tree_container, columns=col_ids, show="headings", height=height)
        for col_id, heading_text, col_width, col_anchor in columns:
            tree_widget.heading(col_id, text=heading_text)
            tree_widget.column(col_id, width=col_width, anchor=col_anchor)  # type: ignore[arg-type]

        tree_widget.tag_configure("even", background=PALETTE["row_even"])
        tree_widget.tag_configure("odd", background=PALETTE["row_odd"])
        tree_widget.tag_configure("flagged", background=PALETTE["row_flag_bg"], foreground=PALETTE["row_flag_fg"])
        tree_widget.tag_configure("reversed", background=PALETTE["row_warn_bg"], foreground=PALETTE["row_warn_fg"])

        v_scroll = ttk.Scrollbar(tree_container, orient="vertical", command=tree_widget.yview)
        h_scroll = ttk.Scrollbar(tree_container, orient="horizontal", command=tree_widget.xview)
        tree_widget.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        tree_widget.grid(row=0, column=0, sticky="nsew")
        v_scroll.grid(row=0, column=1, sticky="ns")
        h_scroll.grid(row=1, column=0, sticky="ew")
        tree_container.grid_rowconfigure(0, weight=1)
        tree_container.grid_columnconfigure(0, weight=1)
        return tree_widget

    def _run_safely(self, action: Callable[[], Any]) -> None:
        # Execute a UI callback and display a modal error dialog on banking/runtime errors
        try:
            action()
        except (BankingError, ValueError) as banking_exc:
            messagebox.showerror("Operation Failed", str(banking_exc), parent=self)
        except Exception as runtime_exc:
            messagebox.showerror("Unexpected Error", str(runtime_exc), parent=self)

    def _dialog_supabase_config(self) -> None:
        # Open modal dialog to test/save Supabase credentials and sync local records
        config_dlg = tk.Toplevel(self)
        config_dlg.title("Supabase Cloud Database Configuration")
        config_dlg.transient(self)
        config_dlg.grab_set()
        config_dlg.resizable(False, False)
        config_dlg.configure(bg="#ffffff")

        dlg_header = tk.Frame(config_dlg, bg=PALETTE["sidebar_bg"], padx=16, pady=12)
        dlg_header.pack(fill="x")
        tk.Label(
            dlg_header,
            text="Connect to Supabase PostgreSQL",
            bg=PALETTE["sidebar_bg"],
            fg="#ffffff",
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            dlg_header,
            text="Run supabase_schema.sql in Supabase SQL Editor first.",
            bg=PALETTE["sidebar_bg"],
            fg=PALETTE["accent_cyan"],
            font=("Segoe UI", 8),
        ).pack(anchor="w")

        dlg_body = tk.Frame(config_dlg, bg="#ffffff", padx=16, pady=14)
        dlg_body.pack(fill="both", expand=True)

        saved_url, saved_key = resolve_supabase_credentials()
        if not saved_url:
            saved_url = "https://blqglhypqeaujvxjarqz.supabase.co"
        url_input_var = tk.StringVar(value=saved_url)
        key_input_var = tk.StringVar(value=saved_key)

        tk.Label(dlg_body, text="Supabase Project URL:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=0, sticky="w", pady=5
        )
        ttk.Entry(dlg_body, textvariable=url_input_var, width=48).grid(
            row=0, column=1, sticky="ew", pady=5, padx=(8, 0)
        )

        tk.Label(dlg_body, text="Supabase Secret / API Key:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=1, column=0, sticky="w", pady=5
        )
        ttk.Entry(dlg_body, textvariable=key_input_var, width=48, show="*").grid(
            row=1, column=1, sticky="ew", pady=5, padx=(8, 0)
        )

        backend_status_text = f"Current Backend: {self.service.db_mode.upper()} ({self.service.db.url})"
        tk.Label(
            dlg_body,
            text=backend_status_text,
            bg="#ffffff",
            fg=PALETTE["text_muted"],
            font=("Segoe UI", 8),
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))

        def do_connect(seed_after: bool = False) -> None:
            # Save credentials, connect service, and optionally push existing data to Supabase
            try:
                prior_customers = list(self.service.customers.values())
                prior_accounts = self.service.list_accounts()
                prior_transactions = list(self.service.transactions)

                self.service.connect_supabase(url_input_var.get(), key_input_var.get(), save_to_env=True)
                if seed_after:
                    if self.service.customers:
                        sync_counts = self.service.sync_current_data_to_supabase()
                    else:
                        for cust_obj in prior_customers:
                            self.service.db.upsert_customer(cust_obj)
                        for acct_obj in prior_accounts:
                            self.service.db.upsert_account(acct_obj)
                        for tx_obj in prior_transactions:
                            self.service.db.upsert_transaction(tx_obj)
                        self.service.load_all_data()
                        sync_counts = {
                            "customers": len(self.service.customers),
                            "accounts": len(self.service.account_directory),
                            "transactions": len(self.service.transactions),
                        }
                    messagebox.showinfo(
                        "Synced to Supabase",
                        f"Connected & synced {sync_counts['customers']} customers, {sync_counts['accounts']} accounts, "
                        f"and {sync_counts['transactions']} transactions to Supabase!",
                        parent=config_dlg,
                    )
                else:
                    messagebox.showinfo("Connected", "Successfully connected to Supabase Cloud!", parent=config_dlg)
                self.refresh_all_views()
                config_dlg.destroy()
            except Exception as conn_exc:
                messagebox.showerror("Supabase Connection Error", str(conn_exc), parent=config_dlg)

        dlg_actions = tk.Frame(dlg_body, bg="#ffffff")
        dlg_actions.grid(row=3, column=0, columnspan=2, sticky="e", pady=(14, 0))
        self._make_button(
            dlg_actions, "Cancel", config_dlg.destroy, bg=PALETTE["slate_btn"], hover_bg=PALETTE["slate_btn_hover"]
        ).pack(side="left", padx=4)
        self._make_button(
            dlg_actions,
            "Connect & Save .env",
            lambda: do_connect(False),
            bg=PALETTE["primary"],
            hover_bg=PALETTE["primary_hover"],
        ).pack(side="left", padx=4)
        self._make_button(
            dlg_actions,
            "Connect & Push Local Data",
            lambda: do_connect(True),
            bg=PALETTE["emerald"],
            hover_bg=PALETTE["emerald_hover"],
        ).pack(side="left", padx=4)

    def _reset_sample_data(self) -> None:
        # Prompt user and seed sample customers, accounts, and transactions
        target_label = "Supabase Cloud" if self.service.db_mode == "supabase" else "local data/"
        if messagebox.askyesno(
            "Confirm Seed / Reset",
            f"Seed realistic sample customers, accounts (Savings/Current/FD/MF), and 85 transactions into {target_label}?",
            parent=self,
        ):
            self._run_safely(lambda: (self.service.seed_sample_data(), self.refresh_all_views()))
            messagebox.showinfo("Seed Complete", f"Sample dataset populated in {target_label}.", parent=self)

    def refresh_all_views(self) -> None:
        # Update top-bar connection/count badges and refresh every page view
        if self.service.db_mode == "supabase":
            self.db_pill_var.set("● Supabase Cloud")
            self.db_pill_lbl.configure(bg="#d1fae5", fg="#065f46")
        else:
            self.db_pill_var.set("● Local Fallback (Click to Connect Supabase)")
            self.db_pill_lbl.configure(bg="#fef3c7", fg="#92400e")

        flagged_total = sum(
            1 for tx_item in self.service.transactions if tx_item.status == "Flagged" or tx_item.flag_reasons
        )
        self.pill_status_var.set(
            f"{len(self.service.customers)} Customers  |  {len(self.service.account_directory)} Accounts  |  {len(self.service.transactions)} Txns"
        )
        self.pill_flag_var.set(f"⚑ {flagged_total} Flagged")

        self._refresh_dashboard_page()
        self._refresh_accounts_tab()
        self._refresh_transactions_tab()
        self._refresh_fraud_tab()
        self._refresh_analytics_tab()

    # ------------------------------------------------------------------
    # Page 1: Executive Dashboard
    # ------------------------------------------------------------------
    def _init_dashboard_page(self) -> None:
        # Build KPI summary strip, dashboard charts, quick actions, and recent stack feed
        dash_page = self.pages["dashboard"]

        kpi_strip = tk.Frame(dash_page, bg=PALETTE["bg_canvas"])
        kpi_strip.pack(fill="x", pady=(0, 12))

        self.dash_kpis: Dict[str, tk.StringVar] = {}
        kpi_cards = [
            ("total_balance", "Total Assets Under Mgmt (AUM)", "#059669", "Savings, Current, FD & Mutual Funds"),
            ("total_volume", "Total Transaction Volume", "#2563eb", "Completed & flagged flow"),
            ("mean_amount", "Average Transaction Size", "#7c3aed", "NumPy arithmetic mean"),
            ("flagged_count", "Fraud Alerts Flagged", "#e11d48", "Rule + 3-sigma anomalies"),
        ]
        for col_idx, (kpi_key, kpi_title, accent_hex, kpi_sub) in enumerate(kpi_cards):
            kpi_card = tk.Frame(
                kpi_strip,
                bg="#ffffff",
                highlightbackground=PALETTE["card_border"],
                highlightthickness=1,
            )
            kpi_card.grid(row=0, column=col_idx, sticky="nsew", padx=(0 if col_idx == 0 else 6, 0 if col_idx == 3 else 6))
            kpi_strip.grid_columnconfigure(col_idx, weight=1)

            tk.Frame(kpi_card, bg=accent_hex, height=4).pack(fill="x")
            card_body = tk.Frame(kpi_card, bg="#ffffff", padx=14, pady=12)
            card_body.pack(fill="both", expand=True)
            tk.Label(
                card_body, text=kpi_title, bg="#ffffff", fg=PALETTE["text_muted"], font=("Segoe UI", 9, "bold")
            ).pack(anchor="w")
            kpi_val_var = tk.StringVar(value="0")
            self.dash_kpis[kpi_key] = kpi_val_var
            tk.Label(
                card_body, textvariable=kpi_val_var, bg="#ffffff", fg=PALETTE["text_primary"], font=("Segoe UI", 18, "bold")
            ).pack(anchor="w", pady=(4, 2))
            tk.Label(card_body, text=kpi_sub, bg="#ffffff", fg="#64748b", font=("Segoe UI", 8)).pack(anchor="w")

        mid_grid = tk.Frame(dash_page, bg=PALETTE["bg_canvas"])
        mid_grid.pack(fill="both", expand=True)
        mid_grid.grid_columnconfigure(0, weight=3)
        mid_grid.grid_columnconfigure(1, weight=2)
        mid_grid.grid_rowconfigure(0, weight=1)

        chart_card, chart_inner = self._make_card(mid_grid, "Transaction Volume & Product Mix", "Live Pandas + Matplotlib")
        chart_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.dash_figure = Figure(figsize=(6.2, 4.0), dpi=95, facecolor="#ffffff")
        self.dash_canvas = FigureCanvasTkAgg(self.dash_figure, master=chart_inner)
        self.dash_canvas.get_tk_widget().pack(fill="both", expand=True)

        right_pane = tk.Frame(mid_grid, bg=PALETTE["bg_canvas"])
        right_pane.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        right_pane.grid_rowconfigure(0, weight=0)
        right_pane.grid_rowconfigure(1, weight=1)
        right_pane.grid_columnconfigure(0, weight=1)

        qa_card, qa_inner = self._make_card(right_pane, "Quick Actions")
        qa_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        qa_buttons = tk.Frame(qa_inner, bg="#ffffff")
        qa_buttons.pack(fill="x")
        self._make_button(
            qa_buttons,
            "+ Customer + A/C",
            lambda: (self.switch_page("accounts"), self._dialog_create_customer()),
            bg=PALETTE["primary"],
            hover_bg=PALETTE["primary_hover"],
        ).pack(side="left", padx=(0, 6))
        self._make_button(
            qa_buttons,
            "⇄ Transfer",
            lambda: (self.switch_page("transactions"), self.tx_type_var.set("Transfer"), self._toggle_tx_account_fields()),
            bg=PALETTE["emerald"],
            hover_bg=PALETTE["emerald_hover"],
        ).pack(side="left", padx=6)
        self._make_button(
            qa_buttons,
            "⚑ Fraud Scan",
            lambda: (self.switch_page("fraud"), self._run_fraud_scan_ui()),
            bg=PALETTE["danger"],
            hover_bg=PALETTE["danger_hover"],
        ).pack(side="left", padx=6)

        feed_card, feed_inner = self._make_card(right_pane, "Latest Activity (LIFO Stack)", "Most recent transactions")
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
        # Recompute dashboard KPIs, redraw donut & yearly bar charts, and reload LIFO stack table
        all_accounts = self.service.list_accounts()
        total_bal = sum(acct.balance for acct in all_accounts)
        tx_table = transactions_to_dataframe(self.service.transactions)
        summary_kpis = overall_numpy_summary(tx_table)

        self.dash_kpis["total_balance"].set(f"{total_bal:,.2f}")
        self.dash_kpis["total_volume"].set(f"{summary_kpis['total_volume']:,.2f}")
        self.dash_kpis["mean_amount"].set(f"{summary_kpis['mean_amount']:,.2f}")
        self.dash_kpis["flagged_count"].set(str(summary_kpis["flagged_count"]))

        self.dash_figure.clear()
        type_summary = compare_transaction_types(tx_table)
        ax_donut = self.dash_figure.add_subplot(121)
        ax_yearly = self.dash_figure.add_subplot(122)

        if not type_summary.empty:
            type_palette = {"Deposit": "#10b981", "Withdrawal": "#f43f5e", "Transfer": "#3b82f6"}
            slice_colors = [type_palette.get(tx_cat, "#64748b") for tx_cat in type_summary["tx_type"]]
            _wedges, _texts, pct_labels = ax_donut.pie(
                type_summary["total_amount"],
                labels=type_summary["tx_type"],
                autopct="%1.1f%%",
                startangle=140,
                colors=slice_colors,
                wedgeprops={"width": 0.45, "edgecolor": "white", "linewidth": 2},
                textprops={"fontsize": 8.5},
            )
            for pct_txt in pct_labels:
                pct_txt.set_color("#0f172a")
                pct_txt.set_fontweight("bold")
            ax_donut.set_title("Volume Share by Type", fontsize=10, fontweight="bold", color="#0f172a")

            yearly_stats = get_period_statistics(tx_table, "Y")
            bar_artists = ax_yearly.bar(
                yearly_stats["period"].astype(str), yearly_stats["total_amount"], color="#2563eb", width=0.52
            )
            ax_yearly.set_title("Yearly Volume Growth", fontsize=10, fontweight="bold", color="#0f172a")
            ax_yearly.spines["top"].set_visible(False)
            ax_yearly.spines["right"].set_visible(False)
            ax_yearly.grid(axis="y", linestyle="--", alpha=0.35)
            ax_yearly.tick_params(axis="both", labelsize=8.5)
            for bar_rect in bar_artists:
                bar_height = bar_rect.get_height()
                ax_yearly.annotate(
                    f"{bar_height / 1000:.0f}k" if bar_height >= 1000 else f"{bar_height:.0f}",
                    xy=(bar_rect.get_x() + bar_rect.get_width() / 2, bar_height),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8,
                    color="#334155",
                )
        else:
            ax_donut.text(0.5, 0.5, "No Data", ha="center", va="center")

        self.dash_figure.tight_layout()
        self.dash_canvas.draw()

        self.dash_recent_tree.delete(*self.dash_recent_tree.get_children())
        for row_idx, tx_item in enumerate(self.service.view_recent_stack(12)):
            row_tag = "flagged" if tx_item.status == "Flagged" else ("even" if row_idx % 2 == 0 else "odd")
            self.dash_recent_tree.insert(
                "",
                "end",
                values=(tx_item.reference_id, tx_item.tx_type, f"{tx_item.amount:,.2f}", tx_item.status),
                tags=(row_tag,),
            )

    # ------------------------------------------------------------------
    # Page 2: Customers, Branches & Products (Savings/Current/FD/MF)
    # ------------------------------------------------------------------
    def _init_accounts_page(self) -> None:
        # Build search bar and split customer/account management tables
        acct_page = self.pages["accounts"]

        search_card, search_inner = self._make_card(acct_page, padding=10)
        search_card.pack(fill="x", pady=(0, 10))
        tk.Label(
            search_inner, text="Search Customers / Accounts:", bg="#ffffff", font=("Segoe UI", 9, "bold")
        ).pack(side="left", padx=(0, 8))
        self.acct_search_var = tk.StringVar()
        self.acct_search_var.trace_add("write", lambda *_args: self._refresh_accounts_tab())
        ttk.Entry(search_inner, textvariable=self.acct_search_var, width=32).pack(side="left")
        tk.Label(
            search_inner,
            text="  (Filter by CIF, Name, Phone, Email, Branch, or Account No)",
            bg="#ffffff",
            fg=PALETTE["text_muted"],
            font=("Segoe UI", 8),
        ).pack(side="left")

        split_pane = ttk.PanedWindow(acct_page, orient="vertical")
        split_pane.pack(fill="both", expand=True)

        cust_card, cust_inner = self._make_card(
            split_pane, "Customer KYC Profiles", "Age 18+ validated • Auto-issues primary Savings/Current A/C"
        )
        split_pane.add(cust_card, weight=1)

        cust_btn_bar = tk.Frame(cust_inner, bg="#ffffff")
        cust_btn_bar.pack(fill="x", pady=(0, 8))
        self._make_button(
            cust_btn_bar,
            "+ New Customer (+ Primary A/C)",
            self._dialog_create_customer,
            bg=PALETTE["primary"],
            hover_bg=PALETTE["primary_hover"],
        ).pack(side="left", padx=(0, 6))
        self._make_button(
            cust_btn_bar,
            "✎ Edit Selected",
            self._dialog_update_customer,
            bg=PALETTE["slate_btn"],
            hover_bg=PALETTE["slate_btn_hover"],
        ).pack(side="left", padx=4)
        self._make_button(
            cust_btn_bar,
            "✕ Delete Selected",
            self._delete_selected_customer,
            bg=PALETTE["danger"],
            hover_bg=PALETTE["danger_hover"],
        ).pack(side="left", padx=4)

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

        acct_card, acct_inner = self._make_card(
            split_pane, "Accounts & Investment Products", "Savings, Current, Fixed Deposit (FD) & Mutual Funds"
        )
        split_pane.add(acct_card, weight=1)

        acct_btn_bar = tk.Frame(acct_inner, bg="#ffffff")
        acct_btn_bar.pack(fill="x", pady=(0, 8))
        self._make_button(
            acct_btn_bar,
            "+ Open A/C / Book FD / MF",
            self._dialog_open_account,
            bg=PALETTE["emerald"],
            hover_bg=PALETTE["emerald_hover"],
        ).pack(side="left", padx=(0, 6))
        self._make_button(
            acct_btn_bar,
            "ⓘ Balance, ATM & Cheque Info",
            self._show_selected_balance,
            bg=PALETTE["primary"],
            hover_bg=PALETTE["primary_hover"],
        ).pack(side="left", padx=4)
        self._make_button(
            acct_btn_bar,
            "⚙ Change Status",
            self._dialog_change_account_status,
            bg=PALETTE["amber"],
            hover_bg=PALETTE["amber_hover"],
        ).pack(side="left", padx=4)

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
        # Filter and populate customer and account tables using the current search query
        search_query = self.acct_search_var.get().strip().lower() if hasattr(self, "acct_search_var") else ""

        self.customer_tree.delete(*self.customer_tree.get_children())
        visible_cust_idx = 0
        for cust_rec in self.service.list_customers():
            searchable_cust = (
                f"{cust_rec.customer_id} {cust_rec.name} {cust_rec.phone} "
                f"{cust_rec.email} {cust_rec.branch_code} {cust_rec.address}".lower()
            )
            if search_query and search_query not in searchable_cust:
                continue
            row_tag = "even" if visible_cust_idx % 2 == 0 else "odd"
            visible_cust_idx += 1
            self.customer_tree.insert(
                "",
                "end",
                values=(
                    cust_rec.customer_id,
                    cust_rec.name,
                    cust_rec.phone,
                    cust_rec.email,
                    cust_rec.branch_code,
                    cust_rec.dob,
                    cust_rec.address,
                ),
                tags=(row_tag,),
            )

        self.account_tree.delete(*self.account_tree.get_children())
        visible_acct_idx = 0
        for acct_rec in self.service.list_accounts():
            linked_cust = self.service.customers.get(acct_rec.customer_id)
            holder_name = linked_cust.name if linked_cust else acct_rec.customer_name
            searchable_acct = (
                f"{acct_rec.account_number} {acct_rec.customer_id} {holder_name} "
                f"{acct_rec.account_type} {acct_rec.ifsc_code} {acct_rec.status}".lower()
            )
            if search_query and search_query not in searchable_acct:
                continue
            row_tag = (
                "flagged"
                if acct_rec.status in {"Frozen", "Closed"}
                else ("even" if visible_acct_idx % 2 == 0 else "odd")
            )
            visible_acct_idx += 1
            self.account_tree.insert(
                "",
                "end",
                values=(
                    acct_rec.account_number,
                    acct_rec.customer_id,
                    holder_name,
                    acct_rec.account_type,
                    acct_rec.ifsc_code,
                    f"{acct_rec.balance:,.2f}",
                    f"{acct_rec.interest_rate:.2f}%",
                    f"{acct_rec.maturity_amount:,.2f}",
                    acct_rec.status,
                ),
                tags=(row_tag,),
            )

    def _selected_customer_id(self) -> Optional[str]:
        # Return customer_id from the selected customer row or prompt user to select one
        selected_rows = self.customer_tree.selection()
        if not selected_rows:
            messagebox.showinfo("Select Customer", "Please select a customer row first.", parent=self)
            return None
        return str(self.customer_tree.item(selected_rows[0], "values")[0])

    def _selected_account_number(self) -> Optional[str]:
        # Return account_number from the selected account row or prompt user to select one
        selected_rows = self.account_tree.selection()
        if not selected_rows:
            messagebox.showinfo("Select Account", "Please select an account row first.", parent=self)
            return None
        return str(self.account_tree.item(selected_rows[0], "values")[0])

    def _open_form_dialog(
        self,
        title: str,
        fields: List[Tuple[str, str, str]],
        on_submit: Callable[[Dict[str, str]], None],
    ) -> None:
        # Render a generic modal input dialog for create/edit/status forms
        form_dlg = tk.Toplevel(self)
        form_dlg.title(title)
        form_dlg.transient(self)
        form_dlg.grab_set()
        form_dlg.resizable(False, False)
        form_dlg.configure(bg="#ffffff")

        dlg_hdr = tk.Frame(form_dlg, bg=PALETTE["sidebar_bg"], padx=16, pady=10)
        dlg_hdr.pack(fill="x")
        tk.Label(
            dlg_hdr, text=title, bg=PALETTE["sidebar_bg"], fg="#ffffff", font=("Segoe UI", 11, "bold")
        ).pack(anchor="w")

        field_grid = tk.Frame(form_dlg, bg="#ffffff", padx=16, pady=14)
        field_grid.pack(fill="both", expand=True)

        field_vars: Dict[str, tk.StringVar] = {}
        for row_idx, (field_key, field_label, default_val) in enumerate(fields):
            tk.Label(
                field_grid,
                text=field_label,
                bg="#ffffff",
                fg=PALETTE["text_primary"],
                font=("Segoe UI", 9, "bold"),
            ).grid(row=row_idx, column=0, sticky="w", pady=5, padx=(0, 12))
            entry_var = tk.StringVar(value=default_val)
            ttk.Entry(field_grid, textvariable=entry_var, width=36).grid(row=row_idx, column=1, sticky="ew", pady=5)
            field_vars[field_key] = entry_var

        def submit() -> None:
            # Collect trimmed field values and invoke submission callback
            submitted_vals = {k: v.get().strip() for k, v in field_vars.items()}
            try:
                on_submit(submitted_vals)
                form_dlg.destroy()
            except (BankingError, ValueError) as val_exc:
                messagebox.showerror("Validation Error", str(val_exc), parent=form_dlg)

        action_bar = tk.Frame(field_grid, bg="#ffffff")
        action_bar.grid(row=len(fields), column=0, columnspan=2, pady=(12, 0), sticky="e")
        self._make_button(
            action_bar, "Cancel", form_dlg.destroy, bg=PALETTE["slate_btn"], hover_bg=PALETTE["slate_btn_hover"]
        ).pack(side="left", padx=4)
        self._make_button(action_bar, "Save", submit, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]).pack(
            side="left"
        )

    def _dialog_create_customer(self) -> None:
        # Open customer registration dialog and issue primary Savings/Current account
        def save(vals: Dict[str, str]) -> None:
            onboard_res = self.service.create_customer_with_account(
                name=vals["name"],
                phone=vals["phone"],
                email=vals["email"],
                address=vals["address"],
                dob=vals["dob"],
                primary_account_type=vals["primary_type"],
                branch_code=vals["branch_code"],
            )
            created_cust = onboard_res["customer"]
            created_acct = onboard_res["account"]
            self.refresh_all_views()
            messagebox.showinfo(
                "Onboarding Complete",
                f"Created Customer {created_cust.customer_id} ({created_cust.name})\n"
                f"Opened {created_acct.account_type} A/C: {created_acct.account_number} (IFSC {created_acct.ifsc_code})\n"
                f"ATM Card: {created_acct.atm_card_number} (PIN: {created_acct.atm_pin})\n"
                f"Cheque Book: {created_acct.cheque_start_no}-{created_acct.cheque_end_no}",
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
        # Open edit dialog pre-populated with the currently selected customer's KYC details
        target_cid = self._selected_customer_id()
        if not target_cid:
            return
        existing_cust = self.service.get_customer(target_cid)

        def save(vals: Dict[str, str]) -> None:
            self.service.update_customer(
                target_cid, vals["name"], vals["phone"], vals["email"], vals["address"]
            )
            self.refresh_all_views()
            messagebox.showinfo("Success", f"Updated Customer {target_cid}.", parent=self)

        self._open_form_dialog(
            f"Update Customer {target_cid}",
            [
                ("name", "Full Name:", existing_cust.name),
                ("phone", "10-digit Phone:", existing_cust.phone),
                ("email", "Email:", existing_cust.email),
                ("address", "Address:", existing_cust.address),
            ],
            save,
        )

    def _delete_selected_customer(self) -> None:
        # Confirm and delete the selected customer profile
        target_cid = self._selected_customer_id()
        if not target_cid:
            return
        if messagebox.askyesno("Confirm Delete", f"Delete customer '{target_cid}'?", parent=self):
            def do_delete() -> None:
                self.service.delete_customer(target_cid)
                self.refresh_all_views()
                messagebox.showinfo("Deleted", f"Customer '{target_cid}' deleted.", parent=self)

            self._run_safely(do_delete)

    def _dialog_open_account(self) -> None:
        # Open dialog to create a Savings, Current, FD, or Mutual Fund account
        preselected_cid = ""
        selected_rows = self.customer_tree.selection()
        if selected_rows:
            preselected_cid = str(self.customer_tree.item(selected_rows[0], "values")[0])

        def save(vals: Dict[str, str]) -> None:
            new_acct = self.service.create_account(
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
                f"Opened {new_acct.account_type} A/C {new_acct.account_number} (IFSC {new_acct.ifsc_code})\n"
                f"Balance: {new_acct.balance:,.2f} | Est. Maturity: {new_acct.maturity_amount:,.2f}",
                parent=self,
            )

        self._open_form_dialog(
            "Open Account / Book FD / Mutual Fund",
            [
                ("customer_id", "Customer ID:", preselected_cid),
                ("account_type", "Product (Savings / Current / FD / MutualFund):", "Savings"),
                ("initial_deposit", "Amount (Min 1000 Sav / 5000 FD / 500 MF):", "5000"),
                ("tenure_months", "Tenure Months (for FD/MF, e.g. 12):", "12"),
                ("scheme_name", "MF Scheme Name (optional):", ""),
                ("funding_account", "Funding Savings/Current A/C (required for FD/MF):", ""),
            ],
            save,
        )

    def _show_selected_balance(self) -> None:
        # Show detailed balance, interest/maturity, ATM card/PIN, and cheque book info for selected account
        selected_acc_no = self._selected_account_number()
        if not selected_acc_no:
            return

        def show() -> None:
            acct_obj = self.service.get_account(selected_acc_no)
            enquiry_info = self.service.balance_enquiry(selected_acc_no)
            detail_msg = (
                f"Account Number : {enquiry_info['account_number']}\n"
                f"Product Type   : {enquiry_info['account_type']}\n"
                f"Branch / IFSC  : {enquiry_info['branch_code']} / {enquiry_info['ifsc_code']}\n"
                f"Holder         : {enquiry_info['customer_name']} ({enquiry_info['customer_id']})\n"
                f"Status         : {enquiry_info['status']} | Opened: {enquiry_info['date_opened']}\n"
                f"Current Balance: {enquiry_info['balance']:,.2f}\n"
                f"Interest Rate  : {acct_obj.interest_rate:.2f}% | Maturity: {acct_obj.maturity_amount:,.2f} ({acct_obj.maturity_date})\n"
                f"ATM Card / PIN : {acct_obj.atm_card_number or '-'} / {acct_obj.atm_pin or '-'}\n"
                f"Cheque Range   : {enquiry_info['cheque_range']} (Used: {acct_obj.used_cheques})\n"
                f"History Count  : {enquiry_info['transaction_count']}"
            )
            messagebox.showinfo(f"Account Details - {selected_acc_no}", detail_msg, parent=self)

        self._run_safely(show)

    def _dialog_change_account_status(self) -> None:
        # Open status update dialog for the selected account
        selected_acc_no = self._selected_account_number()
        if not selected_acc_no:
            return
        acct_obj = self.service.get_account(selected_acc_no)

        def save(vals: Dict[str, str]) -> None:
            updated_acct = self.service.update_account_status(selected_acc_no, vals["status"])
            self.refresh_all_views()
            messagebox.showinfo(
                "Status Updated",
                f"Account {updated_acct.account_number} is now '{updated_acct.status}'.",
                parent=self,
            )

        self._open_form_dialog(
            f"Update Status - {selected_acc_no}",
            [("status", "Status (Active / Frozen / Closed):", acct_obj.status)],
            save,
        )

    # ------------------------------------------------------------------
    # Page 3: Transactions, Channels (ATM / Cheque), Queue, Stack, Ledger
    # ------------------------------------------------------------------
    def _init_transactions_page(self) -> None:
        # Build transaction execution form, FIFO queue, LIFO stack, and per-account ledger
        tx_page = self.pages["transactions"]

        form_card, form_inner = self._make_card(
            tx_page, "Execute or Queue Transaction", "Supports Branch, ATM Card+PIN, Cheque Leaf, and IMPS/NEFT"
        )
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

        tx_grid = tk.Frame(form_inner, bg="#ffffff")
        tx_grid.pack(fill="x")

        tk.Label(tx_grid, text="Type:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=0, sticky="w", padx=4, pady=4
        )
        type_combo = ttk.Combobox(
            tx_grid, textvariable=self.tx_type_var, values=["Deposit", "Withdrawal", "Transfer"], state="readonly", width=13
        )
        type_combo.grid(row=0, column=1, sticky="w", padx=4, pady=4)
        type_combo.bind("<<ComboboxSelected>>", lambda _evt: self._toggle_tx_account_fields())

        tk.Label(tx_grid, text="Channel:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=2, sticky="w", padx=(10, 4), pady=4
        )
        self.channel_combo = ttk.Combobox(
            tx_grid,
            textvariable=self.tx_channel_var,
            values=["Branch Cash", "Branch Slip", "ATM Card", "Cheque", "IMPS / NEFT"],
            state="readonly",
            width=14,
        )
        self.channel_combo.grid(row=0, column=3, sticky="w", padx=4, pady=4)
        self.channel_combo.bind("<<ComboboxSelected>>", lambda _evt: self._toggle_tx_account_fields())

        tk.Label(tx_grid, text="Source A/C:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=4, sticky="w", padx=(10, 4), pady=4
        )
        self.src_combo = ttk.Combobox(tx_grid, textvariable=self.tx_src_var, width=18)
        self.src_combo.grid(row=0, column=5, sticky="w", padx=4, pady=4)

        tk.Label(tx_grid, text="Destination A/C:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=6, sticky="w", padx=(10, 4), pady=4
        )
        self.dst_combo = ttk.Combobox(tx_grid, textvariable=self.tx_dst_var, width=18)
        self.dst_combo.grid(row=0, column=7, sticky="w", padx=4, pady=4)

        tk.Label(tx_grid, text="Amount:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=1, column=0, sticky="w", padx=4, pady=4
        )
        ttk.Entry(tx_grid, textvariable=self.tx_amt_var, width=16).grid(row=1, column=1, sticky="w", padx=4, pady=4)

        tk.Label(tx_grid, text="Ref ID (opt):", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=1, column=2, sticky="w", padx=(10, 4), pady=4
        )
        ttk.Entry(tx_grid, textvariable=self.tx_ref_var, width=17).grid(row=1, column=3, sticky="w", padx=4, pady=4)

        tk.Label(tx_grid, text="Description:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=1, column=4, sticky="w", padx=(10, 4), pady=4
        )
        ttk.Entry(tx_grid, textvariable=self.tx_desc_var, width=42).grid(
            row=1, column=5, columnspan=3, sticky="ew", padx=4, pady=4
        )

        # Conditional ATM card/PIN and cheque leaf verification row for withdrawals
        self.instrument_row = tk.Frame(form_inner, bg="#f8fafc", padx=8, pady=6)
        tk.Label(self.instrument_row, text="ATM Card (16-digit):", bg="#f8fafc", font=("Segoe UI", 8, "bold")).pack(
            side="left", padx=(0, 4)
        )
        self.card_entry = ttk.Entry(self.instrument_row, textvariable=self.tx_card_var, width=20)
        self.card_entry.pack(side="left", padx=(0, 10))
        tk.Label(self.instrument_row, text="PIN:", bg="#f8fafc", font=("Segoe UI", 8, "bold")).pack(
            side="left", padx=(0, 4)
        )
        self.pin_entry = ttk.Entry(self.instrument_row, textvariable=self.tx_pin_var, width=8, show="*")
        self.pin_entry.pack(side="left", padx=(0, 14))
        tk.Label(self.instrument_row, text="Cheque Leaf #:", bg="#f8fafc", font=("Segoe UI", 8, "bold")).pack(
            side="left", padx=(0, 4)
        )
        self.cheque_entry = ttk.Entry(self.instrument_row, textvariable=self.tx_cheque_var, width=12)
        self.cheque_entry.pack(side="left")

        tx_btn_row = tk.Frame(form_inner, bg="#ffffff")
        tx_btn_row.pack(fill="x", pady=(10, 0))
        self._make_button(
            tx_btn_row, "▶ Execute Now", self._execute_tx_now, bg=PALETTE["emerald"], hover_bg=PALETTE["emerald_hover"]
        ).pack(side="left", padx=(0, 6))
        self._make_button(
            tx_btn_row, "+ Add to FIFO Queue", self._enqueue_tx, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]
        ).pack(side="left", padx=4)
        self._make_button(
            tx_btn_row,
            "⚙ Process Pending Queue",
            self._process_queue,
            bg=PALETTE["slate_btn"],
            hover_bg=PALETTE["slate_btn_hover"],
        ).pack(side="left", padx=4)
        self._make_button(
            tx_btn_row,
            "↶ Undo Last Transaction (Stack)",
            self._undo_last_tx,
            bg=PALETTE["amber"],
            hover_bg=PALETTE["amber_hover"],
        ).pack(side="left", padx=4)

        self._toggle_tx_account_fields()

        bottom_pane = ttk.PanedWindow(tx_page, orient="horizontal")
        bottom_pane.pack(fill="both", expand=True)

        left_subpane = ttk.PanedWindow(bottom_pane, orient="vertical")
        bottom_pane.add(left_subpane, weight=1)

        queue_card, queue_inner = self._make_card(left_subpane, "Pending Transactions", "FIFO Queue (collections.deque)")
        left_subpane.add(queue_card, weight=1)
        self.queue_tree = self._create_treeview(
            queue_inner,
            [
                ("ref", "Ref ID", 130, "w"),
                ("type", "Type", 85, "center"),
                ("amount", "Amount", 90, "e"),
                ("src", "Source", 115, "w"),
                ("dst", "Destination", 115, "w"),
            ],
            height=5,
        )

        stack_card, stack_inner = self._make_card(left_subpane, "Recent Completed", "LIFO Stack (Undo Target at Top)")
        left_subpane.add(stack_card, weight=1)
        self.stack_tree = self._create_treeview(
            stack_inner,
            [
                ("ref", "Ref ID", 130, "w"),
                ("ts", "Timestamp", 135, "w"),
                ("type", "Type", 85, "center"),
                ("amount", "Amount", 90, "e"),
                ("status", "Status", 80, "center"),
            ],
            height=6,
        )

        history_card, history_inner = self._make_card(bottom_pane, "Account Ledger History", "Per-Account Singly Linked List")
        bottom_pane.add(history_card, weight=1)

        history_filter_bar = tk.Frame(history_inner, bg="#ffffff")
        history_filter_bar.pack(fill="x", pady=(0, 8))
        tk.Label(history_filter_bar, text="Account:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(0, 6)
        )
        self.hist_acct_var = tk.StringVar()
        self.hist_acct_combo = ttk.Combobox(history_filter_bar, textvariable=self.hist_acct_var, state="readonly", width=20)
        self.hist_acct_combo.pack(side="left", padx=4)
        self.hist_acct_combo.bind("<<ComboboxSelected>>", lambda _evt: self._refresh_account_history_view())
        self._make_button(
            history_filter_bar,
            "Load Ledger",
            self._refresh_account_history_view,
            bg=PALETTE["primary"],
            hover_bg=PALETTE["primary_hover"],
            pady=4,
        ).pack(side="left", padx=6)

        self.history_tree = self._create_treeview(
            history_inner,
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
        # Enable/disable source/destination account fields and show ATM/Cheque fields when relevant
        selected_tx_type = self.tx_type_var.get()
        if selected_tx_type == "Deposit":
            self.src_combo.configure(state="disabled")
            self.dst_combo.configure(state="normal")
            self.instrument_row.pack_forget()
        elif selected_tx_type == "Withdrawal":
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
        # Refresh account dropdowns, pending FIFO queue table, LIFO stack table, and account ledger
        acct_numbers = [acct_obj.account_number for acct_obj in self.service.list_accounts()]
        self.src_combo["values"] = acct_numbers
        self.dst_combo["values"] = acct_numbers
        self.hist_acct_combo["values"] = acct_numbers
        if acct_numbers and not self.hist_acct_var.get():
            self.hist_acct_var.set(acct_numbers[0])

        self.queue_tree.delete(*self.queue_tree.get_children())
        for q_idx, queued_item in enumerate(self.service.pending_queue.list_pending()):
            self.queue_tree.insert(
                "",
                "end",
                values=(
                    queued_item["reference_id"],
                    queued_item["tx_type"],
                    f"{queued_item['amount']:,.2f}",
                    queued_item["source_account"] or "-",
                    queued_item["destination_account"] or "-",
                ),
                tags=("even" if q_idx % 2 == 0 else "odd",),
            )

        self.stack_tree.delete(*self.stack_tree.get_children())
        for s_idx, stack_tx in enumerate(self.service.view_recent_stack(15)):
            row_tag = (
                "flagged"
                if stack_tx.status == "Flagged"
                else ("reversed" if stack_tx.status == "Reversed" else ("even" if s_idx % 2 == 0 else "odd"))
            )
            self.stack_tree.insert(
                "",
                "end",
                values=(stack_tx.reference_id, stack_tx.timestamp, stack_tx.tx_type, f"{stack_tx.amount:,.2f}", stack_tx.status),
                tags=(row_tag,),
            )

        self._refresh_account_history_view()

    def _refresh_account_history_view(self) -> None:
        # Populate per-account transaction ledger for the selected account number
        self.history_tree.delete(*self.history_tree.get_children())
        target_acc = self.hist_acct_var.get().strip()
        if not target_acc or not self.service.account_directory.exists(target_acc):
            return
        for h_idx, hist_tx in enumerate(self.service.get_account_history(target_acc)):
            row_tag = (
                "flagged"
                if hist_tx.status == "Flagged"
                else ("reversed" if hist_tx.status == "Reversed" else ("even" if h_idx % 2 == 0 else "odd"))
            )
            self.history_tree.insert(
                "",
                "end",
                values=(
                    hist_tx.reference_id,
                    hist_tx.timestamp,
                    hist_tx.tx_type,
                    hist_tx.channel,
                    f"{hist_tx.amount:,.2f}",
                    hist_tx.status,
                    hist_tx.description,
                ),
                tags=(row_tag,),
            )

    def _enqueue_tx(self) -> None:
        # Add current form transaction payload into the pending FIFO queue
        def do_enqueue() -> None:
            queued_payload = self.service.enqueue_transaction(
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
                f"Queued {queued_payload['tx_type']} {queued_payload['reference_id']} for {queued_payload['amount']:,.2f}.",
                parent=self,
            )

        self._run_safely(do_enqueue)

    def _process_queue(self) -> None:
        # Process all pending transactions from the FIFO queue
        def do_process() -> None:
            if self.service.pending_queue.is_empty():
                messagebox.showinfo("Queue Empty", "No pending transactions in the queue.", parent=self)
                return
            processed_txs = self.service.process_pending_queue()
            self.refresh_all_views()
            flagged_txs = [tx_item for tx_item in processed_txs if tx_item.status == "Flagged"]
            result_msg = f"Processed {len(processed_txs)} queued transaction(s) in FIFO order."
            if flagged_txs:
                result_msg += f"\nWarning: {len(flagged_txs)} transaction(s) flagged for review!"
            messagebox.showinfo("Queue Processed", result_msg, parent=self)

        self._run_safely(do_process)
        self.refresh_all_views()

    def _execute_tx_now(self) -> None:
        # Execute a Deposit, Withdrawal, or Transfer immediately based on form inputs
        def do_exec() -> None:
            tx_kind = self.tx_type_var.get()
            tx_amount = self.tx_amt_var.get()
            tx_ref = self.tx_ref_var.get() or None
            tx_desc = self.tx_desc_var.get()
            tx_chan = self.tx_channel_var.get()
            if tx_kind == "Deposit":
                executed_tx = self.service.deposit(
                    self.tx_dst_var.get(), tx_amount, tx_ref, tx_desc, channel=tx_chan
                )
            elif tx_kind == "Withdrawal":
                executed_tx = self.service.withdrawal(
                    self.tx_src_var.get(),
                    tx_amount,
                    tx_ref,
                    tx_desc,
                    channel=tx_chan,
                    atm_card_number=self.tx_card_var.get(),
                    atm_pin=self.tx_pin_var.get(),
                    cheque_number=self.tx_cheque_var.get(),
                )
            else:
                executed_tx = self.service.transfer(
                    self.tx_src_var.get(), self.tx_dst_var.get(), tx_amount, tx_ref, tx_desc, channel=tx_chan
                )

            self.tx_amt_var.set("")
            self.tx_ref_var.set("")
            self.tx_desc_var.set("")
            self.refresh_all_views()
            status_msg = (
                f"{executed_tx.tx_type} via {executed_tx.channel} ({executed_tx.reference_id}) "
                f"completed ({executed_tx.amount:,.2f}). Status: {executed_tx.status}"
            )
            if executed_tx.flag_reasons:
                status_msg += "\n\nFraud Flags:\n- " + "\n- ".join(executed_tx.flag_reasons)
            messagebox.showinfo("Transaction Result", status_msg, parent=self)

        self._run_safely(do_exec)
        self.refresh_all_views()

    def _undo_last_tx(self) -> None:
        # Pop and reverse the most recent transaction from the LIFO stack
        def do_undo() -> None:
            reversed_tx = self.service.undo_last_transaction()
            self.refresh_all_views()
            messagebox.showinfo(
                "Undo Complete",
                f"Reversed {reversed_tx.tx_type} {reversed_tx.reference_id} ({reversed_tx.amount:,.2f}).",
                parent=self,
            )

        self._run_safely(do_undo)

    # ------------------------------------------------------------------
    # Page 4: Fraud Detection
    # ------------------------------------------------------------------
    def _init_fraud_page(self) -> None:
        # Build suspicious activity table, scan trigger, and alert detail inspector
        fraud_page = self.pages["fraud"]

        top_card, top_inner = self._make_card(
            fraud_page, "Suspicious Transaction Monitor", "5 Rules + NumPy 3-Sigma Z-Score"
        )
        top_card.pack(fill="both", expand=True)

        fraud_toolbar = tk.Frame(top_inner, bg="#ffffff")
        fraud_toolbar.pack(fill="x", pady=(0, 10))
        self._make_button(
            fraud_toolbar, "⚑ Run Full Fraud Scan", self._run_fraud_scan_ui, bg=PALETTE["danger"], hover_bg=PALETTE["danger_hover"]
        ).pack(side="left")
        self.fraud_summary_var = tk.StringVar(value="")
        tk.Label(
            fraud_toolbar, textvariable=self.fraud_summary_var, bg="#ffffff", fg="#9f1239", font=("Segoe UI", 10, "bold")
        ).pack(side="left", padx=14)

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

        detail_card, detail_inner = self._make_card(fraud_page, "Selected Alert Details", padding=10)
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
        # Display full details for the currently selected flagged transaction row
        selected_rows = self.fraud_tree.selection()
        if not selected_rows:
            return
        row_vals = self.fraud_tree.item(selected_rows[0], "values")
        self.fraud_detail_var.set(
            f"Reference: {row_vals[0]}  |  Time: {row_vals[1]}  |  Type: {row_vals[2]}  |  Amount: {row_vals[3]}\n"
            f"Accounts : {row_vals[4]} -> {row_vals[5]}\n"
            f"Triggers : {row_vals[6]}"
        )

    def _refresh_fraud_tab(self) -> None:
        # Populate fraud table with flagged transactions and update summary counter
        self.fraud_tree.delete(*self.fraud_tree.get_children())
        flagged_txs = [
            tx_item for tx_item in self.service.transactions if tx_item.status == "Flagged" or tx_item.flag_reasons
        ]
        self.fraud_summary_var.set(
            f"{len(flagged_txs)} suspicious transaction(s) flagged out of {len(self.service.transactions)} records"
        )
        for flagged_tx in flagged_txs:
            self.fraud_tree.insert(
                "",
                "end",
                values=(
                    flagged_tx.reference_id,
                    flagged_tx.timestamp,
                    flagged_tx.tx_type,
                    f"{flagged_tx.amount:,.2f}",
                    flagged_tx.source_account or "-",
                    flagged_tx.destination_account or "-",
                    " | ".join(flagged_tx.flag_reasons),
                ),
                tags=("flagged",),
            )

    def _run_fraud_scan_ui(self) -> None:
        # Run fraud scan across transactions and refresh all views
        def scan() -> None:
            detected_flags = self.service.run_fraud_scan()
            self.refresh_all_views()
            messagebox.showinfo(
                "Fraud Scan Complete",
                f"Detected {len(detected_flags)} suspicious transaction(s).",
                parent=self,
            )

        self._run_safely(scan)

    # ------------------------------------------------------------------
    # Page 5: Pandas / NumPy Analytics & Charts
    # ------------------------------------------------------------------
    def _init_analytics_page(self) -> None:
        # Build period/table selectors, KPI strip, 3-panel chart canvas, and metrics table
        analytics_page = self.pages["analytics"]

        ctrl_card, ctrl_inner = self._make_card(analytics_page, padding=10)
        ctrl_card.pack(fill="x", pady=(0, 10))

        tk.Label(ctrl_inner, text="Period Grouping:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(0, 6)
        )
        self.period_var = tk.StringVar(value="M")
        period_combo = ttk.Combobox(
            ctrl_inner, textvariable=self.period_var, values=["D", "M", "Y"], state="readonly", width=6
        )
        period_combo.pack(side="left", padx=4)
        period_combo.bind("<<ComboboxSelected>>", lambda _evt: self._refresh_analytics_tab())

        tk.Label(ctrl_inner, text="Table View:", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(18, 6)
        )
        self.table_mode_var = tk.StringVar(value="Period Statistics")
        mode_combo = ttk.Combobox(
            ctrl_inner,
            textvariable=self.table_mode_var,
            values=["Period Statistics", "Transaction Type Comparison", "Top Accounts by Volume"],
            state="readonly",
            width=28,
        )
        mode_combo.pack(side="left", padx=4)
        mode_combo.bind("<<ComboboxSelected>>", lambda _evt: self._refresh_analytics_tab())

        self.kpi_frame = tk.Frame(analytics_page, bg=PALETTE["bg_canvas"])
        self.kpi_frame.pack(fill="x", pady=(0, 10))
        self.kpi_vars: Dict[str, tk.StringVar] = {}
        stat_kpi_defs = [
            ("total_volume", "Total Volume", "#2563eb"),
            ("mean_amount", "Mean Amount", "#059669"),
            ("median_amount", "Median Amount", "#0891b2"),
            ("std_amount", "Std Deviation", "#7c3aed"),
            ("max_amount", "Max Amount", "#d97706"),
            ("p95_amount", "95th Percentile", "#e11d48"),
        ]
        for kpi_idx, (kpi_key, kpi_title, accent_hex) in enumerate(stat_kpi_defs):
            stat_card = tk.Frame(
                self.kpi_frame,
                bg="#ffffff",
                highlightbackground=PALETTE["card_border"],
                highlightthickness=1,
            )
            stat_card.grid(row=0, column=kpi_idx, sticky="nsew", padx=4)
            self.kpi_frame.grid_columnconfigure(kpi_idx, weight=1)
            tk.Frame(stat_card, bg=accent_hex, height=3).pack(fill="x")
            stat_inner = tk.Frame(stat_card, bg="#ffffff", padx=10, pady=8)
            stat_inner.pack(fill="both", expand=True)
            tk.Label(
                stat_inner, text=kpi_title, bg="#ffffff", fg=PALETTE["text_muted"], font=("Segoe UI", 8, "bold")
            ).pack(anchor="w")
            val_var = tk.StringVar(value="0.00")
            self.kpi_vars[kpi_key] = val_var
            tk.Label(
                stat_inner, textvariable=val_var, bg="#ffffff", fg=PALETTE["text_primary"], font=("Segoe UI", 12, "bold")
            ).pack(anchor="w")

        charts_card, charts_inner = self._make_card(analytics_page, "Visual Financial Breakdown", "Matplotlib + Pandas")
        charts_card.pack(fill="both", expand=True, pady=(0, 10))
        self.analytics_figure = Figure(figsize=(10.5, 3.2), dpi=95, facecolor="#ffffff")
        self.analytics_canvas = FigureCanvasTkAgg(self.analytics_figure, master=charts_inner)
        self.analytics_canvas.get_tk_widget().pack(fill="both", expand=True)

        table_card, table_inner = self._make_card(analytics_page, "Detailed Metrics Table")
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
        # Compute KPIs, render 3-panel Matplotlib charts, and update detailed analytics table
        tx_table = transactions_to_dataframe(self.service.transactions)
        summary_kpis = overall_numpy_summary(tx_table)
        for kpi_key, val_var in self.kpi_vars.items():
            val_var.set(f"{summary_kpis[kpi_key]:,.2f}")

        period_code = self.period_var.get() or "M"
        period_table = get_period_statistics(tx_table, period=period_code)
        scoped_table, scope_label = filter_df_for_period_scope(tx_table, period=period_code)
        type_table = compare_transaction_types(scoped_table)
        top_table = top_accounts_by_volume(scoped_table, top_n=8)

        self.analytics_figure.clear()
        ax_vol = self.analytics_figure.add_subplot(131)
        ax_types = self.analytics_figure.add_subplot(132)
        ax_top = self.analytics_figure.add_subplot(133)

        for chart_ax in (ax_vol, ax_types, ax_top):
            chart_ax.spines["top"].set_visible(False)
            chart_ax.spines["right"].set_visible(False)
            chart_ax.grid(axis="y", linestyle="--", alpha=0.35)

        if not period_table.empty:
            plot_table = period_table.tail(20) if period_code == "D" else period_table
            period_labels = [str(lbl) for lbl in plot_table["period"]]
            x_positions = list(range(len(period_labels)))
            ax_vol.bar(x_positions, plot_table["total_amount"], color="#2563eb")
            period_title_map = {"D": "Daily", "M": "Monthly", "Y": "Yearly"}
            period_name = period_title_map.get(period_code, "Monthly")
            ax_vol.set_title(f"{period_name} Volume", fontsize=9.5, fontweight="bold")
            tick_step = max(1, (len(period_labels) + 5) // 6)
            tick_indices = x_positions[::tick_step]
            ax_vol.set_xticks(tick_indices)
            ax_vol.set_xticklabels([period_labels[i] for i in tick_indices], rotation=35, ha="right", fontsize=7.5)
            ax_vol.tick_params(axis="y", labelsize=8)

        if not type_table.empty:
            type_colors = ["#10b981", "#f43f5e", "#3b82f6"][: len(type_table)]
            ax_types.bar(type_table["tx_type"], type_table["total_amount"], color=type_colors, width=0.52)
            ax_types.set_title(f"Type Comparison ({scope_label})", fontsize=9.5, fontweight="bold")
            ax_types.tick_params(axis="both", labelsize=8)

        if not top_table.empty:
            top_five = top_table.head(5).iloc[::-1]
            ax_top.barh(top_five["account_number"], top_five["total_volume"], color="#7c3aed", height=0.55)
            ax_top.set_title(f"Top 5 Accounts ({scope_label})", fontsize=9.5, fontweight="bold")
            ax_top.grid(axis="x", linestyle="--", alpha=0.35)
            ax_top.grid(axis="y", visible=False)
            ax_top.tick_params(axis="both", labelsize=8)

        self.analytics_figure.tight_layout(pad=1.6)
        self.analytics_canvas.draw()

        selected_mode = self.table_mode_var.get()
        if selected_mode == "Transaction Type Comparison":
            active_table = type_table
        elif selected_mode == "Top Accounts by Volume":
            active_table = top_table
        else:
            active_table = period_table

        self.analytics_tree.delete(*self.analytics_tree.get_children())
        active_cols = list(active_table.columns)
        for col_idx in range(7):
            tree_col_id = f"c{col_idx + 1}"
            if col_idx < len(active_cols):
                self.analytics_tree.heading(tree_col_id, text=active_cols[col_idx].replace("_", " ").title())
                self.analytics_tree.column(tree_col_id, width=130, stretch=True)
            else:
                self.analytics_tree.heading(tree_col_id, text="")
                self.analytics_tree.column(tree_col_id, width=30, stretch=False)

        for row_idx, rec_row in enumerate(active_table.to_dict("records")):
            row_values = [rec_row[c_name] for c_name in active_cols] + [""] * (7 - len(active_cols))
            self.analytics_tree.insert(
                "", "end", values=row_values, tags=("even" if row_idx % 2 == 0 else "odd",)
            )

    # ------------------------------------------------------------------
    # Page 6: Ethical Web Scraper & Reports
    # ------------------------------------------------------------------
    def _init_reports_page(self) -> None:
        # Build exchange rate scraper panel and report export/preview panel
        reports_page = self.pages["reports"]

        split_pane = ttk.PanedWindow(reports_page, orient="horizontal")
        split_pane.pack(fill="both", expand=True)

        web_card, web_inner = self._make_card(split_pane, "Live Market Exchange Rates", "Ethical Scraper (robots.txt + Fallback)")
        split_pane.add(web_card, weight=1)

        web_toolbar = tk.Frame(web_inner, bg="#ffffff")
        web_toolbar.pack(fill="x", pady=(0, 8))
        self._make_button(
            web_toolbar, "🌐 Fetch Exchange Rates", self._fetch_rates_ui, bg=PALETTE["primary"], hover_bg=PALETTE["primary_hover"]
        ).pack(side="left")

        self.rates_source_var = tk.StringVar(value="Click 'Fetch Exchange Rates' to load ECB / fallback currency table.")
        tk.Label(
            web_inner,
            textvariable=self.rates_source_var,
            bg="#ffffff",
            fg=PALETTE["text_muted"],
            wraplength=420,
            justify="left",
        ).pack(anchor="w", pady=(0, 8))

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

        rep_card, rep_inner = self._make_card(split_pane, "Reports & Exports", "CSV, TXT, PDF Statements & PNG Charts")
        split_pane.add(rep_card, weight=1)

        form_grid = tk.Frame(rep_inner, bg="#ffffff")
        form_grid.pack(fill="x", pady=(0, 8))

        default_acct = (
            self.service.list_accounts()[0].account_number if self.service.list_accounts() else "04021000000001"
        )
        self.rep_acct_var = tk.StringVar(value=default_acct)
        self.rep_start_var = tk.StringVar(value="2024-01-01")
        self.rep_end_var = tk.StringVar(value="2026-12-31")

        tk.Label(form_grid, text="Account:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=0, sticky="w", padx=3, pady=3
        )
        ttk.Entry(form_grid, textvariable=self.rep_acct_var, width=18).grid(row=0, column=1, sticky="w", padx=3, pady=3)
        tk.Label(form_grid, text="From:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=2, sticky="w", padx=3, pady=3
        )
        ttk.Entry(form_grid, textvariable=self.rep_start_var, width=12).grid(row=0, column=3, sticky="w", padx=3, pady=3)
        tk.Label(form_grid, text="To:", bg="#ffffff", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=4, sticky="w", padx=3, pady=3
        )
        ttk.Entry(form_grid, textvariable=self.rep_end_var, width=12).grid(row=0, column=5, sticky="w", padx=3, pady=3)

        export_btn_bar = tk.Frame(rep_inner, bg="#ffffff")
        export_btn_bar.pack(fill="x", pady=(0, 10))
        self._make_button(
            export_btn_bar,
            "📄 Statement (CSV/TXT/PDF)",
            self._export_statement_ui,
            bg=PALETTE["primary"],
            hover_bg=PALETTE["primary_hover"],
        ).pack(side="left", padx=(0, 4))
        self._make_button(
            export_btn_bar,
            "📊 Summary + Charts",
            self._export_summary_ui,
            bg=PALETTE["emerald"],
            hover_bg=PALETTE["emerald_hover"],
        ).pack(side="left", padx=4)
        self._make_button(
            export_btn_bar,
            "⚑ Fraud Report",
            self._export_fraud_ui,
            bg=PALETTE["danger"],
            hover_bg=PALETTE["danger_hover"],
        ).pack(side="left", padx=4)
        self._make_button(
            export_btn_bar,
            "📂 Open Folder",
            self._open_reports_folder,
            bg=PALETTE["slate_btn"],
            hover_bg=PALETTE["slate_btn_hover"],
        ).pack(side="left", padx=4)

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
        y_scroll = ttk.Scrollbar(preview_wrap, orient="vertical", command=self.report_preview.yview)
        self.report_preview.configure(yscrollcommand=y_scroll.set)
        self.report_preview.pack(side="left", fill="both", expand=True)
        y_scroll.pack(side="right", fill="y")

    def _fetch_rates_ui(self) -> None:
        # Fetch exchange rates and render currency rows into the rates Treeview
        def load() -> None:
            rates_payload = fetch_financial_rates()
            self.rates_source_var.set(
                f"Source: {rates_payload.get('source')} | Updated: {rates_payload.get('fetched_at')}"
            )
            self.rates_tree.delete(*self.rates_tree.get_children())
            for r_idx, rate_item in enumerate(rates_payload.get("rates", [])):
                inr_amount = float(rate_item.get("inr_value", 0.0))
                self.rates_tree.insert(
                    "",
                    "end",
                    values=(
                        rate_item["currency"],
                        rate_item["name"],
                        f"{float(rate_item['rate_per_eur']):.4f}",
                        f"₹{inr_amount:,.2f}",
                    ),
                    tags=("even" if r_idx % 2 == 0 else "odd",),
                )

        self._run_safely(load)

    def _set_preview_text(self, text: str) -> None:
        # Replace report preview text area contents
        self.report_preview.delete("1.0", tk.END)
        self.report_preview.insert("1.0", text)

    def _export_statement_ui(self) -> None:
        # Export account statement (CSV/TXT/PDF) and show preview + generated paths
        def run() -> None:
            export_res = self.reporter.generate_account_statement(
                self.service,
                self.rep_acct_var.get(),
                self.rep_start_var.get(),
                self.rep_end_var.get(),
                export_pdf=True,
            )
            self._set_preview_text(export_res["preview"])
            files_summary = "\n".join(f"{k.upper()}: {v}" for k, v in export_res["files"].items())
            messagebox.showinfo("Statement Exported", f"Generated files:\n{files_summary}", parent=self)

        self._run_safely(run)

    def _export_summary_ui(self) -> None:
        # Export financial summary report and charts for the selected period
        def run() -> None:
            summary_res = self.reporter.generate_financial_summary_report(
                self.service, period=self.period_var.get() or "M", include_charts=True
            )
            self._set_preview_text(summary_res["preview"])
            files_summary = "\n".join(f"{k}: {v}" for k, v in summary_res["files"].items())
            messagebox.showinfo("Summary Exported", f"Generated files:\n{files_summary}", parent=self)

        self._run_safely(run)

    def _export_fraud_ui(self) -> None:
        # Export suspicious transaction report and refresh UI state
        def run() -> None:
            fraud_res = self.reporter.generate_suspicious_report(self.service)
            self._set_preview_text(fraud_res["preview"])
            self.refresh_all_views()
            files_summary = "\n".join(f"{k.upper()}: {v}" for k, v in fraud_res["files"].items())
            messagebox.showinfo("Fraud Report Exported", f"Generated files:\n{files_summary}", parent=self)

        self._run_safely(run)

    def _open_reports_folder(self) -> None:
        # Ensure reports directory exists and open it in the OS file explorer
        abs_reports_dir = os.path.abspath(self.reporter.reports_dir)
        os.makedirs(abs_reports_dir, exist_ok=True)
        try:
            os.startfile(abs_reports_dir)  # type: ignore[attr-defined]
        except Exception as folder_exc:
            messagebox.showinfo("Reports Folder", f"Reports are saved in:\n{abs_reports_dir}\n({folder_exc})", parent=self)


def main() -> None:
    """Launch the modernized Tkinter Desktop GUI application."""
    desktop_app = BankingDesktopApp()
    desktop_app.mainloop()


if __name__ == "__main__":
    main()


Person 1 changes on git: main.py
"""Command-line menu-driven entry point for the FinVault + FinCore Banking System (Supabase + Local)."""

from typing import Optional

from analysis import (
    compare_transaction_types,
    get_period_statistics,
    overall_numpy_summary,
    top_accounts_by_volume,
    transactions_to_dataframe,
)
from exceptions import BankingError
from report_generator import ReportGenerator
from transaction_service import BankingService
from web_scraper import fetch_financial_rates, format_rates_table


def _prompt(prompt_label: str) -> str:
    # Read trimmed terminal input and gracefully handle EOF or Ctrl+C
    try:
        return input(prompt_label).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nInput cancelled.")
        return ""


def _print_header(section_title: str) -> None:
    # Print a formatted banner header for CLI menu sections
    print("\n" + "=" * 72)
    print(f"  {section_title}")
    print("=" * 72)


def handle_customer_menu(banking_service: BankingService) -> None:
    # Loop through customer KYC and account/FD/MF management actions
    while True:
        _print_header("CUSTOMER & ACCOUNT MANAGEMENT")
        print("1. Create Customer Profile (+ Primary Savings/Current Account)")
        print("2. View All Customers")
        print("3. Update Customer Profile")
        print("4. Delete Customer Profile")
        print("5. Open Account / Book FD / Mutual Fund")
        print("6. View All Accounts / Customer Accounts")
        print("7. Update Account Status (Active/Frozen/Closed)")
        print("0. Back to Main Menu")

        menu_choice = _prompt("Select option: ")
        try:
            if menu_choice == "1":
                # Register a new customer and issue a primary Savings or Current account
                cust_name = _prompt("Full Name: ")
                cust_phone = _prompt("10-digit Phone: ")
                cust_email = _prompt("Email: ")
                cust_address = _prompt("Address: ")
                cust_dob = _prompt("Date of Birth (YYYY-MM-DD, age 18+): ")
                branch_code = _prompt("Branch Code (0402/0118/0205/0310/0512) [0402]: ") or "0402"
                primary_acct_type = _prompt("Primary Account Type (Savings / Current) [Savings]: ") or "Savings"
                onboard_result = banking_service.create_customer_with_account(
                    cust_name, cust_phone, cust_email, cust_address, cust_dob, primary_acct_type, branch_code
                )
                created_cust, created_acct = onboard_result["customer"], onboard_result["account"]
                print(
                    f"\n[SUCCESS] Created {created_cust.customer_id}: {created_cust.name}\n"
                    f"  Primary {created_acct.account_type} A/C: {created_acct.account_number} (IFSC: {created_acct.ifsc_code})\n"
                    f"  ATM Card: {created_acct.atm_card_number} (PIN: {created_acct.atm_pin}) | "
                    f"Cheque: {created_acct.cheque_start_no}-{created_acct.cheque_end_no}"
                )

            elif menu_choice == "2":
                # Display all registered customers in a tabular view
                customer_list = banking_service.list_customers()
                if not customer_list:
                    print("No customers found.")
                else:
                    print(f"\n{'ID':<12} {'Name':<20} {'Phone':<12} {'Branch':<7} {'DOB':<12} {'Email'}")
                    print("-" * 82)
                    for cust_item in customer_list:
                        print(
                            f"{cust_item.customer_id:<12} {cust_item.name[:19]:<20} {cust_item.phone:<12} "
                            f"{cust_item.branch_code:<7} {cust_item.dob:<12} {cust_item.email}"
                        )

            elif menu_choice == "3":
                # Update non-blank profile fields for an existing customer ID
                target_cid = _prompt("Customer ID to update: ")
                print("(Leave any field blank to keep existing value)")
                updated_name = _prompt("New Name: ")
                updated_phone = _prompt("New 10-digit Phone: ")
                updated_email = _prompt("New Email: ")
                updated_address = _prompt("New Address: ")
                saved_cust = banking_service.update_customer(
                    target_cid,
                    updated_name or None,
                    updated_phone or None,
                    updated_email or None,
                    updated_address or None,
                )
                print(f"\n[SUCCESS] Updated Customer {saved_cust.customer_id}: {saved_cust.name}")

            elif menu_choice == "4":
                # Delete a customer profile by customer ID
                target_cid = _prompt("Customer ID to delete: ")
                deleted_cust = banking_service.delete_customer(target_cid)
                print(f"\n[SUCCESS] Deleted Customer {deleted_cust.customer_id} ({deleted_cust.name}).")

            elif menu_choice == "5":
                # Open a new Savings, Current, Fixed Deposit, or Mutual Fund account
                target_cid = _prompt("Customer ID: ")
                product_type = _prompt("Product Type (Savings / Current / FD / MutualFund): ")
                deposit_amt = _prompt("Deposit / Investment Amount: ")
                tenure_raw = _prompt("Tenure Months (for FD/MF, e.g. 12) [12]: ") or "12"
                tenure_months = int(tenure_raw)
                mf_scheme = _prompt("Mutual Fund Scheme (optional): ")
                funding_acct = _prompt("Funding Savings/Current A/C (required for FD/MF): ") or None
                opened_acct = banking_service.create_account(
                    target_cid,
                    product_type,
                    deposit_amt,
                    tenure_months,
                    mf_scheme,
                    funding_account_number=funding_acct,
                )
                print(
                    f"\n[SUCCESS] Opened {opened_acct.account_type} A/C {opened_acct.account_number} "
                    f"(IFSC {opened_acct.ifsc_code}) Balance: {opened_acct.balance:,.2f} | "
                    f"Est. Maturity: {opened_acct.maturity_amount:,.2f}"
                )

            elif menu_choice == "6":
                # List either accounts for a single customer or all accounts in the system
                filter_cid = _prompt("Enter Customer ID to filter (or press Enter for ALL accounts): ")
                matching_accounts = (
                    banking_service.get_customer_accounts(filter_cid)
                    if filter_cid
                    else banking_service.list_accounts()
                )
                if not matching_accounts:
                    print("No accounts found.")
                else:
                    print(f"\n{'Account No':<16} {'Cust ID':<12} {'Type':<11} {'IFSC':<12} {'Balance':>12} {'Status'}")
                    print("-" * 78)
                    for acct_item in matching_accounts:
                        print(
                            f"{acct_item.account_number:<16} {acct_item.customer_id:<12} {acct_item.account_type:<11} "
                            f"{acct_item.ifsc_code:<12} {acct_item.balance:>12,.2f} {acct_item.status}"
                        )

            elif menu_choice == "7":
                # Change an account's operational status (Active, Frozen, or Closed)
                target_acc_no = _prompt("Account Number: ")
                next_status = _prompt("New Status (Active / Frozen / Closed): ")
                status_acct = banking_service.update_account_status(target_acc_no, next_status)
                print(f"\n[SUCCESS] Account {status_acct.account_number} status is now '{status_acct.status}'.")

            elif menu_choice == "0":
                return
            else:
                print("[ERROR] Invalid menu option.")
        except (BankingError, ValueError) as menu_exc:
            print(f"\n[BANKING ERROR] {menu_exc}")
        except Exception as unexpected_exc:
            print(f"\n[UNEXPECTED ERROR] {unexpected_exc}")


def handle_transaction_menu(banking_service: BankingService) -> None:
    # Loop through deposit, withdrawal, transfer, queue, stack undo, and ledger operations
    while True:
        _print_header("TRANSACTIONS & DATA STRUCTURES")
        print("1. Deposit Money")
        print("2. Withdraw Money (Branch Slip / ATM Card / Cheque)")
        print("3. Fund Transfer")
        print("4. Balance, ATM & Cheque Enquiry")
        print("5. View Account Transaction History (Linked List)")
        print("6. Queue a Pending Transaction (FIFO Queue)")
        print(f"7. Process Pending Transaction Queue ({len(banking_service.pending_queue)} pending)")
        print("8. View Recent Completed Transactions (LIFO Stack)")
        print("9. Undo Last Transaction (LIFO Stack)")
        print("0. Back to Main Menu")

        tx_choice = _prompt("Select option: ")
        try:
            if tx_choice == "1":
                # Credit funds into a destination account
                dest_acc = _prompt("Destination Account Number: ")
                dep_amount = _prompt("Amount: ")
                ref_code = _prompt("Reference ID (blank to auto-generate): ")
                tx_note = _prompt("Description: ")
                created_tx = banking_service.deposit(dest_acc, dep_amount, ref_code or None, tx_note)
                print(
                    f"\n[SUCCESS] Deposit {created_tx.reference_id} | Amount: {created_tx.amount:,.2f} | "
                    f"Status: {created_tx.status}"
                )

            elif tx_choice == "2":
                # Withdraw funds via Branch Slip, ATM Card + PIN, or Cheque Leaf
                src_acc = _prompt("Source Account Number: ")
                wd_amount = _prompt("Amount: ")
                wd_channel = _prompt("Channel (Branch Slip / ATM Card / Cheque) [Branch Slip]: ") or "Branch Slip"
                atm_card_no = _prompt("ATM Card (16-digit, if ATM): ") if wd_channel.lower().startswith("atm") else ""
                atm_pin_code = _prompt("ATM PIN (4-digit, if ATM): ") if wd_channel.lower().startswith("atm") else ""
                cheque_leaf_no = _prompt("Cheque Leaf # (if Cheque): ") if wd_channel.lower().startswith("cheque") else ""
                ref_code = _prompt("Reference ID (blank to auto-generate): ")
                tx_note = _prompt("Description: ")
                created_tx = banking_service.withdrawal(
                    src_acc,
                    wd_amount,
                    ref_code or None,
                    tx_note,
                    channel=wd_channel,
                    atm_card_number=atm_card_no,
                    atm_pin=atm_pin_code,
                    cheque_number=cheque_leaf_no,
                )
                print(
                    f"\n[SUCCESS] Withdrawal {created_tx.reference_id} ({created_tx.channel}) | "
                    f"Amount: {created_tx.amount:,.2f} | Status: {created_tx.status}"
                )

            elif tx_choice == "3":
                # Transfer funds from a source account to a destination account
                src_acc = _prompt("Source Account Number: ")
                dest_acc = _prompt("Destination Account Number: ")
                xfer_amount = _prompt("Amount: ")
                ref_code = _prompt("Reference ID (blank to auto-generate): ")
                tx_note = _prompt("Description: ")
                created_tx = banking_service.transfer(src_acc, dest_acc, xfer_amount, ref_code or None, tx_note)
                print(
                    f"\n[SUCCESS] Transfer {created_tx.reference_id} | Amount: {created_tx.amount:,.2f} | "
                    f"Status: {created_tx.status}"
                )

            elif tx_choice == "4":
                # Display balance, branch/IFSC, holder, ATM card, and cheque book details
                lookup_acc = _prompt("Account Number: ")
                acct_info = banking_service.balance_enquiry(lookup_acc)
                print(
                    f"\nAccount : {acct_info['account_number']} ({acct_info['account_type']}) | "
                    f"IFSC: {acct_info['ifsc_code']}\n"
                    f"Holder  : {acct_info['customer_name']} ({acct_info['customer_id']})\n"
                    f"Status  : {acct_info['status']} | Opened: {acct_info['date_opened']}\n"
                    f"Balance : {acct_info['balance']:,.2f} | ATM: {acct_info['atm_card_number'] or '-'} | "
                    f"Cheque: {acct_info['cheque_range']}"
                )

            elif tx_choice == "5":
                # Print transaction history from the account's linked-list ledger
                history_acc = _prompt("Account Number: ")
                tx_history = banking_service.get_account_history(history_acc)
                if not tx_history:
                    print("No transactions recorded for this account.")
                else:
                    print(f"\n{'Ref ID':<18} {'Timestamp':<19} {'Type':<10} {'Channel':<12} {'Amount':>11} {'Status':<9}")
                    print("-" * 84)
                    for hist_tx in tx_history:
                        print(
                            f"{hist_tx.reference_id:<18} {hist_tx.timestamp[:19]:<19} {hist_tx.tx_type:<10} "
                            f"{hist_tx.channel[:11]:<12} {hist_tx.amount:>11,.2f} {hist_tx.status:<9}"
                        )

            elif tx_choice == "6":
                # Enqueue a pending transaction into the FIFO queue
                queued_type = _prompt("Type (Deposit / Withdrawal / Transfer): ")
                queued_src: Optional[str] = (
                    _prompt("Source Account Number: ")
                    if queued_type.strip().title() in {"Withdrawal", "Transfer"}
                    else None
                )
                queued_dst: Optional[str] = (
                    _prompt("Destination Account Number: ")
                    if queued_type.strip().title() in {"Deposit", "Transfer"}
                    else None
                )
                queued_amt = _prompt("Amount: ")
                queued_desc = _prompt("Description: ")
                queued_item = banking_service.enqueue_transaction(
                    queued_type, queued_amt, queued_src, queued_dst, description=queued_desc
                )
                print(
                    f"\n[QUEUED] {queued_item['reference_id']} added to FIFO queue. "
                    f"Size: {len(banking_service.pending_queue)}"
                )

            elif tx_choice == "7":
                # Process all transactions currently waiting in the FIFO queue
                if banking_service.pending_queue.is_empty():
                    print("Pending transaction queue is empty.")
                else:
                    processed_list = banking_service.process_pending_queue()
                    print(f"\n[PROCESSED] Executed {len(processed_list)} queued transaction(s) in FIFO order.")

            elif tx_choice == "8":
                # View the most recent completed transactions from the LIFO stack
                for stack_idx, stack_tx in enumerate(banking_service.view_recent_stack(10), start=1):
                    print(
                        f"  {stack_idx:>2}. {stack_tx.reference_id} | {stack_tx.timestamp} | "
                        f"{stack_tx.tx_type:<10} | {stack_tx.amount:>10,.2f} | {stack_tx.status}"
                    )

            elif tx_choice == "9":
                # Reverse the top transaction on the LIFO stack
                undone_tx = banking_service.undo_last_transaction()
                print(f"\n[UNDO SUCCESS] Reversed {undone_tx.tx_type} {undone_tx.reference_id} ({undone_tx.amount:,.2f}).")

            elif tx_choice == "0":
                return
            else:
                print("[ERROR] Invalid menu option.")
        except BankingError as tx_exc:
            print(f"\n[BANKING ERROR] {tx_exc}")
        except Exception as unexpected_exc:
            print(f"\n[UNEXPECTED ERROR] {unexpected_exc}")


def handle_fraud_and_analysis(banking_service: BankingService) -> None:
    # Loop through fraud scanning and statistical analytics reports
    while True:
        _print_header("FRAUD DETECTION & FINANCIAL ANALYSIS")
        print("1. Run Suspicious Transaction Scan")
        print("2. Overall NumPy Statistical Summary")
        print("3. Daily / Monthly / Yearly Transaction Statistics")
        print("4. Deposits vs Withdrawals vs Transfers Comparison")
        print("5. Top Accounts by Transaction Volume")
        print("0. Back to Main Menu")

        analysis_choice = _prompt("Select option: ")
        try:
            tx_table = transactions_to_dataframe(banking_service.transactions)
            if analysis_choice == "1":
                # Scan transactions for fraud rules and statistical outliers
                flagged_txs = banking_service.run_fraud_scan()
                print(
                    f"\nScan complete: {len(flagged_txs)} suspicious transaction(s) flagged "
                    f"out of {len(banking_service.transactions)}."
                )
                for flagged_tx in flagged_txs:
                    print(
                        f"\n* {flagged_tx.reference_id} | {flagged_tx.timestamp} | "
                        f"{flagged_tx.tx_type} | Amount: {flagged_tx.amount:,.2f}"
                    )
                    for flag_reason in flagged_tx.flag_reasons:
                        print(f"    Reason: {flag_reason}")

            elif analysis_choice == "2":
                # Print aggregate NumPy KPIs across transactions
                summary_kpis = overall_numpy_summary(tx_table)
                for kpi_key, kpi_val in summary_kpis.items():
                    kpi_label = kpi_key.replace("_", " ").title()
                    formatted_val = f"{kpi_val:,.2f}" if isinstance(kpi_val, float) else str(kpi_val)
                    print(f"  {kpi_label:<20}: {formatted_val}")

            elif analysis_choice == "3":
                # Print period-grouped statistics for Daily, Monthly, or Yearly buckets
                period_code = _prompt("Choose period - D (Daily), M (Monthly), Y (Yearly): ") or "M"
                period_stats = get_period_statistics(tx_table, period=period_code)
                print("\n" + (period_stats.to_string(index=False) if not period_stats.empty else "No data available."))

            elif analysis_choice == "4":
                # Compare transaction counts, totals, averages, and shares by transaction type
                type_comp = compare_transaction_types(tx_table)
                print("\n" + (type_comp.to_string(index=False) if not type_comp.empty else "No data available."))

            elif analysis_choice == "5":
                # Rank top accounts by total transaction volume
                top_limit = max(1, int(_prompt("Top accounts count [5]: ") or "5"))
                top_accounts = top_accounts_by_volume(tx_table, top_n=top_limit)
                print(
                    "\n" + (top_accounts.to_string(index=False) if not top_accounts.empty else "No data available.")
                )

            elif analysis_choice == "0":
                return
            else:
                print("[ERROR] Invalid menu option.")
        except (BankingError, ValueError) as analysis_exc:
            print(f"\n[ERROR] {analysis_exc}")


def handle_reports_menu(banking_service: BankingService, report_gen: ReportGenerator) -> None:
    # Loop through statement, financial summary, and fraud report export actions
    while True:
        _print_header("REPORTS & EXPORTS")
        print("1. Generate Account Statement (CSV, TXT & PDF)")
        print("2. Generate Financial Summary Report + Charts (TXT & PNG)")
        print("3. Generate Suspicious Transaction Report (TXT & CSV)")
        print("0. Back to Main Menu")

        report_choice = _prompt("Select option: ")
        try:
            if report_choice == "1":
                # Export an account statement for a date range
                stmt_acc = _prompt("Account Number: ")
                start_date_str = _prompt("Start Date (YYYY-MM-DD): ")
                end_date_str = _prompt("End Date (YYYY-MM-DD): ")
                stmt_result = report_gen.generate_account_statement(
                    banking_service, stmt_acc, start_date_str, end_date_str, export_pdf=True
                )
                print("\n" + stmt_result["preview"])
                for file_fmt, file_path in stmt_result["files"].items():
                    print(f"  {file_fmt.upper()}: {file_path}")

            elif report_choice == "2":
                # Export financial summary report and charts for the selected period
                summary_period = _prompt("Summary Period (D / M / Y, default M): ") or "M"
                summary_result = report_gen.generate_financial_summary_report(
                    banking_service, period=summary_period, include_charts=True
                )
                print("\n" + summary_result["preview"])
                for file_kind, file_path in summary_result["files"].items():
                    print(f"  {file_kind}: {file_path}")

            elif report_choice == "3":
                # Export suspicious transactions report in TXT and CSV formats
                fraud_result = report_gen.generate_suspicious_report(banking_service)
                print("\n" + fraud_result["preview"])
                for file_fmt, file_path in fraud_result["files"].items():
                    print(f"  {file_fmt.upper()}: {file_path}")

            elif report_choice == "0":
                return
        except (BankingError, ValueError) as report_exc:
            print(f"\n[ERROR] {report_exc}")


def main() -> None:
    # Initialize banking service and report generator, then run the top-level CLI loop
    banking_service = BankingService(data_dir="data")
    report_gen = ReportGenerator(reports_dir="data/reports")

    while True:
        _print_header("FINVAULT BANKING & FINANCIAL ANALYSIS SYSTEM")
        print(f"DB Mode: {banking_service.db_mode.upper()} ({banking_service.db.url})")
        print(
            f"Loaded : {len(banking_service.customers)} Customers | "
            f"{len(banking_service.account_directory)} Accounts | "
            f"{len(banking_service.transactions)} Transactions"
        )
        print("1. Customer & Account Management (Savings / Current / FD / MF)")
        print("2. Banking Transactions (Branch / ATM / Cheque / Queue / Undo)")
        print("3. Fraud Detection & Pandas/NumPy Financial Analysis")
        print("4. Live Web Financial Rates (Ethical Scraper + Fallback)")
        print("5. Generate Reports & Charts (CSV / TXT / PDF / PNG)")
        print("6. Connect / Configure Supabase Database")
        print("7. Seed / Reset Sample Dataset")
        print("0. Exit")

        main_choice = _prompt("Enter your choice: ")
        try:
            if main_choice == "1":
                handle_customer_menu(banking_service)
            elif main_choice == "2":
                handle_transaction_menu(banking_service)
            elif main_choice == "3":
                handle_fraud_and_analysis(banking_service)
            elif main_choice == "4":
                _print_header("PUBLIC FINANCIAL EXCHANGE RATES")
                print(format_rates_table(fetch_financial_rates()))
            elif main_choice == "5":
                handle_reports_menu(banking_service, report_gen)
            elif main_choice == "6":
                sb_url = _prompt("Supabase URL (https://xxxx.supabase.co): ")
                sb_key = _prompt("Supabase Secret / API Key: ")
                banking_service.connect_supabase(sb_url, sb_key, save_to_env=True)
                print(f"[SUCCESS] Connected to Supabase ({banking_service.db.url}).")
            elif main_choice == "7":
                seed_confirm = _prompt(f"Seed sample dataset into {banking_service.db_mode.upper()}? (yes/no): ").lower()
                if seed_confirm in {"y", "yes"}:
                    banking_service.seed_sample_data()
                    print("\n[SUCCESS] Sample dataset populated.")
            elif main_choice == "0":
                print("Thank you for using FinVault Banking System. Goodbye!")
                break
            else:
                print("[ERROR] Invalid choice.")
        except BankingError as banking_err:
            print(f"\n[BANKING ERROR] {banking_err}")
        except Exception as unexpected_err:
            print(f"\n[UNEXPECTED ERROR] {unexpected_err}")


if __name__ == "__main__":
    main()



Extra If needed :  models.py

"""Unified core banking models: Customer, Branch-Prefixed Account (Savings/Current/FD/MF), and Transaction."""

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple


BRANCH_DIRECTORY: Dict[str, Dict[str, str]] = {
    "0402": {"name": "Bengaluru MG Road Main", "ifsc": "FINC0000402", "city": "Bengaluru"},
    "0118": {"name": "Kolar Town Branch", "ifsc": "FINC0000118", "city": "Kolar"},
    "0205": {"name": "Indiranagar 100ft Road", "ifsc": "FINC0000205", "city": "Bengaluru"},
    "0310": {"name": "Chennai Anna Salai", "ifsc": "FINC0000310", "city": "Chennai"},
    "0512": {"name": "Mumbai Fort Corporate", "ifsc": "FINC0000512", "city": "Mumbai"},
}

PRODUCT_TYPE_CODES: Dict[str, str] = {
    "Savings": "10",
    "Current": "20",
    "FD": "30",
    "MutualFund": "40",
}

FD_RATE_BY_TENURE: Dict[int, float] = {
    6: 6.50,
    12: 7.10,
    24: 7.25,
    36: 7.40,
    60: 7.50,
}


def generate_customer_id() -> str:
    """Generate a unique CIF / Customer ID such as CIF-8F3A12."""
    # Build a 6-character uppercase hex suffix from a random UUID
    return f"CIF-{uuid.uuid4().hex[:6].upper()}"


def generate_branch_account_number(branch_code: str, account_type: str) -> str:
    """Generate a 14-digit branch-prefixed bank account number: [4-branch][2-product][8-serial]."""
    # Fall back to default branch "0402" and Savings product code "10" if unrecognized
    resolved_branch = branch_code if branch_code in BRANCH_DIRECTORY else "0402"
    product_code = PRODUCT_TYPE_CODES.get(account_type, "10")
    serial_num = int(uuid.uuid4().hex[:8], 16) % 100_000_000
    return f"{resolved_branch}{product_code}{serial_num:08d}"


def generate_atm_card_details() -> Tuple[str, str]:
    """Generate a 16-digit debit card number (starting 4591) and 4-digit PIN."""
    # Generate three 4-digit groups in range 1000..9999 after the 4591 BIN prefix
    seg1 = (int(uuid.uuid4().hex[:6], 16) % 9000) + 1000
    seg2 = (int(uuid.uuid4().hex[6:12], 16) % 9000) + 1000
    seg3 = (int(uuid.uuid4().hex[12:18], 16) % 9000) + 1000
    card_number = f"4591{seg1:04d}{seg2:04d}{seg3:04d}"
    card_pin = f"{(int(uuid.uuid4().hex[:4], 16) % 9000) + 1000:04d}"
    return card_number, card_pin


def generate_cheque_book(branch_code: str) -> Tuple[str, int, int]:
    """Generate a 25-leaf cheque book range for Savings/Current accounts."""
    # Compute starting leaf number and inclusive 25-leaf range (start_no through start_no + 24)
    first_leaf = ((int(uuid.uuid4().hex[:6], 16) % 800) + 100) * 1000 + 1
    last_leaf = first_leaf + 24
    return f"CHQ-{branch_code}", first_leaf, last_leaf


def generate_reference_id() -> str:
    """Generate a unique UTR / Transaction Reference ID such as UTR20261206A91C4E."""
    # Combine current YYYYMMDD date stamp with a 6-character uppercase hex token
    date_stamp = datetime.now().strftime("%Y%m%d")
    unique_token = uuid.uuid4().hex[:6].upper()
    return f"UTR{date_stamp}{unique_token}"


def calculate_returns(
    account_type: str,
    principal: float,
    interest_rate: float,
    tenure_months: int = 12,
    date_opened: Optional[str] = None,
) -> Tuple[float, float, str]:
    """Calculate projected interest/gain, maturity value, and maturity date."""
    # Parse base opening date or fall back to current date
    principal_amt = float(principal)
    annual_rate = float(interest_rate) / 100.0
    try:
        anchor_dt = datetime.strptime(date_opened[:10], "%Y-%m-%d") if date_opened else datetime.now()
    except ValueError:
        anchor_dt = datetime.now()

    if account_type == "FD":
        # Quarterly compounding over the configured FD tenure in months
        active_months = tenure_months if tenure_months > 0 else 12
        tenure_years = active_months / 12.0
        maturity_val = principal_amt * ((1.0 + annual_rate / 4.0) ** (4.0 * tenure_years))
        earned_interest = maturity_val - principal_amt
        maturity_dt = (anchor_dt + timedelta(days=int(round(30.4375 * active_months)))).strftime("%Y-%m-%d")
        return round(earned_interest, 2), round(maturity_val, 2), maturity_dt

    if account_type == "Savings":
        # Estimate 1-year quarterly compounded interest for Savings accounts
        maturity_val = principal_amt * ((1.0 + annual_rate / 4.0) ** 4.0)
        earned_interest = maturity_val - principal_amt
        maturity_dt = (anchor_dt + timedelta(days=365)).strftime("%Y-%m-%d")
        return round(earned_interest, 2), round(maturity_val, 2), maturity_dt

    if account_type == "MutualFund":
        # Project annual growth over tenure_months for Mutual Fund holdings
        active_months = tenure_months if tenure_months > 0 else 12
        tenure_years = active_months / 12.0
        maturity_val = principal_amt * ((1.0 + annual_rate) ** tenure_years)
        projected_gain = maturity_val - principal_amt
        maturity_dt = (anchor_dt + timedelta(days=int(round(30.4375 * active_months)))).strftime("%Y-%m-%d")
        return round(projected_gain, 2), round(maturity_val, 2), maturity_dt

    return 0.0, round(principal_amt, 2), "-"


@dataclass
class Customer:
    """Represents a bank customer KYC profile."""

    customer_id: str
    name: str
    phone: str
    email: str
    address: str
    dob: str  # Format: YYYY-MM-DD
    branch_code: str = "0402"
    kyc_status: str = "Verified"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> Dict[str, Any]:
        # Serialize Customer dataclass fields into a dictionary
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Customer":
        # Hydrate a Customer instance from dictionary or database row data
        return cls(
            customer_id=str(data["customer_id"]),
            name=str(data["name"]),
            phone=str(data["phone"]),
            email=str(data["email"]),
            address=str(data["address"]),
            dob=str(data["dob"]),
            branch_code=str(data.get("branch_code", "0402") or "0402"),
            kyc_status=str(data.get("kyc_status", "Verified") or "Verified"),
            created_at=str(data.get("created_at") or datetime.now().isoformat(timespec="seconds")),
        )


@dataclass
class Account:
    """Represents a Savings, Current, FD, or MutualFund account with ATM & Cheque instruments."""

    account_number: str
    customer_id: str
    account_type: str  # "Savings", "Current", "FD", "MutualFund"
    balance: float
    date_opened: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d"))
    status: str = "Active"
    customer_name: str = "Unknown"
    branch_code: str = "0402"
    ifsc_code: str = "FINC0000402"
    min_balance: float = 0.0
    interest_rate: float = 0.0
    tenure_months: int = 0
    maturity_amount: float = 0.0
    interest_earned: float = 0.0
    maturity_date: str = ""
    scheme_name: str = ""
    atm_card_number: str = ""
    atm_pin: str = ""
    cheque_book_prefix: str = ""
    cheque_start_no: int = 0
    cheque_end_no: int = 0
    used_cheques: List[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        # Normalize account type aliases and assign default product parameters
        normalized_type = self.account_type.strip().lower()
        if normalized_type in ("savings", "savings a/c"):
            self.account_type = "Savings"
            if self.min_balance == 0.0:
                self.min_balance = 1000.0
            if self.interest_rate == 0.0:
                self.interest_rate = 3.5
        elif normalized_type in ("current", "current a/c"):
            self.account_type = "Current"
            self.min_balance = 0.0
            self.interest_rate = 0.0
        elif normalized_type in ("fd", "fixed deposit"):
            self.account_type = "FD"
            if self.min_balance == 0.0:
                self.min_balance = 5000.0
            if self.interest_rate == 0.0:
                self.interest_rate = 7.1
            if self.tenure_months == 0:
                self.tenure_months = 12
        elif normalized_type in ("mutualfund", "mutual fund", "mutual_fund", "mf"):
            self.account_type = "MutualFund"
            if self.min_balance == 0.0:
                self.min_balance = 500.0
            if self.interest_rate == 0.0:
                self.interest_rate = 12.4
            if not self.scheme_name:
                self.scheme_name = "Bluechip Equity Growth Fund"
        else:
            self.account_type = self.account_type.capitalize()

        # Resolve branch IFSC code, round balance, and compute interest/maturity values
        if self.branch_code not in BRANCH_DIRECTORY:
            self.branch_code = "0402"
        self.ifsc_code = BRANCH_DIRECTORY[self.branch_code]["ifsc"]
        self.balance = round(float(self.balance), 2)

        self.recalculate_returns()

        # Issue ATM card/PIN and cheque book range for Savings and Current accounts
        if self.account_type in ("Savings", "Current"):
            if not self.atm_card_number:
                issued_card, issued_pin = generate_atm_card_details()
                self.atm_card_number = issued_card
                self.atm_pin = issued_pin
            if self.cheque_start_no == 0:
                chq_prefix, start_leaf, end_leaf = generate_cheque_book(self.branch_code)
                self.cheque_book_prefix = chq_prefix
                self.cheque_start_no = start_leaf
                self.cheque_end_no = end_leaf

    def recalculate_returns(self) -> None:
        """Refresh projected interest and maturity value whenever balance changes."""
        # Recompute interest_earned, maturity_amount, and maturity_date from current balance
        calc_interest, calc_maturity, calc_mat_date = calculate_returns(
            self.account_type,
            self.balance,
            self.interest_rate,
            self.tenure_months,
            self.date_opened,
        )
        self.interest_earned = calc_interest
        self.maturity_amount = calc_maturity
        self.maturity_date = calc_mat_date

    def to_dict(self) -> Dict[str, Any]:
        # Serialize Account dataclass fields into a dictionary
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Account":
        # Parse used_cheques whether stored as a JSON string or list of integers
        raw_used = data.get("used_cheques", [])
        if isinstance(raw_used, str):
            try:
                raw_used = json.loads(raw_used)
            except Exception:
                raw_used = []
        return cls(
            account_number=str(data["account_number"]),
            customer_id=str(data["customer_id"]),
            customer_name=str(data.get("customer_name") or "Unknown"),
            account_type=str(data.get("account_type", "Savings")),
            balance=float(data.get("balance", 0.0)),
            branch_code=str(data.get("branch_code") or "0402"),
            ifsc_code=str(data.get("ifsc_code") or "FINC0000402"),
            date_opened=str(data.get("date_opened") or datetime.now().strftime("%Y-%m-%d")),
            status=str(data.get("status") or "Active"),
            min_balance=float(data.get("min_balance", 0.0)),
            interest_rate=float(data.get("interest_rate", 0.0)),
            tenure_months=int(data.get("tenure_months", 0)),
            maturity_amount=float(data.get("maturity_amount", 0.0)),
            interest_earned=float(data.get("interest_earned", 0.0)),
            maturity_date=str(data.get("maturity_date", "")),
            scheme_name=str(data.get("scheme_name", "")),
            atm_card_number=str(data.get("atm_card_number", "")),
            atm_pin=str(data.get("atm_pin", "")),
            cheque_book_prefix=str(data.get("cheque_book_prefix", "")),
            cheque_start_no=int(data.get("cheque_start_no", 0)),
            cheque_end_no=int(data.get("cheque_end_no", 0)),
            used_cheques=[int(leaf) for leaf in (raw_used or [])],
        )


@dataclass
class Transaction:
    """Represents a financial transaction with channel (Branch Cash / ATM Card / Cheque / NEFT-IMPS)."""

    reference_id: str
    timestamp: str
    tx_type: str  # "Deposit", "Withdrawal", "Transfer"
    amount: float
    source_account: Optional[str] = None
    destination_account: Optional[str] = None
    status: str = "Success"
    description: str = ""
    flag_reasons: List[str] = field(default_factory=list)
    channel: str = "Branch Cash"
    instrument_number: str = ""
    account_holder_name: str = ""

    def __post_init__(self) -> None:
        # Round transaction amount to 2 decimal places and normalize tx_type casing
        self.amount = round(float(self.amount), 2)
        self.tx_type = self.tx_type.strip().capitalize()

    def to_dict(self) -> Dict[str, Any]:
        """Return dictionary suitable for Supabase JSONB and API serialization."""
        return {
            "reference_id": self.reference_id,
            "timestamp": self.timestamp,
            "tx_type": self.tx_type,
            "channel": self.channel,
            "instrument_number": self.instrument_number,
            "amount": self.amount,
            "source_account": self.source_account,
            "destination_account": self.destination_account,
            "account_holder_name": self.account_holder_name,
            "status": self.status,
            "description": self.description,
            "flag_reasons": list(self.flag_reasons),
        }

    def to_csv_dict(self) -> Dict[str, Any]:
        """Return flat string-friendly dictionary for CSV export."""
        # Flatten None accounts and join flag reasons with semicolons for CSV rows
        csv_row = self.to_dict()
        csv_row["source_account"] = self.source_account or ""
        csv_row["destination_account"] = self.destination_account or ""
        csv_row["flag_reasons"] = "; ".join(self.flag_reasons) if self.flag_reasons else ""
        return csv_row

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Transaction":
        # Parse flag_reasons from JSON list, Python list, or semicolon-delimited string
        raw_reasons = data.get("flag_reasons", [])
        if isinstance(raw_reasons, str):
            try:
                parsed_reasons = json.loads(raw_reasons)
                reason_list = (
                    [str(item).strip() for item in parsed_reasons if str(item).strip()]
                    if isinstance(parsed_reasons, list)
                    else []
                )
            except json.JSONDecodeError:
                reason_list = [part.strip() for part in raw_reasons.split(";") if part.strip()]
        elif isinstance(raw_reasons, list):
            reason_list = [str(item).strip() for item in raw_reasons if str(item).strip()]
        else:
            reason_list = []

        src_acc = data.get("source_account") or None
        dst_acc = data.get("destination_account") or None
        return cls(
            reference_id=str(data["reference_id"]),
            timestamp=str(data["timestamp"]),
            tx_type=str(data["tx_type"]),
            amount=float(data["amount"]),
            source_account=str(src_acc) if src_acc else None,
            destination_account=str(dst_acc) if dst_acc else None,
            status=str(data.get("status") or "Success"),
            description=str(data.get("description") or ""),
            flag_reasons=reason_list,
            channel=str(data.get("channel") or "Branch Cash"),
            instrument_number=str(data.get("instrument_number") or ""),
            account_holder_name=str(data.get("account_holder_name") or ""),
        )

