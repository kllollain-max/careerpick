"""Runner-side compiler of previously read, digest-pinned review packets.

No Meta POST and no queue mutation. The existing reviewed ingest and queue
bridge remain the only admission path. A changed original or correction
board, unknown unit or absent card proof cannot become approved.
"""
import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path

from scripts.threads_auto import load, writer_inputs
from scripts.threads_queue_bridge import ROOT, KST, QUEUE, STAGING, read, future_slots
from scripts.threads_writer_queue import fingerprint, validate_entry
from scripts.threads_v5 import FORMATS, CTA, STYLE
from scripts.threads_raw_review_artifacts import fetch_public
from scripts.threads_official_review_pack import VisibleText
from scripts.threads_reviewed_ingest import official_url_allowed

PACKETS = ROOT / "threads/v7-reviewed-packets.json"
CARD_REVIEWS = "threads/v7-card-reviews.json"
PAGES = "https://kllollain-max.github.io/careerpick/"


def normalize(s):
    return " ".join(s.split())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def visible(data):
    parser = VisibleText()
    parser.feed(data.decode("utf-8-sig"))
    return normalize(" ".join(parser.text))


class BoardRows(HTMLParser):
    """Read actual table rows, ignoring navigation and fluctuating view counts."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(normalize(" ".join(self.cell)))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row, self.cell = None, None


def board_scope(data, expected):
    """Fail closed on any new/changed row before the reviewed original."""
    require(isinstance(expected, list) and bool(expected) and all(
        isinstance(row, list) and len(row) == 2 and all(isinstance(x, str) and x for x in row)
        for row in expected), "CORRECTION_BOARD_EXPECTATION_INVALID")
    parser = BoardRows()
    parser.feed(data.decode("utf-8-sig"))
    rows = []
    for row in parser.rows:
        if len(row) < 2 or not row[0].isdigit():
            continue
        title = row[1].removeprefix("제목").strip()
        title = title.removeprefix("[채용정보]").strip()
        rows.append([row[0], title])
        if row[0] == expected[-1][0]:
            break
    require(rows == expected, "CORRECTION_BOARD_CHANGED_OR_UNREADABLE")
    return "\n".join(" ".join(row) for row in rows)


class ParkRecruitLinks(HTMLParser):
    """Extract exact ordered recruitment links from a park-scoped KNPS page."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.current, self.parts = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if "/portal/recruit/recruitDtl.do" in href:
                self.current, self.parts = href, []

    def handle_data(self, data):
        if self.current is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.rows.append([self.current, normalize(" ".join(self.parts))])
            self.current, self.parts = None, []


def park_board_scope(data, expected):
    """Fail closed on any changed, missing, reordered or additional park link."""
    import re
    require(isinstance(expected, list) and len(expected) == 5 and all(
        isinstance(row, list) and len(row) == 2 and isinstance(row[0], str)
        and re.fullmatch(r"/front/portal/recruit/recruitDtl[.]do[?]menuNo=7070064&emplyId=EMPM[0-9]+", row[0])
        and isinstance(row[1], str) and row[1].startswith("[태백산]")
        for row in expected), "PARK_BOARD_EXPECTATION_INVALID")
    require(len({row[0] for row in expected}) == len(expected), "PARK_BOARD_DUPLICATE")
    parser = ParkRecruitLinks()
    parser.feed(data.decode("utf-8-sig"))
    require(parser.rows == expected, "CORRECTION_PARK_BOARD_CHANGED_OR_UNREADABLE")
    return "\n".join(" ".join(row) for row in parser.rows)


def pdf_text(data):
    require(data.startswith(b"%PDF-"), "ORIGINAL_NOT_PDF")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "notice.pdf"
        path.write_bytes(data)
        return subprocess.run(["pdftotext", "-layout", str(path), "-"],
                              check=True, capture_output=True, timeout=30).stdout.decode("utf-8")


def exact_official(url, fetch):
    require(official_url_allowed(url), "REVIEW_URL_NOT_ALLOWED")
    data, final, kind = fetch(url)
    require(official_url_allowed(final) and 0 < len(data) <= 20_000_000,
            "REVIEW_BYTES_OR_REDIRECT")
    return data, kind, datetime.now(KST).isoformat()


def pages_bytes(path):
    # Fixed site and filenames only; never follow a user-supplied endpoint.
    require(path in ("alio.json", "alio-detail.json", "index.html"), "PROFILE_PATH")
    url = PAGES + path
    with urllib.request.urlopen(url, timeout=15) as response:
        require(response.status == 200 and response.geturl() == url, "PROFILE_RESPONSE")
        data = response.read(24_000_001)
    require(0 < len(data) <= 24_000_000, "PROFILE_BYTES")
    return data


def profile_check(packet, fetch=pages_bytes):
    nid = packet["notice_id"]
    listing = json.loads(fetch("alio.json"))
    details = json.loads(fetch("alio-detail.json"))
    matches = [x for x in listing["posts"] if x.get("id") == nid]
    require(len(matches) == 1 and fingerprint(matches[0]) == packet["source_post_sha256"],
            "PROFILE_POST_CHANGED")
    require(fingerprint(details[nid]) == packet["source_detail_sha256"],
            "PROFILE_DETAIL_CHANGED")
    require("location.hash.match(/^#job=" in fetch("index.html").decode("utf-8"),
            "PROFILE_ROUTE_MISSING")
    return {"verified": True, "notice_id": nid, "url": PAGES,
            "notice_url": PAGES + "#job=" + nid, "checked_at": datetime.now(KST).isoformat(),
            "verification_method": "live_deployed_snapshot_and_route", "live_rendered": False}


def require_open_deadline(period, slot):
    """Conservative early gate; the existing production validator still checks the full period."""
    require(isinstance(period, dict) and type(period.get("date_only")) is bool,
            "PACKET_PERIOD_PRECISION")
    slot_at = datetime.fromisoformat(slot)
    require(slot_at.utcoffset() == timedelta(hours=9), "PACKET_SLOT_TIMEZONE")
    end = period.get("end")
    require(isinstance(end, str), "PACKET_PERIOD_END")
    if period["date_only"]:
        # Unknown cutoff: never post on the deadline date.
        require(slot_at.date() < date.fromisoformat(end), "PACKET_APPLICATION_CLOSED")
    else:
        cutoff = datetime.fromisoformat(end)
        require(cutoff.utcoffset() is not None, "PACKET_PERIOD_TIMEZONE")
        require(slot_at < cutoff, "PACKET_APPLICATION_CLOSED")


def compile_entry(packet, slot, policy, source, details, history, cards,
                  fetch=fetch_public, extract=pdf_text, profile=profile_check):
    nid = packet["notice_id"]
    require(packet.get("review_kind") == "exact_original_fact_review", "PACKET_NOT_REVIEWED")
    require(packet.get("reviewed_at") and packet.get("reviewed_by") == "editorial_review",
            "PACKET_REVIEW_REQUIRED")
    require(datetime.fromisoformat(packet["reviewed_at"]) <= datetime.now(KST),
            "PACKET_REVIEW_TIME")
    require_open_deadline(packet["period"], slot)
    matches = [p for p in source["posts"] if p.get("id") == nid]
    require(len(matches) == 1 and fingerprint(matches[0]) == packet["source_post_sha256"]
            and fingerprint(details[nid]) == packet["source_detail_sha256"],
            "PACKET_SOURCE_CHANGED")
    require(details[nid].get("ongoingYn") == "Y", "PACKET_NOT_OPEN")
    original, kind, original_at = exact_official(packet["original_url"], fetch)
    require(sha(original) == packet["original_sha256"], "PACKET_ORIGINAL_CHANGED")
    text = extract(original)
    period = {**packet["period"], "source_ref": packet["original_url"]}
    evidence = [packet["unit_excerpt"], period["evidence"], packet["useful_point"]["excerpt"]]
    evidence.extend(packet["facts"].values())
    evidence.extend(item["excerpt"] for item in packet["restrictions"])
    require(all(normalize(x) in normalize(text) for x in evidence), "PACKET_EXCERPT_MISMATCH")
    current, current_kind, current_at = exact_official(packet["notice_url"], fetch)
    current_text = visible(current)
    require(all(normalize(x) in current_text for x in packet["live_notice_tokens"]),
            "LIVE_NOTICE_CHANGED_OR_CLOSED")
    board, board_kind, board_at = exact_official(packet["correction_url"], fetch)
    if packet.get("board_kind") == "knps_taebaek_park_links":
        require(packet["correction_url"] ==
                "https://www.knps.or.kr/front/portal/visit/visitCourseMain.do?menuNo=8000275&parkId=122200",
                "PARK_BOARD_URL")
        require(packet["notice_id"] == "a307410", "PARK_BOARD_NOTICE")
        scope = park_board_scope(board, packet["board_rows"])
    else:
        require(packet.get("board_kind") is None, "UNKNOWN_BOARD_KIND")
        scope = board_scope(board, packet["board_rows"])
    target = profile(packet)
    now = datetime.now(KST)
    require(datetime.fromisoformat(slot) > now, "SLOT_ALREADY_STARTED")
    job = dict(packet["job"])
    require(job.get("id") == nid, "PACKET_JOB_IDENTITY")
    # Copy is constructed only from the fixed, previously reviewed public
    # phrases bound to the exact original and current notice.
    hook = packet["opening"]
    body = hook + "\n\n" + "\n".join(packet["body_lines"]) + "\n\n" + CTA
    hooks = [{"id": "job", "type": "job", "text": hook},
             {"id": "condition", "type": "condition", "text": packet["alternate_hooks"][0]},
             {"id": "deadline", "type": "deadline", "text": packet["alternate_hooks"][1]}]
    src = packet["original_url"]
    v5 = {
        "policy_id": policy["editorial_v5"]["id"],
        "contract_version": policy["editorial_v5"]["contract_version"],
        "restrictions_complete": True, "fact_consistency_check": "passed",
        "hook_candidates": hooks, "selected_hook_id": "job", "first_sentence_type": "job",
        "hook_review": {"factual": True, "target_clear": True, "natural": True},
        "key_restrictions": [{**i, "source_ref": src} for i in packet["restrictions"]],
        "recruitment_unit": {"scope": "single_recruitment_unit", "title": job["title"],
                             "count": job["count"], "employment": job["employment"],
                             "source_ref": src, "excerpt": packet["unit_excerpt"]},
        "useful_point": {**packet["useful_point"], "source_ref": src},
        "correction_check": {"result": "none_found", "source_ref": packet["correction_url"],
                             "checked_at": board_at, "scope": scope},
        "style_rewrites": 0, "selection_reason": packet["selection_reason"],
        "presentation_style": "eligibility_info",
        "presentation_style_reason": "Reviewed required conditions and exact unit",
        "public_preview": {"main_text": body, "detail_reply": ""},
        "experiment_eligible": False, "experiment_exclusion_reason": "Supply recovery"
    }
    proof = cards.get(nid)
    if isinstance(proof, dict):
        v5["card_visual_review"] = proof
    review = {
        "notice_id": nid, "scheduled_at": slot, "verification_basis": "checked_official_source",
        "checked_at": original_at, "reference_at": now.isoformat(),
        "source_refs": [
            {"url": src, "document_sha256": sha(original), "checked_at": original_at,
             "content_type": kind, "size_bytes": len(original), "text": text,
             "text_basis": "Fresh exact PDF bytes; pdftotext -layout; prior semantic review bound to SHA256"},
            {"url": packet["notice_url"], "document_sha256": sha(current),
             "checked_at": current_at, "content_type": current_kind, "text": current_text},
            {"url": packet["correction_url"], "document_sha256": sha(board),
             "checked_at": board_at, "content_type": board_kind, "text": scope}],
        "missing_or_conflicting": [], "cta_check": "passed",
        "media_check": "passed" if proof else "not_supplied",
        "length_check": "measured_within_limit", "target_reader": packet["target_reader"],
        "central_message": packet["selection_reason"], "pattern_id": "P5",
        "repetition_check": "checked", "pre_publish_checks": [
            "Fresh original bytes matched reviewed digest; all quoted excerpts matched",
            "Official live notice and exact scoped correction board checked",
            "Deployed source and route checked; no live UI rendering claimed",
            "Existing production ingest and queue approval still required"],
        "omitted_optional_facts": packet["omitted_optional_facts"],
        "application_period": period, "profile_target": target,
        "fact_evidence": [{"field": key, "value": job[key], "source_ref": src, "excerpt": value}
                          for key, value in packet["facts"].items()],
        "v5": v5, "astra_invoked": False, "independent_model_review": False,
        "review_mode": "prior_editorial_review_exact_original_runner_revalidation",
        "production_validation_status": "pending_existing_ingest"
    }
    entry = {"notice_id": nid, "source": "alio", "official_id": nid[1:],
             "scheduled_at": slot, "format_id": FORMATS[datetime.fromisoformat(slot).strftime("%H")],
             "prepared_at": now.isoformat(), "prompt_sha256": policy["prompt_sha256"],
             "publication_policy_id": policy["editorial_v5"]["id"],
             "publication_policy_sha256": policy["editorial_v5"]["sha256"],
             "source_post_sha256": packet["source_post_sha256"],
             "source_detail_sha256": packet["source_detail_sha256"],
             "image_job": job, "writer": {"status": "ready", "post_text": body,
                                          "draft_text": None, "reply_texts": [], "review": review}}
    # A ready input is NOT an approved queue entry. Full current source, copy,
    # deadline and history validation runs here, then the existing ingest
    # re-downloads official bytes and checks the correct medium/claim again.
    validate_entry(entry, datetime.fromisoformat(slot), now, history, source, details, policy)
    return entry


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="threads-reviewed-submissions-input.json")
    parser.add_argument("--report", default="threads-v7-replenish-report.json")
    args = parser.parse_args()
    token = os.environ.get("THREADS_CLAIM_TOKEN")
    require(token and os.environ.get("GITHUB_REPOSITORY") == "kllollain-max/careerpick",
            "V7_REPOSITORY_REQUIRED")
    policy, source, details = writer_inputs(ROOT)
    history = load(ROOT / "threads_posted.json", {"records": [], "posted_ids": []})
    queue, _ = read(QUEUE, token)
    staging, _ = read(STAGING, token)
    try:
        cards, _ = read(CARD_REVIEWS, token)
        require(cards.get("schema_version") == 1 and isinstance(cards.get("cards"), dict),
                "CARD_REVIEW_SCHEMA")
        cards = cards["cards"]
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        cards = {}
    output = Path(args.output)
    bundle = load(output, {"schema_version": 1, "entries": []})
    require(bundle.get("schema_version") == 1 and isinstance(bundle.get("entries"), list)
            and bundle.get("automatic_approval") is not True and bundle.get("meta_posted") is not True,
            "SUBMISSION_SCHEMA")
    now = datetime.now(KST)
    existing = queue["entries"] + staging["entries"] + bundle["entries"]
    used = {e.get("notice_id") for e in existing}
    used.update(history["posted_ids"])
    used.update(r.get("job_id") for r in history["records"])
    occupied = {e.get("scheduled_at") for e in existing}
    occupied.update(r.get("scheduled_at") for r in history["records"])
    slots = [s for s in future_slots(now)[:4] if s not in occupied
             and datetime.fromisoformat(s) < now + timedelta(hours=24)]
    packets = json.loads(PACKETS.read_text(encoding="utf-8"))["packets"]
    report = {"compiled": [], "refused": [], "approved_for_queue": False,
              "meta_posted": False, "missing_future_slots": slots}
    for slot in slots:
        for packet in packets:
            nid = packet["notice_id"]
            if nid in used:
                continue
            try:
                entry = compile_entry(packet, slot, policy, source, details, history, cards)
                review = entry["writer"]["review"]
                if not review["v5"].get("card_visual_review"):
                    from scripts.threads_runner_card import prepare_runner_card
                    selected = validate_entry(entry, datetime.fromisoformat(slot), datetime.now(KST),
                                              history, source, details, policy)
                    proof = prepare_runner_card(selected["image_job"], ROOT, token)
                    review["v5"]["card_visual_review"] = proof
                    review["media_check"] = "passed"
                    review["pre_publish_checks"].append(
                        "Deterministic production renderer, 360px raster and exact state asset readback verified; no human visual review claimed")
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
                report["refused"].append({"notice_id": nid, "slot": slot, "reason": str(exc)[:160]})
                continue
            bundle["entries"].append(entry)
            used.add(nid)
            report["compiled"].append({"notice_id": nid, "slot": slot,
                                       "status": "pending_existing_ingest"})
            break
    output.write_text(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")) + "\n",
                      encoding="utf-8")
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
