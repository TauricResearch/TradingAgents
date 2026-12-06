"""Market-specific dashboard navigation, analysis modes, and ticker shortcuts."""

DEFAULT_MARKET = "india"

MARKETS = {
    "india": {
        "views": ["ticker", "mf", "etf", "ipo", "portfolio"],
        "default_asset_type": "auto",
        "hint": "Use .NS for NSE or .BO for BSE. Bare stock symbols use NSE.",
        "placeholder": "Ticker or scheme code",
        "options": {
            "auto": "Auto-detect",
            "stock": "Equity Stock",
            "mutual_fund": "Indian Mutual Fund",
            "etf": "Indian ETF",
            "ipo": "Indian IPO",
            "crypto": "Cryptocurrency",
        },
        "presets": {
            "stock": [
                ["RELIANCE.NS", "Reliance (NSE)"],
                ["TCS.NS", "TCS (NSE)"],
                ["500325.BO", "Reliance (BSE)"],
            ],
            "mutual_fund": [
                ["122639", "Parag Parikh Flexi Cap"],
                ["120828", "Quant Small Cap"],
                ["119598", "SBI Bluechip"],
                ["118778", "Nippon India Small Cap"],
            ],
            "etf": [
                ["GOLDBEES.NS", "GOLDBEES"],
                ["NIFTYBEES.NS", "NIFTYBEES"],
                ["BANKBEES.NS", "BANKBEES"],
                ["ITBEES.NS", "ITBEES"],
            ],
            "ipo": [
                ["SWIGGY", "Swiggy"],
                ["NTPCGREEN", "NTPC Green"],
                ["HYUNDAI", "Hyundai India"],
                ["AFCONS", "Afcons Infra"],
                ["TATATECH", "Tata Tech"],
            ],
        },
    },
    "global": {
        "views": ["ticker"],
        "default_asset_type": "stock",
        "hint": "Analyze foreign stocks and ETF price history. Fund details and mixed-currency portfolio totals are unavailable.",
        "placeholder": "Yahoo Finance ticker",
        "options": {
            "stock": "Equities and ETF prices",
            "crypto": "Cryptocurrency",
        },
        "presets": {
            "stock": [
                ["AAPL", "Apple"],
                ["AZN.L", "AstraZeneca (London)"],
                ["0700.HK", "Tencent (Hong Kong)"],
                ["SPY", "SPY (ETF)"],
                ["QQQ", "QQQ (ETF)"],
            ],
        },
    },
}

INDIA_STOCK_SUFFIX = ".NS"
