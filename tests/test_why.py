"""'Why?' answers: the right period, compared with what's usual, with the reasons shown."""
import datetime as dt
import pathlib
import sys

from streamlit.testing.v1 import AppTest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
results = []
def ok(c, m): results.append(bool(c)); print(("PASS  " if c else "FAIL  ") + m)

from analyser import load_data
from metrics import time_window, why_analysis
cafe = load_data(str(ROOT / "test_files" / "3_cafe_berlin_2025.csv")) if (ROOT / "test_files").exists() else load_data(str(ROOT / "sample_data.csv"))
today = dt.date(2026, 11, 29)
w = time_window("Aaj meri sale kam kyun hui?", today, cafe)
ok(w and w["kind"] == "day" and w["note"], f"'aaj' with no sales today -> latest day, with a note: {w and w['label']}")
ok(time_window("why were sales low last week", today, cafe)["kind"] == "week", "'last week' understood")
ok(time_window("पिछले महीने बिक्री कैसी थी", today, cafe)["kind"] == "month", "Hindi 'last month' understood")
ok(time_window("Top product?", today, cafe) is None, "no period in the question -> no why analysis")
text = why_analysis(cafe, w)
ok("COMPARED WITH a usual" in text and "BIGGEST DIFFERENCES BY PRODUCTS" in text and "NOT IN THE DATA" in text,
   "analysis compares with a usual day, names products and says what it can't see")

a = AppTest.from_file(str(ROOT / "app.py"), default_timeout=240).run()
[b for b in a.button if b.label == "Try with sample data"][0].click().run()
a.session_state["main_tab"] = ":material/mic: Ask iRaaya"; a.run()
a.chat_input(key="ask_input").set_value("Why were my sales low last week?")
a.session_state["main_tab"] = ":material/mic: Ask iRaaya"; a.run()
a.session_state["main_tab"] = ":material/mic: Ask iRaaya"; a.run()
h = a.session_state["chat_history"]
ok(not a.exception and len(h) == 2 and "COMPARED WITH" in (h[1].get("basis") or ""), "answer keeps 'how iRaaya worked this out'")
ok(any(e.label == "How iRaaya worked this out" for e in a.expander), "shown under the answer")
print("      answer:", h[1]["content"][:220] if len(h) > 1 else None)
a.session_state["main_tab"] = ":material/home: Home"; a.run()
ok(any(e.label.startswith("Why these?") for e in a.expander), "'Why these?' under What to do today")
print(f"\n{sum(results)}/{len(results)} passed")
