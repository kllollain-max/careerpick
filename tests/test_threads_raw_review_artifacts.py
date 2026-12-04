import hashlib
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from scripts import threads_raw_review_artifacts as m


class RawReviewTests(unittest.TestCase):
    def bundle(self):
        return {"status": "review_required", "approved_for_queue": False, "drafts": [],
                "official_source_alternatives": [{"notice_id": m.NOTICE, "status": "unreviewed",
                    "source_post_sha256": m.POST_SHA, "source_detail_sha256": m.DETAIL_SHA}]}

    def now(self):
        return datetime(2026, 11, 25, 12, tzinfo=m.KST)

    def test_matching_candidate_saves_exact_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            def fetch(url):
                data = b"%PDF-test-only" if url.endswith("3088960") else bytes.fromhex("d0cf11e0a1b11ae1") + b"test-only"
                return data, url, "application/octet-stream"
            result = m.capture(self.bundle(), Path(d), fetch, self.now())
            self.assertEqual(len(result["documents"]), 3)
            self.assertFalse(result["approved_for_queue"])
            self.assertFalse(result["meta_posted"])
            for item in result["documents"]:
                self.assertEqual(item["sha256"], hashlib.sha256((Path(d) / item["name"]).read_bytes()).hexdigest())

    def test_wrong_snapshot_never_downloads(self):
        bundle = self.bundle()
        bundle["official_source_alternatives"][0]["source_detail_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("unexpected GET"), self.now())["documents"], [])

    def test_expired_or_approved_bundle_never_downloads(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(m.capture(self.bundle(), Path(d), lambda u: self.fail("unexpected GET"), m.DEADLINE)["documents"], [])
            bundle = self.bundle()
            bundle["approved_for_queue"] = True
            self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("unexpected GET"), self.now())["documents"], [])

    def test_html_error_never_saved_as_attachment(self):
        with tempfile.TemporaryDirectory() as d:
            result = m.capture(self.bundle(), Path(d), lambda u: (b"<html>denied</html>", u, "text/html"), self.now())
            self.assertTrue(all(i["status"] == "unverified" for i in result["documents"]))
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_pdf_alternative_is_review_only(self):
        with tempfile.TemporaryDirectory() as d:
            def fetch(url):
                if "korea.kr" in url:
                    return b"%PDF-test-only", url, "application/octet-stream"
                raise OSError("test denial")
            result = m.capture(self.bundle(), Path(d), fetch, self.now())
            self.assertEqual(result["documents"][0]["status"], "raw_bytes_captured_for_review")
            self.assertEqual(len(result["documents"][0]["attempts"]), 1)
            self.assertEqual(result["semantic_review"], "required")
            self.assertFalse(result["approved_for_queue"])
            self.assertFalse(result["meta_posted"])

    def test_mudeungsan_pin_collects_only_exact_candidate_and_pdf(self):
        bundle = {"status": "review_required", "approved_for_queue": False,
                  "drafts": [{"notice_id": m.MUDEUNGSAN_NOTICE, "status": "unreviewed",
                              "source_post_sha256": m.MUDEUNGSAN_POST_SHA,
                              "source_detail_sha256": m.MUDEUNGSAN_DETAIL_SHA}]}
        with tempfile.TemporaryDirectory() as d:
            args = dict(notice=m.MUDEUNGSAN_NOTICE, post_sha=m.MUDEUNGSAN_POST_SHA,
                        detail_sha=m.MUDEUNGSAN_DETAIL_SHA, deadline=m.MUDEUNGSAN_DEADLINE,
                        documents=m.MUDEUNGSAN_DOCUMENTS)
            def fetch(url):
                self.assertEqual(url, "https://www.knps.or.kr/portal/file/cdown.do?fileId=w2nychgk7yxFPuOMtBtMbg%3D%3D&fileNo=0&tfId=TF006")
                return b"%PDF-test-only", url, "application/octet-stream"
            result = m.capture(bundle, Path(d), fetch, self.now(), **args)
            self.assertEqual(result["documents"][0]["status"], "raw_bytes_captured_for_review")
            self.assertEqual(result["documents"][0]["sha256"], hashlib.sha256((Path(d) / "notice.pdf").read_bytes()).hexdigest())
            self.assertFalse(result["approved_for_queue"])
            self.assertFalse(result["meta_posted"])
            bundle["drafts"][0]["source_detail_sha256"] = "0" * 64
            self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("unexpected GET"), self.now(), **args)["documents"], [])


    def test_kead_original_is_snapshot_bound_and_review_only(self):
        bundle = {"status": "review_required", "approved_for_queue": False,
                  "drafts": [], "official_source_alternatives": [
                      {"notice_id": m.KEAD_NOTICE, "status": "unreviewed",
                       "source_post_sha256": m.KEAD_POST_SHA,
                       "source_detail_sha256": m.KEAD_DETAIL_SHA}]}
        args = dict(notice=m.KEAD_NOTICE, post_sha=m.KEAD_POST_SHA,
                    detail_sha=m.KEAD_DETAIL_SHA, deadline=m.KEAD_DEADLINE,
                    documents=m.KEAD_DOCUMENTS)
        with tempfile.TemporaryDirectory() as d:
            seen = []
            data = bytes.fromhex("d0cf11e0a1b11ae1") + b"test-only"
            def fetch(url):
                seen.append(url)
                if "kead.or.kr" in url:
                    return b"<html>download error</html>", url, "text/html"
                return data, url, "application/octet-stream"
            result = m.capture(bundle, Path(d), fetch, self.now(), **args)
            self.assertEqual(seen, ["https://www.kead.or.kr/cmm/fms/downloadDirect.do?key=6677C4C063006DDA93D1", m.ALIO + "3089361"])
            self.assertEqual(result["documents"][0]["status"], "raw_bytes_captured_for_review")
            self.assertEqual(result["documents"][0]["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual((Path(d) / "notice.hwp").read_bytes(), data)
            self.assertFalse(result["approved_for_queue"])
            self.assertFalse(result["meta_posted"])
            self.assertEqual(result["semantic_review"], "required")
            bundle["official_source_alternatives"][0]["source_detail_sha256"] = "0" * 64
            self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("unexpected GET"), self.now(), **args)["documents"], [])


    def test_new_pins_preserve_exact_originals_without_approval(self):
        for notice, post, detail, deadline, docs, number, magic in (
            (m.SUWON_NOTICE, m.SUWON_POST_SHA, m.SUWON_DETAIL_SHA, m.SUWON_DEADLINE, m.SUWON_DOCUMENTS, "3089902", b"%PDF-"),
            (m.KPS_NOTICE, m.KPS_POST_SHA, m.KPS_DETAIL_SHA, m.KPS_DEADLINE, m.KPS_DOCUMENTS, "3090165", bytes.fromhex("d0cf11e0a1b11ae1")),
            (m.GEUMGANG_NOTICE, m.GEUMGANG_POST_SHA, m.GEUMGANG_DETAIL_SHA, m.GEUMGANG_DEADLINE, m.GEUMGANG_DOCUMENTS, "3089664", b"%PDF-"),
            (m.GYEONGGI_KEAD_NOTICE, m.GYEONGGI_KEAD_POST_SHA, m.GYEONGGI_KEAD_DETAIL_SHA, m.GYEONGGI_KEAD_DEADLINE, m.GYEONGGI_KEAD_DOCUMENTS, "3089531", bytes.fromhex("d0cf11e0a1b11ae1")),
            (m.JEONJU_NOTICE, m.JEONJU_POST_SHA, m.JEONJU_DETAIL_SHA, m.JEONJU_DEADLINE, m.JEONJU_DOCUMENTS, "3088260", b"%PDF-"),
        ):
            with self.subTest(notice=notice), tempfile.TemporaryDirectory() as d:
                candidate = {"notice_id": notice, "status": "unreviewed", "source_post_sha256": post, "source_detail_sha256": detail}
                bundle = {"status": "review_required", "approved_for_queue": False, "drafts": [candidate]}
                kwargs = dict(notice=notice, post_sha=post, detail_sha=detail, deadline=deadline, documents=docs)
                data = magic + b"test-only"
                def fetch(url):
                    self.assertEqual(url, m.ALIO + number)
                    return data, url, "application/octet-stream"
                result = m.capture(bundle, Path(d), fetch, self.now(), **kwargs)
                self.assertEqual(result["documents"][0]["sha256"], hashlib.sha256(data).hexdigest())
                self.assertEqual((Path(d) / docs[0][0]).read_bytes(), data)
                self.assertFalse(result["approved_for_queue"])
                self.assertFalse(result["meta_posted"])
                self.assertEqual(result["semantic_review"], "required")
                self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("expired GET"), deadline, **kwargs)["documents"], [])
                candidate["source_detail_sha256"] = "0" * 64
                self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("mismatch GET"), self.now(), **kwargs)["documents"], [])

    def test_correction_html_is_separate_review_evidence(self):
        html = b"<!DOCTYPE html><html><body>official correction listing</body></html>"
        for notice, post, detail, deadline, docs in (
            (m.GYEONGGI_KEAD_NOTICE, m.GYEONGGI_KEAD_POST_SHA,
             m.GYEONGGI_KEAD_DETAIL_SHA, m.GYEONGGI_KEAD_DEADLINE, m.GYEONGGI_KEAD_CORRECTION),
            (m.JEONJU_NOTICE, m.JEONJU_POST_SHA,
             m.JEONJU_DETAIL_SHA, m.JEONJU_DEADLINE, m.JEONJU_CORRECTION),
        ):
            with self.subTest(notice=notice), tempfile.TemporaryDirectory() as d:
                candidate = {"notice_id": notice, "status": "unreviewed",
                             "source_post_sha256": post, "source_detail_sha256": detail}
                bundle = {"status": "review_required", "approved_for_queue": False, "drafts": [candidate]}
                args = dict(notice=notice, post_sha=post, detail_sha=detail,
                            deadline=deadline, documents=docs)
                def fetch(url):
                    self.assertEqual(url, docs[0][2][0])
                    return html, url, "text/html;charset=utf-8"
                result = m.capture(bundle, Path(d), fetch, self.now(), **args)
                self.assertEqual(result["documents"][0]["sha256"], hashlib.sha256(html).hexdigest())
                self.assertEqual((Path(d) / "correction.html").read_bytes(), html)
                self.assertFalse(result["approved_for_queue"])
                self.assertFalse(result["meta_posted"])
                self.assertEqual(result["semantic_review"], "required")
                self.assertFalse(m.review_bytes_valid(html, b"%PDF-", "text/html", "notice.pdf"))
                self.assertFalse(m.review_bytes_valid(html, None, "text/html", "notice.pdf"))
                self.assertFalse(m.review_bytes_valid(html, None, "application/pdf", "correction.html"))
                candidate["source_detail_sha256"] = "0" * 64
                self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("mismatch GET"), self.now(), **args)["documents"], [])

    def test_next_candidates_use_exact_pdf_pins(self):
        for notice, post, detail, deadline, docs, number in (
            (m.KDI_NOTICE, m.KDI_POST_SHA, m.KDI_DETAIL_SHA, m.KDI_DEADLINE, m.KDI_DOCUMENTS, "3089374"),
            (m.PHYSIO_NOTICE, m.PHYSIO_POST_SHA, m.PHYSIO_DETAIL_SHA, m.PHYSIO_DEADLINE, m.PHYSIO_DOCUMENTS, "3089251"),
        ):
            with self.subTest(notice=notice), tempfile.TemporaryDirectory() as d:
                candidate = {"notice_id": notice, "status": "unreviewed", "source_post_sha256": post, "source_detail_sha256": detail}
                bundle = {"status": "review_required", "approved_for_queue": False, "drafts": [candidate]}
                args = dict(notice=notice, post_sha=post, detail_sha=detail, deadline=deadline, documents=docs)
                def fetch(url):
                    self.assertEqual(url, m.ALIO + number)
                    return b"%PDF-test-only", url, "application/pdf"
                result = m.capture(bundle, Path(d), fetch, self.now(), **args)
                self.assertEqual(result["documents"][0]["status"], "raw_bytes_captured_for_review")
                self.assertFalse(result["approved_for_queue"])
                self.assertFalse(result["meta_posted"])
                self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("expired GET"), deadline, **args)["documents"], [])

    def test_four_writer_handoff_pins_are_review_only(self):
        self.assertEqual(set(m.HANDOFF_PINS), {"a307284", "a307410", "a307553", "a307471"})
        for notice, (post, detail, cutoff, docs) in m.HANDOFF_PINS.items():
            with self.subTest(notice=notice), tempfile.TemporaryDirectory() as d:
                candidate = {"notice_id": notice, "status": "unreviewed",
                             "source_post_sha256": post, "source_detail_sha256": detail}
                bundle = {"status": "review_required", "approved_for_queue": False,
                          "drafts": [], "official_source_alternatives": [candidate]}
                kwargs = dict(notice=notice, post_sha=post, detail_sha=detail,
                              deadline=cutoff, documents=docs)
                def fetch(url):
                    self.assertIn(url, docs[0][2])
                    return docs[0][1] + b"fixture", url, "application/octet-stream"
                result = m.capture(bundle, Path(d), fetch, datetime(2026, 12, 4, 12, tzinfo=m.KST), **kwargs)
                self.assertEqual(result["documents"][0]["status"], "raw_bytes_captured_for_review")
                self.assertFalse(result["approved_for_queue"])
                self.assertFalse(result["meta_posted"])
                self.assertEqual(result["semantic_review"], "required")
                self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("expired GET"), cutoff, **kwargs)["documents"], [])
                candidate["source_detail_sha256"] = "0" * 64
                self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("changed GET"), self.now(), **kwargs)["documents"], [])


    def test_taebaek_board_requires_visible_exact_notice_and_remains_unapproved(self):
        nid = "a307410"
        post, detail, cutoff, docs = m.HANDOFF_PINS[nid]
        url, title = m.HANDOFF_BOARDS[nid]
        bundle = {"status": "review_required", "approved_for_queue": False,
                  "drafts": [{"notice_id": nid, "status": "unreviewed",
                              "source_post_sha256": post,
                              "source_detail_sha256": detail}]}
        args = dict(notice=nid, post_sha=post, detail_sha=detail, deadline=cutoff,
                    documents=(("correction.html", None, (url,)),),
                    expected_text_by_file={"correction.html": title})
        now = datetime(2026, 12, 5, 5, tzinfo=m.KST)
        for body, valid in [(title, True), ("오류페이지", False),
                            ("<script>" + title + "</script>", False)]:
            with self.subTest(valid=valid), tempfile.TemporaryDirectory() as d:
                html = ("<!doctype html><html><body>" + body + "</body></html>").encode()
                def fetch(target):
                    self.assertEqual(target, url)
                    return html, target, "text/html;charset=utf-8"
                result = m.capture(bundle, Path(d), fetch, now, **args)
                self.assertEqual(result["documents"][0]["status"],
                                 "raw_bytes_captured_for_review" if valid else "unverified")
                self.assertEqual((Path(d) / "correction.html").exists(), valid)
                self.assertFalse(result["approved_for_queue"])
                self.assertFalse(result["meta_posted"])
                self.assertEqual(result["semantic_review"], "required")
        bundle["drafts"][0]["source_detail_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(m.capture(bundle, Path(d), lambda u: self.fail("changed GET"),
                                       now, **args)["documents"], [])


if __name__ == "__main__":
    unittest.main()
