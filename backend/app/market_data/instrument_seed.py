"""Curated instrument master (metadata only — no prices).

Price history is always fetched from the configured provider; nothing here is market data. Users can add further
NSE/BSE/NYSE/NASDAQ instruments through provider search.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Instrument

# (symbol, company_name, sector)
NSE_EQUITIES = [
    ("RELIANCE", "Reliance Industries Ltd", "Energy"),
    ("TCS", "Tata Consultancy Services Ltd", "Information Technology"),
    ("HDFCBANK", "HDFC Bank Ltd", "Financials"),
    ("ICICIBANK", "ICICI Bank Ltd", "Financials"),
    ("INFY", "Infosys Ltd", "Information Technology"),
    ("HINDUNILVR", "Hindustan Unilever Ltd", "Consumer Staples"),
    ("ITC", "ITC Ltd", "Consumer Staples"),
    ("SBIN", "State Bank of India", "Financials"),
    ("BHARTIARTL", "Bharti Airtel Ltd", "Communication Services"),
    ("KOTAKBANK", "Kotak Mahindra Bank Ltd", "Financials"),
    ("LT", "Larsen & Toubro Ltd", "Industrials"),
    ("AXISBANK", "Axis Bank Ltd", "Financials"),
    ("ASIANPAINT", "Asian Paints Ltd", "Materials"),
    ("MARUTI", "Maruti Suzuki India Ltd", "Consumer Discretionary"),
    ("SUNPHARMA", "Sun Pharmaceutical Industries Ltd", "Health Care"),
    ("TITAN", "Titan Company Ltd", "Consumer Discretionary"),
    ("BAJFINANCE", "Bajaj Finance Ltd", "Financials"),
    ("ULTRACEMCO", "UltraTech Cement Ltd", "Materials"),
    ("WIPRO", "Wipro Ltd", "Information Technology"),
    ("NESTLEIND", "Nestle India Ltd", "Consumer Staples"),
    ("HCLTECH", "HCL Technologies Ltd", "Information Technology"),
    ("TATASTEEL", "Tata Steel Ltd", "Materials"),
    ("POWERGRID", "Power Grid Corporation of India Ltd", "Utilities"),
    ("NTPC", "NTPC Ltd", "Utilities"),
    ("ONGC", "Oil & Natural Gas Corporation Ltd", "Energy"),
    ("M&M", "Mahindra & Mahindra Ltd", "Consumer Discretionary"),
    ("JSWSTEEL", "JSW Steel Ltd", "Materials"),
    ("TECHM", "Tech Mahindra Ltd", "Information Technology"),
    ("COALINDIA", "Coal India Ltd", "Energy"),
    ("DRREDDY", "Dr. Reddy's Laboratories Ltd", "Health Care"),
    ("CIPLA", "Cipla Ltd", "Health Care"),
    ("BAJAJFINSV", "Bajaj Finserv Ltd", "Financials"),
    ("EICHERMOT", "Eicher Motors Ltd", "Consumer Discretionary"),
    ("BRITANNIA", "Britannia Industries Ltd", "Consumer Staples"),
    ("APOLLOHOSP", "Apollo Hospitals Enterprise Ltd", "Health Care"),
]

BSE_EQUITIES = [
    ("RELIANCE", "Reliance Industries Ltd", "Energy"),
    ("TCS", "Tata Consultancy Services Ltd", "Information Technology"),
    ("HDFCBANK", "HDFC Bank Ltd", "Financials"),
    ("INFY", "Infosys Ltd", "Information Technology"),
    ("ICICIBANK", "ICICI Bank Ltd", "Financials"),
    ("SBIN", "State Bank of India", "Financials"),
    ("ITC", "ITC Ltd", "Consumer Staples"),
    ("BHARTIARTL", "Bharti Airtel Ltd", "Communication Services"),
]

US_EQUITIES = [
    # (symbol, name, exchange, sector, asset_type)
    ("AAPL", "Apple Inc.", "NASDAQ", "Information Technology", "equity"),
    ("MSFT", "Microsoft Corporation", "NASDAQ", "Information Technology", "equity"),
    ("NVDA", "NVIDIA Corporation", "NASDAQ", "Information Technology", "equity"),
    ("AMZN", "Amazon.com, Inc.", "NASDAQ", "Consumer Discretionary", "equity"),
    ("GOOGL", "Alphabet Inc. Class A", "NASDAQ", "Communication Services", "equity"),
    ("META", "Meta Platforms, Inc.", "NASDAQ", "Communication Services", "equity"),
    ("TSLA", "Tesla, Inc.", "NASDAQ", "Consumer Discretionary", "equity"),
    ("AVGO", "Broadcom Inc.", "NASDAQ", "Information Technology", "equity"),
    ("NFLX", "Netflix, Inc.", "NASDAQ", "Communication Services", "equity"),
    ("AMD", "Advanced Micro Devices, Inc.", "NASDAQ", "Information Technology", "equity"),
    ("INTC", "Intel Corporation", "NASDAQ", "Information Technology", "equity"),
    ("CSCO", "Cisco Systems, Inc.", "NASDAQ", "Information Technology", "equity"),
    ("ADBE", "Adobe Inc.", "NASDAQ", "Information Technology", "equity"),
    ("PEP", "PepsiCo, Inc.", "NASDAQ", "Consumer Staples", "equity"),
    ("COST", "Costco Wholesale Corporation", "NASDAQ", "Consumer Staples", "equity"),
    ("QCOM", "QUALCOMM Incorporated", "NASDAQ", "Information Technology", "equity"),
    ("JPM", "JPMorgan Chase & Co.", "NYSE", "Financials", "equity"),
    ("V", "Visa Inc.", "NYSE", "Financials", "equity"),
    ("MA", "Mastercard Incorporated", "NYSE", "Financials", "equity"),
    ("JNJ", "Johnson & Johnson", "NYSE", "Health Care", "equity"),
    ("XOM", "Exxon Mobil Corporation", "NYSE", "Energy", "equity"),
    ("WMT", "Walmart Inc.", "NYSE", "Consumer Staples", "equity"),
    ("PG", "The Procter & Gamble Company", "NYSE", "Consumer Staples", "equity"),
    ("KO", "The Coca-Cola Company", "NYSE", "Consumer Staples", "equity"),
    ("DIS", "The Walt Disney Company", "NYSE", "Communication Services", "equity"),
    ("BAC", "Bank of America Corporation", "NYSE", "Financials", "equity"),
    ("HD", "The Home Depot, Inc.", "NYSE", "Consumer Discretionary", "equity"),
    ("UNH", "UnitedHealth Group Incorporated", "NYSE", "Health Care", "equity"),
    ("CVX", "Chevron Corporation", "NYSE", "Energy", "equity"),
    ("IBM", "International Business Machines Corporation", "NYSE", "Information Technology", "equity"),
    ("CAT", "Caterpillar Inc.", "NYSE", "Industrials", "equity"),
    ("GS", "The Goldman Sachs Group, Inc.", "NYSE", "Financials", "equity"),
    ("SPY", "SPDR S&P 500 ETF Trust", "NYSE", "ETF", "etf"),
    ("QQQ", "Invesco QQQ Trust", "NASDAQ", "ETF", "etf"),
]

# (symbol, name, exchange, country, currency, provider_symbol)
INDICES = [
    ("NIFTY50", "NIFTY 50 Index", "NSE", "IN", "INR", "^NSEI"),
    ("BANKNIFTY", "NIFTY Bank Index", "NSE", "IN", "INR", "^NSEBANK"),
    ("SENSEX", "S&P BSE SENSEX", "BSE", "IN", "INR", "^BSESN"),
    ("SPX", "S&P 500 Index", "NYSE", "US", "USD", "^GSPC"),
    ("COMP", "NASDAQ Composite Index", "NASDAQ", "US", "USD", "^IXIC"),
    ("DJI", "Dow Jones Industrial Average", "NYSE", "US", "USD", "^DJI"),
]

# Default benchmark per country (used by research, backtests and risk unless the user selects another).
DEFAULT_BENCHMARK = {"IN": "^NSEI", "US": "^GSPC"}


def seed_instruments(db: Session) -> int:
    existing = {(i.provider, i.provider_symbol) for i in db.execute(select(Instrument)).scalars()}
    new: list[Instrument] = []

    def add(**kw) -> None:
        if (kw.get("provider", "yfinance"), kw["provider_symbol"]) not in existing:
            new.append(Instrument(provider="yfinance", **kw))

    for sym, name, sector in NSE_EQUITIES:
        add(symbol=sym, company_name=name, exchange="NSE", country="IN", currency="INR", asset_type="equity", sector=sector, provider_symbol=f"{sym}.NS")
    for sym, name, sector in BSE_EQUITIES:
        add(symbol=sym, company_name=name, exchange="BSE", country="IN", currency="INR", asset_type="equity", sector=sector, provider_symbol=f"{sym}.BO")
    for sym, name, exch, sector, at in US_EQUITIES:
        add(symbol=sym, company_name=name, exchange=exch, country="US", currency="USD", asset_type=at, sector=sector, provider_symbol=sym)
    for sym, name, exch, country, ccy, psym in INDICES:
        add(symbol=sym, company_name=name, exchange=exch, country=country, currency=ccy, asset_type="index", sector=None, provider_symbol=psym, is_benchmark=True)
    db.add_all(new)
    db.commit()
    return len(new)


def default_benchmark(db: Session, country: str) -> Instrument | None:
    psym = DEFAULT_BENCHMARK.get(country)
    if not psym:
        return None
    return db.execute(select(Instrument).where(Instrument.provider_symbol == psym)).scalar_one_or_none()
