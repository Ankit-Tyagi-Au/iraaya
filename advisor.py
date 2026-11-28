"""Daily advice worked out from the data (no AI, so always accurate):
festivals coming up, what to do today, and the spoken morning briefing."""

import re
from datetime import date, timedelta

import holidays
import pandas as pd

# Country for festivals and public holidays
COUNTRIES = {
    "Not set": None, "India": "IN", "Australia": "AU", "United States": "US", "United Kingdom": "GB",
    "Canada": "CA", "New Zealand": "NZ", "Singapore": "SG", "Malaysia": "MY", "Indonesia": "ID",
    "Philippines": "PH", "Pakistan": "PK", "Bangladesh": "BD", "Sri Lanka": "LK", "Nepal": "NP",
    "United Arab Emirates": "AE", "Saudi Arabia": "SA", "South Africa": "ZA", "Nigeria": "NG",
    "Kenya": "KE", "Germany": "DE", "France": "FR", "Spain": "ES", "Italy": "IT", "Netherlands": "NL",
    "Brazil": "BR", "Mexico": "MX", "China": "CN", "Japan": "JP", "South Korea": "KR", "Vietnam": "VN",
}
CURRENCY_COUNTRY = {"INR": "India", "AUD": "Australia", "USD": "United States", "GBP": "United Kingdom",
                    "CAD": "Canada", "NZD": "New Zealand", "SGD": "Singapore", "MYR": "Malaysia",
                    "IDR": "Indonesia", "PHP": "Philippines", "PKR": "Pakistan", "BDT": "Bangladesh",
                    "LKR": "Sri Lanka", "NPR": "Nepal", "AED": "United Arab Emirates", "SAR": "Saudi Arabia",
                    "ZAR": "South Africa", "NGN": "Nigeria", "KES": "Kenya", "BRL": "Brazil", "MXN": "Mexico",
                    "CNY": "China", "JPY": "Japan", "KRW": "South Korea", "VND": "Vietnam"}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def country_for_currency(currency_label: str) -> str:
    m = re.search(r"\(([A-Z]{3})\)", currency_label or "")
    return CURRENCY_COUNTRY.get(m.group(1), "Not set") if m else "Not set"


def _base_name(name: str) -> str:
    """'Diwali (Deepavali)' -> 'diwali'; first holiday of a shared day."""
    return re.split(r"[;(]", name)[0].strip().lower()


def upcoming_festivals(country: str, today: date, df: pd.DataFrame = None, days: int = 30) -> list:
    """Holidays in the next `days` days, each with what happened to sales in
    the week before the same holiday in earlier years (if the file covers it).
    [{"name", "date", "days_left", "uplift": % or None, "top_product": str or None}]"""
    code = COUNTRIES.get(country)
    if not code:
        return []
    try:
        cal = holidays.country_holidays(code, years=range(today.year - 3, today.year + 2))
    except Exception:
        return []
    out, seen = [], set()
    daily = df.groupby(df.Date.dt.normalize()).Total_Revenue.sum() if df is not None and not df.empty else None
    for d, name in sorted(cal.items()):
        if not (today <= d <= today + timedelta(days=days)):
            continue
        base = _base_name(name)
        if base in seen:
            continue
        seen.add(base)
        item = {"name": re.split(r";", name)[0].strip(), "date": d, "days_left": (d - today).days,
                "uplift": None, "top_product": None}
        if daily is not None:
            past = [pd.Timestamp(pd_) for pd_, n in cal.items() if _base_name(n) == base and pd_ < today]
            for p in sorted(past, reverse=True):
                week = daily[(daily.index >= p - pd.Timedelta(days=7)) & (daily.index < p)]
                normal = daily[(daily.index >= p - pd.Timedelta(days=42)) & (daily.index < p - pd.Timedelta(days=7))]
                if len(week) >= 3 and len(normal) >= 7:
                    item["uplift"] = (week.mean() / normal.mean() - 1) * 100
                    rows = df[(df.Date >= p - pd.Timedelta(days=7)) & (df.Date < p)]
                    if "Product" in rows and rows.Product.nunique() > 1:
                        item["top_product"] = rows.groupby("Product").Total_Revenue.sum().idxmax()
                    item["last_year"] = p.year
                    break
        out.append(item)
    return out[:3]


def today_actions(df: pd.DataFrame, today: date, fmt_money, facts: list, festivals: list,
                  target: dict = None, expenses_month: float = 0.0, all_label: str = "All") -> list:
    """2-4 concrete things to do today, most useful first:
    [{"text": what to do, "why": the numbers it is based on}]."""
    actions = []
    for f in festivals[:2]:
        when = "today" if f["days_left"] == 0 else "tomorrow" if f["days_left"] == 1 else f"in {f['days_left']} days"
        if f["uplift"] is not None and f["uplift"] >= 10:
            extra = f" (most of all {f['top_product']})" if f.get("top_product") and f["top_product"] != all_label else ""
            actions.append({"text": f"{f['name']} is {when}. The week before it in {f['last_year']}, your sales were "
                                    f"{f['uplift']:.0f}% higher than usual{extra}, so stock up now.",
                            "why": f"Holiday calendar for your country: {f['name']} on {f['date']:%d %b %Y}. Your daily "
                                   f"sales in the 7 days before {f['name']} {f['last_year']} compared with the 5 weeks "
                                   f"before that."})
        else:
            actions.append({"text": f"{f['name']} is {when} ({f['date']:%a %d %b}). Plan your stock and opening hours.",
                            "why": f"Holiday calendar for your country. Your data doesn't cover {f['name']} in an "
                                   f"earlier year, so iRaaya can't say yet how it changes your sales."})
    if df is not None and not df.empty:
        daily = df.groupby(df.Date.dt.normalize()).Total_Revenue.sum()
        recent = daily[daily.index > daily.index.max() - pd.Timedelta(weeks=12)]
        by_day = recent.groupby(recent.index.dayofweek).mean()
        tomorrow = (today + timedelta(days=1)).weekday()
        if len(by_day) >= 5 and tomorrow in by_day.index and by_day.idxmax() == tomorrow:
            rows = df[(df.Date > daily.index.max() - pd.Timedelta(weeks=12)) & (df.Date.dt.dayofweek == tomorrow)]
            top = rows.groupby("Product").Total_Revenue.sum().idxmax() if rows.Product.nunique() > 1 else None
            actions.append({"text": f"Tomorrow is {WEEKDAYS[tomorrow]}, your busiest day"
                                    + (f". Make sure {top} is well stocked." if top and top != all_label else ". Get ready today."),
                            "why": f"Average sales per day over your last 12 weeks: {WEEKDAYS[tomorrow]} "
                                   f"{fmt_money(by_day.max())}, the highest of the week"
                                   + (f"; {top} sells the most on {WEEKDAYS[tomorrow]}s." if top and top != all_label else ".")})
    for f in facts:
        if f["kind"] == "down" and "sales are down" in f["text"]:
            name = f["text"].split(" sales are")[0]
            actions.append({"text": f"{name} is selling less than last week. Try a small offer or move it to the front.",
                            "why": f"{f['text']}, compared with the 7 days before (from your sales records)."})
            break
    if target and target.get("current") and target.get("per_day"):
        actions.append({"text": f"To reach your monthly target, aim for about {fmt_money(target['per_day'])} of sales today.",
                        "why": f"Target {fmt_money(target['target'])}; sold so far this month {fmt_money(target['sold'])}; "
                               f"{target['days_left']} days left."})
    month_sales = 0.0
    if df is not None and not df.empty:
        this_month = df[df.Date.dt.to_period("M") == pd.Timestamp(today).to_period("M")]
        month_sales = float(this_month.Total_Revenue.sum())
    if expenses_month and month_sales and expenses_month > 0.8 * month_sales:
        actions.append({"text": f"This month's costs ({fmt_money(expenses_month)}) are close to your sales "
                                f"({fmt_money(month_sales)}). Check your biggest expenses.",
                        "why": "Expenses you recorded this month compared with this month's sales."})
    return actions[:4]


def briefing_text(company: str, snap: dict, fmt_money, facts: list, actions: list) -> str:
    """The short spoken morning briefing (English; translated by the app if needed)."""
    parts = [f"Good morning{', ' + company if company else ''}. Here is your iRaaya briefing."]
    if snap:
        day = "Today" if snap["is_today"] else f"On {snap['day']:%A %d %B}"
        line = f"{day} you sold {fmt_money(snap['total'])}"
        if snap.get("pct") is not None:
            line += f", {abs(snap['pct']):.0f}% {'more' if snap['pct'] >= 0 else 'less'} than a usual {snap['day']:%A}"
        parts.append(line + ".")
    parts += [f["text"].rstrip(".") + "." for f in facts[:2]]
    if actions:
        parts.append("Today: " + " ".join(a["text"] if isinstance(a, dict) else a for a in actions[:2]))
    parts.append("Have a good day.")
    return " ".join(parts)
