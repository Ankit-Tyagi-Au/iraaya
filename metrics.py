"""Filters and the numbers behind the dashboard cards."""

import pandas as pd

FILTER_COLUMNS = {
    "Product": "Products",
    "Region": "Regions",
    "Customer_Type": "Customer types",
    "Payment_Method": "Payment methods",
}


def apply_filters(df: pd.DataFrame, start=None, end=None, choices: dict = None) -> pd.DataFrame:
    """Rows between start and end (inclusive dates) that match the chosen
    values for each column. An empty choice means 'all'."""
    mask = pd.Series(True, index=df.index)
    if start is not None:
        mask &= df.Date >= pd.Timestamp(start)
    if end is not None:
        mask &= df.Date < pd.Timestamp(end) + pd.Timedelta(days=1)
    for col, values in (choices or {}).items():
        if values and col in df.columns:
            mask &= df[col].astype(str).isin([str(v) for v in values])
    return df[mask]


def previous_range(start, end):
    """The period just before start. Whole calendar months (e.g. Jan-Mar)
    compare with the same number of whole months before (Oct-Dec);
    otherwise with the same number of days."""
    start, end = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
    if start.day == 1 and (end + pd.Timedelta(days=1)).day == 1:
        months = (end.year - start.year) * 12 + end.month - start.month + 1
        prev_start = start - pd.DateOffset(months=months)
        return prev_start, start - pd.Timedelta(days=1)
    length = end - start + pd.Timedelta(days=1)
    prev_end = start - pd.Timedelta(days=1)
    return prev_end - length + pd.Timedelta(days=1), prev_end


def previous_period(df: pd.DataFrame, start, end, choices: dict = None) -> pd.DataFrame:
    """The same filters over the period just before start."""
    prev_start, prev_end = previous_range(start, end)
    return apply_filters(df, prev_start, prev_end, choices)


def _change(now, before):
    if before in (None, 0) or pd.isna(before):
        return None
    return (now - before) / abs(before) * 100


def _monthly(df: pd.DataFrame) -> pd.Series:
    return df.groupby(df.Date.dt.to_period("M")).Total_Revenue.sum()


def month_over_month(df: pd.DataFrame):
    """Growth of the latest complete month vs the month before it.
    A latest month with clearly fewer sales days than usual is treated as
    still in progress and skipped. Returns dict or None."""
    if df.empty:
        return None
    monthly = _monthly(df)
    days = df.groupby(df.Date.dt.to_period("M")).Date.nunique()
    if len(monthly) < 2:
        return None
    partial = False
    if len(days) >= 3 and days.iloc[-1] < 0.75 * days.iloc[:-1].median():
        monthly = monthly.iloc[:-1]
        partial = True
        if len(monthly) < 2:
            return None
    last, prev = monthly.index[-1], monthly.index[-2]
    return {
        "pct": _change(monthly.iloc[-1], monthly.iloc[-2]),
        "label": f"{last.strftime('%b %Y')} vs {prev.strftime('%b %Y')}",
        "skipped_partial_month": partial,
    }


def card_numbers(current: pd.DataFrame, previous: pd.DataFrame) -> dict:
    """Everything the 6 dashboard cards show."""
    months_now = _monthly(current)
    months_before = _monthly(previous) if not previous.empty else pd.Series(dtype=float)
    total, total_prev = current.Total_Revenue.sum(), previous.Total_Revenue.sum()
    avg, avg_prev = (months_now.mean() if len(months_now) else 0), (
        months_before.mean() if len(months_before) else None)
    by_product = current.groupby("Product").Total_Revenue.sum()
    best_month = months_now.idxmax() if len(months_now) else None
    return {
        "total": total,
        "total_change": _change(total, total_prev) if not previous.empty else None,
        "transactions": len(current),
        "transactions_change": _change(len(current), len(previous)) if not previous.empty else None,
        "avg_monthly": avg,
        "avg_monthly_change": _change(avg, avg_prev) if avg_prev else None,
        "best_month": best_month,
        "best_month_revenue": months_now.max() if len(months_now) else 0,
        "best_product": by_product.idxmax() if len(by_product) else None,
        "best_product_share": (by_product.max() / total * 100) if total else 0,
        "mom": month_over_month(current),
        "months": len(months_now),
    }


def growth_by(current: pd.DataFrame, previous: pd.DataFrame, column: str) -> dict:
    """{value: % change vs the previous period} for each value of a column."""
    if previous.empty or column not in current.columns:
        return {}
    now = current.groupby(column).Total_Revenue.sum()
    before = previous.groupby(column).Total_Revenue.sum()
    return {k: _change(v, before.get(k)) for k, v in now.items()}


# ---------- Home screen: snapshot, 3 things to know, monthly target ----------

def _daily(df: pd.DataFrame) -> pd.Series:
    return df.groupby(df.Date.dt.normalize()).Total_Revenue.sum().sort_index()


def day_snapshot(df: pd.DataFrame, today) -> dict:
    """Sales on `today` (or, if there are none, on the latest day in the
    file) compared with a usual day of the same weekday: the median of
    that weekday over the 8 weeks before. pct is None without history."""
    daily = _daily(df)
    if daily.empty:
        return None
    today = pd.Timestamp(today).normalize()
    is_today = today in daily.index
    day = today if is_today else daily.index.max()
    earlier = daily[(daily.index < day) & (daily.index >= day - pd.Timedelta(weeks=8))]
    same_weekday = earlier[earlier.index.dayofweek == day.dayofweek]
    usual = float(same_weekday.median()) if len(same_weekday) >= 2 else None
    total = float(daily[day])
    return {"day": day, "is_today": is_today, "total": total, "usual": usual,
            "pct": _change(total, usual) if usual else None}


def _window_change(df: pd.DataFrame, col: str, end: pd.Timestamp, days: int = 7):
    """Per value of col: (change %, revenue now) for the last `days` days
    ending at `end` vs the `days` before."""
    now = df[(df.Date > end - pd.Timedelta(days=days)) & (df.Date <= end + pd.Timedelta(days=1))]
    before = df[(df.Date > end - pd.Timedelta(days=2 * days)) & (df.Date <= end - pd.Timedelta(days=days))]
    a, b = now.groupby(col).Total_Revenue.sum(), before.groupby(col).Total_Revenue.sum()
    out = {}
    for key in a.index.union(b.index):
        n, p = float(a.get(key, 0)), float(b.get(key, 0))
        if p > 0:
            out[key] = (_change(n, p), n)
    return out


def home_insights(df: pd.DataFrame, fmt_money=lambda v: f"{v:,.0f}", all_label: str = "All") -> list:
    """Up to 3 plain-language facts worked out from the data (no AI, so
    always accurate): the product that moved most this week, the place
    that moved most, and the best day of the week.
    Returns [{"kind": "up"|"down"|"tip", "text": str}]."""
    daily = _daily(df)
    if len(daily) < 14:
        return []
    end = daily.index.max()
    facts = []
    for col, word in (("Product", ""), ("Region", "in ")):
        if col not in df.columns or df[col].nunique() < 2 or set(df[col].unique()) == {all_label}:
            continue
        changes = _window_change(df, col, end)
        # Ignore tiny sellers: a jump from 1 sale to 3 isn't news
        total_now = sum(n for _, n in changes.values()) or 1
        big = {k: v for k, v in changes.items() if v[1] / total_now >= 0.05 and v[0] is not None}
        if not big:
            continue
        key, (pct, _) = max(big.items(), key=lambda kv: abs(kv[1][0]))
        if abs(pct) < 5:
            continue
        up = pct > 0
        subject = f"{key} sales are" if col == "Product" else f"Sales {word}{key} are"
        facts.append({"kind": "up" if up else "down",
                      "text": f"{subject} {'up' if up else 'down'} {abs(pct):.0f}% in the last 7 days"})
    recent = daily[daily.index > end - pd.Timedelta(weeks=12)]
    by_weekday = recent.groupby(recent.index.dayofweek).mean()
    if len(by_weekday) >= 5:
        best = int(by_weekday.idxmax())
        names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        facts.append({"kind": "tip",
                      "text": f"{names[best]} is your best day (about {fmt_money(by_weekday.max())} "
                              f"on average), so get ready on {names[(best - 1) % 7]}"})
    return facts[:3]


def target_progress(df: pd.DataFrame, target: float, today) -> dict:
    """Progress towards a monthly sales target. Uses the current month when
    the file has sales in it, otherwise the latest month in the file
    (which is then finished, so nothing is 'still needed')."""
    if not target or df.empty:
        return None
    today = pd.Timestamp(today).normalize()
    latest = df.Date.max()
    month = today.to_period("M") if (df.Date.dt.to_period("M") == today.to_period("M")).any() \
        else latest.to_period("M")
    sold = float(df[df.Date.dt.to_period("M") == month].Total_Revenue.sum())
    current = month == today.to_period("M")
    days_left = (month.days_in_month - today.day) if current else 0
    remaining = max(target - sold, 0)
    return {"month": month, "sold": sold, "target": float(target), "pct": sold / target * 100,
            "current": current, "days_left": days_left,
            "per_day": remaining / days_left if current and days_left > 0 and remaining else None}


# ---------- My business: periods, cards and breakdown tables ----------

BUSINESS_PERIODS = ["Last 7 days", "Last 30 days", "Last 90 days", "Last 12 months", "All time", "Choose dates"]


def period_range(df: pd.DataFrame, period: str, chosen=None, latest=None):
    """(start, end) for a period, counted back from the latest day in the
    file (or `latest`, e.g. a later expense), so a file from last year still
    shows its own latest month."""
    first, last = df.Date.min().normalize(), df.Date.max().normalize()
    if latest is not None and pd.Timestamp(latest) > last:
        last = pd.Timestamp(latest).normalize()
    days = {"Last 7 days": 7, "Last 30 days": 30, "Last 90 days": 90, "Last 12 months": 365}
    if period in days:
        return max(first, last - pd.Timedelta(days=days[period] - 1)), last
    if period == "Choose dates" and chosen:
        return pd.Timestamp(chosen[0]), pd.Timestamp(chosen[1])
    return first, last


def fair_previous(df: pd.DataFrame, start, end, choices: dict = None) -> pd.DataFrame:
    """The same length of time just before start, but only if the file
    covers all of it; otherwise empty (a half-covered period would make
    every change look huge)."""
    prev_start, prev_end = previous_range(start, end)
    if prev_start < df.Date.min().normalize():
        return df.iloc[0:0]
    return apply_filters(df, prev_start, prev_end, choices)


def more_cards(current: pd.DataFrame, previous: pd.DataFrame) -> dict:
    """Average sale, units, best place, best day, top payment and customer type."""
    has_prev = not previous.empty
    avg = current.Total_Revenue.mean() if len(current) else 0
    avg_prev = previous.Total_Revenue.mean() if has_prev else None
    out = {"avg_sale": avg, "avg_sale_change": _change(avg, avg_prev) if has_prev else None,
           "units": None, "units_change": None}
    if "Units_Sold" in current.columns and current.Units_Sold.notna().any():
        units = float(current.Units_Sold.sum())
        out["units"] = units
        out["units_change"] = _change(units, float(previous.Units_Sold.sum())) if has_prev else None
    total = current.Total_Revenue.sum() or 1
    for col, key in (("Region", "place"), ("Customer_Type", "customer"), ("Payment_Method", "payment")):
        if col in current.columns and current[col].nunique() > 1:
            s = current.groupby(col).Total_Revenue.sum()
            out[key] = (s.idxmax(), s.max() / total * 100)
    daily = current.groupby(current.Date.dt.normalize()).Total_Revenue.sum()
    if len(daily):
        out["best_day"] = (daily.idxmax(), daily.max())
    return out


def breakdown(current: pd.DataFrame, previous: pd.DataFrame, column: str) -> pd.DataFrame:
    """One row per product (or place): sales, units, share and change."""
    now = current.groupby(column).Total_Revenue.sum().sort_values(ascending=False)
    total = now.sum() or 1
    table = pd.DataFrame({column: now.index, "Sales": now.values.round(0), "Share": now.values / total * 100})
    if "Units_Sold" in current.columns and current.Units_Sold.notna().any():
        units = current.groupby(column).Units_Sold.sum()
        table["Units"] = table[column].map(units)
    table["Transactions"] = table[column].map(current.groupby(column).size())
    if not previous.empty:
        before = previous.groupby(column).Total_Revenue.sum()
        table["Change"] = [_change(v, before.get(k)) for k, v in zip(table[column], table.Sales)]
    return table.reset_index(drop=True)


def by_weekday(df: pd.DataFrame) -> pd.Series:
    """Average sales on each day of the week (only days that had sales)."""
    daily = df.groupby(df.Date.dt.normalize()).Total_Revenue.sum()
    avg = daily.groupby(daily.index.dayofweek).mean()
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    return pd.Series({names[i]: avg[i] for i in avg.index})


# ---------- "Why?" — which period a question means, and what made the difference ----------
import re as _re

_WINDOWS = [   # (pattern, kind, offset) — checked in this order
    (r"\b(yesterday|kal)\b|कल", "day", 1),
    (r"\b(today|aaj|aj)\b|आज", "day", 0),
    (r"\b(last|previous|pichle|pichhle)\s+(week|hafte|hafta)\b|पिछले\s*(हफ्ते|हफ़्ते|सप्ताह)", "week", 1),
    (r"\b(this|is)\s+(week|hafte|hafta)\b|इस\s*(हफ्ते|हफ़्ते|सप्ताह)", "week", 0),
    (r"\b(last|previous|pichle|pichhle)\s+(month|mahine|mahina)\b|पिछले\s*महीने", "month", 1),
    (r"\b(this|is)\s+(month|mahine|mahina)\b|इस\s*महीने", "month", 0),
]
_WHY = r"\b(why|kyun|kyon|kyu|reason|wajah|low|high|drop|down|kam|zyada|jyada)\b|क्यों|कम|ज़्यादा|ज्यादा"


def time_window(question: str, today, df: pd.DataFrame):
    """The period a question is about ("aaj", "last week", "is mahine"...),
    moved to the latest sales in the file when that period has none.
    A plain "why are sales low?" means the latest day. None if no period."""
    q = question.lower()
    daily = df.groupby(df.Date.dt.normalize()).Total_Revenue.sum()
    today = pd.Timestamp(today).normalize()
    latest = daily.index.max()
    hit = next(((kind, off) for pat, kind, off in _WINDOWS if _re.search(pat, q)), None)
    if hit is None:
        if not _re.search(_WHY, q):
            return None
        hit = ("day", 0)
    kind, off = hit
    note = ""
    if kind == "day":
        day = today - pd.Timedelta(days=off)
        if day not in daily.index:
            note = (f"There are no sales recorded for {day:%a %d %b %Y}, so this uses the latest day "
                    f"in the data, {latest:%a %d %b %Y}.")
            day = latest
        return {"kind": "day", "start": day, "end": day, "label": f"{day:%A %d %B %Y}", "note": note}
    if kind == "week":
        start = today - pd.Timedelta(days=today.dayofweek + 7 * off)
        end = min(start + pd.Timedelta(days=6), today)
    else:
        first = (today.replace(day=1) - pd.DateOffset(months=off)).normalize()
        start, end = first, min(first + pd.offsets.MonthEnd(0), today)
    if not ((daily.index >= start) & (daily.index <= end)).any():
        note = (f"There are no sales recorded for {start:%d %b} – {end:%d %b %Y}, so this uses the "
                f"latest {('week' if kind == 'week' else 'month')} in the data instead.")
        end = latest
        start = (latest - pd.Timedelta(days=latest.dayofweek)) if kind == "week" else latest.replace(day=1)
    return {"kind": kind, "start": start, "end": end,
            "label": f"{start:%d %b} – {end:%d %b %Y}", "note": note}


def _drivers(now: pd.DataFrame, base: pd.DataFrame, col: str, n_base: float, fmt) -> list:
    """Biggest differences per product/place: now vs the usual (base / n_base)."""
    if col not in now.columns or now[col].nunique() < 2 and base[col].nunique() < 2:
        return []
    a = now.groupby(col).Total_Revenue.sum()
    b = base.groupby(col).Total_Revenue.sum() / max(n_base, 1)
    diff = (a.reindex(a.index.union(b.index), fill_value=0) - b.reindex(a.index.union(b.index), fill_value=0))
    out = []
    for key in diff.abs().sort_values(ascending=False).index[:4]:
        d = float(diff[key])
        if abs(d) < 0.5:
            continue
        out.append(f"{key}: {fmt(float(a.get(key, 0)))} vs usual {fmt(float(b.get(key, 0)))} "
                   f"({'+' if d >= 0 else '−'}{fmt(abs(d))})")
    return out


def why_analysis(df: pd.DataFrame, window: dict, fmt=lambda v: f"{v:,.0f}", all_label: str = "All") -> str:
    """Plain facts about one period compared with what is usual, and what
    made the difference — for the AI to answer "why?" from, and to show the
    owner under the answer."""
    start, end = window["start"], window["end"] + pd.Timedelta(days=1)
    now = df[(df.Date >= start) & (df.Date < end)]
    lines = [f"PERIOD ASKED ABOUT: {window['label']}"]
    if window.get("note"):
        lines.append("NOTE: " + window["note"])
    if window["kind"] == "day":
        day = window["start"]
        hist = df[(df.Date < day) & (df.Date >= day - pd.Timedelta(weeks=8)) & (df.Date.dt.dayofweek == day.dayofweek)]
        n = hist.Date.dt.normalize().nunique()
        compare = f"a usual {day:%A} (average of the {n} {day:%A}s with sales in the 8 weeks before)"
    else:
        length = end - start
        hist = df[(df.Date >= start - length) & (df.Date < start)]
        n = 1
        compare = f"the same length of time just before ({(start - length):%d %b} – {(start - pd.Timedelta(days=1)):%d %b %Y})"
    total = float(now.Total_Revenue.sum())
    lines.append(f"Sales: {fmt(total)} from {len(now)} sales")
    if hist.empty or n == 0:
        lines.append(f"COMPARED WITH: nothing — there is not enough earlier data to say what is usual.")
        return "\n".join(lines)
    usual = float(hist.Total_Revenue.sum()) / n
    count_usual = len(hist) / n
    pct = (total - usual) / usual * 100 if usual else 0
    lines.append(f"COMPARED WITH {compare}: usual sales {fmt(usual)} from about {count_usual:.0f} sales "
                 f"→ {'higher' if pct >= 0 else 'lower'} by {abs(pct):.0f}%")
    if len(now) and count_usual:
        avg_now, avg_usual = total / len(now), usual / count_usual
        lines.append(f"Number of sales: {len(now)} vs usual {count_usual:.0f}; average sale "
                     f"{fmt(avg_now)} vs usual {fmt(avg_usual)}")
    for col, word in (("Product", "products"), ("Region", "places")):
        if col in df.columns and set(df[col].unique()) != {all_label}:
            d = _drivers(now, hist, col, n, fmt)
            if d:
                lines.append(f"BIGGEST DIFFERENCES BY {word.upper()}: " + "; ".join(d))
    missing = [w for c, w in (("Units_Sold", "units sold"), ("Region", "places")) if c not in df.columns]
    lines.append("NOT IN THE DATA (so iRaaya cannot see it): stock levels, weather, price changes, staff, "
                 "local events" + (", " + ", ".join(missing) if missing else ""))
    return "\n".join(lines)
