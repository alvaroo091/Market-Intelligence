#!/usr/bin/env python3
"""Market Intelligence scraper para comparar preços em e-commerce.

Requisitos: requests, beautifulsoup4, rich (opcional), pandas (opcional)

Uso básico:
  python market_intelligence.py --urls https://site1/... https://site2/...

"""
from __future__ import annotations
import argparse
import csv
import logging
import random
import re
import sys
import time
from datetime import datetime
from typing import List, Optional, Dict, Any

import requests
from bs4 import BeautifulSoup

try:
    from rich.console import Console
    from rich.table import Table
    RICH_AVAILABLE = True
    console = Console()
except Exception:
    RICH_AVAILABLE = False

USER_AGENTS = [
    # Common modern user agents
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.5 Mobile/15E148 Safari/604.1",
]

DEFAULT_TIMEOUT = 10

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")


def _get_headers() -> Dict[str, str]:
    return {"User-Agent": random.choice(USER_AGENTS)}


def clean_price(price_text: str) -> Optional[float]:
    if not price_text:
        return None
    s = price_text.strip()
    # extract candidate containing digits, dots and commas
    m = re.search(r"[\d\.,]+", s)
    if not m:
        return None
    s = m.group(0)
    # normalize thousands and decimal separators
    if "." in s and "," in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "")
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(".", "")
        s = s.replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return float(s)
    except Exception:
        return None


def fetch_page(url: str, retries: int = 2, backoff: float = 1.0) -> Optional[str]:
    for attempt in range(retries + 1):
        try:
            headers = _get_headers()
            resp = requests.get(url, headers=headers, timeout=DEFAULT_TIMEOUT)
            resp.raise_for_status()
            return resp.text
        except requests.RequestException as e:
            logging.warning("Erro ao buscar %s (tentativa %d): %s", url, attempt + 1, e)
            time.sleep(backoff * (1 + attempt))
    return None


def _try_selectors(soup: BeautifulSoup, selectors: List[str]) -> Optional[str]:
    for sel in selectors:
        try:
            node = soup.select_one(sel)
            if node and node.get_text(strip=True):
                return node.get_text(strip=True)
        except Exception:
            continue
    return None


def parse_product(html: str, url: str) -> Dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")

    # heurísticas para nome do produto
    name = None
    # meta tags
    meta_og = soup.find("meta", property="og:title")
    if meta_og and meta_og.get("content"):
        name = meta_og.get("content").strip()
    if not name:
        meta_title = soup.find("meta", attrs={"name": "title"})
        if meta_title and meta_title.get("content"):
            name = meta_title.get("content").strip()
    if not name:
        name = _try_selectors(soup, ["h1", "h1.product-title", "#productTitle", "title"])

    # heurísticas para preço (lista de seletores comuns)
    price_selectors = [
        "meta[itemprop=price]",
        "meta[property='product:price:amount']",
        "[itemprop=price]",
        "[data-test='product-price']",
        "#priceblock_ourprice",
        "#priceblock_dealprice",
        ".a-offscreen",
        "span.price",
        "span.preco",
        "span.price-tag-fraction",
        ".price-tag",
        ".ProductPrice",
        "p.price",
        "div.price",
        "span[itemprop='price']",
    ]

    price_text = None
    # try selectors returning text
    for sel in price_selectors:
        if sel.startswith("meta"):
            meta = soup.select_one(sel)
            if meta and meta.get("content"):
                price_text = meta.get("content").strip()
                break
        else:
            node = soup.select_one(sel)
            if node:
                txt = node.get_text(strip=True)
                if txt:
                    price_text = txt
                    break

    # fallback: look for any text token that looks like a price
    if not price_text:
        body_text = soup.get_text(" ", strip=True)
        m = re.search(r"\€?\$?R\$?\s?[\d\.,]{3,}", body_text)
        if m:
            price_text = m.group(0)

    price = clean_price(price_text) if price_text else None

    notes = []
    if price is None:
        notes.append("Preço não detectado com seletores heurísticos")
    if not name:
        notes.append("Nome não detectado")

    return {
        "url": url,
        "name": name or "",
        "raw_price": price_text or "",
        "price": price,
        "notes": "; ".join(notes) if notes else "",
    }


def fetch_price(url: str) -> Dict[str, Any]:
    html = fetch_page(url)
    if not html:
        return {"url": url, "name": "", "raw_price": "", "price": None, "notes": "Erro ao buscar página"}
    try:
        return parse_product(html, url)
    except Exception as e:
        logging.exception("Erro ao parsear %s: %s", url, e)
        return {"url": url, "name": "", "raw_price": "", "price": None, "notes": f"Erro ao parsear: {e}"}


def analyze_market(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    prices = [it["price"] for it in items if isinstance(it.get("price"), (int, float))]
    if not prices:
        return {"average": None, "min": None, "min_item": None, "suggested_price": None}
    avg = sum(prices) / len(prices)
    min_price = min(prices)
    min_item = next(it for it in items if it.get("price") == min_price)
    suggested = round(min_price * 0.98, 2)
    return {"average": round(avg, 2), "min": min_price, "min_item": min_item, "suggested_price": suggested}


def save_report(items: List[Dict[str, Any]], analysis: Dict[str, Any], filename: str = "market_report.csv") -> None:
    fieldnames = ["timestamp", "url", "name", "raw_price", "price", "notes"]
    ts = datetime.utcnow().isoformat()
    with open(filename, "w", newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for it in items:
            row = {
                "timestamp": ts,
                "url": it.get("url"),
                "name": it.get("name"),
                "raw_price": it.get("raw_price"),
                "price": it.get("price"),
                "notes": it.get("notes"),
            }
            writer.writerow(row)
        # add summary row
        writer.writerow({"timestamp": ts, "url": "SUMMARY", "name": "", "raw_price": "", "price": analysis.get("average"), "notes": "average_price"})
    logging.info("Relatório salvo em %s", filename)


def print_dashboard(items: List[Dict[str, Any]], analysis: Dict[str, Any]) -> None:
    if RICH_AVAILABLE:
        table = Table(title="Comparação de Preços")
        table.add_column("URL", overflow="fold")
        table.add_column("Produto")
        table.add_column("Preço detectado")
        table.add_column("Preço (float)")
        table.add_column("Notas")
        for it in items:
            table.add_row(it.get("url", ""), it.get("name", ""), it.get("raw_price", ""), str(it.get("price", "")), it.get("notes", ""))
        console.print(table)
        console.print(f"Média: {analysis.get('average')} | Menor: {analysis.get('min')} | Preço sugerido: {analysis.get('suggested_price')}")
    else:
        try:
            import pandas as pd

            df = pd.DataFrame(items)
            print(df[["url", "name", "raw_price", "price", "notes"]].to_string(index=False))
            print(f"Média: {analysis.get('average')} | Menor: {analysis.get('min')} | Preço sugerido: {analysis.get('suggested_price')}")
        except Exception:
            # fallback print
            for it in items:
                print(f"- {it.get('url')} | {it.get('name')} | {it.get('raw_price')} | {it.get('price')} | {it.get('notes')}")
            print(f"Média: {analysis.get('average')} | Menor: {analysis.get('min')} | Preço sugerido: {analysis.get('suggested_price')}")


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Market Intelligence: compara preços entre URLs de e-commerce")
    p.add_argument("--urls", nargs="*", help="Lista de URLs de produto")
    p.add_argument("--urls-file", help="Arquivo com URLs (uma por linha)")
    p.add_argument("--output", default="market_report.csv", help="Arquivo CSV de saída")
    args = p.parse_args(argv)

    urls: List[str] = []
    if args.urls:
        urls.extend(args.urls)
    if args.urls_file:
        try:
            with open(args.urls_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        urls.append(line)
        except Exception as e:
            logging.error("Erro lendo arquivo de URLs: %s", e)
            return 2

    if not urls:
        logging.error("Nenhuma URL fornecida. Use --urls ou --urls-file.")
        return 2

    items = []
    for url in urls:
        logging.info("Buscando: %s", url)
        it = fetch_price(url)
        items.append(it)

    analysis = analyze_market(items)
    save_report(items, analysis, filename=args.output)
    print_dashboard(items, analysis)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
