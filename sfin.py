
import json
import os
import csv
import io
import base64
import zipfile
import xml.etree.ElementTree as ET
import urllib.request
import statistics
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote, urlparse, parse_qs


BASE_URL = "https://query1.finance.yahoo.com"
MIN_HISTORY_FOR_FULL_TECHNICALS = 50

# Common index-name aliases. Yahoo Finance uses caret-prefixed symbols for
# many indices. Users may enter either the Yahoo symbol or a familiar name.
INDEX_ALIASES = {
    "NIFTY": "^NSEI",
    "NIFTY50": "^NSEI",
    "NIFTY50INDEX": "^NSEI",
    "NIFTYBANK": "^NSEBANK",
    "BANKNIFTY": "^NSEBANK",
    "SENSEX": "^BSESN",
    "BSE30": "^BSESN",
    "NIFTYIT": "^CNXIT",
    "INDIAVIX": "^INDIAVIX",
    "SP500": "^GSPC",
    "SANDP500": "^GSPC",
    "NASDAQ": "^IXIC",
    "NASDAQCOMPOSITE": "^IXIC",
    "NASDAQ100": "^NDX",
    "DOWJONES": "^DJI",
    "DOWJONESINDUSTRIALAVERAGE": "^DJI",
    "RUSSELL2000": "^RUT",
    "FTSE100": "^FTSE",
    "DAX": "^GDAXI",
    "NIKKEI225": "^N225",
    "HANGSENG": "^HSI",
    "EUROSTOXX50": "^STOXX50E",
}

def resolve_known_symbol_alias(value):
    """Convert a common index name into its Yahoo Finance index symbol."""
    raw = str(value or "").strip().upper()
    key = "".join(ch for ch in raw if ch.isalnum())
    return INDEX_ALIASES.get(key, raw)


# ============================================================
# YAHOO FINANCE DATA
# ============================================================

def yahoo_get(url):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read())


def search_yahoo_ticker(query):
    """Resolve a ticker/company/index name only when Yahoo returns a clear match."""
    query = resolve_known_symbol_alias(query)
    params = urlencode({
        "q": query,
        "quotesCount": 10,
        "newsCount": 0
    })
    url = f"{BASE_URL}/v1/finance/search?{params}"

    try:
        data = yahoo_get(url)
    except Exception:
        return None

    quotes = data.get("quotes", [])
    query_upper = query.strip().upper()

    supported_types = {
        "EQUITY", "ETF", "MUTUALFUND", "CRYPTOCURRENCY",
        "CURRENCY", "FUTURE", "INDEX", "OPTION"
    }

    # Prefer an exact symbol match across asset classes. Never silently
    # replace a ticker with a similarly named instrument on another exchange.
    for item in quotes:
        symbol = item.get("symbol", "")
        if symbol.upper() == query_upper and item.get("quoteType") in supported_types:
            return symbol

    # For company/asset names, allow Yahoo's supported instrument types.
    looks_like_symbol = all(ch.isalnum() or ch in ".-^=" for ch in query_upper)
    if not looks_like_symbol:
        for item in quotes:
            if item.get("quoteType") in supported_types and item.get("symbol"):
                return item["symbol"]

    return None


def fetch_stock(ticker):
    """Fetch all available daily history, including newly listed securities."""
    requested_ticker = ticker.strip()
    resolved_ticker = resolve_known_symbol_alias(requested_ticker)

    def request_chart(symbol):
        safe_ticker = quote(symbol, safe=".-^=")
        # max + daily requests the full daily history available from Yahoo,
        # starting at the first session in its database, not just the last year.
        url = (
            f"{BASE_URL}/v8/finance/chart/{safe_ticker}"
            "?range=max&interval=1d"
        )
        return yahoo_get(url)

    try:
        data = request_chart(resolved_ticker)
    except (HTTPError, URLError, ValueError) as first_error:
        discovered = search_yahoo_ticker(requested_ticker)
        if not discovered or discovered.upper() == resolved_ticker.upper():
            if isinstance(first_error, HTTPError) and first_error.code == 404:
                raise ValueError(
                    f"Yahoo Finance has no chart data for '{requested_ticker}'. "
                    "The symbol may not yet be available in Yahoo's market-data "
                    "database. Verify the exchange suffix and try again later."
                )
            raise
        resolved_ticker = discovered
        data = request_chart(resolved_ticker)

    chart = data.get("chart", {})
    results = chart.get("result") or []

    if chart.get("error") or not results:
        # A symbol can appear in Yahoo search before its chart feed is ready.
        discovered = search_yahoo_ticker(requested_ticker)
        if discovered and discovered.upper() != resolved_ticker.upper():
            retry = request_chart(discovered)
            retry_chart = retry.get("chart", {})
            retry_results = retry_chart.get("result") or []
            if retry_results:
                data = retry
                results = retry_results
                resolved_ticker = discovered
        if not results:
            detail = chart.get("error") or "No chart result returned"
            raise ValueError(
                f"Yahoo has no usable price history for '{requested_ticker}'. "
                f"Provider response: {detail}. For a recent IPO, the ticker "
                "may be indexed before its first completed trading session "
                "appears in Yahoo's chart feed."
            )

    result = results[0]
    result.setdefault("meta", {})
    result["meta"]["requestedSymbol"] = requested_ticker
    result["meta"]["resolvedSymbol"] = resolved_ticker

    quotes = result.get("indicators", {}).get("quote", [{}])[0]
    raw_prices = quotes.get("close", [])
    raw_volumes = quotes.get("volume", [])
    timestamps = result.get("timestamp", [])

    prices = []
    volumes = []
    dates = []

    # Keep prices, volumes and dates strictly aligned. This matters for IPOs
    # and for feeds containing null rows on non-trading sessions.
    for i, price in enumerate(raw_prices):
        if price is None or i >= len(timestamps):
            continue
        try:
            prices.append(float(price))
            volume = raw_volumes[i] if i < len(raw_volumes) else None
            volumes.append(volume)
            dates.append(datetime.fromtimestamp(timestamps[i], timezone.utc))
        except (TypeError, ValueError, OverflowError):
            continue

    if not prices:
        raise ValueError(
            f"Yahoo returned the symbol '{resolved_ticker}', but no completed "
            "daily price observations are available yet."
        )

    return result, prices, volumes, dates


def fetch_intraday(symbol, period="1d", interval="5m"):
    """Fetch recent intraday OHLCV. Yahoo limits 5m/15m history to ~60 days."""
    allowed = {"1d": {"5m", "15m"}, "5d": {"5m", "15m"}}
    if period not in allowed or interval not in allowed[period]:
        raise ValueError("Unsupported intraday period/interval combination.")

    safe_symbol = quote(symbol, safe=".-^=")
    params = urlencode({"range": period, "interval": interval})
    url = f"{BASE_URL}/v8/finance/chart/{safe_symbol}?{params}"
    data = yahoo_get(url)
    chart = data.get("chart", {})
    results = chart.get("result") or []
    if chart.get("error") or not results:
        detail = chart.get("error") or "No intraday chart data returned"
        raise ValueError(f"Yahoo intraday data unavailable for {symbol}: {detail}")

    result = results[0]
    result.setdefault("meta", {})
    quote_data = result.get("indicators", {}).get("quote", [{}])[0]
    timestamps = result.get("timestamp", [])
    candles = []
    volumes = []
    for i, timestamp in enumerate(timestamps):
        try:
            o = quote_data.get("open", [])[i]
            h = quote_data.get("high", [])[i]
            low = quote_data.get("low", [])[i]
            c = quote_data.get("close", [])[i]
            if None in (o, h, low, c):
                continue
            candles.append({
                "time": int(timestamp),
                "open": round(float(o), 8),
                "high": round(float(h), 8),
                "low": round(float(low), 8),
                "close": round(float(c), 8)
            })
            volume = quote_data.get("volume", [])[i]
            if volume is not None:
                volumes.append({
                    "time": int(timestamp),
                    "value": int(volume),
                    "color": "#26a69a" if float(c) >= float(o) else "#ef5350"
                })
        except (IndexError, TypeError, ValueError):
            continue

    if not candles:
        raise ValueError(
            f"Yahoo has no completed {interval} candles for {symbol} in the selected period. "
            "Try the other intraday interval or return to daily history."
        )

    return {
        "ticker": symbol,
        "currency": result.get("meta", {}).get("currency", ""),
        "candles": candles,
        "volume": volumes,
        "is_intraday": True,
        "interval": interval,
        "period": period,
        "first_session": datetime.fromtimestamp(candles[0]["time"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "last_session": datetime.fromtimestamp(candles[-1]["time"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


# ============================================================
# FUNDAMENTAL DATA
# ============================================================

def fetch_fundamentals(ticker):
    modules = (
        "price,assetProfile,summaryDetail,"
        "defaultKeyStatistics,financialData"
    )

    cookies = CookieJar()

    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(cookies)
    )

    headers = {
        "User-Agent": "Mozilla/5.0"
    }

    try:
        try:
            opener.open(
                urllib.request.Request(
                    "https://fc.yahoo.com",
                    headers=headers
                ),
                timeout=15
            )
        except HTTPError:
            pass

        crumb_request = urllib.request.Request(
            "https://query1.finance.yahoo.com/v1/test/getcrumb",
            headers=headers
        )

        crumb = opener.open(
            crumb_request,
            timeout=15
        ).read().decode().strip()

        if not crumb:
            raise ValueError(
                "Yahoo returned an empty authentication crumb."
            )

        params = urlencode({
            "modules": modules,
            "crumb": crumb,
            "formatted": "false"
        })

        safe_ticker = quote(ticker, safe=".-^=")

        url = (
            f"{BASE_URL}/v10/finance/quoteSummary/"
            f"{safe_ticker}?{params}"
        )

        request = urllib.request.Request(
            url,
            headers=headers
        )

        response = opener.open(request, timeout=20)
        data = json.loads(response.read())

        if data.get("quoteSummary", {}).get("error"):
            raise ValueError(
                str(data["quoteSummary"]["error"])
            )

        results = data["quoteSummary"]["result"]

        if not results:
            raise ValueError(
                "Yahoo returned no fundamental data."
            )

        return results[0]

    except Exception as error:
        return {"_error": str(error)}


def metric(data, key):
    item = data.get(key)

    if isinstance(item, dict):
        return item.get("raw")

    return item


def format_number(value):
    if value is None:
        return "Unavailable"

    try:
        return f"{value:,.2f}"
    except (TypeError, ValueError):
        return "Unavailable"


def format_percent(value):
    if value is None:
        return "Unavailable"

    try:
        return f"{value * 100:.2f}%"
    except (TypeError, ValueError):
        return "Unavailable"


# ============================================================
# TECHNICAL INDICATORS
# ============================================================

def sma(data, period):
    if len(data) < period:
        return None

    return sum(data[-period:]) / period


def ema_series(data, period):
    if len(data) < period:
        return []

    multiplier = 2 / (period + 1)

    value = sum(data[:period]) / period

    output = [None] * (period - 1)
    output.append(value)

    for price in data[period:]:
        value = (
            price * multiplier
            + value * (1 - multiplier)
        )

        output.append(value)

    return output


def rsi(data, period=14):
    changes = [
        data[i] - data[i - 1]
        for i in range(1, len(data))
    ]

    if len(changes) < period:
        return None

    gains = [
        max(change, 0)
        for change in changes
    ]

    losses = [
        max(-change, 0)
        for change in changes
    ]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for i in range(period, len(changes)):
        avg_gain = (
            avg_gain * (period - 1) + gains[i]
        ) / period

        avg_loss = (
            avg_loss * (period - 1) + losses[i]
        ) / period

    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0

    relative_strength = avg_gain / avg_loss

    return 100 - (100 / (1 + relative_strength))


def macd_analysis(data):
    ema12 = ema_series(data, 12)
    ema26 = ema_series(data, 26)

    macd_values = []

    for fast, slow in zip(ema12, ema26):
        if fast is not None and slow is not None:
            macd_values.append(fast - slow)

    if len(macd_values) < 9:
        return None, None, None

    signal_values = ema_series(macd_values, 9)

    macd_line = macd_values[-1]
    signal_line = signal_values[-1]

    return (
        macd_line,
        signal_line,
        macd_line - signal_line
    )


def analyse_technicals(prices, volumes):
    price = prices[-1]

    daily_change = None
    period_return = None

    if len(prices) >= 2:
        daily_change = (
            (price / prices[-2]) - 1
        ) * 100

        period_return = (
            (price / prices[0]) - 1
        ) * 100

    sma20 = sma(prices, 20)
    sma50 = sma(prices, 50)

    ema20_values = ema_series(prices, 20)
    ema50_values = ema_series(prices, 50)

    ema20 = ema20_values[-1] if ema20_values else None
    ema50 = ema50_values[-1] if ema50_values else None

    current_rsi = rsi(prices)

    macd_line, signal_line, histogram = (
        macd_analysis(prices)
    )

    returns = [
        (prices[i] / prices[i - 1]) - 1
        for i in range(1, len(prices))
    ]

    volatility = None

    if len(returns) >= 2:
        volatility = (
            statistics.stdev(returns)
            * (252 ** 0.5)
            * 100
        )

    valid_volumes = [
        v for v in volumes
        if v is not None
    ]

    latest_volume = None
    average_volume = None
    volume_ratio = None

    if valid_volumes:
        latest_volume = valid_volumes[-1]

        recent_volumes = valid_volumes[-20:]

        average_volume = (
            sum(recent_volumes) / len(recent_volumes)
        )

        if average_volume:
            volume_ratio = (
                latest_volume / average_volume
            )

    return {
        "price": price,
        "daily_change": daily_change,
        "period_return": period_return,
        "sma20": sma20,
        "sma50": sma50,
        "ema20": ema20,
        "ema50": ema50,
        "rsi": current_rsi,
        "macd": macd_line,
        "signal": signal_line,
        "histogram": histogram,
        "volatility": volatility,
        "latest_volume": latest_volume,
        "average_volume": average_volume,
        "volume_ratio": volume_ratio
    }


# ============================================================
# FUNDAMENTAL ANALYSIS
# ============================================================

def analyse_fundamentals(data):
    summary = data.get("summaryDetail", {})
    stats = data.get("defaultKeyStatistics", {})
    financial = data.get("financialData", {})
    profile = data.get("assetProfile", {})
    price_info = data.get("price", {})

    return {
        "sector": profile.get("sector"),
        "industry": profile.get("industry"),

        "market_cap": metric(price_info, "marketCap"),

        "pe": (
            metric(summary, "trailingPE")
            or metric(stats, "trailingPE")
        ),

        "forward_pe": metric(summary, "forwardPE"),
        "pb": metric(stats, "priceToBook"),

        "eps": (
            metric(stats, "trailingEps")
            or metric(financial, "earningsPerShare")
        ),

        "revenue_growth": metric(financial, "revenueGrowth"),
        "earnings_growth": metric(financial, "earningsGrowth"),

        "profit_margin": metric(financial, "profitMargins"),
        "operating_margin": metric(financial, "operatingMargins"),

        "roe": metric(financial, "returnOnEquity"),
        "roa": metric(financial, "returnOnAssets"),

        "debt_equity": metric(financial, "debtToEquity"),
        "current_ratio": metric(financial, "currentRatio"),

        "free_cash_flow": metric(financial, "freeCashflow"),
        "total_debt": metric(financial, "totalDebt"),
        "total_cash": metric(financial, "totalCash")
    }


# ============================================================
# TECHNICAL INTERPRETATION
# ============================================================

def technical_interpretation(tech):
    price = tech["price"]
    sma20 = tech["sma20"]
    sma50 = tech["sma50"]

    if sma20 is not None and sma50 is not None:

        if price > sma20 and price > sma50:
            trend = "Positive: Price above both moving averages"

        elif price < sma20 and price < sma50:
            trend = "Negative: Price below both moving averages"

        else:
            trend = "Mixed: Price between moving averages"

    else:
        trend = "Unavailable: Insufficient historical observations"

    rsi_value = tech["rsi"]

    if rsi_value is None:
        momentum = "Unavailable: Insufficient historical observations"

    elif rsi_value >= 70:
        momentum = "Potentially overbought"

    elif rsi_value <= 30:
        momentum = "Potentially oversold"

    elif rsi_value < 40:
        momentum = "Weak momentum"

    else:
        momentum = "Neutral to positive"

    return trend, momentum


# ============================================================
# RESEARCH AND RISK ASSESSMENT
# ============================================================

def assess_stock(fundamentals, tech):
    strengths = []
    concerns = []
    warnings = []

    # Count numerical data only.
    numerical_keys = [
        "market_cap", "pe", "forward_pe", "pb", "eps",
        "revenue_growth", "earnings_growth",
        "profit_margin", "operating_margin",
        "roe", "roa", "debt_equity",
        "current_ratio", "free_cash_flow",
        "total_debt", "total_cash"
    ]

    available = sum(
        fundamentals.get(key) is not None
        for key in numerical_keys
    )

    # --------------------------------------------------------
    # DATA COVERAGE
    # --------------------------------------------------------

    if available < 8:
        warnings.append(
            "Limited fundamental coverage. "
            "A BUY conclusion cannot be established reliably."
        )

    # --------------------------------------------------------
    # BUSINESS QUALITY SCORE
    # --------------------------------------------------------

    business_points = []
    growth_points = []
    financial_points = []
    valuation_points = []
    risk_points = []

    margin = fundamentals.get("profit_margin")
    roe = fundamentals.get("roe")
    roa = fundamentals.get("roa")

    if margin is not None:
        business_points.append(
            100 if margin > 0.15
            else 70 if margin > 0.08
            else 40 if margin > 0
            else 0
        )

        if margin > 0.15:
            strengths.append("Strong reported profit margin.")

        elif margin < 0:
            concerns.append("Negative profit margin.")

    if roe is not None:
        business_points.append(
            100 if roe > 0.15
            else 70 if roe > 0.10
            else 40 if roe > 0
            else 0
        )

        if roe > 0.15:
            strengths.append("Strong return on equity.")

        elif roe < 0:
            concerns.append("Negative return on equity.")

    if roa is not None:
        business_points.append(
            100 if roa > 0.08
            else 70 if roa > 0.04
            else 40 if roa > 0
            else 0
        )

    growth = fundamentals.get("revenue_growth")
    earnings_growth = fundamentals.get("earnings_growth")

    if growth is not None:
        growth_points.append(
            100 if growth > 0.15
            else 75 if growth > 0.05
            else 50 if growth >= 0
            else 0
        )

        if growth > 0.10:
            strengths.append("Strong reported revenue growth.")

        elif growth < 0:
            concerns.append("Revenue is declining.")

    if earnings_growth is not None:
        growth_points.append(
            100 if earnings_growth > 0.15
            else 75 if earnings_growth > 0.05
            else 50 if earnings_growth >= 0
            else 0
        )

        if earnings_growth < 0:
            concerns.append("Reported earnings growth is negative.")

    # --------------------------------------------------------
    # FINANCIAL HEALTH
    # --------------------------------------------------------

    debt = fundamentals.get("debt_equity")
    current_ratio = fundamentals.get("current_ratio")
    fcf = fundamentals.get("free_cash_flow")
    cash = fundamentals.get("total_cash")
    total_debt = fundamentals.get("total_debt")

    if debt is not None:
        financial_points.append(
            100 if debt < 50
            else 75 if debt < 100
            else 50 if debt < 200
            else 0
        )

        if debt > 200:
            concerns.append(
                "Elevated debt-to-equity. "
                "Review the balance sheet and sector context."
            )

    if current_ratio is not None:
        financial_points.append(
            100 if current_ratio >= 1.5
            else 75 if current_ratio >= 1.0
            else 0
        )

        if current_ratio < 1:
            concerns.append(
                "Current ratio below 1.0. "
                "Short-term liquidity requires review."
            )

    if fcf is not None:
        financial_points.append(
            100 if fcf > 0 else 0
        )

        if fcf < 0:
            concerns.append("Reported free cash flow is negative.")

    if cash is not None and total_debt is not None:
        financial_points.append(
            100 if cash >= total_debt
            else 60 if cash >= total_debt * 0.5
            else 20
        )

    # --------------------------------------------------------
    # VALUATION
    # --------------------------------------------------------

    pe = fundamentals.get("pe")
    forward_pe = fundamentals.get("forward_pe")
    pb = fundamentals.get("pb")

    if pe is not None:
        if pe <= 0:
            valuation_points.append(0)
            concerns.append(
                "P/E is negative or unsuitable because of earnings."
            )

        else:
            valuation_points.append(
                100 if pe <= 15
                else 85 if pe <= 20
                else 70 if pe <= 25
                else 50 if pe <= 35
                else 20
            )

            if pe > 35:
                concerns.append("High trailing P/E valuation.")

            elif pe > 25:
                concerns.append(
                    "Elevated P/E. Compare with sector peers."
                )

    if forward_pe is not None:
        valuation_points.append(
            100 if 0 < forward_pe <= 15
            else 85 if forward_pe <= 20 and forward_pe > 0
            else 65 if forward_pe <= 25 and forward_pe > 0
            else 40 if forward_pe <= 35 and forward_pe > 0
            else 10
        )

        if forward_pe <= 0:
            concerns.append(
                "Forward P/E is negative or unsuitable."
            )

    if pb is not None:
        valuation_points.append(
            100 if 0 < pb <= 2
            else 80 if pb <= 4
            else 60 if pb <= 6
            else 30 if pb <= 10
            else 0
        )

        if pb > 10:
            concerns.append(
                "Very high price-to-book ratio. "
                "Verify the figure and industry context."
            )

        elif pb > 5:
            concerns.append(
                "High price-to-book ratio. "
                "Sector context is important."
            )

    # --------------------------------------------------------
    # TECHNICAL AND MARKET RISK
    # --------------------------------------------------------

    price = tech["price"]
    sma20 = tech["sma20"]
    sma50 = tech["sma50"]
    rsi_value = tech["rsi"]
    volatility = tech["volatility"]
    histogram = tech["histogram"]

    if sma20 is not None and sma50 is not None:
        if price > sma20 and price > sma50:
            risk_points.append(100)
            strengths.append(
                "Price is above both 20-day and 50-day averages."
            )

        elif price > sma20 or price > sma50:
            risk_points.append(60)

        else:
            risk_points.append(20)
            concerns.append(
                "Price is below both major moving averages."
            )

    if rsi_value is not None:
        if 40 <= rsi_value <= 65:
            risk_points.append(100)

        elif 30 <= rsi_value < 40 or 65 < rsi_value < 70:
            risk_points.append(70)

        else:
            risk_points.append(40)

        if rsi_value >= 70:
            concerns.append("Potentially overbought RSI.")

        elif rsi_value <= 30:
            concerns.append(
                "Oversold RSI. This is not proof of a recovery."
            )

    if histogram is not None:
        risk_points.append(
            100 if histogram > 0 else 40
        )

    if volatility is not None:
        risk_points.append(
            100 if volatility < 25
            else 75 if volatility < 35
            else 45 if volatility < 50
            else 15
        )

        if volatility > 40:
            concerns.append(
                "High historical share-price volatility."
            )

    # --------------------------------------------------------
    # WEIGHTED SCORE
    # --------------------------------------------------------

    def average(values):
        if not values:
            return None

        return sum(values) / len(values)

    categories = {
        "Business quality": (average(business_points), 20),
        "Financial health": (average(financial_points), 25),
        "Growth": (average(growth_points), 20),
        "Valuation": (average(valuation_points), 25),
        "Market and risk": (average(risk_points), 10)
    }

    weighted_total = 0
    available_weight = 0

    for score, weight in categories.values():
        if score is not None:
            weighted_total += score * weight
            available_weight += weight

    overall_score = None

    if available_weight:
        overall_score = weighted_total / available_weight

    # --------------------------------------------------------
    # CRITICAL BUY GUARDS
    # --------------------------------------------------------

    critical_risks = []

    if margin is not None and margin < 0:
        critical_risks.append("Negative profit margin")

    if fcf is not None and fcf < 0:
        critical_risks.append("Negative free cash flow")

    if debt is not None and debt > 200:
        critical_risks.append("Very high debt-to-equity")

    if current_ratio is not None and current_ratio < 0.8:
        critical_risks.append("Weak current ratio")

    if pe is not None and pe <= 0:
        critical_risks.append("Unsuitable trailing P/E")

    if pb is not None and pb > 10:
        critical_risks.append("Extremely high price-to-book")

    fundamental_ready = (
        available >= 8
        and len(business_points) >= 2
        and len(financial_points) >= 2
        and len(valuation_points) >= 1
        and len(growth_points) >= 1
    )

    # --------------------------------------------------------
    # FINAL VERDICT
    # --------------------------------------------------------

    if available < 5:
        verdict = "INSUFFICIENT FUNDAMENTAL DATA"

    elif overall_score is None:
        verdict = "INSUFFICIENT EVIDENCE"

    elif not fundamental_ready:
        verdict = "WORTH FURTHER RESEARCH"

    elif overall_score >= 80 and not critical_risks:
        verdict = "BUY"

    elif overall_score >= 70 and not critical_risks:
        verdict = "POTENTIAL BUY"

    elif overall_score >= 55:
        verdict = "WORTH FURTHER RESEARCH"

    elif overall_score >= 40:
        verdict = "HOLD / WATCH"

    else:
        verdict = "HIGH RISK"

    if critical_risks and verdict in ("BUY", "POTENTIAL BUY"):
        verdict = "HIGH RISK / CAUTION"

    return {
        "verdict": verdict,
        "strengths": strengths,
        "concerns": concerns,
        "warnings": warnings,
        "available_metrics": available,
        "overall_score": overall_score,
        "categories": categories,
        "critical_risks": critical_risks
    }


# ============================================================
# COMPLETE STOCK ANALYSIS
# ============================================================

def analyse(ticker):

    result, prices, volumes, dates = fetch_stock(ticker)

    meta = result["meta"]
    ticker = meta.get("resolvedSymbol", ticker)

    technical = analyse_technicals(prices, volumes)
    publish_chart_data(result, ticker, prices, volumes, dates)

    quote_type = str(meta.get("instrumentType", meta.get("quoteType", "UNKNOWN"))).upper()
    company_types = {"EQUITY", "ETF", "MUTUALFUND"}
    if quote_type in company_types or quote_type == "UNKNOWN":
        fundamentals_data = fetch_fundamentals(ticker)
        if "_error" in fundamentals_data:
            fundamentals = analyse_fundamentals({})
        else:
            fundamentals = analyse_fundamentals(fundamentals_data)
    else:
        fundamentals = analyse_fundamentals({})

    trend, momentum = technical_interpretation(technical)

    assessment = assess_stock(fundamentals, technical)

    verdict = assessment["verdict"]
    if quote_type not in company_types and quote_type != "UNKNOWN":
        verdict = "TECHNICAL SCREEN ONLY · NOT AN EQUITY VALUATION"
    strengths = assessment["strengths"]
    concerns = assessment["concerns"]
    warnings = list(assessment["warnings"])
    if quote_type not in company_types and quote_type != "UNKNOWN":
        warnings = [w for w in warnings if "Limited fundamental coverage" not in w]

    # --------------------------------------------------------
    # HISTORY COVERAGE AND IPO WARNING
    # --------------------------------------------------------

    observations = len(prices)

    first_date = dates[0] if dates else None
    last_date = dates[-1] if dates else None

    if observations < MIN_HISTORY_FOR_FULL_TECHNICALS:
        warnings.append(
            "LIMITED TRADING HISTORY: Fewer than 50 observations. "
            "Some technical indicators cannot be calculated. "
            "This may be a newly listed security."
        )

    if observations < 20:
        warnings.append(
            "VERY SHORT PRICE HISTORY: SMA 20 and several "
            "technical indicators are unavailable."
        )

    if first_date and last_date:
        history_days = (
            last_date.date() - first_date.date()
        ).days

        if history_days < 90:
            warnings.append(
                "RECENT LISTING / LIMITED HISTORY: "
                "The available market history covers less than "
                "90 calendar days. IPO status has not been "
                "independently confirmed."
            )

    # --------------------------------------------------------
    # REPORT
    # --------------------------------------------------------

    print("\n" + "=" * 58)
    print("             SHRISHTI FINANCE")
    print("          FINANCIAL RESEARCH REPORT")
    print("=" * 58)

    print("\n--- INSTRUMENT PROFILE ---")

    print(
        "Name:",
        meta.get("longName") or meta.get("shortName") or ticker
    )

    print("Ticker:", ticker)
    print("Instrument type:", quote_type.replace("_", " "))

    print(
        "Currency:",
        meta.get("currency", "Unknown")
    )

    print(
        "Sector:",
        fundamentals["sector"] or "Unavailable"
    )

    print(
        "Industry:",
        fundamentals["industry"] or "Unavailable"
    )

    # MARKET DATA.
    print("\n--- MARKET DATA ---")

    print(
        "Latest available price:",
        format_number(technical["price"])
    )

    if technical["daily_change"] is not None:
        print(
            "Daily change:",
            round(technical["daily_change"], 2), "%"
        )
    else:
        print("Daily change: Unavailable")

    if technical["period_return"] is not None:
        print(
            "Return since first available observation:",
            round(technical["period_return"], 2), "%"
        )
    else:
        print("Historical return: Unavailable")

    # TECHNICAL ANALYSIS.
    print("\n--- TECHNICAL ANALYSIS ---")

    print("SMA 20:", format_number(technical["sma20"]))
    print("SMA 50:", format_number(technical["sma50"]))
    print("EMA 20:", format_number(technical["ema20"]))
    print("EMA 50:", format_number(technical["ema50"]))
    print("RSI 14:", format_number(technical["rsi"]))
    print("MACD:", format_number(technical["macd"]))

    print(
        "MACD signal:",
        format_number(technical["signal"])
    )

    print(
        "MACD histogram:",
        format_number(technical["histogram"])
    )

    if technical["volatility"] is not None:
        print(
            "Annualised historical volatility:",
            round(technical["volatility"], 2), "%"
        )
    else:
        print("Annualised historical volatility: Unavailable")

    print("Trend:", trend)
    print("Momentum:", momentum)

    # VOLUME.
    print("\n--- VOLUME ANALYSIS ---")

    print(
        "Latest volume:",
        format_number(technical["latest_volume"])
    )

    print(
        "20-day average volume:",
        format_number(technical["average_volume"])
    )

    if technical["volume_ratio"] is not None:
        print(
            "Volume vs average:",
            round(technical["volume_ratio"], 2), "x"
        )

    # FUNDAMENTALS.
    print("\n--- FUNDAMENTAL ANALYSIS ---")
    if quote_type not in company_types and quote_type != "UNKNOWN":
        print("Company financial ratios are not applicable to this instrument type.")

    fundamental_labels = {
        "market_cap": "Market capitalisation",
        "pe": "Trailing P/E",
        "forward_pe": "Forward P/E",
        "pb": "Price-to-book",
        "eps": "Trailing EPS",
        "revenue_growth": "Revenue growth",
        "earnings_growth": "Earnings growth",
        "profit_margin": "Profit margin",
        "operating_margin": "Operating margin",
        "roe": "Return on equity",
        "roa": "Return on assets",
        "debt_equity": "Debt-to-equity",
        "current_ratio": "Current ratio",
        "free_cash_flow": "Free cash flow",
        "total_debt": "Total debt",
        "total_cash": "Total cash"
    }

    percentage_metrics = {
        "revenue_growth",
        "earnings_growth",
        "profit_margin",
        "operating_margin",
        "roe",
        "roa"
    }

    if quote_type in company_types or quote_type == "UNKNOWN":
        for key, label in fundamental_labels.items():
            value = fundamentals[key]
            if key in percentage_metrics:
                display = format_percent(value)
            elif key == "debt_equity":
                display = f"{value:.2f}%" if value is not None else "Unavailable"
            else:
                display = format_number(value)
            print(f"{label}: {display}")

        print(
            "\nNumerical fundamental fields available:",
            assessment["available_metrics"],
            "of",
            len(fundamental_labels)
        )
    else:
        print("Equity/company fundamental ratios: Not applicable to this instrument type.")

    if "_error" in fundamentals_data:
        print(
            "\nFundamental data error:",
            fundamentals_data["_error"]
        )

        print("Fundamental assessment is incomplete.")

    # RESEARCH FINDINGS.
    print("\n--- RESEARCH FINDINGS ---")

    if strengths:
        print("\nPositive factors:")
        for item in strengths:
            print("+", item)
    else:
        print("\nPositive factors: Insufficient evidence")

    if concerns:
        print("\nRisk factors:")
        for item in concerns:
            print("-", item)
    else:
        print("\nRisk factors: No major automated flags detected.")

    # SCORE.
    print("\n--- RESEARCH SCORE ---")

    if quote_type not in company_types and quote_type != "UNKNOWN":
        print("Company valuation score: Not applicable. Review the technical indicators and instrument-specific risks.")
    elif assessment["overall_score"] is not None:
        print(
            "Overall screening score:",
            round(assessment["overall_score"], 2), "/ 100"
        )
    else:
        print("Overall screening score: Unavailable")

    for name, (score, weight) in assessment["categories"].items():
        if score is not None:
            print(
                f"{name}: {round(score, 2)}/100 "
                f"(weight {weight}%)"
            )
        else:
            print(f"{name}: Not enough data")

    # WARNINGS.
    print("\n--- DATA AND RESEARCH WARNINGS ---")

    if warnings:
        for warning in warnings:
            print("WARNING:", warning)
    else:
        print("No major data coverage warnings.")

    if assessment["critical_risks"]:
        for risk in assessment["critical_risks"]:
            print("CRITICAL RISK:", risk)

    # FINAL ASSESSMENT.
    print("\n" + "=" * 58)
    print("             FINAL ASSESSMENT")
    print("=" * 58)

    print("\n", verdict)

    print(
        "\nThis is a preliminary screening result, "
        "not a personalised investment recommendation."
    )

    if "_error" in fundamentals_data:
        print(
            "WARNING: Fundamental data could not be retrieved. "
            "The assessment is incomplete."
        )

    # DATA INFORMATION.
    print("\n--- DATA INFORMATION ---")

    print("Historical observations:", observations)

    if first_date:
        print(
            "First available observation:",
            first_date.strftime("%Y-%m-%d")
        )

    if last_date:
        print(
            "Last available observation:",
            last_date.strftime("%Y-%m-%d")
        )

    print(
        "Retrieved at:",
        datetime.now().strftime("%Y-%m-%d %H:%M")
    )

    print("Source: Yahoo Finance")
    print("Requested historical period: Full available daily history")
    print("Resolved Yahoo symbol:", meta.get("resolvedSymbol", ticker))

    print("\nDISCLAIMER")

    print(
        "Data may be delayed, incomplete or revised."
    )

    print(
        "Screening scores are heuristic and are not "
        "validated predictions of future returns."
    )

    print(
        "Valuation is not yet adjusted for sector peers."
    )

    print(
        "A BUY assessment does not guarantee a positive return."
    )

    print("No trades are executed by this program.")

    print("=" * 58)



# ============================================================
# LOCAL PORTFOLIO STORAGE AND IMPORT
# ============================================================

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PORTFOLIO_FILE = os.path.join(APP_DIR, "shrishti_portfolio.json")
portfolio_lock = threading.Lock()


def load_portfolio():
    try:
        with open(PORTFOLIO_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, list) else []
    except FileNotFoundError:
        return []
    except (json.JSONDecodeError, OSError):
        return []


def save_portfolio(items):
    temporary = PORTFOLIO_FILE + ".tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(items, file, indent=2)
    os.replace(temporary, PORTFOLIO_FILE)


def normalize_header(value):
    return "".join(ch for ch in str(value).strip().lower() if ch.isalnum())


def parse_number(value):
    if value is None:
        return None
    cleaned = str(value).strip().replace(",", "").replace("₹", "").replace("$", "")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def normalize_portfolio_rows(rows):
    """Accept common broker/export column names and return normalized holdings."""
    aliases = {
        "symbol": {"symbol", "ticker", "stocksymbol", "tradingsymbol", "scrip", "scripcode", "instrument"},
        "quantity": {"quantity", "qty", "shares", "units", "netquantity", "holdingquantity"},
        "average_price": {"averageprice", "avgprice", "buyprice", "averagecost", "costprice", "purchaseprice", "avgcost"},
        "multiplier": {"multiplier", "contractmultiplier", "contractsize", "unitspercontract"},
    }
    normalized = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        mapped = {normalize_header(k): v for k, v in row.items() if k is not None}
        values = {}
        for field, names in aliases.items():
            values[field] = next((mapped[name] for name in names if name in mapped), None)
        symbol = resolve_known_symbol_alias(values["symbol"] or "")
        quantity = parse_number(values["quantity"])
        average_price = parse_number(values["average_price"])
        multiplier = parse_number(values["multiplier"])
        if not symbol or quantity is None or quantity <= 0:
            continue
        if not all(ch.isalnum() or ch in ".-^=" for ch in symbol):
            continue
        normalized.append({
            "symbol": symbol,
            "quantity": quantity,
            "average_price": average_price if average_price is not None and average_price >= 0 else None,
            "multiplier": multiplier if multiplier is not None and multiplier > 0 else 1.0
        })
    if not normalized:
        raise ValueError(
            "No holdings were recognised. Include columns for Symbol/Ticker and Quantity/Shares. "
            "Average Price is optional but recommended."
        )
    return normalized


def read_xlsx_rows(content):
    """Read the first worksheet of a standard .xlsx file using Python's standard library."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            for item in root.findall("m:si", ns):
                shared.append("".join(node.text or "" for node in item.findall(".//m:t", ns)))

        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        ns_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        first_sheet = workbook.find(f"{{{ns_main}}}sheets/{{{ns_main}}}sheet")
        if first_sheet is None:
            raise ValueError("The XLSX file has no worksheet.")
        rel_id = first_sheet.attrib.get(f"{{{ns_rel}}}id")
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        rel_ns = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
        target = next((r.attrib.get("Target") for r in rels.findall(rel_ns) if r.attrib.get("Id") == rel_id), None)
        if not target:
            raise ValueError("Could not locate the first worksheet in this XLSX file.")
        sheet_path = target.lstrip("/") if target.startswith("/") else "xl/" + target
        sheet_path = sheet_path.replace("xl/xl/", "xl/")
        sheet = ET.fromstring(archive.read(sheet_path))
        ns = {"m": ns_main}
        matrix = []
        for row in sheet.findall(".//m:sheetData/m:row", ns):
            cells = {}
            for cell in row.findall("m:c", ns):
                ref = cell.attrib.get("r", "")
                letters = "".join(ch for ch in ref if ch.isalpha())
                col = 0
                for ch in letters:
                    col = col * 26 + ord(ch.upper()) - 64
                col -= 1
                value_node = cell.find("m:v", ns)
                value = value_node.text if value_node is not None else ""
                if cell.attrib.get("t") == "s" and value:
                    value = shared[int(value)]
                elif cell.attrib.get("t") == "inlineStr":
                    value = "".join(t.text or "" for t in cell.findall(".//m:t", ns))
                cells[col] = value
            if cells:
                matrix.append([cells.get(i, "") for i in range(max(cells) + 1)])
        if len(matrix) < 2:
            raise ValueError("The first worksheet does not contain a header and holdings rows.")
        headers = matrix[0]
        return [dict(zip(headers, row + [""] * max(0, len(headers) - len(row)))) for row in matrix[1:]]


def parse_portfolio_file(filename, content):
    extension = os.path.splitext(filename.lower())[1]
    if extension == ".csv":
        text_data = content.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text_data[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.DictReader(io.StringIO(text_data), dialect=dialect))
    elif extension == ".xlsx":
        rows = read_xlsx_rows(content)
    elif extension == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ValueError("PDF import needs pypdf. Run: python -m pip install pypdf")
        reader = PdfReader(io.BytesIO(content))
        text_data = "\n".join(page.extract_text() or "" for page in reader.pages)
        lines = [line.strip() for line in text_data.splitlines() if line.strip()]
        # Broker PDF statements differ substantially. Accept only clear CSV-like tables.
        rows = []
        for line in lines:
            parts = [part.strip() for part in line.split("\t")]
            if len(parts) >= 2:
                rows.append(parts)
        if len(rows) >= 2:
            rows = [dict(zip(rows[0], row)) for row in rows[1:]]
        else:
            raise ValueError("This PDF does not expose a clear text table. Export the holdings as CSV or XLSX instead.")
    else:
        raise ValueError("Supported imports: CSV and XLSX. PDF support is best-effort for text-based statements.")
    return normalize_portfolio_rows(rows)


def merge_portfolio(imported):
    """Update imported symbols as a statement snapshot; preserve other saved symbols."""
    grouped = {}
    for item in imported:
        symbol = item["symbol"]
        existing = grouped.get(symbol)
        if existing is None:
            grouped[symbol] = dict(item)
            continue
        old_qty = float(existing["quantity"])
        new_qty = float(item["quantity"])
        old_avg = existing.get("average_price")
        new_avg = item.get("average_price")
        if old_avg is not None and new_avg is not None:
            existing["average_price"] = ((old_qty * old_avg) + (new_qty * new_avg)) / (old_qty + new_qty)
        elif new_avg is not None:
            existing["average_price"] = new_avg
        existing["quantity"] = old_qty + new_qty

    with portfolio_lock:
        current = load_portfolio()
        by_symbol = {item["symbol"]: item for item in current if item.get("symbol")}
        # A newly imported statement replaces quantities for symbols it contains.
        # Other saved symbols remain untouched. Re-importing the same file won't double holdings.
        by_symbol.update(grouped)
        saved = list(by_symbol.values())
        save_portfolio(saved)
        return saved


def get_portfolio_snapshot():
    with portfolio_lock:
        holdings = [dict(item) for item in load_portfolio()]
    output = []
    for item in holdings:
        symbol = item["symbol"]
        latest = None
        currency = ""
        instrument_type = "UNKNOWN"
        try:
            safe = quote(symbol, safe=".-^=")
            url = f"{BASE_URL}/v8/finance/chart/{safe}?range=5d&interval=1d"
            response = yahoo_get(url)
            result = (response.get("chart", {}).get("result") or [None])[0]
            if result:
                meta = result.get("meta", {})
                currency = meta.get("currency", "")
                instrument_type = str(meta.get("quoteType") or meta.get("instrumentType") or "UNKNOWN").upper()
                closes = result.get("indicators", {}).get("quote", [{}])[0].get("close", [])
                latest = next((float(value) for value in reversed(closes) if value is not None), None)
        except Exception:
            pass
        quantity = float(item.get("quantity", 0))
        multiplier = float(item.get("multiplier", 1) or 1)
        average = item.get("average_price")
        is_benchmark = instrument_type == "INDEX"
        effective_units = quantity * multiplier
        # An index is a reference benchmark, not an owned asset. Never
        # present its index level as portfolio market value or profit/loss.
        cost = None if is_benchmark else (effective_units * average if average is not None else None)
        value = None if is_benchmark else (effective_units * latest if latest is not None else None)
        pnl = value - cost if value is not None and cost is not None else None
        output.append({
            "symbol": symbol, "quantity": quantity, "multiplier": multiplier, "average_price": average,
            "current_price": latest, "currency": currency, "instrument_type": instrument_type,
            "is_benchmark": is_benchmark,
            "cost_basis": cost, "market_value": value, "unrealised_pnl": pnl
        })
    return output


# ============================================================
# LOCAL TRADINGVIEW-LIGHTWEIGHT-CHARTS DASHBOARD
# ============================================================

chart_payload = None
chart_payload_lock = threading.Lock()


def moving_average_series(values, dates, period, exponential=False):
    if exponential:
        calculated = ema_series(values, period)
    else:
        calculated = [None] * len(values)
        for index in range(period - 1, len(values)):
            calculated[index] = sum(values[index - period + 1:index + 1]) / period

    return [
        {"time": dates[i], "value": round(value, 6)}
        for i, value in enumerate(calculated)
        if value is not None
    ]


def rsi_series(values, dates, period=14):
    output = [None] * len(values)
    if len(values) <= period:
        return []

    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(change, 0) for change in changes]
    losses = [max(-change, 0) for change in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    def calculate_rsi(gain, loss):
        if loss == 0:
            return 100.0 if gain > 0 else 50.0
        rs = gain / loss
        return 100 - (100 / (1 + rs))

    output[period] = calculate_rsi(avg_gain, avg_loss)

    for i in range(period, len(changes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        output[i + 1] = calculate_rsi(avg_gain, avg_loss)

    return [
        {"time": dates[i], "value": round(value, 4)}
        for i, value in enumerate(output)
        if value is not None
    ]


def macd_series(values, dates):
    fast = ema_series(values, 12)
    slow = ema_series(values, 26)

    macd_values = [
        (fast[i] - slow[i]) if fast[i] is not None and slow[i] is not None else None
        for i in range(len(values))
    ]

    valid_macd = [value for value in macd_values if value is not None]
    signal_compact = ema_series(valid_macd, 9)
    signal_values = [None] * len(values)

    valid_positions = [i for i, value in enumerate(macd_values) if value is not None]
    for j, position in enumerate(valid_positions):
        if j < len(signal_compact):
            signal_values[position] = signal_compact[j]

    line = []
    signal = []
    histogram = []

    for i, value in enumerate(macd_values):
        if value is None:
            continue
        line.append({"time": dates[i], "value": round(value, 6)})
        if signal_values[i] is not None:
            signal.append({"time": dates[i], "value": round(signal_values[i], 6)})
            histogram.append({
                "time": dates[i],
                "value": round(value - signal_values[i], 6),
                "color": "#26a69a" if value >= signal_values[i] else "#ef5350"
            })

    return line, signal, histogram


def publish_chart_data(result, ticker, prices, volumes, dates):
    global chart_payload

    quotes = result.get("indicators", {}).get("quote", [{}])[0]
    timestamps = result.get("timestamp", [])

    raw_open = quotes.get("open", [])
    raw_high = quotes.get("high", [])
    raw_low = quotes.get("low", [])
    raw_close = quotes.get("close", [])
    raw_volume = quotes.get("volume", [])

    candles = []
    volume_bars = []

    for i, timestamp in enumerate(timestamps):
        if i >= len(raw_close):
            continue

        o = raw_open[i] if i < len(raw_open) else None
        h = raw_high[i] if i < len(raw_high) else None
        low = raw_low[i] if i < len(raw_low) else None
        c = raw_close[i]

        if None in (o, h, low, c):
            continue

        day = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")
        candles.append({
            "time": day,
            "open": round(float(o), 6),
            "high": round(float(h), 6),
            "low": round(float(low), 6),
            "close": round(float(c), 6)
        })

        volume = raw_volume[i] if i < len(raw_volume) else None
        if volume is not None:
            volume_bars.append({
                "time": day,
                "value": int(volume),
                "color": "#26a69a" if float(c) >= float(o) else "#ef5350"
            })

    # The close-price arrays and dates are aligned by fetch_stock().
    date_labels = [day.strftime("%Y-%m-%d") for day in dates]
    macd_line, macd_signal, macd_histogram = macd_series(prices, date_labels)

    payload = {
        "ticker": ticker,
        "currency": result.get("meta", {}).get("currency", ""),
        "quote_type": result.get("meta", {}).get("quoteType") or result.get("meta", {}).get("instrumentType", "UNKNOWN"),
        "is_intraday": False,
        "candles": candles,
        "volume": volume_bars,
        "sma20": moving_average_series(prices, date_labels, 20),
        "sma50": moving_average_series(prices, date_labels, 50),
        "ema20": moving_average_series(prices, date_labels, 20, True),
        "ema50": moving_average_series(prices, date_labels, 50, True),
        "rsi": rsi_series(prices, date_labels),
        "macd": macd_line,
        "macd_signal": macd_signal,
        "macd_histogram": macd_histogram,
        "first_session": date_labels[0] if date_labels else None,
        "last_session": date_labels[-1] if date_labels else None,
        "history_scope": "Full available daily history",
        "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    with chart_payload_lock:
        chart_payload = payload


CHART_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Shrishti Finance | Market Charts</title>
<script src="https://unpkg.com/lightweight-charts/dist/lightweight-charts.standalone.production.js"></script>
<style>
:root{color-scheme:dark;--bg:#080d16;--panel:#101827;--line:#1e2b3e;--muted:#8fa1b8;--text:#e8eef7;--accent:#63a8ff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px Inter,Segoe UI,Arial,sans-serif}
header{padding:20px 24px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
.brand{font-size:20px;font-weight:700;letter-spacing:.5px}.sub{color:var(--muted);margin-top:5px;font-size:12px}
.status{color:#9db3ca;font-size:12px}.wrap{max-width:1400px;margin:auto;padding:18px}
.top{display:flex;justify-content:space-between;align-items:end;gap:14px;flex-wrap:wrap;margin-bottom:14px}
h1{font-size:24px;margin:0 0 5px}.meta{color:var(--muted);font-size:12px}
.controls{display:flex;gap:10px;flex-wrap:wrap;align-items:center;color:#b9c7d8;font-size:12px}.rangebar{display:flex;gap:5px;flex-wrap:wrap}.rangebar button,.actionbtn{background:#172438;color:#dce8f6;border:1px solid #30445f;border-radius:6px;padding:7px 10px;cursor:pointer}.rangebar button.active{background:#24558a;border-color:#63a8ff}.portfolio-table{width:100%;border-collapse:collapse;font-size:12px}.portfolio-table th,.portfolio-table td{text-align:right;padding:9px 7px;border-bottom:1px solid #243247;white-space:nowrap}.portfolio-table th:first-child,.portfolio-table td:first-child{text-align:left}.portfolio-scroll{overflow-x:auto}.positive{color:#47c9a2}.negative{color:#ff7777}.importline{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
input{background:#111c2c;color:white;border:1px solid #2b3b52;border-radius:7px;padding:8px 10px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px;margin-bottom:12px}
.card-title{font-weight:600;margin:2px 0 10px;color:#cbd8e8}
.chart{width:100%;height:390px}.smallchart{width:100%;height:145px}
.note{color:var(--muted);font-size:11px;line-height:1.5;padding:8px 2px}
.check{display:flex;gap:5px;align-items:center}
#message{padding:25px;text-align:center;color:var(--muted)}
a{color:#8dbdff}
@media(max-width:650px){header{padding:16px}.wrap{padding:10px}.chart{height:320px}}
</style>
</head>
<body>
<header>
 <div><div class="brand">SHRISHTI FINANCE</div><div class="sub">Independent financial research dashboard · Full available trading history</div></div>
 <div class="status">LOCAL SESSION · NO ORDER EXECUTION</div>
</header>
<main class="wrap">
 <div class="top">
  <div><h1 id="ticker">Waiting for ticker</h1><div class="meta" id="updated">Enter a ticker in the Python terminal to load its chart.</div></div>
  <div class="controls">
   <div class="rangebar" id="rangebar">
    <button data-range="1D5">1D · 5m</button><button data-range="1D15">1D · 15m</button><button data-range="5D15">5D · 15m</button>
    <button data-range="1M">1M</button><button data-range="3M">3M</button><button data-range="6M">6M</button><button data-range="1Y">1Y</button><button data-range="5Y">5Y</button><button data-range="ALL" class="active">ALL</button>
   </div>
   <label class="check"><input type="checkbox" id="sma20" checked> SMA 20</label>
   <label class="check"><input type="checkbox" id="sma50" checked> SMA 50</label>
   <label class="check"><input type="checkbox" id="ema20"> EMA 20</label>
   <label class="check"><input type="checkbox" id="ema50"> EMA 50</label>
  </div>
 </div>
 <section class="card"><div class="card-title">Price · Candlesticks</div><div id="price" class="chart"></div></section>
 <section class="card"><div class="card-title">Trading volume</div><div id="volume" class="smallchart"></div></section>
 <section class="card"><div class="card-title">Relative Strength Index · RSI 14</div><div id="rsi" class="smallchart"></div></section>
 <section class="card"><div class="card-title">MACD · 12 / 26 / 9</div><div id="macd" class="smallchart"></div></section>
 <section class="card">
  <div class="card-title">My Portfolio · Local file storage</div>
  <div class="importline"><input type="file" id="portfolioFile" accept=".csv,.xlsx,.pdf"><button class="actionbtn" id="importPortfolio">Import holdings</button><button class="actionbtn" id="refreshPortfolio">Refresh prices</button><span class="meta" id="portfolioStatus">Import a CSV or XLSX holdings file. No account or cloud database.</span></div>
  <div class="portfolio-scroll"><table class="portfolio-table"><thead><tr><th>Symbol</th><th>Quantity</th><th>Multiplier</th><th>Average cost</th><th>Latest price</th><th>Market value</th><th>Unrealised P/L</th></tr></thead><tbody id="portfolioRows"><tr><td colspan="7">No holdings imported yet.</td></tr></tbody></table></div>
  <div class="note">Holdings and benchmarks are saved locally in shrishti_portfolio.json. Stocks, ETFs, crypto, FX pairs, Yahoo-listed futures and market indices can be tracked by Yahoo symbol. Examples: BTC-USD, ETH-USD, EURUSD=X, USDINR=X, GC=F (gold), SI=F (silver), SPY, QQQ, ^NSEI (NIFTY 50), ^NSEBANK (NIFTY Bank), ^BSESN (SENSEX), ^GSPC (S&amp;P 500), ^IXIC (NASDAQ Composite) and ^DJI (Dow Jones). You can also enter common index names such as NIFTY 50, BANK NIFTY, SENSEX or S&amp;P 500. Quantity means units of the quoted instrument. For futures, set Multiplier / Contract Size in your import file where applicable. CSV and XLSX are supported; PDF import is best-effort. Indices can be tracked as benchmarks; their index levels are not counted as owned portfolio value. To track actual invested exposure, add the ETF or index fund you own. Prices may be delayed.</div>
 </section>
 <div id="message">Waiting for market data from Shrishti Finance...</div>
 <div class="note">Chart rendering by <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">TradingView</a> Lightweight Charts™. Market data supplied by Yahoo Finance and may be delayed, incomplete or revised. Indicators are calculated locally by this application. This page does not execute trades.</div>
</main>
<script>
(() => {
 const L = window.LightweightCharts;
 const common = {layout:{background:{type:'solid',color:'#101827'},textColor:'#aab8ca'},grid:{vertLines:{color:'#1b293b'},horzLines:{color:'#1b293b'}},rightPriceScale:{borderColor:'#29384c'},timeScale:{borderColor:'#29384c',timeVisible:false},crosshair:{mode:0},autoSize:true};
 if(!L){document.getElementById('message').textContent='Could not load the chart library. Check your internet connection and refresh.';return;}
 const priceChart=L.createChart(document.getElementById('price'),{...common,height:390});
 const candles=priceChart.addSeries(L.CandlestickSeries,{upColor:'#26a69a',downColor:'#ef5350',borderVisible:false,wickUpColor:'#26a69a',wickDownColor:'#ef5350'});
 const overlays={
  sma20:priceChart.addSeries(L.LineSeries,{color:'#f5c451',lineWidth:2,priceLineVisible:false,lastValueVisible:false}),
  sma50:priceChart.addSeries(L.LineSeries,{color:'#e58bff',lineWidth:2,priceLineVisible:false,lastValueVisible:false}),
  ema20:priceChart.addSeries(L.LineSeries,{color:'#62b5ff',lineWidth:1,priceLineVisible:false,lastValueVisible:false}),
  ema50:priceChart.addSeries(L.LineSeries,{color:'#ff9c70',lineWidth:1,priceLineVisible:false,lastValueVisible:false})
 };
 const volumeChart=L.createChart(document.getElementById('volume'),{...common,height:145});
 const volume=volumeChart.addSeries(L.HistogramSeries,{priceFormat:{type:'volume'},priceScaleId:''});
 volumeChart.priceScale('').applyOptions({scaleMargins:{top:.1,bottom:0}});
 const rsiChart=L.createChart(document.getElementById('rsi'),{...common,height:145});
 const rsiLine=rsiChart.addSeries(L.LineSeries,{color:'#b58cff',lineWidth:2,priceLineVisible:false});
 rsiChart.priceScale('right').applyOptions({scaleMargins:{top:.1,bottom:.1}});
 const macdChart=L.createChart(document.getElementById('macd'),{...common,height:145});
 const macdLine=macdChart.addSeries(L.LineSeries,{color:'#62b5ff',lineWidth:2,priceLineVisible:false});
 const macdSignal=macdChart.addSeries(L.LineSeries,{color:'#f5c451',lineWidth:1,priceLineVisible:false});
 const macdHist=macdChart.addSeries(L.HistogramSeries,{priceLineVisible:false});
 const charts=[priceChart,volumeChart,rsiChart,macdChart];
 let lastTicker='';
 let activeRange='ALL';
 let lastCandleDate=null;
 let dailyPayload=null;
 function applyPayload(d){
  if(!d || !d.candles || !d.candles.length)return;
  candles.setData(d.candles);
  volume.setData(d.volume||[]);
  overlays.sma20.setData(d.sma20||[]);overlays.sma50.setData(d.sma50||[]);
  overlays.ema20.setData(d.ema20||[]);overlays.ema50.setData(d.ema50||[]);
  rsiLine.setData(d.rsi||[]);macdLine.setData(d.macd||[]);
  macdSignal.setData(d.macd_signal||[]);macdHist.setData(d.macd_histogram||[]);
  setVisibility();
  charts.forEach(c=>c.applyOptions({timeScale:{timeVisible:!!d.is_intraday,secondsVisible:false}}));
  document.getElementById('ticker').textContent=d.ticker+(d.currency?' · '+d.currency:'');
  const span=(d.first_session&&d.last_session)?(' · '+d.first_session+' to '+d.last_session):'';
  const kind=d.is_intraday?(' · '+d.interval+' intraday'):' · daily candles';
  document.getElementById('updated').textContent='Last loaded: '+d.last_updated+' · '+d.candles.length+' candles'+kind+span;
  document.getElementById('updated').dataset.stamp=d.last_updated;
  document.getElementById('message').textContent='';
  if(d.is_intraday){charts.forEach(c=>c.timeScale().fitContent());}
  else {lastCandleDate=d.last_session;setDailyRange(activeRange);}
 }
 function setDailyRange(range){
  if(!dailyPayload || !lastCandleDate)return;
  if(range==='ALL'){charts.forEach(c=>c.timeScale().fitContent());return;}
  const days={'1M':31,'3M':93,'6M':186,'1Y':366,'5Y':1830}[range]||366;
  const end=new Date(lastCandleDate+'T00:00:00Z');
  const start=new Date(end.getTime()-days*86400000);
  const fmt=d=>d.toISOString().slice(0,10);
  try{priceChart.timeScale().setVisibleRange({from:fmt(start),to:fmt(end)});}catch(e){priceChart.timeScale().fitContent();}
 }
 async function setRange(range){
  activeRange=range;
  document.querySelectorAll('#rangebar button').forEach(b=>b.classList.toggle('active',b.dataset.range===range));
  if(['1D5','1D15','5D15'].includes(range)){
   if(!lastTicker)return;
   const period=range==='5D15'?'5d':'1d';
   const interval=range==='1D15'?'15m':(range==='5D15'?'15m':'5m');
   document.getElementById('message').textContent='Loading Yahoo '+interval+' intraday candles...';
   try{
    const response=await fetch('/intraday?symbol='+encodeURIComponent(lastTicker)+'&period='+period+'&interval='+interval,{cache:'no-store'});
    const data=await response.json();
    if(!response.ok)throw new Error(data.error||'Intraday data unavailable');
    applyPayload(data);
   }catch(e){document.getElementById('message').textContent=e.message+' · Daily history remains available.';}
   return;
  }
  if(dailyPayload){applyPayload(dailyPayload);setDailyRange(range);}
 }
 document.querySelectorAll('#rangebar button').forEach(b=>b.addEventListener('click',()=>setRange(b.dataset.range)));
 function setVisibility(){
  Object.keys(overlays).forEach(k=>overlays[k].applyOptions({visible:document.getElementById(k).checked}));
 }
 Object.keys(overlays).forEach(k=>document.getElementById(k).addEventListener('change',setVisibility));
 function syncRange(source){
  source.timeScale().subscribeVisibleLogicalRangeChange(range=>{
   if(!range)return;
   charts.forEach(c=>{if(c!==source){try{c.timeScale().setVisibleLogicalRange(range)}catch(e){}}});
  });
 }
 charts.forEach(syncRange);
 async function refresh(){
  try{
   const response=await fetch('/api',{cache:'no-store'});
   if(!response.ok)return;
   const d=await response.json();
   if(!d || !d.candles || !d.candles.length)return;
   if(d.ticker===lastTicker && dailyPayload && d.last_updated===dailyPayload.last_updated)return;
   const changedTicker=d.ticker!==lastTicker;
   lastTicker=d.ticker;
   dailyPayload=d;
   if(changedTicker && ['1D5','1D15','5D15'].includes(activeRange))activeRange='ALL';
   applyPayload(d);
   if(!['1D5','1D15','5D15'].includes(activeRange))setDailyRange(activeRange);
   document.querySelectorAll('#rangebar button').forEach(b=>b.classList.toggle('active',b.dataset.range===activeRange));
  }catch(e){document.getElementById('message').textContent='Waiting for Python market data...';}
 }
 async function loadPortfolio(){
  const status=document.getElementById('portfolioStatus');
  status.textContent='Loading portfolio prices...';
  try{
   const response=await fetch('/portfolio',{cache:'no-store'});const data=await response.json();
   const rows=document.getElementById('portfolioRows');
   if(!data.length){rows.innerHTML='<tr><td colspan="7">No holdings imported yet.</td></tr>';status.textContent='No holdings saved yet.';return;}
   rows.innerHTML=data.map(x=>{
    const fmt=v=>v===null||v===undefined?'Unavailable':Number(v).toLocaleString(undefined,{maximumFractionDigits:4});
    const pnl=x.unrealised_pnl;const cls=pnl===null?'':(pnl>=0?'positive':'negative');
    const label=x.is_benchmark?' <span class="meta">INDEX BENCHMARK</span>':'';
    return `<tr><td>${x.symbol}${label}</td><td>${x.is_benchmark?'Watch':fmt(x.quantity)}</td><td>${x.is_benchmark?'—':fmt(x.multiplier||1)}</td><td>${x.is_benchmark?'—':fmt(x.average_price)}</td><td>${fmt(x.current_price)} ${x.currency||''}</td><td>${x.is_benchmark?'—':fmt(x.market_value)}</td><td class="${cls}">${x.is_benchmark?'—':fmt(pnl)}</td></tr>`;
   }).join('');
   status.textContent=data.length+' holdings · stored locally';
  }catch(e){status.textContent='Could not load portfolio.';}
 }
 document.getElementById('importPortfolio').addEventListener('click',async()=>{
  const file=document.getElementById('portfolioFile').files[0];const status=document.getElementById('portfolioStatus');
  if(!file){status.textContent='Choose a CSV, XLSX or text-based PDF file first.';return;}
  status.textContent='Importing '+file.name+'...';
  try{
   const bytes=await file.arrayBuffer();let binary='';const data=new Uint8Array(bytes);for(let i=0;i<data.length;i++)binary+=String.fromCharCode(data[i]);
   const response=await fetch('/import',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({filename:file.name,content: btoa(binary)})});
   const result=await response.json();if(!response.ok)throw new Error(result.error||'Import failed');
   status.textContent='Imported '+result.imported+' rows. '+result.total+' holdings saved.';await loadPortfolio();
  }catch(e){status.textContent=e.message;}
 });
 document.getElementById('refreshPortfolio').addEventListener('click',loadPortfolio);
 refresh();loadPortfolio();setInterval(refresh,1200);
 window.addEventListener('resize',()=>{if(activeRange==='ALL')charts.forEach(c=>c.timeScale().fitContent());});
})();
</script>
</body>
</html>"""


class ShrishtiChartHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            body = CHART_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path.startswith("/intraday?"):
            try:
                params = parse_qs(urlparse(self.path).query)
                symbol = (params.get("symbol") or [""])[0].strip()
                period = (params.get("period") or ["1d"])[0]
                interval = (params.get("interval") or ["5m"])[0]
                if not symbol:
                    raise ValueError("Missing ticker symbol.")
                payload = fetch_intraday(symbol, period, interval)
                status = 200
            except Exception as error:
                payload = {"error": str(error)}
                status = 400
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/portfolio":
            payload = get_portfolio_snapshot()
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/api":
            with chart_payload_lock:
                payload = chart_payload

            if payload is None:
                payload = {"ticker": None, "candles": []}

            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_error(404)

    def do_POST(self):
        if self.path != "/import":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 15 * 1024 * 1024:
                raise ValueError("Upload must be smaller than 15 MB.")
            request_data = json.loads(self.rfile.read(length).decode("utf-8"))
            filename = os.path.basename(str(request_data.get("filename", "holdings.csv")))
            content = base64.b64decode(request_data.get("content", ""), validate=True)
            imported = parse_portfolio_file(filename, content)
            saved = merge_portfolio(imported)
            response = {"imported": len(imported), "total": len(saved)}
            status = 200
        except Exception as error:
            response = {"error": str(error)}
            status = 400
        body = json.dumps(response).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


def start_chart_server():
    server = ThreadingHTTPServer(("127.0.0.1", 8765), ShrishtiChartHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    url = "http://127.0.0.1:8765"
    print("\nSHRISHTI FINANCE CHART: " + url)
    print("Opening your browser. Enter a ticker below in this terminal.")
    webbrowser.open(url)
    return server



# ============================================================
# MAIN PROGRAM
# ============================================================

chart_server = start_chart_server()


while True:

    print("\nSHRISHTI FINANCE")
    print("Enter a stock, ETF, crypto, currency, commodity or index ticker/name, or type EXIT.")

    ticker = input("Ticker: ").strip()

    if ticker.upper() == "EXIT":
        break

    if not ticker:
        continue

    try:
        analyse(ticker)

    except ValueError as error:
        print("\nAnalysis unavailable:", error)

    except HTTPError as error:
        print(
            "\nData provider HTTP error:",
            error.code,
            error.reason
        )

    except URLError as error:
        print(
            "\nNetwork error:",
            error.reason
        )

    except Exception as error:
        print(
            "\nUnexpected analysis error:",
            error
        )
