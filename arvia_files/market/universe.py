PILOT_UNIVERSE = [
    "TCS", "HDFCBANK", "RELIANCE", "HINDUNILVR", "SUNPHARMA", "TMPV", "BHARTIARTL",
    "INFY", "ICICIBANK", "ITC",
]

DEFAULT_WATCHLIST = ["RELIANCE", "TCS", "HDFCBANK", "INFY", "TMPV", "ITC"]

ALIASES = {
    "TATAMOTORS": "TMPV",
    "ZOMATO": "ETERNAL",
    "M&M": "M&M",
}

STOCKS = {
    "HDFCBANK": ("HDFC Bank Ltd", "Banking"),
    "ICICIBANK": ("ICICI Bank Ltd", "Banking"),
    "SBIN": ("State Bank of India", "Banking"),
    "KOTAKBANK": ("Kotak Mahindra Bank Ltd", "Banking"),
    "AXISBANK": ("Axis Bank Ltd", "Banking"),
    "INDUSINDBK": ("IndusInd Bank Ltd", "Banking"),
    "BANKBARODA": ("Bank of Baroda", "Banking"),
    "PNB": ("Punjab National Bank", "Banking"),
    "CANBK": ("Canara Bank", "Banking"),
    "BAJFINANCE": ("Bajaj Finance Ltd", "Financial Services"),
    "BAJAJFINSV": ("Bajaj Finserv Ltd", "Financial Services"),
    "BAJAJHLDNG": ("Bajaj Holdings & Investment Ltd", "Financial Services"),
    "CHOLAFIN": ("Cholamandalam Investment & Finance", "Financial Services"),
    "HDFCLIFE": ("HDFC Life Insurance Co Ltd", "Financial Services"),
    "SBILIFE": ("SBI Life Insurance Co Ltd", "Financial Services"),
    "ICICIGI": ("ICICI Lombard General Insurance", "Financial Services"),
    "SBICARD": ("SBI Cards & Payment Services", "Financial Services"),
    "PFC": ("Power Finance Corporation", "Financial Services"),
    "RECLTD": ("REC Ltd", "Financial Services"),
    "IRFC": ("Indian Railway Finance Corp", "Financial Services"),
    "JIOFIN": ("Jio Financial Services Ltd", "Financial Services"),
    "LICI": ("Life Insurance Corporation of India", "Financial Services"),
    "SHRIRAMFIN": ("Shriram Finance Ltd", "Financial Services"),
    "TCS": ("Tata Consultancy Services Ltd", "IT"),
    "INFY": ("Infosys Ltd", "IT"),
    "HCLTECH": ("HCL Technologies Ltd", "IT"),
    "WIPRO": ("Wipro Ltd", "IT"),
    "TECHM": ("Tech Mahindra Ltd", "IT"),
    "COFORGE": ("Coforge Ltd", "IT"),
    "NAUKRI": ("Info Edge (India) Ltd", "IT"),
    "RELIANCE": ("Reliance Industries Ltd", "Energy"),
    "ONGC": ("Oil & Natural Gas Corp", "Energy"),
    "IOC": ("Indian Oil Corporation", "Energy"),
    "BPCL": ("Bharat Petroleum Corp", "Energy"),
    "GAIL": ("GAIL (India) Ltd", "Energy"),
    "COALINDIA": ("Coal India Ltd", "Energy"),
    "NTPC": ("NTPC Ltd", "Power"),
    "POWERGRID": ("Power Grid Corp of India", "Power"),
    "TATAPOWER": ("Tata Power Co Ltd", "Power"),
    "ADANIGREEN": ("Adani Green Energy Ltd", "Power"),
    "ADANIPOWER": ("Adani Power Ltd", "Power"),
    "ADANIENSOL": ("Adani Energy Solutions Ltd", "Power"),
    "ATGL": ("Adani Total Gas Ltd", "Energy"),
    "HINDUNILVR": ("Hindustan Unilever Ltd", "FMCG"),
    "ITC": ("ITC Ltd", "FMCG"),
    "NESTLEIND": ("Nestle India Ltd", "FMCG"),
    "BRITANNIA": ("Britannia Industries Ltd", "FMCG"),
    "DABUR": ("Dabur India Ltd", "FMCG"),
    "GODREJCP": ("Godrej Consumer Products", "FMCG"),
    "COLPAL": ("Colgate-Palmolive (India)", "FMCG"),
    "MARICO": ("Marico Ltd", "FMCG"),
    "TATACONSUM": ("Tata Consumer Products", "FMCG"),
    "VBL": ("Varun Beverages Ltd", "FMCG"),
    "SUNPHARMA": ("Sun Pharmaceutical Industries", "Pharma"),
    "DRREDDY": ("Dr. Reddy's Laboratories", "Pharma"),
    "CIPLA": ("Cipla Ltd", "Pharma"),
    "DIVISLAB": ("Divi's Laboratories Ltd", "Pharma"),
    "TORNTPHARM": ("Torrent Pharmaceuticals", "Pharma"),
    "ZYDUSLIFE": ("Zydus Lifesciences Ltd", "Pharma"),
    "APOLLOHOSP": ("Apollo Hospitals Enterprise", "Pharma"),
    "MARUTI": ("Maruti Suzuki India Ltd", "Auto"),
    "TMPV": ("Tata Motors Passenger Vehicles (ex-Tata Motors)", "Auto"),
    "M&M": ("Mahindra & Mahindra Ltd", "Auto"),
    "EICHERMOT": ("Eicher Motors Ltd", "Auto"),
    "HEROMOTOCO": ("Hero MotoCorp Ltd", "Auto"),
    "BAJAJ-AUTO": ("Bajaj Auto Ltd", "Auto"),
    "TVSMOTOR": ("TVS Motor Company", "Auto"),
    "BOSCHLTD": ("Bosch Ltd", "Auto"),
    "MOTHERSON": ("Samvardhana Motherson Intl", "Auto"),
    "TATASTEEL": ("Tata Steel Ltd", "Metals"),
    "JSWSTEEL": ("JSW Steel Ltd", "Metals"),
    "HINDALCO": ("Hindalco Industries Ltd", "Metals"),
    "VEDL": ("Vedanta Ltd", "Metals"),
    "JINDALSTEL": ("Jindal Steel & Power", "Metals"),
    "BHARTIARTL": ("Bharti Airtel Ltd", "Telecom"),
    "LT": ("Larsen & Toubro Ltd", "Infrastructure"),
    "ADANIPORTS": ("Adani Ports & SEZ", "Infrastructure"),
    "ADANIENT": ("Adani Enterprises Ltd", "Infrastructure"),
    "SIEMENS": ("Siemens Ltd", "Capital Goods"),
    "ABB": ("ABB India Ltd", "Capital Goods"),
    "BEL": ("Bharat Electronics Ltd", "Capital Goods"),
    "HAL": ("Hindustan Aeronautics Ltd", "Capital Goods"),
    "CUMMINSIND": ("Cummins India Ltd", "Capital Goods"),
    "HAVELLS": ("Havells India Ltd", "Capital Goods"),
    "ULTRACEMCO": ("UltraTech Cement Ltd", "Cement"),
    "GRASIM": ("Grasim Industries Ltd", "Cement"),
    "SHREECEM": ("Shree Cement Ltd", "Cement"),
    "AMBUJACEM": ("Ambuja Cements Ltd", "Cement"),
    "DLF": ("DLF Ltd", "Realty"),
    "GODREJPROP": ("Godrej Properties Ltd", "Realty"),
    "CONCOR": ("Container Corp of India", "Infrastructure"),
    "ASIANPAINT": ("Asian Paints Ltd", "Consumer"),
    "BERGEPAINT": ("Berger Paints India", "Consumer"),
    "PIDILITIND": ("Pidilite Industries Ltd", "Consumer"),
    "TITAN": ("Titan Company Ltd", "Consumer"),
    "DMART": ("Avenue Supermarts Ltd", "Consumer"),
    "TRENT": ("Trent Ltd", "Consumer"),
    "ETERNAL": ("Eternal Ltd (ex-Zomato)", "Consumer"),
    "IRCTC": ("Indian Railway Catering & Tourism", "Consumer"),
    "INDIGO": ("InterGlobe Aviation Ltd", "Consumer"),
    "SRF": ("SRF Ltd", "Chemicals"),
}

TRAINING_UNIVERSE = list(STOCKS.keys())

INDICES = {
    "nifty 50": "NIFTY50",
    "nifty bank": "NIFTYBANK",
    "nifty it": "NIFTYIT",
    "nifty energy": "NIFTYENERGY",
    "nifty fmcg": "NIFTYFMCG",
    "nifty pharma": "NIFTYPHARMA",
    "nifty auto": "NIFTYAUTO",
    "nifty metal": "NIFTYMETAL",
    "nifty 100": "NIFTY100",
    "india vix": "INDIAVIX",
}
INDEX_NAMES = {v: k for k, v in INDICES.items()}

SECTOR_INDEX = {
    "Banking": "NIFTYBANK",
    "Financial Services": "NIFTYBANK",
    "IT": "NIFTYIT",
    "Energy": "NIFTYENERGY",
    "Power": "NIFTYENERGY",
    "FMCG": "NIFTYFMCG",
    "Pharma": "NIFTYPHARMA",
    "Auto": "NIFTYAUTO",
    "Metals": "NIFTYMETAL",
}

SECTOR_ORDER = sorted({s for _, s in STOCKS.values()})


def normalise_symbol(sym: str) -> str:
    s = (sym or "").strip().upper()
    for suffix in (".NS", ".BO"):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
    return ALIASES.get(s, s)


def company_name(sym: str) -> str:
    return STOCKS.get(normalise_symbol(sym), (sym, ""))[0]


def sector_of(sym: str) -> str:
    return STOCKS.get(normalise_symbol(sym), ("", "Other"))[1] or "Other"


def search(query: str, limit: int = 10):
    q = (query or "").strip().lower()
    if not q:
        return []
    out = []
    for sym, (name, sector) in STOCKS.items():
        score = None
        if sym.lower() == q:
            score = 0
        elif sym.lower().startswith(q):
            score = 1
        elif q in name.lower():
            score = 2
        elif q in sym.lower():
            score = 3
        if score is not None:
            out.append((score, sym, name, sector))
    out.sort()
    return [
        {"symbol": s, "name": n, "sector": sec, "exchange": "NSE"}
        for _, s, n, sec in out[:limit]
    ]
