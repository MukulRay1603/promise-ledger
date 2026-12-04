"""How many affordable homes a deal's records state: one rule for the deal page and the County board.

Before Dec 4 the two used different rules and each was wrong on some real county agreements:
- the deal page took any "94-unit apartment community" as 94 affordable homes (Queens Park Plaza: 57 of 94 are);
- the County board took the largest affordable count in any record, so a fiscal note's "175 affordable housing
  units" (a sentence repeated word for word in another deal's note) beat the adopted resolution's 137.

The rule now, for both:
1. A count is taken only when the words next to it say the homes are affordable or restricted ("57 of the 94
   units", "128 units will be income-restricted", "fifty nine (59) units of new affordable housing"), or when the
   code already read it as "N of M homes" or "P percent of M homes". A building's size alone is never a count.
   Counts of accessible units ("9 units for residents with mobility impairments") are left out.
2. The furthest-along record that states a count wins: an adopted resolution over a staff report or fiscal note.
   Within that stage council records beat a developer's slides (slides also list other projects), and the largest
   count wins (a deal's total beats one income tier of it).
3. When an earlier record states a different count, the answer says so ("differs"), with that record, so a person
   can check both. Nothing is averaged or guessed.
"""
from __future__ import annotations

import re

from app import ledger

STAGES = ledger.STATUSES  # proposed < supported < signed < delivered

# Most specific first: a count of the restricted homes out of a stated total.
RESTRICTED = [
    re.compile(r"(\d[\d,]*)\)?\s+of\s+the\s+(?:[\w-]+\s+){0,3}?\(?(\d[\d,]*)\)?\s+(?:[\w-]+\s+)?units?\b", re.I),
    re.compile(r"affordable housing for\s+(?:[\w-]+\s+){0,3}?\(?(\d[\d,]*)\)?\s+(?:low|moderate|income|households|units|famil)", re.I),
    re.compile(r"restrict\s+(?:rents?|rent levels)\s+for\s+(?:[\w-]+\s+){0,3}?\(?(\d[\d,]*)\)?\s+(?:of|units|homes)", re.I),
    re.compile(r"(\d[\d,]*)\)?\s+(?:units?|homes?|apartments?)\s+(?:will|shall|are|to|would)\s+(?:be\s+)?"
               r"(?:income-restricted|set-aside|set aside|rent-restricted|reserved for (?:families|households))\b", re.I),
]
AFFORDABLE = [
    re.compile(r"(\d[\d,]*)\)?\s+(?:new\s+)?(?:affordable|income-restricted|rent-restricted)\b", re.I),
    # "fifty nine (59) units of new affordable ... housing"
    re.compile(r"(\d[\d,]*)\)?\s+units?\s+of\s+(?:new\s+)?(?:affordable|income-restricted)\b", re.I),
    # "a 245-unit affordable community", "a 317 unit family affordable housing development"
    re.compile(r"(\d[\d,]*)\)?[- ]unit\s+(?:[a-z]+\s+){0,2}?(?:affordable|income-restricted)\b", re.I),
    re.compile(r"(\d[\d,]*)\)?\s+(?:units?|homes?|apartments?)\s+(?:will|shall|are|to|would)\s+(?:be\s+)?"
               r"(?:income-restricted|affordable|set-aside|rent-restricted)\b", re.I),
    re.compile(r"(\d[\d,]*)\)?\s+(?:units?|homes?)\s+(?:at|for households (?:earning|at))\s+(?:or below\s+)?\d{2}\s*(?:%|percent)", re.I),
]
ACCESSIBLE = re.compile(r"mobility|sensory|hearing|visual|vision|disabilit|impair|accessib|wheelchair", re.I)
APPROX = re.compile(r"\b(?:over|more than|at least|approximately|about|nearly|roughly|up to)\s+$", re.I)
_VALUE = re.compile(r"^(\d[\d,]*)\s+affordable\s+(?:homes?|units?)$", re.I)


def tidy(quote: str) -> str:
    """PDF text layers split words and brackets: "( 121)", "income -restricted", "set -aside"."""
    text = re.sub(r"\(\s+", "(", quote)
    text = re.sub(r"\s+\)", ")", text)
    return re.sub(r"(?<=[a-z])\s+-\s*(?=[a-z])|(?<=[a-z])-\s+(?=[a-z])", "-", text, flags=re.I)


def _is_slide(claim: dict) -> bool:
    return "presentation" in (claim.get("document_type") or "").lower()


def counts_in(claim: dict) -> list[dict]:
    """Every affordable-home count one claim states: [{count, of, approx}]."""
    if claim.get("topic") not in ("units", "income_basis"):
        return []
    text = tidy(claim.get("quote") or "")
    found: dict[int, dict] = {}

    def add(n: int, of: int | None = None, approx: bool = False) -> None:
        if 0 < n < 5000 and (of is None or n < of):
            prev = found.get(n)
            found[n] = {"count": n, "of": of or (prev or {}).get("of"), "approx": approx or bool(prev and prev["approx"])}

    for pattern in (*RESTRICTED, *AFFORDABLE):
        for m in pattern.finditer(text):
            if ACCESSIBLE.search(text[m.end():m.end() + 90]):
                continue
            n = int(m.group(1).replace(",", ""))
            of = int(m.group(2).replace(",", "")) if pattern.groups >= 2 and m.group(2) else None
            add(n, of, bool(APPROX.search(text[max(0, m.start() - 20):m.start()])))
    # What the code already read from the quote: "12 of the 120 homes", "10 percent of 120 homes".
    if claim.get("topic") == "units":
        homes, math = claim.get("homes") or {}, claim.get("math") or {}
        if homes.get("count") and homes.get("of"):
            add(homes["count"], homes["of"])
        if math.get("equals"):
            add(math["equals"], math.get("of"))
        m = _VALUE.match(str(claim.get("value") or "").strip())
        if m and homes.get("count") == int(m.group(1).replace(",", "")):
            add(homes["count"], None, bool(homes.get("up_to")))
    return list(found.values())


def affordable_count(claims: list[dict]) -> dict:
    """The deal's affordable-home count, the claim it comes from, and any earlier record that differs.

    Returns {"count", "of", "approx", "claim_id", "stage", "differs": [{"count", "claim_id", "stage"}]};
    "count" is None when no record states one.
    """
    rows = []
    for c in claims:
        for hit in counts_in(c):
            stage = STAGES.index(c["status"]) if c.get("status") in STAGES else 0
            rows.append({**hit, "claim_id": c["id"], "stage": stage, "slide": _is_slide(c), "date": c.get("date") or ""})
    none = {"count": None, "of": None, "approx": False, "claim_id": None, "stage": None, "differs": []}
    if not rows:
        return none
    council = [r for r in rows if not r["slide"]] or rows
    top = max(r["stage"] for r in council)
    pick = max((r for r in council if r["stage"] == top), key=lambda r: (r["count"], r["date"]))
    # An earlier record that states a different deal-wide count. Only each record's largest count is compared, so
    # one income tier ("26 units at 50% AMI" next to "245 units") is not taken as a disagreement.
    by_claim: dict[str, dict] = {}
    for r in council:
        if r["stage"] < top and (r["claim_id"] not in by_claim or r["count"] > by_claim[r["claim_id"]]["count"]):
            by_claim[r["claim_id"]] = r
    # A count the deciding record also states is one of its tiers, not a different deal-wide count. So is a smaller
    # count in a sentence that also states the deciding count ("Of the 245 units, 26 units will be set-aside ...").
    quotes = {c["id"]: tidy(c.get("quote") or "") for c in claims}
    whole = re.compile(rf"(?<![\d,]){pick['count']:,}(?![\d,])|(?<![\d,]){pick['count']}(?![\d,])")
    differs, seen = [], {r["count"] for r in council if r["stage"] == top}
    for r in sorted(by_claim.values(), key=lambda r: (-r["stage"], r["date"])):
        part_of_pick = r["count"] < pick["count"] and whole.search(quotes.get(r["claim_id"], ""))
        if r["count"] not in seen and not r["approx"] and not part_of_pick:
            seen.add(r["count"])
            differs.append({"count": r["count"], "claim_id": r["claim_id"], "stage": STAGES[r["stage"]]})
    total = pick["of"] or max((r["of"] or 0 for r in rows), default=0) or None
    return {"count": pick["count"], "of": total, "approx": pick["approx"], "claim_id": pick["claim_id"],
            "stage": STAGES[pick["stage"]], "differs": differs}
