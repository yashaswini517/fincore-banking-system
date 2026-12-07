"""HTTP web server & REST API for the combined FinVault + FINCORE Banking Portal (Supabase + Local)."""

import io
import json
import mimetypes
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from analysis import (
    FinancialAnalyzer,
    compare_transaction_types,
    filter_df_for_period_scope,
    get_period_statistics,
    overall_numpy_summary,
    top_accounts_by_volume,
    transactions_to_dataframe,
)
from exceptions import BankingError, DataStorageError
from fraud_detection import FraudDetector
from models import BRANCH_DIRECTORY, FD_RATE_BY_TENURE
from report_generator import ReportGenerator
from transaction_service import BankingService
from validators import validate_date_str
from web_scraper import FinancialWebExtractor

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"
REPORTS_DIR = BASE_DIR / "data" / "reports"

detector = FraudDetector()
reporter = ReportGenerator(reports_dir=str(REPORTS_DIR))
scraper = FinancialWebExtractor(cache_file=str(BASE_DIR / "data" / "market_rates_cache.json"))

service: Optional[BankingService] = None
startup_error: Optional[str] = None

try:
    service = BankingService(data_dir=str(BASE_DIR / "data"), fraud_detector=detector)
except DataStorageError as exc:
    startup_error = str(exc)


class BankingRequestHandler(BaseHTTPRequestHandler):
    """Serves FinCore/FinVault web portal assets and JSON REST endpoints."""

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, file_path: Path, content_type: str) -> None:
        if not file_path.exists():
            self.send_error(404, "File not found")
            return
        data = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def _require_service(self) -> BankingService:
        global service, startup_error
        if service is not None:
            return service
        service = BankingService(data_dir=str(BASE_DIR / "data"), fraud_detector=detector)
        startup_error = None
        return service

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if path in ("/", "/index.html"):
                return self._send_file(FRONTEND_DIR / "index.html", "text/html; charset=utf-8")
            if path == "/style.css":
                return self._send_file(FRONTEND_DIR / "style.css", "text/css; charset=utf-8")
            if path == "/app.js":
                return self._send_file(FRONTEND_DIR / "app.js", "application/javascript; charset=utf-8")

            if path == "/api/meta":
                return self._send_json(
                    {
                        "branches": BRANCH_DIRECTORY,
                        "fd_rates": FD_RATE_BY_TENURE,
                    }
                )

            if path == "/api/reports/file":
                filename = Path(qs.get("name", [""])[0]).name
                target = REPORTS_DIR / filename
                if not filename or not target.exists():
                    return self._send_json({"error": "Report file not found."}, status=404)
                ctype, _ = mimetypes.guess_type(str(target))
                return self._send_file(target, ctype or "application/octet-stream")

            svc = self._require_service()

            if path == "/api/overview":
                accounts = svc.list_accounts()
                flagged = detector.scan_all_transactions_dicts(svc.transactions)
                by_type = {"Savings": 0.0, "Current": 0.0, "FD": 0.0, "MutualFund": 0.0}
                for a in accounts:
                    by_type[a.account_type] = round(by_type.get(a.account_type, 0.0) + a.balance, 2)
                total_aum = round(sum(a.balance for a in accounts), 2)
                return self._send_json(
                    {
                        "customers_count": len(svc.customers),
                        "accounts_count": len(accounts),
                        "transactions_count": len(svc.transactions),
                        "flagged_count": len(flagged),
                        "total_balance": total_aum,
                        "product_balances": by_type,
                        "queue_size": len(svc.pending_queue),
                        "stack_size": len(svc.recent_stack),
                        "db_mode": svc.db_mode,
                        "supabase_url": svc.db.url,
                    }
                )

            if path == "/api/customers":
                customers_out = []
                for c in svc.list_customers():
                    c_dict = c.to_dict()
                    accs = svc.account_directory.by_customer(c.customer_id)
                    c_dict["accounts"] = [a.to_dict() for a in accs]
                    c_dict["total_holdings"] = round(sum(a.balance for a in accs), 2)
                    customers_out.append(c_dict)
                return self._send_json({"customers": customers_out})

            if path == "/api/accounts":
                q = qs.get("q", [""])[0]
                matched = svc.search_accounts(q) if q else svc.list_accounts()
                return self._send_json({"accounts": [a.to_dict() for a in matched]})

            if path == "/api/balance":
                acc_num = qs.get("account", [""])[0]
                info = svc.balance_enquiry(acc_num)
                return self._send_json({"balance_info": info})

            if path == "/api/transactions":
                acc_num = qs.get("account", [None])[0]
                if acc_num:
                    txs = svc.get_account_history(acc_num)
                else:
                    txs = list(reversed(svc.transactions[-120:]))
                return self._send_json({"transactions": [t.to_dict() for t in txs]})

            if path == "/api/stack":
                recent = svc.recent_stack.view_recent(10)
                return self._send_json(
                    {
                        "stack": [t.to_dict() for t in recent],
                        "queue": svc.pending_queue.list_pending(),
                    }
                )

            if path == "/api/fraud":
                flagged = detector.scan_all_transactions_dicts(svc.transactions)
                return self._send_json({"flagged": flagged})

            if path == "/api/analysis/chart":
                period = qs.get("period", ["monthly"])[0]
                df = transactions_to_dataframe(svc.transactions)
                period_df = get_period_statistics(df, period=period)
                scoped_df, scope_label = filter_df_for_period_scope(df, period=period)
                type_df = compare_transaction_types(scoped_df)
                top_df = top_accounts_by_volume(scoped_df, top_n=5)

                fig = Figure(figsize=(13.5, 4.0), dpi=130, facecolor="#ffffff")
                FigureCanvasAgg(fig)
                ax1 = fig.add_subplot(131)
                ax2 = fig.add_subplot(132)
                ax3 = fig.add_subplot(133)

                for ax in (ax1, ax2, ax3):
                    ax.spines["top"].set_visible(False)
                    ax.spines["right"].set_visible(False)
                    ax.grid(axis="y", linestyle="--", alpha=0.35)

                p_label = {"daily": "Daily", "monthly": "Monthly", "yearly": "Yearly"}.get(
                    period.lower(), "Monthly"
                )
                if not period_df.empty:
                    plot_df = period_df.tail(20) if period.lower() in {"d", "daily"} else period_df
                    labels = plot_df["period"].astype(str).tolist()
                    x_pos = list(range(len(labels)))
                    ax1.bar(x_pos, plot_df["total_amount"], color="#2563eb")
                    title_suffix = " (Recent Days)" if period.lower() in {"d", "daily"} and len(period_df) > 20 else ""
                    ax1.set_title(f"{p_label} Volume{title_suffix}", fontsize=11, fontweight="bold", color="#0f172a")
                    step = max(1, (len(labels) + 6) // 7)
                    tick_idx = x_pos[::step]
                    ax1.set_xticks(tick_idx)
                    ax1.set_xticklabels([labels[i] for i in tick_idx], rotation=35, ha="right", fontsize=8)
                    ax1.tick_params(axis="y", labelsize=8.5)
                else:
                    ax1.set_title(f"{p_label} Volume (No Data)", fontsize=10.5, fontweight="bold")

                if not type_df.empty:
                    color_map = {"Deposit": "#10b981", "Withdrawal": "#f43f5e", "Transfer": "#3b82f6"}
                    colors = [color_map.get(t, "#64748b") for t in type_df["tx_type"]]
                    ax2.bar(type_df["tx_type"], type_df["total_amount"], color=colors, width=0.52)
                    ax2.set_title(f"Type Comparison ({scope_label})", fontsize=10.5, fontweight="bold", color="#0f172a")
                    ax2.tick_params(axis="both", labelsize=9)
                else:
                    ax2.set_title("Type Comparison (No Data)", fontsize=10.5, fontweight="bold")

                if not top_df.empty:
                    top5 = top_df.head(5).iloc[::-1]
                    ax3.barh(top5["account_number"], top5["total_volume"], color="#7c3aed", height=0.55)
                    ax3.set_title(f"Top 5 Accounts ({scope_label})", fontsize=10.5, fontweight="bold", color="#0f172a")
                    ax3.grid(axis="x", linestyle="--", alpha=0.35)
                    ax3.grid(axis="y", visible=False)
                    ax3.tick_params(axis="both", labelsize=8.5)
                else:
                    ax3.set_title("Top 5 Accounts (No Data)", fontsize=10.5, fontweight="bold")

                fig.tight_layout(pad=1.8)
                buf = io.BytesIO()
                try:
                    fig.savefig(
                        buf,
                        format="png",
                        dpi=130,
                        bbox_inches="tight",
                        facecolor="#ffffff",
                    )
                    img_bytes = buf.getvalue()
                finally:
                    buf.close()
                    fig.clear()

                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Cache-Control", "no-store, max-age=0")
                self.send_header("Content-Length", str(len(img_bytes)))
                self.end_headers()
                self.wfile.write(img_bytes)
                return

            if path == "/api/analysis":
                period = qs.get("period", ["monthly"])[0]
                analyzer = FinancialAnalyzer(svc.transactions)
                df = transactions_to_dataframe(svc.transactions)
                numpy_kpis = overall_numpy_summary(df)
                stats = analyzer.period_stats(period).to_dict(orient="records")
                scoped_df, scope_label = filter_df_for_period_scope(df, period=period)
                scoped_analyzer = FinancialAnalyzer([])
                scoped_analyzer.df = scoped_df
                types = scoped_analyzer.type_comparison().to_dict(orient="records")
                top_accs = scoped_analyzer.top_accounts_by_volume(5).to_dict(orient="records")
                return self._send_json(
                    {
                        "period": period,
                        "scope_label": scope_label,
                        "numpy_kpis": numpy_kpis,
                        "period_stats": stats,
                        "type_comparison": types,
                        "top_accounts": top_accs,
                    }
                )

            if path == "/api/rates":
                rates, mode = scraper.fetch_market_rates()
                return self._send_json({"rates": rates, "mode": mode})

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)

        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            print("[FINVAULT-WEB] Client disconnected during GET response.")

        except (BankingError, ValueError) as exc:
            try:
                self._send_json({"error": str(exc)}, status=400)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                print("[FINVAULT-WEB] Client disconnected before GET error response.")

        except Exception as exc:
            print(f"[FINVAULT-WEB] GET error: {exc}")
            try:
                self._send_json({"error": f"Server error: {exc}"}, status=500)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                print("[FINVAULT-WEB] Client disconnected before GET error response.")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
            svc = self._require_service()

            if path == "/api/supabase/connect":
                url = body.get("supabase_url", "").strip()
                key = body.get("api_key", "").strip()
                push_data = bool(body.get("push_data", True))

                old_customers = list(svc.customers.values())
                old_accounts = svc.list_accounts()
                old_txs = list(svc.transactions)

                svc.connect_supabase(url, key, save_to_env=True, env_path=BASE_DIR / ".env")
                pushed = None
                if push_data and not svc.customers and old_customers:
                    for c in old_customers:
                        svc.db.upsert_customer(c)
                    for a in old_accounts:
                        svc.db.upsert_account(a)
                    for tx in old_txs:
                        svc.db.upsert_transaction(tx)
                    svc.load_all_data()
                    pushed = len(svc.transactions)
                elif push_data and not svc.customers:
                    svc.seed_sample_data()
                    pushed = len(svc.transactions)

                return self._send_json(
                    {
                        "message": (
                            f"Connected to Supabase ({svc.db.url})."
                            + (f" Synced {pushed} transactions." if pushed is not None else "")
                        ),
                        "db_mode": svc.db_mode,
                        "supabase_url": svc.db.url,
                    }
                )

            if path == "/api/supabase/seed":
                svc.seed_sample_data()
                return self._send_json(
                    {
                        "message": (
                            f"Seeded {len(svc.customers)} customers, {len(svc.account_directory)} accounts, "
                            f"and {len(svc.transactions)} transactions into {svc.db_mode.upper()}."
                        )
                    }
                )

            if path == "/api/customers":
                created = svc.create_customer_with_account(
                    name=body.get("name", ""),
                    phone=body.get("phone", ""),
                    email=body.get("email", ""),
                    address=body.get("address", ""),
                    dob=body.get("dob", ""),
                    primary_account_type=body.get("primary_account_type", "Savings"),
                    branch_code=body.get("branch_code", "0402"),
                )
                cust = created["customer"]
                acc = created["account"]
                return self._send_json(
                    {
                        "message": (
                            f"Customer {cust.name} ({cust.customer_id}) added with "
                            f"{acc.account_type} A/C {acc.account_number}."
                        ),
                        "customer": cust.to_dict(),
                        "account": acc.to_dict(),
                    },
                    status=201,
                )

            if path == "/api/customers/update":
                cust = svc.update_customer(
                    body.get("customer_id", ""),
                    name=body.get("name"),
                    phone=body.get("phone"),
                    email=body.get("email"),
                    address=body.get("address"),
                    dob=body.get("dob"),
                )
                return self._send_json({"message": f"Customer {cust.customer_id} updated.", "customer": cust.to_dict()})

            if path == "/api/customers/delete":
                cname = body.get("customer_name", "").strip()
                acc_no = body.get("account_number", "").strip()
                cid = body.get("customer_id", "").strip()
                if cname and acc_no:
                    cust = svc.delete_customer_verified(cname, acc_no)
                    return self._send_json(
                        {"message": f"Verified & deleted customer {cust.name} ({cust.customer_id}) and linked accounts."}
                    )
                if cid:
                    svc.delete_customer(cid)
                    return self._send_json({"message": f"Customer {cid} removed."})
                return self._send_json(
                    {"error": "Provide both Customer Name and Account Number to delete a user account."},
                    status=400,
                )

            if path == "/api/accounts/status":
                acc = svc.update_account_status(body.get("account_number", ""), body.get("status", "Active"))
                return self._send_json(
                    {"message": f"Account {acc.account_number} status updated to {acc.status}.", "account": acc.to_dict()}
                )

            if path == "/api/accounts/close":
                cname = body.get("customer_name", "").strip()
                acc_no = body.get("account_number", "").strip()
                acc = svc.close_account_verified(cname, acc_no)
                return self._send_json(
                    {"message": f"Closed & deleted {acc.account_type} A/C {acc.account_number} ({acc.customer_name})."}
                )

            if path == "/api/accounts":
                acc = svc.create_account(
                    body.get("customer_id", ""),
                    body.get("account_type", "Savings"),
                    body.get("initial_deposit", 0),
                    tenure_months=int(body.get("tenure_months") or 0),
                    scheme_name=body.get("scheme_name", ""),
                    branch_code=body.get("branch_code") or None,
                    funding_account_number=body.get("funding_account_number") or None,
                )
                return self._send_json(
                    {
                        "message": f"{acc.account_type} A/C {acc.account_number} created for {acc.customer_name}.",
                        "account": acc.to_dict(),
                    },
                    status=201,
                )

            if path == "/api/transactions/deposit":
                tx = svc.deposit(
                    body.get("account_number", ""),
                    body.get("amount", 0),
                    reference_id=body.get("reference_id") or None,
                    description=body.get("description") or "Branch cash / NEFT deposit",
                    channel=body.get("channel") or "Branch Cash",
                )
                return self._send_json({"message": f"Deposit {tx.reference_id} ({tx.status}) saved.", "transaction": tx.to_dict()})

            if path == "/api/transactions/withdraw":
                tx = svc.withdraw(
                    body.get("account_number", ""),
                    body.get("amount", 0),
                    reference_id=body.get("reference_id") or None,
                    description=body.get("description") or "Account withdrawal",
                    channel=body.get("channel") or "Branch Slip",
                    atm_card_number=body.get("atm_card_number", ""),
                    atm_pin=body.get("atm_pin", ""),
                    cheque_number=body.get("cheque_number", ""),
                )
                return self._send_json(
                    {"message": f"Withdrawal via {tx.channel} ({tx.reference_id}) -> {tx.status}.", "transaction": tx.to_dict()}
                )

            if path == "/api/transactions/transfer":
                tx = svc.transfer(
                    body.get("source_account", ""),
                    body.get("destination_account", ""),
                    body.get("amount", 0),
                    reference_id=body.get("reference_id") or None,
                    description=body.get("description") or "IMPS / NEFT transfer",
                    channel=body.get("channel") or "IMPS / NEFT",
                )
                return self._send_json({"message": f"Transfer {tx.reference_id} ({tx.status}) saved.", "transaction": tx.to_dict()})

            if path == "/api/queue/enqueue":
                size = svc.enqueue_pending_transaction(body)
                return self._send_json({"message": f"Added to FIFO queue (Queue depth: {size})."})

            if path == "/api/queue/process":
                tx = svc.process_next_pending_transaction()
                if not tx:
                    return self._send_json({"message": "Pending queue is empty."})
                return self._send_json({"message": f"Processed {tx.reference_id} -> {tx.status}.", "transaction": tx.to_dict()})

            if path == "/api/queue/process_all":
                txs = svc.process_pending_queue()
                return self._send_json({"message": f"Processed {len(txs)} queued transaction(s) in FIFO order."})

            if path == "/api/stack/undo":
                tx = svc.undo_last_transaction()
                return self._send_json({"message": f"Reversed {tx.reference_id} ({tx.tx_type} {tx.amount:,.2f})."})

            if path == "/api/fraud/scan":
                flagged = svc.run_fraud_scan()
                return self._send_json({"message": f"Fraud scan complete: {len(flagged)} transaction(s) flagged."})

            if path == "/api/reports/statement":
                acc = svc.get_account(body.get("account_number", ""))
                sd = validate_date_str(body.get("start_date"), "Start date", allow_empty=True)
                ed = validate_date_str(body.get("end_date"), "End date", allow_empty=True)
                paths = reporter.export_account_statement(acc, svc.transactions, sd, ed)
                return self._send_json(
                    {
                        "message": "Account statement exported (CSV, TXT & PDF).",
                        "files": {k: str(v) for k, v in paths.items()},
                        "downloads": {k: f"/api/reports/file?name={Path(v).name}" for k, v in paths.items()},
                    }
                )

            if path == "/api/reports/summary":
                period = body.get("period", "monthly")
                analyzer = FinancialAnalyzer(svc.transactions)
                out = reporter.export_financial_summary(analyzer, period=period)
                valid_files = {k: str(v) for k, v in out.items() if v is not None}
                return self._send_json(
                    {
                        "message": "Financial summary & charts exported.",
                        "files": valid_files,
                        "downloads": {k: f"/api/reports/file?name={Path(v).name}" for k, v in valid_files.items()},
                    }
                )

            if path == "/api/reports/suspicious":
                flagged = detector.scan_all_transactions_dicts(svc.transactions)
                p = reporter.export_suspicious_report(flagged)
                return self._send_json(
                    {
                        "message": "Suspicious report exported.",
                        "files": {"txt": str(p)},
                        "downloads": {"txt": f"/api/reports/file?name={Path(p).name}"},
                    }
                )

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)

        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            print("[FINVAULT-WEB] Client disconnected during POST response.")

        except (BankingError, ValueError) as exc:
            try:
                self._send_json({"error": str(exc)}, status=400)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                print("[FINVAULT-WEB] Client disconnected before POST error response.")

        except Exception as exc:
            print(f"[FINVAULT-WEB] POST error: {exc}")
            try:
                self._send_json({"error": f"Server error: {exc}"}, status=500)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                print("[FINVAULT-WEB] Client disconnected before POST error response.")

    def log_message(self, format: str, *args) -> None:
        print(f"[FINVAULT-WEB] {self.address_string()} - {format % args}")


def run_web(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = HTTPServer((host, port), BankingRequestHandler)
    print("=" * 68)
    print(f" FinVault + FinCore Web Portal running at: http://{host}:{port}")
    if service is not None:
        print(f" Database Mode: {service.db_mode.upper()} ({service.db.url})")
    else:
        print(f" WARNING: {startup_error}")
    print(" Press Ctrl+C to stop the server.")
    print("=" * 68)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
        server.server_close()


if __name__ == "__main__":
    run_web()
