"""Model routing: which model answers which question.

Two strategies (research/configs.py chooses between them):

- route(question): a router. Decides BEFORE running, from the question alone, and runs one model.
  It may not look at the dataset's metadata (category, answerable): in production nobody labels the questions.
- needs_escalation(result): a cascade. The cheap model answers first; cheap checks in code decide whether the answer
  is good enough, and if not, the same question runs again on the stronger model. A cascade pays twice for every
  question it escalates, so the checks must be cheap and must not escalate too often.

The checks may use what the run recorded (result["citations"], result["fetched"], result["report"]), never the
expected answer: in production there is none.
"""
import re

from research.corpus import corpus
from research.llm import GAP, split_parts
from research.pricing import HAIKU, SONNET


def route(question: str) -> str:
    """Returns the model for this question: HAIKU for questions a small model handles well, SONNET otherwise.
    Start by running the all-Haiku configuration (python bench.py --config haiku) and reading, per category,
    where Haiku fails. Then write rules that send those questions to Sonnet. Look at the questions themselves
    (evals/tasks.jsonl): what do the hard ones have in common?"""
    q = question
    # Rule 1: several parts. Haiku answers a multi-part question as if it had one part ("כל חלקי השאלה" is ignored).
    if len(split_parts(q)) > 1 or q.count(",") >= 1:
        return SONNET
    # Rule 2: a comparison. Two sources, two models or two years in one answer: needs every side covered.
    if re.search(COMPARE, q):
        return SONNET
    # Rule 3: a topic that has a superseded document (price lists 2024/2025, warranty 2023/2025, delivery fees).
    # Haiku misses half the time that a document was replaced, and quotes the old number.
    if re.search(VERSIONED, q):
        return SONNET
    # Everything else (one fact: range, towing capacity, a warning code, service interval...) -> the cheap model.
    return HAIKU


# Words that signal a comparison between two things.
COMPARE = r"בין|לעומת|ההבדל|הבדל|השתנה|שונה|מול|יותר מ|פחות מ"
# Topics whose documents have an older, superseded version in the corpus (prices, warranty, fees).
VERSIONED = r"מחיר|עולה|עלות|לקנות|ש״ח|תוספת|דמי|אחריות|מחירון"


def needs_escalation(result: dict) -> tuple[bool, str]:
    """After the cheap model answered: should the question run again on the stronger model?
    Returns (True/False, the reason). Used by the "cascade" configuration (step 3b)."""
    question, report = result.get("question", ""), result.get("report", "")
    cited = [c["doc_id"] for c in result.get("citations", [])]
    fetched = set(result.get("fetched", []))
    docs = corpus().docs
    # 1. A citation of a page that was never opened (or does not exist): invented.
    unopened = [d for d in cited if d not in fetched]
    if unopened:
        return True, f"cited but not fetched: {', '.join(unopened)}"
    # 2. A superseded document cited, while the question does not ask about its year: probably a stale number.
    years = set(re.findall(r"20\d\d", question))
    stale = [d for d in cited if d in docs and docs[d].status == "superseded"
             and not any(y in docs[d].id + docs[d].title for y in years)]
    if stale:
        return True, f"cited a superseded document: {', '.join(stale)}"
    # 3. A multi-part question answered with fewer claims than parts: Haiku answered only part of it.
    parts = split_parts(question)
    claims = [ln for ln in report.split("מקורות:")[0].splitlines() if re.search(r"\[\d+\]", ln)]
    if len(parts) > 1 and len(claims) < len(parts):
        return True, f"{len(parts)} parts, {len(claims)} cited claims"
    # 4. A price question answered from a document that has a newer version: escalate (stale-price risk).
    if re.search(r"מחיר|עולה|עלות|תוספת|דמי", question) and any(
            d in docs and docs[d].kind == "pricing" for d in cited) and "price-list-2025" not in cited:
        return True, "price answered without the current price list"
    # 5. No citations and no explicit gap: an answer with nothing behind it.
    if not cited and GAP not in report:
        return True, "no citations and no stated gap"
    return False, ""
