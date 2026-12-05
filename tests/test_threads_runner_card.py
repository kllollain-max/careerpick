import base64
import copy
import hashlib
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scripts.threads_card_review import verify_reviewed_card
from scripts.threads_runner_card import (METHOD, prepare_runner_card, hydrate_runner_card,
                                         inspect_card, identity)
from scripts.threads_writer_queue import QueueValidationError


class RunnerCardTests(unittest.TestCase):
    def setUp(self):
        self.job = {"id":"a123", "org":"검증기관", "title":"건축직", "count":3,
                    "employment":"정규직", "deadline_label":"2026-12-16 17:30",
                    "restriction":"면허 조건 확인"}
        self.data = {}
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name)
        self.env = patch.dict(os.environ, {"GITHUB_REPOSITORY":"kllollain-max/careerpick"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def read(self, path, token):
        if path not in self.data:
            raise urllib.error.HTTPError(path, 404, "missing", {}, None)
        return copy.deepcopy(self.data[path]), "sha"

    def put(self, method, path, token, payload):
        self.assertEqual(method, "PUT")
        self.assertEqual(payload["branch"], "threads-publisher-state")
        self.assertNotIn("sha", payload)
        self.assertNotIn(path, self.data)
        self.data[path] = json.loads(base64.b64decode(payload["content"]))

    def prepare(self):
        proof = prepare_runner_card(self.job, self.root, "token", self.read, self.put)
        return proof, {"v5":{"card_visual_review":proof}}

    def now(self):
        return datetime.now(ZoneInfo("Asia/Seoul"))

    def test_actual_renderer_and_restore_exact_bytes(self):
        proof, review = self.prepare()
        self.assertEqual(proof["review_method"], METHOD)
        self.assertFalse(proof["machine_layout"]["human_visual_review"])
        self.assertTrue(proof["machine_layout"]["exact_rerender_pixels"])
        stored = self.data[identity(self.job, proof)]
        self.assertFalse(stored["automatic_approval"])
        self.assertFalse(stored["meta_posted"])
        for key in ("asset_path", "preview_asset_path"):
            (self.root / proof[key]).unlink()
        self.assertTrue(hydrate_runner_card(self.job, review, self.root, "token", self.read))
        result = verify_reviewed_card(self.job, review, self.root, self.now())
        self.assertEqual(result["visual_review"], "deterministic_layout_and_exact_assets_verified")
        self.assertEqual(result["sha256"], proof["sha256"])

    def test_corrupt_state_or_existing_bytes_cannot_overwrite(self):
        proof, review = self.prepare()
        image = self.root / proof["asset_path"]
        image.unlink()
        bundle = self.data[identity(self.job, proof)]
        bundle["assets"]["jpeg"]["base64"] = base64.b64encode(b"wrong").decode()
        with self.assertRaisesRegex(ValueError, "BUNDLE_DIGEST"):
            hydrate_runner_card(self.job, review, self.root, "token", self.read)
        self.assertFalse(image.exists())
        image.write_bytes(b"do not overwrite")
        with self.assertRaisesRegex(ValueError, "EXISTING_ASSET_MISMATCH"):
            hydrate_runner_card(self.job, review, self.root, "token", self.read)
        self.assertEqual(image.read_bytes(), b"do not overwrite")

    def test_missing_or_unreachable_bundle_refuses_only_that_card(self):
        proof, review = self.prepare()
        for key in ("asset_path", "preview_asset_path"):
            (self.root / proof[key]).unlink()
        errors = [
            (urllib.error.HTTPError("card", 404, "missing", {}, None),
             "RUNNER_CARD_BUNDLE_HTTP_404"),
            (urllib.error.URLError("unreachable"), "RUNNER_CARD_BUNDLE_UNAVAILABLE"),
            (TimeoutError("timeout"), "RUNNER_CARD_BUNDLE_UNAVAILABLE"),
        ]
        for error, reason in errors:
            with self.subTest(reason=reason):
                def unavailable(path, token):
                    raise error
                with self.assertRaisesRegex(ValueError, reason):
                    hydrate_runner_card(self.job, review, self.root, "token", unavailable)
                self.assertFalse((self.root / proof["asset_path"]).exists())
                self.assertFalse((self.root / proof["preview_asset_path"]).exists())
        # A later successful exact read remains eligible for full validation.
        self.assertTrue(hydrate_runner_card(self.job, review, self.root, "token", self.read))
        self.assertEqual(verify_reviewed_card(self.job, review, self.root, self.now())["sha256"],
                         proof["sha256"])

    def test_forged_layout_and_wrong_job_are_rejected(self):
        proof, review = self.prepare()
        changed = copy.deepcopy(review)
        changed["v5"]["card_visual_review"]["machine_layout"]["rendered_fields"]["title"] = "다른 직무"
        with self.assertRaisesRegex(QueueValidationError, "RUNNER_LAYOUT_CHANGED"):
            verify_reviewed_card(self.job, changed, self.root, self.now())
        changed = copy.deepcopy(review)
        changed["v5"]["card_visual_review"]["machine_layout"]["human_visual_review"] = True
        with self.assertRaisesRegex(QueueValidationError, "RUNNER_PROOF_INVALID"):
            verify_reviewed_card(self.job, changed, self.root, self.now())
        with self.assertRaisesRegex(ValueError, "RUNNER_CARD_FACTS"):
            hydrate_runner_card({**self.job,"count":4}, review, self.root, "token", self.read)

    def test_wrong_raster_with_consistent_hashes_is_not_a_verified_card(self):
        from PIL import Image
        from scripts.create_thumbnail import generate_compact_card
        proof, review = self.prepare()
        image, preview = self.root / proof["asset_path"], self.root / proof["preview_asset_path"]
        generate_compact_card({**self.job, "count":4}, image)
        with Image.open(image) as im:
            im.resize((360,360), Image.Resampling.LANCZOS).save(preview)
        proof["sha256"] = hashlib.sha256(image.read_bytes()).hexdigest()
        proof["preview_sha256"] = hashlib.sha256(preview.read_bytes()).hexdigest()
        with self.assertRaisesRegex(QueueValidationError, "RUNNER_LAYOUT_INVALID"):
            verify_reviewed_card(self.job, review, self.root, self.now())

    def test_publisher_installs_card_dependencies_before_staged_cas_and_reservation(self):
        workflow = (Path(__file__).resolve().parents[1] /
                    ".github/workflows/threads_auto.yml").read_text(encoding="utf-8")
        publisher = workflow.split("\n  publish:\n", 1)[1]
        setup = publisher.index("Prepare deterministic card dependencies before staged supply validation")
        bridge = publisher.index("Recover already reviewed staged supply within the existing slot grace")
        reserve = publisher.index("Reserve one job")
        self.assertLess(setup, bridge)
        self.assertLess(bridge, reserve)
        dependencies = publisher[setup:bridge]
        self.assertIn("Pillow>=10,<13", dependencies)
        self.assertIn("fonts-nanum", dependencies)
        self.assertNotIn("continue-on-error: true", dependencies)
