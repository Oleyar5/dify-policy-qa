"""Validate policy Q&A fields. These checks do not establish semantic entailment."""

import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit, urlunsplit


ABSTENTION = "The supplied policy does not provide an answer that passed the evidence checks."


def response(status, source_url="", answer=ABSTENTION, quote="", abstain=True, reason=""):
    return {"status": status, "answer": answer, "evidence_quote": quote,
            "source_url": source_url, "abstain": abstain, "reason": reason}


def inputs(url, question):
    """Accept one public-form HTTPS address and a bounded question."""
    issue = "Enter one public HTTPS policy URL without credentials, port, query or fragment."
    clean = ""
    question = question.strip() if isinstance(question, str) else ""
    if isinstance(url, str) and len(url) <= 1024:
        try:
            parsed = urlsplit(url.strip())
            host = parsed.hostname or ""
            if (parsed.scheme == "https" and parsed.netloc.lower() == host
                    and not parsed.query and not parsed.fragment
                    and not re.search(r"[\s\\<>\x00-\x1f]", url)
                    and re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host)
                    and host.split(".")[-1] not in {"local", "internal", "localhost", "test", "invalid", "home", "lan", "arpa", "onion"}):
                clean = urlunsplit(("https", host, parsed.path or "/", "", ""))
                issue = ""
        except ValueError:
            pass
    if not 1 <= len(question) <= 1000 or re.search(r"[\x00-\x08\x0b-\x1f]", question):
        issue = "Enter a question containing 1 to 1,000 characters."
    result = response("invalid_input", clean, reason=issue)
    return dict(result, url=clean, question=question, issue=issue)


def gate(page_text, truncated, url, question):
    """Stop before the model when page completeness is unavailable or false."""
    result = response("needs_review", url)
    text = page_text if isinstance(page_text, str) else ""
    reason = ""
    if truncated is not False:
        reason = "The page was truncated or its truncation flag was unavailable."
    elif not text.strip() or text == "[POLICY_FETCH_FAILED]":
        reason = "No usable policy text was returned."
    elif len(text) > 32000:
        reason = "The policy exceeds this template's 32,000-character input limit."
    if reason:
        return dict(result, reason=reason, usable="no", policy_text="", payload="")
    payload = json.dumps({"source_url": url, "question": question, "policy_text": text}, ensure_ascii=False)
    return dict(result, usable="yes", policy_text=text, payload=payload, reason="")


def validate(model_text, page_text, url):
    """Verify scalar types, exact source identity and a literal contiguous quote."""
    def reject(reason, status="needs_review"):
        return response(status, url, reason=reason)
    if not isinstance(model_text, str) or len(model_text) > 12000:
        return reject("The model did not return a bounded JSON object.")
    try:
        candidate = json.loads(model_text)
    except (ValueError, TypeError, RecursionError):
        return reject("The model did not return valid JSON.")
    if not isinstance(candidate, dict) or type(candidate.get("abstain")) is not bool:
        return reject("The response requires a boolean abstain field.")
    if candidate.get("source_url") != url:
        return reject("The response changed the requested source URL.")
    if candidate["abstain"] is True:
        return reject("The model found insufficient evidence in this page.", "no_supported_answer")
    answer, quote = candidate.get("answer"), candidate.get("evidence_quote")
    if (not isinstance(answer, str) or not 1 <= len(answer.strip()) <= 1800
            or not isinstance(quote, str) or not quote.strip() or not 12 <= len(quote) <= 1200):
        return reject("The answer or evidence quote is missing or outside the size limits.")
    if not isinstance(page_text, str) or quote not in page_text:
        return reject("The evidence quote does not occur verbatim in the collected page.")
    if re.search(r"[\x00-\x08\x0b-\x1f]", answer) or re.search(r"https?://|\[[^\]]+\]\(", answer, re.I):
        return reject("Keep the answer as text and the source link in source_url.")
    return response("quoted_answer", url, answer.strip(), quote, False,
                    "The quote and source passed literal checks; review whether the quote supports the answer.")


def run_case(case, policy_text):
    checked = inputs(case.get("url"), case.get("question"))
    if checked["issue"]:
        return {key: checked[key] for key in response("")}
    screened = gate(case.get("page_text", policy_text), case.get("truncated"), checked["url"], checked["question"])
    if screened["usable"] != "yes":
        return {key: screened[key] for key in response("")}
    return validate(json.dumps(case.get("candidate")), screened["policy_text"], checked["url"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    source = Path(__file__).parent
    fixtures = json.loads((source / "fixtures/cases.json").read_text(encoding="utf-8"))
    policy = (source / "fixtures/policy.md").read_text(encoding="utf-8")
    results = [{"case": case["name"], "result": run_case(case, policy)} for case in fixtures["cases"]]
    args.out.mkdir(parents=True, exist_ok=False)
    document = {"mode": "offline-fixtures", "note": fixtures["note"], "cases": results}
    (args.out / "results.json").write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"cases": len(results), "quoted_answers": sum(not item["result"]["abstain"] for item in results), "abstentions": sum(item["result"]["abstain"] for item in results)}))
    print("Results: " + str(args.out / "results.json"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
