"""Collect pinned public attachments for human review, never approval or posting."""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

NOTICE = "a307271"
POST_SHA = "1a06be223e4027c53bbdd19f2e2036238025b4e8c60813bdfd86e161e3292316"
DETAIL_SHA = "f8a323ac11eb6dc569c946d66df0cdb045e5686ce7ea54d37388031ec30e82ce"
KST = ZoneInfo("Asia/Seoul")
DEADLINE = datetime(2026, 11, 30, 16, tzinfo=KST)
MAX_BYTES = 20_000_000
ALIO = "https://www.alio.go.kr/download/download.json?fileNo="
DOCUMENTS = (
    ("notice.pdf", b"%PDF-", (ALIO + "3088960", "https://www.korea.kr/common/download.do?fileId=145822501&tblKey=GBD")),
    ("application.hwp", bytes.fromhex("d0cf11e0a1b11ae1"), (ALIO + "3088961",)),
    ("job-description.hwp", bytes.fromhex("d0cf11e0a1b11ae1"), (ALIO + "3088962",)),
)

# Exact institution PDF linked from the current, separately read KNPS notice.
# Preserve the legacy pin and its output; the new pin has its own subdirectory.
MUDEUNGSAN_NOTICE = "a307417"
MUDEUNGSAN_POST_SHA = "b3a52f04564d142583f5d90b3866c2e384d97d79414b626128f8749ea67f95c5"
MUDEUNGSAN_DETAIL_SHA = "50fcceca68d11f84611f382082ee5672fd350ce36bf6f34a67465b9cecedcc5e"
MUDEUNGSAN_DEADLINE = datetime(2026, 12, 9, 18, tzinfo=KST)
MUDEUNGSAN_DOCUMENTS = (
    ("notice.pdf", b"%PDF-", ("https://www.knps.or.kr/portal/file/cdown.do?fileId=w2nychgk7yxFPuOMtBtMbg%3D%3D&fileNo=0&tfId=TF006",)),
)


# Exact original HWP from the employer's 2026-11-23 driver notice and ALIO.
# The public HTML page contains a changing view counter and is not stable
# evidence of the contract conditions. Collect raw bytes for review only.
KEAD_NOTICE = "a307324"
KEAD_POST_SHA = "7530ce3170ed0d8021a7ef3ba46f74de4b1939faa67263eafaebc355cbb65a09"
KEAD_DETAIL_SHA = "5b28db9b04ef423a744d46188ca8b516635dfc6d67c37220e27da89a34088dc7"
KEAD_DEADLINE = datetime(2026, 11, 30, 14, tzinfo=KST)
KEAD_DOCUMENTS = (
    ("notice.hwp", bytes.fromhex("d0cf11e0a1b11ae1"),
     ("https://www.kead.or.kr/cmm/fms/downloadDirect.do?key=6677C4C063006DDA93D1",
      ALIO + "3089361")),
)


# Exact ALIO PDF whose bytes were captured by the official review pack.
# Preserve the original for human semantic review, not automatic approval.
SUWON_NOTICE = "a307403"
SUWON_POST_SHA = "52737d5fccf4d9a8428f948cee6bbc4e1b2697edb8e8720c112630defc9c0491"
SUWON_DETAIL_SHA = "35aadd6ae749d7ef97a711e6341d63b03fe9855aabae0b58632ec402b99e61cb"
SUWON_DEADLINE = datetime(2026, 12, 8, 17, 30, tzinfo=KST)
SUWON_DOCUMENTS = (("notice.pdf", b"%PDF-", (ALIO + "3089902",)),)

# Exact original linked from the ALIO Tongyeong notice.
KPS_NOTICE = "a307413"
KPS_POST_SHA = "773afcc02f03701146f98c7e12943f574e65a8de144903e7c2f7d44fca07d99f"
KPS_DETAIL_SHA = "c14c4097fe8ca00b6eaedb7d243c9aa423ffbd2a0929adab5c0bd221a6d743b1"
KPS_DEADLINE = datetime(2026, 12, 11, 12, tzinfo=KST)
KPS_DOCUMENTS = (("notice.hwp", bytes.fromhex("d0cf11e0a1b11ae1"), (ALIO + "3090165",)),)

# Exact ALIO attachments linked from live 2026-11-30 candidate pages.
# Keep every snapshot, deadline and URL bound; capture is never approval.
GEUMGANG_NOTICE = "a307361"
GEUMGANG_POST_SHA = "69d2b121e8d77095f2d2758072ab9c2dc7e4bbf32b47bffea4e56060c89e75fe"
GEUMGANG_DETAIL_SHA = "959c10afd2062bafb102d1de9cf8294bc8b6bdf18b2873b30315e4f822fb6f26"
GEUMGANG_DEADLINE = datetime(2026, 12, 9, 16, tzinfo=KST)
GEUMGANG_DOCUMENTS = (("notice.pdf", b"%PDF-", (ALIO + "3089664",)),)

GYEONGGI_KEAD_NOTICE = "a307343"
GYEONGGI_KEAD_POST_SHA = "8e2b068594396c6c5005595757b075bd73248d46d6d8f70391116441b70d7349"
GYEONGGI_KEAD_DETAIL_SHA = "2bf7a9dacc427a8827bede5f65aa426678534f1b8c40a6a99919dee918b0f968"
GYEONGGI_KEAD_DEADLINE = datetime(2026, 12, 4, 18, tzinfo=KST)
GYEONGGI_KEAD_DOCUMENTS = (("notice.hwp", bytes.fromhex("d0cf11e0a1b11ae1"), (ALIO + "3089531",)),)

JEONJU_NOTICE = "a307177"
JEONJU_POST_SHA = "6af36a703fc6111aad68a994248a874339599e425dc7c704bd0dc2d3ee60924f"
JEONJU_DETAIL_SHA = "38f37226f4ae810bce673c726136b6f9992179ed958762a6155f73b6e4dad42d"
JEONJU_DEADLINE = datetime(2026, 12, 3, 10, tzinfo=KST)
JEONJU_DOCUMENTS = (("notice.pdf", b"%PDF-", (ALIO + "3088260",)),)

# Exact correction pages already read by the writer; capture original bytes for
# digest-bearing review references, not an automatic no-correction finding.
GYEONGGI_KEAD_CORRECTION = (("correction.html", None,
    ("https://job.alio.go.kr/mobile2021/recruit/recruitView.do?idx=307343",)),)
JEONJU_CORRECTION = (("correction.html", None,
    ("https://www.bohun.or.kr/jjcare/na/ntt/selectNttList.do?bbsId=1259&mi=34249",)),)

# Public original PDFs linked by the exact ALIO notices. Date-only source
# snapshot cutoffs below are conservative capture cutoffs, NOT posting deadlines.
KDI_NOTICE = "a307326"
KDI_POST_SHA = "eb64e8bc613f32b531541f719c13826d23765930176c5df341949442e2b840e0"
KDI_DETAIL_SHA = "e5460f2b3b5cdf8e2b4f1c5d209c19d51a81435c52741c8a9f52f16842fca867"
KDI_DEADLINE = datetime(2026, 12, 8, 0, tzinfo=KST)
KDI_DOCUMENTS = (("notice.pdf", b"%PDF-", (ALIO + "3089374",)),)

PHYSIO_NOTICE = "a307310"
PHYSIO_POST_SHA = "e3d9b9b3ab2dfb6391c5a6fa4806115f7c32214debabd589c47a6d5cb4537f11"
PHYSIO_DETAIL_SHA = "8935482cb1b433dfc695254be8e7da8144223a21d782ef885f0361289da0ef59"
PHYSIO_DEADLINE = datetime(2026, 12, 7, 0, tzinfo=KST)
PHYSIO_DOCUMENTS = (("notice.pdf", b"%PDF-", (ALIO + "3089251",)),)

# Exact original attachments linked from the four 2026-12-03 writer handoff
# notices. The dates are conservative raw-capture cutoffs only, never a
# representation of the application deadline or a grant of approval.
HANDOFF_PINS = {
    "a307284": (
        "356bd189052743fced39f8447a054c604ecabaf4343f8118e442d1921a69b2ad",
        "be20dead19a77b4f9b66c1b77bd8d3b1dde58d2dbaef57b31c399df3322f9082",
        datetime(2026, 12, 8, 0, tzinfo=KST),
        (("notice.pdf", b"%PDF-", (ALIO + "3089063",)),),
    ),
    "a307410": (
        "c9a656d5b3303cd1126e5995c39b162432eef420be6c5e18cc858ef64a9f850d",
        "7433a273a31e98db31d7c42aa6fa1b6b64e7a7a0f7ebcffbf2048b61e42c936e",
        datetime(2026, 12, 7, 0, tzinfo=KST),
        (("notice.pdf", b"%PDF-", ("https://www.knps.or.kr/portal/file/cdown.do?fileId=ZVu6tyUFM0%2BE8Lq7%2FsuPsA%3D%3D&fileNo=0&tfId=TF006",)),),
    ),
    "a307553": (
        "db053d13c893f99c8fac725d5de628db23d4f8701e20403c6528d45e36ae1d0f",
        "e8074457e62f8de9460d8f7bc44adfda98edb4d02dd79735cdb75d0530de2788",
        datetime(2026, 12, 14, 0, tzinfo=KST),
        (("notice.pdf", b"%PDF-", (ALIO + "3090855",)),),
    ),
    "a307471": (
        "e0115ca469b32ff591406dcbf126523254627c224b0a1c6872c480e7222f705a",
        "0b8f78d0c66dad87721b415861f2e766eedfce0f495bfc85881183ed303c9bff",
        datetime(2026, 12, 7, 0, tzinfo=KST),
        (("notice.hwp", bytes.fromhex("d0cf11e0a1b11ae1"), (ALIO + "3090341",)),),
    ),
}


# Exact park-operated recruitment list independently located for a307410.
# Capture its raw bytes, not a claim that corrections are absent. The central
# list may paginate; this local listing gives the reviewer a bounded scope.
HANDOFF_BOARDS = {
    "a307410": (
        "https://www.knps.or.kr/front/portal/visit/visitCourseMain.do?menuNo=8000275&parkId=122200",
        "[태백산] 2027년 태백산 국립공원지킴이(녹색순찰대) 모집 공고",
    ),
}


def review_bytes_valid(data, magic, content_type, filename):
    if not data or len(data) > MAX_BYTES:
        return False
    if magic is not None:
        return data.startswith(magic)
    # HTML is allowed only for explicit correction-page pins, never as a PDF
    # or HWP substitute. The human reviewer must still read the captured page.
    prefix = data[:1024].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return (filename == "correction.html"
            and content_type.lower().split(";", 1)[0].strip() == "text/html"
            and (prefix.startswith(b"<!doctype html") or prefix.startswith(b"<html")))



def fetch_public(url):
    import urllib.request
    from scripts.threads_http import read_response
    from scripts.threads_reviewed_ingest import OfficialRedirect, official_url_allowed
    if not official_url_allowed(url):
        raise ValueError("OFFICIAL_URL_NOT_ALLOWED")
    req = urllib.request.Request(url, headers={"User-Agent": "CareerPickIndependentOfficialReview/1.0", "Accept": "*/*"})
    opener = urllib.request.build_opener(OfficialRedirect())
    with read_response(req, timeout=10, opener=opener.open) as response:
        final = response.geturl()
        if response.status != 200 or not official_url_allowed(final):
            raise ValueError("OFFICIAL_RESPONSE_NOT_ALLOWED")
        return response.read(MAX_BYTES + 1), final, response.headers.get("Content-Type", "")


def capture(bundle, out, fetch=fetch_public, now=None, *, notice=NOTICE,
            post_sha=POST_SHA, detail_sha=DETAIL_SHA, deadline=DEADLINE,
            documents=DOCUMENTS, expected_text_by_file=None):
    now = now or datetime.now(KST)
    manifest = {"notice_id": notice, "automatic_approval": False,
                "approved_for_queue": False, "meta_posted": False,
                "semantic_review": "required", "documents": []}
    if (bundle.get("status") != "review_required" or bundle.get("approved_for_queue") is not False
            or now >= deadline):
        return manifest
    candidates = bundle.get("drafts", []) + bundle.get("official_source_alternatives", [])
    if not any(isinstance(c, dict) and c.get("notice_id") == notice
               and c.get("status") == "unreviewed" and c.get("source_post_sha256") == post_sha
               and c.get("source_detail_sha256") == detail_sha for c in candidates):
        return manifest
    out.mkdir(parents=True, exist_ok=True)
    for filename, magic, urls in documents:
        item = {"name": filename, "status": "unverified", "attempts": []}
        for url in urls:
            try:
                data, final, content_type = fetch(url)
                if not review_bytes_valid(data, magic, content_type, filename):
                    raise ValueError("ATTACHMENT_BYTES_OR_MAGIC_INVALID")
                expected = (expected_text_by_file or {}).get(filename)
                if expected:
                    from scripts.threads_official_review_pack import VisibleText, normalized
                    parser = VisibleText()
                    parser.feed(data.decode("utf-8-sig"))
                    if normalized(expected) not in normalized(" ".join(parser.text)):
                        raise ValueError("EXPECTED_NOTICE_NOT_VISIBLE_IN_BOARD")
                (out / filename).write_bytes(data)
                item.update(status="raw_bytes_captured_for_review", url=url, final_url=final,
                            size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                            content_type=content_type, checked_at=datetime.now(KST).isoformat())
                break
            except (OSError, ValueError) as exc:
                item["attempts"].append({"url": url, "error": str(exc)[:160]})
        manifest["documents"].append(item)
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="threads-unreviewed-drafts.json")
    parser.add_argument("--output", default="threads-official-raw-review")
    args = parser.parse_args()
    out = Path(args.output)
    bundle = json.loads(Path(args.input).read_text(encoding="utf-8"))
    manifest = capture(bundle, out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Pinned raw-document review artifacts:", sum(d["status"] == "raw_bytes_captured_for_review" for d in manifest["documents"]), "; approved: 0; posted: 0")
    extra_out = out / MUDEUNGSAN_NOTICE
    extra = capture(bundle, extra_out, notice=MUDEUNGSAN_NOTICE,
                    post_sha=MUDEUNGSAN_POST_SHA, detail_sha=MUDEUNGSAN_DETAIL_SHA,
                    deadline=MUDEUNGSAN_DEADLINE, documents=MUDEUNGSAN_DOCUMENTS)
    if extra["documents"]:
        (extra_out / "manifest.json").write_text(json.dumps(extra, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("Mudeungsan pinned raw-document review artifacts:", sum(d["status"] == "raw_bytes_captured_for_review" for d in extra["documents"]), "; approved: 0; posted: 0")


    kead_out = out / KEAD_NOTICE
    kead = capture(bundle, kead_out, notice=KEAD_NOTICE,
                   post_sha=KEAD_POST_SHA, detail_sha=KEAD_DETAIL_SHA,
                   deadline=KEAD_DEADLINE, documents=KEAD_DOCUMENTS)
    if kead["documents"]:
        (kead_out / "manifest.json").write_text(json.dumps(kead, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("KEAD pinned raw-document review artifacts:", sum(d["status"] == "raw_bytes_captured_for_review" for d in kead["documents"]), "; approved: 0; posted: 0")


    for notice, post_sha, detail_sha, deadline, documents in (
        (SUWON_NOTICE, SUWON_POST_SHA, SUWON_DETAIL_SHA, SUWON_DEADLINE, SUWON_DOCUMENTS),
        (KPS_NOTICE, KPS_POST_SHA, KPS_DETAIL_SHA, KPS_DEADLINE, KPS_DOCUMENTS),
        (GEUMGANG_NOTICE, GEUMGANG_POST_SHA, GEUMGANG_DETAIL_SHA, GEUMGANG_DEADLINE, GEUMGANG_DOCUMENTS),
        (GYEONGGI_KEAD_NOTICE, GYEONGGI_KEAD_POST_SHA, GYEONGGI_KEAD_DETAIL_SHA, GYEONGGI_KEAD_DEADLINE, GYEONGGI_KEAD_DOCUMENTS + GYEONGGI_KEAD_CORRECTION),
        (JEONJU_NOTICE, JEONJU_POST_SHA, JEONJU_DETAIL_SHA, JEONJU_DEADLINE, JEONJU_DOCUMENTS + JEONJU_CORRECTION),
        (KDI_NOTICE, KDI_POST_SHA, KDI_DETAIL_SHA, KDI_DEADLINE, KDI_DOCUMENTS),
        (PHYSIO_NOTICE, PHYSIO_POST_SHA, PHYSIO_DETAIL_SHA, PHYSIO_DEADLINE, PHYSIO_DOCUMENTS),
        *((notice, *pin) for notice, pin in HANDOFF_PINS.items()),
    ):
        target = out / notice
        board = HANDOFF_BOARDS.get(notice)
        expected_text = None
        if board:
            documents = documents + (("correction.html", None, (board[0],)),)
            expected_text = {"correction.html": board[1]}
        review = capture(bundle, target, notice=notice, post_sha=post_sha,
                         detail_sha=detail_sha, deadline=deadline, documents=documents,
                         expected_text_by_file=expected_text)
        if review["documents"]:
            target.mkdir(parents=True, exist_ok=True)
            (target / "manifest.json").write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(notice, "pinned raw-document review artifacts:", sum(d["status"] == "raw_bytes_captured_for_review" for d in review["documents"]), "; approved: 0; posted: 0")


if __name__ == "__main__":
    main()
