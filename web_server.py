"""HTTP web server & REST API for FINCORE Core Banking Portal (Supabase + Branch Prefixes + ATM/Cheque)."""

from http.server import HTTPServer, BaseHTTPRequestHandler
import json
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse, parse_qs

from analysis import FinancialAnalyzer
from exceptions import BankingError, DataPersistenceError
from fraud_detection import FraudDetector
from models import BRANCH_DIRECTORY
from report_generator import ReportGenerator
from transaction_service import BankingService, FD_RATE_BY_TENURE
from validators import validate_date_str
from web_scraper import FinancialWebExtractor

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"

detector = FraudDetector()
reporter = ReportGenerator(output_dir=str(BASE_DIR / "data"))
scraper = FinancialWebExtractor(cache_file=str(BASE_DIR / "data" / "market_rates_cache.json"))

service: Optional[BankingService] = None
startup_error: Optional[str] = None

try:
    service = BankingService(data_dir=str(BASE_DIR / "data"), fraud_detector=detector)
except DataPersistenceError as exc:
    startup_error = str(exc)


class BankingRequestHandler(BaseHTTPRequestHandler):
    """Serves static light-mode banking portal assets and JSON REST endpoints."""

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
        try:
            service = BankingService(data_dir=str(BASE_DIR / "data"), fraud_detector=detector)
            startup_error = None
            return service
        except DataPersistenceError as exc:
            startup_error = str(exc)
            raise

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
                return self._send_json({
                    "branches": BRANCH_DIRECTORY,
                    "fd_rates": FD_RATE_BY_TENURE,
                })

            svc = self._require_service()

            if path == "/api/overview":
                accounts = svc.list_accounts()
                flagged = detector.scan_all_transactions(svc.transactions)
                by_type = {"Savings": 0.0, "Current": 0.0, "FD": 0.0, "MutualFund": 0.0}
                for a in accounts:
                    by_type[a.account_type] = round(by_type.get(a.account_type, 0.0) + a.balance, 2)
                total_aum = round(sum(a.balance for a in accounts), 2)
                return self._send_json({
                    "customers_count": len(svc.customers),
                    "accounts_count": len(accounts),
                    "transactions_count": len(svc.transactions),
                    "flagged_count": len(flagged),
                    "total_balance": total_aum,
                    "product_balances": by_type,
                    "queue_size": len(svc.pending_queue),
                    "stack_size": len(svc.recent_stack),
                    "supabase_url": svc.db.url,
                })

            if path == "/api/customers":
                customers_out = []
                for c in svc.list_customers():
                    c_dict = c.to_dict()
                    accs = svc.account_map.by_customer(c.customer_id)
                    c_dict["accounts"] = [a.to_dict() for a in accs]
                    c_dict["total_holdings"] = round(sum(a.balance for a in accs), 2)
                    customers_out.append(c_dict)
                return self._send_json({"customers": customers_out})

            if path == "/api/accounts":
                q = qs.get("q", [""])[0]
                matched = svc.search_accounts(q) if q else svc.list_accounts()
                return self._send_json({"accounts": [a.to_dict() for a in matched]})

            if path == "/api/transactions":
                acc_num = qs.get("account", [None])[0]
                if acc_num:
                    txs = svc.get_account_history(acc_num)
                else:
                    txs = list(reversed(svc.transactions[-120:]))
                return self._send_json({"transactions": [t.to_dict() for t in txs]})

            if path == "/api/stack":
                recent = svc.recent_stack.recent(10)
                return self._send_json({
                    "stack": [t.to_dict() for t in recent],
                    "queue": svc.pending_queue.to_list(),
                })

            if path == "/api/fraud":
                flagged = detector.scan_all_transactions(svc.transactions)
                return self._send_json({"flagged": flagged})

            if path == "/api/analysis":
                period = qs.get("period", ["monthly"])[0]
                analyzer = FinancialAnalyzer(svc.transactions)
                stats = analyzer.period_stats(period).to_dict(orient="records")
                types = analyzer.type_comparison().to_dict(orient="records")
                top_accs = analyzer.top_accounts_by_volume(5).to_dict(orient="records")
                return self._send_json({
                    "period": period,
                    "period_stats": stats,
                    "type_comparison": types,
                    "top_accounts": top_accs,
                })

            if path == "/api/rates":
                rates, mode = scraper.fetch_market_rates()
                return self._send_json({"rates": rates, "mode": mode})

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)

        except (BankingError, ValueError) as exc:
            self._send_json({"error": str(exc)}, status=400)
        except Exception as exc:
            self._send_json({"error": f"Server error: {exc}"}, status=500)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
            svc = self._require_service()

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
                return self._send_json({
                    "message": f"Customer {cust.name} ({cust.customer_id}) added with {acc.account_type} A/C {acc.account_number} (Balance ₹0.00 — deposit funds first to book FD/MF).",
                    "customer": cust.to_dict(),
                    "account": acc.to_dict(),
                }, status=201)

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
                    return self._send_json({
                        "message": f"Verified & deleted customer {cust.name} ({cust.customer_id}) and linked accounts."
                    })
                if cid:
                    svc.delete_customer(cid)
                    return self._send_json({"message": f"Customer {cid} removed."})
                return self._send_json(
                    {"error": "Provide both Customer Name and Account Number to delete a user account."},
                    status=400,
                )

            if path == "/api/accounts/close":
                cname = body.get("customer_name", "").strip()
                acc_no = body.get("account_number", "").strip()
                acc = svc.close_account_verified(cname, acc_no)
                return self._send_json({
                    "message": f"Closed & deleted {acc.account_type} A/C {acc.account_number} ({acc.customer_name})."
                })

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
                return self._send_json({
                    "message": f"{acc.account_type} A/C {acc.account_number} created for {acc.customer_name}.",
                    "account": acc.to_dict(),
                }, status=201)

            if path == "/api/transactions/deposit":
                tx = svc.deposit(
                    body.get("account_number", ""),
                    body.get("amount", 0),
                    description=body.get("description") or "Branch cash / NEFT deposit",
                    channel=body.get("channel") or "Branch Cash",
                )
                return self._send_json({"message": f"Deposit {tx.reference_id} ({tx.status}) saved.", "transaction": tx.to_dict()})

            if path == "/api/transactions/withdraw":
                tx = svc.withdraw(
                    body.get("account_number", ""),
                    body.get("amount", 0),
                    description=body.get("description") or "Account withdrawal",
                    channel=body.get("channel") or "Branch Slip",
                    atm_card_number=body.get("atm_card_number", ""),
                    atm_pin=body.get("atm_pin", ""),
                    cheque_number=body.get("cheque_number", ""),
                )
                return self._send_json({"message": f"Withdrawal via {tx.channel} ({tx.reference_id}) -> {tx.status}.", "transaction": tx.to_dict()})

            if path == "/api/transactions/transfer":
                tx = svc.transfer(
                    body.get("source_account", ""),
                    body.get("destination_account", ""),
                    body.get("amount", 0),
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

            if path == "/api/stack/undo":
                tx = svc.undo_last_transaction()
                if not tx:
                    return self._send_json({"message": "Stack is empty — nothing to undo."})
                return self._send_json({"message": f"Reversed {tx.reference_id} ({tx.tx_type} ₹{tx.amount:,.2f})."})

            if path == "/api/reports/statement":
                acc = svc.get_account(body.get("account_number", ""))
                sd = validate_date_str(body.get("start_date"), "Start date")
                ed = validate_date_str(body.get("end_date"), "End date")
                paths = reporter.export_account_statement(acc, svc.transactions, sd, ed)
                return self._send_json({
                    "message": "Account statement exported.",
                    "files": {k: str(v) for k, v in paths.items()},
                })

            if path == "/api/reports/summary":
                period = body.get("period", "monthly")
                analyzer = FinancialAnalyzer(svc.transactions)
                out = reporter.export_financial_summary(analyzer, period=period)
                return self._send_json({
                    "message": "Financial summary exported.",
                    "files": {k: str(v) for k, v in out.items() if v is not None},
                })

            if path == "/api/reports/suspicious":
                flagged = detector.scan_all_transactions(svc.transactions)
                p = reporter.export_suspicious_report(flagged)
                return self._send_json({
                    "message": "Suspicious report exported.",
                    "files": {"txt": str(p)},
                })

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)

        except (BankingError, ValueError) as exc:
            self._send_json({"error": str(exc)}, status=400)
        except Exception as exc:
            self._send_json({"error": f"Server error: {exc}"}, status=500)

    def log_message(self, format: str, *args) -> None:
        print(f"[FINCORE-CORE] {self.address_string()} - {format % args}")


def run_web(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = HTTPServer((host, port), BankingRequestHandler)
    print("=" * 68)
    print(f" FINCORE Bank Portal running at: http://{host}:{port}")
    if service is not None:
        print(f" Connected to Supabase: {service.db.url}")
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
