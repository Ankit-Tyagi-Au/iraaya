"""Record page, expenses/profit, festivals, briefing, family profiles, photo reading."""
import datetime as dt
import pathlib
import sys

from streamlit.testing.v1 import AppTest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
APP = str(ROOT / "app.py")
results = []
def ok(c, m): results.append(bool(c)); print(("PASS  " if c else "FAIL  ") + m)
def errs(a): return [e.value[:300] for e in a.exception]
L = {"Home": ":material/home: Home", "Biz": ":material/bar_chart: My business", "Rec": ":material/edit_note: Record",
     "Ask": ":material/mic: Ask iRaaya", "Tips": ":material/lightbulb: Tips & reports", "Set": ":material/settings: Settings"}
TAB = {"t": L["Home"]}
def go(a, t): TAB["t"] = L[t]; a.session_state["main_tab"] = L[t]; a.run()
def act(a, element=None): a.session_state["main_tab"] = TAB["t"]; a.run()
def click(a, label): [b for b in a.button if b.label == label][0].click(); act(a)

# Pure logic
from advisor import upcoming_festivals, country_for_currency
from records import clean_sales, combine, profit_context
ok(country_for_currency("₹ Indian Rupee (INR)") == "India", "country from currency")
f = upcoming_festivals("India", dt.date(2026, 10, 25), None)
ok(any("Diwali" in x["name"] and x["days_left"] == 14 for x in f), f"Diwali in 14 days from 25 Oct 2026: {[x['name'] for x in f]}")
rows = clean_sales([{"product": "floor cleaner", "amount": "1,200", "quantity": 4}, {"product": "x", "amount": 0}],
                   dt.date(2026, 11, 27), "typed")
ok(len(rows) == 1 and rows[0]["product"] == "Floor Cleaner" and rows[0]["amount"] == 1200, "rows cleaned (no-amount row dropped)")
ok(len(combine(None, rows)) == 1, "recorded sales work without a file")

a = AppTest.from_file(APP, default_timeout=240).run()
go(a, "Rec")
ok(not a.exception, f"Record page opens with no file {errs(a)}")
a.text_input(key="rec_text_0").input("kal 3 floor cleaner 450 UPI aur 2 dishwash 90 each cash"); act(a)
click(a, "Fill it in")
p = a.session_state["pending"]
ok(p and sorted(r["amount"] for r in p["rows"]) == [180, 450], f"Hindi-English sentence understood: {p and [(r['product'], r['amount'], r['date']) for r in p['rows']]}")
click(a, "Save")
ok(len(a.session_state["entries"]) == 2 and a.session_state["pending"] is None, "sales saved after checking")
go(a, "Home")
md = " ".join(m.value for m in a.markdown)
ok(not a.exception and "What to do today" in md, f"Home works from recorded sales only {errs(a)}")
a.session_state["rec_kind"] = "Expenses"; go(a, "Rec")
a.text_input(key="rec_text_1").input("paid rent 300"); act(a)
click(a, "Fill it in"); click(a, "Save")
ok(len(a.session_state["expenses"]) == 1 and a.session_state["expenses"][0]["category"] == "Rent", "expense recorded")
a.session_state["biz_period"] = "All time"; go(a, "Biz")
profit = next((m for m in a.metric if m.label == "📈 Profit"), None)
ok(profit and profit.value == "330", f"profit = 630 sales - 300 rent: {profit and profit.value}")
ok("profit" in profit_context(combine(None, a.session_state["entries"]), a.session_state["expenses"]).lower(), "AI is told about expenses and profit")

# Sample file + recorded sale together; country; family; briefing
[b for b in a.sidebar.button if "Start fresh" in b.label][0].click().run(); a.run()
[b for b in a.button if b.label == "Try with sample data"][0].click().run()
n_file = len(a.session_state["df"])
a.session_state["entries"] = rows; go(a, "Biz")
ok(not a.exception, f"file + recorded sales together {errs(a)}")
go(a, "Set")
a.selectbox(key="country_pick").select("India"); act(a)
ok(a.session_state["country"] == "India", "country chosen in Settings")
a.text_input(key=None) if False else None
form_inputs = [t for t in a.text_input if t.label == "Name"]
form_inputs[0].input("Papa"); [s for s in a.selectbox if s.label == "Language"][0].select("Hindi")
[b for b in a.button if b.label == "Add person"][0].click(); act(a)
ok(a.session_state["profiles"] and a.session_state["profiles"][0]["lang"] == "Hindi", "family member added")
go(a, "Home")
a.selectbox(key="who").select("Papa"); act(a)
ok(a.session_state["lang"] == "Hindi", "Who's using? switches language")
click(a, "Play today's briefing")
b = a.session_state["_briefing"]
ok(not a.exception and b and b["text"] and b["audio"], f"spoken briefing made {errs(a)}")
print("      briefing:", b["text"][:200] if b else None)
go(a, "Tips")
a.text_area(key="staff_msg").input("Good morning team, keep the shelves full."); act(a)
click(a, "Make voice message")
ok(a.session_state.get("_staff_audio"), "staff voice message")

# Photo reading (needs the AI key)
import os
from dotenv import load_dotenv
load_dotenv(ROOT / ".env", override=True)
from PIL import Image, ImageDraw, ImageFont
import io
img = Image.new("RGB", (700, 240), "white"); d = ImageDraw.Draw(img)
try:
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf", 34)
except OSError:
    font = ImageFont.load_default()
for i, line in enumerate(["12/11  Floor Cleaner  x3   450  UPI", "13/11  Hand Wash  x5   600  cash"]):
    d.text((20, 40 + i * 90), line, fill="black", font=font)
buf = io.BytesIO(); img.save(buf, "PNG")
from insights import read_sales_photo
found = read_sales_photo(buf.getvalue(), "image/png", ["Floor Cleaner", "Hand Wash"], "2026-11-27", os.getenv("GROQ_API_KEY"))
ok(sorted(float(r["amount"]) for r in found["rows"]) == [450, 600], f"notebook photo read: {[(r['product'], r['amount']) for r in found['rows']]}")
print(f"\n{sum(results)}/{len(results)} passed")
