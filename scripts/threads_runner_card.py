"""Deterministic runner card review, not a human visual attestation.

The existing compact renderer must fit every supported glyph at its specified
minimum size. Independently check the actual 360px raster, reproduce the exact
decoded final image from validated job facts, and bind both assets to the facts.
Immutable state bundles are transport only; existing ingest and CAS still decide.
"""
import base64
import hashlib
import json
import os
import re
import tempfile
import urllib.error
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

METHOD = "deterministic_renderer_v1"
KST = ZoneInfo("Asia/Seoul")
MAX_BUNDLE = 900000


def require(ok, code):
    if not ok:
        raise ValueError("RUNNER_CARD_" + code)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def proof_for(review):
    if not isinstance(review, dict):
        return None
    meta = review.get("v5")
    proof = meta.get("card_visual_review") if isinstance(meta, dict) else None
    return proof if isinstance(proof, dict) and proof.get("review_method") == METHOD else None


def identity(job, proof):
    from scripts.threads_card_review import card_facts_sha256, COMPACT_LAYOUT_VERSION
    nid = job.get("id")
    require(isinstance(nid, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,70}", nid), "ID")
    facts = card_facts_sha256(job)
    require(proof.get("facts_sha256") == facts, "FACTS")
    require(proof.get("layout_version") == COMPACT_LAYOUT_VERSION, "LAYOUT")
    for key in ("sha256", "preview_sha256"):
        value = proof.get(key)
        require(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value), "HASH")
    require(proof.get("asset_path") == f"threads-images/{nid}.jpg"
            and proof.get("preview_asset_path") == f"threads-images/{nid}-360.png", "PATH")
    return f"threads/runner-cards/{nid}-{facts}-{proof['sha256']}.json"


def check_proof(job, proof):
    identity(job, proof)
    audit = proof.get("machine_layout")
    require(isinstance(audit, dict) and audit.get("method") == METHOD
            and audit.get("human_visual_review") is False
            and audit.get("exact_rerender_pixels") is True
            and audit.get("exact_preview_pixels") is True
            and audit.get("preview_width") == 360, "AUDIT")
    require(isinstance(audit.get("rendered_fields"), dict), "FIELDS")
    pixels = audit.get("core_dark_pixels")
    require(isinstance(pixels, dict) and set(pixels) ==
            {"title", "employment_count", "org", "deadline"}
            and all(type(n) is int and n >= 12 for n in pixels.values()), "CORE_PIXELS")


def inspect_card(job, image, preview):
    """Perform actual pixel and deterministic field/layout checks, not OCR."""
    from PIL import Image
    from scripts.create_thumbnail import generate_compact_card, verify_thumbnail
    verify_thumbnail(image)
    with Image.open(image) as full, Image.open(preview) as small:
        full.load()
        small.load()
        require(small.format == "PNG" and small.mode == "RGB"
                and small.size == (360, 360) and getattr(small, "n_frames", 1) == 1,
                "PREVIEW_FORMAT")
        require(small.tobytes() == full.resize((360, 360), Image.Resampling.LANCZOS).tobytes(),
                "PREVIEW_PIXELS")
        # Re-render independently from the validated job, not from the submitted
        # image or metadata. Fail closed if font/renderer dependencies differ.
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "expected.jpg"
            layout = generate_compact_card(job, other)
            with Image.open(other) as rendered:
                rendered.load()
                require(rendered.tobytes() == full.tobytes(), "RERENDER_MISMATCH")
        # The fixed compact-card core regions contain no decoration. Verify
        # that each has nontrivial dark foreground at actual preview size.
        boxes = {"title": (70,174,1010,411), "employment_count": (70,420,1010,590),
                 "org": (70,631,1010,761), "deadline": (78,881,1002,951)}
        pixels = {}
        for key, (x0,y0,x1,y1) in boxes.items():
            crop = small.crop((x0//3, y0//3, (x1+2)//3, (y1+2)//3))
            dark = sum(1 for r,g,b in crop.getdata() if (299*r+587*g+114*b) < 120000)
            require(dark >= 12, "EMPTY_CORE_" + key.upper())
            pixels[key] = dark
    return {"method": METHOD, "human_visual_review": False,
            "exact_rerender_pixels": True, "exact_preview_pixels": True,
            "preview_width": 360, "rendered_fields": layout["rendered_fields"],
            "core_dark_pixels": pixels}


def _state_access(token):
    require(token and os.environ.get("GITHUB_REPOSITORY") == "kllollain-max/careerpick",
            "REPOSITORY")


def _safe_path(root, relative):
    root = Path(root).resolve()
    parent = root / "threads-images"
    path = root / relative
    require(path.parent == parent and not parent.is_symlink() and not path.is_symlink(),
            "LOCAL_PATH")
    return path


def _write_exact(path, data):
    if path.exists():
        require(path.is_file() and not path.is_symlink()
                and path.read_bytes() == data, "EXISTING_ASSET_MISMATCH")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    require(not path.parent.is_symlink() and not path.is_symlink(), "LOCAL_PATH")
    try:
        with path.open("xb") as out:
            out.write(data)
    except FileExistsError:
        require(not path.is_symlink() and path.is_file()
                and path.read_bytes() == data, "EXISTING_ASSET_MISMATCH")


def hydrate_runner_card(job, review, root, token=None, read_state=None):
    """Restore missing exact bytes only; never overwrite an existing asset."""
    proof = proof_for(review)
    if proof is None:
        return False
    check_proof(job, proof)
    state_path = identity(job, proof)
    assets = (("jpeg", "asset_path", "sha256", 8_000_000),
              ("preview", "preview_asset_path", "preview_sha256", 2_000_000))
    local = {}
    for kind, path_key, hash_key, limit in assets:
        path = _safe_path(root, proof[path_key])
        local[kind] = path
        if path.exists():
            require(path.is_file() and 0 < path.stat().st_size <= limit
                    and digest(path.read_bytes()) == proof[hash_key], "EXISTING_ASSET_MISMATCH")
    if all(p.exists() for p in local.values()):
        return True
    token = token or os.environ.get("THREADS_CLAIM_TOKEN")
    _state_access(token)
    if read_state is None:
        from scripts.threads_queue_bridge import read as read_state
    # A missing/unreachable individual card must refuse that candidate, not
    # abort the entire ingest/forecast/CAS plan. Existing callers isolate
    # ValueError; no bytes are restored and no approval is inferred here.
    try:
        bundle, _ = read_state(state_path, token)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"RUNNER_CARD_BUNDLE_HTTP_{exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise ValueError("RUNNER_CARD_BUNDLE_UNAVAILABLE") from exc
    require(isinstance(bundle, dict) and bundle.get("schema_version") == 1
            and bundle.get("method") == METHOD and bundle.get("image_job") == job
            and bundle.get("facts_sha256") == proof["facts_sha256"]
            and bundle.get("automatic_approval") is False and bundle.get("meta_posted") is False
            and isinstance(bundle.get("assets"), dict), "BUNDLE")
    decoded = {}
    for kind, _, hash_key, limit in assets:
        item = bundle["assets"].get(kind)
        require(isinstance(item, dict) and item.get("sha256") == proof[hash_key]
                and isinstance(item.get("base64"), str)
                and len(item["base64"]) <= MAX_BUNDLE, "BUNDLE_ASSET")
        raw = base64.b64decode(item["base64"], validate=True)
        require(0 < len(raw) <= limit and digest(raw) == proof[hash_key], "BUNDLE_DIGEST")
        decoded[kind] = raw
    for kind, raw in decoded.items():
        _write_exact(local[kind], raw)
    return True


def prepare_runner_card(job, root, token, read_state=None, request_state=None):
    """Generate and verify exact card bytes, then create/read back state bundle."""
    from PIL import Image
    from scripts.create_thumbnail import generate_compact_card, COMPACT_LAYOUT_VERSION
    from scripts.threads_card_review import card_facts_sha256, verify_reviewed_card
    _state_access(token)
    if read_state is None or request_state is None:
        from scripts.threads_queue_bridge import read, request
        read_state = read_state or read
        request_state = request_state or request
    nid = job.get("id")
    require(isinstance(nid, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,70}", nid), "ID")
    with tempfile.TemporaryDirectory() as tmp:
        image, preview = Path(tmp)/"card.jpg", Path(tmp)/"card.png"
        generate_compact_card(job, image)
        with Image.open(image) as im:
            im.resize((360,360), Image.Resampling.LANCZOS).save(preview)
        audit = inspect_card(job, image, preview)
        jpeg, png = image.read_bytes(), preview.read_bytes()
    proof = {"status": "passed", "review_method": METHOD, "reviewed_width": 360,
             "reviewed_at": datetime.now(KST).isoformat(), "layout_version": COMPACT_LAYOUT_VERSION,
             "facts_sha256": card_facts_sha256(job), "asset_path": f"threads-images/{nid}.jpg",
             "preview_asset_path": f"threads-images/{nid}-360.png",
             "sha256": digest(jpeg), "preview_sha256": digest(png), "machine_layout": audit}
    check_proof(job, proof)
    path = identity(job, proof)
    bundle = {"schema_version": 1, "method": METHOD, "image_job": job,
              "facts_sha256": proof["facts_sha256"], "automatic_approval": False,
              "meta_posted": False, "assets": {
                  "jpeg": {"sha256": proof["sha256"], "base64": base64.b64encode(jpeg).decode("ascii")},
                  "preview": {"sha256": proof["preview_sha256"], "base64": base64.b64encode(png).decode("ascii")}}}
    raw = (json.dumps(bundle, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    require(len(raw) <= MAX_BUNDLE, "BUNDLE_SIZE")
    try:
        observed, _ = read_state(path, token)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        try:
            request_state("PUT", path, token, {"branch": "threads-publisher-state",
                "message": "Preserve verified deterministic Threads card bytes [skip ci]",
                "content": base64.b64encode(raw).decode("ascii")})
        except urllib.error.HTTPError as conflict:
            if conflict.code not in (409, 422):
                raise
        observed, _ = read_state(path, token)
    require(observed == bundle, "READBACK_MISMATCH")
    review = {"v5": {"card_visual_review": proof}}
    hydrate_runner_card(job, review, root, token, read_state)
    verify_reviewed_card(job, review, root, datetime.now(KST))
    return proof


def verify_runner_card_if_present(job, review, root, now):
    """Full production verification before accepting an automatic card into state."""
    if proof_for(review) is None:
        return
    from scripts.threads_card_review import verify_reviewed_card
    hydrate_runner_card(job, review, root)
    verify_reviewed_card(job, review, root, now)
