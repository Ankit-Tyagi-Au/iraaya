"""Sales and expenses recorded inside iRaaya (by voice, typing or a photo).

Entries are plain dicts so they can be saved on the device as JSON:
  sale:    {"id", "date": "YYYY-MM-DD", "product", "quantity", "amount",
            "payment", "place", "customer", "source"}
  expense: {"id", "date", "category", "amount", "note"}
"""

import uuid
from datetime import date

import pandas as pd

from importer import ALL

EXPENSE_CATEGORIES = ["Stock / purchases", "Rent", "Salaries", "Electricity & bills", "Transport",
                      "Marketing", "Repairs", "Loan / interest", "Other"]
SALE_COLUMNS = ["date", "product", "quantity", "amount", "payment", "place", "customer"]


def _num(value):
    try:
        v = float(str(value).replace(",", "").strip())
        return v if v == v else None          # NaN -> None
    except (TypeError, ValueError):
        return None


def _date(value, default: date) -> str:
    try:
        d = pd.Timestamp(value)
        return (default if pd.isna(d) else d.date()).isoformat()
    except (TypeError, ValueError):
        return default.isoformat()


def _tidy(name) -> str:
    """'floor cleaner' -> 'Floor Cleaner' (names already written with capitals are kept)."""
    text = " ".join(str(name or "").split())[:80]
    return text.title() if text == text.lower() else text


PAYMENTS = {"upi": "UPI", "gpay": "UPI", "google pay": "UPI", "phonepe": "UPI", "paytm": "UPI",
            "cash": "Cash", "nakad": "Cash", "card": "Card", "debit card": "Card", "credit card": "Card",
            "credit": "Credit", "udhaar": "Credit", "udhar": "Credit", "bank": "Bank transfer",
            "bank transfer": "Bank transfer", "transfer": "Bank transfer", "cheque": "Cheque", "check": "Cheque"}


def _payment(value) -> str:
    """'upi' / 'GPay' / 'udhaar' -> one of the payment names the Record page offers."""
    text = " ".join(str(value or "").lower().split())
    if not text or text == "none":
        return ""
    return PAYMENTS.get(text, "Not given")


def clean_sales(rows: list, default_date: date, source: str) -> list:
    """Keep rows that have an amount; tidy text, numbers and dates."""
    out = []
    for r in rows or []:
        amount = _num(r.get("amount"))
        if not amount or amount <= 0:
            continue
        qty = _num(r.get("quantity"))
        out.append({
            "id": r.get("id") or uuid.uuid4().hex,
            "date": _date(r.get("date"), default_date),
            "product": _tidy(r.get("product")) or ALL,
            "quantity": qty if qty and qty > 0 else None,
            "amount": round(amount, 2),
            "payment": _payment(r.get("payment")),
            "place": str(r.get("place") or "").strip()[:60],
            "customer": str(r.get("customer") or "").strip()[:60],
            "source": source,
        })
    return out


def clean_expenses(rows: list, default_date: date) -> list:
    out = []
    for r in rows or []:
        amount = _num(r.get("amount"))
        if not amount or amount <= 0:
            continue
        cat = str(r.get("category") or "Other").strip()
        out.append({
            "id": r.get("id") or uuid.uuid4().hex,
            "date": _date(r.get("date"), default_date),
            "category": cat if cat in EXPENSE_CATEGORIES else "Other",
            "amount": round(amount, 2),
            "note": str(r.get("note") or "").strip()[:120],
        })
    return out


def sales_frame(entries: list) -> pd.DataFrame:
    """Recorded sales in the same shape as an uploaded sales file."""
    if not entries:
        return None
    df = pd.DataFrame(entries)
    out = pd.DataFrame({
        "Date": pd.to_datetime(df["date"]),
        "Product": df["product"].fillna(ALL).replace("", ALL),
        "Region": df["place"].fillna("").replace("", ALL),
        "Total_Revenue": df["amount"].astype(float),
    })
    if df["quantity"].notna().any():
        out["Units_Sold"] = df["quantity"].astype(float)
    if (df["payment"].fillna("") != "").any():
        out["Payment_Method"] = df["payment"].replace("", "Not given")
    return out


def combine(file_df: pd.DataFrame, entries: list) -> pd.DataFrame:
    """The uploaded file plus everything recorded in the app."""
    recorded = sales_frame(entries)
    if recorded is None:
        return file_df
    if file_df is None:
        return recorded.sort_values("Date").reset_index(drop=True)
    for col in ("Product", "Region"):
        if (file_df[col] != ALL).any():
            # The file has real places/products: an unnamed recorded one isn't "All"
            recorded[col] = recorded[col].replace(ALL, "Not given")
    both = pd.concat([file_df, recorded], ignore_index=True, sort=False)
    for col in ("Product", "Region"):
        both[col] = both[col].fillna(ALL)
    return both.sort_values("Date").reset_index(drop=True)


def expenses_frame(expenses: list) -> pd.DataFrame:
    if not expenses:
        return pd.DataFrame(columns=["Date", "Category", "Amount", "Note"])
    df = pd.DataFrame(expenses)
    return pd.DataFrame({"Date": pd.to_datetime(df["date"]), "Category": df["category"],
                         "Amount": df["amount"].astype(float), "Note": df["note"]})


def expenses_between(expenses: list, start, end) -> float:
    e = expenses_frame(expenses)
    if e.empty:
        return 0.0
    mask = (e.Date >= pd.Timestamp(start)) & (e.Date < pd.Timestamp(end) + pd.Timedelta(days=1))
    return float(e[mask].Amount.sum())


def profit_context(sales: pd.DataFrame, expenses: list) -> str:
    """Monthly sales, expenses and profit for the AI (only when expenses exist)."""
    e = expenses_frame(expenses)
    if e.empty:
        return ""
    s = sales.groupby(sales.Date.dt.to_period("M")).Total_Revenue.sum() if sales is not None else pd.Series(dtype=float)
    x = e.groupby(e.Date.dt.to_period("M")).Amount.sum()
    months = sorted(set(s.index) | set(x.index))[-12:]
    lines = ["EXPENSES AND PROFIT (expenses recorded by the owner in iRaaya; profit = sales - expenses):"]
    for m in months:
        sv, xv = float(s.get(m, 0)), float(x.get(m, 0))
        lines.append(f"{m.strftime('%b %Y')}: sales {sv:,.2f}; expenses {xv:,.2f}; profit {sv - xv:,.2f}")
    by_cat = e.groupby("Category").Amount.sum().sort_values(ascending=False)
    lines.append("Expenses by type (all time): " + "; ".join(f"{k} {v:,.2f}" for k, v in by_cat.items()))
    lines.append("When asked if the owner can afford something, use the latest months' profit, "
                 "say clearly it is an estimate, and do not invent savings or bank balances.")
    return "\n".join(lines)
