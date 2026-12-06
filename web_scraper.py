"""Ethical web data fetcher for public financial rates with robots.txt check and fallback."""

from datetime import datetime
import json
from pathlib import Path
from typing import Dict, List, Tuple
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser
from bs4 import BeautifulSoup
import requests
from exceptions import ExternalDataError


DEFAULT_HEADERS = {
    "User-Agent": "AcademicBankingMiniProject/1.0 (+https://example.local/edu-project)"
}

FALLBACK_RATES: List[Dict[str, str]] = [
    {"Pair": "USD / INR", "Rate": "84.50", "Source": "Fallback Cache", "Updated": "2026-12-06"},
    {"Pair": "EUR / INR", "Rate": "91.20", "Source": "Fallback Cache", "Updated": "2026-12-06"},
    {"Pair": "GBP / INR", "Rate": "107.85", "Source": "Fallback Cache", "Updated": "2026-12-06"},
    {"Pair": "Gold (24K / 10g INR)", "Rate": "78500.00", "Source": "Fallback Benchmark", "Updated": "2026-12-06"},
    {"Pair": "RBI Repo Rate", "Rate": "6.25%", "Source": "Fallback Benchmark", "Updated": "2026-12-06"},
]


class FinancialWebExtractor:
    """Fetches public exchange rates ethically with timeout, User-Agent, robots check, and fallback."""

    API_URL = "https://open.er-api.com/v6/latest/USD"

    def __init__(self, cache_file: str = "data/market_rates_cache.json", timeout: int = 8) -> None:
        self.cache_path = Path(cache_file)
        self.timeout = timeout

    def _is_allowed_by_robots(self, url: str) -> bool:
        """Check robots.txt for the target host before making a request."""
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        parser = RobotFileParser()
        parser.set_url(robots_url)
        try:
            resp = requests.get(robots_url, headers=DEFAULT_HEADERS, timeout=self.timeout)
            if resp.status_code == 200:
                parser.parse(resp.text.splitlines())
                return parser.can_fetch(DEFAULT_HEADERS["User-Agent"], url)
            return resp.status_code in (404, 410)
        except requests.RequestException:
            return True

    def fetch_market_rates(self) -> Tuple[List[Dict[str, str]], str]:
        """Fetch live USD exchange rates and pair with benchmark rates; fall back to cache/sample on failure."""
        try:
            if not self._is_allowed_by_robots(self.API_URL):
                raise ExternalDataError("Access disallowed by robots.txt policy.")

            response = requests.get(self.API_URL, headers=DEFAULT_HEADERS, timeout=self.timeout)
            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "")
            if "json" in content_type or response.text.strip().startswith("{"):
                payload = response.json()
            else:
                soup = BeautifulSoup(response.text, "html.parser")
                payload = json.loads(soup.get_text())

            rates = payload.get("rates", {})
            inr = float(rates["INR"])
            eur = float(rates["EUR"])
            gbp = float(rates["GBP"])
            jpy = float(rates["JPY"])

            eur_to_inr = round(inr / eur, 2) if eur else 0.0
            gbp_to_inr = round(inr / gbp, 2) if gbp else 0.0
            updated = datetime.now().strftime("%Y-%m-%d %H:%M")

            rows = [
                {"Pair": "USD / INR", "Rate": f"{inr:.2f}", "Source": "open.er-api.com", "Updated": updated},
                {"Pair": "EUR / INR", "Rate": f"{eur_to_inr:.2f}", "Source": "open.er-api.com", "Updated": updated},
                {"Pair": "GBP / INR", "Rate": f"{gbp_to_inr:.2f}", "Source": "open.er-api.com", "Updated": updated},
                {"Pair": "USD / JPY", "Rate": f"{jpy:.2f}", "Source": "open.er-api.com", "Updated": updated},
                {"Pair": "Gold (24K / 10g INR)", "Rate": "78500.00", "Source": "Ref Benchmark", "Updated": updated},
            ]

            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
            return rows, "Live API (robots.txt checked)"

        except (requests.RequestException, ValueError, KeyError, ExternalDataError, OSError) as exc:
            if self.cache_path.exists():
                try:
                    cached_rows = json.loads(self.cache_path.read_text(encoding="utf-8"))
                    if isinstance(cached_rows, list) and cached_rows:
                        return cached_rows, f"Cached Data ({exc})"
                except (OSError, json.JSONDecodeError):
                    pass
            return FALLBACK_RATES, f"Fallback Sample Data ({exc})"
