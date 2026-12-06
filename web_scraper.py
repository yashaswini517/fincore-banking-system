"""Ethical web data extraction module for public financial/exchange rate data."""

import json
import os
from datetime import datetime
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from exceptions import NetworkScrapeError

ECB_RATES_URL = (
    "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/"
    "euro_reference_exchange_rates/html/index.en.html"
)
DEFAULT_USER_AGENT = "FinVaultBankingSystem/2.0 (Educational Python Project)"
DEFAULT_TIMEOUT_SECONDS = 8

SAMPLE_FALLBACK_RATES: List[Dict[str, Any]] = [
    {"currency": "USD", "name": "US Dollar", "rate_per_eur": 1.0542},
    {"currency": "INR", "name": "Indian Rupee", "rate_per_eur": 89.3200},
    {"currency": "GBP", "name": "Pound Sterling", "rate_per_eur": 0.8295},
    {"currency": "JPY", "name": "Japanese Yen", "rate_per_eur": 158.4500},
    {"currency": "CHF", "name": "Swiss Franc", "rate_per_eur": 0.9310},
    {"currency": "CAD", "name": "Canadian Dollar", "rate_per_eur": 1.4820},
    {"currency": "AUD", "name": "Australian Dollar", "rate_per_eur": 1.6350},
    {"currency": "SGD", "name": "Singapore Dollar", "rate_per_eur": 1.4150},
]


def check_robots_txt(
    target_url: str,
    user_agent: str = DEFAULT_USER_AGENT,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> bool:
    """Fetch and evaluate robots.txt to verify scraping is permitted for `target_url`."""
    parsed = urlparse(target_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    try:
        resp = requests.get(robots_url, headers={"User-Agent": user_agent}, timeout=timeout)
        if resp.status_code == 200:
            rp.parse(resp.text.splitlines())
            return rp.can_fetch(user_agent, target_url)
        if resp.status_code in (404, 410):
            return True
        return False
    except requests.RequestException as exc:
        raise NetworkScrapeError(f"Could not verify robots.txt at {robots_url}: {exc}") from exc


def parse_ecb_rates_html(html: str) -> List[Dict[str, Any]]:
    """Parse exchange rate rows from ECB HTML table using BeautifulSoup."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", class_="forextable") or soup.find("table")
    if table is None:
        raise NetworkScrapeError("No exchange rate table found in the HTML document.")

    rates: List[Dict[str, Any]] = []
    tbody = table.find("tbody") or table
    for row in tbody.find_all("tr"):
        cols = [col.get_text(strip=True) for col in row.find_all(["td", "th"])]
        if len(cols) < 3:
            continue
        code = cols[0].upper()
        name = cols[1]
        raw_rate = cols[2].replace(",", "")
        try:
            rate_val = float(raw_rate)
        except ValueError:
            continue
        if len(code) == 3 and code.isalpha():
            rates.append({"currency": code, "name": name, "rate_per_eur": rate_val})

    if not rates:
        raise NetworkScrapeError("Exchange rate table was found, but no valid rate rows were parsed.")
    return rates


def _save_cache(cache_path: str, payload: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def _load_cache(cache_path: str) -> Dict[str, Any]:
    with open(cache_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _attach_inr_values(rates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compute exact Indian Rupee (INR) value for 1 unit of each currency using ECB EUR/INR."""
    inr_per_eur = 89.32
    for item in rates:
        if item["currency"] == "INR":
            inr_per_eur = float(item["rate_per_eur"])
            break

    enriched: List[Dict[str, Any]] = []
    for item in rates:
        rate_val = float(item["rate_per_eur"])
        if item["currency"] == "INR":
            inr_val = 1.0
        elif rate_val > 0:
            inr_val = round(inr_per_eur / rate_val, 2)
        else:
            inr_val = 0.0
        enriched.append({**item, "inr_value": inr_val})
    return enriched


def fetch_financial_rates(
    cache_path: str = os.path.join("data", "cached_rates.json"),
    target_url: str = ECB_RATES_URL,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> Dict[str, Any]:
    """Fetch public exchange rates ethically (robots.txt + User-Agent + timeout + fallback)."""
    headers = {"User-Agent": DEFAULT_USER_AGENT}
    try:
        allowed = check_robots_txt(target_url, user_agent=DEFAULT_USER_AGENT, timeout=timeout)
        if not allowed:
            raise NetworkScrapeError(f"Access disallowed by robots.txt for {target_url}")

        response = requests.get(target_url, headers=headers, timeout=timeout)
        response.raise_for_status()
        rates = _attach_inr_values(parse_ecb_rates_html(response.text))

        payload = {
            "source": "Live Web (European Central Bank)",
            "url": target_url,
            "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "base_currency": "EUR",
            "rates": rates,
        }
        _save_cache(cache_path, payload)
        return payload

    except (requests.RequestException, NetworkScrapeError, OSError) as exc:
        if os.path.exists(cache_path):
            try:
                cached = _load_cache(cache_path)
                cached["rates"] = _attach_inr_values(cached.get("rates", []))
                cached["source"] = f"Cached Data (Live fetch failed: {type(exc).__name__})"
                return cached
            except (OSError, json.JSONDecodeError):
                pass

        return {
            "source": f"Sample Fallback Data (Offline/Network unavailable: {type(exc).__name__})",
            "url": target_url,
            "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "base_currency": "EUR",
            "rates": _attach_inr_values(SAMPLE_FALLBACK_RATES),
        }


def format_rates_table(payload: Dict[str, Any], limit: int = 12) -> str:
    """Format extracted currency exchange rates into a clean readable ASCII table with INR values."""
    lines: List[str] = [
        f"Source       : {payload.get('source', 'Unknown')}",
        f"Base Currency: {payload.get('base_currency', 'EUR')} (with Indian Rupee ₹ conversion)",
        f"Timestamp    : {payload.get('fetched_at', '-')}",
        "-" * 76,
        f"{'Code':<8} {'Currency Name':<30} {'Per 1 EUR':>14} {'1 Unit in INR':>18}",
        "-" * 76,
    ]
    for item in payload.get("rates", [])[:limit]:
        inr_val = item.get("inr_value")
        inr_str = f"INR {float(inr_val):,.2f}" if inr_val is not None else "-"
        lines.append(
            f"{item['currency']:<8} {item['name'][:28]:<30} {float(item['rate_per_eur']):>14.4f} {inr_str:>18}"
        )
    lines.append("-" * 76)
    return "\n".join(lines)


class FinancialWebExtractor:
    """Web Portal compatibility wrapper returning (rows, mode) formatted in Indian Rupees (₹)."""

    def __init__(self, cache_file: str = "data/market_rates_cache.json", timeout: int = 8) -> None:
        self.cache_file = cache_file
        self.timeout = timeout

    def fetch_market_rates(self) -> Tuple[List[Dict[str, str]], str]:
        payload = fetch_financial_rates(cache_path=self.cache_file, timeout=self.timeout)
        rates_map = {r["currency"]: float(r["rate_per_eur"]) for r in payload.get("rates", [])}
        inr = rates_map.get("INR", 89.32)

        def to_inr(code: str, default_eur_rate: float) -> float:
            val = rates_map.get(code, default_eur_rate)
            return round(inr / val, 2) if val else 0.0

        usd_inr = to_inr("USD", 1.0542)
        gbp_inr = to_inr("GBP", 0.8295)
        chf_inr = to_inr("CHF", 0.9310)
        aud_inr = to_inr("AUD", 1.6350)
        cad_inr = to_inr("CAD", 1.4820)
        sgd_inr = to_inr("SGD", 1.4150)
        jpy_val = rates_map.get("JPY", 158.45)
        jpy100_inr = round((inr / jpy_val) * 100.0, 2) if jpy_val else 56.37

        updated = str(payload.get("fetched_at", ""))[:16]
        src = "ECB Live (INR)" if "Live Web" in str(payload.get("source", "")) else "ECB Fallback/Cache (INR)"

        rows = [
            {"Pair": "USD / INR (1 US Dollar)", "Rate": f"₹{usd_inr:,.2f}", "Source": src, "Updated": updated},
            {"Pair": "EUR / INR (1 Euro)", "Rate": f"₹{inr:,.2f}", "Source": src, "Updated": updated},
            {"Pair": "GBP / INR (1 British Pound)", "Rate": f"₹{gbp_inr:,.2f}", "Source": src, "Updated": updated},
            {"Pair": "CHF / INR (1 Swiss Franc)", "Rate": f"₹{chf_inr:,.2f}", "Source": src, "Updated": updated},
            {"Pair": "AUD / INR (1 Australian Dollar)", "Rate": f"₹{aud_inr:,.2f}", "Source": src, "Updated": updated},
            {"Pair": "CAD / INR (1 Canadian Dollar)", "Rate": f"₹{cad_inr:,.2f}", "Source": src, "Updated": updated},
            {"Pair": "SGD / INR (1 Singapore Dollar)", "Rate": f"₹{sgd_inr:,.2f}", "Source": src, "Updated": updated},
            {"Pair": "100 JPY / INR (Japanese Yen)", "Rate": f"₹{jpy100_inr:,.2f}", "Source": src, "Updated": updated},
            {"Pair": "Gold (24K / 10g INR)", "Rate": "₹78,500.00", "Source": "India Benchmark", "Updated": updated},
            {"Pair": "RBI Repo Rate", "Rate": "6.25%", "Source": "RBI Benchmark", "Updated": updated},
        ]
        return rows, str(payload.get("source", src))
