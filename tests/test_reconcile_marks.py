"""Offline unit tests for reconcile_marks, dedup_key<->SHA-1 correspondence, and claim_hashes."""
import base64
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from gpmc.db_update_parser import _parse_media_item
from gpmc.exceptions import ProtocolError
from gpmc.protocol import Protocol
from gpmc.utils import urlsafe_base64


def _make_raw_item(
    media_key: str,
    *,
    size: int = 1024,
    original: bool = True,
    trash: int | None = 0,
    status: int = 100,
    sha1_bytes: bytes | None = None,
    dedup_str: str | None = None,
    micro_video: bool = False,
) -> dict:
    details: dict = {
        "4": f"{media_key}.jpg",
        "10": size,
        "11": status,
        "35": {"3": 2 if original else 1},
    }
    if trash is None:
        pass  # omitted marker -> not trashed
    elif trash == 0:
        details["16"] = {}
    else:
        details["16"] = {"3": trash}
    if sha1_bytes is not None:
        details["13"] = {"1": sha1_bytes}
    if dedup_str is not None:
        details["21"] = {"1": dedup_str}
    item: dict = {"1": media_key, "2": details}
    if micro_video:
        item["5"] = {"5": {"2": {"4": {"1": 1500, "4": 1080, "5": 1440}}}}
    return item


def _make_sync_page(items: list[dict], token: str = "sync-tok-1") -> dict:
    return {"1": {"2": items, "6": token}}


def _digest_fields(payload: bytes) -> dict:
    return {
        "sha1": hashlib.sha1(payload).hexdigest(),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size": len(payload),
    }


class ReconcileMarksTests(unittest.TestCase):
    def _protocol(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        api = MagicMock()
        api.find_remote_media_by_hash.return_value = None
        return Protocol(SimpleNamespace(api=api, staging=Path(temp.name)))

    def test_dedup_key_corresponds_to_file_sha1_via_field_2_13_1_and_2_21_1(self):
        payload = b"PicHarbor-SHA1-dedup-fixture-2026"
        sha1_bytes = hashlib.sha1(payload).digest()
        sha1_hex = sha1_bytes.hex()
        expected_dedup = urlsafe_base64(base64.b64encode(sha1_bytes).decode())

        self.assertEqual(Protocol.sha1_to_dedup_key(sha1_hex), expected_dedup)
        self.assertEqual(Protocol.sha1_to_dedup_key(sha1_bytes), expected_dedup)

        # Field 2.13.1 (raw SHA-1 bytes)
        parsed_13 = _parse_media_item(_make_raw_item("mk-13", sha1_bytes=sha1_bytes))
        self.assertEqual(parsed_13.dedup_key, expected_dedup)

        # Field 2.21.1 (string dedup key)
        parsed_21 = _parse_media_item(_make_raw_item("mk-21", dedup_str=expected_dedup))
        self.assertEqual(parsed_21.dedup_key, expected_dedup)

    def test_reconcile_five_verdicts_and_present_new_key(self):
        protocol = self._protocol()
        p_present = b"present-photo"
        p_trashed = b"trashed-photo"
        p_downgraded = b"downgraded-photo"
        p_size = b"size-mismatch-photo"
        p_missing = b"missing-photo"
        p_new_via_api = b"rekeyed-via-api"
        p_new_via_dedup = b"rekeyed-via-dedup"

        items = [
            _make_raw_item("k-present", size=len(p_present), original=True, trash=0),
            _make_raw_item("k-trashed", size=len(p_trashed), original=True, trash=1700000000),
            _make_raw_item("k-downgraded", size=len(p_downgraded), original=False, trash=0),
            _make_raw_item("k-size", size=len(p_size) + 99, original=True, trash=0),
            _make_raw_item(
                "k-dedup-new",
                size=len(p_new_via_dedup),
                original=True,
                trash=0,
                sha1_bytes=hashlib.sha1(p_new_via_dedup).digest(),
            ),
        ]
        protocol.api.get_library_state.return_value = _make_sync_page(items)

        def fake_find_by_hash(digest: bytes):
            if digest == hashlib.sha1(p_new_via_api).digest():
                return "k-api-new"
            return None

        protocol.api.find_remote_media_by_hash.side_effect = fake_find_by_hash

        marks = [
            {"id": "m-present", "remote_key": "k-present", **_digest_fields(p_present)},
            {"id": "m-trashed", "remote_key": "k-trashed", **_digest_fields(p_trashed)},
            {"id": "m-downgraded", "remote_key": "k-downgraded", **_digest_fields(p_downgraded)},
            {"id": "m-size", "remote_key": "k-size", **_digest_fields(p_size)},
            {"id": "m-missing", "remote_key": "k-gone", **_digest_fields(p_missing)},
            {"id": "m-new-api", "remote_key": "k-old-api", **_digest_fields(p_new_via_api)},
            {"id": "m-new-dedup", "remote_key": "", **_digest_fields(p_new_via_dedup)},
        ]

        out = protocol.dispatch("reconcile_marks", {"marks": marks})
        by_id = {r["id"]: r for r in out["results"]}

        self.assertEqual(by_id["m-present"], {"id": "m-present", "verdict": "present", "remote_key": "k-present"})
        self.assertEqual(by_id["m-trashed"], {"id": "m-trashed", "verdict": "trashed", "remote_key": "k-trashed"})
        self.assertEqual(by_id["m-downgraded"], {"id": "m-downgraded", "verdict": "downgraded", "remote_key": "k-downgraded"})
        self.assertEqual(by_id["m-size"], {"id": "m-size", "verdict": "size_mismatch", "remote_key": "k-size"})
        self.assertEqual(by_id["m-missing"], {"id": "m-missing", "verdict": "missing", "remote_key": ""})
        self.assertEqual(by_id["m-new-api"], {"id": "m-new-api", "verdict": "present_new_key", "remote_key": "k-api-new"})
        self.assertEqual(by_id["m-new-dedup"], {"id": "m-new-dedup", "verdict": "present_new_key", "remote_key": "k-dedup-new"})

        # Dedup hit must not have triggered find_remote_media_by_hash for p_new_via_dedup
        called_digests = [call.args[0] for call in protocol.api.find_remote_media_by_hash.call_args_list]
        self.assertNotIn(hashlib.sha1(p_new_via_dedup).digest(), called_digests)
        self.assertIn(hashlib.sha1(p_missing).digest(), called_digests)
        self.assertIn(hashlib.sha1(p_new_via_api).digest(), called_digests)

    def test_reconcile_live_photo_pair_motion_checks(self):
        protocol = self._protocol()
        still_ok = b"live-still-ok"
        vid_ok = b"live-vid-ok"
        still_missing_vid = b"live-still-mv"
        vid_missing = b"live-vid-missing"
        still_trashed_vid = b"live-still-tv"
        vid_trashed = b"live-vid-trashed"

        items = [
            _make_raw_item("k-live-ok", size=len(still_ok), original=True, trash=0, micro_video=True),
            _make_raw_item("k-live-mv", size=len(still_missing_vid), original=True, trash=0, micro_video=True),
            _make_raw_item("k-live-tv", size=len(still_trashed_vid), original=True, trash=0, micro_video=True),
            _make_raw_item("k-motion-trashed", size=len(vid_trashed), original=True, trash=1700000123, micro_video=True),
        ]
        protocol.api.get_library_state.return_value = _make_sync_page(items)

        def fake_motion_key(_self, digest: bytes):
            if digest == hashlib.sha1(vid_ok).digest():
                return "k-live-ok"
            if digest == hashlib.sha1(vid_missing).digest():
                return ""
            if digest == hashlib.sha1(vid_trashed).digest():
                return "k-motion-trashed"
            return ""

        marks = [
            {"id": "live-ok", "remote_key": "k-live-ok", **_digest_fields(still_ok), "paired_video": True, "video": _digest_fields(vid_ok)},
            {"id": "live-mv", "remote_key": "k-live-mv", **_digest_fields(still_missing_vid), "paired_video": True, "video": _digest_fields(vid_missing)},
            {"id": "live-tv", "remote_key": "k-live-tv", **_digest_fields(still_trashed_vid), "paired_video": True, "video": _digest_fields(vid_trashed)},
        ]

        with patch("gpmc.live.LiveProtocol.motion_key", fake_motion_key):
            out = protocol.dispatch("reconcile_marks", {"marks": marks})

        by_id = {r["id"]: r for r in out["results"]}
        self.assertEqual(by_id["live-ok"], {"id": "live-ok", "verdict": "present", "remote_key": "k-live-ok"})
        self.assertEqual(by_id["live-mv"], {"id": "live-mv", "verdict": "missing", "remote_key": "", "detail": "motion_missing"})
        self.assertEqual(by_id["live-tv"], {"id": "live-tv", "verdict": "trashed", "remote_key": "k-motion-trashed", "detail": "motion_trashed"})

    def test_reconcile_sync_failure_returns_error_without_verdicts(self):
        protocol = self._protocol()
        protocol.api.get_library_state.side_effect = RuntimeError("network down")
        p = b"some-photo"
        with self.assertRaises(RuntimeError):
            protocol.dispatch("reconcile_marks", {"marks": [{"id": "m1", "remote_key": "k1", **_digest_fields(p)}]})
        self.assertEqual(protocol.snapshot, {})
        self.assertEqual(protocol.dedup_index, {})
        self.assertEqual(protocol.snapshot_at, 0)

    def test_claim_hashes_uses_snapshot_dedup_index_without_per_item_api(self):
        protocol = self._protocol()
        p_cloud = b"already-in-google-photos"
        p_trashed = b"trashed-in-google-photos"
        p_local_only = b"not-yet-uploaded"

        items = [
            _make_raw_item("k-cloud", size=len(p_cloud), original=True, trash=0, sha1_bytes=hashlib.sha1(p_cloud).digest()),
            _make_raw_item("k-trashed", size=len(p_trashed), original=True, trash=1700000001, sha1_bytes=hashlib.sha1(p_trashed).digest()),
        ]
        protocol.api.get_library_state.return_value = _make_sync_page(items)

        sync_out = protocol.dispatch("sync_cloud", {})
        self.assertEqual(sync_out["count"], 2)
        self.assertEqual(sync_out["dedup_count"], 1)  # trashed item excluded

        claim_out = protocol.dispatch("claim_hashes", {
            "hashes": [
                {"id": "a1", "sha1": hashlib.sha1(p_cloud).hexdigest()},
                {"id": "a2", "sha1": hashlib.sha1(p_trashed).hexdigest()},
                {"id": "a3", "sha1": hashlib.sha1(p_local_only).hexdigest()},
            ],
        })
        by_id = {r["id"]: r for r in claim_out["results"]}
        self.assertEqual(by_id["a1"], {"id": "a1", "claimed": True, "remote_key": "k-cloud"})
        self.assertEqual(by_id["a2"], {"id": "a2", "claimed": False, "remote_key": ""})
        self.assertEqual(by_id["a3"], {"id": "a3", "claimed": False, "remote_key": ""})
        protocol.api.find_remote_media_by_hash.assert_not_called()

    def test_reconcile_input_validation(self):
        protocol = self._protocol()
        with self.assertRaisesRegex(ProtocolError, "INVALID_RECONCILE_MARKS"):
            protocol.dispatch("reconcile_marks", {"marks": "bad"})
        with self.assertRaisesRegex(ProtocolError, "INVALID_DIGEST"):
            protocol.dispatch("reconcile_marks", {"marks": [{"id": "x", "remote_key": "", "size": 10}]})
        with self.assertRaisesRegex(ProtocolError, "INVALID_CHECK_POLICY"):
            protocol.dispatch("reconcile_marks", {"marks": [{"id": "x", "remote_key": "k", "size": 10, "paired_video": "yes"}]})


if __name__ == "__main__":
    unittest.main()
