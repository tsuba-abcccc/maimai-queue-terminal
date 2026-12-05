import copy
import os
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Barrier
from unittest.mock import MagicMock, patch
from urllib.parse import urlsplit
from uuid import UUID

import json

from cryptography.hazmat.primitives.asymmetric import ec

import webpush
from app import (
    BOT_UNAVAILABLE_NOTICE,
    MOBILE_NOT_OFFERED_NOTICE,
    MOBILE_SEARCH_LIMITER,
    ON_SITE_CODE_SESSION_LIMITER,
    SERVER_VERSION,
    TERMINAL_UPDATE_NOT_OFFERED_NOTICE,
    TERMINAL_UPDATE_OFFERED_NOTICE,
    ValidationError,
    compact_middle_dots,
    create_app,
    fetch_published_release,
    first_usage_of_each_day,
    initialize_database,
    normalize_avatar_upload,
    on_site_code_key,
    on_site_code_signature,
)
from test_webpush import decrypt_message, verify_vapid_token

# What a terminal from 2026-11-26 on declares in supported_queue_operations.
CURRENT_TERMINAL_QUEUE_OPERATIONS = [
    "JOIN_QUEUE",
    "DEFER_ONE_ROUND",
    "CANCEL_DEFER_ONE_ROUND",
    "TEMPORARILY_LEAVE",
    "CANCEL_TEMPORARY_LEAVE",
    "SKIP_ONE_TURN",
    "CANCEL_SKIP_ONE_TURN",
    "TRANSFER_MACHINE",
    "CHANGE_PLAY_PREFERENCE",
    "LEAVE_QUEUE",
    "CHECK_IN",
    "CREATE_REGISTRATION",
    "REORDER_QUEUE",
    "SET_PAIRED_MACHINE_QUEUEING",
    "SET_ALLOWS_PASSING",
]
# And from 2026-11-28 on: 与朋友共同游玩 and 修改登记昵称 from the website.
ACCOUNT_OPERATION_TERMINAL_QUEUE_OPERATIONS = CURRENT_TERMINAL_QUEUE_OPERATIONS + [
    "CREATE_FIXED_PAIR",
    "RENAME_REGISTRATION",
]


class QueueStatusApiTest(unittest.TestCase):
    profile_id = "00000000-0000-0000-0000-000000000901"
    sync_token = "s" * 32
    bot_token = "b" * 32
    management_token = "m" * 32

    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = str(Path(self.temporary_directory.name) / "queue.db")
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE_PATH": self.database_path,
                "SYNC_TOKEN": self.sync_token,
                "BOT_TOKEN": self.bot_token,
                "MANAGEMENT_TOKEN": self.management_token,
                "ALLOWED_DEVICE_ID": "terminal-1",
                "CORS_ORIGIN": "https://queue.example.test",
                "PUBLIC_SITE_URL": "https://queue.example.test/queue-status",
                "ONLINE_TIMEOUT_SECONDS": 90,
                "EVENT_RECIPIENT_RETENTION_SECONDS": 30 * 24 * 60 * 60,
                # Never the real site directory, update manifest or GitHub in tests.
                "SITE_ROOT": str(Path(self.temporary_directory.name) / "site"),
                "TERMINAL_UPDATE_MANIFEST": str(
                    Path(self.temporary_directory.name) / "terminal-update.json"
                ),
                "MOBILE_UPDATE_MANIFEST": str(
                    Path(self.temporary_directory.name) / "mobile-update.json"
                ),
                "RELEASE_CHECK_ENABLED": False,
            }
        )
        self.client = self.app.test_client()
        self.headers = {
            "Authorization": f"Bearer {self.sync_token}",
            "X-Device-ID": "terminal-1",
            "X-Queue-Schema-Version": "1",
        }
        self.bot_headers = {"Authorization": f"Bearer {self.bot_token}"}
        self.management_headers = {
            "Authorization": f"Bearer {self.management_token}"
        }

    def test_middle_dot_compaction_does_not_consume_line_breaks(self):
        self.assertEqual("甲·乙\n丙·丁", compact_middle_dots("甲 · 乙\n丙 \u3000·\u00a0丁"))
        self.assertEqual("甲\n·乙", compact_middle_dots("甲\n · 乙"))
        self.assertEqual("甲·\n乙", compact_middle_dots("甲 ·\n乙"))

    def schema_eight_terminal_headers(self):
        installation = self.client.get(
            "/api/queue-terminal/installation", headers=self.headers
        ).get_json()
        return {
            **self.headers,
            "X-Queue-Schema-Version": "8",
            "X-Queue-Venue-ID": installation["venue"]["id"],
        }

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_requires_terminal_authentication(self):
        response = self.client.post("/api/queue-status", json=self.snapshot())

        self.assertEqual(401, response.status_code)

    def test_terminal_installation_registration_is_idempotent_and_rename_keeps_id(self):
        initial = self.client.post(
            "/api/queue-terminal/installation",
            json={"venue_name": "初始机厅", "terminal_name": "入口终端"},
            headers=self.headers,
        )
        repeated = self.client.post(
            "/api/queue-terminal/installation",
            json={"venue_name": "初始机厅", "terminal_name": "入口终端"},
            headers=self.headers,
        )
        renamed = self.client.post(
            "/api/queue-terminal/installation",
            json={
                "venue_id": initial.get_json()["venue"]["id"],
                "venue_name": "更名后的机厅",
                "terminal_name": "服务台终端",
            },
            headers=self.headers,
        )

        self.assertEqual(200, initial.status_code)
        self.assertEqual(200, repeated.status_code)
        self.assertEqual(200, renamed.status_code)
        initial_payload = initial.get_json()
        self.assertEqual(initial_payload["venue"]["id"], repeated.get_json()["venue"]["id"])
        self.assertEqual(initial_payload["venue"]["code"], repeated.get_json()["venue"]["code"])
        self.assertEqual(initial_payload["venue"]["id"], renamed.get_json()["venue"]["id"])
        self.assertEqual(initial_payload["venue"]["code"], renamed.get_json()["venue"]["code"])
        self.assertEqual("更名后的机厅", renamed.get_json()["venue"]["name"])
        self.assertEqual("服务台终端", renamed.get_json()["terminal"]["name"])

    def test_terminal_installation_rejects_a_different_expected_venue(self):
        response = self.client.post(
            "/api/queue-terminal/installation",
            json={
                "venue_id": "00000000-0000-0000-0000-000000000099",
                "venue_name": "错误机厅",
                "terminal_name": "现场终端",
            },
            headers=self.headers,
        )

        self.assertEqual(409, response.status_code)
        self.assertEqual("VENUE_MISMATCH", response.get_json()["code"])
        fetched = self.client.get(
            "/api/queue-terminal/installation", headers=self.headers
        ).get_json()
        self.assertNotEqual("错误机厅", fetched["venue"]["name"])

    def test_venue_business_hours_are_bound_to_the_venue_and_require_schema_eight_identity(self):
        headers = self.schema_eight_terminal_headers()
        initial = self.client.get(
            "/api/queue-terminal/venue-settings", headers=headers
        )
        self.assertEqual(200, initial.status_code)
        self.assertIsNone(initial.get_json()["business_hours"])

        settings = {
            "enabled": True,
            "use_weekly_schedule": True,
            "default_hours": {"opening_minutes": 600, "closing_minutes": 1320},
            "weekly_hours": {
                day: {"opening_minutes": 660, "closing_minutes": 1260}
                for day in (
                    "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY",
                    "FRIDAY", "SATURDAY", "SUNDAY",
                )
            },
        }
        updated = self.client.put(
            "/api/queue-terminal/venue-settings",
            json={"business_hours": settings},
            headers=headers,
        )
        self.assertEqual(200, updated.status_code)
        self.assertEqual(settings, updated.get_json()["business_hours"])

        fetched = self.client.get(
            "/api/queue-terminal/venue-settings", headers=headers
        )
        self.assertEqual(settings, fetched.get_json()["business_hours"])

        missing_venue = {
            key: value for key, value in headers.items() if key != "X-Queue-Venue-ID"
        }
        rejected = self.client.get(
            "/api/queue-terminal/venue-settings", headers=missing_venue
        )
        self.assertEqual(409, rejected.status_code)
        self.assertEqual("VENUE_ID_REQUIRED", rejected.get_json()["code"])

    def synced_venue_settings(self, **changes):
        """Settings as a terminal keeps them on the server, for two machines in one group."""
        snapshot, _ = self.management_pair_settings_snapshot()
        body = self.management_terminal_settings_body(
            snapshot, "00000000-0000-0000-0000-000000000801"
        )
        settings = {
            "format": 1,
            "queue_rules": {
                "allow_defer_one_round": True,
                "allow_temporary_leave": False,
                "allow_online_registration": True,
            },
            "show_common_play_preview": True,
            "onebot_sync_enabled": False,
            "machine_groups": body["machine_groups"],
            "default_machine_group_id": body["default_machine_group_id"],
            "machines": body["machines"],
            "paired_machine_queue_settings": {
                "enabled": True,
                "pairs": [[body["machines"][name]["stable_id"] for name in ("A", "B")]],
            },
            "size_level": 3,
        }
        settings.update(changes)
        return settings

    def put_synced_settings(self, settings, expected_revision, headers=None, confirmed=False):
        return self.client.put(
            "/api/queue-terminal/synced-settings",
            json={
                "expected_revision": expected_revision,
                "settings": settings,
                "confirmed": confirmed,
            },
            headers=headers or self.schema_eight_terminal_headers(),
        )

    def synced_settings_history(self):
        connection = sqlite3.connect(self.database_path)
        try:
            return connection.execute(
                "SELECT revision, settings_json, replaced_by_terminal_id"
                " FROM venue_synced_settings_history ORDER BY id"
            ).fetchall()
        finally:
            connection.close()

    def test_a_replaced_terminal_gets_the_settings_of_the_venue_back(self):
        self.publish(self.remote_ready_snapshot())
        headers = self.schema_eight_terminal_headers()
        empty = self.client.get("/api/queue-terminal/synced-settings", headers=headers)
        self.assertEqual(200, empty.status_code, empty.get_json())
        self.assertIsNone(empty.get_json()["kept"])

        settings = self.synced_venue_settings()
        saved = self.put_synced_settings(settings, 0)
        self.assertEqual(200, saved.status_code, saved.get_json())
        self.assertEqual(1, saved.get_json()["kept"]["revision"])

        # A replaced or reset terminal has a new id and reads the same settings.
        self.app.config["ALLOWED_DEVICE_ID"] = ""
        read = self.client.get(
            "/api/queue-terminal/synced-settings", headers={**headers, "X-Device-ID": "terminal-2"}
        ).get_json()["kept"]
        self.assertEqual("terminal-1", read["terminal_id"])
        for key in ("queue_rules", "paired_machine_queue_settings", "size_level", "machines"):
            self.assertEqual(settings[key], read["settings"][key], key)

    def test_settings_changed_elsewhere_are_not_overwritten(self):
        self.publish(self.remote_ready_snapshot())
        first = self.synced_venue_settings()
        self.assertEqual(200, self.put_synced_settings(first, 0).status_code)
        second = self.synced_venue_settings(show_common_play_preview=False)
        self.assertEqual(2, self.put_synced_settings(second, 1).get_json()["kept"]["revision"])
        late = self.put_synced_settings(self.synced_venue_settings(onebot_sync_enabled=True), 1)
        self.assertEqual(409, late.status_code)
        self.assertEqual("SETTINGS_CHANGED", late.get_json()["code"])
        self.assertEqual(2, late.get_json()["kept"]["revision"])
        self.assertIs(False, late.get_json()["kept"]["settings"]["show_common_play_preview"])
        # The same settings again are no change, whatever number the terminal knew.
        again = self.put_synced_settings(second, 0)
        self.assertEqual(200, again.status_code)
        self.assertEqual(2, again.get_json()["kept"]["revision"])

    def test_synced_settings_take_nothing_that_is_not_one_of_the_settings(self):
        self.publish(self.remote_ready_snapshot())
        headers = self.schema_eight_terminal_headers()
        for settings in (
            self.synced_venue_settings(queue_sync_token="x" * 32),
            self.synced_venue_settings(queue_rules={"allow_defer_one_round": True}),
            self.synced_venue_settings(show_common_play_preview="yes"),
            self.synced_venue_settings(size_level=-1),
            {key: value for key, value in self.synced_venue_settings().items() if key != "machines"},
            "text",
        ):
            self.assertEqual(400, self.put_synced_settings(settings, 0).status_code, settings)
        newer = self.put_synced_settings(self.synced_venue_settings(format=2), 0)
        self.assertEqual(400, newer.status_code)
        self.assertEqual("UNSUPPORTED_SETTINGS", newer.get_json()["code"])
        self.assertEqual(
            401, self.client.get("/api/queue-terminal/synced-settings").status_code
        )
        wrong_venue = {**headers, "X-Queue-Venue-ID": "00000000-0000-0000-0000-000000000999"}
        self.assertEqual(
            409,
            self.client.get("/api/queue-terminal/synced-settings", headers=wrong_venue).status_code,
        )
        test_mode = self.put_synced_settings(
            self.synced_venue_settings(), 0, headers={**headers, "X-Queue-Sync-Mode": "test"}
        )
        self.assertEqual(409, test_mode.status_code)
        self.assertEqual("TEST_DATA", test_mode.get_json()["code"])
        read = self.client.get("/api/queue-terminal/synced-settings", headers=headers).get_json()
        self.assertIsNone(read["kept"])

    def test_settings_that_can_no_longer_be_read_are_replaced_only_when_confirmed(self):
        self.publish(self.remote_ready_snapshot())
        self.put_synced_settings(self.synced_venue_settings(), 0)
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute("UPDATE venue_synced_settings SET settings_json = '{}'")
            connection.commit()
        finally:
            connection.close()
        read = self.client.get(
            "/api/queue-terminal/synced-settings", headers=self.schema_eight_terminal_headers()
        ).get_json()["kept"]
        self.assertEqual(1, read["revision"])
        self.assertIsNone(read["settings"])
        # Replaced only when someone confirmed it, and kept as it was even then.
        refused = self.put_synced_settings(self.synced_venue_settings(), 1)
        self.assertEqual(409, refused.status_code)
        self.assertEqual("SETTINGS_UNREADABLE", refused.get_json()["code"])
        self.assertEqual([], self.synced_settings_history())
        replaced = self.put_synced_settings(self.synced_venue_settings(), 1, confirmed=True)
        self.assertEqual(200, replaced.status_code)
        self.assertEqual(2, replaced.get_json()["kept"]["revision"])
        self.assertEqual([(1, "{}", "terminal-1")], self.synced_settings_history())

    def test_only_the_terminal_whose_queue_is_official_may_save_the_settings(self):
        before = self.put_synced_settings(self.synced_venue_settings(), 0)
        self.assertEqual("NOT_SYNCING_TERMINAL", before.get_json()["code"])
        self.publish(self.remote_ready_snapshot())
        self.assertEqual(200, self.put_synced_settings(self.synced_venue_settings(), 0).status_code)

        self.app.config["ALLOWED_DEVICE_ID"] = ""
        headers = {**self.schema_eight_terminal_headers(), "X-Device-ID": "terminal-2"}
        other = self.put_synced_settings(
            self.synced_venue_settings(size_level=5), 1, headers=headers, confirmed=True
        )
        self.assertEqual(409, other.status_code)
        self.assertEqual("NOT_SYNCING_TERMINAL", other.get_json()["code"])
        # It may read them, and the same settings again are no change.
        read = self.client.get("/api/queue-terminal/synced-settings", headers=headers)
        self.assertEqual(1, read.get_json()["kept"]["revision"])
        self.assertEqual(
            200,
            self.put_synced_settings(self.synced_venue_settings(), 1, headers=headers).status_code,
        )
        self.assertEqual([], self.synced_settings_history())

    def test_a_terminal_in_test_sync_cannot_touch_the_settings(self):
        self.publish(self.remote_ready_snapshot())
        self.assertEqual(200, self.put_synced_settings(self.synced_venue_settings(), 0).status_code)
        started = self.client.post(
            "/api/queue-status",
            json=self.remote_ready_snapshot(revision=9),
            headers={**self.headers, "X-Queue-Sync-Mode": "test"},
        )
        self.assertEqual(204, started.status_code, started.get_json())
        self.put_synced_settings(self.synced_venue_settings(size_level=1), 1, confirmed=True)
        connection = sqlite3.connect(self.database_path)
        try:
            kept = connection.execute(
                "SELECT revision, settings_json FROM venue_synced_settings"
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(1, kept[0])
        self.assertNotEqual(1, json.loads(kept[1])["size_level"])

    def test_every_replaced_version_is_kept(self):
        self.publish(self.remote_ready_snapshot())
        with patch("app.MAX_SYNCED_SETTINGS_HISTORY", 3):
            for level in range(6):
                answer = self.put_synced_settings(
                    self.synced_venue_settings(size_level=level), level
                )
                self.assertEqual(200, answer.status_code, answer.get_json())
            history = self.synced_settings_history()
        self.assertEqual([3, 4, 5], [revision for revision, _, _ in history])
        self.assertEqual([2, 3, 4], [json.loads(text)["size_level"] for _, text, _ in history])

    def test_player_account_binding_profile_update_and_password_change(self):
        snapshot = self.remote_ready_snapshot()
        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )

        self.assertEqual(204, published.status_code)
        self.assertEqual(201, binding.status_code)
        token = binding.get_json()["binding_token"]
        completed = self.client.post(
            f"/api/player-account/bindings/{token}/complete",
            json={"password": "first-password"},
        )
        self.assertEqual(201, completed.status_code)
        bound_profile = completed.get_json()["account"]["profile"]
        self.assertTrue(bound_profile["web_account_bound"])
        self.assertFalse(bound_profile["terminal_editing_allowed"])
        self.assertEqual("PUBLIC_WEBSITE", bound_profile["qq_visibility"])

        csrf_cookie = self.client.get_cookie("maimai_q_session_csrf")
        self.assertIsNotNone(csrf_cookie)
        csrf_headers = {"X-CSRF-Token": csrf_cookie.value}
        updated = self.client.patch(
            "/api/player-account/profile",
            json={
                "expected_profile_revision": bound_profile["profile_revision"],
                "nickname": "网页昵称",
                "terminal_editing_allowed": True,
            },
            headers=csrf_headers,
        )
        self.assertEqual(200, updated.status_code)
        self.assertEqual("网页昵称", updated.get_json()["account"]["profile"]["nickname"])
        self.assertTrue(
            updated.get_json()["account"]["profile"]["terminal_editing_allowed"]
        )

        changed_password = self.client.post(
            "/api/player-account/password",
            json={
                "current_password": "first-password",
                "new_password": "second-password",
                "new_password_confirmation": "second-password",
            },
            headers=csrf_headers,
        )
        self.assertEqual(200, changed_password.status_code)

        fresh_client = self.app.test_client()
        old_login = fresh_client.post(
            "/api/player-account/login",
            json={"qq": "12345678", "password": "first-password"},
        )
        new_login = fresh_client.post(
            "/api/player-account/login",
            json={"qq": "12345678", "password": "second-password"},
        )
        self.assertEqual(401, old_login.status_code)
        self.assertEqual(200, new_login.status_code)

        queued_snapshot = self.remote_ready_snapshot(
            revision=5, with_registration=True
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=queued_snapshot, headers=self.headers
            ).status_code,
        )
        fresh_csrf = fresh_client.get_cookie("maimai_q_session_csrf")
        qq_updated = fresh_client.patch(
            "/api/player-account/profile",
            json={
                "expected_profile_revision": new_login.get_json()["account"]["profile"][
                    "profile_revision"
                ],
                "qq_number": "87654321",
                "current_password": "second-password",
            },
            headers={"X-CSRF-Token": fresh_csrf.value},
        )
        self.assertEqual(200, qq_updated.status_code)
        self.assertEqual(
            "87654321", qq_updated.get_json()["account"]["profile"]["qq_number"]
        )

        old_qq_queue = self.client.post(
            "/api/queue-bot/players",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()["players"]
        new_qq_queue = self.client.post(
            "/api/queue-bot/players",
            json={"qq": "87654321"},
            headers=self.bot_headers,
        ).get_json()["players"]
        self.assertEqual([], old_qq_queue)
        self.assertEqual(1, len(new_qq_queue))
        self.assertEqual(self.profile_id, new_qq_queue[0]["profile_id"])

        # A current profile row is authoritative even if a legacy or damaged
        # profile no longer has a QQ. Do not expose its active registration
        # through the old queue-contact fallback.
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE player_profile SET qq_number = NULL WHERE profile_id = ?",
                (self.profile_id,),
            )
            connection.commit()
        finally:
            connection.close()
        self.assertEqual(
            [],
            self.client.post(
                "/api/queue-bot/players",
                json={"qq": "12345678"},
                headers=self.bot_headers,
            ).get_json()["players"],
        )
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE player_profile SET qq_number = ? WHERE profile_id = ?",
                ("87654321", self.profile_id),
            )
            connection.commit()
        finally:
            connection.close()

        queue_response = fresh_client.get("/api/player-account/queue")
        self.assertEqual(200, queue_response.status_code)
        queue_payload = queue_response.get_json()
        self.assertEqual(1, len(queue_payload["registrations"]))
        registration = queue_payload["registrations"][0]
        queue = queue_payload["queue"]
        command_payload = {
            "request_id": "00000000-0000-0000-0000-000000000777",
            "operation": "DEFER_ONE_ROUND",
            "expected_queue_id": queue["queue_id"],
            "expected_registration_id": registration["registration_id"],
            "expected_machine_id": registration["machine_id"],
            "expected_position": registration["position"],
            "expected_fixed_pair_id": registration["fixed_pair_id"],
            "expected_absence_status": "NONE",
            "expected_temporary_away_skipped_turns": 0,
            "expected_pending_check_in": False,
            "expected_machine_configuration_revision": queue[
                "machine_configuration_revision"
            ],
            "expected_machine_stable_id": registration["machine_stable_id"],
        }
        command = fresh_client.post(
            "/api/player-account/queue-commands",
            json=command_payload,
            headers={"X-CSRF-Token": fresh_csrf.value},
        )
        forged = fresh_client.post(
            "/api/player-account/queue-commands",
            json={**command_payload, "actor_qq": "87654321"},
            headers={"X-CSRF-Token": fresh_csrf.value},
        )
        self.assertEqual(202, command.status_code)
        self.assertEqual("87654321", command.get_json()["payload"]["actor_qq"])
        self.assertTrue(command.get_json()["payload"]["profile_identity_verified"])
        self.assertEqual(400, forged.status_code)

        command_status = fresh_client.get(
            f"/api/queue-online/commands/{command_payload['request_id']}"
        )
        anonymous_status = self.app.test_client().get(
            f"/api/queue-online/commands/{command_payload['request_id']}"
        )
        self.assertEqual(200, command_status.status_code)
        self.assertEqual("PENDING", command_status.get_json()["status"])
        self.assertEqual(404, anonymous_status.status_code)

    def test_player_account_login_lookup_returns_only_binding_state(self):
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        unbound = self.client.post(
            "/api/player-account/login-lookup",
            json={"qq": "12345678"},
        )
        self.assertEqual(200, unbound.status_code)
        # The QQ is on a local player profile only (maintainer, 2026-11-29: “QQ 仅绑定了本地玩家资料”).
        self.assertEqual({"ok": True, "bound": False, "state": "PROFILE"}, unbound.get_json())
        nobody = self.client.post(
            "/api/player-account/login-lookup",
            json={"qq": "99999999"},
        )
        self.assertEqual({"ok": True, "bound": False, "state": "NONE"}, nobody.get_json())

        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        self.assertEqual(
            201,
            self.client.post(
                f"/api/player-account/bindings/{binding['binding_token']}/complete",
                json={"password": "lookup-password"},
            ).status_code,
        )
        bound = self.client.post(
            "/api/player-account/login-lookup",
            json={"qq": "12345678"},
        )
        self.assertEqual(200, bound.status_code)
        self.assertEqual({"ok": True, "bound": True, "state": "ACCOUNT"}, bound.get_json())
        self.assertEqual(
            400,
            self.client.post(
                "/api/player-account/login-lookup",
                json={"qq": "1234", "extra": "ignored"},
            ).status_code,
        )

    def test_player_account_login_lookup_has_a_separate_request_budget(self):
        self.app.config["PLAYER_AUTH_LOOKUP_LIMIT_REQUESTS"] = 3
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        for _ in range(3):
            response = self.client.post(
                "/api/player-account/login-lookup",
                json={"qq": "12345678"},
            )
            self.assertEqual(200, response.status_code)

        limited = self.client.post(
            "/api/player-account/login-lookup",
            json={"qq": "12345678"},
        )
        self.assertEqual(429, limited.status_code)
        self.assertEqual("AUTH_RATE_LIMITED", limited.get_json()["code"])

        # Lookup throttling must not consume the password-login failure budget
        # or make a later valid login impossible.
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        self.assertEqual(
            201,
            self.client.post(
                f"/api/player-account/bindings/{binding['binding_token']}/complete",
                json={"password": "lookup-budget-password"},
            ).status_code,
        )
        login = self.app.test_client().post(
            "/api/player-account/login",
            json={"qq": "12345678", "password": "lookup-budget-password"},
        )
        self.assertEqual(200, login.status_code, login.get_json())

    # The player app (移动端) signs in with a token in the Authorization header (2026-11-28).

    def bind_web_account(self, password="app-password"):
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=self.remote_ready_snapshot(), headers=self.headers
            ).status_code,
        )
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        completed = self.client.post(
            f"/api/player-account/bindings/{binding['binding_token']}/complete",
            json={"password": password},
        )
        self.assertEqual(201, completed.status_code, completed.get_json())
        return completed.get_json()["account"]

    def mobile_login(self, password="app-password"):
        app_client = self.app.test_client()
        response = app_client.post(
            "/api/player-account/login",
            json={"qq": "12345678", "password": password, "client": "MOBILE"},
        )
        self.assertEqual(200, response.status_code, response.get_json())
        return response

    def session_row(self, account_id, client):
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        try:
            return connection.execute(
                "SELECT * FROM player_web_session WHERE account_id = ? AND client = ?",
                (account_id, client),
            ).fetchone()
        finally:
            connection.close()

    def test_mobile_login_answers_with_a_token_instead_of_cookies(self):
        self.bind_web_account()
        before = int(time.time())
        login = self.mobile_login()
        payload = login.get_json()
        token = payload["session_token"]
        bearer = {"Authorization": f"Bearer {token}"}

        self.assertNotIn("csrf_token", payload)
        self.assertEqual([], login.headers.getlist("Set-Cookie"))
        self.assertGreaterEqual(payload["session_expires_at"], before + 7776000)
        current = self.app.test_client().get("/api/player-account", headers=bearer)
        self.assertEqual(200, current.status_code, current.get_json())
        self.assertIsNone(current.get_json()["csrf_token"])
        self.assertEqual("12345678", current.get_json()["account"]["profile"]["qq_number"])

        # The app's token is not accepted as a cookie, nor the website's as a bearer token.
        as_cookie = self.app.test_client()
        as_cookie.set_cookie("maimai_q_session", token)
        self.assertEqual(401, as_cookie.get("/api/player-account").status_code)
        web_token = self.client.get_cookie("maimai_q_session").value
        self.assertEqual(
            401,
            self.app.test_client().get(
                "/api/player-account", headers={"Authorization": f"Bearer {web_token}"}
            ).status_code,
        )

        unknown_client = self.app.test_client().post(
            "/api/player-account/login",
            json={"qq": "12345678", "password": "app-password", "client": "TV"},
        )
        self.assertEqual(400, unknown_client.status_code)
        self.assertEqual("INVALID_SESSION_CLIENT", unknown_client.get_json()["code"])

    def test_mobile_session_writes_without_csrf_and_signs_out(self):
        account = self.bind_web_account()
        bearer = {"Authorization": f"Bearer {self.mobile_login().get_json()['session_token']}"}
        app_client = self.app.test_client()

        updated = app_client.patch(
            "/api/player-account/profile",
            json={
                "expected_profile_revision": account["profile"]["profile_revision"],
                "notify_machine_status": False,
            },
            headers=bearer,
        )
        self.assertEqual(200, updated.status_code, updated.get_json())
        # The website still needs its CSRF token.
        web_without_csrf = self.client.patch(
            "/api/player-account/profile",
            json={
                "expected_profile_revision": updated.get_json()["account"]["profile"][
                    "profile_revision"
                ],
                "notify_machine_status": True,
            },
        )
        self.assertEqual(403, web_without_csrf.status_code)

        signed_out = app_client.post("/api/player-account/logout", headers=bearer)
        self.assertEqual(200, signed_out.status_code)
        self.assertEqual(401, app_client.get("/api/player-account", headers=bearer).status_code)
        # Signing the app out leaves the website signed in.
        self.assertEqual(200, self.client.get("/api/player-account").status_code)

    def test_mobile_session_end_moves_forward_with_use_and_the_website_end_does_not(self):
        with patch("app.time.time", return_value=3_000_000):
            account = self.bind_web_account()
            token = self.mobile_login().get_json()["session_token"]
        account_id = account["account_id"]
        self.assertEqual(3_000_000 + 7776000, self.session_row(account_id, "MOBILE")["expires_at"])
        web_end = self.session_row(account_id, "WEB")["expires_at"]

        with patch("app.time.time", return_value=3_000_000 + 86_400):
            self.assertEqual(
                200,
                self.app.test_client().get(
                    "/api/player-account", headers={"Authorization": f"Bearer {token}"}
                ).status_code,
            )
            self.assertEqual(200, self.client.get("/api/player-account").status_code)

        self.assertEqual(
            3_000_000 + 86_400 + 7776000, self.session_row(account_id, "MOBILE")["expires_at"]
        )
        self.assertEqual(web_end, self.session_row(account_id, "WEB")["expires_at"])

    def test_password_change_on_the_website_signs_the_app_out(self):
        self.bind_web_account(password="old-password")
        bearer = {
            "Authorization": "Bearer "
            + self.mobile_login(password="old-password").get_json()["session_token"]
        }
        changed = self.client.post(
            "/api/player-account/password",
            json={
                "current_password": "old-password",
                "new_password": "new-password",
                "new_password_confirmation": "new-password",
            },
            headers={"X-CSRF-Token": self.client.get_cookie("maimai_q_session_csrf").value},
        )
        self.assertEqual(200, changed.status_code, changed.get_json())
        self.assertEqual(
            401, self.app.test_client().get("/api/player-account", headers=bearer).status_code
        )

    def test_binding_and_profile_creation_can_sign_the_app_in(self):
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=self.remote_ready_snapshot(), headers=self.headers
            ).status_code,
        )
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        app_client = self.app.test_client()
        bound = app_client.post(
            f"/api/player-account/bindings/{binding['binding_token']}/complete",
            json={"password": "app-password", "client": "MOBILE"},
        )
        self.assertEqual(201, bound.status_code, bound.get_json())
        self.assertIn("session_token", bound.get_json())
        self.assertEqual([], bound.headers.getlist("Set-Cookie"))

        token = self.open_profile_creation(71)
        created = app_client.post(
            f"/api/player-profile-creation/sessions/{token}/complete",
            json=self.profile_creation_body(client="MOBILE"),
        )
        self.assertEqual(201, created.status_code, created.get_json())
        self.assertEqual([], created.headers.getlist("Set-Cookie"))
        created_account = app_client.get(
            "/api/player-account",
            headers={"Authorization": f"Bearer {created.get_json()['session_token']}"},
        )
        self.assertEqual(200, created_account.status_code, created_account.get_json())
        self.assertEqual(
            "网页建档玩家", created_account.get_json()["account"]["profile"]["nickname"]
        )

    def mobile_bearer_for_bound_profile(self):
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        bound = self.app.test_client().post(
            f"/api/player-account/bindings/{binding['binding_token']}/complete",
            json={"password": "app-password", "client": "MOBILE"},
        )
        self.assertEqual(201, bound.status_code, bound.get_json())
        return {"Authorization": f"Bearer {bound.get_json()['session_token']}"}

    def test_player_status_is_short_while_nothing_changed_and_lists_own_events(self):
        self.publish(self.remote_ready_snapshot(revision=4, with_registration=True))
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()

        self.assertEqual(401, app_client.get("/api/player-account/status").status_code)
        first = app_client.get("/api/player-account/status", headers=bearer).get_json()
        self.assertTrue(first["changed"])
        self.assertTrue(first["version"].endswith(":4"))
        self.assertEqual(["公开昵称"], [item["display_id"] for item in first["registrations"]])
        # A fresh start gets the latest cursor but no old events to replay.
        self.assertEqual([], first["events"])

        unchanged = app_client.get(
            "/api/player-account/status",
            query_string={"since": first["version"], "after_event": first["latest_event_cursor"]},
            headers=bearer,
        ).get_json()
        self.assertFalse(unchanged["changed"])
        self.assertNotIn("registrations", unchanged)
        self.assertEqual([], unchanged["events"])

        event_id = "00000000-0000-0000-0000-000000000731"
        changed_snapshot = self.remote_ready_snapshot(revision=5, with_registration=True)
        changed_snapshot["recent_events"] = [
            self.event(event_id, "REGISTRATION_UPDATED", int(time.time() * 1000))
        ]
        self.publish(changed_snapshot)
        changed = app_client.get(
            "/api/player-account/status",
            query_string={"since": first["version"], "after_event": first["latest_event_cursor"]},
            headers=bearer,
        ).get_json()
        self.assertTrue(changed["changed"])
        self.assertTrue(changed["version"].endswith(":5"))
        self.assertEqual([event_id], [item["event_id"] for item in changed["events"]])
        self.assertEqual("a" * 24, changed["events"][0]["registration_id"])
        self.assertEqual(changed["events"][0]["cursor"], changed["latest_event_cursor"])

        # Once handled, the event is not listed again.
        again = app_client.get(
            "/api/player-account/status",
            query_string={
                "since": changed["version"],
                "after_event": changed["latest_event_cursor"],
            },
            headers=bearer,
        ).get_json()
        self.assertEqual([], again["events"])
        self.assertEqual(
            400,
            app_client.get(
                "/api/player-account/status",
                query_string={"after_event": "x"},
                headers=bearer,
            ).status_code,
        )

    FOUR_KINDS = ("notify_turn", "notify_check_in", "notify_registration", "notify_venue")

    def player_notice(self, kind="REMOVED", category="REGISTRATION", registration_id="a" * 24, **fields):
        return {
            "registration_id": registration_id,
            "kind": kind,
            "category": category,
            "topic": "end",
            "title": "登记已被移除",
            "text": "这份登记已由现场终端移除。",
            "quiet": False,
            **fields,
        }

    def noticed_event(self, number, *notices, event_type="REGISTRATION_UPDATED"):
        event = self.event(f"00000000-0000-0000-0000-00000000e{number:03d}", event_type, 1_000_000 + number)
        event["player_notices"] = list(notices)
        return event

    def test_each_player_is_told_the_terminals_notices_by_the_four_kinds(self):
        snapshot = self.remote_ready_snapshot(revision=4, with_registration=True)
        snapshot["player_notices_supported"] = True
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()
        started = app_client.get("/api/player-account/status", headers=bearer).get_json()
        self.assertTrue(started["notices_supported"])
        self.assertEqual([], started["notices"])
        cursor = started["latest_event_cursor"]
        account = app_client.get("/api/player-account", headers=bearer).get_json()["account"]["profile"]
        self.assertEqual([True] * 4, [account[field] for field in self.FOUR_KINDS], "never changed")

        later = self.remote_ready_snapshot(revision=5, with_registration=True)
        later["player_notices_supported"] = True
        # The Bot has nothing to do with it.
        later["onebot_sync_enabled"] = False
        later["recent_events"] = [
            self.noticed_event(
                1,
                self.player_notice("PLAYING", "TURN", topic="turn", later_text="稍后"),
                self.player_notice("REMOVED", registration_id="f" * 24),
            ),
            self.noticed_event(2, self.player_notice("MACHINE_STOPPED", "VENUE", topic="venue", quiet=True)),
            self.noticed_event(3, self.player_notice("ARRIVED", "TURN", topic="turn")),
        ]
        self.publish(later)
        answer = app_client.get(
            "/api/player-account/status", query_string={"after_event": cursor}, headers=bearer
        ).get_json()
        self.assertEqual(
            # Of the two that say the player's turn has come, the one that says more; nothing
            # of another player's registration.
            [("MACHINE_STOPPED", "VENUE", True), ("ARRIVED", "TURN", False)],
            [(notice["kind"], notice["category"], notice["quiet"]) for notice in answer["notices"]],
        )
        self.assertEqual("a" * 24, answer["notices"][0]["registration_id"])
        self.assertEqual(2, len({notice["notice_id"] for notice in answer["notices"]}))
        # They are the player's own: neither the page nor the log shows them.
        for public in ("/api/queue-status", "/api/queue-logs"):
            response = self.client.get(public)
            self.assertEqual(200, response.status_code, public)
            self.assertNotIn("这份登记已由现场终端移除。", response.get_data(as_text=True))

        # A kind that is switched off is not told, and the switches of older clients follow.
        saved = app_client.patch(
            "/api/player-account/profile",
            json={"expected_profile_revision": account["profile_revision"], "notify_venue": False},
            headers=bearer,
        ).get_json()["account"]["profile"]
        self.assertEqual([True, True, True, False], [saved[field] for field in self.FOUR_KINDS])
        self.assertFalse(saved["notify_machine_status"])
        self.assertTrue(saved["notify_absence"])
        after = answer["latest_event_cursor"]
        more = self.remote_ready_snapshot(revision=6, with_registration=True)
        more["player_notices_supported"] = True
        more["recent_events"] = later["recent_events"] + [
            self.noticed_event(4, self.player_notice("MACHINE_RESTORED", "VENUE", topic="venue")),
            self.noticed_event(5, self.player_notice("REMOVED")),
        ]
        self.publish(more)
        answer = app_client.get(
            "/api/player-account/status", query_string={"after_event": after}, headers=bearer
        ).get_json()
        self.assertEqual(["REMOVED"], [notice["kind"] for notice in answer["notices"]])

    def test_a_new_queue_tells_the_players_of_the_one_before(self):
        snapshot = self.remote_ready_snapshot(revision=4, with_registration=True)
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()
        cursor = app_client.get("/api/player-account/status", headers=bearer).get_json()["latest_event_cursor"]
        fresh = self.remote_ready_snapshot(revision=1)
        fresh["queue_id"] = "00000000-0000-0000-0000-000000000077"
        fresh["recent_events"] = [
            self.noticed_event(
                9, self.player_notice("NEW_QUEUE", "VENUE", registration_id=None), event_type="QUEUE_RESET"
            )
        ]
        self.publish(fresh)
        answer = app_client.get(
            "/api/player-account/status", query_string={"after_event": cursor}, headers=bearer
        ).get_json()
        self.assertEqual(["NEW_QUEUE"], [notice["kind"] for notice in answer["notices"]])

    def test_notices_that_make_no_sense_are_refused(self):
        for notices in (
            {}, ["x"], [self.player_notice(category="OTHER")], [self.player_notice(kind="")],
            [self.player_notice(quiet="no")], [self.player_notice(title="")], [self.player_notice(registration_id="x")],
        ):
            snapshot = self.remote_ready_snapshot(revision=5, with_registration=True)
            event = self.noticed_event(1)
            event["player_notices"] = notices
            snapshot["recent_events"] = [event]
            answer = self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
            self.assertEqual(400, answer.status_code, notices)

    def test_the_four_kinds_follow_the_older_switches_until_they_are_chosen(self):
        from app import notice_settings, older_notice_settings

        def kinds(queue, playing, check_in, absence, machine, **four):
            return list(
                notice_settings(
                    {
                        "notify_queue_changes": queue, "notify_playing_position": playing,
                        "notify_online_check_in": check_in, "notify_absence": absence,
                        "notify_machine_status": machine,
                        **{field: four.get(field) for field in self.FOUR_KINDS},
                    }
                ).values()
            )

        self.assertEqual([True] * 4, kinds(1, 0, 1, 1, 0), "nobody ever changed them")
        self.assertEqual([True] * 4, kinds(1, 1, 1, 1, 1))
        self.assertEqual([False, True, True, False], kinds(0, 0, 1, 1, 0), "one of two that became one")
        self.assertEqual([False, True, True, False], kinds(1, 0, 1, 0, 0))
        self.assertEqual([True, False, False, False], kinds(0, 1, 0, 0, 0))
        self.assertEqual(
            [False, True, False, True],
            kinds(1, 1, 1, 1, 1, notify_turn=0, notify_check_in=1, notify_registration=0, notify_venue=1),
        )
        self.assertEqual(
            [True, False, True, True, False],
            list(older_notice_settings(dict(zip(self.FOUR_KINDS, (False, True, True, False)))).values()),
        )

    def test_an_older_page_and_an_older_terminal_still_save(self):
        self.publish(self.remote_ready_snapshot(revision=4, with_registration=True))
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()

        def profile():
            return app_client.get("/api/player-account", headers=bearer).get_json()["account"]["profile"]

        # An older page shows the older switches as the four kinds have it, and sends them all.
        shown = profile()
        self.assertTrue(shown["notify_playing_position"])
        saved = app_client.patch(
            "/api/player-account/profile",
            json={
                "expected_profile_revision": shown["profile_revision"],
                "notification_enabled": True,
                "notify_queue_changes": True,
                "notify_playing_position": False,
                "notify_online_check_in": True,
                "notify_absence": False,
                "notify_machine_status": True,
            },
            headers=bearer,
        ).get_json()["account"]["profile"]
        self.assertEqual([False, True, True, True], [saved[field] for field in self.FOUR_KINDS])
        self.assertTrue(saved["notify_absence"], "shown as it counts")
        # The main switch alone leaves the kinds as they are.
        saved = app_client.patch(
            "/api/player-account/profile",
            json={"expected_profile_revision": saved["profile_revision"], "notification_enabled": False},
            headers=bearer,
        ).get_json()["account"]["profile"]
        self.assertFalse(saved["notification_enabled"])
        self.assertEqual([False, True, True, True], [saved[field] for field in self.FOUR_KINDS])
        # What an older terminal uploads does not undo the choice.
        stored = self.terminal_profile()
        upload = self.remote_ready_snapshot(revision=6, with_registration=True)
        upload["private_player_profiles"][0].update(
            {field: stored[field] for field in upload["private_player_profiles"][0] if field in stored and field.startswith("notify_")},
            usage_count=9,
            profile_revision=stored["profile_revision"] + 1,
            updated_at=stored["updated_at"] + 1,
        )
        self.publish(upload)
        self.assertEqual([False, True, True, True], [profile()[field] for field in self.FOUR_KINDS])

    def test_the_round_moving_on_notifies_nobody_in_the_app(self):
        snapshot = self.remote_ready_snapshot(revision=4, with_registration=True)
        snapshot["private_player_profiles"][0]["notify_playing_position"] = True
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()
        cursor = app_client.get("/api/player-account/status", headers=bearer).get_json()["latest_event_cursor"]
        later = self.remote_ready_snapshot(revision=5, with_registration=True)
        later["private_player_profiles"][0]["notify_playing_position"] = True
        later["recent_events"] = [
            self.event("00000000-0000-0000-0000-00000000d001", "PLAYING_CHANGED", 1_000_001),
            self.event("00000000-0000-0000-0000-00000000d002", "MACHINE_STOPPED", 1_000_002),
        ]
        self.publish(later)
        answer = app_client.get(
            "/api/player-account/status", query_string={"after_event": cursor}, headers=bearer
        ).get_json()
        self.assertEqual([], [event["type"] for event in answer["events"]], "machine status was off")
        # The Bot goes on by the older switches.
        bot = self.client.get("/api/queue-bot/events?after=0", headers=self.bot_headers).get_json()["events"]
        self.assertEqual([1, 0], [len(event["affected_players"]) for event in bot])

    def test_the_apps_notifications_do_not_depend_on_the_bot_link(self):
        snapshot = self.remote_ready_snapshot(revision=4, with_registration=True)
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()
        started = app_client.get("/api/player-account/status", headers=bearer).get_json()
        cursor = started["latest_event_cursor"]

        def publish(revision, bot, *numbers):
            later = self.remote_ready_snapshot(revision=revision, with_registration=True)
            later["onebot_sync_enabled"] = bot
            later["recent_events"] = [
                self.event(
                    f"00000000-0000-0000-0000-00000000f{number:03d}",
                    "NO_SHOW_DEFERRED",
                    1_000_000 + number,
                )
                for number in numbers
            ]
            self.publish(later)

        def app_events():
            answer = app_client.get(
                "/api/player-account/status",
                query_string={"after_event": cursor},
                headers=bearer,
            ).get_json()
            return [event["event_id"][-3:] for event in answer["events"]]

        def bot_recipients():
            answer = self.client.get("/api/queue-bot/events?after=0", headers=self.bot_headers)
            self.assertEqual(200, answer.status_code, answer.get_json())
            return {
                event["event_id"][-3:]: len(event["affected_players"])
                for event in answer.get_json()["events"]
            }

        publish(5, True, 1)
        self.assertEqual(["001"], app_events())
        self.assertEqual({"001": 1}, bot_recipients())
        # Switched off: the app goes on being told, the Bot is not, and neither does it catch up.
        publish(6, False, 1, 2)
        self.assertEqual(["001", "002"], app_events())
        publish(7, True, 1, 2, 3)
        self.assertEqual(["001", "002", "003"], app_events())
        self.assertEqual({"001": 0, "002": 0, "003": 1}, bot_recipients())

    def test_player_status_says_when_the_registration_is_in_the_next_group(self):
        snapshot = self.remote_ready_snapshot(revision=4, with_registration=True)
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()
        before = app_client.get("/api/player-account/status", headers=bearer).get_json()

        next_snapshot = self.remote_ready_snapshot(revision=5, with_registration=True)
        next_snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0][
            "next_group"
        ] = True
        self.publish(next_snapshot)
        after = app_client.get(
            "/api/player-account/status",
            query_string={"since": before["version"]},
            headers=bearer,
        ).get_json()

        self.assertIs(False, before["registrations"][0]["next_group"])
        self.assertIs(True, after["registrations"][0]["next_group"])

    def test_player_status_gives_the_times_of_the_ongoing_notification(self):
        snapshot = self.remote_ready_snapshot(revision=4, with_registration=True)
        registration = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        registration["online_check_in_started_at"] = registration["created_at"] + 60_000
        self.publish(snapshot)
        status = self.app.test_client().get(
            "/api/player-account/status", headers=self.mobile_bearer_for_bound_profile()
        ).get_json()

        own = status["registrations"][0]
        self.assertEqual(registration["created_at"], own["created_at"])
        self.assertEqual(registration["created_at"] + 60_000, own["online_check_in_started_at"])
        self.assertIsNone(own["playing_started_at"], "only in a playing position")
        self.assertEqual([], own["partner_display_ids"])

    def test_the_check_in_rule_of_the_terminal_reaches_the_page_and_the_account(self):
        older = self.remote_ready_snapshot(revision=4, with_registration=True, pending_check_in=True)
        self.publish(older)
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()
        before = app_client.get("/api/player-account/status", headers=bearer).get_json()
        self.assertEqual({"minutes": 30, "skipped_turns": 0, "scan": False}, before["registrations"][0]["online_check_in"])
        self.assertEqual(
            {"minutes": 30, "skipped_turns": 0, "scan": False},
            self.client.get("/api/queue-status").get_json()["online_check_in"],
        )

        newer = self.remote_ready_snapshot(revision=5, with_registration=True, pending_check_in=True)
        newer["online_check_in"] = {"minutes": 45, "skipped_turns": 1, "scan": True}
        registration = newer["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        # It has skipped its first turn and still waits for its check-in.
        registration["temporary_away_skipped_turns"] = 1
        self.publish(newer)
        after = app_client.get("/api/player-account/status", headers=bearer).get_json()
        self.assertEqual({"minutes": 45, "skipped_turns": 1, "scan": True}, after["registrations"][0]["online_check_in"])
        self.assertEqual(1, after["registrations"][0]["temporary_away_skipped_turns"])
        self.assertTrue(after["registrations"][0]["online_registration_pending_check_in"])
        page = self.client.get("/api/queue-status").get_json()
        self.assertEqual({"minutes": 45, "skipped_turns": 1, "scan": True}, page["online_check_in"])

    def test_a_check_in_rule_that_makes_no_sense_is_refused(self):
        for rule in ([], {"minutes": 0, "skipped_turns": 1}, {"minutes": 45}, {"minutes": 45, "skipped_turns": 9}):
            snapshot = self.remote_ready_snapshot(revision=6)
            snapshot["online_check_in"] = rule
            answer = self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
            self.assertEqual(400, answer.status_code, rule)

    def test_commands_of_the_player_app_are_marked_for_the_log(self):
        snapshot = self.remote_ready_snapshot(revision=4, with_registration=True)
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()
        queue_payload = app_client.get("/api/player-account/queue", headers=bearer).get_json()
        registration = queue_payload["registrations"][0]
        queue = queue_payload["queue"]
        created = app_client.post(
            "/api/player-account/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000761",
                "operation": "DEFER_ONE_ROUND",
                "expected_queue_id": queue["queue_id"],
                "expected_registration_id": registration["registration_id"],
                "expected_machine_id": registration["machine_id"],
                "expected_position": registration["position"],
                "expected_fixed_pair_id": registration["fixed_pair_id"],
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
                "expected_machine_configuration_revision": queue["machine_configuration_revision"],
                "expected_machine_stable_id": registration["machine_stable_id"],
            },
            headers=bearer,
        )
        self.assertEqual(202, created.status_code, created.get_json())
        payload = self.pending_command_payloads()[-1]
        # Still the website's source, which every terminal reads, with the app's mark.
        self.assertEqual("WEBSITE_REMOTE", payload["operation_source"])
        self.assertEqual("MOBILE", payload["operation_client"])

        # A terminal from 1.1.0 reports the operation under 移动端, and the log can be filtered by it.
        logged = self.remote_ready_snapshot(revision=5, with_registration=True)
        event = self.event("00000000-0000-0000-0000-000000000762", "REGISTRATION_UPDATED", int(time.time() * 1000))
        event["operation_source"] = "MOBILE_APP"
        logged["recent_events"] = [event]
        self.publish(logged)
        logs = self.client.get("/api/queue-logs", query_string={"source": "MOBILE_APP"}).get_json()
        self.assertEqual(["00000000-0000-0000-0000-000000000762"], [item["event_id"] for item in logs["logs"]])

    def test_commands_of_the_website_carry_no_client(self):
        snapshot = self.remote_ready_snapshot(revision=4, with_registration=True)
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        self.publish(snapshot)
        self.signed_in_account()
        created = self.account_queue_operation(63, "DEFER_ONE_ROUND")
        self.assertEqual(202, created.status_code, created.get_json())
        self.assertNotIn("operation_client", self.pending_command_payloads()[-1])

    def test_player_status_refuses_too_many_requests_from_one_session(self):
        self.app.config["PLAYER_STATUS_LIMIT_PER_MINUTE"] = 3
        self.publish(self.remote_ready_snapshot(revision=4, with_registration=True))
        bearer = self.mobile_bearer_for_bound_profile()
        other = {
            "Authorization": "Bearer "
            + self.app.test_client().post(
                "/api/player-account/login",
                json={"qq": "12345678", "password": "app-password", "client": "MOBILE"},
            ).get_json()["session_token"]
        }
        app_client = self.app.test_client()

        answers = [
            app_client.get("/api/player-account/status", headers=bearer).status_code
            for _ in range(4)
        ]
        self.assertEqual([200, 200, 200, 429], answers)
        self.assertEqual(
            200, app_client.get("/api/player-account/status", headers=other).status_code
        )

    def test_player_status_does_not_list_events_of_other_players(self):
        snapshot = self.remote_ready_snapshot(revision=4, with_registration=True)
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        app_client = self.app.test_client()
        start = app_client.get("/api/player-account/status", headers=bearer).get_json()

        other_event = self.event(
            "00000000-0000-0000-0000-000000000732",
            "REGISTRATION_UPDATED",
            int(time.time() * 1000),
        )
        other_event["registration_ids"] = ["f" * 24]
        changed_snapshot = self.remote_ready_snapshot(revision=5, with_registration=True)
        changed_snapshot["recent_events"] = [other_event]
        self.publish(changed_snapshot)
        answer = app_client.get(
            "/api/player-account/status",
            query_string={"after_event": start["latest_event_cursor"]},
            headers=bearer,
        ).get_json()
        self.assertEqual([], answer["events"])
        self.assertGreater(answer["latest_event_cursor"], start["latest_event_cursor"])

    def test_signed_in_app_registers_on_a_terminal_that_tests(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        test_snapshot = self.remote_ready_snapshot(revision=5)
        started = self.client.post(
            "/api/queue-status",
            json=test_snapshot,
            headers={**self.headers, "X-Queue-Sync-Mode": "test"},
        )
        self.assertEqual(204, started.status_code, started.get_json())
        self.assertTrue(self.client.get("/api/queue-status").get_json()["test_data"])
        token = self.open_mobile_session(test_snapshot, 72)

        response = self.app.test_client().get(f"/api/queue-mobile/sessions/{token}", headers=bearer)

        self.assertEqual(200, response.status_code, response.get_json())
        self.assertEqual([self.profile_id], [item["profile_id"] for item in response.get_json()["profiles"]])

    def on_site_code(self, minutes_ago=0, machine_id=None, device_id="terminal-1"):
        """The terminal's on-site code (S7) as the terminal works it out."""
        with self.app.app_context():
            key = on_site_code_key()
        step = int(time.time() // 60) - minutes_ago
        return f"{step}.{on_site_code_signature(key, device_id, step, machine_id)}"

    def test_the_terminal_reads_what_it_needs_for_its_on_site_codes(self):
        before = int(time.time() * 1000)
        answer = self.client.get("/api/queue-terminal/on-site-code", headers=self.headers)
        self.assertEqual(200, answer.status_code)
        payload = answer.get_json()
        self.assertEqual("https://queue.example.test/queue-status", payload["site_url"])
        self.assertEqual(60, payload["step_seconds"])
        self.assertGreaterEqual(payload["server_time"], before)
        self.assertEqual(
            401, self.client.get("/api/queue-terminal/on-site-code").status_code
        )

    def test_an_on_site_code_without_a_machine_opens_a_session_whose_machine_the_phone_chooses(self):
        self.publish(self.remote_ready_snapshot())
        opened = self.client.post(
            "/api/queue-mobile/on-site",
            json={"request_id": "00000000-0000-0000-0000-000000000a01", "code": self.on_site_code()},
        )
        self.assertEqual(201, opened.status_code, opened.get_json())
        self.assertEqual("JOIN", opened.get_json()["kind"])
        self.assertIsNone(opened.get_json()["machine_id"])
        token = opened.get_json()["session_token"]
        view = self.client.get(
            f"/api/queue-mobile/sessions/{token}", query_string={"remembered": self.profile_id}
        ).get_json()
        self.assertIsNone(view["session"]["machine_id"])
        self.assertEqual({"A", "B"}, {machine["id"] for machine in view["machines"]})
        submit = {
            "request_id": "00000000-0000-0000-0000-000000000a02",
            "profile_id": self.profile_id,
            "expected_profile_revision": view["profiles"][0]["profile_revision"],
        }
        without_machine = self.client.post(f"/api/queue-mobile/sessions/{token}/submit", json=submit)
        self.assertEqual(400, without_machine.status_code)
        self.assertEqual("MACHINE_REQUIRED", without_machine.get_json()["code"])
        with_machine = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit", json={**submit, "machine_id": "B"}
        )
        self.assertEqual(202, with_machine.status_code, with_machine.get_json())
        self.assertEqual("B", self.pending_command_payloads()[-1]["machine_id"])

    def test_an_on_site_code_with_a_machine_opens_a_session_for_that_machine_only(self):
        self.publish(self.remote_ready_snapshot())
        code = self.on_site_code(machine_id="A")
        opened = self.client.post(
            "/api/queue-mobile/on-site",
            json={"request_id": "00000000-0000-0000-0000-000000000a03", "code": code, "machine_id": "A"},
        )
        self.assertEqual(201, opened.status_code, opened.get_json())
        self.assertEqual("A", opened.get_json()["machine_id"])
        # The machine is part of the code: the code of machine A does not open machine B.
        other = self.client.post(
            "/api/queue-mobile/on-site",
            json={"request_id": "00000000-0000-0000-0000-000000000a04", "code": code, "machine_id": "B"},
        )
        self.assertEqual(410, other.status_code)

    def test_one_on_site_code_opens_a_limited_number_of_sessions(self):
        # Security review before 1.1.0: one photograph of the home page must not become any
        # number of anonymous registrations.
        self.publish(self.remote_ready_snapshot())
        code = self.on_site_code()
        next_code = self.on_site_code(minutes_ago=1)
        ON_SITE_CODE_SESSION_LIMITER.requests.clear()
        self.addCleanup(ON_SITE_CODE_SESSION_LIMITER.requests.clear)

        def open_with(code, number):
            return self.app.test_client().post(
                "/api/queue-mobile/on-site",
                json={"request_id": f"00000000-0000-0000-0000-00000000d{number:03}", "code": code},
                headers={"X-Real-IP": "192.0.2.9"},
            )

        with patch("app.ON_SITE_CODE_SESSIONS_PER_CODE", 3):
            answers = [open_with(code, number) for number in range(4)]
            self.assertEqual([201, 201, 201, 429], [answer.status_code for answer in answers])
            self.assertEqual("RATE_LIMITED", answers[-1].get_json()["code"])
            # A repeated request is the same session, and the next code starts afresh.
            self.assertEqual(200, open_with(code, 0).status_code)
            self.assertEqual(201, open_with(next_code, 5).status_code)

    def test_without_sign_in_a_search_neither_lists_the_library_nor_gives_a_hidden_qq_away(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        own = snapshot["private_player_profiles"][0]
        own.update(nickname="星辰Alpha", qq_number="1234567890", qq_visibility="TERMINAL_ONLY")
        single = self.player_profile()
        single.update(
            profile_id="00000000-0000-0000-0000-000000000903",
            nickname="Z",
            qq_number="23456780",
        )
        snapshot["private_player_profiles"].append(single)
        self.publish(snapshot)
        token = self.open_mobile_session(snapshot, 73)
        reader = self.app.test_client()

        def found(query, client=reader):
            answer = client.get(f"/api/queue-mobile/sessions/{token}", query_string={"q": query})
            self.assertEqual(200, answer.status_code, answer.get_json())
            return {profile["profile_id"]: profile for profile in answer.get_json()["profiles"]}

        for part in (*"0123456789", "12", "123456789", "星", "a"):
            self.assertEqual({}, found(part), part)
        self.assertEqual({own["profile_id"]}, set(found("星辰")))
        self.assertEqual({single["profile_id"]}, set(found("z")))
        whole = found("1234567890")
        self.assertEqual({own["profile_id"]}, set(whole))
        self.assertIsNone(whole[own["profile_id"]]["qq_number"])
        public_player_id = whole[own["profile_id"]]["public_player_id"]
        self.assertEqual({own["profile_id"]}, set(found(public_player_id)))
        self.assertEqual({}, found(public_player_id[:-1]))

        with patch("app.MOBILE_SEARCH_MIN_NICKNAME_PART", 1):
            self.assertEqual({own["profile_id"]}, set(found("星")))
            with patch("app.MOBILE_SEARCH_MAX_RESULTS", 0):
                self.assertEqual({}, found("星"))
        MOBILE_SEARCH_LIMITER.requests.clear()
        with patch("app.MOBILE_SEARCH_LIMIT_PER_MINUTE", 2):
            found("星辰")
            found("星辰")
            limited = reader.get(f"/api/queue-mobile/sessions/{token}", query_string={"q": "星辰"})
            self.assertEqual(429, limited.status_code)
            self.assertEqual("RATE_LIMITED", limited.get_json()["code"])
            # Reading the session without a search is not limited.
            self.assertEqual(
                200, reader.get(f"/api/queue-mobile/sessions/{token}").status_code
            )

    def test_old_or_forged_on_site_codes_are_refused(self):
        self.publish(self.remote_ready_snapshot())
        good = self.on_site_code(minutes_ago=3)
        forged = good[:-1] + ("A" if good[-1] != "A" else "B")
        for number, code in enumerate(
            [self.on_site_code(minutes_ago=4), forged, self.on_site_code(device_id="terminal-2"), "123.abc"]
        ):
            answer = self.client.post(
                "/api/queue-mobile/on-site",
                json={"request_id": f"00000000-0000-0000-0000-000000000b0{number}", "code": code},
            )
            self.assertEqual(410, answer.status_code, code)
            self.assertEqual("CODE_STALE", answer.get_json()["code"])
        still_good = self.client.post(
            "/api/queue-mobile/on-site",
            json={"request_id": "00000000-0000-0000-0000-000000000b09", "code": good},
        )
        self.assertEqual(201, still_good.status_code)

    def test_a_signed_in_player_whose_registration_waits_for_check_in_is_checked_in_by_the_code(self):
        snapshot = self.remote_ready_snapshot(with_registration=True, pending_check_in=True)
        snapshot["on_site_code_supported"] = True
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        answer = self.app.test_client().post(
            "/api/queue-mobile/on-site",
            json={"request_id": "00000000-0000-0000-0000-000000000c01", "code": self.on_site_code()},
            headers=bearer,
        )
        self.assertEqual(202, answer.status_code, answer.get_json())
        self.assertEqual("CHECK_IN", answer.get_json()["kind"])
        payload = self.pending_command_payloads()[-1]
        self.assertEqual("CHECK_IN", payload["operation"])
        self.assertEqual("a" * 24, payload["registration_id"])
        self.assertTrue(payload["on_site"])
        # Terminals take a website command on a registration only with this mark.
        self.assertIs(True, payload["profile_identity_verified"])
        self.assertEqual("MOBILE", payload["operation_client"])
        # Its result is the player's alone.
        command_id = answer.get_json()["command"]["command_id"]
        self.assertEqual(
            200,
            self.app.test_client().get(f"/api/queue-online/commands/{command_id}", headers=bearer).status_code,
        )
        self.assertEqual(404, self.client.get(f"/api/queue-online/commands/{command_id}").status_code)

    def test_check_in_by_the_code_waits_for_a_terminal_that_can_do_it(self):
        self.publish(self.remote_ready_snapshot(with_registration=True, pending_check_in=True))
        bearer = self.mobile_bearer_for_bound_profile()
        answer = self.app.test_client().post(
            "/api/queue-mobile/on-site",
            json={"request_id": "00000000-0000-0000-0000-000000000c02", "code": self.on_site_code()},
            headers=bearer,
        )
        self.assertEqual(409, answer.status_code)
        self.assertEqual("TERMINAL_OUTDATED", answer.get_json()["code"])

    def bind_from_the_check_in(self, check_in=True, client="MOBILE"):
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id, "check_in": check_in},
            headers=self.headers,
        )
        self.assertEqual(201, binding.status_code, binding.get_json())
        token = binding.get_json()["binding_token"]
        read = self.app.test_client().get(f"/api/player-account/bindings/{token}").get_json()
        self.assertIs(check_in, read["check_in"])
        phone = self.app.test_client()
        bound = phone.post(
            f"/api/player-account/bindings/{token}/complete",
            json={"password": "app-password", "client": client},
        )
        self.assertEqual(201, bound.status_code, bound.get_json())
        return phone, bound.get_json()

    def test_binding_from_the_check_in_also_checks_the_registration_in(self):
        for client in ("MOBILE", "WEB"):
            with self.subTest(client):
                snapshot = self.remote_ready_snapshot(with_registration=True, pending_check_in=True)
                snapshot["on_site_code_supported"] = True
                self.publish(snapshot)
                phone, bound = self.bind_from_the_check_in(client=client)
                self.assertEqual("CHECK_IN", bound["check_in"]["kind"])
                payload = self.pending_command_payloads()[-1]
                self.assertEqual("CHECK_IN", payload["operation"])
                self.assertEqual("a" * 24, payload["registration_id"])
                self.assertTrue(payload["on_site"])
                self.assertEqual("MOBILE" if client == "MOBILE" else None, payload.get("operation_client"))
                # The player who was bound reads the result, and nobody else.
                command_id = bound["check_in"]["command"]["command_id"]
                headers = (
                    {"Authorization": f"Bearer {bound['session_token']}"} if client == "MOBILE" else {}
                )
                self.assertEqual(
                    200, phone.get(f"/api/queue-online/commands/{command_id}", headers=headers).status_code
                )
                self.assertEqual(404, self.client.get(f"/api/queue-online/commands/{command_id}").status_code)
            self.tearDown()
            self.setUp()

    def test_a_binding_opened_elsewhere_checks_nothing_in(self):
        snapshot = self.remote_ready_snapshot(with_registration=True, pending_check_in=True)
        snapshot["on_site_code_supported"] = True
        self.publish(snapshot)
        _, bound = self.bind_from_the_check_in(check_in=False)
        self.assertNotIn("check_in", bound)
        self.assertEqual([], self.pending_command_payloads())

    def test_a_binding_from_the_check_in_is_done_even_when_there_is_nothing_to_check_in(self):
        snapshot = self.remote_ready_snapshot(with_registration=True, pending_check_in=False)
        snapshot["on_site_code_supported"] = True
        self.publish(snapshot)
        _, bound = self.bind_from_the_check_in()
        self.assertTrue(bound["ok"])
        self.assertNotIn("check_in", bound)
        self.assertEqual([], self.pending_command_payloads())

    def test_a_signed_in_player_without_a_registration_to_check_in_gets_a_session(self):
        self.publish(self.remote_ready_snapshot())
        bearer = self.mobile_bearer_for_bound_profile()
        answer = self.app.test_client().post(
            "/api/queue-mobile/on-site",
            json={"request_id": "00000000-0000-0000-0000-000000000c03", "code": self.on_site_code()},
            headers=bearer,
        )
        self.assertEqual(201, answer.status_code, answer.get_json())
        self.assertEqual("JOIN", answer.get_json()["kind"])

    def test_an_old_profile_gone_from_the_library_does_not_hold_the_nickname(self):
        # 2026-11-30: an old profile of the same nickname (no QQ, another default preference),
        # no longer in the terminal's library, made the server refuse the player's own account
        # with “这个昵称已经用于其他玩家资料。” although the terminal would accept it.
        snapshot = self.remote_ready_snapshot(revision=4)
        old = self.player_profile()
        old.update(
            profile_id="00000000-0000-0000-0000-000000000903",
            qq_number=None,
            default_preference="SOLO",
            setup_version=0,
        )
        # An earlier library had only the old profile; the terminal's library now has the
        # player's current one instead.
        snapshot["private_player_profiles"] = [old]
        snapshot["private_player_contacts"] = []
        self.publish(snapshot)
        later = self.remote_ready_snapshot(revision=5)
        self.publish(later)
        bearer = self.mobile_bearer_for_bound_profile()
        token = self.open_mobile_session(later, 76)
        app_client = self.app.test_client()
        view = app_client.get(f"/api/queue-mobile/sessions/{token}", headers=bearer).get_json()

        own = app_client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000877",
                "profile_id": self.profile_id,
                "expected_profile_revision": view["profiles"][0]["profile_revision"],
            },
            headers=bearer,
        )

        self.assertEqual(202, own.status_code, own.get_json())

    def old_contactless_profile(self, **changes):
        old = self.player_profile()
        old.update(
            profile_id="00000000-0000-0000-0000-000000000001",
            qq_number=None,
            default_preference="SOLO",
            setup_version=0,
        )
        old.update(changes)
        return old

    def library(self):
        return self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        ).get_json()

    def check_the_old_profile_gives_way(self, old):
        self.publish(self.remote_ready_snapshot(revision=4))
        bearer = self.mobile_bearer_for_bound_profile()
        # The other terminal's library has the old profile instead.
        other = self.remote_ready_snapshot(revision=5)
        other["private_player_profiles"] = [old]
        other["private_player_contacts"] = []
        self.publish(other)

        received = self.library()

        self.assertEqual({old["profile_id"]: self.profile_id}, received["profile_aliases"])
        self.assertEqual(
            [self.profile_id], [profile["profile_id"] for profile in received["profiles"]]
        )
        # The terminal merges and uploads; the player registers as before.
        healed = self.remote_ready_snapshot(revision=6)
        self.publish(healed)
        token = self.open_mobile_session(healed, 76)
        app_client = self.app.test_client()
        view = app_client.get(f"/api/queue-mobile/sessions/{token}", headers=bearer).get_json()
        own = app_client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000877",
                "profile_id": self.profile_id,
                "expected_profile_revision": view["profiles"][0]["profile_revision"],
            },
            headers=bearer,
        )
        self.assertEqual(202, own.status_code, own.get_json())

    def test_an_old_profile_without_a_qq_gives_way_to_the_players_own(self):
        # 2026-12-01: a new terminal took the first of two profiles with one nickname, an old one
        # without a QQ, and left out the player's own, which then could not register or log in.
        self.check_the_old_profile_gives_way(self.old_contactless_profile())

    def test_the_players_own_is_never_merged_into_an_old_profile_without_a_qq(self):
        # The same in everything else, and in the terminal's library.
        self.check_the_old_profile_gives_way(
            self.old_contactless_profile(
                default_preference=self.player_profile()["default_preference"]
            )
        )

    def test_an_old_profile_completed_once_gives_way_too(self):
        self.check_the_old_profile_gives_way(self.old_contactless_profile(setup_version=1))

    def test_two_profiles_with_a_qq_are_never_merged_and_the_players_own_comes_first(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        other = self.old_contactless_profile(qq_number="23456780", setup_version=1)
        snapshot["private_player_profiles"] = [other]
        snapshot["private_player_contacts"] = []
        self.publish(snapshot)
        self.publish(self.remote_ready_snapshot(revision=5))
        self.mobile_bearer_for_bound_profile()

        received = self.library()

        self.assertEqual({}, received["profile_aliases"])
        self.assertEqual(
            [self.profile_id, other["profile_id"]],
            [profile["profile_id"] for profile in received["profiles"]],
        )

    def test_signed_in_app_sees_and_registers_only_its_own_profile(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        other = self.player_profile()
        other.update(
            profile_id="00000000-0000-0000-0000-000000000902",
            nickname="别的玩家",
            qq_number="23456780",
        )
        snapshot["private_player_profiles"].append(other)
        self.publish(snapshot)
        bearer = self.mobile_bearer_for_bound_profile()
        token = self.open_mobile_session(snapshot, 72)
        app_client = self.app.test_client()

        web_view = self.app.test_client().get(f"/api/queue-mobile/sessions/{token}").get_json()
        web_search = self.app.test_client().get(
            f"/api/queue-mobile/sessions/{token}", query_string={"q": "别的"}
        ).get_json()
        app_view = app_client.get(f"/api/queue-mobile/sessions/{token}", headers=bearer).get_json()
        # Without a signed-in player only a search finds profiles (decided 2026-11-28).
        self.assertTrue(web_view["search_only"])
        self.assertEqual([], web_view["profiles"])
        self.assertEqual(
            [other["profile_id"]], [profile["profile_id"] for profile in web_search["profiles"]]
        )
        self.assertFalse(app_view["search_only"])
        self.assertEqual(
            [self.profile_id], [profile["profile_id"] for profile in app_view["profiles"]]
        )
        self.assertEqual({}, app_view["profile_aliases"])
        self.assertEqual(
            401,
            app_client.get(
                f"/api/queue-mobile/sessions/{token}",
                headers={"Authorization": "Bearer not-a-session"},
            ).status_code,
        )

        endpoint = f"/api/queue-mobile/sessions/{token}/submit"
        someone_else = app_client.post(
            endpoint,
            json={
                "request_id": "00000000-0000-0000-0000-000000000873",
                "profile_id": other["profile_id"],
                "expected_profile_revision": 3,
            },
            headers=bearer,
        )
        new_profile = app_client.post(
            endpoint,
            json={
                "request_id": "00000000-0000-0000-0000-000000000874",
                "new_profile": self.mobile_new_profile(),
            },
            headers=bearer,
        )
        own = app_client.post(
            endpoint,
            json={
                "request_id": "00000000-0000-0000-0000-000000000875",
                "profile_id": self.profile_id,
                # Binding the web account raised it; the app reads it from the session.
                "expected_profile_revision": app_view["profiles"][0]["profile_revision"],
            },
            headers=bearer,
        )
        self.assertEqual(403, someone_else.status_code)
        self.assertEqual("MOBILE_OWN_PROFILE_ONLY", someone_else.get_json()["code"])
        self.assertEqual(403, new_profile.status_code)
        self.assertEqual(202, own.status_code, own.get_json())

    def test_mobile_player_profile_creation_creates_bound_account_and_syncs_profile(self):
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        session_response = self.client.post(
            "/api/queue-terminal/player-profile-sessions",
            json={"request_id": "00000000-0000-0000-0000-000000000951"},
            headers=self.headers,
        )
        self.assertEqual(201, session_response.status_code, session_response.get_json())
        session = session_response.get_json()
        self.assertIn("player_profile_creation=", session["profile_creation_url"])
        token = session["profile_creation_url"].split("player_profile_creation=", 1)[1]

        opened = self.client.get(
            f"/api/player-profile-creation/sessions/{token}"
        )
        self.assertEqual(200, opened.status_code)
        self.assertEqual("OPEN", opened.get_json()["status"])

        payload = {
            "nickname": "移动建档玩家",
            "gender": "UNDISCLOSED",
            "default_preference": "ASK_EVERY_TIME",
            "qq_number": "23456789",
            "password": "mobile-password",
            "password_confirmation": "mobile-password",
            "notification_enabled": True,
            "notify_queue_changes": True,
            "notify_playing_position": False,
            "notify_online_check_in": True,
            "notify_absence": True,
            "notify_machine_status": False,
        }
        completed = self.client.post(
            f"/api/player-profile-creation/sessions/{token}/complete",
            json=payload,
        )
        self.assertEqual(201, completed.status_code, completed.get_json())
        account_profile = completed.get_json()["account"]["profile"]
        self.assertEqual("移动建档玩家", account_profile["nickname"])
        self.assertTrue(account_profile["web_account_bound"])
        self.assertFalse(account_profile["terminal_editing_allowed"])
        self.assertEqual("PUBLIC_WEBSITE", account_profile["qq_visibility"])
        self.assertEqual(6, len(account_profile["public_player_id"]))

        login = self.app.test_client().post(
            "/api/player-account/login",
            json={"qq": "23456789", "password": "mobile-password"},
        )
        self.assertEqual(200, login.status_code, login.get_json())
        terminal_profiles = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        )
        self.assertEqual(200, terminal_profiles.status_code)
        self.assertTrue(
            any(
                profile["profile_id"] == account_profile["profile_id"]
                for profile in terminal_profiles.get_json()["profiles"]
            )
        )
        used = self.client.get(
            f"/api/player-profile-creation/sessions/{token}"
        )
        self.assertEqual(409, used.status_code)
        self.assertEqual("PLAYER_PROFILE_CREATION_USED", used.get_json()["code"])

    def test_mobile_player_account_creation_refuses_a_qq_already_on_a_profile(self):
        # A QQ already on a player profile cannot start a second, separate player account
        # (maintainer, 2026-11-29); the answer says whether that QQ has an account or only a
        # local player profile.
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=snapshot, headers=self.headers).status_code,
        )
        session = self.client.post(
            "/api/queue-terminal/player-profile-sessions",
            json={"request_id": "00000000-0000-0000-0000-000000000961"},
            headers=self.headers,
        ).get_json()
        token = session["profile_creation_url"].split("player_profile_creation=", 1)[1]
        payload = {
            "nickname": "另一个名字",
            "gender": "UNDISCLOSED",
            "default_preference": "ASK_EVERY_TIME",
            "qq_number": "12345678",
            "password": "mobile-password",
            "password_confirmation": "mobile-password",
            "notification_enabled": False,
            "notify_queue_changes": False,
            "notify_playing_position": False,
            "notify_online_check_in": False,
            "notify_absence": False,
            "notify_machine_status": False,
        }
        local_only = self.client.post(
            f"/api/player-profile-creation/sessions/{token}/complete", json=payload
        )
        self.assertEqual(409, local_only.status_code)
        self.assertEqual("QQ_ALREADY_USED", local_only.get_json()["code"])
        self.assertEqual("PROFILE", local_only.get_json()["qq_state"])
        self.assertIn("不能另外创建玩家账户", local_only.get_json()["error"])
        self.assertIn("绑定玩家账户", local_only.get_json()["error"])

        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        self.assertEqual(
            201,
            self.client.post(
                f"/api/player-account/bindings/{binding['binding_token']}/complete",
                json={"password": "bound-password"},
            ).status_code,
        )
        with_account = self.client.post(
            f"/api/player-profile-creation/sessions/{token}/complete", json=payload
        )
        self.assertEqual(409, with_account.status_code)
        self.assertEqual("ACCOUNT", with_account.get_json()["qq_state"])
        self.assertEqual("这个 QQ 已绑定玩家账户，请直接登录。", with_account.get_json()["error"])

    def test_mobile_player_profile_creation_survives_a_snapshot_before_terminal_echo(self):
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        session_response = self.client.post(
            "/api/queue-terminal/player-profile-sessions",
            json={"request_id": "00000000-0000-0000-0000-000000000952"},
            headers=self.headers,
        )
        self.assertEqual(201, session_response.status_code, session_response.get_json())
        token = session_response.get_json()["profile_creation_url"].split(
            "player_profile_creation=", 1
        )[1]
        payload = {
            "nickname": "尚未回显玩家",
            "gender": "UNDISCLOSED",
            "default_preference": "ASK_EVERY_TIME",
            "qq_number": "34567890",
            "password": "echo-delay-password",
            "password_confirmation": "echo-delay-password",
            "notification_enabled": True,
            "notify_queue_changes": True,
            "notify_playing_position": False,
            "notify_online_check_in": True,
            "notify_absence": True,
            "notify_machine_status": False,
        }
        completed = self.client.post(
            f"/api/player-profile-creation/sessions/{token}/complete",
            json=payload,
        )
        self.assertEqual(201, completed.status_code, completed.get_json())
        created_profile_id = completed.get_json()["profile_id"]

        # Simulate the terminal's next upload arriving before it has received
        # the newly-created profile from its own local store.
        next_snapshot = copy.deepcopy(snapshot)
        next_snapshot["revision"] += 1
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=next_snapshot, headers=self.headers
            ).status_code,
        )
        profiles = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        ).get_json()["profiles"]
        self.assertIn(created_profile_id, {profile["profile_id"] for profile in profiles})
        lookup = self.client.post(
            "/api/player-account/login-lookup", json={"qq": "34567890"}
        )
        self.assertEqual({"ok": True, "bound": True, "state": "ACCOUNT"}, lookup.get_json())

    def test_mobile_player_profile_creation_request_id_is_idempotent_for_same_instance(self):
        snapshot = self.remote_ready_snapshot(revision=60)
        instance_headers = {
            **self.headers,
            "X-Terminal-Instance-ID": "00000000-0000-0000-0000-000000000061",
            "X-Terminal-Instance-Generation": "7",
        }
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=instance_headers
            ).status_code,
        )
        request = {"request_id": "00000000-0000-0000-0000-000000000961"}
        first = self.client.post(
            "/api/queue-terminal/player-profile-sessions",
            json=request,
            headers=instance_headers,
        )
        repeated = self.client.post(
            "/api/queue-terminal/player-profile-sessions",
            json=request,
            headers=instance_headers,
        )
        self.assertEqual(201, first.status_code, first.get_json())
        self.assertEqual(200, repeated.status_code, repeated.get_json())
        self.assertEqual(
            first.get_json()["session_id"], repeated.get_json()["session_id"]
        )
        self.assertEqual(
            first.get_json()["profile_creation_url"],
            repeated.get_json()["profile_creation_url"],
        )

        # A restarted instance on the same physical terminal must not reuse
        # the old idempotency key or its QR session.
        restarted_headers = {
            **instance_headers,
            "X-Terminal-Instance-ID": "00000000-0000-0000-0000-000000000062",
            "X-Terminal-Instance-Generation": "8",
        }
        conflict = self.client.post(
            "/api/queue-terminal/player-profile-sessions",
            json=request,
            headers=restarted_headers,
        )
        self.assertEqual(409, conflict.status_code, conflict.get_json())
        self.assertEqual(
            "PLAYER_PROFILE_CREATION_INSTANCE_CONFLICT",
            conflict.get_json()["code"],
        )

    def test_mobile_player_profile_creation_qr_is_invalidated_after_terminal_restart(self):
        initial_headers = {
            **self.headers,
            "X-Terminal-Instance-ID": "00000000-0000-0000-0000-000000000071",
            "X-Terminal-Instance-Generation": "11",
        }
        snapshot = self.remote_ready_snapshot(revision=61)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=initial_headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/player-profile-sessions",
            json={"request_id": "00000000-0000-0000-0000-000000000962"},
            headers=initial_headers,
        )
        self.assertEqual(201, created.status_code, created.get_json())
        token = created.get_json()["profile_creation_url"].split(
            "player_profile_creation=", 1
        )[1]

        restarted_snapshot = copy.deepcopy(snapshot)
        restarted_snapshot["revision"] += 1
        restarted_headers = {
            **self.headers,
            "X-Terminal-Instance-ID": "00000000-0000-0000-0000-000000000072",
            "X-Terminal-Instance-Generation": "12",
        }
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status",
                json=restarted_snapshot,
                headers=restarted_headers,
            ).status_code,
        )
        payload = {
            "nickname": "重启后旧二维码",
            "gender": "UNDISCLOSED",
            "default_preference": "ASK_EVERY_TIME",
            "qq_number": "45678901",
            "password": "restart-stale-password",
            "password_confirmation": "restart-stale-password",
            "notification_enabled": True,
            "notify_queue_changes": True,
            "notify_playing_position": False,
            "notify_online_check_in": True,
            "notify_absence": True,
            "notify_machine_status": False,
        }
        rejected = self.client.post(
            f"/api/player-profile-creation/sessions/{token}/complete",
            json=payload,
        )
        self.assertEqual(409, rejected.status_code, rejected.get_json())
        self.assertEqual("PLAYER_PROFILE_CREATION_STALE", rejected.get_json()["code"])
        connection = sqlite3.connect(self.database_path)
        try:
            self.assertEqual(
                0,
                connection.execute(
                    "SELECT COUNT(*) FROM player_account WHERE profile_id IN "
                    "(SELECT profile_id FROM player_profile WHERE nickname = ?)",
                    ("重启后旧二维码",),
                ).fetchone()[0],
            )
        finally:
            connection.close()

    def test_mobile_player_profile_creation_rejects_expired_session_without_creating_rows(self):
        self.app.config["PLAYER_PROFILE_CREATION_SESSION_TTL_SECONDS"] = 60
        snapshot = self.remote_ready_snapshot(revision=62)
        with patch("app.time.time", return_value=2_000_000):
            self.assertEqual(
                204,
                self.client.post(
                    "/api/queue-status", json=snapshot, headers=self.headers
                ).status_code,
            )
            created = self.client.post(
                "/api/queue-terminal/player-profile-sessions",
                json={"request_id": "00000000-0000-0000-0000-000000000963"},
                headers=self.headers,
            )
        self.assertEqual(201, created.status_code, created.get_json())
        token = created.get_json()["profile_creation_url"].split(
            "player_profile_creation=", 1
        )[1]
        with patch("app.time.time", return_value=2_000_061):
            expired = self.client.get(
                f"/api/player-profile-creation/sessions/{token}"
            )
            completed = self.client.post(
                f"/api/player-profile-creation/sessions/{token}/complete",
                json={
                    "nickname": "不应创建",
                    "gender": "UNDISCLOSED",
                    "default_preference": "ASK_EVERY_TIME",
                    "qq_number": "56789012",
                    "password": "expired-password",
                    "password_confirmation": "expired-password",
                    "notification_enabled": True,
                    "notify_queue_changes": True,
                    "notify_playing_position": False,
                    "notify_online_check_in": True,
                    "notify_absence": True,
                    "notify_machine_status": False,
                },
            )
        self.assertEqual(410, expired.status_code, expired.get_json())
        self.assertEqual("PLAYER_PROFILE_CREATION_EXPIRED", expired.get_json()["code"])
        self.assertEqual(410, completed.status_code, completed.get_json())
        self.assertEqual("PLAYER_PROFILE_CREATION_EXPIRED", completed.get_json()["code"])
        connection = sqlite3.connect(self.database_path)
        try:
            self.assertEqual(
                0,
                connection.execute(
                    "SELECT COUNT(*) FROM player_profile WHERE nickname = ?",
                    ("不应创建",),
                ).fetchone()[0],
            )
        finally:
            connection.close()

    def test_player_account_avatar_upload_is_processed_and_synced_to_terminal(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed in this test environment")
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        completed = self.client.post(
            f"/api/player-account/bindings/{binding['binding_token']}/complete",
            json={"password": "avatar-password"},
        )
        profile = completed.get_json()["account"]["profile"]
        csrf = self.client.get_cookie("maimai_q_session_csrf").value

        with self.app.test_client() as anonymous_client:
            unauthenticated = anonymous_client.post(
                "/api/player-account/avatar",
                data={
                    "expected_profile_revision": str(profile["profile_revision"]),
                    "avatar": (BytesIO(b"not-an-image"), "avatar.png"),
                },
                content_type="multipart/form-data",
            )
        self.assertEqual(401, unauthenticated.status_code)

        missing_csrf = self.client.post(
            "/api/player-account/avatar",
            data={
                "expected_profile_revision": str(profile["profile_revision"]),
                "avatar": (BytesIO(b"not-an-image"), "avatar.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(403, missing_csrf.status_code)

        invalid = self.client.post(
            "/api/player-account/avatar",
            data={
                "expected_profile_revision": str(profile["profile_revision"]),
                "avatar": (BytesIO(b"not-an-image"), "avatar.png"),
            },
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(400, invalid.status_code)
        self.assertEqual("AVATAR_INVALID", invalid.get_json()["code"])

        source = BytesIO()
        Image.new("RGB", (900, 450), (32, 116, 190)).save(source, format="PNG")
        uploaded = self.client.post(
            "/api/player-account/avatar",
            data={
                "expected_profile_revision": str(profile["profile_revision"]),
                "avatar": (BytesIO(source.getvalue()), "gallery-image.png"),
            },
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(200, uploaded.status_code)
        uploaded_profile = uploaded.get_json()["account"]["profile"]
        self.assertEqual(profile["profile_revision"] + 1, uploaded_profile["profile_revision"])
        avatar_url = uploaded_profile["avatar_url"]
        self.assertTrue(avatar_url.startswith("https://queue.example.test/api/player-avatars/"))

        avatar_response = self.client.get(urlsplit(avatar_url).path)
        self.assertEqual(200, avatar_response.status_code)
        self.assertEqual("image/webp", avatar_response.mimetype)
        self.assertIn("immutable", avatar_response.headers["Cache-Control"])
        self.assertEqual("nosniff", avatar_response.headers["X-Content-Type-Options"])
        avatar_bytes = avatar_response.get_data()
        avatar_response.close()
        with Image.open(BytesIO(avatar_bytes)) as processed:
            self.assertEqual("WEBP", processed.format)
            self.assertEqual((512, 512), processed.size)

        terminal_profiles = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        )
        self.assertEqual(200, terminal_profiles.status_code)
        self.assertEqual(
            avatar_url,
            terminal_profiles.get_json()["profiles"][0]["avatar_url"],
        )
        current = self.client.get("/api/player-account")
        self.assertEqual(avatar_url, current.get_json()["account"]["profile"]["avatar_url"])

        reuploaded = self.client.post(
            "/api/player-account/avatar",
            data={
                "expected_profile_revision": str(uploaded_profile["profile_revision"]),
                "avatar": (BytesIO(source.getvalue()), "gallery-image.png"),
            },
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(200, reuploaded.status_code)
        reuploaded_profile = reuploaded.get_json()["account"]["profile"]
        self.assertNotEqual(avatar_url, reuploaded_profile["avatar_url"])
        self.assertEqual(
            uploaded_profile["profile_revision"] + 1,
            reuploaded_profile["profile_revision"],
        )
        old_avatar_response = self.client.get(urlsplit(avatar_url).path)
        self.assertEqual(200, old_avatar_response.status_code)
        old_avatar_response.close()
        terminal_profiles = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        )
        self.assertEqual(
            reuploaded_profile["avatar_url"],
            terminal_profiles.get_json()["profiles"][0]["avatar_url"],
        )

    def test_avatar_pixel_limit_is_checked_before_image_decode(self):
        source = MagicMock(width=5001, height=5001)

        with patch("PIL.Image.open", return_value=source):
            with self.assertRaises(ValidationError) as raised:
                normalize_avatar_upload(b"image-header")

        self.assertEqual("AVATAR_INVALID", raised.exception.code)
        source.load.assert_not_called()

    def test_avatar_decompression_bomb_warning_is_reported_as_invalid(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed in this test environment")

        with patch(
            "PIL.Image.open",
            side_effect=Image.DecompressionBombWarning("suspicious image dimensions"),
        ):
            with self.assertRaises(ValidationError) as raised:
                normalize_avatar_upload(b"image-header")

        self.assertEqual("AVATAR_INVALID", raised.exception.code)

    def test_bound_player_account_cannot_be_rebound_and_validation_uses_http_errors(self):
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        stale_binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        first_binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        first = self.client.post(
            f"/api/player-account/bindings/{first_binding['binding_token']}/complete",
            json={"password": "first-password"},
        )
        csrf = self.client.get_cookie("maimai_q_session_csrf").value
        profile = first.get_json()["account"]["profile"]
        missing_csrf = self.client.patch(
            "/api/player-account/profile",
            json={
                "expected_profile_revision": profile["profile_revision"],
                "visited_venues_public": False,
            },
        )
        customized = self.client.patch(
            "/api/player-account/profile",
            json={
                "expected_profile_revision": profile["profile_revision"],
                "qq_visibility": "TERMINAL_ONLY",
                "visited_venues_public": False,
                "terminal_editing_allowed": True,
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(403, missing_csrf.status_code)
        self.assertEqual("CSRF_TOKEN_INVALID", missing_csrf.get_json()["code"])
        self.assertEqual(200, customized.status_code)

        repeated_binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        self.assertEqual(409, repeated_binding.status_code)
        self.assertEqual(
            "PLAYER_ACCOUNT_ALREADY_BOUND", repeated_binding.get_json()["code"]
        )

        # Simulate a binding page issued before another request completed the binding.
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE player_binding_session SET invalidated_at = NULL WHERE token_hash IS NOT NULL AND consumed_at IS NULL"
            )
            connection.commit()
        finally:
            connection.close()
        stale_page = self.client.get(
            f"/api/player-account/bindings/{stale_binding['binding_token']}"
        )
        stale_completion = self.client.post(
            f"/api/player-account/bindings/{stale_binding['binding_token']}/complete",
            json={"password": "second-password"},
        )
        self.assertEqual(409, stale_page.status_code)
        self.assertEqual("PLAYER_ACCOUNT_ALREADY_BOUND", stale_page.get_json()["code"])
        self.assertEqual(409, stale_completion.status_code)
        self.assertEqual(
            "PLAYER_ACCOUNT_ALREADY_BOUND", stale_completion.get_json()["code"]
        )

        invalid_password_change = self.client.post(
            "/api/player-account/password",
            json={
                "current_password": "first-password",
                "new_password": "short",
                "new_password_confirmation": "short",
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(400, invalid_password_change.status_code)
        self.assertEqual("PASSWORD_TOO_SHORT", invalid_password_change.get_json()["code"])

        fresh_client = self.app.test_client()
        original_login = fresh_client.post(
            "/api/player-account/login",
            json={"qq": "12345678", "password": "first-password"},
        )
        attacker_login = self.app.test_client().post(
            "/api/player-account/login",
            json={"qq": "12345678", "password": "second-password"},
        )
        self.assertEqual(200, original_login.status_code)
        self.assertEqual(401, attacker_login.status_code)

    def test_unbound_profile_invalidates_stale_account_and_sessions(self):
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        completed = self.client.post(
            f"/api/player-account/bindings/{binding['binding_token']}/complete",
            json={"password": "bound-password"},
        )
        self.assertEqual(201, completed.status_code)

        # A stale imported database can retain credentials after the profile
        # itself has been marked unbound. The next profile sync must remove the
        # orphaned account and revoke the session instead of leaving a login
        # path that bypasses the current binding state.
        connection = sqlite3.connect(self.database_path)
        try:
            profile_scope_id = connection.execute(
                """
                SELECT profile_scope_id FROM player_account
                WHERE profile_id = ?
                """,
                (self.profile_id,),
            ).fetchone()[0]
            connection.execute(
                """
                UPDATE player_profile
                SET web_account_bound = 0,
                    terminal_editing_allowed = 1,
                    web_profile_revision = 0
                WHERE device_id = ? AND profile_id = ?
                """,
                (profile_scope_id, self.profile_id),
            )
            connection.commit()
        finally:
            connection.close()

        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            self.assertIsNone(
                connection.execute(
                    """
                    SELECT account_id FROM player_account
                    WHERE profile_scope_id = ? AND profile_id = ?
                    """,
                    (profile_scope_id, self.profile_id),
                ).fetchone()
            )
        finally:
            connection.close()

        current = self.client.get("/api/player-account")
        self.assertEqual(401, current.status_code, current.get_json())
        fresh_login = self.app.test_client().post(
            "/api/player-account/login",
            json={"qq": "12345678", "password": "bound-password"},
        )
        self.assertEqual(401, fresh_login.status_code)

        # The profile can be bound again after the stale account is removed.
        rebound = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        self.assertEqual(201, rebound.status_code)

    def test_a_binding_page_survives_the_terminals_next_upload(self):
        # Review 2026-11-27: every upload invalidated the open binding sessions of all unbound
        # profiles, so the QR code died within 30 seconds, before the password could be typed.
        snapshot = self.remote_ready_snapshot(revision=90, with_registration=True)
        self.publish(snapshot)
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        self.assertEqual(201, binding.status_code, binding.get_json())
        token = binding.get_json()["binding_token"]

        # The terminal uploads again: a heartbeat with the same content, then a queue change.
        self.publish(self.remote_ready_snapshot(revision=91, with_registration=True))
        self.publish(self.remote_ready_snapshot(revision=92, with_registration=False))

        opened = self.client.get(f"/api/player-account/bindings/{token}")
        self.assertEqual(200, opened.status_code, opened.get_json())
        completed = self.client.post(
            f"/api/player-account/bindings/{token}/complete",
            json={"password": "first-password"},
        )
        self.assertEqual(201, completed.status_code, completed.get_json())

    def test_binding_cleans_an_orphan_account_before_recreating_session(self):
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                """
                INSERT INTO player_account
                    (account_id, profile_scope_id, profile_id, password_salt,
                     password_hash, created_at, updated_at, password_changed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "orphan-account",
                    self.app.config["PROFILE_SCOPE_ID"],
                    self.profile_id,
                    b"orphan-salt",
                    b"orphan-hash",
                    1,
                    1,
                    1,
                ),
            )
            connection.execute(
                "UPDATE player_profile SET web_account_bound = 0 WHERE profile_id = ?",
                (self.profile_id,),
            )
            connection.commit()
        finally:
            connection.close()

        binding_response = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        self.assertEqual(201, binding_response.status_code)
        completed = self.client.post(
            f"/api/player-account/bindings/{binding_response.get_json()['binding_token']}/complete",
            json={"password": "recreated-password"},
        )
        self.assertEqual(201, completed.status_code)
        self.assertEqual(
            "12345678",
            completed.get_json()["account"]["profile"]["qq_number"],
        )

    def test_logged_in_player_can_submit_leave_queue_with_confirmed_registration_state(self):
        snapshot = self.remote_ready_snapshot(with_registration=True)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        completed = self.client.post(
            f"/api/player-account/bindings/{binding['binding_token']}/complete",
            json={"password": "player-password"},
        )
        self.assertEqual(201, completed.status_code)

        queue_payload = self.client.get("/api/player-account/queue").get_json()
        queue = queue_payload["queue"]
        registration = queue_payload["registrations"][0]
        csrf = self.client.get_cookie("maimai_q_session_csrf").value
        command = self.client.post(
            "/api/player-account/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000778",
                "operation": "LEAVE_QUEUE",
                "expected_queue_id": queue["queue_id"],
                "expected_registration_id": registration["registration_id"],
                "expected_machine_id": registration["machine_id"],
                "expected_position": registration["position"],
                "expected_fixed_pair_id": registration["fixed_pair_id"],
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
                "expected_machine_configuration_revision": queue[
                    "machine_configuration_revision"
                ],
                "expected_machine_stable_id": registration["machine_stable_id"],
            },
            headers={"X-CSRF-Token": csrf},
        )

        self.assertEqual(202, command.status_code)
        self.assertEqual("LEAVE_QUEUE", command.get_json()["payload"]["operation"])
        self.assertTrue(command.get_json()["payload"]["profile_identity_verified"])

    def test_bound_profile_accepts_only_terminal_confirmed_bot_updates(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        venue_id = self.client.get(
            "/api/queue-terminal/installation", headers=self.headers
        ).get_json()["venue"]["id"]
        snapshot["venue"] = {"id": venue_id}
        schema_eight_headers = self.schema_eight_terminal_headers()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=schema_eight_headers
            ).status_code,
        )
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=schema_eight_headers,
        ).get_json()
        self.assertEqual(
            201,
            self.client.post(
                f"/api/player-account/bindings/{binding['binding_token']}/complete",
                json={"password": "account-password"},
            ).status_code,
        )
        synced_profile = self.client.get(
            "/api/queue-terminal/profiles", headers=schema_eight_headers
        ).get_json()["profiles"][0]

        command_id = "00000000-0000-0000-0000-000000000776"
        created = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "Bot 修改昵称",
                "notify_queue_changes": False,
            },
            headers=self.bot_headers,
        )
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=schema_eight_headers
        ).get_json()["commands"]
        acknowledged = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "APPLIED", "detail": "玩家资料已由终端更新。"},
            headers=schema_eight_headers,
        )
        self.assertEqual(202, created.status_code)
        self.assertEqual([command_id], [command["command_id"] for command in commands])
        self.assertEqual(200, acknowledged.status_code)

        updated_snapshot = copy.deepcopy(snapshot)
        updated_snapshot["revision"] = 5
        updated_profile = {
            key: value
            for key, value in synced_profile.items()
            if key not in {"public_player_id_aliases", "synced_at"}
        }
        updated_profile.update(
            nickname="Bot 修改昵称",
            notify_queue_changes=False,
            profile_revision=synced_profile["profile_revision"] + 1,
            updated_at=synced_profile["updated_at"] + 1,
        )
        updated_snapshot["private_player_profiles"] = [updated_profile]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status",
                json=updated_snapshot,
                headers=schema_eight_headers,
            ).status_code,
        )
        stored = self.client.post(
            "/api/queue-bot/profiles",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()["profiles"][0]
        self.assertEqual("Bot 修改昵称", stored["nickname"])
        self.assertFalse(stored["notify_queue_changes"])

    def test_recent_player_usage_history_round_trips_and_legacy_updates_preserve_it(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        snapshot["venue"] = {
            "id": self.client.get(
                "/api/queue-terminal/installation", headers=self.headers
            ).get_json()["venue"]["id"]
        }
        profile = snapshot["private_player_profiles"][0]
        day = 86_400_000
        # Several registrations on one day are one visit, its first time (推荐排序, 2026-11-30).
        profile["recent_usage_at"] = [
            700_000, 850_000, 900_000, 2 * day, 2 * day + 3_600_000, 3 * day,
        ]
        kept = [700_000, 2 * day, 3 * day]
        headers = self.schema_eight_terminal_headers()

        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=headers
            ).status_code,
        )
        synced = self.client.get(
            "/api/queue-terminal/profiles", headers=headers
        ).get_json()["profiles"][0]
        self.assertEqual(kept, synced["recent_usage_at"])

        legacy_update = copy.deepcopy(snapshot)
        legacy_update["revision"] = 5
        legacy_profile = legacy_update["private_player_profiles"][0]
        legacy_profile.pop("recent_usage_at")
        legacy_profile["profile_revision"] += 1
        legacy_profile["updated_at"] += 1
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=legacy_update, headers=headers
            ).status_code,
        )
        preserved = self.client.get(
            "/api/queue-terminal/profiles", headers=headers
        ).get_json()["profiles"][0]
        self.assertEqual(kept, preserved["recent_usage_at"])

    def test_a_history_from_before_is_not_saved_again_until_there_is_a_new_day(self):
        day = 86_400_000
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        headers = self.schema_eight_terminal_headers()
        snapshot["venue"] = {"id": headers["X-Queue-Venue-ID"]}
        profile = snapshot["private_player_profiles"][0]
        raw = [2 * day, 2 * day + 3_600_000, 3 * day, 3 * day + 3_600_000]
        profile.update(recent_usage_at=raw, last_used_at=raw[-1])

        def upload(history, revision, last_used_at=raw[-1]):
            snapshot["revision"] = revision
            profile.update(recent_usage_at=history, last_used_at=last_used_at)
            answer = self.client.post("/api/queue-status", json=snapshot, headers=headers)
            self.assertEqual(204, answer.status_code, answer.get_json())
            stored = self.client.get(
                "/api/queue-terminal/profiles", headers=headers
            ).get_json()["profiles"][0]
            return stored["profile_revision"], stored["recent_usage_at"]

        first_revision, _ = upload(raw, 4)
        # As the server kept it before.
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE player_profile SET recent_usage_at = ? WHERE profile_id = ?",
                (json.dumps(raw, separators=(",", ":")), profile["profile_id"]),
            )
            connection.commit()
        finally:
            connection.close()
        # An older terminal sends every registration, a newer one the days: no new revision.
        self.assertEqual(first_revision, upload(raw, 5)[0])
        self.assertEqual(first_revision, upload([2 * day, 3 * day], 6)[0])
        # A new day is one, and from then on the days are kept.
        revision, history = upload([2 * day, 3 * day, 5 * day], 7, last_used_at=5 * day)
        self.assertEqual(first_revision + 1, revision)
        self.assertEqual([2 * day, 3 * day, 5 * day], history)

    def test_usage_history_keeps_days_and_not_registrations(self):
        day = 86_400_000
        # 01:30 in China belongs to the day before, 05:30 to the new one.
        night, morning = 10 * day - 8 * 3_600_000 + 5_400_000, 10 * day - 8 * 3_600_000 + 19_800_000
        self.assertEqual(
            [night - 4 * 3_600_000, morning],
            first_usage_of_each_day([night, morning, night - 4 * 3_600_000, morning + 60_000]),
        )
        many = [d * day + hour * 3_600_000 for d in range(1, 21) for hour in (4, 6)]
        self.assertEqual(
            [d * day + 4 * 3_600_000 for d in range(5, 21)], first_usage_of_each_day(many)
        )

    def test_recent_player_usage_history_is_bounded_and_validated(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        snapshot["venue"] = {
            "id": self.client.get(
                "/api/queue-terminal/installation", headers=self.headers
            ).get_json()["venue"]["id"]
        }
        headers = self.schema_eight_terminal_headers()

        for invalid_history in ([1] * 17, "900000", [0]):
            with self.subTest(invalid_history=invalid_history):
                invalid = copy.deepcopy(snapshot)
                invalid["private_player_profiles"][0][
                    "recent_usage_at"
                ] = invalid_history
                response = self.client.post(
                    "/api/queue-status", json=invalid, headers=headers
                )
                self.assertEqual(400, response.status_code)

    def test_schema_eight_private_terminal_routes_require_the_active_venue(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        missing = {**self.headers, "X-Queue-Schema-Version": "8"}
        mismatched = {
            **missing,
            "X-Queue-Venue-ID": "00000000-0000-0000-0000-000000000099",
        }

        for endpoint in (
            "/api/queue-terminal/profiles",
            "/api/queue-terminal/commands",
        ):
            missing_response = self.client.get(endpoint, headers=missing)
            mismatched_response = self.client.get(endpoint, headers=mismatched)
            allowed_response = self.client.get(
                endpoint, headers=self.schema_eight_terminal_headers()
            )
            self.assertEqual(409, missing_response.status_code)
            self.assertEqual("VENUE_ID_REQUIRED", missing_response.get_json()["code"])
            self.assertEqual(409, mismatched_response.status_code)
            self.assertEqual("VENUE_MISMATCH", mismatched_response.get_json()["code"])
            self.assertEqual(200, allowed_response.status_code)

        mobile_payload = {
            "request_id": "00000000-0000-0000-0000-000000000801",
            "queue_id": snapshot["queue_id"],
            "machine_id": "A",
        }
        self.assertEqual(
            409,
            self.client.post(
                "/api/queue-terminal/mobile-registration-sessions",
                json=mobile_payload,
                headers=missing,
            ).status_code,
        )
        self.assertEqual(
            201,
            self.client.post(
                "/api/queue-terminal/mobile-registration-sessions",
                json=mobile_payload,
                headers=self.schema_eight_terminal_headers(),
            ).status_code,
        )

    def test_schema_eight_snapshot_requires_a_matching_venue_object(self):
        snapshot = self.remote_ready_snapshot(revision=3)
        snapshot["schema_version"] = 8
        snapshot.pop("venue", None)

        missing = self.client.post(
            "/api/queue-status",
            json=snapshot,
            headers=self.schema_eight_terminal_headers(),
        )

        self.assertEqual(409, missing.status_code)
        self.assertEqual("VENUE_ID_REQUIRED", missing.get_json()["code"])

        snapshot["venue"] = {
            "id": "00000000-0000-0000-0000-000000000099",
        }
        mismatched = self.client.post(
            "/api/queue-status",
            json=snapshot,
            headers=self.schema_eight_terminal_headers(),
        )

        self.assertEqual(409, mismatched.status_code)
        self.assertEqual("VENUE_MISMATCH", mismatched.get_json()["code"])

    def test_schema_eight_requires_matching_body_and_header_versions(self):
        snapshot = self.remote_ready_snapshot(revision=41)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        snapshot["venue"] = {
            "id": self.client.get(
                "/api/queue-terminal/installation", headers=self.headers
            ).get_json()["venue"]["id"]
        }

        header_without_schema = {
            key: value
            for key, value in self.headers.items()
            if key != "X-Queue-Schema-Version"
        }
        cases = (
            (
                "schema 8 正文加 schema 7 请求头",
                {**self.headers, "X-Queue-Schema-Version": "7"},
                "SCHEMA_VERSION_MISMATCH",
            ),
            (
                "schema 8 正文不带请求头",
                header_without_schema,
                "SCHEMA_VERSION_REQUIRED",
            ),
            (
                "schema 8 正文加无效请求头",
                {**self.headers, "X-Queue-Schema-Version": "invalid"},
                "SCHEMA_VERSION_INVALID",
            ),
        )
        for label, headers, code in cases:
            with self.subTest(label=label):
                response = self.client.post(
                    "/api/queue-status", json=copy.deepcopy(snapshot), headers=headers
                )
                self.assertEqual(400, response.status_code)
                self.assertEqual(code, response.get_json()["code"])

        schema_seven_snapshot = copy.deepcopy(snapshot)
        schema_seven_snapshot["schema_version"] = 7
        schema_seven_snapshot.pop("venue", None)
        schema_seven_headers = {**self.headers, "X-Queue-Schema-Version": "7"}
        accepted = self.client.post(
            "/api/queue-status",
            json=schema_seven_snapshot,
            headers=schema_seven_headers,
        )
        self.assertEqual(204, accepted.status_code)

        wrong_modern_header = {**self.headers, "X-Queue-Schema-Version": "8"}
        rejected = self.client.post(
            "/api/queue-status",
            json=schema_seven_snapshot,
            headers=wrong_modern_header,
        )
        self.assertEqual(400, rejected.status_code)
        self.assertEqual("SCHEMA_VERSION_MISMATCH", rejected.get_json()["code"])

    def test_legacy_snapshot_is_assigned_to_the_active_venue(self):
        published = self.client.post(
            "/api/queue-status", json=self.snapshot(), headers=self.headers
        )
        installation = self.client.get(
            "/api/queue-terminal/installation", headers=self.headers
        ).get_json()
        public_snapshot = self.client.get("/api/queue-status").get_json()
        connection = sqlite3.connect(self.database_path)
        try:
            stored_venue_id = connection.execute(
                "SELECT venue_id FROM queue_snapshot WHERE id = 1"
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertEqual(204, published.status_code)
        self.assertEqual(installation["venue"]["id"], public_snapshot["venue"]["id"])
        self.assertEqual(installation["venue"]["id"], stored_venue_id)

    def test_player_public_id_collision_is_reassigned_and_synced_back(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        snapshot["venue"] = {
            "id": self.client.get(
                "/api/queue-terminal/installation", headers=self.headers
            ).get_json()["venue"]["id"]
        }
        first_profile = snapshot["private_player_profiles"][0]
        first_profile["public_player_id"] = "012345"
        second_profile = copy.deepcopy(first_profile)
        second_profile.update(
            profile_id="00000000-0000-0000-0000-000000000902",
            public_player_id="012345",
            nickname="另一位玩家",
            qq_number="87654321",
        )
        snapshot["private_player_profiles"] = [first_profile, second_profile]

        published = self.client.post(
            "/api/queue-status", json=snapshot,
            headers=self.schema_eight_terminal_headers()
        )
        synced = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        ).get_json()["profiles"]
        public_ids = {
            profile["profile_id"]: profile["public_player_id"] for profile in synced
        }

        self.assertEqual(204, published.status_code)
        self.assertEqual("012345", public_ids[self.profile_id])
        self.assertRegex(
            public_ids["00000000-0000-0000-0000-000000000902"], r"^\d{6}$"
        )
        self.assertNotEqual(
            public_ids[self.profile_id],
            public_ids["00000000-0000-0000-0000-000000000902"],
        )

    def test_profile_bound_on_another_server_is_unbound_and_synced_back(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        snapshot["venue"] = {
            "id": self.client.get(
                "/api/queue-terminal/installation", headers=self.headers
            ).get_json()["venue"]["id"]
        }
        profile = snapshot["private_player_profiles"][0]
        profile.update(
            public_player_id="012345",
            web_account_bound=True,
            terminal_editing_allowed=False,
            visited_venues_public=False,
            web_profile_revision=3,
        )

        published = self.client.post(
            "/api/queue-status",
            json=snapshot,
            headers=self.schema_eight_terminal_headers(),
        )
        synced = self.client.get(
            "/api/queue-terminal/profiles",
            headers=self.schema_eight_terminal_headers(),
        ).get_json()["profiles"][0]

        self.assertEqual(204, published.status_code)
        self.assertFalse(synced["web_account_bound"])
        self.assertTrue(synced["terminal_editing_allowed"])
        self.assertTrue(synced["visited_venues_public"])
        self.assertEqual(0, synced["web_profile_revision"])
        self.assertEqual(profile["profile_revision"] + 1, synced["profile_revision"])
        self.assertGreaterEqual(synced["updated_at"], profile["updated_at"])

    def test_historical_player_public_id_is_never_promoted_back_to_current(self):
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        snapshot["venue"] = {
            "id": self.client.get(
                "/api/queue-terminal/installation", headers=self.headers
            ).get_json()["venue"]["id"]
        }
        profile = snapshot["private_player_profiles"][0]
        profile["public_player_id"] = "012345"
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                """
                INSERT INTO player_public_id_alias
                    (profile_scope_id, public_player_id, canonical_profile_id, created_at)
                VALUES (?, '012345', ?, 1)
                """,
                (self.app.config["PROFILE_SCOPE_ID"], self.profile_id),
            )
            connection.commit()
        finally:
            connection.close()

        published = self.client.post(
            "/api/queue-status", json=snapshot,
            headers=self.schema_eight_terminal_headers()
        )
        synced = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        ).get_json()["profiles"][0]

        self.assertEqual(204, published.status_code)
        self.assertNotEqual("012345", synced["public_player_id"])
        self.assertEqual(["012345"], synced["public_player_id_aliases"])

    def test_self_hosted_defaults_do_not_point_to_maintainer_site(self):
        with tempfile.TemporaryDirectory() as directory:
            isolated = create_app(
                {
                    "TESTING": True,
                    "DATABASE_PATH": str(Path(directory) / "queue.db"),
                    "SYNC_TOKEN": self.sync_token,
                    "BOT_TOKEN": self.bot_token,
                }
            )
            self.assertEqual("", isolated.config["CORS_ORIGIN"])
            self.assertEqual("", isolated.config["PUBLIC_SITE_URL"])

    def test_mobile_registration_fails_closed_without_public_site_url(self):
        snapshot = self.remote_ready_snapshot(revision=1)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        self.app.config["PUBLIC_SITE_URL"] = ""
        response = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000999",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        )
        self.assertEqual(503, response.status_code)
        self.assertIn("网页端地址", response.get_json()["error"])

    def test_invalid_token_configuration_fails_closed_but_health_stays_available(self):
        self.app.config["SYNC_TOKEN"] = "s" * 31
        short_sync = self.client.post(
            "/api/queue-status",
            json=self.snapshot(),
            headers={**self.headers, "Authorization": f"Bearer {'s' * 31}"},
        )
        health = self.client.get("/healthz")

        self.app.config["SYNC_TOKEN"] = self.sync_token
        self.app.config["BOT_TOKEN"] = "b" * 31
        terminal_with_invalid_bot = self.client.post(
            "/api/queue-status", json=self.snapshot(), headers=self.headers
        )
        short_bot = self.client.get(
            "/api/queue-bot/profiles",
            headers={"Authorization": f"Bearer {'b' * 31}"},
        )
        self.app.config["BOT_TOKEN"] = ""
        missing_bot = self.client.get(
            "/api/queue-bot/profiles",
            headers={"Authorization": "Bearer any-value"},
        )
        self.app.config["SYNC_TOKEN"] = ""
        self.app.config["BOT_TOKEN"] = self.bot_token
        bot_with_missing_sync = self.client.get(
            "/api/queue-bot/profiles", headers=self.bot_headers
        )
        missing_sync = self.client.post(
            "/api/queue-status",
            json=self.snapshot(revision=5),
            headers={"Authorization": "Bearer any-value", "X-Device-ID": "terminal-1"},
        )

        self.assertEqual(503, short_sync.status_code)
        self.assertEqual(
            {"ok": False, "error": "服务器认证配置无效。"}, short_sync.get_json()
        )
        self.assertNotIn("s" * 31, short_sync.get_data(as_text=True))
        self.assertEqual(200, health.status_code)
        self.assertEqual(204, terminal_with_invalid_bot.status_code)
        self.assertEqual(503, short_bot.status_code)
        self.assertEqual(503, missing_bot.status_code)
        self.assertEqual(
            {"ok": False, "error": "服务器认证配置无效。"}, missing_bot.get_json()
        )
        self.assertEqual(200, bot_with_missing_sync.status_code)
        self.assertEqual(503, missing_sync.status_code)

    def test_health_rejects_an_incomplete_database_migration(self):
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute("ALTER TABLE queue_event RENAME TO queue_event_current")
            connection.execute(
                """
                CREATE TABLE queue_event (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    queue_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    occurred_at INTEGER NOT NULL,
                    machine_id TEXT,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    registration_ids TEXT NOT NULL,
                    UNIQUE(queue_id, event_id)
                )
                """
            )
            connection.commit()
        finally:
            connection.close()

        response = self.client.get("/healthz")

        self.assertEqual(503, response.status_code)
        self.assertEqual("database_schema_not_ready", response.get_json()["error"])

    def test_identical_terminal_and_bot_tokens_disable_both_private_roles(self):
        shared_token = "x" * 32
        self.app.config["SYNC_TOKEN"] = shared_token
        self.app.config["BOT_TOKEN"] = shared_token

        terminal_response = self.client.post(
            "/api/queue-status",
            json=self.snapshot(),
            headers={**self.headers, "Authorization": f"Bearer {shared_token}"},
        )
        bot_response = self.client.get(
            "/api/queue-bot/profiles",
            headers={"Authorization": f"Bearer {shared_token}"},
        )

        self.assertEqual(503, terminal_response.status_code)
        self.assertEqual(503, bot_response.status_code)
        self.assertEqual(terminal_response.get_json(), bot_response.get_json())
        self.assertNotIn(shared_token, terminal_response.get_data(as_text=True))

    def test_token_minimum_uses_utf8_byte_length(self):
        multibyte_token = "é" * 16
        self.assertEqual(32, len(multibyte_token.encode("utf-8")))
        self.app.config["SYNC_TOKEN"] = multibyte_token

        response = self.client.post(
            "/api/queue-status",
            json=self.snapshot(),
            headers={**self.headers, "Authorization": f"Bearer {multibyte_token}"},
        )

        self.assertEqual(204, response.status_code)

    def test_migrates_command_claim_and_event_recipient_retention_columns(self):
        legacy_database_path = str(
            Path(self.temporary_directory.name) / "legacy-queue.db"
        )
        connection = sqlite3.connect(legacy_database_path)
        try:
            connection.executescript(
                """
                CREATE TABLE terminal_command (
                    command_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    command_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    completed_at INTEGER,
                    result_detail TEXT
                );
                CREATE TABLE queue_event_recipient (
                    queue_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    registration_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    qq_number TEXT NOT NULL,
                    PRIMARY KEY(queue_id, event_id, registration_id)
                );
                CREATE TABLE queue_event (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    queue_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    occurred_at INTEGER NOT NULL,
                    machine_id TEXT,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    registration_ids TEXT NOT NULL,
                    UNIQUE(queue_id, event_id)
                );
                """
            )
            connection.execute(
                """
                INSERT INTO terminal_command
                    (command_id, device_id, command_type, payload, status,
                     created_at, completed_at, result_detail)
                VALUES (?, ?, ?, ?, 'REJECTED', ?, ?, ?)
                """,
                (
                    "00000000-0000-0000-0000-000000000700",
                    "terminal-1",
                    "UPDATE_PLAYER_PROFILE",
                    '{"profile_id":"00000000-0000-0000-0000-000000000901"}',
                    100,
                    200,
                    "终端未在有效时间内处理这次修改，请重新提交。",
                ),
            )
            connection.execute(
                """
                INSERT INTO queue_event
                    (queue_id, event_id, occurred_at, machine_id, event_type,
                     title, detail, registration_ids)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "00000000-0000-0000-0000-000000000001",
                    "00000000-0000-0000-0000-000000000101",
                    100,
                    "A",
                    "OTHER",
                    "旧事件",
                    "旧事件说明。",
                    "[]",
                ),
            )
            connection.execute(
                """
                INSERT INTO queue_event_recipient
                    (queue_id, event_id, registration_id, profile_id, qq_number)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    "00000000-0000-0000-0000-000000000001",
                    "00000000-0000-0000-0000-000000000101",
                    "a" * 24,
                    self.profile_id,
                    "12345678",
                ),
            )
            connection.commit()
        finally:
            connection.close()

        create_app(
            {
                "TESTING": True,
                "DATABASE_PATH": legacy_database_path,
                "SYNC_TOKEN": self.sync_token,
                "BOT_TOKEN": self.bot_token,
            }
        )
        connection = sqlite3.connect(legacy_database_path)
        try:
            command_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(terminal_command)")
            }
            snapshot_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(queue_snapshot)")
            }
            recipient_columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(queue_event_recipient)")
            }
            event_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(queue_event)")
            }
            result_source = connection.execute(
                "SELECT result_source FROM terminal_command"
            ).fetchone()[0]
            stored_at = connection.execute(
                "SELECT stored_at FROM queue_event_recipient"
            ).fetchone()[0]
            operation_source = connection.execute(
                "SELECT operation_source FROM queue_event"
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertTrue(
            {
                "claimed_at",
                "claimed_terminal",
                "claimed_instance",
                "result_registration_id",
                "result_source",
            }
            <= command_columns
        )
        self.assertTrue(
            {"instance_id", "instance_generation"} <= snapshot_columns
        )
        self.assertIn("stored_at", recipient_columns)
        self.assertIn("operation_source", event_columns)
        self.assertIn("notification_categories", event_columns)
        self.assertIn("machine_stable_id", event_columns)
        self.assertIn("machine_name", event_columns)
        self.assertEqual("SERVER_TIMEOUT", result_source)
        self.assertEqual("ON_SITE_TERMINAL", operation_source)
        self.assertGreater(stored_at, 0)

    def test_migrates_legacy_service_identity_without_losing_bot_qq(self):
        legacy_database_path = str(
            Path(self.temporary_directory.name) / "legacy-service-identity.db"
        )
        connection = sqlite3.connect(legacy_database_path)
        try:
            connection.execute(
                """
                CREATE TABLE service_identity (
                    profile_scope_id TEXT PRIMARY KEY,
                    bot_qq TEXT NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            connection.execute(
                "INSERT INTO service_identity VALUES ('default', '87654321', 123)"
            )
            connection.commit()
        finally:
            connection.close()

        initialize_database(legacy_database_path)

        connection = sqlite3.connect(legacy_database_path)
        try:
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(service_identity)")
            }
            row = connection.execute(
                """
                SELECT bot_qq, bot_version, bot_version_updated_at,
                       website_version, website_version_updated_at, updated_at
                FROM service_identity WHERE profile_scope_id = 'default'
                """
            ).fetchone()
        finally:
            connection.close()

        self.assertTrue(
            {
                "bot_version",
                "bot_version_updated_at",
                "website_version",
                "website_version_updated_at",
            }
            <= columns
        )
        self.assertEqual(("87654321", None, None, None, None, 123), row)

    def test_player_public_id_migration_is_unique_and_idempotent(self):
        legacy_database_path = str(
            Path(self.temporary_directory.name) / "legacy-player-public-id.db"
        )
        connection = sqlite3.connect(legacy_database_path)
        try:
            connection.execute(
                """
                CREATE TABLE player_profile (
                    device_id TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    nickname TEXT NOT NULL,
                    gender TEXT NOT NULL,
                    default_preference TEXT NOT NULL,
                    qq_number TEXT,
                    usage_count INTEGER NOT NULL,
                    last_used_at INTEGER,
                    profile_revision INTEGER NOT NULL DEFAULT 1,
                    created_at INTEGER NOT NULL,
                    profile_updated_at INTEGER NOT NULL,
                    public_player_id TEXT,
                    received_at INTEGER NOT NULL,
                    PRIMARY KEY(device_id, profile_id)
                )
                """
            )
            connection.executemany(
                """
                INSERT INTO player_profile
                    (device_id, profile_id, nickname, gender, default_preference,
                     qq_number, usage_count, last_used_at, profile_revision,
                     created_at, profile_updated_at, public_player_id, received_at)
                VALUES ('default', ?, ?, 'UNDISCLOSED', 'OPEN_TO_JOIN', NULL,
                        0, NULL, 1, 1, 1, ?, 1)
                """,
                [
                    ("00000000-0000-0000-0000-000000000901", "甲", "000123"),
                    ("00000000-0000-0000-0000-000000000902", "乙", "000123"),
                    ("00000000-0000-0000-0000-000000000903", "丙", None),
                ],
            )
            connection.commit()
        finally:
            connection.close()

        initialize_database(legacy_database_path)
        connection = sqlite3.connect(legacy_database_path)
        try:
            first_pass = connection.execute(
                """
                SELECT profile_id, public_player_id FROM player_profile
                ORDER BY profile_id
                """
            ).fetchall()
        finally:
            connection.close()
        initialize_database(legacy_database_path)
        connection = sqlite3.connect(legacy_database_path)
        try:
            second_pass = connection.execute(
                """
                SELECT profile_id, public_player_id FROM player_profile
                ORDER BY profile_id
                """
            ).fetchall()
        finally:
            connection.close()

        self.assertEqual(first_pass, second_pass)
        self.assertEqual("000123", first_pass[0][1])
        self.assertEqual(3, len({row[1] for row in first_pass}))
        self.assertTrue(all(len(row[1]) == 6 and row[1].isdigit() for row in first_pass))

    def test_concurrent_workers_can_migrate_the_same_legacy_database(self):
        legacy_database_path = str(
            Path(self.temporary_directory.name) / "concurrent-legacy-queue.db"
        )
        connection = sqlite3.connect(legacy_database_path)
        try:
            connection.executescript(
                """
                PRAGMA journal_mode = WAL;
                CREATE TABLE queue_snapshot (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    queue_id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    received_at INTEGER NOT NULL
                );
                CREATE TABLE terminal_command (
                    command_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    command_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    completed_at INTEGER,
                    result_detail TEXT
                );
                """
            )
            connection.commit()
        finally:
            connection.close()

        barrier = Barrier(2)

        def migrate(_: int):
            barrier.wait()
            initialize_database(legacy_database_path)

        with ThreadPoolExecutor(max_workers=2) as executor:
            list(executor.map(migrate, range(2)))

        connection = sqlite3.connect(legacy_database_path)
        try:
            snapshot_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(queue_snapshot)")
            }
            command_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(terminal_command)")
            }
        finally:
            connection.close()

        self.assertTrue(
            {"instance_id", "instance_generation"} <= snapshot_columns
        )
        self.assertTrue(
            {"claimed_instance", "result_registration_id"} <= command_columns
        )

    def test_publishes_public_snapshot_and_drops_unknown_private_fields(self):
        snapshot = self.snapshot()
        snapshot["qq_number"] = "123456789"
        snapshot["machines"]["A"]["playing"][0]["phone_number"] = "13800138000"
        snapshot["machines"]["A"]["playing"][0]["player_profile_id"] = "private-id"

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        read = self.client.get("/api/queue-status")
        serialized = read.get_data(as_text=True)

        self.assertEqual(204, publish.status_code)
        self.assertEqual(200, read.status_code)
        self.assertNotIn("123456789", serialized)
        self.assertNotIn("13800138000", serialized)
        self.assertNotIn("private-id", serialized)
        self.assertEqual("公开昵称", read.get_json()["machines"]["A"]["playing"][0]["display_id"])
        self.assertEqual(
            800_000,
            read.get_json()["machines"]["A"]["playing"][0]["online_check_in_started_at"],
        )
        self.assertTrue(read.get_json()["terminal"]["online"])

    def test_accepts_one_to_ten_contiguous_machines(self):
        for machine_count in range(1, 11):
            snapshot = self.snapshot(revision=10 + machine_count)
            snapshot["schema_version"] = 5
            machine_ids = list("ABCDEFGHIJ")[:machine_count]
            snapshot["machines"] = {
                machine_id: snapshot["machines"].get(machine_id)
                or self.machine(name=f"测试位 · 机台 {machine_id}")
                for machine_id in machine_ids
            }

            publish = self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            )
            stored = self.client.get("/api/queue-status").get_json()

            self.assertEqual(204, publish.status_code)
            self.assertEqual(machine_ids, list(stored["machines"]))

    def test_schema_v7_preserves_stable_machine_identity_and_groups(self):
        snapshot = self.snapshot(revision=31)
        for machine_id in "CDEFGHIJ":
            snapshot["machines"][machine_id] = self.machine(
                name=f"区域 {machine_id} · 机台 {machine_id}"
            )
        self.upgrade_snapshot_to_schema_v7(
            snapshot,
            group_assignments={
                **{machine_id: "1" * 32 for machine_id in "ABCDE"},
                **{machine_id: "2" * 32 for machine_id in "FGHIJ"},
            },
            groups=[
                {"id": "1" * 32, "name": "一楼"},
                {"id": "2" * 32, "name": "二楼"},
            ],
            default_group_id="2" * 32,
        )

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        stored = self.client.get("/api/queue-status").get_json()

        self.assertEqual(204, publish.status_code)
        self.assertEqual(8, stored["schema_version"])
        self.assertEqual("2" * 32, stored["default_machine_group_id"])
        self.assertEqual(["一楼", "二楼"], [group["name"] for group in stored["machine_groups"]])
        self.assertEqual("2" * 32, stored["machines"]["J"]["group_id"])
        self.assertEqual(f"{10:032x}", stored["machines"]["J"]["stable_id"])

    def test_schema_v7_rejects_duplicate_identity_invalid_group_and_empty_group(self):
        base = self.snapshot(revision=32)
        self.upgrade_snapshot_to_schema_v7(base)
        duplicate_identity = copy.deepcopy(base)
        duplicate_identity["machines"]["B"]["stable_id"] = duplicate_identity["machines"]["A"]["stable_id"]
        invalid_group = copy.deepcopy(base)
        invalid_group["machines"]["B"]["group_id"] = "9" * 32
        empty_group = copy.deepcopy(base)
        empty_group["machine_groups"].append({"id": "8" * 32, "name": "空分组"})

        for snapshot in (duplicate_identity, invalid_group, empty_group):
            response = self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            )
            self.assertEqual(400, response.status_code)

    def test_rejects_noncontiguous_or_unknown_machine_ids(self):
        for machine_ids in (("A", "C"), ("B",), ("A", "B", "E")):
            snapshot = self.snapshot(revision=20)
            snapshot["schema_version"] = 5
            snapshot["machines"] = {
                machine_id: self.machine(name=f"测试位 · 机台 {machine_id}")
                for machine_id in machine_ids
            }

            publish = self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            )

            self.assertEqual(400, publish.status_code)

    def test_preserves_a_restarted_online_check_in_timer_without_changing_creation_time(self):
        snapshot = self.snapshot(revision=5)
        registration = snapshot["machines"]["A"]["playing"][0]
        registration["online_check_in_started_at"] = 900_000

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        stored = self.client.get("/api/queue-status").get_json()
        stored_registration = stored["machines"]["A"]["playing"][0]

        self.assertEqual(204, publish.status_code)
        self.assertEqual(800_000, stored_registration["created_at"])
        self.assertEqual(900_000, stored_registration["online_check_in_started_at"])

    def test_common_play_preview_is_public_and_does_not_count_as_a_registration(self):
        snapshot = self.remote_ready_snapshot(revision=27, with_registration=True)
        machine = snapshot["machines"]["A"]
        registration = machine["waiting_positions"][0]["registrations"][0]
        registration["preference"] = "OPEN_TO_JOIN"
        partner = self.registration("c" * 24, "预计搭档")
        partner["preference"] = "OPEN_TO_JOIN"
        machine["playing"] = [partner]
        machine["playing_started_at"] = 900_000
        machine["registration_count"] = 2
        machine["waiting_positions"][0]["common_play_preview"] = {
            "registration_id": partner["registration_id"],
            "display_id": partner["display_id"],
        }

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        public_machine = self.client.get("/api/queue-status").get_json()["machines"]["A"]
        bot_player = self.client.post(
            "/api/queue-bot/players",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()["players"][0]

        self.assertEqual(204, publish.status_code)
        self.assertEqual(2, public_machine["registration_count"])
        self.assertEqual(1, len(public_machine["waiting_positions"][0]["registrations"]))
        self.assertEqual(
            {
                "registration_id": partner["registration_id"],
                "display_id": "预计搭档",
            },
            public_machine["waiting_positions"][0]["common_play_preview"],
        )
        self.assertEqual(["预计搭档"], bot_player["co_player_display_ids"])
        self.assertEqual(
            "预计搭档", bot_player["common_play_preview_display_id"]
        )

    def test_rejects_invalid_common_play_preview_references(self):
        def snapshot_with_preview():
            snapshot = self.snapshot(revision=28)
            machine = snapshot["machines"]["A"]
            partner = machine["playing"][0]
            partner["preference"] = "OPEN_TO_JOIN"
            waiting = self.registration("c" * 24, "等待玩家")
            waiting["preference"] = "OPEN_TO_JOIN"
            machine["waiting_positions"] = [
                {
                    "index": 1,
                    "position_id": "d" * 24,
                    "fixed_pair": False,
                    "estimated_wait_minutes": 10,
                    "registrations": [waiting],
                    "common_play_preview": {
                        "registration_id": partner["registration_id"],
                        "display_id": partner["display_id"],
                    },
                }
            ]
            machine["registration_count"] = 2
            machine["waiting_position_count"] = 1
            return snapshot

        invalid_snapshots = []

        missing = snapshot_with_preview()
        missing["machines"]["A"]["waiting_positions"][0]["common_play_preview"] = {
            "registration_id": "e" * 24,
            "display_id": "不存在",
        }
        invalid_snapshots.append(("引用不存在的登记", missing))

        duplicate = snapshot_with_preview()
        position = duplicate["machines"]["A"]["waiting_positions"][0]
        position["common_play_preview"] = {
            "registration_id": position["registrations"][0]["registration_id"],
            "display_id": position["registrations"][0]["display_id"],
        }
        invalid_snapshots.append(("重复当前位置登记", duplicate))

        mismatched_name = snapshot_with_preview()
        mismatched_name["machines"]["A"]["waiting_positions"][0][
            "common_play_preview"
        ]["display_id"] = "错误昵称"
        invalid_snapshots.append(("昵称不一致", mismatched_name))

        solo = snapshot_with_preview()
        solo["machines"]["A"]["playing"][0]["preference"] = "SOLO"
        invalid_snapshots.append(("搭档要求单人游玩", solo))

        malformed = snapshot_with_preview()
        malformed["machines"]["A"]["waiting_positions"][0][
            "common_play_preview"
        ] = "invalid"
        invalid_snapshots.append(("字段类型无效", malformed))

        for label, snapshot in invalid_snapshots:
            with self.subTest(label=label):
                response = self.client.post(
                    "/api/queue-status", json=snapshot, headers=self.headers
                )
                self.assertEqual(400, response.status_code)
                self.assertIn("共同游玩预览", response.get_json()["error"])

    def paired_snapshot(self, revision=40):
        """Machines A and B form a pair; one registration waiting at A also queues at B."""
        snapshot = self.snapshot(revision=revision)
        machine_a = snapshot["machines"]["A"]
        machine_b = snapshot["machines"]["B"]
        waiting = self.registration("c" * 24, "同时排队玩家")
        waiting["also_queues_at_paired_machine"] = True
        machine_a["waiting_positions"] = [
            {
                "index": 1,
                "position_id": "d" * 24,
                "fixed_pair": False,
                "estimated_wait_minutes": 6,
                "registrations": [waiting],
                "common_play_preview": None,
            }
        ]
        machine_a["registration_count"] = 2
        machine_a["waiting_position_count"] = 1
        machine_a["paired_machine_id"] = "B"
        machine_b["playing"] = [self.registration("b" * 24, "机台乙玩家")]
        machine_b["playing_started_at"] = 900_000
        machine_b["registration_count"] = 1
        machine_b["paired_machine_id"] = "A"
        machine_b["paired_waiting_positions"] = [
            {
                "index": 7,
                "position_id": "e" * 24,
                "estimated_wait_minutes": 6,
                "registrations": [
                    {"registration_id": "c" * 24, "paired_place_preview": True}
                ],
                "common_play_preview": None,
            }
        ]
        return snapshot

    def test_paired_machine_fields_default_to_absent(self):
        publish = self.client.post(
            "/api/queue-status", json=self.snapshot(revision=39), headers=self.headers
        )
        machine = self.client.get("/api/queue-status").get_json()["machines"]["A"]

        self.assertEqual(204, publish.status_code)
        self.assertIsNone(machine["paired_machine_id"])
        self.assertIsNone(machine["paired_waiting_positions"])
        self.assertIs(False, machine["playing"][0]["also_queues_at_paired_machine"])
        self.assertIs(False, machine["playing"][0]["skips_paired_machine_this_round"])
        self.assertIs(False, machine["playing"][0]["paired_arrangement_announced"])
        self.assertIsNone(machine["playing"][0]["paired_arrangement_not_before"])

    def test_registration_that_gave_up_its_place_for_this_round_is_public(self):
        # The registration still has the player's choice on, but holds no place at B.
        snapshot = self.paired_snapshot(revision=43)
        waiting = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        waiting["skips_paired_machine_this_round"] = True
        snapshot["machines"]["B"]["paired_waiting_positions"] = None

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        machines = self.client.get("/api/queue-status").get_json()["machines"]
        published = machines["A"]["waiting_positions"][0]["registrations"][0]

        self.assertEqual(204, publish.status_code, publish.get_json())
        self.assertIs(True, published["also_queues_at_paired_machine"])
        self.assertIs(True, published["skips_paired_machine_this_round"])
        self.assertIsNone(machines["B"]["paired_waiting_positions"])
        # Registrations the terminal did not mark carry the key as false.
        self.assertIs(False, machines["A"]["playing"][0]["skips_paired_machine_this_round"])

    def test_giving_up_the_place_for_this_round_is_kept_while_the_choice_is_off(self):
        # The terminal keeps the mark when the player turns the choice off in the same round.
        snapshot = self.paired_snapshot(revision=44)
        waiting = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        waiting["also_queues_at_paired_machine"] = False
        waiting["skips_paired_machine_this_round"] = True
        snapshot["machines"]["B"]["paired_waiting_positions"] = None

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        published = self.client.get("/api/queue-status").get_json()["machines"]["A"][
            "waiting_positions"
        ][0]["registrations"][0]

        self.assertEqual(204, publish.status_code, publish.get_json())
        self.assertIs(False, published["also_queues_at_paired_machine"])
        self.assertIs(True, published["skips_paired_machine_this_round"])

    def test_wait_if_staying_is_public_for_a_registration_that_may_move(self):
        # 2026-11-28: the dialog of a preview at the other machine sets the registration's wait
        # if it stays at its machine beside its own.
        def published(revision, minutes, also_queues=True, uncertain=True):
            snapshot = self.paired_snapshot(revision=revision)
            waiting = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
            waiting["also_queues_at_paired_machine"] = also_queues
            if not also_queues:
                snapshot["machines"]["B"]["paired_waiting_positions"] = None
            if minutes is not None:
                waiting["estimated_wait_here_minutes"] = minutes
                waiting["estimated_wait_here_uncertain"] = uncertain
            response = self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            )
            machine = self.client.get("/api/queue-status").get_json()["machines"]["A"]
            return response, machine["waiting_positions"][0]["registrations"][0]

        response, registration = published(45, 28)
        self.assertEqual(204, response.status_code, response.get_json())
        self.assertEqual(28, registration["estimated_wait_here_minutes"])
        self.assertIs(True, registration["estimated_wait_here_uncertain"])

        # Older terminals leave it out.
        response, registration = published(46, None)
        self.assertEqual(204, response.status_code, response.get_json())
        self.assertIsNone(registration["estimated_wait_here_minutes"])
        self.assertIs(False, registration["estimated_wait_here_uncertain"])

        # Only a registration that may be arranged elsewhere keeps it.
        response, registration = published(47, 28, also_queues=False)
        self.assertEqual(204, response.status_code, response.get_json())
        self.assertIsNone(registration["estimated_wait_here_minutes"])
        self.assertIs(False, registration["estimated_wait_here_uncertain"])

        response, _ = published(48, -1)
        self.assertEqual(400, response.status_code)

    def test_announced_arrangement_is_public_with_its_earliest_moment(self):
        snapshot = self.paired_snapshot(revision=45)
        waiting = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        waiting["paired_arrangement_announced"] = True
        waiting["paired_arrangement_not_before"] = 1_700_000_300_000

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        machines = self.client.get("/api/queue-status").get_json()["machines"]
        published = machines["A"]["waiting_positions"][0]["registrations"][0]

        self.assertEqual(204, publish.status_code, publish.get_json())
        self.assertIs(True, published["paired_arrangement_announced"])
        self.assertEqual(1_700_000_300_000, published["paired_arrangement_not_before"])
        # Registrations without an announcement carry the keys as false and null.
        self.assertIs(False, machines["A"]["playing"][0]["paired_arrangement_announced"])
        self.assertIsNone(machines["A"]["playing"][0]["paired_arrangement_not_before"])

    def test_announced_arrangement_may_come_without_a_moment(self):
        # The terminal holds the count while a round runs unusually long: no time is promised.
        snapshot = self.paired_snapshot(revision=46)
        waiting = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        waiting["paired_arrangement_announced"] = True

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        published = self.client.get("/api/queue-status").get_json()["machines"]["A"][
            "waiting_positions"
        ][0]["registrations"][0]

        self.assertEqual(204, publish.status_code, publish.get_json())
        self.assertIs(True, published["paired_arrangement_announced"])
        self.assertIsNone(published["paired_arrangement_not_before"])

    def test_announcement_is_not_kept_for_a_registration_whose_choice_is_off(self):
        snapshot = self.paired_snapshot(revision=47)
        waiting = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        waiting["also_queues_at_paired_machine"] = False
        waiting["paired_arrangement_announced"] = True
        waiting["paired_arrangement_not_before"] = 1_700_000_300_000
        snapshot["machines"]["B"]["paired_waiting_positions"] = None

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        published = self.client.get("/api/queue-status").get_json()["machines"]["A"][
            "waiting_positions"
        ][0]["registrations"][0]

        self.assertEqual(204, publish.status_code, publish.get_json())
        self.assertIs(False, published["paired_arrangement_announced"])
        self.assertIsNone(published["paired_arrangement_not_before"])

    def test_paired_machine_preview_is_public_and_does_not_count_as_a_registration(self):
        publish = self.client.post(
            "/api/queue-status", json=self.paired_snapshot(), headers=self.headers
        )
        machines = self.client.get("/api/queue-status").get_json()["machines"]

        self.assertEqual(204, publish.status_code)
        self.assertEqual("B", machines["A"]["paired_machine_id"])
        self.assertEqual("A", machines["B"]["paired_machine_id"])
        self.assertIsNone(machines["A"]["paired_waiting_positions"])
        self.assertIs(
            True,
            machines["A"]["waiting_positions"][0]["registrations"][0][
                "also_queues_at_paired_machine"
            ],
        )
        # The registration is still counted and listed once, at machine A.
        self.assertEqual(2, machines["A"]["registration_count"])
        self.assertEqual(1, machines["B"]["registration_count"])
        self.assertEqual([], machines["B"]["waiting_positions"])
        self.assertEqual(
            [
                {
                    "index": 1,
                    "position_id": "e" * 24,
                    "estimated_wait_minutes": 6,
                    "estimated_wait_uncertain": False,
                    "registrations": [
                        {"registration_id": "c" * 24, "paired_place_preview": True}
                    ],
                    "common_play_preview": None,
                }
            ],
            machines["B"]["paired_waiting_positions"],
        )

    def test_paired_machine_preview_may_share_a_position_and_carry_common_play_preview(self):
        snapshot = self.paired_snapshot(revision=41)
        machine_a = snapshot["machines"]["A"]
        machine_b = snapshot["machines"]["B"]
        machine_a["waiting_positions"][0]["registrations"][0]["preference"] = "OPEN_TO_JOIN"
        own = self.registration("f" * 24, "机台乙等待玩家")
        own["preference"] = "OPEN_TO_JOIN"
        later = self.registration("9" * 24, "机台乙靠后玩家")
        later["preference"] = "OPEN_TO_JOIN"
        machine_b["playing"][0]["preference"] = "OPEN_TO_JOIN"
        machine_b["waiting_positions"] = [
            {
                "index": 1,
                "position_id": "1" * 24,
                "fixed_pair": False,
                "estimated_wait_minutes": 6,
                "registrations": [own, later],
                "common_play_preview": None,
            }
        ]
        machine_b["registration_count"] = 3
        machine_b["waiting_position_count"] = 1
        machine_b["paired_waiting_positions"] = [
            {
                "index": 1,
                "position_id": "2" * 24,
                "estimated_wait_minutes": 6,
                "registrations": [
                    {"registration_id": "f" * 24, "paired_place_preview": False},
                    {"registration_id": "c" * 24, "paired_place_preview": True},
                ],
                "common_play_preview": None,
            },
            {
                "index": 2,
                "position_id": "3" * 24,
                "estimated_wait_minutes": 21,
                "registrations": [
                    {"registration_id": "9" * 24, "paired_place_preview": False}
                ],
                "common_play_preview": {
                    "registration_id": "b" * 24,
                    "display_id": "机台乙玩家",
                },
            },
        ]

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        positions = self.client.get("/api/queue-status").get_json()["machines"]["B"][
            "paired_waiting_positions"
        ]

        self.assertEqual(204, publish.status_code, publish.get_json())
        self.assertEqual([2, 1], [len(position["registrations"]) for position in positions])
        self.assertEqual(
            {"registration_id": "b" * 24, "display_id": "机台乙玩家"},
            positions[1]["common_play_preview"],
        )

    def test_wait_estimate_uncertain_flag_is_optional(self):
        missing = object()

        def published_positions(revision, value, estimated_wait_minutes=6):
            snapshot = self.paired_snapshot(revision=revision)
            own = snapshot["machines"]["A"]["waiting_positions"][0]
            paired = snapshot["machines"]["B"]["paired_waiting_positions"][0]
            for position in (own, paired):
                position["estimated_wait_minutes"] = estimated_wait_minutes
                if value is not missing:
                    position["estimated_wait_uncertain"] = value
            publish = self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            )
            self.assertEqual(204, publish.status_code, publish.get_json())
            machines = self.client.get("/api/queue-status").get_json()["machines"]
            return (
                machines["A"]["waiting_positions"][0]["estimated_wait_uncertain"],
                machines["B"]["paired_waiting_positions"][0]["estimated_wait_uncertain"],
            )

        # Older terminals leave the flag out; it then means false.
        self.assertEqual((False, False), published_positions(50, missing))
        self.assertEqual((False, False), published_positions(51, None))
        self.assertEqual((False, False), published_positions(52, False))
        self.assertEqual((True, True), published_positions(53, True))
        self.assertEqual((True, True), published_positions(54, True, 0))
        # A position without an estimate is never marked.
        self.assertEqual((False, False), published_positions(55, True, None))

    def test_wait_if_nobody_is_arranged_is_kept_only_beside_an_uncertain_wait(self):
        # 系统未在两台机台之间安排登记时 (2026-11-28): the terminal sends the second time only
        # where it lies far after an uncertain wait; the server keeps it only there.
        missing = object()

        def published(revision, uncertain, upper, minutes=16):
            snapshot = self.paired_snapshot(revision=revision)
            own = snapshot["machines"]["A"]["waiting_positions"][0]
            paired = snapshot["machines"]["B"]["paired_waiting_positions"][0]
            for position in (own, paired):
                position["estimated_wait_minutes"] = minutes
                position["estimated_wait_uncertain"] = uncertain
                if upper is not missing:
                    position["estimated_wait_upper_minutes"] = upper
            publish = self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
            self.assertEqual(204, publish.status_code, publish.get_json())
            machines = self.client.get("/api/queue-status").get_json()["machines"]
            return machines["A"]["waiting_positions"][0].get("estimated_wait_upper_minutes")

        self.assertEqual(55, published(60, True, 55))
        # Older terminals leave it out.
        self.assertIsNone(published(61, True, missing))
        # Meaningless beside a certain wait, or not later than the shown time.
        self.assertIsNone(published(62, False, 55))
        self.assertIsNone(published(63, True, 16))
        # 可能很快 (0 minutes) may carry it.
        self.assertEqual(40, published(64, True, 40, minutes=0))
        bad = self.paired_snapshot(revision=65)
        bad["machines"]["A"]["waiting_positions"][0]["estimated_wait_upper_minutes"] = "55"
        refused = self.client.post("/api/queue-status", json=bad, headers=self.headers)
        self.assertEqual(400, refused.status_code)

    def test_wait_estimate_uncertain_flag_reaches_player_account_and_bot(self):
        def published(revision, value):
            snapshot = self.paired_remote_snapshot(
                revision, with_registration=True, registration_queues_at_both=True
            )
            own = snapshot["machines"]["A"]["waiting_positions"][0]
            own["estimated_wait_minutes"] = 4
            paired = {
                "index": 1,
                "position_id": "e" * 24,
                "estimated_wait_minutes": 3,
                "registrations": [
                    {"registration_id": "a" * 24, "paired_place_preview": True}
                ],
                "common_play_preview": None,
            }
            if value is not None:
                own["estimated_wait_uncertain"] = value
                paired["estimated_wait_uncertain"] = value
                own["estimated_wait_upper_minutes"] = 30
            snapshot["machines"]["B"]["paired_waiting_positions"] = [paired]
            self.publish(snapshot)
            machines = self.client.get("/api/queue-status").get_json()["machines"]
            account = self.client.get("/api/player-account/queue").get_json()[
                "registrations"
            ][0]
            bot_player = self.client.post(
                "/api/queue-bot/players",
                json={"qq": "12345678"},
                headers=self.bot_headers,
            ).get_json()["players"][0]
            return machines, account, bot_player

        self.publish(self.paired_remote_snapshot(80))
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        completed = self.client.post(
            f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
            json={"password": "first-password"},
        )
        self.assertEqual(201, completed.status_code, completed.get_json())

        machines, account, bot_player = published(81, True)
        self.assertIs(True, machines["A"]["waiting_positions"][0]["estimated_wait_uncertain"])
        self.assertIs(
            True, machines["B"]["paired_waiting_positions"][0]["estimated_wait_uncertain"]
        )
        self.assertEqual(4, account["estimated_wait_minutes"])
        self.assertIs(True, account["estimated_wait_uncertain"])
        self.assertEqual(30, account["estimated_wait_upper_minutes"])
        self.assertEqual(4, bot_player["estimated_wait_minutes"])
        self.assertIs(True, bot_player["estimated_wait_uncertain"])

        machines, account, bot_player = published(82, None)
        self.assertIs(False, machines["A"]["waiting_positions"][0]["estimated_wait_uncertain"])
        self.assertIs(False, account["estimated_wait_uncertain"])
        self.assertIs(False, bot_player["estimated_wait_uncertain"])

    def test_wait_if_online_missing_reaches_public_page_player_account_and_bot(self):
        def published(revision, value):
            snapshot = self.remote_ready_snapshot(revision=revision, with_registration=True)
            position = snapshot["machines"]["A"]["waiting_positions"][0]
            position["estimated_wait_minutes"] = 25
            if value is not None:
                position["registrations"][0]["wait_minutes_if_online_missing"] = value
            if value is not None and value < 0:
                return self.client.post("/api/queue-status", json=snapshot, headers=self.headers), None, None, None
            self.publish(snapshot)
            machines = self.client.get("/api/queue-status").get_json()["machines"]
            account = self.client.get("/api/player-account/queue").get_json()[
                "registrations"
            ][0]
            bot_player = self.client.post(
                "/api/queue-bot/players",
                json={"qq": "12345678"},
                headers=self.bot_headers,
            ).get_json()["players"][0]
            return None, machines, account, bot_player

        self.publish(self.remote_ready_snapshot(revision=90, with_registration=True))
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        completed = self.client.post(
            f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
            json={"password": "first-password"},
        )
        self.assertEqual(201, completed.status_code, completed.get_json())

        _, machines, account, bot_player = published(91, 10)
        registration = machines["A"]["waiting_positions"][0]["registrations"][0]
        self.assertEqual(10, registration["wait_minutes_if_online_missing"])
        self.assertEqual(10, account["wait_minutes_if_online_missing"])
        self.assertEqual(10, bot_player["wait_minutes_if_online_missing"])

        _, machines, account, bot_player = published(92, None)
        registration = machines["A"]["waiting_positions"][0]["registrations"][0]
        self.assertIsNone(registration["wait_minutes_if_online_missing"])
        self.assertIsNone(account["wait_minutes_if_online_missing"])
        self.assertIsNone(bot_player["wait_minutes_if_online_missing"])

        rejected, _, _, _ = published(93, -1)
        self.assertEqual(400, rejected.status_code)

    def test_own_wait_of_a_registration_reaches_player_account_and_bot(self):
        # Review 2026-11-27: a position shows the earlier of its two registrations; where that is
        # the other one's, which may move to the other machine, the terminal sends this one's own.
        def published(revision, own_minutes):
            snapshot = self.remote_ready_snapshot(revision=revision, with_registration=True)
            position = snapshot["machines"]["A"]["waiting_positions"][0]
            position["estimated_wait_minutes"] = 1
            position["estimated_wait_uncertain"] = True
            if own_minutes is not None:
                position["registrations"][0]["own_estimated_wait_minutes"] = own_minutes
                position["registrations"][0]["own_estimated_wait_uncertain"] = False
            self.publish(snapshot)
            machines = self.client.get("/api/queue-status").get_json()["machines"]
            account = self.client.get("/api/player-account/queue").get_json()[
                "registrations"
            ][0]
            bot_player = self.client.post(
                "/api/queue-bot/players",
                json={"qq": "12345678"},
                headers=self.bot_headers,
            ).get_json()["players"][0]
            return machines, account, bot_player

        self.publish(self.remote_ready_snapshot(revision=90, with_registration=True))
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        completed = self.client.post(
            f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
            json={"password": "first-password"},
        )
        self.assertEqual(201, completed.status_code, completed.get_json())

        machines, account, bot_player = published(91, 10)
        # The position keeps its own minutes; the registration gets its own.
        self.assertEqual(1, machines["A"]["waiting_positions"][0]["estimated_wait_minutes"])
        for player in (account, bot_player):
            self.assertEqual(10, player["estimated_wait_minutes"])
            self.assertIs(False, player["estimated_wait_uncertain"])
        # The website keeps this one over the position's time on the queue page.
        self.assertIs(True, account["estimated_wait_is_own"])

        machines, account, bot_player = published(92, None)
        for player in (account, bot_player):
            self.assertEqual(1, player["estimated_wait_minutes"])
            self.assertIs(True, player["estimated_wait_uncertain"])
        self.assertIs(False, account["estimated_wait_is_own"])

    def test_playing_registration_wait_estimate_is_never_uncertain(self):
        snapshot = self.remote_ready_snapshot(
            revision=83, with_registration=True
        )
        machine = snapshot["machines"]["A"]
        registration = machine["waiting_positions"][0]["registrations"][0]
        machine["playing"] = [registration]
        machine["playing_started_at"] = 900_000
        machine["waiting_positions"] = []
        machine["waiting_position_count"] = 0
        self.publish(snapshot)

        bot_player = self.client.post(
            "/api/queue-bot/players",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()["players"][0]

        self.assertEqual("PLAYING", bot_player["position"])
        self.assertEqual(0, bot_player["estimated_wait_minutes"])
        self.assertIs(False, bot_player["estimated_wait_uncertain"])

    def test_rejects_invalid_paired_machine_data(self):
        cases = []

        def case(label, expected_error, change):
            snapshot = self.paired_snapshot(revision=42)
            change(snapshot["machines"]["A"], snapshot["machines"]["B"])
            cases.append((label, expected_error, snapshot))

        def waiting_registration(machine):
            return machine["waiting_positions"][0]["registrations"][0]

        def preview_position(machine):
            return machine["paired_waiting_positions"][0]

        case(
            "同时排队标记不是布尔值",
            "also_queues_at_paired_machine 必须是布尔值。",
            lambda a, b: waiting_registration(a).update(also_queues_at_paired_machine="true"),
        )

        case(
            "本轮只在当前机台排队的标记不是布尔值",
            "skips_paired_machine_this_round 必须是布尔值。",
            lambda a, b: waiting_registration(a).update(
                skips_paired_machine_this_round="true"
            ),
        )

        case(
            "预告标记不是布尔值",
            "paired_arrangement_announced 必须是布尔值。",
            lambda a, b: waiting_registration(a).update(paired_arrangement_announced=1),
        )
        for label, value in (
            ("是负数", -1),
            ("是字符串", "1700000300000"),
            ("是布尔值", True),
            ("是小数", 1.5),
        ):
            case(
                f"最早转至时刻{label}",
                "paired_arrangement_not_before 数值无效。",
                lambda a, b, value=value: waiting_registration(a).update(
                    paired_arrangement_announced=True,
                    paired_arrangement_not_before=value,
                ),
            )
        case(
            "只有最早转至时刻而没有预告标记",
            "paired_arrangement_not_before 只能与 paired_arrangement_announced 一同出现。",
            lambda a, b: waiting_registration(a).update(
                paired_arrangement_not_before=1_700_000_300_000
            ),
        )

        def unpaired_flag(a, b):
            a["paired_machine_id"] = None
            b["paired_machine_id"] = None
            b["paired_waiting_positions"] = None

        case("机台未成对但登记同时排队", "不属于一对机台", unpaired_flag)

        def fixed_pair_flag(a, b):
            waiting_registration(a).update(fixed_pair=True, fixed_pair_id="8" * 24)

        case("固定组合登记同时排队", "固定组合登记不能在两台机台之间安排", fixed_pair_flag)

        def temporary_flag(a, b):
            waiting_registration(a).update(registration_type="TEMPORARY")

        case("临时登记允许系统安排", "临时登记不能在两台机台之间安排", temporary_flag)

        for label, value in (
            ("指向自身", "A"),
            ("不是机台字母", "Z"),
            ("不是字符串", 2),
            ("是数组", ["B"]),
            ("是对象", {"id": "B"}),
        ):
            case(
                f"另一机台标识{label}",
                "paired_machine_id 无效。",
                lambda a, b, value=value: a.update(paired_machine_id=value),
            )

        def one_sided(a, b):
            b["paired_machine_id"] = None
            b["paired_waiting_positions"] = None

        case("只有一方声明成对", "必须互为一对机台", one_sided)

        def unconfigured_partner(a, b):
            a["paired_machine_id"] = "C"
            b["paired_machine_id"] = None
            b["paired_waiting_positions"] = None

        case("另一机台未配置", "必须互为一对机台", unconfigured_partner)

        def preview_without_pair(a, b):
            waiting_registration(a)["also_queues_at_paired_machine"] = False
            a["paired_machine_id"] = None
            b["paired_machine_id"] = None

        case("未成对的机台包含预览", "不能包含另一机台的登记预览", preview_without_pair)

        def preview_on_stopped_machine(a, b):
            b.update(
                operational=False,
                stop_reason="MAINTENANCE",
                stopped_at=950_000,
                playing_started_at=None,
            )

        case("停止使用的机台包含预览", "停止使用的机台 B 不能包含", preview_on_stopped_machine)

        for label, value in (("空数组", []), ("不是数组", {"0": {}}), ("是字符串", "none")):
            case(
                f"预览顺序{label}",
                "必须是非空数组或 null",
                lambda a, b, value=value: b.update(paired_waiting_positions=value),
            )
        case(
            "位置不是对象",
            "的位置必须是对象",
            lambda a, b: b.update(paired_waiting_positions=["invalid"]),
        )
        case(
            "位置数量超过限制",
            "超过数量限制",
            lambda a, b: b.update(
                paired_waiting_positions=[preview_position(b)] * 41
            ),
        )
        case(
            "位置没有登记",
            "每个位置必须包含 1 或 2 个登记",
            lambda a, b: preview_position(b).update(registrations=[]),
        )
        case(
            "位置的登记不是数组",
            "每个位置必须包含 1 或 2 个登记",
            lambda a, b: preview_position(b).update(registrations="cccc"),
        )
        case(
            "登记引用不是对象",
            "包含无效登记",
            lambda a, b: preview_position(b).update(registrations=["c" * 24]),
        )
        case(
            "登记编号无效",
            "registration_id 公开编号无效。",
            lambda a, b: preview_position(b)["registrations"][0].update(
                registration_id=["c" * 24]
            ),
        )
        case(
            "预览标记不是布尔值",
            "paired_place_preview 必须是布尔值。",
            lambda a, b: preview_position(b)["registrations"][0].update(
                paired_place_preview=1
            ),
        )
        case(
            "重复包含同一份登记",
            "不能重复包含同一份登记",
            lambda a, b: preview_position(b)["registrations"].append(
                {"registration_id": "c" * 24, "paired_place_preview": True}
            ),
        )
        case(
            "位置编号无效",
            "position_id 公开编号无效。",
            lambda a, b: preview_position(b).update(position_id=None),
        )
        case(
            "估算时间无效",
            "estimated_wait_minutes 数值无效。",
            lambda a, b: preview_position(b).update(estimated_wait_minutes=-1),
        )
        case(
            "预览位置的估算不准确标记不是布尔值",
            "estimated_wait_uncertain 必须是布尔值。",
            lambda a, b: preview_position(b).update(estimated_wait_uncertain="true"),
        )
        case(
            "等待位置的估算不准确标记不是布尔值",
            "estimated_wait_uncertain 必须是布尔值。",
            lambda a, b: a["waiting_positions"][0].update(estimated_wait_uncertain=1),
        )

        def duplicate_position_ids(a, b):
            waiting_registration(a)["also_queues_at_paired_machine"] = True
            second = self.registration("7" * 24, "另一位同时排队玩家")
            second["also_queues_at_paired_machine"] = True
            a["waiting_positions"].append(
                {
                    "index": 2,
                    "position_id": "6" * 24,
                    "fixed_pair": False,
                    "estimated_wait_minutes": 18,
                    "registrations": [second],
                    "common_play_preview": None,
                }
            )
            a["registration_count"] = 3
            a["waiting_position_count"] = 2
            b["paired_waiting_positions"].append(
                {
                    "index": 2,
                    "position_id": "e" * 24,
                    "estimated_wait_minutes": 18,
                    "registrations": [
                        {"registration_id": "7" * 24, "paired_place_preview": True}
                    ],
                    "common_play_preview": None,
                }
            )

        case("位置编号重复", "位置编号不能重复", duplicate_position_ids)

        def missing_own_registration(a, b):
            own = self.registration("f" * 24, "机台乙等待玩家")
            b["waiting_positions"] = [
                {
                    "index": 1,
                    "position_id": "1" * 24,
                    "fixed_pair": False,
                    "estimated_wait_minutes": 6,
                    "registrations": [own],
                    "common_play_preview": None,
                }
            ]
            b["registration_count"] = 2
            b["waiting_position_count"] = 1

        case("缺少本机台等待中的登记", "必须正好包含当前机台等待中的全部登记", missing_own_registration)
        case(
            "把另一机台的登记写成本机台登记",
            "必须正好包含当前机台等待中的全部登记",
            lambda a, b: preview_position(b)["registrations"][0].update(
                paired_place_preview=False
            ),
        )

        def no_preview_at_all(a, b):
            missing_own_registration(a, b)
            preview_position(b)["registrations"] = [
                {"registration_id": "f" * 24, "paired_place_preview": False}
            ]

        case("没有任何预览", "没有另一机台的登记预览时必须为 null", no_preview_at_all)

        placeholder_error = "必须是正在机台 A 等待并已允许系统在两台机台之间安排的登记"
        case(
            "预览的登记不存在",
            placeholder_error,
            lambda a, b: preview_position(b)["registrations"][0].update(
                registration_id="5" * 24
            ),
        )
        case(
            "预览的登记没有同时排队",
            placeholder_error,
            lambda a, b: waiting_registration(a).update(
                also_queues_at_paired_machine=False
            ),
        )
        case(
            "预览的登记暂缓一次",
            placeholder_error,
            lambda a, b: waiting_registration(a).update(deferred_once=True),
        )
        case(
            "预览的登记暂时离开",
            placeholder_error,
            lambda a, b: waiting_registration(a).update(temporarily_away=True),
        )
        case(
            "预览的登记将轮空一次",
            placeholder_error,
            lambda a, b: waiting_registration(a).update(skips_one_turn=True),
        )
        case(
            "预览的登记尚未签到",
            placeholder_error,
            lambda a, b: waiting_registration(a).update(
                online_registration_pending_check_in=True
            ),
        )

        case(
            "预览的登记本轮只在当前机台排队",
            placeholder_error,
            lambda a, b: waiting_registration(a).update(
                skips_paired_machine_this_round=True
            ),
        )

        def preview_of_playing_registration(a, b):
            a["playing"][0]["also_queues_at_paired_machine"] = True
            preview_position(b)["registrations"][0]["registration_id"] = "a" * 24

        case("预览的登记正在游玩", placeholder_error, preview_of_playing_registration)

        def unknown_common_play_preview(a, b):
            preview_position(b)["common_play_preview"] = {
                "registration_id": "5" * 24,
                "display_id": "不存在",
            }

        case("共同游玩预览引用不存在的登记", "共同游玩预览登记不存在", unknown_common_play_preview)

        def repeated_common_play_preview(a, b):
            preview_position(b)["common_play_preview"] = {
                "registration_id": "c" * 24,
                "display_id": "同时排队玩家",
            }

        case("共同游玩预览重复当前位置登记", "共同游玩预览不能重复当前位置登记", repeated_common_play_preview)

        def misnamed_common_play_preview(a, b):
            waiting_registration(a)["preference"] = "OPEN_TO_JOIN"
            b["playing"][0]["preference"] = "OPEN_TO_JOIN"
            preview_position(b)["common_play_preview"] = {
                "registration_id": "b" * 24,
                "display_id": "错误昵称",
            }

        case("共同游玩预览昵称不一致", "共同游玩预览昵称不一致", misnamed_common_play_preview)

        def solo_common_play_preview(a, b):
            preview_position(b)["common_play_preview"] = {
                "registration_id": "b" * 24,
                "display_id": "机台乙玩家",
            }

        case("共同游玩预览与游玩偏好不一致", "共同游玩预览与游玩偏好不一致", solo_common_play_preview)

        for label, expected_error, snapshot in cases:
            with self.subTest(label=label):
                response = self.client.post(
                    "/api/queue-status", json=snapshot, headers=self.headers
                )
                self.assertEqual(400, response.status_code, label)
                self.assertIn(expected_error, response.get_json()["error"])
        # Nothing of the rejected uploads was stored.
        self.assertEqual(404, self.client.get("/api/queue-status").status_code)

    def uploaded_profile_snapshot(self, revision, **profile_fields):
        snapshot = self.remote_ready_snapshot(revision=revision)
        snapshot["private_player_profiles"][0].update(profile_fields)
        return snapshot

    def terminal_profile(self):
        response = self.client.get("/api/queue-terminal/profiles", headers=self.headers)
        self.assertEqual(200, response.status_code, response.get_json())
        return next(
            profile
            for profile in response.get_json()["profiles"]
            if profile["profile_id"] == self.profile_id
        )

    def test_profile_field_of_the_removed_setting_is_ignored(self):
        # A profile no longer carries a setting for paired machines. A terminal that still
        # uploads that field is not turned away, whatever it contains, and nothing of it is
        # kept or sent back.
        for revision, fields in (
            (50, {"paired_machine_queueing": "ON"}),
            (51, {"paired_machine_queueing": "SOMETIMES"}),
        ):
            with self.subTest(fields=fields):
                response = self.client.post(
                    "/api/queue-status",
                    json=self.uploaded_profile_snapshot(revision, **fields),
                    headers=self.headers,
                )
                profile = self.terminal_profile()
                self.assertEqual(204, response.status_code, response.get_json())
                self.assertNotIn("paired_machine_queueing", profile)

    def profile_was_shown_the_explanation(self):
        return self.terminal_profile()["paired_machine_queueing_introduced"]

    def test_explanation_record_of_a_profile_stays_once_it_is_set(self):
        # The terminal reports that a player has been shown the explanation only as true.
        # The server keeps it by OR: an upload without the key, or with false, resets nothing.
        def upload(revision, **fields):
            response = self.client.post(
                "/api/queue-status",
                json=self.uploaded_profile_snapshot(revision, **fields),
                headers=self.headers,
            )
            return response.status_code

        self.assertEqual(204, upload(50))
        not_yet = self.profile_was_shown_the_explanation()
        self.assertEqual(204, upload(51, paired_machine_queueing_introduced=True))
        shown = self.profile_was_shown_the_explanation()
        self.assertEqual(204, upload(52))
        after_upload_without_the_key = self.profile_was_shown_the_explanation()
        self.assertEqual(204, upload(53, paired_machine_queueing_introduced=False))
        after_upload_with_false = self.profile_was_shown_the_explanation()
        not_a_boolean = self.client.post(
            "/api/queue-status",
            json=self.uploaded_profile_snapshot(54, paired_machine_queueing_introduced=1),
            headers=self.headers,
        )

        self.assertIs(False, not_yet)
        self.assertIs(True, shown)
        self.assertIs(True, after_upload_without_the_key)
        self.assertIs(True, after_upload_with_false)
        self.assertEqual(400, not_a_boolean.status_code)
        self.assertEqual(
            "paired_machine_queueing_introduced 必须是布尔值。",
            not_a_boolean.get_json()["error"],
        )

    def test_last_passing_answer_of_a_profile_follows_the_terminal(self):
        # The player's last answer to the passing tick box (2026-11-26). Unlike the record of
        # the explanation it goes both ways: the newest upload from the terminal decides. The
        # website's online lookup and the terminal's copy of the profile both carry it.
        def upload(revision, **fields):
            # The terminal raises the profile's revision with each answer.
            snapshot = self.uploaded_profile_snapshot(revision, **fields)
            profile = snapshot["private_player_profiles"][0]
            profile["profile_revision"] = revision
            profile["updated_at"] = profile["created_at"] + revision
            response = self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            )
            return response.status_code

        def lookup_answer():
            return self.client.post(
                "/api/queue-online/profile", json={"qq": "12345678"}
            ).get_json()["profile"]["last_allows_passing"]

        self.assertEqual(204, upload(50))
        older_terminal = self.terminal_profile()["last_allows_passing"]
        self.assertEqual(204, upload(51, last_allows_passing=True))
        ticked = (self.terminal_profile()["last_allows_passing"], lookup_answer())
        self.assertEqual(204, upload(52, last_allows_passing=False))
        unticked = (self.terminal_profile()["last_allows_passing"], lookup_answer())
        not_a_boolean = self.client.post(
            "/api/queue-status",
            json=self.uploaded_profile_snapshot(53, last_allows_passing="yes"),
            headers=self.headers,
        )

        self.assertIs(False, older_terminal)
        self.assertEqual((True, True), ticked)
        self.assertEqual((False, False), unticked)
        self.assertEqual(400, not_a_boolean.status_code)
        self.assertEqual("last_allows_passing 必须是布尔值。", not_a_boolean.get_json()["error"])

    def test_last_joined_machine_of_a_profile_is_kept_and_sent_back(self):
        # The machine a profile joined last (join-flow-redesign-2026-12): the confirm page of
        # 加入排队 selects it again. Sent with its time; a terminal that leaves it out keeps the
        # stored one, an earlier join never replaces a later one, and a new terminal gets it.
        machine_a = "a" * 32
        machine_b = "b" * 32

        def upload(revision, **fields):
            snapshot = self.uploaded_profile_snapshot(revision, **fields)
            profile = snapshot["private_player_profiles"][0]
            profile["profile_revision"] = revision
            profile["updated_at"] = profile["created_at"] + revision
            return self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            )

        def stored():
            profile = self.terminal_profile()
            return profile["last_joined_machine"], profile["last_joined_at"]

        self.assertEqual(204, upload(50).status_code)
        never_joined = stored()
        self.assertEqual(
            204,
            upload(51, last_joined_machine=machine_a, last_joined_at=1_800_000_000_000).status_code,
        )
        joined_a = stored()
        self.assertEqual(204, upload(52).status_code)
        after_an_older_terminal = stored()
        self.assertEqual(
            204,
            upload(53, last_joined_machine=machine_b, last_joined_at=1_700_000_000_000).status_code,
        )
        after_an_earlier_join = stored()
        self.assertEqual(
            204,
            upload(54, last_joined_machine=machine_b, last_joined_at=1_800_000_100_000).status_code,
        )
        joined_b = stored()
        not_a_machine = upload(55, last_joined_machine="B", last_joined_at=1_800_000_200_000)
        without_time = upload(56, last_joined_machine=machine_a)

        self.assertEqual((None, None), never_joined)
        self.assertEqual((machine_a, 1_800_000_000_000), joined_a)
        self.assertEqual(joined_a, after_an_older_terminal)
        self.assertEqual(joined_a, after_an_earlier_join)
        self.assertEqual((machine_b, 1_800_000_100_000), joined_b)
        self.assertEqual(400, not_a_machine.status_code)
        self.assertEqual("last_joined_machine 必须是机台内部编号。", not_a_machine.get_json()["error"])
        self.assertEqual(400, without_time.status_code)
        self.assertEqual(
            "last_joined_machine 和 last_joined_at 必须同时提供。", without_time.get_json()["error"]
        )

    def paired_remote_snapshot(
        self,
        revision=60,
        *,
        with_registration=False,
        registration_queues_at_both=False,
    ):
        """Remote-ready snapshot whose machines A and B form a pair."""
        snapshot = self.remote_ready_snapshot(
            revision=revision,
            default_preference="SOLO",
            with_registration=with_registration,
        )
        snapshot["machines"]["A"]["paired_machine_id"] = "B"
        snapshot["machines"]["B"]["paired_machine_id"] = "A"
        if with_registration:
            registration = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
            registration["also_queues_at_paired_machine"] = registration_queues_at_both
        return snapshot

    def publish(self, snapshot):
        response = self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        self.assertEqual(204, response.status_code, response.get_json())

    def pending_command_payloads(self):
        return [
            command["payload"]
            for command in self.client.get(
                "/api/queue-terminal/commands", headers=self.headers
            ).get_json()["commands"]
        ]

    def test_online_lookup_reports_paired_machines_and_no_profile_setting(self):
        self.publish(self.paired_remote_snapshot())

        lookup = self.client.post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        ).get_json()

        self.assertNotIn("paired_machine_queueing", lookup["profile"])
        # Only whether the explanation has been shown is kept on a profile.
        self.assertIs(False, lookup["profile"]["paired_machine_queueing_introduced"])
        self.assertEqual(
            {"A": "B", "B": "A"},
            {machine["id"]: machine["paired_machine_id"] for machine in lookup["machines"]},
        )

    def test_online_join_carries_the_choice_to_queue_at_two_machines(self):
        self.publish(self.paired_remote_snapshot())
        request_body = {
            "request_id": "00000000-0000-0000-0000-000000000461",
            "qq": "12345678",
            "machine_id": "A",
            "also_queues_at_paired_machine": True,
        }

        created = self.client.post("/api/queue-online/join", json=request_body)
        repeated = self.client.post("/api/queue-online/join", json=request_body)
        changed = self.client.post(
            "/api/queue-online/join",
            json={**request_body, "also_queues_at_paired_machine": False},
        )
        payloads = self.pending_command_payloads()

        self.assertEqual(202, created.status_code, created.get_json())
        self.assertEqual(200, repeated.status_code)
        # The same request_id with another choice is a different request.
        self.assertEqual(409, changed.status_code)
        self.assertEqual(1, len(payloads))
        self.assertIs(True, payloads[0]["also_queues_at_paired_machine"])

    def online_join(self, request_number, ticked):
        return self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": f"00000000-0000-0000-0000-0000000005{request_number}",
                "qq": "12345678",
                "machine_id": "A",
                "preference": "SOLO",
                "also_queues_at_paired_machine": ticked,
            },
        )

    def complete_command(self, command_id, status):
        """Lets the terminal fetch its commands and report the outcome of one."""
        self.client.get("/api/queue-terminal/commands", headers=self.headers)
        completed = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": status, "detail": "终端行为测试完成。"},
            headers=self.headers,
        )
        self.assertEqual(status, completed.get_json()["status"], completed.get_json())

    def test_online_join_with_the_tick_box_on_records_the_explanation_once_applied(self):
        # An online join only names a QQ number and needs no sign-in, so anybody can send
        # it for anybody. Accepting it therefore says nothing about what the player has
        # been shown; only a join the terminal has carried out is recorded.
        self.publish(self.paired_remote_snapshot())
        before = self.profile_was_shown_the_explanation()

        refused = self.online_join(10, True)
        after_request = self.profile_was_shown_the_explanation()
        self.complete_command(refused.get_json()["command_id"], "REJECTED")
        after_refusal = self.profile_was_shown_the_explanation()
        lookup_after_refusal = self.client.post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        ).get_json()

        applied = self.online_join(13, True)
        self.complete_command(applied.get_json()["command_id"], "APPLIED")

        self.assertIs(False, before)
        self.assertEqual(202, refused.status_code, refused.get_json())
        self.assertIs(False, after_request)
        self.assertIs(False, after_refusal)
        self.assertIs(
            False, lookup_after_refusal["profile"]["paired_machine_queueing_introduced"]
        )
        self.assertEqual(202, applied.status_code, applied.get_json())
        self.assertIs(True, self.profile_was_shown_the_explanation())

    def test_applied_online_join_with_the_tick_box_off_records_nothing(self):
        self.publish(self.paired_remote_snapshot())

        applied = self.online_join(14, False)
        self.complete_command(applied.get_json()["command_id"], "APPLIED")

        self.assertEqual(202, applied.status_code, applied.get_json())
        self.assertIs(False, self.profile_was_shown_the_explanation())

    def test_applied_online_join_records_the_explanation_among_the_test_data(self):
        # The test data of a terminal keep their own profiles; the record goes to the data
        # set the command was made for, and the official profile stays as it was.
        self.app.config["ALLOWED_DEVICE_ID"] = ""
        self.app.config["PRIMARY_DEVICE_ID"] = "terminal-1"
        official = self.paired_remote_snapshot(revision=5)
        self.publish(official)
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (int(time.time()) - 91,),
            )
            connection.commit()
        finally:
            connection.close()
        test_headers = {
            **self.headers,
            "X-Device-ID": "terminal-2",
            "X-Queue-Sync-Mode": "test",
        }
        test_snapshot = copy.deepcopy(official)
        test_snapshot["revision"] = 99
        started = self.client.post(
            "/api/queue-status", json=test_snapshot, headers=test_headers
        )

        def records():
            connection = sqlite3.connect(self.database_path)
            try:
                return {
                    ("test" if ":test:" in scope else "official"): bool(introduced)
                    for scope, introduced in connection.execute(
                        """
                        SELECT device_id, paired_machine_queueing_introduced
                        FROM player_profile WHERE profile_id = ?
                        """,
                        (self.profile_id,),
                    )
                }
            finally:
                connection.close()

        before = records()
        applied = self.online_join(15, True)
        after_request = records()
        self.client.get("/api/queue-terminal/commands", headers=test_headers)
        completed = self.client.post(
            f"/api/queue-terminal/commands/{applied.get_json()['command_id']}/result",
            json={"status": "APPLIED", "detail": "终端行为测试完成。"},
            headers=test_headers,
        )

        self.assertEqual(204, started.status_code, started.get_json())
        self.assertTrue(self.client.get("/api/queue-status").get_json()["test_data"])
        self.assertEqual({"official": False}, before)
        self.assertEqual(202, applied.status_code, applied.get_json())
        self.assertEqual({"official": False}, after_request)
        self.assertEqual("APPLIED", completed.get_json()["status"], completed.get_json())
        self.assertEqual({"official": False}, records())

    def test_online_join_with_the_tick_box_off_records_nothing(self):
        self.publish(self.paired_remote_snapshot())

        created = self.online_join(11, False)

        self.assertEqual(202, created.status_code, created.get_json())
        self.assertIs(False, self.profile_was_shown_the_explanation())

    def test_rejected_online_join_records_nothing(self):
        # The machine has no pair: the request is refused and nothing is noted.
        self.publish(self.remote_ready_snapshot(revision=61, default_preference="SOLO"))

        rejected = self.online_join(12, True)

        self.assertEqual(409, rejected.status_code, rejected.get_json())
        self.assertIs(False, self.profile_was_shown_the_explanation())

    def test_mobile_submit_with_the_tick_box_on_records_the_explanation(self):
        snapshot = self.paired_remote_snapshot(70)
        self.publish(snapshot)
        token = self.open_mobile_session(snapshot, 61)
        opened = self.client.get(f"/api/queue-mobile/sessions/{token}", query_string={"remembered": self.profile_id}).get_json()

        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000862",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
                "also_queues_at_paired_machine": True,
            },
        )

        self.assertIs(False, opened["profiles"][0]["paired_machine_queueing_introduced"])
        self.assertEqual(202, submitted.status_code, submitted.get_json())
        self.assertIs(True, self.profile_was_shown_the_explanation())

    def test_account_turning_the_tick_box_on_records_the_explanation(self):
        self.publish(self.paired_remote_snapshot(with_registration=True))
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        completed = self.client.post(
            f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
            json={"password": "first-password"},
        )
        queue_payload = self.client.get("/api/player-account/queue").get_json()
        registration = queue_payload["registrations"][0]
        queue = queue_payload["queue"]

        switched = self.client.post(
            "/api/player-account/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000778",
                "operation": "SET_PAIRED_MACHINE_QUEUEING",
                "also_queues_at_paired_machine": True,
                "expected_queue_id": queue["queue_id"],
                "expected_registration_id": registration["registration_id"],
                "expected_machine_id": registration["machine_id"],
                "expected_position": registration["position"],
                "expected_fixed_pair_id": registration["fixed_pair_id"],
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
                "expected_machine_configuration_revision": queue[
                    "machine_configuration_revision"
                ],
                "expected_machine_stable_id": registration["machine_stable_id"],
            },
            headers={
                "X-CSRF-Token": self.client.get_cookie("maimai_q_session_csrf").value
            },
        )
        account = self.client.get("/api/player-account").get_json()

        self.assertEqual(201, completed.status_code, completed.get_json())
        self.assertIs(
            False,
            completed.get_json()["account"]["profile"]["paired_machine_queueing_introduced"],
        )
        self.assertEqual(202, switched.status_code, switched.get_json())
        self.assertIs(True, self.profile_was_shown_the_explanation())
        self.assertIs(
            True, account["account"]["profile"]["paired_machine_queueing_introduced"]
        )

    def test_bot_turning_the_tick_box_on_records_nothing(self):
        # The Bot shows no explanation, so its requests say nothing about one.
        self.publish(self.paired_remote_snapshot(with_registration=True))

        switched = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000484",
                "actor_qq": "12345678",
                "operation": "SET_PAIRED_MACHINE_QUEUEING",
                "also_queues_at_paired_machine": True,
            },
            headers=self.bot_headers,
        )

        self.assertEqual(202, switched.status_code, switched.get_json())
        self.assertIs(False, self.profile_was_shown_the_explanation())

    def test_messages_never_speak_of_queueing_at_two_machines(self):
        # Players and staff are told that the system arranges a registration between two
        # machines; the old wording must not come back in any message of the server.
        import ast

        source = (Path(__file__).parent / "app.py").read_text(encoding="utf-8")
        literals = [
            node.value
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        ]
        offending = [
            text
            for text in literals
            if "同时排队" in text
            or ("同时在" in text and "排队" in text.split("同时在", 1)[1])
            # After 允许 the sentence names who arranges: 允许系统在……之间安排.
            or "允许在两台机台之间" in text
            or "允许在一对机台之间" in text
        ]
        self.assertEqual([], offending)

    def test_online_join_without_the_choice_sends_none_to_the_terminal(self):
        self.publish(self.paired_remote_snapshot())

        created = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000462",
                "qq": "12345678",
                "machine_id": "A",
            },
        )

        self.assertEqual(202, created.status_code, created.get_json())
        # Without the tick box the registration is created for its own machine only.
        self.assertNotIn("also_queues_at_paired_machine", self.pending_command_payloads()[0])

    def test_online_join_rejects_a_choice_that_cannot_apply(self):
        cases = (
            (
                "机台不属于一对机台",
                self.remote_ready_snapshot(revision=61, default_preference="SOLO"),
                True,
                409,
                "不属于一对机台，不能自动在两台机台之间安排登记",
            ),
            (
                "不是布尔值",
                self.paired_remote_snapshot(64),
                "yes",
                400,
                "also_queues_at_paired_machine 必须是布尔值。",
            ),
        )
        for index, (label, snapshot, choice, status_code, expected_error) in enumerate(cases):
            with self.subTest(label=label):
                self.publish(snapshot)
                response = self.client.post(
                    "/api/queue-online/join",
                    json={
                        "request_id": f"00000000-0000-0000-0000-00000000047{index}",
                        "qq": "12345678",
                        "machine_id": "A",
                        "also_queues_at_paired_machine": choice,
                    },
                )
                self.assertEqual(status_code, response.status_code, response.get_json())
                self.assertIn(expected_error, response.get_json()["error"])
        self.assertEqual([], self.pending_command_payloads())

    def test_online_join_carries_an_unticked_box_as_given(self):
        self.publish(self.paired_remote_snapshot(65))

        created = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000481",
                "qq": "12345678",
                "machine_id": "A",
                "also_queues_at_paired_machine": False,
            },
        )
        payloads = self.pending_command_payloads()

        # No profile setting stands in the way of either answer.
        self.assertEqual(202, created.status_code, created.get_json())
        self.assertEqual(1, len(payloads))
        self.assertIs(False, payloads[0]["also_queues_at_paired_machine"])

    def mobile_new_profile(self, nickname="移动新玩家", qq_number="87654321"):
        return {
            "nickname": nickname,
            "gender": "FEMALE",
            "default_preference": "SOLO",
            "qq_number": qq_number,
            "qq_visibility": "PUBLIC_WEBSITE",
            "notification_enabled": True,
            "notify_queue_changes": True,
            "notify_playing_position": False,
            "notify_online_check_in": True,
            "notify_absence": True,
            "notify_machine_status": False,
        }

    def test_mobile_session_names_the_machine_a_profile_joined_last(self):
        # The phone page selects the machine the profile joined last, as the terminal's confirm
        # page does (join-flow-redesign-2026-12): the session names it by its letter in the
        # current configuration, or null when there is no record or the machine is gone.
        def opened_with(last_joined_machine):
            snapshot = self.paired_remote_snapshot(70 + len(seen))
            profile = snapshot["private_player_profiles"][0]
            if last_joined_machine is not None:
                profile["last_joined_machine"] = last_joined_machine
                profile["last_joined_at"] = 1_800_000_000_000 + len(seen)
            profile["profile_revision"] = 10 + len(seen)
            profile["updated_at"] = profile["created_at"] + 10 + len(seen)
            self.publish(snapshot)
            token = self.open_mobile_session(snapshot, 70 + len(seen))
            seen.append(token)
            # Without a signed-in player only the remembered profile or a search is listed.
            body = self.client.get(
                f"/api/queue-mobile/sessions/{token}", query_string={"remembered": self.profile_id}
            ).get_json()
            return next(p for p in body["profiles"] if p["profile_id"] == self.profile_id)

        seen = []
        never = opened_with(None)
        machine_b = opened_with("0" * 31 + "2")
        removed = opened_with("f" * 32)

        self.assertIsNone(never["last_joined_machine_id"])
        self.assertIsNone(never["last_joined_at"])
        self.assertEqual("B", machine_b["last_joined_machine_id"])
        self.assertEqual(1_800_000_000_001, machine_b["last_joined_at"])
        # An unknown machine is not named; the profile keeps its record (a later join replaces it).
        self.assertIsNone(removed["last_joined_machine_id"])
        self.assertIsNone(removed["last_joined_at"])

    def test_mobile_registration_needs_no_profile_setting(self):
        snapshot = self.paired_remote_snapshot(70)
        self.publish(snapshot)
        token = self.open_mobile_session(snapshot, 60)
        body = {
            "request_id": "00000000-0000-0000-0000-000000000861",
            "profile_id": self.profile_id,
            "expected_profile_revision": 3,
        }

        opened = self.client.get(f"/api/queue-mobile/sessions/{token}", query_string={"remembered": self.profile_id}).get_json()
        # The page of the removed setting sent this key; unknown keys are refused here.
        removed_field = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={**body, "paired_machine_queueing": "ON"},
        )
        nothing_pending = self.pending_command_payloads()
        submitted = self.client.post(f"/api/queue-mobile/sessions/{token}/submit", json=body)
        payloads = self.pending_command_payloads()

        # The page shows the tick box where the venue has paired machines.
        self.assertIs(True, opened["session"]["paired_machine_queueing_available"])
        self.assertNotIn("paired_machine_queueing", opened["profiles"][0])
        self.assertIs(False, opened["profiles"][0]["paired_machine_queueing_introduced"])
        self.assertEqual(400, removed_field.status_code, removed_field.get_json())
        self.assertEqual("请求包含不支持的移动设备登记字段。", removed_field.get_json()["error"])
        self.assertEqual([], nothing_pending)
        self.assertEqual(202, submitted.status_code, submitted.get_json())
        self.assertEqual(1, len(payloads))
        self.assertNotIn("also_queues_at_paired_machine", payloads[0])
        self.assertNotIn("paired_machine_queueing", payloads[0]["profile"])

    def test_mobile_submit_carries_the_passing_answer_where_the_terminal_knows_it(self):
        # 2026-11-27: the phone page offers 允许后方的登记越过 as the website does.
        def submit(revision, session_number, request_suffix, *, declared, preference, allows_passing):
            snapshot = self.remote_ready_snapshot(revision=revision, default_preference=preference)
            # A later profile revision, so the server takes this default preference.
            profile_revision = revision - 77
            snapshot["private_player_profiles"][0]["profile_revision"] = profile_revision
            if declared:
                snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
            self.publish(snapshot)
            token = self.open_mobile_session(snapshot, session_number)
            opened = self.client.get(f"/api/queue-mobile/sessions/{token}").get_json()
            submitted = self.client.post(
                f"/api/queue-mobile/sessions/{token}/submit",
                json={
                    "request_id": f"00000000-0000-0000-0000-000000000{request_suffix}",
                    "profile_id": self.profile_id,
                    "expected_profile_revision": profile_revision,
                    "allows_passing": allows_passing,
                },
            )
            return opened, submitted

        # Refusals first: each leaves nothing pending for the player.
        _, old_terminal = submit(81, 71, "871", declared=False, preference="SOLO", allows_passing=True)
        self.assertEqual(409, old_terminal.status_code, old_terminal.get_json())
        self.assertEqual("现场终端尚未更新，暂不能使用这项操作。", old_terminal.get_json()["error"])

        _, open_to_join = submit(82, 72, "872", declared=True, preference="OPEN_TO_JOIN", allows_passing=True)
        self.assertEqual(409, open_to_join.status_code, open_to_join.get_json())
        self.assertEqual("只有单人游玩的登记可以允许后方的登记越过。", open_to_join.get_json()["error"])

        opened, ticked = submit(83, 73, "873", declared=True, preference="SOLO", allows_passing=True)
        self.assertIn("SET_ALLOWS_PASSING", opened["capabilities"]["queue_operations"])
        self.assertEqual(202, ticked.status_code, ticked.get_json())
        self.assertIs(True, self.pending_command_payloads()[-1]["allows_passing"])

    def test_mobile_session_offers_no_tick_box_where_the_venue_has_no_paired_machines(self):
        snapshot = self.remote_ready_snapshot(revision=72, default_preference="SOLO")
        self.publish(snapshot)
        token = self.open_mobile_session(snapshot, 64)

        opened = self.client.get(f"/api/queue-mobile/sessions/{token}").get_json()
        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000865",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )

        self.assertIs(False, opened["session"]["paired_machine_queueing_available"])
        self.assertIsNone(opened["session"]["paired_machine_id"])
        self.assertEqual(202, submitted.status_code, submitted.get_json())

    def test_mobile_registration_with_a_new_profile_carries_the_tick_box(self):
        snapshot = self.paired_remote_snapshot(73)
        self.publish(snapshot)
        token = self.open_mobile_session(snapshot, 66)

        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000867",
                "preference": "SOLO",
                "new_profile": self.mobile_new_profile(),
                "also_queues_at_paired_machine": True,
            },
        )
        payloads = self.pending_command_payloads()

        self.assertEqual(202, submitted.status_code, submitted.get_json())
        self.assertEqual("NEW", payloads[0]["profile"]["mode"])
        # The tick box belongs to this registration; the new profile gets no setting from it.
        self.assertIs(True, payloads[0]["also_queues_at_paired_machine"])
        self.assertNotIn("paired_machine_queueing", payloads[0]["profile"])
        self.assertNotIn("paired_machine_queueing", payloads[0]["profile"]["profile"])

    def open_profile_creation(self, request_number):
        created = self.client.post(
            "/api/queue-terminal/player-profile-sessions",
            json={"request_id": f"00000000-0000-0000-0000-0000000009{request_number}"},
            headers=self.headers,
        )
        self.assertEqual(201, created.status_code, created.get_json())
        return created.get_json()["profile_creation_url"].split(
            "player_profile_creation=", 1
        )[1]

    def profile_creation_body(self, **fields):
        return {
            "nickname": "网页建档玩家",
            "gender": "UNDISCLOSED",
            "default_preference": "ASK_EVERY_TIME",
            "qq_number": "23456789",
            "password": "mobile-password",
            "password_confirmation": "mobile-password",
            "notification_enabled": True,
            "notify_queue_changes": True,
            "notify_playing_position": False,
            "notify_online_check_in": True,
            "notify_absence": True,
            "notify_machine_status": False,
            **fields,
        }

    def test_web_profile_creation_has_no_setting_for_paired_machines(self):
        self.publish(self.paired_remote_snapshot(74))
        token = self.open_profile_creation(61)
        endpoint = f"/api/player-profile-creation/sessions/{token}"

        opened = self.client.get(endpoint).get_json()
        # The page of the removed setting sent this field; the form takes exactly its fields.
        removed_field = self.client.post(
            f"{endpoint}/complete",
            json=self.profile_creation_body(paired_machine_queueing="ON"),
        )
        completed = self.client.post(f"{endpoint}/complete", json=self.profile_creation_body())
        account_profile = completed.get_json()["account"]["profile"]

        self.assertNotIn("paired_machine_queueing_available", opened)
        self.assertEqual(400, removed_field.status_code, removed_field.get_json())
        self.assertEqual(201, completed.status_code, completed.get_json())
        self.assertNotIn("paired_machine_queueing", account_profile)
        self.assertIs(False, account_profile["paired_machine_queueing_introduced"])

    def test_bot_can_switch_queueing_at_two_machines_for_a_registration(self):
        self.publish(self.paired_remote_snapshot(with_registration=True))

        def switch(request_number, **fields):
            return self.client.post(
                "/api/queue-bot/queue-commands",
                json={
                    "request_id": f"00000000-0000-0000-0000-0000000004{request_number}",
                    "actor_qq": "12345678",
                    "operation": "SET_PAIRED_MACHINE_QUEUEING",
                    **fields,
                },
                headers=self.bot_headers,
            )

        missing = switch(80)
        invalid = switch(81, also_queues_at_paired_machine=1)
        created = switch(82, also_queues_at_paired_machine=True)
        payloads = self.pending_command_payloads()
        other_operation = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000483",
                "actor_qq": "12345678",
                "operation": "LEAVE_QUEUE",
                "also_queues_at_paired_machine": True,
            },
            headers=self.bot_headers,
        )

        self.assertEqual(400, missing.status_code)
        self.assertEqual("请选择是否允许系统在两台机台之间安排登记。", missing.get_json()["error"])
        self.assertEqual(400, invalid.status_code)
        self.assertEqual(202, created.status_code, created.get_json())
        self.assertEqual(1, len(payloads))
        self.assertEqual("SET_PAIRED_MACHINE_QUEUEING", payloads[0]["operation"])
        self.assertIs(True, payloads[0]["also_queues_at_paired_machine"])
        self.assertEqual("A", payloads[0]["machine_id"])
        self.assertEqual(400, other_operation.status_code)
        self.assertIn("这项操作不接受", other_operation.get_json()["error"])

    def test_switching_queueing_at_two_machines_needs_a_paired_machine(self):
        self.publish(self.remote_ready_snapshot(revision=65, with_registration=True))

        for choice in (True, False):
            with self.subTest(choice=choice):
                response = self.client.post(
                    "/api/queue-bot/queue-commands",
                    json={
                        "request_id": f"00000000-0000-0000-0000-00000000049{int(choice)}",
                        "actor_qq": "12345678",
                        "operation": "SET_PAIRED_MACHINE_QUEUEING",
                        "also_queues_at_paired_machine": choice,
                    },
                    headers=self.bot_headers,
                )
                # Without a pair nothing is sent to the terminal, which may be one that does
                # not know this operation.
                self.assertEqual(409, response.status_code)
                self.assertEqual(
                    "系统规则不允许自动在两台机台之间安排登记。", response.get_json()["error"]
                )
        self.assertEqual([], self.pending_command_payloads())

    def test_registration_arranged_between_two_machines_can_still_be_moved_by_hand(self):
        self.publish(
            self.paired_remote_snapshot(
                with_registration=True, registration_queues_at_both=True
            )
        )

        response = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000495",
                "actor_qq": "12345678",
                "operation": "TRANSFER_MACHINE",
                "target_machine_id": "B",
            },
            headers=self.bot_headers,
        )

        # The terminal moves it to the tail of the other machine; the choice stays on.
        self.assertEqual(202, response.status_code, response.get_json())
        payloads = self.pending_command_payloads()
        self.assertEqual(1, len(payloads))
        self.assertEqual("B", payloads[0]["target_machine_id"])

    def open_mobile_session(self, snapshot, request_number):
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": f"00000000-0000-0000-0000-0000000008{request_number}",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        )
        self.assertEqual(201, created.status_code, created.get_json())
        return created.get_json()["session_token"]

    def test_mobile_registration_offers_and_carries_the_choice_to_queue_at_two_machines(self):
        snapshot = self.paired_remote_snapshot(66)
        self.publish(snapshot)
        token = self.open_mobile_session(snapshot, 70)

        opened = self.client.get(f"/api/queue-mobile/sessions/{token}").get_json()
        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000871",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
                "also_queues_at_paired_machine": True,
            },
        )
        payloads = self.pending_command_payloads()

        self.assertEqual("B", opened["session"]["paired_machine_id"])
        self.assertEqual(snapshot["machines"]["B"]["name"].replace(" · ", "·"),
                         opened["session"]["paired_machine_name"])
        self.assertEqual(202, submitted.status_code, submitted.get_json())
        self.assertEqual(1, len(payloads))
        self.assertIs(True, payloads[0]["also_queues_at_paired_machine"])

    def test_mobile_registration_rejects_a_choice_that_cannot_apply(self):
        cases = (
            (
                "机台不属于一对机台",
                self.remote_ready_snapshot(revision=67, default_preference="SOLO"),
                3,
                True,
                "PAIRED_MACHINE_QUEUE_UNAVAILABLE",
                409,
            ),
            (
                "不是布尔值",
                self.paired_remote_snapshot(69),
                3,
                "true",
                None,
                400,
            ),
        )
        for index, (label, snapshot, revision, choice, code, status_code) in enumerate(cases):
            with self.subTest(label=label):
                self.publish(snapshot)
                token = self.open_mobile_session(snapshot, 80 + index)
                opened = self.client.get(f"/api/queue-mobile/sessions/{token}").get_json()
                response = self.client.post(
                    f"/api/queue-mobile/sessions/{token}/submit",
                    json={
                        "request_id": f"00000000-0000-0000-0000-00000000089{index}",
                        "profile_id": self.profile_id,
                        "expected_profile_revision": revision,
                        "also_queues_at_paired_machine": choice,
                    },
                )
                if label == "机台不属于一对机台":
                    self.assertIsNone(opened["session"]["paired_machine_id"])
                    self.assertIsNone(opened["session"]["paired_machine_name"])
                self.assertEqual(status_code, response.status_code, response.get_json())
                self.assertEqual(code, response.get_json().get("code"))
        self.assertEqual([], self.pending_command_payloads())

    def test_player_account_queue_reports_a_place_given_up_for_this_round(self):
        def account_registration(revision, **registration_fields):
            snapshot = self.paired_remote_snapshot(
                revision, with_registration=True, registration_queues_at_both=True
            )
            snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0].update(
                registration_fields
            )
            self.publish(snapshot)
            return self.client.get("/api/player-account/queue").get_json()[
                "registrations"
            ][0]

        self.publish(self.paired_remote_snapshot(70))
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        completed = self.client.post(
            f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
            json={"password": "first-password"},
        )
        self.assertEqual(201, completed.status_code, completed.get_json())

        queueing_at_both = account_registration(71)
        gave_up_this_round = account_registration(
            72, skips_paired_machine_this_round=True
        )

        self.assertEqual("B", queueing_at_both["paired_machine_id"])
        self.assertIs(True, queueing_at_both["also_queues_at_paired_machine"])
        self.assertIs(False, queueing_at_both["skips_paired_machine_this_round"])
        self.assertIs(True, gave_up_this_round["also_queues_at_paired_machine"])
        self.assertIs(True, gave_up_this_round["skips_paired_machine_this_round"])
        self.assertIs(False, queueing_at_both["paired_arrangement_announced"])
        self.assertIsNone(queueing_at_both["paired_arrangement_not_before"])

        # A preview at machine B announces the move; the page is told from when on.
        announced = account_registration(
            73,
            paired_arrangement_announced=True,
            paired_arrangement_not_before=1_700_000_300_000,
        )
        held = account_registration(74, paired_arrangement_announced=True)
        self.assertIs(True, announced["paired_arrangement_announced"])
        self.assertEqual(1_700_000_300_000, announced["paired_arrangement_not_before"])
        self.assertIs(True, held["paired_arrangement_announced"])
        self.assertIsNone(held["paired_arrangement_not_before"])

    def test_player_account_profile_has_no_setting_for_paired_machines(self):
        self.publish(self.remote_ready_snapshot())
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        completed = self.client.post(
            f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
            json={"password": "first-password"},
        )
        bound_profile = completed.get_json()["account"]["profile"]
        csrf_headers = {
            "X-CSRF-Token": self.client.get_cookie("maimai_q_session_csrf").value
        }

        # The account page of the removed setting sent this field.
        removed_field = self.client.patch(
            "/api/player-account/profile",
            json={
                "expected_profile_revision": bound_profile["profile_revision"],
                "paired_machine_queueing": "ON",
            },
            headers=csrf_headers,
        )

        self.assertEqual(201, completed.status_code, completed.get_json())
        self.assertNotIn("paired_machine_queueing", bound_profile)
        self.assertIs(False, bound_profile["paired_machine_queueing_introduced"])
        self.assertEqual(400, removed_field.status_code, removed_field.get_json())
        self.assertEqual("请求包含不支持的玩家资料字段。", removed_field.get_json()["error"])
        self.assertEqual(
            bound_profile["profile_revision"], self.terminal_profile()["profile_revision"]
        )

    def management_paired_snapshot(self, *, paired=True, queues_at_both=False):
        snapshot, terminal_headers = self.management_control_snapshot(with_registration=True)
        registration = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        if paired:
            snapshot["machines"]["A"]["paired_machine_id"] = "B"
            snapshot["machines"]["B"]["paired_machine_id"] = "A"
            registration["also_queues_at_paired_machine"] = queues_at_both
        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )
        self.assertEqual(204, response.status_code, response.get_json())
        return snapshot, terminal_headers

    def management_terminal_action_body(self, snapshot, request_number, **fields):
        machine = snapshot["machines"]["A"]
        return {
            "request_id": f"00000000-0000-0000-0000-0000000007{request_number}",
            "expected_queue_id": snapshot["queue_id"],
            "expected_queue_revision": snapshot["revision"],
            "expected_machine_configuration_revision": snapshot[
                "machine_configuration_revision"
            ],
            "machine_id": "A",
            "expected_machine_stable_id": machine["stable_id"],
            "expected_playing_registration_ids": [
                registration["registration_id"] for registration in machine["playing"]
            ],
            "expected_waiting_positions": [
                [registration["registration_id"] for registration in position["registrations"]]
                for position in machine["waiting_positions"]
            ],
            **fields,
        }

    def test_management_overview_and_action_cover_queueing_at_two_machines(self):
        snapshot, terminal_headers = self.management_paired_snapshot(queues_at_both=True)
        registration_id = snapshot["machines"]["A"]["waiting_positions"][0][
            "registrations"
        ][0]["registration_id"]

        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        machine_a = next(
            machine for machine in overview["queue"]["machines"] if machine["id"] == "A"
        )

        def act(request_number, **fields):
            return self.client.post(
                "/api/queue-management/terminal-actions",
                json=self.management_terminal_action_body(
                    snapshot,
                    request_number,
                    action="SET_PAIRED_MACHINE_QUEUEING",
                    registration_ids=[registration_id],
                    **fields,
                ),
                headers=self.management_headers,
            )

        missing = act(10)
        invalid = act(11, also_queues_at_paired_machine="no")
        created = act(12, also_queues_at_paired_machine=False)
        repeated = act(12, also_queues_at_paired_machine=False)
        changed = act(12, also_queues_at_paired_machine=True)
        misplaced = self.client.post(
            "/api/queue-management/terminal-actions",
            json=self.management_terminal_action_body(
                snapshot,
                13,
                action="CHECK_IN",
                registration_ids=[registration_id],
                also_queues_at_paired_machine=True,
            ),
            headers=self.management_headers,
        )
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=terminal_headers
        ).get_json()["commands"]

        self.assertEqual("B", machine_a["paired_machine_id"])
        self.assertIs(
            True,
            machine_a["waiting_positions"][0]["registrations"][0][
                "also_queues_at_paired_machine"
            ],
        )
        self.assertEqual(400, missing.status_code)
        self.assertEqual("请选择是否允许系统在两台机台之间安排登记。", missing.get_json()["error"])
        self.assertEqual(400, invalid.status_code)
        self.assertEqual(202, created.status_code, created.get_json())
        self.assertEqual(200, repeated.status_code)
        self.assertEqual(409, changed.status_code)
        self.assertEqual(400, misplaced.status_code)
        self.assertIn("这项操作不接受", misplaced.get_json()["error"])
        self.assertEqual(1, len(commands))
        self.assertEqual("MANAGEMENT_QUEUE_ACTION", commands[0]["type"])
        self.assertEqual("SET_PAIRED_MACHINE_QUEUEING", commands[0]["payload"]["action"])
        self.assertIs(False, commands[0]["payload"]["also_queues_at_paired_machine"])
        self.assertEqual([registration_id], commands[0]["payload"]["registration_ids"])

    def test_management_overview_forwards_wait_estimate_uncertain_flag(self):
        snapshot, terminal_headers = self.management_control_snapshot(
            with_registration=True
        )
        position = snapshot["machines"]["A"]["waiting_positions"][0]
        position["estimated_wait_minutes"] = 5
        position["estimated_wait_uncertain"] = True
        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )
        self.assertEqual(204, response.status_code, response.get_json())

        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        machine_a = next(
            machine for machine in overview["queue"]["machines"] if machine["id"] == "A"
        )
        machine_b = next(
            machine for machine in overview["queue"]["machines"] if machine["id"] == "B"
        )

        self.assertEqual(5, machine_a["waiting_positions"][0]["estimated_wait_minutes"])
        self.assertIs(True, machine_a["waiting_positions"][0]["estimated_wait_uncertain"])
        self.assertEqual([], machine_b["waiting_positions"])

    def test_management_turning_the_tick_box_on_records_nothing(self):
        # Staff act for a player without showing that player anything.
        snapshot, _ = self.management_paired_snapshot()
        registration_id = snapshot["machines"]["A"]["waiting_positions"][0][
            "registrations"
        ][0]["registration_id"]

        switched = self.client.post(
            "/api/queue-management/terminal-actions",
            json=self.management_terminal_action_body(
                snapshot,
                30,
                action="SET_PAIRED_MACHINE_QUEUEING",
                registration_ids=[registration_id],
                also_queues_at_paired_machine=True,
            ),
            headers=self.management_headers,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            profiles, shown = connection.execute(
                """
                SELECT COUNT(*), COALESCE(SUM(paired_machine_queueing_introduced), 0)
                FROM player_profile
                """
            ).fetchone()
        finally:
            connection.close()

        self.assertEqual(202, switched.status_code, switched.get_json())
        self.assertGreater(profiles, 0)
        self.assertEqual(0, shown)

    def test_management_overview_reports_a_place_given_up_for_this_round(self):
        snapshot, terminal_headers = self.management_control_snapshot(with_registration=True)
        snapshot["machines"]["A"]["paired_machine_id"] = "B"
        snapshot["machines"]["B"]["paired_machine_id"] = "A"
        registration = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        registration["also_queues_at_paired_machine"] = True
        registration["skips_paired_machine_this_round"] = True
        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )

        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        machine_a = next(
            machine for machine in overview["queue"]["machines"] if machine["id"] == "A"
        )
        reported = machine_a["waiting_positions"][0]["registrations"][0]

        self.assertEqual(204, published.status_code, published.get_json())
        self.assertIs(True, reported["also_queues_at_paired_machine"])
        self.assertIs(True, reported["skips_paired_machine_this_round"])
        self.assertIs(False, reported["paired_arrangement_announced"])
        self.assertIsNone(reported["paired_arrangement_not_before"])
        self.assertTrue(
            all(
                playing["skips_paired_machine_this_round"] is False
                for playing in machine_a["playing"]
            )
        )

    def test_management_overview_reports_an_announced_arrangement(self):
        snapshot, terminal_headers = self.management_control_snapshot(with_registration=True)
        snapshot["machines"]["A"]["paired_machine_id"] = "B"
        snapshot["machines"]["B"]["paired_machine_id"] = "A"
        registration = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        registration["also_queues_at_paired_machine"] = True
        registration["paired_arrangement_announced"] = True
        registration["paired_arrangement_not_before"] = 1_700_000_300_000
        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )

        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        machine_a = next(
            machine for machine in overview["queue"]["machines"] if machine["id"] == "A"
        )
        reported = machine_a["waiting_positions"][0]["registrations"][0]

        self.assertEqual(204, published.status_code, published.get_json())
        self.assertIs(True, reported["paired_arrangement_announced"])
        self.assertEqual(1_700_000_300_000, reported["paired_arrangement_not_before"])

    def test_management_cannot_switch_queueing_at_two_machines_without_a_pair(self):
        snapshot, terminal_headers = self.management_paired_snapshot(paired=False)
        registration_id = snapshot["machines"]["A"]["waiting_positions"][0][
            "registrations"
        ][0]["registration_id"]

        response = self.client.post(
            "/api/queue-management/terminal-actions",
            json=self.management_terminal_action_body(
                snapshot,
                20,
                action="SET_PAIRED_MACHINE_QUEUEING",
                registration_ids=[registration_id],
                also_queues_at_paired_machine=True,
            ),
            headers=self.management_headers,
        )
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=terminal_headers
        ).get_json()["commands"]

        self.assertEqual(409, response.status_code, response.get_json())
        self.assertEqual("系统规则不允许自动在两台机台之间安排登记。", response.get_json()["error"])
        self.assertEqual([], commands)

    def management_pair_settings_snapshot(self, *, enabled=True, reports_setting=True):
        """A bound terminal whose machines A and B are configured as a pair."""
        snapshot, terminal_headers = self.management_control_snapshot()
        stable_a = snapshot["machines"]["A"]["stable_id"]
        stable_b = snapshot["machines"]["B"]["stable_id"]
        if reports_setting:
            snapshot["paired_machine_queue_settings"] = {
                "enabled": enabled,
                "pairs": [[stable_a, stable_b]],
            }
        if enabled and reports_setting:
            snapshot["machines"]["A"]["paired_machine_id"] = "B"
            snapshot["machines"]["B"]["paired_machine_id"] = "A"
        return snapshot, terminal_headers

    def test_terminal_reports_the_pair_setting_to_the_management_overview(self):
        snapshot, terminal_headers = self.management_pair_settings_snapshot()
        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )
        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        public = self.client.get("/api/queue-status").get_json()

        self.assertEqual(204, published.status_code, published.get_json())
        self.assertEqual(
            snapshot["paired_machine_queue_settings"],
            overview["queue"]["terminal_settings"]["paired_machine_queue_settings"],
        )
        self.assertIs(True, overview["capabilities"]["PAIRED_MACHINE_QUEUE_EDIT"])
        self.assertEqual(
            snapshot["paired_machine_queue_settings"],
            public["paired_machine_queue_settings"],
        )

    def test_terminal_without_the_pair_setting_does_not_offer_it_to_management(self):
        snapshot, terminal_headers = self.management_pair_settings_snapshot(
            reports_setting=False
        )
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)
        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        stable_a = snapshot["machines"]["A"]["stable_id"]
        stable_b = snapshot["machines"]["B"]["stable_id"]

        rejected = self.client.patch(
            "/api/queue-management/terminal-settings",
            json={
                **self.management_terminal_settings_body(
                    snapshot, "00000000-0000-0000-0000-000000000760"
                ),
                "paired_machine_queue_settings": {
                    "enabled": True,
                    "pairs": [[stable_a, stable_b]],
                },
            },
            headers=self.management_headers,
        )

        self.assertIsNone(overview["queue"]["terminal_settings"]["paired_machine_queue_settings"])
        self.assertIs(False, overview["capabilities"]["PAIRED_MACHINE_QUEUE_EDIT"])
        self.assertEqual(409, rejected.status_code, rejected.get_json())
        self.assertEqual(
            "当前现场终端不支持远程修改一对机台的设置。", rejected.get_json()["error"]
        )

    def test_rejects_a_reported_pair_setting_that_does_not_match_the_machines(self):
        def snapshot_with(change):
            snapshot, terminal_headers = self.management_pair_settings_snapshot()
            change(snapshot)
            return snapshot, terminal_headers

        stable = "f" * 32
        cases = (
            ("设置说成对而机台没有", lambda s: s["machines"]["A"].update(paired_machine_id=None)
                or s["machines"]["B"].update(paired_machine_id=None), "与一对机台的设置不一致"),
            ("设置关闭而机台仍成对", lambda s: s["paired_machine_queue_settings"].update(enabled=False),
                "与一对机台的设置不一致"),
            ("不是对象", lambda s: s.update(paired_machine_queue_settings=[]), "必须是对象"),
            ("缺少字段", lambda s: s["paired_machine_queue_settings"].pop("pairs"),
                "必须正好包含 enabled 和 pairs"),
            ("开关不是布尔值", lambda s: s["paired_machine_queue_settings"].update(enabled=1),
                "enabled 必须是布尔值。"),
            ("pairs 不是数组", lambda s: s["paired_machine_queue_settings"].update(pairs={}),
                "一对机台的设置无效。"),
            ("一对不是两台", lambda s: s["paired_machine_queue_settings"].update(pairs=[[stable]]),
                "必须是两个机台内部标识"),
            ("标识不是字符串", lambda s: s["paired_machine_queue_settings"].update(pairs=[[1, 2]]),
                "必须是两个机台内部标识"),
            ("引用不存在的机台", lambda s: s["paired_machine_queue_settings"].update(
                pairs=[[s["machines"]["A"]["stable_id"], stable]]), "引用了不存在的机台"),
            ("同一台机台两次", lambda s: s["paired_machine_queue_settings"].update(
                pairs=[[s["machines"]["A"]["stable_id"]] * 2]), "最多属于一对"),
        )
        for label, change, expected_error in cases:
            with self.subTest(label=label):
                snapshot, terminal_headers = snapshot_with(change)
                response = self.client.post(
                    "/api/queue-status", json=snapshot, headers=terminal_headers
                )
                self.assertEqual(400, response.status_code, label)
                self.assertIn(expected_error, response.get_json()["error"])

    def test_management_settings_command_carries_the_pair_setting(self):
        snapshot, terminal_headers = self.management_pair_settings_snapshot(enabled=False)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=terminal_headers
            ).status_code,
        )
        stable_a = snapshot["machines"]["A"]["stable_id"]
        stable_b = snapshot["machines"]["B"]["stable_id"]
        desired = {"enabled": True, "pairs": [[stable_a, stable_b]]}

        def submit(request_number, settings):
            body = self.management_terminal_settings_body(
                snapshot, f"00000000-0000-0000-0000-0000000007{request_number}"
            )
            if settings is not None:
                body["paired_machine_queue_settings"] = settings
            return self.client.patch(
                "/api/queue-management/terminal-settings",
                json=body,
                headers=self.management_headers,
            )

        invalid = [
            submit(70, {"enabled": True, "pairs": [[stable_a, "e" * 32]]}),
            submit(71, {"enabled": True, "pairs": [[stable_a, stable_a]]}),
            submit(72, {"enabled": "yes", "pairs": []}),
            submit(73, {"enabled": True}),
            submit(74, "on"),
        ]
        created = submit(75, desired)
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=terminal_headers
        ).get_json()["commands"]

        for response in invalid:
            self.assertEqual(400, response.status_code, response.get_json())
        self.assertEqual(202, created.status_code, created.get_json())
        self.assertEqual(1, len(commands))
        self.assertEqual("UPDATE_TERMINAL_SETTINGS", commands[0]["type"])
        self.assertEqual(desired, commands[0]["payload"]["paired_machine_queue_settings"])

    def test_management_settings_command_without_the_pair_setting_leaves_it_alone(self):
        snapshot, terminal_headers = self.management_pair_settings_snapshot()
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)

        created = self.client.patch(
            "/api/queue-management/terminal-settings",
            json=self.management_terminal_settings_body(
                snapshot, "00000000-0000-0000-0000-000000000776"
            ),
            headers=self.management_headers,
        )
        payload = self.client.get(
            "/api/queue-terminal/commands", headers=terminal_headers
        ).get_json()["commands"][0]["payload"]

        self.assertEqual(202, created.status_code, created.get_json())
        # The terminal keeps its own setting when the command does not mention it.
        self.assertNotIn("paired_machine_queue_settings", payload)

    def test_management_cannot_pair_machines_of_different_capacity(self):
        snapshot, terminal_headers = self.management_pair_settings_snapshot(enabled=False)
        snapshot["paired_machine_queue_settings"]["pairs"] = []
        snapshot["registration_open"] = False
        snapshot["registration_control_open"] = False
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)
        body = self.management_terminal_settings_body(
            snapshot, "00000000-0000-0000-0000-000000000777"
        )
        # The same command changes machine B to single play and asks to pair it with A.
        body["machines"]["B"]["configuration"]["capacity"] = 1
        body["paired_machine_queue_settings"] = {
            "enabled": True,
            "pairs": [
                [snapshot["machines"]["A"]["stable_id"], snapshot["machines"]["B"]["stable_id"]]
            ],
        }

        response = self.client.patch(
            "/api/queue-management/terminal-settings",
            json=body,
            headers=self.management_headers,
        )

        self.assertEqual(400, response.status_code, response.get_json())
        self.assertEqual("一对机台的游玩容量必须相同。", response.get_json()["error"])

    def test_contact_of_a_deleted_profile_is_dropped_without_failing_the_upload(self):
        def snapshot_with_public_contact(revision):
            snapshot = self.snapshot(revision=revision)
            snapshot["schema_version"] = 5
            profile = self.player_profile()
            profile["qq_visibility"] = "PUBLIC_WEBSITE"
            snapshot["private_player_profiles"] = [profile]
            snapshot["private_player_contacts"] = [
                {
                    "registration_id": snapshot["machines"]["A"]["playing"][0][
                        "registration_id"
                    ],
                    "profile_id": self.profile_id,
                    "qq_number": "12345678",
                }
            ]
            return snapshot

        first = self.client.post(
            "/api/queue-status", json=snapshot_with_public_contact(70), headers=self.headers
        )
        before = self.client.get("/api/queue-status").get_json()
        # The server learns that the profile was deleted, while a terminal that still holds
        # it keeps uploading the profile's contact.
        connection = sqlite3.connect(self.database_path)
        try:
            scopes = [
                row[0]
                for row in connection.execute(
                    "SELECT DISTINCT device_id FROM player_profile WHERE profile_id = ?",
                    (self.profile_id,),
                )
            ]
            for scope in scopes:
                connection.execute(
                    """
                    INSERT INTO deleted_player_profile
                        (profile_scope_id, profile_id, deleted_at, command_id)
                    VALUES (?, ?, ?, ?)
                    """,
                    (scope, self.profile_id, 1_000, "00000000-0000-0000-0000-000000000700"),
                )
            connection.commit()
        finally:
            connection.close()
        second = self.client.post(
            "/api/queue-status", json=snapshot_with_public_contact(71), headers=self.headers
        )
        after = self.client.get("/api/queue-status").get_json()
        connection = sqlite3.connect(self.database_path)
        try:
            stored_contacts = connection.execute(
                "SELECT COUNT(*) FROM queue_private_contact WHERE player_id = ?",
                (self.profile_id,),
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertEqual(204, first.status_code, first.get_json())
        self.assertEqual(1, len(scopes))
        self.assertEqual("12345678", before["machines"]["A"]["playing"][0]["qq_number"])
        # The upload used to fail on every attempt for as long as the contact was sent.
        self.assertEqual(204, second.status_code, second.get_json())
        self.assertEqual(71, after["revision"])
        # Neither the contact nor the deleted profile's public QQ comes back.
        self.assertIsNone(after["machines"]["A"]["playing"][0]["qq_number"])
        self.assertEqual(0, stored_contacts)

    def test_identifiers_that_are_not_strings_are_rejected_as_invalid(self):
        self.publish(self.remote_ready_snapshot())
        for label, value in (("数字", 5), ("数组", ["x"]), ("对象", {"id": "x"}), ("布尔值", True)):
            with self.subTest(label=label, endpoint="player-bindings"):
                binding = self.client.post(
                    "/api/queue-terminal/player-bindings",
                    json={"profile_id": value},
                    headers=self.headers,
                )
                self.assertEqual(400, binding.status_code)
                self.assertEqual("玩家资料编号无效。", binding.get_json()["error"])
            with self.subTest(label=label, endpoint="installation"):
                installation = self.client.post(
                    "/api/queue-terminal/installation",
                    json={"venue_id": value, "venue_name": "机厅", "terminal_name": "终端"},
                    headers=self.headers,
                )
                self.assertEqual(400, installation.status_code)
                self.assertEqual("机厅 ID 无效。", installation.get_json()["error"])
            with self.subTest(label=label, endpoint="queue-status"):
                snapshot, terminal_headers = self.management_schema_eight_snapshot()
                snapshot["revision"] = 80
                snapshot["venue"] = {"id": value}
                upload = self.client.post(
                    "/api/queue-status", json=snapshot, headers=terminal_headers
                )
                self.assertEqual(409, upload.status_code)
                self.assertEqual("VENUE_ID_REQUIRED", upload.get_json()["code"])

    def test_values_that_cannot_be_looked_up_are_rejected_as_invalid(self):
        # A list or an object in place of a text value used to end in an unhandled error.
        event_snapshot = self.snapshot(revision=81)
        event_snapshot["recent_events"] = [
            {**self.event("00000000-0000-0000-0000-000000000781", "QUEUE_UPDATED", 990_000),
             "machine_id": ["A"]}
        ]
        event_upload = self.client.post(
            "/api/queue-status", json=event_snapshot, headers=self.headers
        )

        ask_snapshot = self.remote_ready_snapshot(revision=82, default_preference="ASK_EVERY_TIME")
        self.publish(ask_snapshot)
        token = self.open_mobile_session(ask_snapshot, 95)
        mobile = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000896",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
                "preference": ["SOLO"],
            },
        )
        join = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000897",
                "qq": "12345678",
                "machine_id": "A",
                "preference": {"value": "SOLO"},
            },
        )

        self.assertEqual(400, event_upload.status_code)
        self.assertEqual("invalid_recent_event_machine_id", event_upload.get_json()["code"])
        self.assertEqual(400, mobile.status_code)
        self.assertEqual("请选择本次游玩偏好。", mobile.get_json()["error"])
        self.assertEqual(400, join.status_code)
        self.assertEqual("preference 选项无效。", join.get_json()["error"])

    def test_rejects_paired_machines_of_different_capacity(self):
        snapshot = self.paired_snapshot(revision=43)
        snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0][
            "also_queues_at_paired_machine"
        ] = False
        snapshot["machines"]["B"]["paired_waiting_positions"] = None
        self.upgrade_snapshot_to_schema_v6(snapshot, capacities={"A": 2, "B": 1})

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(400, response.status_code)
        self.assertIn("游玩容量不同，不能设为一对机台", response.get_json()["error"])

    def test_rejects_paired_preview_positions_that_exceed_single_capacity(self):
        snapshot = self.paired_snapshot(revision=44)
        own = self.registration("f" * 24, "机台乙等待玩家")
        machine_b = snapshot["machines"]["B"]
        machine_b["waiting_positions"] = [
            {
                "index": 1,
                "position_id": "1" * 24,
                "fixed_pair": False,
                "estimated_wait_minutes": 6,
                "registrations": [own],
                "common_play_preview": None,
            }
        ]
        machine_b["registration_count"] = 2
        machine_b["waiting_position_count"] = 1
        machine_b["paired_waiting_positions"][0]["registrations"].insert(
            0, {"registration_id": "f" * 24, "paired_place_preview": False}
        )
        self.upgrade_snapshot_to_schema_v6(snapshot, capacities={"A": 1, "B": 1})

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(400, response.status_code)
        self.assertIn("每个位置只能包含 1 个登记", response.get_json()["error"])

    def test_preserves_temporary_away_state_and_rejects_invalid_count(self):
        snapshot = self.snapshot()
        registration = snapshot["machines"]["A"]["playing"][0]
        registration["temporarily_away"] = True
        registration["temporary_away_skipped_turns"] = 2

        publish = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        stored = self.client.get("/api/queue-status").get_json()

        self.assertEqual(204, publish.status_code)
        stored_registration = stored["machines"]["A"]["playing"][0]
        self.assertTrue(stored_registration["temporarily_away"])
        self.assertEqual(2, stored_registration["temporary_away_skipped_turns"])

        # Terminals from 2026-11-28 on send the count at all times.
        retained = self.snapshot(revision=5)
        retained["machines"]["A"]["playing"][0]["temporary_away_skipped_turns"] = 1
        accepted = self.client.post(
            "/api/queue-status", json=retained, headers=self.headers
        )
        self.assertEqual(204, accepted.status_code, accepted.get_json())
        stored_registration = self.client.get("/api/queue-status").get_json()["machines"][
            "A"
        ]["playing"][0]
        self.assertFalse(stored_registration["temporarily_away"])
        self.assertEqual(1, stored_registration["temporary_away_skipped_turns"])

        for revision, count in ((7, 4), (8, -1), (9, "2"), (10, True)):
            with self.subTest(count=count):
                invalid = self.snapshot(revision=revision)
                invalid["machines"]["A"]["playing"][0]["temporary_away_skipped_turns"] = count
                rejected = self.client.post(
                    "/api/queue-status", json=invalid, headers=self.headers
                )
                self.assertEqual(400, rejected.status_code)
                self.assertEqual(
                    "temporary_away_skipped_turns 数值无效。", rejected.get_json()["error"]
                )

        conflicting = self.snapshot(revision=6)
        conflicting_registration = conflicting["machines"]["A"]["playing"][0]
        conflicting_registration["deferred_once"] = True
        conflicting_registration["temporarily_away"] = True
        rejected_conflict = self.client.post(
            "/api/queue-status", json=conflicting, headers=self.headers
        )
        self.assertEqual(400, rejected_conflict.status_code)

        stale_no_show_action = self.snapshot(revision=7)
        stale_no_show_action["machines"]["A"]["playing"][0][
            "last_no_show_action_was_defer"
        ] = True
        rejected_stale_action = self.client.post(
            "/api/queue-status", json=stale_no_show_action, headers=self.headers
        )
        self.assertEqual(400, rejected_stale_action.status_code)

    def test_stores_public_events_once_and_exposes_paginated_logs(self):
        first = self.snapshot(revision=4)
        first["schema_version"] = 2
        first["recent_events"] = [
            self.event(
                "00000000-0000-0000-0000-000000000101",
                "NO_SHOW_MOVED_TO_TAIL",
                1_000_100,
            )
        ]
        second = self.snapshot(revision=5)
        second["schema_version"] = 2
        second["recent_events"] = [
            self.event(
                "00000000-0000-0000-0000-000000000102",
                "ABSENCE_CHANGED",
                1_000_200,
            ),
            first["recent_events"][0],
        ]
        second["recent_events"][0]["operation_source"] = "QQ_BOT"
        second["recent_events"][0]["machine_stable_id"] = "2" * 32
        second["recent_events"][0]["machine_name"] = "二楼 · 机台 A"

        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=first, headers=self.headers).status_code,
        )
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=second, headers=self.headers).status_code,
        )
        first_page = self.client.get("/api/queue-logs?limit=1").get_json()
        second_page = self.client.get(
            f"/api/queue-logs?limit=1&before={first_page['next_cursor']}"
        ).get_json()

        self.assertEqual("ABSENCE_CHANGED", first_page["logs"][0]["type"])
        self.assertEqual("QQ_BOT", first_page["logs"][0]["operation_source"])
        self.assertEqual("2" * 32, first_page["logs"][0]["machine_stable_id"])
        self.assertEqual("二楼·机台 A", first_page["logs"][0]["machine_name"])
        self.assertEqual("NO_SHOW_MOVED_TO_TAIL", second_page["logs"][0]["type"])
        self.assertEqual("ON_SITE_TERMINAL", second_page["logs"][0]["operation_source"])
        self.assertIsNone(second_page["logs"][0]["machine_stable_id"])
        self.assertIsNone(second_page["logs"][0]["machine_name"])
        self.assertIsNone(second_page["next_cursor"])
        self.assertTrue(first_page["capabilities"]["public_logs"])

        connection = sqlite3.connect(self.database_path)
        try:
            event_count = connection.execute("SELECT COUNT(*) FROM queue_event").fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(2, event_count)

    def test_queue_logs_can_list_one_registration(self):
        # 查看日志 in a registration's details on the website (2026-11-28).
        snapshot = self.snapshot(revision=6)
        snapshot["schema_version"] = 2
        mine = self.event("00000000-0000-0000-0000-000000000111", "REGISTRATION_ADDED", 1_000_100)
        mine["registration_ids"] = ["a" * 24]
        shared = self.event("00000000-0000-0000-0000-000000000112", "PLAYING_CHANGED", 1_000_200)
        shared["registration_ids"] = ["b" * 24, "a" * 24]
        other = self.event("00000000-0000-0000-0000-000000000113", "REGISTRATION_ADDED", 1_000_300)
        other["registration_ids"] = ["b" * 24]
        snapshot["recent_events"] = [other, shared, mine]
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=snapshot, headers=self.headers).status_code,
        )

        page = self.client.get(f"/api/queue-logs?registration_id={'a' * 24}&limit=1").get_json()
        self.assertEqual(["PLAYING_CHANGED"], [log["type"] for log in page["logs"]])
        older = self.client.get(
            f"/api/queue-logs?registration_id={'A' * 24}&limit=1&before={page['next_cursor']}"
        ).get_json()
        self.assertEqual(["REGISTRATION_ADDED"], [log["type"] for log in older["logs"]])
        self.assertEqual(["a" * 24], older["logs"][0]["registration_ids"])
        self.assertIsNone(older["next_cursor"])
        # Without the parameter every entry is listed, as before.
        self.assertEqual(3, len(self.client.get("/api/queue-logs").get_json()["logs"]))
        self.assertEqual(
            400, self.client.get("/api/queue-logs?registration_id=not-an-id").status_code
        )

    def test_public_events_drop_unknown_private_fields(self):
        snapshot = self.snapshot()
        snapshot["schema_version"] = 2
        event = self.event(
            "00000000-0000-0000-0000-000000000103",
            "REGISTRATION_UPDATED",
            1_000_300,
        )
        event["phone_number"] = "13800138000"
        event["qq_number"] = "12345678"
        snapshot["recent_events"] = [event]

        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=snapshot, headers=self.headers).status_code,
        )
        serialized = self.client.get("/api/queue-logs").get_data(as_text=True)

        self.assertNotIn("13800138000", serialized)
        self.assertNotIn("12345678", serialized)

    def test_system_event_rejects_machine_identity_with_exact_event_context(self):
        snapshot = self.snapshot()
        event = self.event(
            "00000000-0000-0000-0000-000000000104",
            "REGISTRATION_CLOSED",
            1_000_400,
        )
        event["machine_id"] = None
        event["machine_stable_id"] = "2" * 32
        event["machine_name"] = "二楼 · 机台 A"
        snapshot["recent_events"] = [event]

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(400, response.status_code)
        body = response.get_json()
        self.assertEqual("system_event_has_machine_identity", body["code"])
        self.assertEqual("recent_events[0].machine_stable_id", body["field"])
        self.assertEqual(1, body["details"]["event_number"])
        self.assertEqual(event["event_id"], body["details"]["event_id"])
        self.assertIn("最近事件第 1 条《机台 A · 队列已更新》", body["error"])
        self.assertIn("系统事件不应关联单一机台", body["error"])
        self.assertIn("字段：recent_events[0].machine_stable_id", body["error"])
        self.assertIn(f"事件编号：{event['event_id']}", body["error"])

    def test_legacy_literal_null_system_machine_name_is_repaired(self):
        snapshot = self.snapshot()
        event = self.event(
            "00000000-0000-0000-0000-000000000106",
            "REGISTRATION_CLOSED",
            1_000_600,
        )
        event["machine_id"] = None
        event["machine_stable_id"] = None
        event["machine_name"] = "null"
        event["title"] = "关闭登记排队"
        snapshot["recent_events"] = [event]

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(204, response.status_code)
        stored_event = self.client.get("/api/queue-logs").get_json()["logs"][0]
        self.assertIsNone(stored_event["machine_id"])
        self.assertIsNone(stored_event["machine_stable_id"])
        self.assertIsNone(stored_event["machine_name"])

    def test_other_system_machine_names_remain_invalid_and_identify_name_field(self):
        snapshot = self.snapshot()
        event = self.event(
            "00000000-0000-0000-0000-000000000107",
            "REGISTRATION_CLOSED",
            1_000_700,
        )
        event["machine_id"] = None
        event["machine_name"] = "入口侧 · 机台 A"
        snapshot["recent_events"] = [event]

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(400, response.status_code)
        body = response.get_json()
        self.assertEqual("system_event_has_machine_identity", body["code"])
        self.assertEqual("recent_events[0].machine_name", body["field"])
        self.assertIn("机台名称无效", body["error"])

    def test_invalid_second_event_reports_its_own_title_id_and_nested_field(self):
        snapshot = self.snapshot()
        first = self.event(
            "00000000-0000-0000-0000-000000000108",
            "REGISTRATION_UPDATED",
            1_000_800,
        )
        second = self.event(
            "00000000-0000-0000-0000-000000000109",
            "REGISTRATION_UPDATED",
            1_000_900,
        )
        second["title"] = "机台 A · 移除登记"
        second["registration_ids"] = ["a" * 24, "invalid"]
        snapshot["recent_events"] = [first, second]

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(400, response.status_code)
        body = response.get_json()
        self.assertEqual("invalid_recent_event_registration_id", body["code"])
        self.assertEqual("recent_events[1].registration_ids[1]", body["field"])
        self.assertEqual(2, body["details"]["event_number"])
        self.assertEqual(second["event_id"], body["details"]["event_id"])
        self.assertEqual(second["title"], body["details"]["event_title"])
        self.assertIn("最近事件第 2 条《机台 A · 移除登记》", body["error"])

    def test_republished_event_backfills_machine_identity_without_reinserting_it(self):
        event_id = "00000000-0000-0000-0000-000000000105"
        first = self.snapshot(revision=4)
        first["schema_version"] = 2
        first["recent_events"] = [
            self.event(event_id, "REGISTRATION_UPDATED", 1_000_500)
        ]
        second = copy.deepcopy(first)
        second["revision"] = 5
        second["recent_events"][0]["machine_stable_id"] = "3" * 32
        second["recent_events"][0]["machine_name"] = "入口侧 · 机台 A"

        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=first, headers=self.headers).status_code,
        )
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=second, headers=self.headers).status_code,
        )
        logs = self.client.get("/api/queue-logs").get_json()["logs"]

        self.assertEqual(1, len(logs))
        self.assertEqual(event_id, logs[0]["event_id"])
        self.assertEqual("3" * 32, logs[0]["machine_stable_id"])
        self.assertEqual("入口侧·机台 A", logs[0]["machine_name"])

        connection = sqlite3.connect(self.database_path)
        try:
            event_count = connection.execute(
                "SELECT COUNT(*) FROM queue_event WHERE event_id = ?", (event_id,)
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(1, event_count)

    def test_public_qq_visibility_exposes_only_the_allowed_active_contact(self):
        snapshot = self.snapshot()
        snapshot["schema_version"] = 5
        registration = snapshot["machines"]["A"]["playing"][0]
        companion = self.registration("b" * 24, "同行玩家")
        for fixed_registration in (registration, companion):
            fixed_registration["preference"] = "OPEN_TO_JOIN"
            fixed_registration["fixed_pair"] = True
            fixed_registration["fixed_pair_id"] = "f" * 24
        snapshot["machines"]["A"]["playing"].append(companion)
        public_profile = self.player_profile()
        public_profile["qq_visibility"] = "PUBLIC_WEBSITE"
        snapshot["private_player_profiles"] = [public_profile]
        snapshot["private_player_contacts"] = [
            {
                "registration_id": registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]

        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        public_response = self.client.get("/api/queue-status")
        unauthenticated = self.client.get("/api/queue-bot/players")
        wrong_role = self.client.get(
            "/api/queue-bot/players",
            headers={"Authorization": f"Bearer {self.sync_token}"},
        )
        bot_response = self.client.post(
            "/api/queue-bot/players", json={"qq": "12345678"}, headers=self.bot_headers
        )

        self.assertEqual(204, published.status_code)
        self.assertEqual(8, public_response.get_json()["schema_version"])
        public_registration = public_response.get_json()["machines"]["A"]["playing"][0]
        public_companion = public_response.get_json()["machines"]["A"]["playing"][1]
        self.assertEqual("12345678", public_registration["qq_number"])
        self.assertIsNone(public_companion["qq_number"])
        self.assertNotIn("private_player_contacts", public_response.get_data(as_text=True))
        self.assertNotIn("private_player_profiles", public_response.get_data(as_text=True))
        self.assertEqual(401, unauthenticated.status_code)
        self.assertEqual(401, wrong_role.status_code)
        self.assertEqual(200, bot_response.status_code)
        body = bot_response.get_json()
        self.assertEqual(snapshot["queue_id"], body["queue_id"])
        self.assertTrue(body["terminal"]["online"])
        self.assertLessEqual(body["terminal"]["last_seen_seconds"], 1)
        self.assertEqual(1, len(body["players"]))
        player = body["players"][0]
        self.assertEqual("12345678", player["qq_number"])
        self.assertEqual("公开昵称", player["display_id"])
        self.assertEqual("A", player["machine_id"])
        self.assertEqual("左侧·机台 A", player["machine_name"])
        self.assertTrue(player["machine_operational"])
        self.assertIsNone(player["machine_stop_reason"])
        self.assertIsNone(player["machine_stop_reason_detail"])
        self.assertEqual(900_000, player["playing_started_at"])
        self.assertEqual("PLAYING", player["position"])
        self.assertEqual(0, player["estimated_wait_minutes"])
        self.assertEqual(["同行玩家"], player["co_player_display_ids"])
        self.assertEqual("OPEN_TO_JOIN", player["preference"])
        self.assertTrue(player["fixed_pair"])
        self.assertEqual("PLAYER_PROFILE", player["registration_type"])
        self.assertEqual(800_000, player["created_at"])
        self.assertEqual(800_000, player["online_check_in_started_at"])
        self.assertIsNone(player["last_played_at"])
        profiles = self.client.post(
            "/api/queue-bot/profiles", json={"qq": "12345678"}, headers=self.bot_headers
        ).get_json()["profiles"]
        self.assertEqual(1, len(profiles))
        self.assertEqual(self.profile_id, profiles[0]["profile_id"])
        self.assertEqual("公开昵称", profiles[0]["nickname"])
        legacy_query = self.client.get(
            "/api/queue-bot/players?qq=12345678", headers=self.bot_headers
        )
        self.assertEqual(400, legacy_query.status_code)

    def test_stopped_machine_suppresses_playing_timer_and_all_wait_estimates(self):
        snapshot = self.snapshot()
        snapshot["schema_version"] = 3
        playing_registration = snapshot["machines"]["A"]["playing"][0]
        waiting_registration = self.registration("b" * 24, "等待玩家")
        machine = snapshot["machines"]["A"]
        machine.update(
            {
                "operational": False,
                "stop_reason": "NETWORK_DISCONNECTED",
                "stopped_at": 950_000,
                "registration_count": 2,
                "waiting_position_count": 1,
                "waiting_positions": [
                    {
                        "position_id": "c" * 24,
                        "fixed_pair": False,
                        "estimated_wait_minutes": 12,
                        "estimated_wait_uncertain": True,
                        "registrations": [waiting_registration],
                    }
                ],
            }
        )
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = [
            {
                "registration_id": playing_registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]

        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        public_machine = self.client.get("/api/queue-status").get_json()["machines"]["A"]
        bot_player = self.client.post(
            "/api/queue-bot/players",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()["players"][0]

        self.assertEqual(204, published.status_code)
        self.assertIsNone(public_machine["playing_started_at"])
        self.assertIsNone(
            public_machine["waiting_positions"][0]["estimated_wait_minutes"]
        )
        self.assertIs(
            False, public_machine["waiting_positions"][0]["estimated_wait_uncertain"]
        )
        self.assertFalse(bot_player["machine_operational"])
        self.assertIsNone(bot_player["playing_started_at"])
        self.assertIsNone(bot_player["estimated_wait_minutes"])
        self.assertIs(False, bot_player["estimated_wait_uncertain"])

    def test_exposes_only_computed_business_hours_state(self):
        snapshot = self.snapshot()
        snapshot["schema_version"] = 3
        snapshot["onebot_sync_enabled"] = True
        snapshot["business_hours"] = {
            "enabled": True,
            "outside": False,
            "closing_soon": True,
            "closing_grace": False,
            "closes_at": 1_060_000,
            "registration_closes_at": None,
        }

        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        public_snapshot = self.client.get("/api/queue-status").get_json()

        self.assertEqual(204, published.status_code)
        self.assertTrue(public_snapshot["onebot_sync_enabled"])
        self.assertEqual(snapshot["business_hours"], public_snapshot["business_hours"])
        self.assertNotIn("weekly_hours", public_snapshot["business_hours"])
        self.assertNotIn("opening_minutes", public_snapshot["business_hours"])
        bot_snapshot = self.client.post(
            "/api/queue-bot/players", json={}, headers=self.bot_headers
        ).get_json()
        self.assertEqual(snapshot["registration_open"], bot_snapshot["registration_open"])
        self.assertEqual(snapshot["business_hours"], bot_snapshot["business_hours"])

        closing = copy.deepcopy(snapshot)
        closing["revision"] = 5
        closing["business_hours"] = {
            "enabled": True,
            "outside": True,
            "closing_soon": False,
            "closing_grace": True,
            "closes_at": None,
            "registration_closes_at": 2_200_000,
        }
        accepted_closing = self.client.post(
            "/api/queue-status", json=closing, headers=self.headers
        )
        self.assertEqual(204, accepted_closing.status_code)
        closing_bot_snapshot = self.client.post(
            "/api/queue-bot/players", json={}, headers=self.bot_headers
        ).get_json()
        self.assertEqual(closing["business_hours"], closing_bot_snapshot["business_hours"])
        self.assertEqual(
            closing["business_hours"],
            self.client.get("/api/queue-status").get_json()["business_hours"],
        )

        invalid = copy.deepcopy(snapshot)
        invalid["revision"] = 6
        invalid["business_hours"]["weekly_hours"] = {}
        rejected = self.client.post(
            "/api/queue-status", json=invalid, headers=self.headers
        )
        self.assertEqual(400, rejected.status_code)

    def test_disabling_bot_link_invalidates_commands_and_drops_notification_backlog(self):
        registration_id = self.snapshot()["machines"]["A"]["playing"][0][
            "registration_id"
        ]
        first_event = self.event(
            "00000000-0000-0000-0000-000000000301",
            "PLAYING_CHANGED",
            1_000_100,
        )
        first_event["operation_source"] = "ON_SITE_TERMINAL"
        enabled = self.snapshot(revision=4)
        enabled["schema_version"] = 3
        enabled["onebot_sync_enabled"] = True
        enabled["private_player_profiles"] = [self.player_profile()]
        enabled["private_player_contacts"] = [
            {
                "registration_id": registration_id,
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        enabled["recent_events"] = [first_event]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=enabled, headers=self.headers
            ).status_code,
        )

        command_id = "00000000-0000-0000-0000-000000000302"
        created = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "联动关闭前的修改",
            },
            headers=self.bot_headers,
        )
        self.assertEqual(202, created.status_code)

        disabled_event = self.event(
            "00000000-0000-0000-0000-000000000303",
            "REGISTRATION_UPDATED",
            1_000_200,
        )
        disabled_event["operation_source"] = "SYSTEM_AUTOMATIC"
        disabled = copy.deepcopy(enabled)
        disabled["revision"] = 5
        disabled["onebot_sync_enabled"] = False
        disabled["recent_events"] = [first_event, disabled_event]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=disabled, headers=self.headers
            ).status_code,
        )

        blocked_responses = [
            self.client.get("/api/queue-bot/players", headers=self.bot_headers),
            self.client.post(
                "/api/queue-bot/events",
                json={"qq": "12345678", "after": 0},
                headers=self.bot_headers,
            ),
            self.client.post(
                "/api/queue-bot/profiles",
                json={"qq": "12345678"},
                headers=self.bot_headers,
            ),
            self.client.patch(
                f"/api/queue-bot/profiles/{self.profile_id}",
                json={
                    "request_id": "00000000-0000-0000-0000-000000000304",
                    "actor_qq": "12345678",
                    "nickname": "不应执行",
                },
                headers=self.bot_headers,
            ),
            self.client.get(
                f"/api/queue-bot/commands/{command_id}",
                headers=self.bot_headers,
            ),
        ]
        self.assertTrue(all(response.status_code == 503 for response in blocked_responses))
        self.assertTrue(
            all(
                response.get_json()["error"] == "QQ Bot 联动已关闭。"
                for response in blocked_responses
            )
        )
        self.assertEqual(
            [],
            self.client.get(
                "/api/queue-terminal/commands", headers=self.headers
            ).get_json()["commands"],
        )

        connection = sqlite3.connect(self.database_path)
        try:
            # Kept for the player app, none of them for the Bot.
            recipient_count = connection.execute(
                "SELECT COUNT(*) FROM queue_event_recipient WHERE for_bot = 1"
            ).fetchone()[0]
            profile_count = connection.execute(
                "SELECT COUNT(*) FROM player_profile"
            ).fetchone()[0]
            command = connection.execute(
                """
                SELECT status, result_source, result_detail
                FROM terminal_command WHERE command_id = ?
                """,
                (command_id,),
            ).fetchone()
        finally:
            connection.close()
        self.assertEqual(0, recipient_count)
        self.assertEqual(1, profile_count)
        self.assertEqual(
            ("REJECTED", "BOT_DISABLED", "QQ Bot 联动已关闭，这次操作没有执行。"),
            command,
        )

        reenabled_event = self.event(
            "00000000-0000-0000-0000-000000000305",
            "ABSENCE_CHANGED",
            1_000_300,
        )
        reenabled_event["operation_source"] = "QQ_BOT"
        reenabled = copy.deepcopy(disabled)
        reenabled["revision"] = 6
        reenabled["onebot_sync_enabled"] = True
        reenabled["recent_events"] = [first_event, disabled_event, reenabled_event]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=reenabled, headers=self.headers
            ).status_code,
        )

        notifications = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]
        preserved_profiles = self.client.post(
            "/api/queue-bot/profiles",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()["profiles"]
        rejected_command = self.client.get(
            f"/api/queue-bot/commands/{command_id}", headers=self.bot_headers
        ).get_json()

        self.assertEqual([reenabled_event["event_id"]], [
            event["event_id"] for event in notifications
        ])
        self.assertEqual("QQ_BOT", notifications[0]["operation_source"])
        self.assertEqual(1, len(preserved_profiles))
        self.assertEqual("REJECTED", rejected_command["status"])
        self.assertEqual("BOT_DISABLED", rejected_command["result_source"])

    def test_bot_profile_update_is_applied_only_after_terminal_acknowledges_it(self):
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=snapshot, headers=self.headers).status_code,
        )
        command_id = "00000000-0000-0000-0000-000000000777"
        update = {
            "request_id": command_id,
            "actor_qq": "12345678",
            "nickname": "云端新昵称",
            "gender": "FEMALE",
            "default_preference": "SOLO",
        }

        created = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json=update,
            headers=self.bot_headers,
        )
        repeated = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json=update,
            headers=self.bot_headers,
        )
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        unchanged_profile = self.client.post(
            "/api/queue-bot/profiles", json={"qq": "12345678"}, headers=self.bot_headers
        ).get_json()["profiles"][0]

        self.assertEqual(202, created.status_code)
        self.assertEqual(200, repeated.status_code)
        self.assertEqual("PENDING", created.get_json()["status"])
        self.assertEqual(1, len(commands))
        self.assertEqual(command_id, commands[0]["command_id"])
        self.assertEqual(950_000, commands[0]["payload"]["expected_updated_at"])
        self.assertEqual("云端新昵称", commands[0]["payload"]["nickname"])
        self.assertEqual("公开昵称", unchanged_profile["nickname"])

        acknowledged = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "APPLIED", "detail": "玩家资料已由终端更新。"},
            headers=self.headers,
        )
        command_status = self.client.get(
            f"/api/queue-bot/commands/{command_id}", headers=self.bot_headers
        )
        profile_after_ack = self.client.post(
            "/api/queue-bot/profiles",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()["profiles"][0]

        self.assertEqual(200, acknowledged.status_code)
        self.assertEqual("APPLIED", command_status.get_json()["status"])
        self.assertEqual("公开昵称", profile_after_ack["nickname"])
        self.assertEqual([], self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"])

        updated_snapshot = self.snapshot(revision=5)
        updated_snapshot["schema_version"] = 3
        updated_profile = self.player_profile()
        updated_profile.update(
            {
                "nickname": "云端新昵称",
                "gender": "FEMALE",
                "default_preference": "SOLO",
                "updated_at": 1_100_000,
            }
        )
        updated_snapshot["private_player_profiles"] = [updated_profile]
        updated_snapshot["private_player_contacts"] = []
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=updated_snapshot, headers=self.headers
            ).status_code,
        )
        synced_profile = self.client.post(
            "/api/queue-bot/profiles", json={"qq": "12345678"}, headers=self.bot_headers
        ).get_json()["profiles"][0]
        repeated_after_profile_changed = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json=update,
            headers=self.bot_headers,
        )
        self.assertEqual("云端新昵称", synced_profile["nickname"])
        self.assertEqual("FEMALE", synced_profile["gender"])
        self.assertEqual("SOLO", synced_profile["default_preference"])
        self.assertEqual(200, repeated_after_profile_changed.status_code)
        self.assertEqual(command_id, repeated_after_profile_changed.get_json()["command_id"])

    def test_bot_profile_update_is_rejected_immediately_while_terminal_is_offline(self):
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (int(time.time()) - 91,),
            )
            connection.commit()
        finally:
            connection.close()

        response = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": "00000000-0000-0000-0000-000000000786",
                "actor_qq": "12345678",
                "nickname": "不应排队等待的修改",
            },
            headers=self.bot_headers,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            command_count = connection.execute(
                "SELECT COUNT(*) FROM terminal_command"
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertEqual(503, response.status_code)
        self.assertEqual(
            "现场终端暂时离线，暂不能修改玩家资料。",
            response.get_json()["error"],
        )
        self.assertEqual(0, command_count)

    def test_concurrent_profile_updates_create_only_one_pending_command(self):
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        barrier = Barrier(2)

        def submit(command_id: str):
            with self.app.test_client() as client:
                barrier.wait(timeout=5)
                response = client.patch(
                    f"/api/queue-bot/profiles/{self.profile_id}",
                    json={
                        "request_id": command_id,
                        "actor_qq": "12345678",
                        "nickname": "并发昵称",
                    },
                    headers=self.bot_headers,
                )
                return response.status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = sorted(executor.map(submit, [
                "00000000-0000-0000-0000-000000000784",
                "00000000-0000-0000-0000-000000000785",
            ]))
        connection = sqlite3.connect(self.database_path)
        try:
            pending_count = connection.execute(
                "SELECT COUNT(*) FROM terminal_command WHERE status = 'PENDING'"
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertEqual([202, 409], statuses)
        self.assertEqual(1, pending_count)

    def test_command_result_is_first_writer_wins(self):
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        command_id = "00000000-0000-0000-0000-000000000780"
        self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "先确认的昵称",
            },
            headers=self.bot_headers,
        )
        self.client.get("/api/queue-terminal/commands", headers=self.headers)

        first = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "APPLIED", "detail": "第一次回执"},
            headers=self.headers,
        )
        second = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "REJECTED", "detail": "迟到的相反回执"},
            headers=self.headers,
        )

        self.assertEqual("APPLIED", first.get_json()["status"])
        self.assertEqual("APPLIED", second.get_json()["status"])
        self.assertEqual("第一次回执", second.get_json()["result_detail"])

    def test_terminal_instance_claim_lease_returns_a_command_only_once(self):
        instance_headers = {
            **self.headers,
            "X-Terminal-Instance-ID": "00000000-0000-0000-0000-000000000811",
            "X-Terminal-Instance-Generation": "1",
        }
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=instance_headers
            ).status_code,
        )
        command_id = "00000000-0000-0000-0000-000000000812"
        self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "租约测试",
            },
            headers=self.bot_headers,
        )

        first = self.client.get(
            "/api/queue-terminal/commands", headers=instance_headers
        ).get_json()["commands"]
        repeated = self.client.get(
            "/api/queue-terminal/commands", headers=instance_headers
        ).get_json()["commands"]

        self.assertEqual([command_id], [item["command_id"] for item in first])
        self.assertEqual(instance_headers["X-Terminal-Instance-ID"], first[0]["claimed_instance"])
        self.assertEqual([], repeated)

        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE terminal_command SET claimed_at = ? WHERE command_id = ?",
                (int(time.time()) - 20, command_id),
            )
            connection.commit()
        finally:
            connection.close()

        reclaimed = self.client.get(
            "/api/queue-terminal/commands", headers=instance_headers
        ).get_json()["commands"]
        self.assertEqual([command_id], [item["command_id"] for item in reclaimed])

    def test_newer_runtime_instance_excludes_the_previous_instance(self):
        old_headers = {
            **self.headers,
            "X-Terminal-Instance-ID": "00000000-0000-0000-0000-000000000821",
            "X-Terminal-Instance-Generation": "1",
        }
        new_headers = {
            **self.headers,
            "X-Terminal-Instance-ID": "00000000-0000-0000-0000-000000000822",
            "X-Terminal-Instance-Generation": "2",
        }
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.client.post("/api/queue-status", json=snapshot, headers=old_headers)
        command_id = "00000000-0000-0000-0000-000000000823"
        self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "实例接管",
            },
            headers=self.bot_headers,
        )
        self.assertEqual(
            [command_id],
            [
                item["command_id"]
                for item in self.client.get(
                    "/api/queue-terminal/commands", headers=old_headers
                ).get_json()["commands"]
            ],
        )

        replacement_snapshot = copy.deepcopy(snapshot)
        replacement_snapshot["revision"] = 5
        replaced = self.client.post(
            "/api/queue-status", json=replacement_snapshot, headers=new_headers
        )
        stale_publish = self.client.post(
            "/api/queue-status",
            json={**replacement_snapshot, "revision": 6},
            headers=old_headers,
        )
        stale_fetch = self.client.get(
            "/api/queue-terminal/commands", headers=old_headers
        )
        stale_result = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "APPLIED", "detail": "旧实例不应成功"},
            headers=old_headers,
        )
        new_commands = self.client.get(
            "/api/queue-terminal/commands", headers=new_headers
        ).get_json()["commands"]
        completed = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={
                "status": "APPLIED",
                "detail": "新实例已处理",
                "result_registration_id": "c" * 24,
            },
            headers=new_headers,
        )

        self.assertEqual(204, replaced.status_code)
        self.assertEqual(409, stale_publish.status_code)
        self.assertEqual("STALE_TERMINAL_INSTANCE", stale_publish.get_json()["code"])
        self.assertEqual(409, stale_fetch.status_code)
        self.assertEqual(409, stale_result.status_code)
        self.assertEqual([command_id], [item["command_id"] for item in new_commands])
        self.assertEqual("APPLIED", completed.get_json()["status"])
        self.assertEqual("c" * 24, completed.get_json()["result_registration_id"])

    def test_new_runtime_instance_rejects_queue_command_for_reassigned_machine(self):
        old_headers = {
            **self.headers,
            "X-Terminal-Instance-ID": "00000000-0000-0000-0000-000000000831",
            "X-Terminal-Instance-Generation": "1",
        }
        new_headers = {
            **self.headers,
            "X-Terminal-Instance-ID": "00000000-0000-0000-0000-000000000832",
            "X-Terminal-Instance-Generation": "2",
        }
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["machine_configuration_revision"] = 9
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=old_headers
            ).status_code,
        )
        command_id = "00000000-0000-0000-0000-000000000833"
        created = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "operation": "JOIN_QUEUE",
                "machine_id": "B",
                "expected_queue_id": snapshot["queue_id"],
                "expected_machine_configuration_revision": 9,
            },
            headers=self.bot_headers,
        )
        self.assertEqual(202, created.status_code)

        replacement = copy.deepcopy(snapshot)
        replacement["revision"] += 1
        replacement["machines"]["B"]["stable_id"] = "f" * 32
        published = self.client.post(
            "/api/queue-status", json=replacement, headers=new_headers
        )
        command = self.client.get(
            f"/api/queue-bot/commands/{command_id}", headers=self.bot_headers
        ).get_json()
        pending = self.client.get(
            "/api/queue-terminal/commands", headers=new_headers
        ).get_json()["commands"]

        self.assertEqual(204, published.status_code)
        self.assertEqual("REJECTED", command["status"])
        self.assertEqual("SERVER_MIGRATION", command["result_source"])
        self.assertIn("原队列或机台配置发生变化", command["result_detail"])
        self.assertNotIn(command_id, [item["command_id"] for item in pending])

    def test_pending_command_expires_and_allows_a_new_request(self):
        self.app.config["COMMAND_TIMEOUT_SECONDS"] = 1
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        command_id = "00000000-0000-0000-0000-000000000781"
        self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "已经超时的修改",
            },
            headers=self.bot_headers,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE terminal_command SET created_at = ? WHERE command_id = ?",
                (int(time.time()) - 2, command_id),
            )
            connection.commit()
        finally:
            connection.close()

        expired = self.client.get(
            f"/api/queue-bot/commands/{command_id}", headers=self.bot_headers
        )
        replacement = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": "00000000-0000-0000-0000-000000000782",
                "actor_qq": "12345678",
                "nickname": "重新提交的修改",
            },
            headers=self.bot_headers,
        )

        self.assertEqual("REJECTED", expired.get_json()["status"])
        self.assertIn("有效时间", expired.get_json()["result_detail"])
        self.assertEqual(202, replacement.status_code)

    def test_claimed_command_late_applied_result_corrects_server_timeout(self):
        self.app.config["COMMAND_TIMEOUT_SECONDS"] = 1
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        command_id = "00000000-0000-0000-0000-000000000786"
        self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "断网期间已写入",
            },
            headers=self.bot_headers,
        )
        claimed = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"][0]
        self.assertIsNotNone(claimed["claimed_at"])
        self.assertEqual("terminal-1", claimed["claimed_terminal"])

        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE terminal_command SET created_at = ? WHERE command_id = ?",
                (int(time.time()) - 2, command_id),
            )
            connection.commit()
        finally:
            connection.close()
        expired = self.client.get(
            f"/api/queue-bot/commands/{command_id}", headers=self.bot_headers
        ).get_json()
        self.assertEqual("REJECTED", expired["status"])
        self.assertEqual("SERVER_TIMEOUT", expired["result_source"])

        late_applied = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "APPLIED", "detail": "资料已在断网前写入本机。"},
            headers=self.headers,
        ).get_json()
        contrary_replay = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "REJECTED", "detail": "迟到的相反结果"},
            headers=self.headers,
        ).get_json()

        self.assertEqual("APPLIED", late_applied["status"])
        self.assertEqual("TERMINAL", late_applied["result_source"])
        self.assertEqual("APPLIED", contrary_replay["status"])
        self.assertEqual("资料已在断网前写入本机。", contrary_replay["result_detail"])

    def test_unclaimed_timeout_cannot_be_overridden_by_terminal_result(self):
        self.app.config["COMMAND_TIMEOUT_SECONDS"] = 1
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        command_id = "00000000-0000-0000-0000-000000000787"
        self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "从未领取的命令",
            },
            headers=self.bot_headers,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE terminal_command SET created_at = ? WHERE command_id = ?",
                (int(time.time()) - 2, command_id),
            )
            connection.commit()
        finally:
            connection.close()

        late_result = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "APPLIED", "detail": "不应接受"},
            headers=self.headers,
        ).get_json()

        self.assertEqual("REJECTED", late_result["status"])
        self.assertEqual("SERVER_TIMEOUT", late_result["result_source"])

    def test_previous_terminal_cannot_correct_timeout_after_takeover(self):
        self.app.config["ALLOWED_DEVICE_ID"] = ""
        self.app.config["PRIMARY_DEVICE_ID"] = "terminal-2"
        self.app.config["COMMAND_TIMEOUT_SECONDS"] = 1
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        command_id = "00000000-0000-0000-0000-000000000788"
        self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "旧终端领取的修改",
            },
            headers=self.bot_headers,
        )
        self.client.get("/api/queue-terminal/commands", headers=self.headers)
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE terminal_command SET created_at = ? WHERE command_id = ?",
                (int(time.time()) - 2, command_id),
            )
            connection.commit()
        finally:
            connection.close()
        self.client.get(
            f"/api/queue-bot/commands/{command_id}", headers=self.bot_headers
        )

        terminal_two_headers = {**self.headers, "X-Device-ID": "terminal-2"}
        takeover_snapshot = copy.deepcopy(snapshot)
        takeover_snapshot["revision"] = 5
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status",
                json=takeover_snapshot,
                headers=terminal_two_headers,
            ).status_code,
        )
        old_terminal_result = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "APPLIED", "detail": "旧终端迟到的回执"},
            headers=self.headers,
        )

        self.assertEqual(409, old_terminal_result.status_code)
        self.assertEqual(
            "STALE_TERMINAL_INSTANCE", old_terminal_result.get_json()["code"]
        )

    def test_terminal_takeover_reassigns_pending_commands(self):
        self.app.config["ALLOWED_DEVICE_ID"] = ""
        self.app.config["PRIMARY_DEVICE_ID"] = "terminal-2"
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        command_id = "00000000-0000-0000-0000-000000000783"
        self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "nickname": "接管后的修改",
            },
            headers=self.bot_headers,
        )
        terminal_two_headers = {
            **self.headers,
            "X-Device-ID": "terminal-2",
        }
        takeover_snapshot = self.snapshot(revision=5)
        takeover_snapshot["schema_version"] = 3
        takeover_snapshot["private_player_profiles"] = [self.player_profile()]
        takeover_snapshot["private_player_contacts"] = []

        takeover = self.client.post(
            "/api/queue-status", json=takeover_snapshot, headers=terminal_two_headers
        )
        old_commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        )
        new_commands = self.client.get(
            "/api/queue-terminal/commands", headers=terminal_two_headers
        ).get_json()["commands"]

        self.assertEqual(204, takeover.status_code)
        self.assertEqual(409, old_commands.status_code)
        self.assertEqual("STALE_TERMINAL_INSTANCE", old_commands.get_json()["code"])
        self.assertEqual([command_id], [item["command_id"] for item in new_commands])

    def test_terminal_takeover_rejects_queue_commands_for_changed_machine_identity(self):
        self.app.config["ALLOWED_DEVICE_ID"] = ""
        self.app.config["PRIMARY_DEVICE_ID"] = "terminal-2"
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["machine_configuration_revision"] = 9
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        command_id = "00000000-0000-0000-0000-000000000782"
        created = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "operation": "JOIN_QUEUE",
                "machine_id": "B",
                "expected_queue_id": snapshot["queue_id"],
                "expected_machine_configuration_revision": 9,
            },
            headers=self.bot_headers,
        )
        self.assertEqual(202, created.status_code)

        takeover_snapshot = copy.deepcopy(snapshot)
        takeover_snapshot["revision"] += 1
        takeover_snapshot["machines"]["B"]["stable_id"] = "f" * 32
        terminal_two_headers = {**self.headers, "X-Device-ID": "terminal-2"}
        takeover = self.client.post(
            "/api/queue-status",
            json=takeover_snapshot,
            headers=terminal_two_headers,
        )
        command = self.client.get(
            f"/api/queue-bot/commands/{command_id}", headers=self.bot_headers
        ).get_json()
        new_commands = self.client.get(
            "/api/queue-terminal/commands", headers=terminal_two_headers
        ).get_json()["commands"]

        self.assertEqual(204, takeover.status_code)
        self.assertEqual("REJECTED", command["status"])
        self.assertEqual("SERVER_MIGRATION", command["result_source"])
        self.assertIn("原队列或机台配置发生变化", command["result_detail"])
        self.assertNotIn(command_id, [item["command_id"] for item in new_commands])

    def test_terminal_takeover_keeps_queue_commands_for_same_machine_identity(self):
        self.app.config["ALLOWED_DEVICE_ID"] = ""
        self.app.config["PRIMARY_DEVICE_ID"] = "terminal-2"
        snapshot = self.remote_ready_snapshot(revision=4)
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["machine_configuration_revision"] = 9
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        command_id = "00000000-0000-0000-0000-000000000781"
        created = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": command_id,
                "actor_qq": "12345678",
                "operation": "JOIN_QUEUE",
                "machine_id": "B",
                "expected_queue_id": snapshot["queue_id"],
                "expected_machine_configuration_revision": 9,
            },
            headers=self.bot_headers,
        )
        self.assertEqual(202, created.status_code)

        takeover_snapshot = copy.deepcopy(snapshot)
        takeover_snapshot["revision"] += 1
        terminal_two_headers = {**self.headers, "X-Device-ID": "terminal-2"}
        takeover = self.client.post(
            "/api/queue-status",
            json=takeover_snapshot,
            headers=terminal_two_headers,
        )
        new_commands = self.client.get(
            "/api/queue-terminal/commands", headers=terminal_two_headers
        ).get_json()["commands"]

        self.assertEqual(204, takeover.status_code)
        self.assertIn(command_id, [item["command_id"] for item in new_commands])

    def test_bot_cannot_update_another_qq_or_change_the_identity_field(self):
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = []
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)

        wrong_actor = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": "00000000-0000-0000-0000-000000000778",
                "actor_qq": "87654321",
                "nickname": "越权昵称",
            },
            headers=self.bot_headers,
        )
        identity_change = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": "00000000-0000-0000-0000-000000000779",
                "actor_qq": "12345678",
                "qq_number": "87654321",
            },
            headers=self.bot_headers,
        )

        self.assertEqual(403, wrong_actor.status_code)
        self.assertEqual(400, identity_change.status_code)

    def test_private_qq_binding_routes_events_after_registration_leaves(self):
        first = self.snapshot(revision=4)
        first["schema_version"] = 5
        registration = first["machines"]["A"]["playing"][0]
        profile = self.player_profile()
        profile["notify_playing_position"] = True
        first["private_player_profiles"] = [profile]
        first["recent_events"] = [
            self.event(
                "00000000-0000-0000-0000-000000000199",
                "PLAYING_CHANGED",
                1_000_100,
            )
        ]
        first["private_player_contacts"] = [
            {
                "registration_id": registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        second = self.snapshot(revision=5)
        second["schema_version"] = 5
        second["machines"]["A"] = self.machine(name="左侧 · 机台 A")
        second["private_player_profiles"] = [profile]
        second["private_player_contacts"] = []

        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=first, headers=self.headers).status_code,
        )
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=second, headers=self.headers).status_code,
        )
        players = self.client.get(
            "/api/queue-bot/players", headers=self.bot_headers
        ).get_json()["players"]
        events_response = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()

        self.assertEqual([], players)
        self.assertEqual(1, len(events_response["events"]))
        event = events_response["events"][0]
        self.assertEqual("PLAYING_CHANGED", event["type"])
        self.assertEqual("12345678", event["affected_players"][0]["qq_number"])
        self.assertEqual(event["cursor"], events_response["next_cursor"])
        self.assertEqual(event["cursor"], events_response["latest_cursor"])

    def test_join_and_leave_between_snapshots_still_route_both_events(self):
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 5
        registration = snapshot["machines"]["A"]["playing"][0]
        snapshot["machines"]["A"] = self.machine(name="左侧 · 机台 A")
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = [
            {
                "registration_id": registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        snapshot["recent_events"] = [
            self.event(
                "00000000-0000-0000-0000-000000000194",
                "ONLINE_REGISTRATION_ADDED",
                1_000_100,
            ),
            self.event(
                "00000000-0000-0000-0000-000000000195",
                "REGISTRATION_REMOVED",
                1_000_200,
            ),
        ]

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        players = self.client.get(
            "/api/queue-bot/players", headers=self.bot_headers
        ).get_json()["players"]
        events = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]

        self.assertEqual(204, response.status_code)
        self.assertEqual([], players)
        self.assertEqual(
            ["ONLINE_REGISTRATION_ADDED", "REGISTRATION_REMOVED"],
            [event["type"] for event in events],
        )
        self.assertTrue(all(event["affected_players"] for event in events))

    def test_composite_event_uses_every_related_notification_category(self):
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 5
        registration = snapshot["machines"]["A"]["playing"][0]
        profile = self.player_profile()
        profile.update(
            notify_queue_changes=False,
            notify_playing_position=True,
            notify_online_check_in=False,
            notify_absence=False,
            notify_machine_status=False,
        )
        event = self.event(
            "00000000-0000-0000-0000-000000000196",
            "ONLINE_CHECK_IN_MISSED",
            1_000_100,
        )
        event["notification_categories"] = [
            "ONLINE_CHECK_IN",
            "PLAYING_POSITION",
            "QUEUE_CHANGES",
        ]
        snapshot["private_player_profiles"] = [profile]
        snapshot["private_player_contacts"] = [{
            "registration_id": registration["registration_id"],
            "profile_id": self.profile_id,
            "qq_number": "12345678",
        }]
        snapshot["recent_events"] = [event]

        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        events = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]

        self.assertEqual(1, len(events))
        self.assertEqual(event["notification_categories"], events[0]["notification_categories"])

    def test_new_queue_reset_event_notifies_players_from_previous_batch(self):
        first = self.snapshot(revision=4)
        first["schema_version"] = 3
        registration = first["machines"]["A"]["playing"][0]
        first["private_player_profiles"] = [self.player_profile()]
        first["private_player_contacts"] = [
            {
                "registration_id": registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=first, headers=self.headers
            ).status_code,
        )

        reset_event_id = "00000000-0000-0000-0000-000000000195"
        second = self.snapshot(
            queue_id="00000000-0000-0000-0000-000000000002",
            revision=5,
        )
        second["schema_version"] = 3
        second["machines"]["A"] = self.machine(name="左侧 · 机台 A")
        second["private_player_profiles"] = [self.player_profile()]
        second["private_player_contacts"] = []
        reset_event = self.event(reset_event_id, "QUEUE_RESET", 1_000_200)
        reset_event.update(
            {
                "machine_id": None,
                "title": "开始新的队列",
                "detail": "未载入上次保存的 1 个登记，已从空队列开始。",
                "registration_ids": [],
            }
        )
        second["recent_events"] = [reset_event]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=second, headers=self.headers
            ).status_code,
        )

        events_response = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()
        public_logs = self.client.get("/api/queue-logs").get_json()["logs"]

        self.assertEqual(second["queue_id"], events_response["queue_id"])
        self.assertEqual(
            [reset_event_id],
            [event["event_id"] for event in events_response["events"]],
        )
        self.assertEqual(
            "12345678",
            events_response["events"][0]["affected_players"][0]["qq_number"],
        )
        self.assertEqual(
            [registration["registration_id"]],
            public_logs[0]["registration_ids"],
        )

    def test_current_registration_cannot_inherit_a_stale_qq_binding(self):
        first = self.snapshot(revision=4)
        first["schema_version"] = 3
        registration = first["machines"]["A"]["playing"][0]
        first["private_player_profiles"] = [self.player_profile()]
        first["private_player_contacts"] = [
            {
                "registration_id": registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=first, headers=self.headers
            ).status_code,
        )

        second = copy.deepcopy(first)
        second["revision"] = 5
        second["private_player_contacts"] = []
        current_event = self.event(
            "00000000-0000-0000-0000-000000000198",
            "REGISTRATION_UPDATED",
            1_000_200,
        )
        second["recent_events"] = [current_event]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=second, headers=self.headers
            ).status_code,
        )

        events = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]
        connection = sqlite3.connect(self.database_path)
        try:
            contact_count = connection.execute(
                "SELECT COUNT(*) FROM queue_private_contact"
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertEqual([], events)
        self.assertEqual(0, contact_count)

    def test_profile_can_rejoin_same_queue_with_a_new_registration_id(self):
        first = self.snapshot(revision=4)
        first["schema_version"] = 3
        first_registration = first["machines"]["A"]["playing"][0]
        first["private_player_profiles"] = [self.player_profile()]
        first["private_player_contacts"] = [
            {
                "registration_id": first_registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=first, headers=self.headers
            ).status_code,
        )

        second = self.snapshot(revision=5)
        second["schema_version"] = 3
        second_registration = self.registration("c" * 24, "公开昵称")
        second["machines"]["A"]["playing"] = [second_registration]
        second["machines"]["A"]["registration_count"] = 1
        second["private_player_profiles"] = [self.player_profile()]
        second["private_player_contacts"] = [
            {
                "registration_id": second_registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            },
            {
                "registration_id": first_registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            },
        ]
        removed_event = self.event(
            "00000000-0000-0000-0000-000000000195",
            "REGISTRATION_REMOVED",
            1_000_200,
        )
        removed_event["registration_ids"] = [first_registration["registration_id"]]
        second["recent_events"] = [removed_event]

        response = self.client.post(
            "/api/queue-status", json=second, headers=self.headers
        )
        players = self.client.post(
            "/api/queue-bot/players",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()["players"]
        events = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]
        connection = sqlite3.connect(self.database_path)
        try:
            stored_registration_ids = [
                row[0]
                for row in connection.execute(
                    "SELECT registration_id FROM queue_private_contact"
                )
            ]
        finally:
            connection.close()

        self.assertEqual(204, response.status_code)
        self.assertEqual(
            [second_registration["registration_id"]],
            [player["registration_id"] for player in players],
        )
        self.assertEqual(
            [removed_event["event_id"]],
            [event["event_id"] for event in events],
        )
        self.assertEqual(
            first_registration["registration_id"],
            events[0]["affected_players"][0]["registration_id"],
        )
        self.assertEqual(
            [second_registration["registration_id"]], stored_registration_ids
        )

    def test_qq_filtered_events_do_not_expose_other_recipients(self):
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        second_registration = self.registration("b" * 24, "另一位玩家")
        snapshot["machines"]["A"]["playing"].append(second_registration)
        snapshot["machines"]["A"]["registration_count"] = 2
        second_profile = self.player_profile()
        second_profile.update(
            {
                "profile_id": "00000000-0000-0000-0000-000000000902",
                "nickname": "另一位玩家",
                "qq_number": "87654321",
            }
        )
        snapshot["private_player_profiles"] = [self.player_profile(), second_profile]
        snapshot["private_player_contacts"] = [
            {
                "registration_id": "a" * 24,
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            },
            {
                "registration_id": second_registration["registration_id"],
                "profile_id": second_profile["profile_id"],
                "qq_number": "87654321",
            },
        ]
        event = self.event(
            "00000000-0000-0000-0000-000000000194",
            "REGISTRATION_UPDATED",
            1_000_100,
        )
        event["registration_ids"] = ["a" * 24, "b" * 24]
        snapshot["recent_events"] = [event]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        filtered_event = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"][0]
        all_event = self.client.get(
            "/api/queue-bot/events?after=0", headers=self.bot_headers
        ).get_json()["events"][0]

        self.assertEqual(
            ["12345678"],
            [player["qq_number"] for player in filtered_event["affected_players"]],
        )
        self.assertEqual(
            {"12345678", "87654321"},
            {player["qq_number"] for player in all_event["affected_players"]},
        )

    def test_cross_machine_event_accepts_full_capacity_and_routes_recipients(self):
        snapshot = self.remote_ready_snapshot(revision=25)
        for machine_id in "CDEFGHIJ":
            snapshot["machines"][machine_id] = self.machine(
                name=f"区域 {machine_id} · 机台 {machine_id}"
            )
        registration_ids = [f"{index:024x}" for index in range(1, 201)]
        profiles = []
        contacts = []
        for index, registration_id in enumerate(registration_ids, start=1):
            profile = self.player_profile()
            profile_id = f"00000000-0000-0000-0000-{index:012d}"
            qq_number = str(10_000_000 + index)
            profile.update(
                {
                    "profile_id": profile_id,
                    "nickname": f"玩家{index}",
                    "qq_number": qq_number,
                    "notify_machine_status": True,
                }
            )
            profiles.append(profile)
            contacts.append(
                {
                    "registration_id": registration_id,
                    "profile_id": profile_id,
                    "qq_number": qq_number,
                }
            )
        event = self.event(
            "00000000-0000-0000-0000-000000000199",
            "REGISTRATION_CLOSED",
            1_000_200,
        )
        event.update(
            {
                "machine_id": None,
                "title": "关闭登记排队",
                "detail": "登记排队已关闭，并清除了所有机台的 200 份登记。",
                "registration_ids": registration_ids,
            }
        )
        snapshot["private_player_profiles"] = profiles
        snapshot["private_player_contacts"] = contacts
        snapshot["recent_events"] = [event]

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(204, response.status_code)
        public_event = self.client.get("/api/queue-logs").get_json()["logs"][0]
        self.assertEqual(200, len(public_event["registration_ids"]))
        filtered_events = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "10000001", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]
        self.assertEqual(1, len(filtered_events))
        self.assertEqual(
            ["10000001"],
            [
                player["qq_number"]
                for player in filtered_events[0]["affected_players"]
            ],
        )

    def test_event_rejects_more_than_cross_machine_capacity(self):
        snapshot = self.remote_ready_snapshot(revision=26)
        event = self.event(
            "00000000-0000-0000-0000-000000000200",
            "REGISTRATION_CLOSED",
            1_000_200,
        )
        event["machine_id"] = None
        event["registration_ids"] = [f"{index:024x}" for index in range(1, 202)]
        snapshot["recent_events"] = [event]

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(400, response.status_code)
        body = response.get_json()
        self.assertEqual("invalid_recent_event_registration_ids", body["code"])
        self.assertEqual("recent_events[0].registration_ids", body["field"])
        self.assertEqual(1, body["details"]["event_number"])
        self.assertEqual(event["event_id"], body["details"]["event_id"])
        self.assertIn("不能超过 200 项", body["error"])

    def test_event_recipient_is_fixed_when_the_event_is_stored(self):
        event_id = "00000000-0000-0000-0000-000000000198"
        first = self.snapshot(revision=4)
        first["schema_version"] = 3
        registration = first["machines"]["A"]["playing"][0]
        first["private_player_profiles"] = [self.player_profile()]
        first["private_player_contacts"] = [{
            "registration_id": registration["registration_id"],
            "profile_id": self.profile_id,
            "qq_number": "12345678",
        }]
        first["recent_events"] = [self.event(event_id, "REGISTRATION_UPDATED", 1_000_100)]
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=first, headers=self.headers).status_code,
        )

        second = self.snapshot(revision=5)
        second["schema_version"] = 3
        changed_profile = self.player_profile()
        changed_profile["qq_number"] = "87654321"
        changed_profile["updated_at"] = 1_100_000
        second["private_player_profiles"] = [changed_profile]
        second["private_player_contacts"] = [{
            "registration_id": registration["registration_id"],
            "profile_id": self.profile_id,
            "qq_number": "87654321",
        }]
        second["recent_events"] = [self.event(event_id, "REGISTRATION_UPDATED", 1_000_100)]
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=second, headers=self.headers).status_code,
        )

        old_owner_events = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]
        new_owner_events = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "87654321", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]

        self.assertEqual([event_id], [item["event_id"] for item in old_owner_events])
        self.assertEqual([], new_owner_events)

    def test_replayed_event_cannot_append_a_different_recipient(self):
        event_id = "00000000-0000-0000-0000-000000000197"
        first = self.snapshot(revision=4)
        first["schema_version"] = 3
        second_registration = self.registration("b" * 24, "另一位玩家")
        first["machines"]["A"]["playing"].append(second_registration)
        first["machines"]["A"]["registration_count"] = 2
        second_profile = self.player_profile()
        second_profile.update(
            {
                "profile_id": "00000000-0000-0000-0000-000000000902",
                "nickname": "另一位玩家",
                "qq_number": "87654321",
            }
        )
        first["private_player_profiles"] = [self.player_profile(), second_profile]
        first["private_player_contacts"] = [
            {
                "registration_id": "a" * 24,
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            },
            {
                "registration_id": "b" * 24,
                "profile_id": second_profile["profile_id"],
                "qq_number": "87654321",
            },
        ]
        first_event = self.event(event_id, "REGISTRATION_UPDATED", 1_000_100)
        first_event["registration_ids"] = ["a" * 24]
        first["recent_events"] = [first_event]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=first, headers=self.headers
            ).status_code,
        )

        replay = copy.deepcopy(first)
        replay["revision"] = 5
        replay["recent_events"][0]["registration_ids"] = ["b" * 24]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=replay, headers=self.headers
            ).status_code,
        )
        second_owner_events = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "87654321", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]
        connection = sqlite3.connect(self.database_path)
        try:
            recipient_ids = [
                row[0]
                for row in connection.execute(
                    """
                    SELECT registration_id FROM queue_event_recipient
                    WHERE queue_id = ? AND event_id = ?
                    """,
                    (first["queue_id"], event_id),
                )
            ]
        finally:
            connection.close()

        self.assertEqual(["a" * 24], recipient_ids)
        self.assertEqual([], second_owner_events)

    def test_expired_event_recipients_are_removed_but_public_event_remains(self):
        self.app.config["EVENT_RECIPIENT_RETENTION_SECONDS"] = 1
        event_id = "00000000-0000-0000-0000-000000000196"
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 3
        registration = snapshot["machines"]["A"]["playing"][0]
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = [
            {
                "registration_id": registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        snapshot["recent_events"] = [
            self.event(event_id, "PLAYING_CHANGED", 1_000_100)
        ]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_event_recipient SET stored_at = ? WHERE event_id = ?",
                (int(time.time()) - 2, event_id),
            )
            connection.commit()
        finally:
            connection.close()

        filtered_events = self.client.post(
            "/api/queue-bot/events",
            json={"qq": "12345678", "after": 0},
            headers=self.bot_headers,
        ).get_json()["events"]
        all_bot_events = self.client.get(
            "/api/queue-bot/events?after=0", headers=self.bot_headers
        ).get_json()["events"]
        public_logs = self.client.get("/api/queue-logs").get_json()["logs"]
        connection = sqlite3.connect(self.database_path)
        try:
            recipient_count = connection.execute(
                "SELECT COUNT(*) FROM queue_event_recipient WHERE event_id = ?",
                (event_id,),
            ).fetchone()[0]
            event_count = connection.execute(
                "SELECT COUNT(*) FROM queue_event WHERE event_id = ?",
                (event_id,),
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertEqual([], filtered_events)
        self.assertEqual([event_id], [item["event_id"] for item in all_bot_events])
        self.assertEqual([], all_bot_events[0]["affected_players"])
        self.assertEqual([event_id], [item["event_id"] for item in public_logs])
        self.assertEqual(0, recipient_count)
        self.assertEqual(1, event_count)

    def test_rejects_duplicate_profile_nickname_or_qq(self):
        duplicate_qq = self.snapshot(revision=4)
        duplicate_qq["schema_version"] = 3
        second_profile = self.player_profile()
        second_profile["profile_id"] = "00000000-0000-0000-0000-000000000902"
        second_profile["nickname"] = "另一位玩家"
        duplicate_qq["private_player_profiles"] = [self.player_profile(), second_profile]
        duplicate_qq["private_player_contacts"] = []

        duplicate_nickname = self.snapshot(revision=5)
        duplicate_nickname["schema_version"] = 3
        second_profile = self.player_profile()
        second_profile["profile_id"] = "00000000-0000-0000-0000-000000000903"
        second_profile["nickname"] = "公开昵称"
        second_profile["qq_number"] = "87654321"
        duplicate_nickname["private_player_profiles"] = [
            self.player_profile(),
            second_profile,
        ]
        duplicate_nickname["private_player_contacts"] = []

        self.assertEqual(
            400,
            self.client.post(
                "/api/queue-status", json=duplicate_qq, headers=self.headers
            ).status_code,
        )
        self.assertEqual(
            400,
            self.client.post(
                "/api/queue-status", json=duplicate_nickname, headers=self.headers
            ).status_code,
        )

    def test_new_queue_clears_previous_queue_qq_bindings(self):
        first = self.snapshot(
            queue_id="00000000-0000-0000-0000-000000000001", revision=4
        )
        first["schema_version"] = 3
        registration = first["machines"]["A"]["playing"][0]
        first["private_player_profiles"] = [self.player_profile()]
        first["private_player_contacts"] = [
            {
                "registration_id": registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        second = self.snapshot(
            queue_id="00000000-0000-0000-0000-000000000002", revision=1
        )
        second["schema_version"] = 3
        second["private_player_profiles"] = []
        second["private_player_contacts"] = []

        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=first, headers=self.headers).status_code,
        )
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=second, headers=self.headers).status_code,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            contact_count = connection.execute(
                "SELECT COUNT(*) FROM queue_private_contact"
            ).fetchone()[0]
            profile_count = connection.execute(
                "SELECT COUNT(*) FROM player_profile"
            ).fetchone()[0]
        finally:
            connection.close()

        self.assertEqual(0, contact_count)
        self.assertEqual(1, profile_count)
        self.assertEqual(
            401, self.client.get("/api/queue-terminal/profiles").status_code
        )
        terminal_profiles = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        ).get_json()["profiles"]
        self.assertEqual(1, len(terminal_profiles))
        self.assertEqual(self.profile_id, terminal_profiles[0]["profile_id"])

    def test_rejects_invalid_or_temporary_registration_qq_bindings(self):
        invalid_qq = self.snapshot(revision=4)
        invalid_qq["schema_version"] = 3
        registration = invalid_qq["machines"]["A"]["playing"][0]
        invalid_qq["private_player_profiles"] = [self.player_profile()]
        invalid_qq["private_player_contacts"] = [
            {
                "registration_id": registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "not-a-qq",
            }
        ]
        temporary = self.snapshot(revision=5)
        temporary["schema_version"] = 3
        temporary_registration = temporary["machines"]["A"]["playing"][0]
        temporary_registration["registration_type"] = "TEMPORARY"
        temporary["private_player_profiles"] = [self.player_profile()]
        temporary["private_player_contacts"] = [
            {
                "registration_id": temporary_registration["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]

        self.assertEqual(
            400,
            self.client.post(
                "/api/queue-status", json=invalid_qq, headers=self.headers
            ).status_code,
        )
        self.assertEqual(
            400,
            self.client.post(
                "/api/queue-status", json=temporary, headers=self.headers
            ).status_code,
        )

    def test_rejects_multiple_current_registrations_for_one_profile(self):
        snapshot = self.snapshot(revision=4)
        snapshot["schema_version"] = 5
        second_registration = self.registration("b" * 24, "公开昵称")
        snapshot["machines"]["A"]["playing"].append(second_registration)
        snapshot["machines"]["A"]["registration_count"] = 2
        snapshot["private_player_profiles"] = [self.player_profile()]
        snapshot["private_player_contacts"] = [
            {
                "registration_id": "a" * 24,
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            },
            {
                "registration_id": "b" * 24,
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            },
        ]

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(400, response.status_code)
        self.assertEqual(
            "同一玩家资料不能关联多份当前登记。",
            response.get_json()["error"],
        )

    def test_rejects_older_revision_of_same_queue(self):
        current = self.snapshot(revision=8)
        older = self.snapshot(revision=7)

        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=current, headers=self.headers).status_code,
        )
        response = self.client.post(
            "/api/queue-status", json=older, headers=self.headers
        )

        self.assertEqual(409, response.status_code)

    def test_rejects_a_retired_queue_after_new_queue_is_accepted(self):
        first = self.snapshot(queue_id="00000000-0000-0000-0000-000000000001")
        second = self.snapshot(queue_id="00000000-0000-0000-0000-000000000002")
        delayed_first = self.snapshot(
            queue_id="00000000-0000-0000-0000-000000000001", revision=99
        )

        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=first, headers=self.headers).status_code,
        )
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=second, headers=self.headers).status_code,
        )
        response = self.client.post(
            "/api/queue-status", json=delayed_first, headers=self.headers
        )

        self.assertEqual(409, response.status_code)
        self.assertEqual(
            second["queue_id"], self.client.get("/api/queue-status").get_json()["queue_id"]
        )

    def test_marks_terminal_offline_using_server_receive_time(self):
        self.client.post("/api/queue-status", json=self.snapshot(), headers=self.headers)
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (int(time.time()) - 91,),
            )
            connection.commit()
        finally:
            connection.close()

        data = self.client.get("/api/queue-status").get_json()

        self.assertFalse(data["terminal"]["online"])
        self.assertGreaterEqual(data["terminal"]["last_seen_seconds"], 91)

    def test_same_revision_heartbeat_refreshes_terminal_presence(self):
        snapshot = self.snapshot(revision=8)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (int(time.time()) - 91,),
            )
            connection.commit()
        finally:
            connection.close()
        self.assertFalse(
            self.client.get("/api/queue-status").get_json()["terminal"]["online"]
        )

        heartbeat = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        current = self.client.get("/api/queue-status").get_json()

        self.assertEqual(204, heartbeat.status_code)
        self.assertEqual(8, current["revision"])
        self.assertTrue(current["terminal"]["online"])
        self.assertLessEqual(current["terminal"]["last_seen_seconds"], 1)

    def test_rejects_duplicate_registration_ids_across_machines(self):
        snapshot = self.snapshot()
        duplicate = copy.deepcopy(snapshot["machines"]["A"]["playing"][0])
        snapshot["machines"]["B"]["playing"] = [duplicate]
        snapshot["machines"]["B"]["registration_count"] = 1

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(400, response.status_code)

    def test_secondary_terminal_must_choose_test_or_takeover_after_primary_goes_offline(self):
        self.app.config["ALLOWED_DEVICE_ID"] = ""
        self.app.config["PRIMARY_DEVICE_ID"] = "terminal-1"
        primary = self.snapshot(queue_id="00000000-0000-0000-0000-000000000001")
        secondary = self.snapshot(queue_id="00000000-0000-0000-0000-000000000002")

        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=primary, headers=self.headers).status_code,
        )
        secondary_headers = {**self.headers, "X-Device-ID": "terminal-2"}
        rejected = self.client.post(
            "/api/queue-status", json=secondary, headers=secondary_headers
        )

        self.assertEqual(409, rejected.status_code)

        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (int(time.time()) - 91,),
            )
            connection.commit()
        finally:
            connection.close()

        choice_required = self.client.post(
            "/api/queue-status", json=secondary, headers=secondary_headers
        )
        self.assertEqual(409, choice_required.status_code)
        self.assertEqual("SYNC_MODE_REQUIRED", choice_required.get_json()["code"])
        self.assertEqual(1, choice_required.get_json()["current_registration_count"])
        self.assertEqual(1, choice_required.get_json()["local_registration_count"])

        test_started = self.client.post(
            "/api/queue-status",
            json=secondary,
            headers={**secondary_headers, "X-Queue-Sync-Mode": "test"},
        )
        self.assertEqual(204, test_started.status_code)
        self.assertTrue(self.client.get("/api/queue-status").get_json()["test_data"])

        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=primary, headers=self.headers
            ).status_code,
        )

        self.assertEqual("terminal-2", self.client.get("/api/queue-status").get_json()["terminal"]["id"])
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute("UPDATE test_session SET expires_at = 0")
            connection.commit()
            retired_queue_ids = {
                row[0] for row in connection.execute("SELECT queue_id FROM retired_queue")
            }
        finally:
            connection.close()
        current = self.client.get("/api/queue-status").get_json()

        self.assertEqual("terminal-1", current["terminal"]["id"])
        self.assertEqual(primary["queue_id"], current["queue_id"])
        self.assertFalse(current["test_data"])
        self.assertNotIn(primary["queue_id"], retired_queue_ids)
        self.assertNotIn(secondary["queue_id"], retired_queue_ids)

    def test_explicit_takeover_publishes_official_data_after_current_terminal_is_offline(self):
        self.app.config["ALLOWED_DEVICE_ID"] = ""
        self.app.config["PRIMARY_DEVICE_ID"] = "terminal-1"
        primary = self.snapshot(queue_id="00000000-0000-0000-0000-000000000011")
        secondary = self.snapshot(queue_id="00000000-0000-0000-0000-000000000012")
        self.client.post("/api/queue-status", json=primary, headers=self.headers)
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (int(time.time()) - 91,),
            )
            connection.commit()
        finally:
            connection.close()

        response = self.client.post(
            "/api/queue-status",
            json=secondary,
            headers={
                **self.headers,
                "X-Device-ID": "terminal-2",
                "X-Queue-Sync-Mode": "takeover",
            },
        )
        current = self.client.get("/api/queue-status").get_json()

        self.assertEqual(204, response.status_code)
        self.assertEqual("terminal-2", current["terminal"]["id"])
        self.assertFalse(current["test_data"])

    def test_recent_join_guard_does_not_cross_official_and_test_scopes(self):
        snapshot = self.remote_ready_snapshot(revision=10)
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        first_request_id = "00000000-0000-0000-0000-000000000788"
        self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": first_request_id,
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        self.client.get("/api/queue-terminal/commands", headers=self.headers)
        self.assertEqual(
            "APPLIED",
            self.client.post(
                f"/api/queue-terminal/commands/{first_request_id}/result",
                json={
                    "status": "APPLIED",
                    "detail": "线上登记已保存。",
                    "result_registration_id": "f" * 24,
                },
                headers=self.headers,
            ).get_json()["status"],
        )

        test_snapshot = copy.deepcopy(snapshot)
        test_snapshot["revision"] = 11
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status",
                json=test_snapshot,
                headers={**self.headers, "X-Queue-Sync-Mode": "test"},
            ).status_code,
        )
        test_request_id = "00000000-0000-0000-0000-000000000789"
        test_join = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": test_request_id,
                "qq": "12345678",
                "machine_id": "A",
            },
        )

        self.assertEqual(202, test_join.status_code, test_join.get_json())
        self.assertNotIn("_queue_storage_id", test_join.get_json()["payload"])

    def test_schema_v2_preserves_valid_machine_names(self):
        snapshot = self.snapshot()
        snapshot["schema_version"] = 2
        snapshot["machines"]["A"]["name"] = "入口侧 · 机台 A"
        snapshot["machines"]["B"]["name"] = "墙侧 · 机台 B"

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        current = self.client.get("/api/queue-status").get_json()

        self.assertEqual(204, response.status_code)
        self.assertEqual("入口侧·机台 A", current["machines"]["A"]["name"])
        self.assertEqual("墙侧·机台 B", current["machines"]["B"]["name"])

    def test_schema_v1_keeps_default_machine_names(self):
        snapshot = self.snapshot()
        snapshot["machines"]["A"]["name"] = "入口侧 · 机台 A"

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        current = self.client.get("/api/queue-status").get_json()

        self.assertEqual(204, response.status_code)
        self.assertEqual("左侧·机台 A", current["machines"]["A"]["name"])

    def test_legacy_terminal_without_app_version_still_syncs_as_unknown(self):
        snapshot = self.snapshot(revision=5)
        snapshot["terminal"].pop("app_version")

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )
        versions = self.client.get("/api/queue-versions").get_json()["components"]

        self.assertEqual(204, response.status_code)
        self.assertIsNone(versions["terminal"]["current_version"])
        self.assertEqual("UNKNOWN", versions["terminal"]["status"])

    def test_schema_v2_rejects_mismatched_or_overlong_machine_names(self):
        mismatched = self.snapshot(revision=5)
        mismatched["schema_version"] = 2
        mismatched["machines"]["A"]["name"] = "入口侧 · 机台 B"
        overlong = self.snapshot(revision=6)
        overlong["schema_version"] = 2
        overlong["machines"]["A"]["name"] = "一二三四五六七八九 · 机台 A"

        mismatched_response = self.client.post(
            "/api/queue-status", json=mismatched, headers=self.headers
        )
        overlong_response = self.client.post(
            "/api/queue-status", json=overlong, headers=self.headers
        )

        self.assertEqual(400, mismatched_response.status_code)
        self.assertEqual(400, overlong_response.status_code)

    def test_schema_v6_preserves_configuration_and_rejects_single_player_violations(self):
        valid = self.remote_ready_snapshot(revision=40)
        self.upgrade_snapshot_to_schema_v6(
            valid,
            capacities={"A": 1, "B": 2},
            configuration_revision=7,
        )
        valid["machines"]["A"]["configuration"].update(
            game_type="OTHER",
            custom_game_type="其他音游",
            game_version="1.2",
            game_version_visible=True,
            solo_round_minutes=20,
            shared_round_minutes=30,
        )

        accepted = self.client.post(
            "/api/queue-status", json=valid, headers=self.headers
        )
        current = self.client.get("/api/queue-status").get_json()

        self.assertEqual(204, accepted.status_code)
        self.assertEqual(7, current["machine_configuration_revision"])
        self.assertEqual(1, current["machines"]["A"]["configuration"]["capacity"])
        self.assertEqual(
            "其他音游",
            current["machines"]["A"]["configuration"]["custom_game_type"],
        )
        self.assertEqual(
            20, current["machines"]["A"]["configuration"]["solo_round_minutes"]
        )

        open_preference = copy.deepcopy(valid)
        open_preference["revision"] = 41
        open_registration = self.registration("c" * 24, "开放玩家")
        open_registration["preference"] = "OPEN_TO_JOIN"
        open_preference["machines"]["A"]["waiting_positions"] = [
            {
                "index": 1,
                "position_id": "d" * 24,
                "fixed_pair": False,
                "estimated_wait_minutes": 0,
                "registrations": [open_registration],
            }
        ]
        open_preference["machines"]["A"]["registration_count"] = 1
        open_preference["machines"]["A"]["waiting_position_count"] = 1

        double_playing = copy.deepcopy(valid)
        double_playing["revision"] = 42
        double_playing["machines"]["A"]["playing"] = [
            self.registration("e" * 24, "玩家一"),
            self.registration("f" * 24, "玩家二"),
        ]
        double_playing["machines"]["A"]["playing_started_at"] = 900_000
        double_playing["machines"]["A"]["registration_count"] = 2

        for label, snapshot in (
            ("开放偏好", open_preference),
            ("双人游玩位置", double_playing),
        ):
            with self.subTest(label=label):
                response = self.client.post(
                    "/api/queue-status", json=snapshot, headers=self.headers
                )
                self.assertEqual(400, response.status_code)
                self.assertIn("游玩容量为 1", response.get_json()["error"])

    def test_schema_v6_accepts_wait_estimates_from_maximum_planned_round_time(self):
        snapshot = self.remote_ready_snapshot(revision=43, with_registration=True)
        self.upgrade_snapshot_to_schema_v6(snapshot, capacities={"A": 1})
        snapshot["machines"]["A"]["configuration"]["solo_round_minutes"] = 120
        snapshot["machines"]["A"]["new_registration_estimated_wait_minutes"] = 2400
        snapshot["machines"]["A"]["waiting_positions"][0][
            "estimated_wait_minutes"
        ] = 2400

        accepted = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        too_large = copy.deepcopy(snapshot)
        too_large["revision"] += 1
        too_large["machines"]["A"]["new_registration_estimated_wait_minutes"] = 2401
        rejected = self.client.post(
            "/api/queue-status", json=too_large, headers=self.headers
        )

        self.assertEqual(204, accepted.status_code)
        self.assertEqual(400, rejected.status_code)

    def test_preserves_maintenance_and_optional_other_stop_detail(self):
        maintenance = self.snapshot(revision=7)
        maintenance["machines"]["A"].update(
            operational=False,
            stop_reason="MAINTENANCE",
            stopped_at=1_000_000,
        )
        maintenance_response = self.client.post(
            "/api/queue-status", json=maintenance, headers=self.headers
        )
        maintenance_current = self.client.get("/api/queue-status").get_json()

        other = self.snapshot(revision=8)
        other["machines"]["A"].update(
            operational=False,
            stop_reason="OTHER",
            stop_reason_detail="  按钮失灵  ",
            stopped_at=1_000_100,
        )
        other_response = self.client.post(
            "/api/queue-status", json=other, headers=self.headers
        )
        other_current = self.client.get("/api/queue-status").get_json()

        invalid = self.snapshot(revision=9)
        invalid["machines"]["A"].update(
            operational=False,
            stop_reason="NETWORK_DISCONNECTED",
            stop_reason_detail="不应附加说明",
            stopped_at=1_000_200,
        )
        invalid_response = self.client.post(
            "/api/queue-status", json=invalid, headers=self.headers
        )

        self.assertEqual(204, maintenance_response.status_code)
        self.assertEqual("MAINTENANCE", maintenance_current["machines"]["A"]["stop_reason"])
        self.assertIsNone(maintenance_current["machines"]["A"]["stop_reason_detail"])
        self.assertEqual(204, other_response.status_code)
        self.assertEqual("按钮失灵", other_current["machines"]["A"]["stop_reason_detail"])
        self.assertEqual(400, invalid_response.status_code)

    def test_website_profile_lookup_and_join_are_terminal_confirmed_and_idempotent(self):
        snapshot = self.remote_ready_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        profile = self.client.post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        )
        request_id = "00000000-0000-0000-0000-000000000401"
        request_body = {
            "request_id": request_id,
            "qq": "12345678",
            "machine_id": "A",
        }
        created = self.client.post("/api/queue-online/join", json=request_body)
        repeated = self.client.post("/api/queue-online/join", json=request_body)
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]

        self.assertEqual(200, profile.status_code)
        self.assertEqual("公开昵称", profile.get_json()["profile"]["nickname"])
        self.assertTrue(profile.get_json()["capabilities"]["online_registration"])
        self.assertEqual(202, created.status_code)
        self.assertEqual(200, repeated.status_code)
        self.assertEqual(request_id, repeated.get_json()["command_id"])
        self.assertEqual(1, len(commands))
        self.assertEqual("QUEUE_OPERATION", commands[0]["type"])
        self.assertEqual("JOIN_QUEUE", commands[0]["payload"]["operation"])
        self.assertEqual("WEBSITE_REMOTE", commands[0]["payload"]["operation_source"])

    def test_single_player_remote_join_forces_solo_and_carries_configuration_revision(self):
        snapshot = self.remote_ready_snapshot(
            revision=43,
            default_preference="ASK_EVERY_TIME",
        )
        self.upgrade_snapshot_to_schema_v6(
            snapshot,
            capacities={"A": 1, "B": 2},
            configuration_revision=11,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        joined = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000454",
                "actor_qq": "12345678",
                "operation": "JOIN_QUEUE",
                "machine_id": "A",
                "expected_queue_id": snapshot["queue_id"],
                "expected_machine_configuration_revision": 11,
            },
            headers=self.bot_headers,
        )
        command = joined.get_json()

        self.assertEqual(202, joined.status_code)
        self.assertEqual("SOLO", command["payload"]["preference"])
        self.assertEqual(11, command["payload"]["machine_configuration_revision"])

    def test_remote_join_confirmation_rejects_changed_queue_or_machine_configuration(self):
        snapshot = self.remote_ready_snapshot(revision=44)
        self.upgrade_snapshot_to_schema_v6(
            snapshot,
            configuration_revision=9,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        matching = {
            "request_id": "00000000-0000-0000-0000-000000000461",
            "qq": "12345678",
            "machine_id": "A",
            "expected_queue_id": snapshot["queue_id"],
            "expected_machine_configuration_revision": 9,
        }
        changed_queue = {
            **matching,
            "request_id": "00000000-0000-0000-0000-000000000462",
            "expected_queue_id": "00000000-0000-0000-0000-000000000099",
        }
        changed_configuration = {
            **matching,
            "request_id": "00000000-0000-0000-0000-000000000463",
            "expected_machine_configuration_revision": 8,
        }
        incomplete = {
            key: value
            for key, value in matching.items()
            if key != "expected_machine_configuration_revision"
        }
        incomplete["request_id"] = "00000000-0000-0000-0000-000000000464"

        queue_response = self.client.post(
            "/api/queue-online/join", json=changed_queue
        )
        configuration_response = self.client.post(
            "/api/queue-online/join", json=changed_configuration
        )
        incomplete_response = self.client.post(
            "/api/queue-online/join", json=incomplete
        )
        accepted = self.client.post("/api/queue-online/join", json=matching)
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]

        self.assertEqual(409, queue_response.status_code)
        self.assertEqual("QUEUE_CONTEXT_CHANGED", queue_response.get_json()["code"])
        self.assertEqual(409, configuration_response.status_code)
        self.assertEqual(
            "QUEUE_CONTEXT_CHANGED", configuration_response.get_json()["code"]
        )
        self.assertEqual(400, incomplete_response.status_code)
        self.assertIn("确认字段不完整", incomplete_response.get_json()["error"])
        self.assertEqual(202, accepted.status_code)
        self.assertEqual(1, len(commands))
        self.assertEqual(9, commands[0]["payload"]["machine_configuration_revision"])

    def test_confirmed_transfer_rejects_reassigned_machine_identifier(self):
        snapshot = self.remote_ready_snapshot(revision=45, with_registration=True)
        self.upgrade_snapshot_to_schema_v6(
            snapshot,
            configuration_revision=12,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        registration = snapshot["machines"]["A"]["waiting_positions"][0][
            "registrations"
        ][0]
        confirmation = {
            "request_id": "00000000-0000-0000-0000-000000000465",
            "actor_qq": "12345678",
            "operation": "TRANSFER_MACHINE",
            "target_machine_id": "B",
            "expected_queue_id": snapshot["queue_id"],
            "expected_registration_id": registration["registration_id"],
            "expected_machine_id": "A",
            "expected_position": "WAITING",
            "expected_fixed_pair_id": None,
            "expected_absence_status": "NONE",
            "expected_temporary_away_skipped_turns": 0,
            "expected_pending_check_in": False,
            "expected_machine_configuration_revision": 11,
        }

        stale = self.client.post(
            "/api/queue-bot/queue-commands",
            json=confirmation,
            headers=self.bot_headers,
        )
        legacy_confirmation = {
            key: value
            for key, value in confirmation.items()
            if key != "expected_machine_configuration_revision"
        }
        legacy_confirmation["request_id"] = (
            "00000000-0000-0000-0000-000000000466"
        )
        legacy = self.client.post(
            "/api/queue-bot/queue-commands",
            json=legacy_confirmation,
            headers=self.bot_headers,
        )

        self.assertEqual(409, stale.status_code)
        self.assertEqual("QUEUE_CONTEXT_CHANGED", stale.get_json()["code"])
        self.assertIn("机台配置已更新", stale.get_json()["error"])
        self.assertEqual(202, legacy.status_code)
        self.assertEqual(
            12,
            legacy.get_json()["payload"]["machine_configuration_revision"],
        )

    def test_single_player_machine_rejects_preference_change_and_fixed_pair_transfer(self):
        single = self.remote_ready_snapshot(revision=44, with_registration=True)
        self.upgrade_snapshot_to_schema_v6(
            single,
            capacities={"A": 1, "B": 2},
            configuration_revision=12,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=single, headers=self.headers
            ).status_code,
        )

        preference = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000455",
                "actor_qq": "12345678",
                "operation": "CHANGE_PLAY_PREFERENCE",
                "preference": "OPEN_TO_JOIN",
            },
            headers=self.bot_headers,
        )
        self.assertEqual(409, preference.status_code)
        self.assertIn("仅能容纳一人游玩", preference.get_json()["error"])

        paired = self.remote_ready_snapshot(revision=45)
        first = self.registration("a" * 24, "公开昵称")
        second = self.registration("c" * 24, "固定搭档")
        for registration in (first, second):
            registration.update(
                preference="OPEN_TO_JOIN",
                fixed_pair=True,
                fixed_pair_id="f" * 24,
            )
        paired["machines"]["A"]["waiting_positions"] = [
            {
                "index": 1,
                "position_id": "b" * 24,
                "fixed_pair": True,
                "estimated_wait_minutes": 0,
                "registrations": [first, second],
            }
        ]
        paired["machines"]["A"]["registration_count"] = 2
        paired["machines"]["A"]["waiting_position_count"] = 1
        paired["private_player_contacts"] = [
            {
                "registration_id": first["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        self.upgrade_snapshot_to_schema_v6(
            paired,
            capacities={"A": 2, "B": 1},
            configuration_revision=13,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=paired, headers=self.headers
            ).status_code,
        )

        transfer = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000456",
                "actor_qq": "12345678",
                "operation": "TRANSFER_MACHINE",
                "target_machine_id": "B",
            },
            headers=self.bot_headers,
        )
        self.assertEqual(409, transfer.status_code)
        # The same sentence as on the terminal and the website.
        self.assertEqual(
            "右侧·机台 B 仅能容纳一人游玩，请先解除固定组合再转入。",
            transfer.get_json()["error"],
        )

    def test_four_machine_profile_lookup_and_website_join_target_machine_c(self):
        snapshot = self.remote_ready_snapshot(revision=31)
        snapshot["machines"]["C"] = self.machine(name="靠窗 · 机台 C")
        snapshot["machines"]["D"] = self.machine(name="入口 · 机台 D")
        first_group_id = "1" * 32
        second_group_id = "2" * 32
        self.upgrade_snapshot_to_schema_v7(
            snapshot,
            groups=[
                {"id": first_group_id, "name": "左侧区域"},
                {"id": second_group_id, "name": "右侧区域"},
            ],
            group_assignments={
                "A": first_group_id,
                "B": first_group_id,
                "C": second_group_id,
                "D": second_group_id,
            },
            default_group_id=second_group_id,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        profile = self.client.post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        )
        created = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000451",
                "qq": "12345678",
                "machine_id": "C",
            },
        )
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]

        self.assertEqual(200, profile.status_code)
        self.assertEqual(
            list("ABCD"),
            [machine["id"] for machine in profile.get_json()["machines"]],
        )
        profile_payload = profile.get_json()
        self.assertEqual(
            [
                {"id": first_group_id, "name": "左侧区域"},
                {"id": second_group_id, "name": "右侧区域"},
            ],
            profile_payload["machine_groups"],
        )
        self.assertEqual(second_group_id, profile_payload["default_machine_group_id"])
        self.assertEqual(
            [f"{index:032x}" for index in range(1, 5)],
            [machine["stable_id"] for machine in profile_payload["machines"]],
        )
        self.assertEqual(
            [first_group_id, first_group_id, second_group_id, second_group_id],
            [machine["group_id"] for machine in profile_payload["machines"]],
        )
        self.assertEqual(202, created.status_code)
        self.assertEqual("C", commands[0]["payload"]["machine_id"])

    def test_bot_can_join_c_and_transfer_an_existing_registration_from_c_to_d(self):
        join_snapshot = self.remote_ready_snapshot(revision=32)
        join_snapshot["machines"]["C"] = self.machine(name="靠窗 · 机台 C")
        join_snapshot["machines"]["D"] = self.machine(name="入口 · 机台 D")
        self.client.post(
            "/api/queue-status", json=join_snapshot, headers=self.headers
        )
        joined = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000452",
                "actor_qq": "12345678",
                "operation": "JOIN_QUEUE",
                "machine_id": "C",
            },
            headers=self.bot_headers,
        )
        join_commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]

        self.assertEqual(202, joined.status_code)
        self.assertEqual("C", join_commands[0]["payload"]["machine_id"])
        self.assertEqual(
            "APPLIED",
            self.client.post(
                "/api/queue-terminal/commands/00000000-0000-0000-0000-000000000452/result",
                json={"status": "APPLIED", "detail": "线上登记已保存。"},
                headers=self.headers,
            ).get_json()["status"],
        )

        transfer_snapshot = self.remote_ready_snapshot(
            revision=33,
            with_registration=True,
        )
        registration = transfer_snapshot["machines"]["A"]["waiting_positions"][0][
            "registrations"
        ][0]
        machine_c = transfer_snapshot["machines"]["A"]
        machine_c["name"] = "靠窗 · 机台 C"
        transfer_snapshot["machines"]["A"] = self.machine(name="左侧 · 机台 A")
        transfer_snapshot["machines"]["A"][
            "new_registration_estimated_wait_minutes"
        ] = 0
        transfer_snapshot["machines"]["C"] = machine_c
        transfer_snapshot["machines"]["D"] = self.machine(name="入口 · 机台 D")
        self.client.post(
            "/api/queue-status", json=transfer_snapshot, headers=self.headers
        )
        transferred = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000453",
                "actor_qq": "12345678",
                "operation": "TRANSFER_MACHINE",
                "target_machine_id": "D",
                "expected_queue_id": transfer_snapshot["queue_id"],
                "expected_registration_id": registration["registration_id"],
                "expected_machine_id": "C",
                "expected_position": "WAITING",
                "expected_fixed_pair_id": None,
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
            },
            headers=self.bot_headers,
        )
        transfer_commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        transfer_command = next(
            command
            for command in transfer_commands
            if command["command_id"]
            == "00000000-0000-0000-0000-000000000453"
        )

        self.assertEqual(202, transferred.status_code)
        self.assertEqual("C", transfer_command["payload"]["machine_id"])
        self.assertEqual("D", transfer_command["payload"]["target_machine_id"])

    def test_recently_applied_website_join_cannot_be_duplicated_before_snapshot_sync(self):
        snapshot = self.remote_ready_snapshot(revision=30)
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        first_request_id = "00000000-0000-0000-0000-000000000431"
        self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": first_request_id,
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        self.client.get("/api/queue-terminal/commands", headers=self.headers)
        completed = self.client.post(
            f"/api/queue-terminal/commands/{first_request_id}/result",
            json={
                "status": "APPLIED",
                "detail": "线上登记已保存。",
                "result_registration_id": "d" * 24,
            },
            headers=self.headers,
        )

        repeated = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000432",
                "qq": "12345678",
                "machine_id": "A",
            },
        )

        self.assertEqual("APPLIED", completed.get_json()["status"])
        self.assertEqual(409, repeated.status_code)
        self.assertEqual("PLAYER_OPERATION_SYNCING", repeated.get_json()["code"])

        connection = sqlite3.connect(self.database_path)
        try:
            completed_at = connection.execute(
                "SELECT completed_at FROM terminal_command WHERE command_id = ?",
                (first_request_id,),
            ).fetchone()[0]
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (completed_at + 1,),
            )
            connection.commit()
        finally:
            connection.close()
        rejoined_after_newer_snapshot = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000433",
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        self.assertEqual(202, rejoined_after_newer_snapshot.status_code)

    def test_recently_applied_website_join_blocks_mobile_registration(self):
        snapshot = self.remote_ready_snapshot(revision=31)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        first_request_id = "00000000-0000-0000-0000-000000000434"
        self.assertEqual(
            202,
            self.client.post(
                "/api/queue-online/join",
                json={
                    "request_id": first_request_id,
                    "qq": "12345678",
                    "machine_id": "A",
                },
            ).status_code,
        )
        self.client.get("/api/queue-terminal/commands", headers=self.headers)
        self.assertEqual(
            "APPLIED",
            self.client.post(
                f"/api/queue-terminal/commands/{first_request_id}/result",
                json={
                    "status": "APPLIED",
                    "detail": "线上登记已保存。",
                    "result_registration_id": "a" * 24,
                },
                headers=self.headers,
            ).get_json()["status"],
        )
        session = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000435",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()

        repeated = self.client.post(
            f"/api/queue-mobile/sessions/{session['session_token']}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000436",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )

        self.assertEqual(409, repeated.status_code)
        self.assertEqual("PLAYER_OPERATION_SYNCING", repeated.get_json()["code"])

    def test_recently_applied_mobile_registration_blocks_website_join(self):
        snapshot = self.remote_ready_snapshot(revision=32)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        session = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000437",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        command_id = "00000000-0000-0000-0000-000000000438"
        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{session['session_token']}/submit",
            json={
                "request_id": command_id,
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        command = next(value for value in commands if value["command_id"] == command_id)
        self.assertNotIn("_queue_storage_id", command["payload"])
        self.assertEqual(
            "APPLIED",
            self.client.post(
                f"/api/queue-terminal/commands/{command_id}/result",
                json={
                    "status": "APPLIED",
                    "detail": "已通过移动设备加入排队。",
                    "result_registration_id": "b" * 24,
                },
                headers=self.headers,
            ).get_json()["status"],
        )

        repeated = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000439",
                "qq": "12345678",
                "machine_id": "A",
            },
        )

        self.assertEqual(202, submitted.status_code)
        self.assertEqual(409, repeated.status_code)
        self.assertEqual("PLAYER_OPERATION_SYNCING", repeated.get_json()["code"])

        connection = sqlite3.connect(self.database_path)
        try:
            stored_scope = connection.execute(
                "SELECT json_extract(payload, '$._queue_storage_id') "
                "FROM terminal_command WHERE command_id = ?",
                (command_id,),
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(snapshot["queue_id"], stored_scope)

    def test_recent_mobile_join_guard_does_not_cross_test_scope(self):
        snapshot = self.remote_ready_snapshot(revision=33)
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        session = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000440",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        command_id = "00000000-0000-0000-0000-000000000441"
        self.client.post(
            f"/api/queue-mobile/sessions/{session['session_token']}/submit",
            json={
                "request_id": command_id,
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )
        self.client.get("/api/queue-terminal/commands", headers=self.headers)
        self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={
                "status": "APPLIED",
                "detail": "已通过移动设备加入排队。",
                "result_registration_id": "c" * 24,
            },
            headers=self.headers,
        )

        test_snapshot = copy.deepcopy(snapshot)
        test_snapshot["revision"] = 34
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status",
                json=test_snapshot,
                headers={**self.headers, "X-Queue-Sync-Mode": "test"},
            ).status_code,
        )
        joined = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000442",
                "qq": "12345678",
                "machine_id": "A",
            },
        )

        self.assertEqual(202, joined.status_code, joined.get_json())

    def test_legacy_profile_can_join_online_before_completing_setup(self):
        snapshot = self.remote_ready_snapshot(revision=22)
        snapshot["private_player_profiles"][0]["setup_version"] = 0
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        profile = self.client.post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        )
        joined = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000420",
                "qq": "12345678",
                "machine_id": "A",
            },
        )

        self.assertEqual(200, profile.status_code)
        self.assertEqual(0, profile.get_json()["profile"]["setup_version"])
        self.assertEqual(202, joined.status_code)
        self.assertEqual("PENDING", joined.get_json()["status"])

    def test_online_registration_switch_blocks_new_joins_but_keeps_existing_management(self):
        snapshot = self.remote_ready_snapshot(
            with_registration=True,
            allow_online_registration=False,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        public_status = self.client.get("/api/queue-status").get_json()
        website_profile = self.client.post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        )
        website_join = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000421",
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        bot_join = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000422",
                "actor_qq": "12345678",
                "operation": "JOIN_QUEUE",
                "machine_id": "A",
            },
            headers=self.bot_headers,
        )
        bot_players = self.client.post(
            "/api/queue-bot/players",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        )
        bot_leave = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000423",
                "actor_qq": "12345678",
                "operation": "LEAVE_QUEUE",
                "machine_id": "A",
            },
            headers=self.bot_headers,
        )

        self.assertFalse(public_status["capabilities"]["online_registration"])
        self.assertTrue(public_status["capabilities"]["remote_actions"])
        self.assertEqual(503, website_profile.status_code)
        self.assertEqual("系统规则不允许线上登记。", website_profile.get_json()["error"])
        self.assertEqual(503, website_join.status_code)
        self.assertEqual(503, bot_join.status_code)
        self.assertEqual(200, bot_players.status_code)
        self.assertEqual(202, bot_leave.status_code)
        self.assertTrue(bot_players.get_json()["capabilities"]["remote_actions"])
        self.assertFalse(bot_players.get_json()["capabilities"]["online_registration"])

    def test_remote_action_capabilities_reflect_terminal_and_bot_state(self):
        snapshot = self.remote_ready_snapshot(with_registration=True)
        self.assertEqual(
            204,
            self.client.post("/api/queue-status", json=snapshot, headers=self.headers).status_code,
        )

        enabled = self.client.post(
            "/api/queue-bot/players", json={}, headers=self.bot_headers
        ).get_json()["capabilities"]
        self.assertTrue(enabled["remote_actions"])
        self.assertTrue(enabled["online_registration"])

        bot_disabled = copy.deepcopy(snapshot)
        bot_disabled["revision"] += 1
        bot_disabled["onebot_sync_enabled"] = False
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=bot_disabled, headers=self.headers
            ).status_code,
        )
        disabled_response = self.client.post(
            "/api/queue-bot/players", json={}, headers=self.bot_headers
        )
        self.assertEqual(503, disabled_response.status_code)
        self.assertIn("QQ Bot 联动已关闭。", disabled_response.get_json()["error"])

        online_again = copy.deepcopy(bot_disabled)
        online_again["revision"] += 1
        online_again["onebot_sync_enabled"] = True
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=online_again, headers=self.headers
            ).status_code,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (int(time.time()) - self.app.config["ONLINE_TIMEOUT_SECONDS"] - 1,),
            )
            connection.commit()
        finally:
            connection.close()
        offline_response = self.client.post(
            "/api/queue-bot/players", json={}, headers=self.bot_headers
        )
        self.assertEqual(200, offline_response.status_code)
        self.assertFalse(offline_response.get_json()["capabilities"]["remote_actions"])
        self.assertFalse(offline_response.get_json()["capabilities"]["online_registration"])

    def test_website_profile_lookup_is_blocked_when_remote_registration_is_unavailable(self):
        enabled = self.remote_ready_snapshot(revision=61)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=enabled, headers=self.headers
            ).status_code,
        )

        disabled = copy.deepcopy(enabled)
        disabled["revision"] += 1
        disabled["website_remote_enabled"] = False
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=disabled, headers=self.headers
            ).status_code,
        )
        disabled_lookup = self.client.post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        )
        self.assertEqual(503, disabled_lookup.status_code)
        self.assertIn("关闭与服务端同步", disabled_lookup.get_json()["error"])

        reopened = copy.deepcopy(enabled)
        reopened["revision"] += 2
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=reopened, headers=self.headers
            ).status_code,
        )
        with patch("app.time.time", return_value=int(time.time()) + 1_000):
            offline_lookup = self.client.post(
                "/api/queue-online/profile", json={"qq": "12345678"}
            )
        self.assertEqual(503, offline_lookup.status_code)
        self.assertIn("终端暂时离线", offline_lookup.get_json()["error"])

    def test_closing_grace_and_machine_stop_block_remote_queue_changes(self):
        closing = self.remote_ready_snapshot(revision=25)
        closing["business_hours"] = {
            "enabled": True,
            "outside": True,
            "closing_soon": False,
            "closing_grace": True,
            "closes_at": None,
            "registration_closes_at": 2_200_000,
        }
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=closing, headers=self.headers
            ).status_code,
        )
        public_status = self.client.get("/api/queue-status").get_json()
        website_profile = self.client.post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        )
        website_join = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000424",
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        bot_join = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000425",
                "actor_qq": "12345678",
                "operation": "JOIN_QUEUE",
                "machine_id": "A",
            },
            headers=self.bot_headers,
        )
        mobile_session = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000426",
                "queue_id": closing["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        )

        self.assertFalse(public_status["capabilities"]["online_registration"])
        self.assertEqual(409, website_profile.status_code)
        self.assertIn("闭店收尾", website_profile.get_json()["error"])
        self.assertEqual(409, website_join.status_code)
        self.assertIn("闭店收尾", website_join.get_json()["error"])
        self.assertEqual(409, bot_join.status_code)
        self.assertIn("闭店收尾", bot_join.get_json()["error"])
        self.assertEqual(409, mobile_session.status_code)
        self.assertIn("闭店收尾", mobile_session.get_json()["error"])

        stopped = self.remote_ready_snapshot(revision=26, with_registration=True)
        stopped["machines"]["A"].update(
            operational=False,
            stop_reason="MAINTENANCE",
            stopped_at=2_300_000,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=stopped, headers=self.headers
            ).status_code,
        )
        defer = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000427",
                "actor_qq": "12345678",
                "operation": "DEFER_ONE_ROUND",
                "machine_id": "A",
            },
            headers=self.bot_headers,
        )

        self.assertEqual(409, defer.status_code)
        self.assertEqual(
            "左侧·机台 A 已停止使用，恢复正常使用前只能退出排队或转至其他机台。",
            defer.get_json()["error"],
        )

    def stopped_machine_snapshot(self, revision=26):
        """Remote-ready snapshot whose only registration waits at a stopped machine A."""
        snapshot = self.remote_ready_snapshot(revision=revision, with_registration=True)
        snapshot["machines"]["A"].update(
            operational=False,
            stop_reason="MAINTENANCE",
            stopped_at=2_300_000,
        )
        return snapshot

    def bot_operation(self, request_number, operation, **fields):
        return self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": f"00000000-0000-0000-0000-0000000004{request_number}",
                "actor_qq": "12345678",
                "operation": operation,
                **fields,
            },
            headers=self.bot_headers,
        )

    def test_registration_at_a_stopped_machine_can_still_leave_the_queue(self):
        # Nobody is held at a machine that cannot be played on.
        self.publish(self.stopped_machine_snapshot())

        leave = self.bot_operation(60, "LEAVE_QUEUE")
        commands = self.pending_command_payloads()

        self.assertEqual(202, leave.status_code, leave.get_json())
        self.assertEqual(["LEAVE_QUEUE"], [command["operation"] for command in commands])
        self.assertEqual("A", commands[0]["machine_id"])

    def test_registration_at_a_stopped_machine_can_still_move_to_a_running_machine(self):
        self.publish(self.stopped_machine_snapshot())

        transfer = self.bot_operation(61, "TRANSFER_MACHINE", target_machine_id="B")
        commands = self.pending_command_payloads()

        self.assertEqual(202, transfer.status_code, transfer.get_json())
        self.assertEqual(["TRANSFER_MACHINE"], [command["operation"] for command in commands])
        self.assertEqual("A", commands[0]["machine_id"])
        self.assertEqual("B", commands[0]["target_machine_id"])

    def test_everything_else_waits_while_the_machine_of_a_registration_is_stopped(self):
        self.publish(self.stopped_machine_snapshot())

        refused = {
            operation: self.bot_operation(62 + index, operation, **fields)
            for index, (operation, fields) in enumerate(
                (
                    ("DEFER_ONE_ROUND", {}),
                    ("TEMPORARILY_LEAVE", {}),
                    ("CANCEL_DEFER_ONE_ROUND", {}),
                    ("CANCEL_TEMPORARY_LEAVE", {}),
                    ("CHANGE_PLAY_PREFERENCE", {"preference": "SOLO"}),
                )
            )
        }

        for operation, response in refused.items():
            with self.subTest(operation=operation):
                self.assertEqual(409, response.status_code, response.get_json())
                self.assertEqual(
                    "左侧·机台 A 已停止使用，恢复正常使用前只能退出排队或转至其他机台。",
                    response.get_json()["error"],
                )
        self.assertEqual([], self.pending_command_payloads())

    def test_no_registration_moves_to_a_stopped_machine(self):
        snapshot = self.remote_ready_snapshot(revision=26, with_registration=True)
        snapshot["machines"]["B"].update(
            operational=False,
            stop_reason="MAINTENANCE",
            stopped_at=2_300_000,
        )
        self.publish(snapshot)

        transfer = self.bot_operation(70, "TRANSFER_MACHINE", target_machine_id="B")

        self.assertEqual(409, transfer.status_code, transfer.get_json())
        self.assertIn("已停止使用，暂不能转入", transfer.get_json()["error"])

    def test_online_join_requires_a_current_preference_when_profile_asks_each_time(self):
        snapshot = self.remote_ready_snapshot(default_preference="ASK_EVERY_TIME")
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)

        missing = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000402",
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        selected = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000403",
                "qq": "12345678",
                "machine_id": "A",
                "preference": "SOLO",
            },
        )

        self.assertEqual(400, missing.status_code)
        self.assertEqual("请选择本次游玩偏好。", missing.get_json()["error"])
        self.assertEqual(202, selected.status_code)

    def test_pending_online_registration_only_allows_remote_leave(self):
        snapshot = self.remote_ready_snapshot(with_registration=True, pending_check_in=True)
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)

        deferred = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000404",
                "actor_qq": "12345678",
                "operation": "DEFER_ONE_ROUND",
            },
            headers=self.bot_headers,
        )
        left = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000405",
                "actor_qq": "12345678",
                "operation": "LEAVE_QUEUE",
            },
            headers=self.bot_headers,
        )

        self.assertEqual(409, deferred.status_code)
        self.assertIn("完成现场签到后", deferred.get_json()["error"])
        self.assertEqual(202, left.status_code)

    def management_schema_eight_snapshot(self, *, with_registration=False, pending_check_in=False):
        snapshot = self.remote_ready_snapshot(
            with_registration=with_registration,
            pending_check_in=pending_check_in,
        )
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        venue_id = self.client.get(
            "/api/queue-terminal/installation", headers=self.headers
        ).get_json()["venue"]["id"]
        snapshot["venue"] = {"id": venue_id}
        return snapshot, self.schema_eight_terminal_headers()

    @staticmethod
    def management_business_hours():
        default_hours = {"opening_minutes": 600, "closing_minutes": 1320}
        return {
            "enabled": False,
            "use_weekly_schedule": False,
            "default_hours": default_hours,
            "weekly_hours": {
                day: dict(default_hours)
                for day in (
                    "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY",
                    "FRIDAY", "SATURDAY", "SUNDAY",
                )
            },
        }

    def management_control_snapshot(
        self,
        *,
        bound=True,
        registration_open=True,
        with_registration=False,
    ):
        snapshot, terminal_headers = self.management_schema_eight_snapshot(
            with_registration=with_registration,
            pending_check_in=False,
        )
        snapshot.update(
            {
                "registration_open": registration_open,
                "management_policy_supported": True,
                "management_app_bound": bound,
                "management_policy_revision": 2,
                "management_policy": {
                    "allow_online_registration": True,
                    "allow_defer_one_round": True,
                    "allow_temporary_leave": True,
                    "onebot_sync_enabled": True,
                },
                "management_settings_supported": True,
                "management_settings_revision": 3,
                "show_common_play_preview": True,
                "registration_control_open": registration_open,
                "business_hours_settings": self.management_business_hours(),
            }
        )
        return snapshot, terminal_headers

    def management_terminal_settings_body(self, snapshot, request_id):
        machines = {
            machine_id: {
                "stable_id": machine["stable_id"],
                "group_id": machine["group_id"],
                "remark": machine["remark"],
                "configuration": copy.deepcopy(machine["configuration"]),
            }
            for machine_id, machine in snapshot["machines"].items()
        }
        return {
            "request_id": request_id,
            "expected_queue_id": snapshot["queue_id"],
            "expected_settings_revision": snapshot["management_settings_revision"],
            "expected_policy_revision": snapshot["management_policy_revision"],
            "expected_machine_configuration_revision": snapshot[
                "machine_configuration_revision"
            ],
            "expected_registration_open": snapshot["registration_control_open"],
            "show_common_play_preview": False,
            "business_hours": copy.deepcopy(snapshot["business_hours_settings"]),
            "machine_groups": copy.deepcopy(snapshot["machine_groups"]),
            "default_machine_group_id": snapshot["default_machine_group_id"],
            "machines": machines,
            "reason": "管理端更新终端设置",
        }

    def management_registration_availability_body(
        self, snapshot, request_id, *, registration_open
    ):
        return {
            "request_id": request_id,
            "expected_queue_id": snapshot["queue_id"],
            "expected_queue_revision": snapshot["revision"],
            "expected_machine_configuration_revision": snapshot[
                "machine_configuration_revision"
            ],
            "expected_registration_open": snapshot["registration_control_open"],
            "registration_open": registration_open,
            "expected_registration_ids": sorted(
                registration["registration_id"]
                for machine in snapshot["machines"].values()
                for registration in (
                    machine["playing"]
                    + [
                        item
                        for position in machine["waiting_positions"]
                        for item in position["registrations"]
                    ]
                )
            ),
            "confirm_clear_queue": not registration_open,
            "reason": (
                "管理端开启登记排队"
                if registration_open
                else "管理端关闭登记排队"
            ),
        }

    def management_machine_status_body(self, snapshot, request_id):
        machine = snapshot["machines"]["A"]
        return {
            "request_id": request_id,
            "expected_queue_id": snapshot["queue_id"],
            "expected_machine_configuration_revision": snapshot[
                "machine_configuration_revision"
            ],
            "machine_id": "A",
            "expected_machine_stable_id": machine["stable_id"],
            "expected_operational": True,
            "operational": False,
            "stop_reason": "OTHER",
            "stop_reason_detail": "临时检修",
            "reason": "管理端停止机台",
        }

    def test_management_sensitive_settings_require_takeover_and_logs_use_management_auth(self):
        snapshot, terminal_headers = self.management_control_snapshot(bound=False)
        snapshot["recent_events"] = [
            self.event(
                "00000000-0000-0000-0000-000000000980",
                "REGISTRATION_UPDATED",
                1_000_100,
            )
        ]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=terminal_headers
            ).status_code,
        )

        settings = self.client.patch(
            "/api/queue-management/terminal-settings",
            json=self.management_terminal_settings_body(
                snapshot, "00000000-0000-0000-0000-000000000981"
            ),
            headers=self.management_headers,
        )
        registration = self.client.patch(
            "/api/queue-management/registration-availability",
            json=self.management_registration_availability_body(
                snapshot,
                "00000000-0000-0000-0000-000000000982",
                registration_open=False,
            ),
            headers=self.management_headers,
        )
        machine = self.client.patch(
            "/api/queue-management/machine-status",
            json=self.management_machine_status_body(
                snapshot, "00000000-0000-0000-0000-000000000983"
            ),
            headers=self.management_headers,
        )
        for response in (settings, registration, machine):
            self.assertEqual(409, response.status_code)
            self.assertIn("接管", response.get_json()["error"])

        self.assertEqual(
            401,
            self.client.get("/api/queue-management/logs").status_code,
        )
        self.assertEqual(
            401,
            self.client.get(
                "/api/queue-management/logs", headers=self.bot_headers
            ).status_code,
        )
        logs = self.client.get(
            "/api/queue-management/logs", headers=self.management_headers
        )
        self.assertEqual(200, logs.status_code)
        self.assertEqual("REGISTRATION_UPDATED", logs.get_json()["logs"][0]["type"])

    def test_management_registration_availability_is_confirmed_context_bound_and_idempotent(self):
        snapshot, terminal_headers = self.management_control_snapshot(
            with_registration=True
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=terminal_headers
            ).status_code,
        )
        body = self.management_registration_availability_body(
            snapshot,
            "00000000-0000-0000-0000-000000000984",
            registration_open=False,
        )

        duplicate_ids = copy.deepcopy(body)
        duplicate_ids["expected_registration_ids"].append(
            duplicate_ids["expected_registration_ids"][0]
        )
        self.assertEqual(
            400,
            self.client.patch(
                "/api/queue-management/registration-availability",
                json=duplicate_ids,
                headers=self.management_headers,
            ).status_code,
        )
        missing_confirmation = copy.deepcopy(body)
        missing_confirmation["confirm_clear_queue"] = False
        self.assertEqual(
            400,
            self.client.patch(
                "/api/queue-management/registration-availability",
                json=missing_confirmation,
                headers=self.management_headers,
            ).status_code,
        )
        stale_context = copy.deepcopy(body)
        stale_context["expected_queue_revision"] += 1
        self.assertEqual(
            409,
            self.client.patch(
                "/api/queue-management/registration-availability",
                json=stale_context,
                headers=self.management_headers,
            ).status_code,
        )

        created = self.client.patch(
            "/api/queue-management/registration-availability",
            json=body,
            headers=self.management_headers,
        )
        repeated = self.client.patch(
            "/api/queue-management/registration-availability",
            json=body,
            headers=self.management_headers,
        )
        self.assertEqual(202, created.status_code)
        self.assertEqual(200, repeated.status_code)
        payload = created.get_json()["payload"]
        self.assertEqual("MANAGEMENT_APP", payload["operation_source"])
        self.assertTrue(payload["confirm_clear_queue"])
        self.assertEqual(
            created.get_json()["command_id"], repeated.get_json()["command_id"]
        )

    def test_management_terminal_settings_validate_layout_revision_and_risk(self):
        snapshot, terminal_headers = self.management_control_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=terminal_headers
            ).status_code,
        )
        body = self.management_terminal_settings_body(
            snapshot, "00000000-0000-0000-0000-000000000985"
        )

        malformed = copy.deepcopy(body)
        malformed["machines"]["B"] = malformed["machines"].pop("A")
        self.assertEqual(
            400,
            self.client.patch(
                "/api/queue-management/terminal-settings",
                json=malformed,
                headers=self.management_headers,
            ).status_code,
        )
        stale_revision = copy.deepcopy(body)
        stale_revision["expected_settings_revision"] += 1
        self.assertEqual(
            409,
            self.client.patch(
                "/api/queue-management/terminal-settings",
                json=stale_revision,
                headers=self.management_headers,
            ).status_code,
        )
        risk_sensitive = copy.deepcopy(body)
        risk_sensitive["machines"]["A"]["configuration"]["capacity"] = 1
        self.assertEqual(
            409,
            self.client.patch(
                "/api/queue-management/terminal-settings",
                json=risk_sensitive,
                headers=self.management_headers,
            ).status_code,
        )

        created = self.client.patch(
            "/api/queue-management/terminal-settings",
            json=body,
            headers=self.management_headers,
        )
        repeated = self.client.patch(
            "/api/queue-management/terminal-settings",
            json=body,
            headers=self.management_headers,
        )
        self.assertEqual(202, created.status_code)
        self.assertEqual(200, repeated.status_code)
        self.assertEqual(4, created.get_json()["payload"]["next_settings_revision"])
        self.assertEqual(
            created.get_json()["command_id"], repeated.get_json()["command_id"]
        )

    def test_management_machine_status_validates_identity_detail_and_idempotency(self):
        snapshot, terminal_headers = self.management_control_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=terminal_headers
            ).status_code,
        )
        body = self.management_machine_status_body(
            snapshot, "00000000-0000-0000-0000-000000000986"
        )

        overlong_detail = copy.deepcopy(body)
        overlong_detail["stop_reason_detail"] = "字" * 41
        self.assertEqual(
            400,
            self.client.patch(
                "/api/queue-management/machine-status",
                json=overlong_detail,
                headers=self.management_headers,
            ).status_code,
        )
        changed_identity = copy.deepcopy(body)
        changed_identity["expected_machine_stable_id"] = "f" * 32
        self.assertEqual(
            409,
            self.client.patch(
                "/api/queue-management/machine-status",
                json=changed_identity,
                headers=self.management_headers,
            ).status_code,
        )

        created = self.client.patch(
            "/api/queue-management/machine-status",
            json=body,
            headers=self.management_headers,
        )
        repeated = self.client.patch(
            "/api/queue-management/machine-status",
            json=body,
            headers=self.management_headers,
        )
        self.assertEqual(202, created.status_code)
        self.assertEqual(200, repeated.status_code)
        payload = created.get_json()["payload"]
        self.assertEqual("OTHER", payload["stop_reason"])
        self.assertEqual("临时检修", payload["stop_reason_detail"])
        self.assertEqual(
            created.get_json()["command_id"], repeated.get_json()["command_id"]
        )

    def test_management_overview_requires_its_own_token_and_contains_private_queue_data(self):
        snapshot, terminal_headers = self.management_schema_eight_snapshot(
            with_registration=True,
            pending_check_in=True,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=terminal_headers
            ).status_code,
        )
        missing = self.client.get("/api/queue-management/overview")
        wrong = self.client.get(
            "/api/queue-management/overview",
            headers={"Authorization": "Bearer " + "x" * 32},
        )
        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        )

        self.assertEqual(401, missing.status_code)
        self.assertEqual(401, wrong.status_code)
        self.assertEqual(200, overview.status_code)
        payload = overview.get_json()
        self.assertEqual(snapshot["queue_id"], payload["queue"]["queue_id"])
        self.assertEqual(self.profile_id, payload["profiles"][0]["profile_id"])
        registration = payload["queue"]["machines"][0]["waiting_positions"][0][
            "registrations"
        ][0]
        self.assertEqual("a" * 24, registration["registration_id"])
        self.assertTrue(registration["online_registration_pending_check_in"])
        self.assertTrue(payload["capabilities"]["PROFILE_EDIT_ALL"])

    def test_management_check_in_command_is_idempotent_and_terminal_scoped(self):
        snapshot, terminal_headers = self.management_schema_eight_snapshot(
            with_registration=True,
            pending_check_in=True,
        )
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)
        body = {
            "request_id": "00000000-0000-0000-0000-000000000971",
            "operation": "CHECK_IN",
            "registration_id": "a" * 24,
            "expected_queue_id": snapshot["queue_id"],
            "expected_machine_id": "A",
            "expected_position": "WAITING",
            "expected_pending_check_in": True,
            "expected_machine_configuration_revision": 1,
        }
        created = self.client.post(
            "/api/queue-management/commands",
            json=body,
            headers=self.management_headers,
        )
        repeated = self.client.post(
            "/api/queue-management/commands",
            json=body,
            headers=self.management_headers,
        )
        self.assertEqual(202, created.status_code)
        self.assertEqual(200, repeated.status_code)
        self.assertEqual(
            "MANAGEMENT_APP", created.get_json()["payload"]["operation_source"]
        )
        self.assertEqual(
            created.get_json()["command_id"], repeated.get_json()["command_id"]
        )

    def test_management_queue_command_can_edit_any_profile_registration(self):
        snapshot, terminal_headers = self.management_schema_eight_snapshot(
            with_registration=True,
            pending_check_in=False,
        )
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)
        response = self.client.post(
            "/api/queue-management/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000974",
                "profile_id": self.profile_id,
                "operation": "LEAVE_QUEUE",
                "expected_queue_id": snapshot["queue_id"],
                "expected_registration_id": "a" * 24,
                "expected_machine_id": "A",
                "expected_position": "WAITING",
                "expected_fixed_pair_id": None,
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
                "expected_machine_configuration_revision": 1,
                "expected_machine_stable_id": "00000000000000000000000000000001",
            },
            headers=self.management_headers,
        )
        self.assertEqual(202, response.status_code)
        self.assertEqual(
            "MANAGEMENT_APP", response.get_json()["payload"]["operation_source"]
        )
        self.assertEqual("", response.get_json()["payload"]["actor_qq"])

    def test_management_can_neither_defer_nor_leave_for_the_playing_position(self):
        # The same rule as for players: a registration in the playing position has to be
        # taken back to the front of the waiting order first.
        snapshot, terminal_headers = self.management_schema_eight_snapshot(
            with_registration=True,
            pending_check_in=False,
        )
        machine = snapshot["machines"]["A"]
        registration = machine["waiting_positions"][0]["registrations"][0]
        machine["playing"] = [registration]
        machine["playing_started_at"] = 900_000
        machine["waiting_positions"] = []
        machine["waiting_position_count"] = 0
        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )
        refusals = {
            "DEFER_ONE_ROUND": "处于游玩位置的登记不能暂缓一次，请先在现场终端撤回至等待顺序。",
            "TEMPORARILY_LEAVE": "处于游玩位置的登记不能暂时离开，请先在现场终端撤回至等待顺序。",
        }

        self.assertEqual(204, published.status_code, published.get_json())
        for index, (operation, refusal) in enumerate(refusals.items()):
            with self.subTest(operation=operation):
                by_profile = self.client.post(
                    "/api/queue-management/queue-commands",
                    json={
                        "request_id": f"00000000-0000-0000-0000-00000000098{index}",
                        "profile_id": self.profile_id,
                        "operation": operation,
                        "expected_queue_id": snapshot["queue_id"],
                        "expected_registration_id": registration["registration_id"],
                        "expected_machine_id": "A",
                        "expected_position": "PLAYING",
                        "expected_fixed_pair_id": None,
                        "expected_absence_status": "NONE",
                        "expected_temporary_away_skipped_turns": 0,
                        "expected_pending_check_in": False,
                        "expected_machine_configuration_revision": 1,
                        "expected_machine_stable_id": machine["stable_id"],
                    },
                    headers=self.management_headers,
                )
                by_registration = self.client.post(
                    "/api/queue-management/terminal-actions",
                    json=self.management_terminal_action_body(
                        snapshot,
                        20 + index,
                        action=operation,
                        registration_ids=[registration["registration_id"]],
                    ),
                    headers=self.management_headers,
                )
                self.assertEqual(409, by_profile.status_code, by_profile.get_json())
                self.assertEqual(refusal, by_profile.get_json()["error"])
                self.assertEqual(
                    409, by_registration.status_code, by_registration.get_json()
                )
                self.assertEqual(refusal, by_registration.get_json()["error"])
        self.assertEqual(
            [],
            self.client.get(
                "/api/queue-terminal/commands", headers=terminal_headers
            ).get_json()["commands"],
        )

    def test_management_can_edit_temporary_registration_and_reorder_waiting_queue(self):
        snapshot, terminal_headers = self.management_schema_eight_snapshot(
            with_registration=True,
            pending_check_in=False,
        )
        temporary = self.registration("c" * 24, "临时登记")
        temporary["registration_type"] = "TEMPORARY"
        snapshot["machines"]["A"]["waiting_positions"][0]["registrations"].append(
            temporary
        )
        snapshot["machines"]["A"]["registration_count"] = 2
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)

        leave = self.client.post(
            "/api/queue-management/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000975",
                "operation": "LEAVE_QUEUE",
                "expected_queue_id": snapshot["queue_id"],
                "expected_registration_id": "c" * 24,
                "expected_machine_id": "A",
                "expected_position": "WAITING",
                "expected_fixed_pair_id": None,
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
                "expected_machine_configuration_revision": 1,
                "expected_machine_stable_id": "00000000000000000000000000000001",
            },
            headers=self.management_headers,
        )
        self.assertEqual(202, leave.status_code)
        self.assertNotIn("profile_id", leave.get_json()["payload"])

        reorder_body = {
            "request_id": "00000000-0000-0000-0000-000000000976",
            "expected_queue_id": snapshot["queue_id"],
            "machine_id": "A",
            "expected_machine_stable_id": "00000000000000000000000000000001",
            "expected_machine_configuration_revision": 1,
            "expected_registration_order": ["a" * 24, "c" * 24],
            "registration_order": ["c" * 24, "a" * 24],
        }
        reordered = self.client.post(
            "/api/queue-management/queue-reorders",
            json=reorder_body,
            headers=self.management_headers,
        )
        repeated = self.client.post(
            "/api/queue-management/queue-reorders",
            json=reorder_body,
            headers=self.management_headers,
        )
        self.assertEqual(202, reordered.status_code)
        self.assertEqual(200, repeated.status_code)
        self.assertEqual(
            "REORDER_QUEUE", reordered.get_json()["payload"]["operation"]
        )

    def test_management_can_create_registration_without_opening_mobile_registration(self):
        snapshot, terminal_headers = self.management_schema_eight_snapshot()
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)
        response = self.client.post(
            "/api/queue-management/registrations",
            json={
                "request_id": "00000000-0000-0000-0000-000000000972",
                "profile_id": self.profile_id,
                "expected_queue_id": snapshot["queue_id"],
                "expected_machine_id": "A",
                "expected_machine_stable_id": "00000000000000000000000000000001",
                "expected_machine_configuration_revision": 1,
            },
            headers=self.management_headers,
        )
        self.assertEqual(202, response.status_code)
        payload = response.get_json()["payload"]
        self.assertEqual("CREATE_REGISTRATION", payload["operation"])
        self.assertEqual("MANAGEMENT_APP", payload["operation_source"])
        self.assertEqual(self.profile_id, payload["profile_id"])
        self.assertEqual("A", payload["machine_id"])

    def test_management_profile_update_and_password_reset_are_separate_from_bot_auth(self):
        snapshot, terminal_headers = self.management_schema_eight_snapshot()
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)
        update = self.client.patch(
            f"/api/queue-management/profiles/{self.profile_id}",
            json={
                "request_id": "00000000-0000-0000-0000-000000000973",
                "nickname": "管理昵称",
                "terminal_editing_allowed": False,
                "visited_venues_public": False,
            },
            headers=self.management_headers,
        )
        self.assertEqual(202, update.status_code)
        self.assertEqual(
            "MANAGEMENT_APP", update.get_json()["payload"]["operation_source"]
        )
        self.assertFalse(update.get_json()["payload"]["terminal_editing_allowed"])

        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=terminal_headers,
        )
        self.assertEqual(201, binding.status_code)
        self.assertEqual(
            201,
            self.client.post(
                f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
                json={"password": "initial-password"},
            ).status_code,
        )
        password = self.client.post(
            f"/api/queue-management/profiles/{self.profile_id}/password",
            json={
                "new_password": "management-password",
                "new_password_confirmation": "management-password",
            },
            headers=self.management_headers,
        )
        self.assertEqual(200, password.status_code)
        self.assertIn("已修改", password.get_json()["detail"])

    def test_management_profile_delete_waits_for_terminal_and_cleans_private_rows(self):
        snapshot, terminal_headers = self.management_control_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=terminal_headers
            ).status_code,
        )
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=terminal_headers,
        )
        self.assertEqual(201, binding.status_code)
        self.assertEqual(
            201,
            self.client.post(
                f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
                json={"password": "delete-password"},
            ).status_code,
        )
        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        profile = next(
            value for value in overview["profiles"] if value["profile_id"] == self.profile_id
        )
        request_body = {
            "request_id": "00000000-0000-0000-0000-000000000977",
            "expected_profile_revision": profile["profile_revision"],
            "expected_updated_at": profile["updated_at"],
            "reason": "测试删除玩家资料",
            "confirm": True,
        }
        created = self.client.delete(
            f"/api/queue-management/profiles/{self.profile_id}",
            json=request_body,
            headers=self.management_headers,
        )
        repeated = self.client.delete(
            f"/api/queue-management/profiles/{self.profile_id}",
            json=request_body,
            headers=self.management_headers,
        )
        self.assertEqual(202, created.status_code)
        self.assertEqual(200, repeated.status_code)
        self.assertEqual("DELETE_PLAYER_PROFILE", created.get_json()["type"])
        self.assertEqual(
            created.get_json()["command_id"], repeated.get_json()["command_id"]
        )

        commands = self.client.get(
            "/api/queue-terminal/commands", headers=terminal_headers
        ).get_json()["commands"]
        self.assertEqual(
            [request_body["request_id"]],
            [command["command_id"] for command in commands],
        )
        completed = self.client.post(
            f"/api/queue-terminal/commands/{request_body['request_id']}/result",
            json={"status": "APPLIED", "detail": "终端已删除玩家资料。"},
            headers=terminal_headers,
        )
        self.assertEqual(200, completed.status_code)

        connection = sqlite3.connect(self.database_path)
        try:
            self.assertIsNone(
                connection.execute(
                    "SELECT 1 FROM player_profile WHERE profile_id = ?",
                    (self.profile_id,),
                ).fetchone()
            )
            self.assertIsNone(
                connection.execute(
                    "SELECT 1 FROM player_account WHERE profile_id = ?",
                    (self.profile_id,),
                ).fetchone()
            )
            self.assertIsNotNone(
                connection.execute(
                    "SELECT 1 FROM deleted_player_profile WHERE profile_id = ?",
                    (self.profile_id,),
                ).fetchone()
            )
        finally:
            connection.close()

        stale = copy.deepcopy(snapshot)
        stale["revision"] += 1
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=stale, headers=terminal_headers
            ).status_code,
        )
        refreshed = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        self.assertNotIn(
            self.profile_id,
            {profile["profile_id"] for profile in refreshed["profiles"]},
        )

    def test_management_profile_delete_rejects_a_profile_with_a_registration(self):
        snapshot, terminal_headers = self.management_control_snapshot(
            with_registration=True
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=terminal_headers
            ).status_code,
        )
        rejected = self.client.delete(
            f"/api/queue-management/profiles/{self.profile_id}",
            json={
                "request_id": "00000000-0000-0000-0000-000000000978",
                "expected_profile_revision": 3,
                "expected_updated_at": 950000,
                "confirm": True,
            },
            headers=self.management_headers,
        )
        self.assertEqual(409, rejected.status_code)
        self.assertIn("仍关联当前登记", rejected.get_json()["error"])

    def test_bot_confirmation_context_rejects_a_changed_registration_state(self):
        snapshot = self.remote_ready_snapshot(with_registration=True)
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)

        response = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000406",
                "actor_qq": "12345678",
                "operation": "LEAVE_QUEUE",
                "expected_queue_id": snapshot["queue_id"],
                "expected_registration_id": "a" * 24,
                "expected_machine_id": "A",
                "expected_position": "WAITING",
                "expected_fixed_pair_id": None,
                "expected_absence_status": "DEFER_ONE_ROUND",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
            },
            headers=self.bot_headers,
        )

        self.assertEqual(409, response.status_code)
        self.assertIn("确认期间登记状态已经变化", response.get_json()["error"])

    def test_bot_confirmation_context_becomes_the_terminal_command_precondition(self):
        snapshot = self.remote_ready_snapshot(with_registration=True)
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)

        response = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000407",
                "actor_qq": "12345678",
                "operation": "LEAVE_QUEUE",
                "expected_queue_id": snapshot["queue_id"],
                "expected_registration_id": "a" * 24,
                "expected_machine_id": "A",
                "expected_position": "WAITING",
                "expected_fixed_pair_id": None,
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
            },
            headers=self.bot_headers,
        )
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]

        self.assertEqual(202, response.status_code)
        self.assertEqual("a" * 24, commands[0]["payload"]["registration_id"])
        self.assertEqual("WAITING", commands[0]["payload"]["expected_position"])
        self.assertEqual("NONE", commands[0]["payload"]["expected_absence_status"])

    def test_playing_registration_can_neither_defer_nor_leave_temporarily(self):
        # Deferring and leaving temporarily are for registrations that wait. One in the
        # playing position has to be taken back to the front of the waiting order on the
        # terminal first; leaving the queue stays possible.
        snapshot = self.remote_ready_snapshot(with_registration=True)
        registration = snapshot["machines"]["A"]["waiting_positions"][0][
            "registrations"
        ][0]
        snapshot["machines"]["A"]["playing"] = [registration]
        snapshot["machines"]["A"]["playing_started_at"] = 900_000
        snapshot["machines"]["A"]["waiting_positions"] = []
        snapshot["machines"]["A"]["waiting_position_count"] = 0
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        expected_context = {
            "expected_queue_id": snapshot["queue_id"],
            "expected_registration_id": registration["registration_id"],
            "expected_machine_id": "A",
            "expected_position": "PLAYING",
            "expected_fixed_pair_id": None,
            "expected_absence_status": "NONE",
            "expected_temporary_away_skipped_turns": 0,
            "expected_pending_check_in": False,
        }

        for request_id, operation, refusal in (
            (
                "00000000-0000-0000-0000-000000000408",
                "DEFER_ONE_ROUND",
                "处于游玩位置的登记不能暂缓一次，请先在现场终端撤回至等待顺序。",
            ),
            (
                "00000000-0000-0000-0000-000000000409",
                "TEMPORARILY_LEAVE",
                "处于游玩位置的登记不能暂时离开，请先在现场终端撤回至等待顺序。",
            ),
        ):
            with self.subTest(operation=operation):
                response = self.client.post(
                    "/api/queue-bot/queue-commands",
                    json={
                        "request_id": request_id,
                        "actor_qq": "12345678",
                        "operation": operation,
                        **expected_context,
                    },
                    headers=self.bot_headers,
                )
                self.assertEqual(409, response.status_code, response.get_json())
                self.assertEqual(refusal, response.get_json()["error"])
        self.assertEqual(
            [],
            self.client.get(
                "/api/queue-terminal/commands", headers=self.headers
            ).get_json()["commands"],
        )

        transfer = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000410",
                "actor_qq": "12345678",
                "operation": "TRANSFER_MACHINE",
                "target_machine_id": "B",
                **expected_context,
            },
            headers=self.bot_headers,
        )
        self.assertEqual(409, transfer.status_code)
        self.assertIn("游玩位置", transfer.get_json()["error"])

    # 轮空一次 and the limits on postponing (maintainer, 2026-11-25).

    def postponement_snapshot(self, revision=4, pending_check_in=False, **fields):
        """
        Remote-ready snapshot of a current terminal whose only registration waits at machine A
        with [fields].
        """
        snapshot = self.remote_ready_snapshot(
            revision=revision, with_registration=True, pending_check_in=pending_check_in
        )
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0].update(fields)
        return snapshot

    def bot_confirmation_context(self, **fields):
        return {
            "expected_queue_id": self.postponement_snapshot()["queue_id"],
            "expected_registration_id": "a" * 24,
            "expected_machine_id": "A",
            "expected_position": "WAITING",
            "expected_fixed_pair_id": None,
            "expected_absence_status": "NONE",
            "expected_temporary_away_skipped_turns": 0,
            "expected_pending_check_in": False,
            **fields,
        }

    def stored_waiting_registration(self):
        return self.client.get("/api/queue-status").get_json()["machines"]["A"][
            "waiting_positions"
        ][0]["registrations"][0]

    def test_snapshot_keeps_skip_one_turn_and_the_postponement_limits(self):
        # 将轮空一次 counts its turn together with 暂时离开, so the count goes with it.
        self.publish(
            self.postponement_snapshot(
                skips_one_turn=True,
                temporary_away_skipped_turns=2,
                defer_one_round_used=True,
                online_registration_not_played=True,
            )
        )
        stored = self.stored_waiting_registration()
        self.assertIs(True, stored["skips_one_turn"])
        self.assertIs(False, stored["deferred_once"])
        self.assertIs(False, stored["temporarily_away"])
        self.assertEqual(2, stored["temporary_away_skipped_turns"])
        self.assertIs(True, stored["defer_one_round_used"])
        self.assertIs(True, stored["online_registration_not_played"])

        # Older terminals leave the three fields out or send null.
        older = self.postponement_snapshot(revision=5, skips_one_turn=None)
        self.publish(older)
        stored = self.stored_waiting_registration()
        self.assertIs(False, stored["skips_one_turn"])
        self.assertIs(False, stored["defer_one_round_used"])
        self.assertIs(False, stored["online_registration_not_played"])

        rejected = {
            "skips_one_turn 不是布尔值": (
                self.postponement_snapshot(revision=6, skips_one_turn="true"),
                "skips_one_turn 必须是布尔值。",
            ),
            "defer_one_round_used 不是布尔值": (
                self.postponement_snapshot(revision=7, defer_one_round_used=1),
                "defer_one_round_used 必须是布尔值。",
            ),
            "online_registration_not_played 不是布尔值": (
                self.postponement_snapshot(revision=8, online_registration_not_played=0),
                "online_registration_not_played 必须是布尔值。",
            ),
            "将轮空一次与将暂缓一次": (
                self.postponement_snapshot(
                    revision=10, skips_one_turn=True, deferred_once=True
                ),
                "登记最多只能处于将暂缓一次、将轮空一次和暂时离开中的一种状态。",
            ),
            "将轮空一次与暂时离开": (
                self.postponement_snapshot(
                    revision=11, skips_one_turn=True, temporarily_away=True
                ),
                "登记最多只能处于将暂缓一次、将轮空一次和暂时离开中的一种状态。",
            ),
            "待签到时将轮空一次": (
                self.postponement_snapshot(
                    revision=12, pending_check_in=True, skips_one_turn=True
                ),
                "待签到的线上登记不能处于将暂缓一次、将轮空一次或暂时离开状态。",
            ),
        }
        for label, (snapshot, error) in rejected.items():
            with self.subTest(label):
                response = self.client.post(
                    "/api/queue-status", json=snapshot, headers=self.headers
                )
                self.assertEqual(400, response.status_code, response.get_json())
                self.assertEqual(error, response.get_json()["error"])

    def test_skipped_turns_are_kept_and_exposed_without_a_postponement(self):
        # From 2026-11-28 on the terminal sends the count at all times, so that 轮空一次 and
        # 暂时离开 can say it before they are confirmed.
        self.publish(self.postponement_snapshot(temporary_away_skipped_turns=2))
        self.signed_in_account()

        stored = self.stored_waiting_registration()
        account = self.client.get("/api/player-account/queue").get_json()["registrations"][0]

        self.assertIs(False, stored["temporarily_away"])
        self.assertIs(False, stored["skips_one_turn"])
        self.assertEqual(2, stored["temporary_away_skipped_turns"])
        self.assertEqual(2, account["temporary_away_skipped_turns"])

        # A command confirms the count it was decided on.
        stale = self.account_queue_operation(11, "SKIP_ONE_TURN")
        current = self.account_queue_operation(
            12, "SKIP_ONE_TURN", expected_temporary_away_skipped_turns=2
        )
        self.assertEqual(409, stale.status_code, stale.get_json())
        self.assertEqual(202, current.status_code, current.get_json())
        self.assertEqual(
            2, self.pending_command_payloads()[0]["expected_temporary_away_skipped_turns"]
        )

    def test_snapshot_keeps_the_checked_in_fact_of_an_online_registration(self):
        self.publish(self.postponement_snapshot(online_registration_checked_in=True))
        self.signed_in_account()

        self.assertIs(True, self.stored_waiting_registration()["online_registration_checked_in"])
        account = self.client.get("/api/player-account/queue").get_json()["registrations"][0]
        self.assertIs(True, account["online_registration_checked_in"])

        # Older terminals leave it out or send null.
        for revision, fields in ((5, {}), (6, {"online_registration_checked_in": None})):
            with self.subTest(fields=fields):
                self.publish(self.postponement_snapshot(revision=revision, **fields))
                self.assertIs(
                    False, self.stored_waiting_registration()["online_registration_checked_in"]
                )
                account = self.client.get("/api/player-account/queue").get_json()
                self.assertIs(
                    False, account["registrations"][0]["online_registration_checked_in"]
                )

        # Not kept for a registration that still waits for its check-in.
        self.publish(
            self.postponement_snapshot(
                revision=7, pending_check_in=True, online_registration_checked_in=True
            )
        )
        stored = self.stored_waiting_registration()
        self.assertIs(True, stored["online_registration_pending_check_in"])
        self.assertIs(False, stored["online_registration_checked_in"])

        not_a_boolean = self.client.post(
            "/api/queue-status",
            json=self.postponement_snapshot(revision=8, online_registration_checked_in=1),
            headers=self.headers,
        )
        self.assertEqual(400, not_a_boolean.status_code)
        self.assertEqual(
            "online_registration_checked_in 必须是布尔值。", not_a_boolean.get_json()["error"]
        )

    # 与朋友共同游玩 with a registration that already waits at the same machine, and 修改登记昵称,
    # from the signed-in website account (2026-11-28).

    def friend_pair_snapshot(
        self,
        revision=4,
        *,
        declared=True,
        own_fields=None,
        partner_fields=None,
        partner_machine="A",
        **fields,
    ):
        """
        Machine A waits as 公开昵称 (the signed-in profile's registration, "a" * 24) and, in a
        position of its own at [partner_machine], 小林 ("c" * 24). Both allow others to join.
        """
        snapshot = self.remote_ready_snapshot(revision=revision, with_registration=True)
        snapshot["supported_queue_operations"] = (
            ACCOUNT_OPERATION_TERMINAL_QUEUE_OPERATIONS
            if declared
            else CURRENT_TERMINAL_QUEUE_OPERATIONS
        )
        own = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        own["preference"] = "OPEN_TO_JOIN"
        own.update(own_fields or {})
        partner = self.registration("c" * 24, "小林")
        partner["preference"] = "OPEN_TO_JOIN"
        partner.update(partner_fields or {})
        machine = snapshot["machines"][partner_machine]
        machine["waiting_positions"].append(
            {
                "index": len(machine["waiting_positions"]) + 1,
                "position_id": "e" * 24,
                "fixed_pair": False,
                "estimated_wait_minutes": 15,
                "registrations": [partner],
            }
        )
        machine["registration_count"] += 1
        machine["waiting_position_count"] += 1
        snapshot.update(fields)
        return snapshot

    def test_account_forms_a_fixed_pair_with_a_waiting_registration(self):
        self.publish(self.friend_pair_snapshot())
        self.signed_in_account()

        created = self.account_queue_operation(
            21, "CREATE_FIXED_PAIR", partner_registration_id="c" * 24
        )
        repeated = self.account_queue_operation(
            21, "CREATE_FIXED_PAIR", partner_registration_id="c" * 24
        )
        changed = self.account_queue_operation(
            21, "CREATE_FIXED_PAIR", partner_registration_id="d" * 24
        )
        payloads = self.pending_command_payloads()

        self.assertEqual(202, created.status_code, created.get_json())
        self.assertEqual(200, repeated.status_code, repeated.get_json())
        # The same request_id with another friend is a different request.
        self.assertEqual(409, changed.status_code, changed.get_json())
        self.assertEqual(1, len(payloads))
        payload = payloads[0]
        self.assertEqual("CREATE_FIXED_PAIR", payload["operation"])
        self.assertEqual("WEBSITE_REMOTE", payload["operation_source"])
        self.assertEqual("a" * 24, payload["registration_id"])
        self.assertEqual("c" * 24, payload["partner_registration_id"])
        self.assertEqual("A", payload["machine_id"])
        self.assertEqual("WAITING", payload["expected_position"])
        self.assertIs(True, payload["profile_identity_verified"])
        self.assertNotIn("allows_passing", payload)
        self.assertNotIn("display_id", payload)
        self.assertEqual(
            "c" * 24, created.get_json()["payload"]["partner_registration_id"]
        )

    def test_fixed_pair_formed_online_can_carry_the_passing_choice(self):
        self.publish(self.friend_pair_snapshot())
        self.signed_in_account()

        # Ticked needs a terminal that knows the choice of a fixed pair.
        refused = self.account_queue_operation(
            22, "CREATE_FIXED_PAIR", partner_registration_id="c" * 24, allows_passing=True
        )
        self.assertEqual(409, refused.status_code, refused.get_json())
        self.assertEqual(
            "现场终端尚未更新，暂不能使用这项操作。", refused.get_json()["error"]
        )
        self.assertIs(False, self.profile_was_shown_the_passing_explanation())

        # Unticked is carried as it is.
        unticked = self.account_queue_operation(
            23, "CREATE_FIXED_PAIR", partner_registration_id="c" * 24, allows_passing=False
        )
        self.assertEqual(202, unticked.status_code, unticked.get_json())
        self.assertIs(False, self.pending_command_payloads()[0]["allows_passing"])
        self.assertIs(False, self.profile_was_shown_the_passing_explanation())
        self.complete_command(unticked.get_json()["command_id"], "REJECTED")

        self.publish(self.friend_pair_snapshot(revision=5, fixed_pair_passing_supported=True))
        ticked = self.account_queue_operation(
            24, "CREATE_FIXED_PAIR", partner_registration_id="c" * 24, allows_passing=True
        )
        self.assertEqual(202, ticked.status_code, ticked.get_json())
        self.assertIs(True, self.pending_command_payloads()[0]["allows_passing"])
        # The page showed the explanation before the box could be ticked.
        self.assertIs(True, self.profile_was_shown_the_passing_explanation())

        not_a_boolean = self.account_queue_operation(
            25, "CREATE_FIXED_PAIR", partner_registration_id="c" * 24, allows_passing="yes"
        )
        self.assertEqual(400, not_a_boolean.status_code)

    def test_fixed_pair_and_rename_need_a_terminal_that_declares_them(self):
        self.publish(self.friend_pair_snapshot(declared=False))
        self.signed_in_account()

        capabilities = self.client.get("/api/queue-status").get_json()["capabilities"]
        self.assertNotIn("CREATE_FIXED_PAIR", capabilities["queue_operations"])
        self.assertNotIn("RENAME_REGISTRATION", capabilities["queue_operations"])
        for request_number, operation, fields in (
            (26, "CREATE_FIXED_PAIR", {"partner_registration_id": "c" * 24}),
            (27, "RENAME_REGISTRATION", {"display_id": "新昵称"}),
        ):
            with self.subTest(operation):
                response = self.account_queue_operation(request_number, operation, **fields)
                self.assertEqual(409, response.status_code, response.get_json())
                self.assertEqual(
                    "现场终端尚未更新，暂不能使用这项操作。", response.get_json()["error"]
                )
        self.assertEqual([], self.pending_command_payloads())

        self.publish(self.friend_pair_snapshot(revision=5))
        capabilities = self.client.get("/api/queue-status").get_json()["capabilities"]
        self.assertIn("CREATE_FIXED_PAIR", capabilities["queue_operations"])
        self.assertIn("RENAME_REGISTRATION", capabilities["queue_operations"])

    def test_fixed_pair_is_refused_in_the_terminals_words_before_a_command_is_queued(self):
        postponed = "将暂缓一次、将轮空一次或暂时离开的登记不能组成固定组合，请先取消该状态。"
        other_pair = {"fixed_pair": True, "fixed_pair_id": "9" * 24}

        def single_player_machine(snapshot):
            self.upgrade_snapshot_to_schema_v6(snapshot, capacities={"A": 1})
            for registration in (
                position["registrations"][0]
                for position in snapshot["machines"]["A"]["waiting_positions"]
            ):
                registration["preference"] = "SOLO"

        def own_playing(snapshot):
            machine = snapshot["machines"]["A"]
            machine["playing"] = machine["waiting_positions"].pop(0)["registrations"]
            machine["waiting_positions"][0]["index"] = 1
            machine["waiting_position_count"] = 1
            machine["playing_started_at"] = 900_000

        def partner_in_another_pair(snapshot):
            position = snapshot["machines"]["A"]["waiting_positions"][1]
            third = self.registration("d" * 24, "小张")
            third.update(preference="OPEN_TO_JOIN", **other_pair)
            position["registrations"].append(third)
            position["fixed_pair"] = True
            snapshot["machines"]["A"]["registration_count"] += 1

        def already_paired_together(snapshot):
            machine = snapshot["machines"]["A"]
            partner = machine["waiting_positions"].pop(1)["registrations"][0]
            machine["waiting_positions"][0]["registrations"].append(partner)
            machine["waiting_positions"][0]["fixed_pair"] = True
            machine["waiting_position_count"] = 1

        def own_in_another_pair(snapshot):
            machine = snapshot["machines"]["A"]
            third = self.registration("d" * 24, "小张")
            third.update(preference="OPEN_TO_JOIN", **other_pair)
            machine["waiting_positions"][0]["registrations"].append(third)
            machine["waiting_positions"][0]["fixed_pair"] = True
            machine["registration_count"] += 1

        cases = [
            ("机台仅能容纳一人", {}, single_player_machine, "c" * 24, {},
             "左侧·机台 A 仅能容纳一人游玩，不能组成固定组合。"),
            ("本人的登记处于游玩位置", {}, own_playing, "c" * 24,
             {"expected_position": "PLAYING"},
             "这份登记处于游玩位置。请在本轮结束、这份登记回到等待顺序后，再组成固定组合。"),
            ("朋友的登记就是本人的登记", {}, None, "a" * 24, {},
             "未能确定朋友的登记，请重新选择。"),
            ("朋友的登记不在队列中", {}, None, "d" * 24, {},
             "朋友的登记已经不在这台机台的等待顺序中，请重新选择。"),
            ("朋友的登记在另一机台", {"partner_machine": "B"}, None, "c" * 24, {},
             "朋友的登记已经不在这台机台的等待顺序中，请重新选择。"),
            ("两份登记已经是固定组合",
             {"own_fields": other_pair, "partner_fields": other_pair},
             already_paired_together, "c" * 24, {"expected_fixed_pair_id": "9" * 24},
             "这两份登记已经组成固定组合。"),
            ("本人的登记属于其他固定组合", {"own_fields": other_pair}, own_in_another_pair,
             "c" * 24, {"expected_fixed_pair_id": "9" * 24},
             "这份登记已经属于固定组合，请先解除固定组合。"),
            ("朋友的登记属于其他固定组合", {"partner_fields": other_pair},
             partner_in_another_pair, "c" * 24, {}, "“小林”已经属于固定组合。"),
            ("朋友的登记待签到",
             {"partner_fields": {"online_registration_pending_check_in": True}}, None,
             "c" * 24, {}, "这份线上登记尚未完成现场签到，签到后才能组成固定组合。"),
            ("本人的登记将暂缓一次", {"own_fields": {"deferred_once": True}}, None, "c" * 24,
             {"expected_absence_status": "DEFER_ONE_ROUND"}, postponed),
            ("朋友的登记将轮空一次", {"partner_fields": {"skips_one_turn": True}}, None,
             "c" * 24, {}, postponed),
            ("朋友的登记暂时离开", {"partner_fields": {"temporarily_away": True}}, None,
             "c" * 24, {}, postponed),
        ]
        self.publish(self.friend_pair_snapshot())
        self.signed_in_account()
        for index, (label, snapshot_fields, adjust, partner_id, fields, error) in enumerate(cases):
            with self.subTest(label):
                snapshot = self.friend_pair_snapshot(revision=5 + index, **snapshot_fields)
                if adjust is not None:
                    adjust(snapshot)
                self.publish(snapshot)
                response = self.account_queue_operation(
                    30 + index, "CREATE_FIXED_PAIR", partner_registration_id=partner_id, **fields
                )
                self.assertEqual(409, response.status_code, response.get_json())
                self.assertEqual(error, response.get_json()["error"])
        self.assertEqual([], self.pending_command_payloads())

        # The own registration that still has to check in is refused as for any operation.
        self.publish(
            self.friend_pair_snapshot(
                revision=40, own_fields={"online_registration_pending_check_in": True}
            )
        )
        pending = self.account_queue_operation(
            50, "CREATE_FIXED_PAIR", partner_registration_id="c" * 24,
            expected_pending_check_in=True,
        )
        self.assertEqual(409, pending.status_code, pending.get_json())
        self.assertEqual(
            "线上登记完成现场签到后，才能进行这项操作。", pending.get_json()["error"]
        )

    def test_fixed_pair_and_rename_requests_are_validated(self):
        self.publish(self.friend_pair_snapshot())
        self.signed_in_account()

        cases = [
            ("没有朋友的登记", "CREATE_FIXED_PAIR", {}, "未能确定朋友的登记，请重新选择。"),
            ("朋友的登记编号无效", "CREATE_FIXED_PAIR", {"partner_registration_id": "c" * 23},
             "partner_registration_id 公开编号无效。"),
            ("组成固定组合不接受昵称", "CREATE_FIXED_PAIR",
             {"partner_registration_id": "c" * 24, "display_id": "新昵称"},
             "这项操作不接受 display_id。"),
            ("没有昵称", "RENAME_REGISTRATION", {}, "display_id 必须是文本。"),
            ("昵称只有空白", "RENAME_REGISTRATION", {"display_id": "   "},
             "登记昵称应为 1 至 18 个字符，请重新填写。"),
            ("昵称超过 18 个字符", "RENAME_REGISTRATION", {"display_id": "昵" * 19},
             "登记昵称应为 1 至 18 个字符，请重新填写。"),
            ("昵称包含换行", "RENAME_REGISTRATION", {"display_id": "新\n昵称"},
             "登记昵称不能包含换行、制表符等控制字符，请重新填写。"),
            ("修改昵称不接受朋友的登记", "RENAME_REGISTRATION",
             {"display_id": "新昵称", "partner_registration_id": "c" * 24},
             "这项操作不接受 partner_registration_id。"),
            ("修改昵称不接受越过的选择", "RENAME_REGISTRATION",
             {"display_id": "新昵称", "allows_passing": True}, "这项操作不接受 allows_passing。"),
            ("其他操作不接受昵称", "LEAVE_QUEUE", {"display_id": "新昵称"},
             "这项操作不接受 display_id。"),
            ("其他操作不接受朋友的登记", "LEAVE_QUEUE", {"partner_registration_id": "c" * 24},
             "这项操作不接受 partner_registration_id。"),
        ]
        for index, (label, operation, fields, error) in enumerate(cases):
            with self.subTest(label):
                response = self.account_queue_operation(60 + index, operation, **fields)
                self.assertEqual(400, response.status_code, response.get_json())
                self.assertEqual(error, response.get_json()["error"])

        # Only the signed-in account of the registration's profile may ask for them.
        for request_number, operation in ((80, "CREATE_FIXED_PAIR"), (81, "RENAME_REGISTRATION")):
            with self.subTest(f"Bot {operation}"):
                by_bot = self.bot_operation(request_number, operation)
                self.assertEqual(400, by_bot.status_code, by_bot.get_json())
                self.assertEqual("不支持这项排队操作。", by_bot.get_json()["error"])
        with_fields = self.bot_operation(
            82, "RENAME_REGISTRATION", display_id="新昵称"
        )
        self.assertEqual(400, with_fields.status_code)
        self.assertEqual("请求包含不支持的排队操作字段", with_fields.get_json()["error"])
        self.assertEqual([], self.pending_command_payloads())

    def test_account_renames_its_registration(self):
        self.publish(self.friend_pair_snapshot())
        self.signed_in_account()

        # 18 characters are counted as the terminal counts them: by code point.
        longest = "昵" * 17 + "😀"
        renamed = self.account_queue_operation(
            90, "RENAME_REGISTRATION", display_id=f"  {longest}  "
        )
        repeated = self.account_queue_operation(
            90, "RENAME_REGISTRATION", display_id=f"  {longest}  "
        )
        changed = self.account_queue_operation(90, "RENAME_REGISTRATION", display_id="另一个")
        payloads = self.pending_command_payloads()

        self.assertEqual(202, renamed.status_code, renamed.get_json())
        self.assertEqual(200, repeated.status_code, repeated.get_json())
        self.assertEqual(409, changed.status_code, changed.get_json())
        self.assertEqual(1, len(payloads))
        payload = payloads[0]
        self.assertEqual("RENAME_REGISTRATION", payload["operation"])
        self.assertEqual(longest, payload["display_id"])
        self.assertEqual("a" * 24, payload["registration_id"])
        self.assertEqual("A", payload["machine_id"])
        self.assertNotIn("partner_registration_id", payload)
        self.assertNotIn("preference", payload)
        self.complete_command(renamed.get_json()["command_id"], "APPLIED")

        # The registration's own nickname in another case is left to the terminal.
        self.publish(self.friend_pair_snapshot(revision=5, own_fields={"display_id": "Rin"}))
        own_case = self.account_queue_operation(91, "RENAME_REGISTRATION", display_id="rin")
        self.assertEqual(202, own_case.status_code, own_case.get_json())
        self.complete_command(own_case.get_json()["command_id"], "APPLIED")

        # In the playing position as well.
        playing = self.friend_pair_snapshot(revision=6)
        machine = playing["machines"]["A"]
        machine["playing"] = machine["waiting_positions"].pop(0)["registrations"]
        machine["waiting_positions"][0]["index"] = 1
        machine["waiting_position_count"] = 1
        machine["playing_started_at"] = 900_000
        self.publish(playing)
        while_playing = self.account_queue_operation(
            92, "RENAME_REGISTRATION", display_id="游玩中", expected_position="PLAYING"
        )
        self.assertEqual(202, while_playing.status_code, while_playing.get_json())

    def test_rename_is_refused_for_a_taken_nickname_and_before_check_in(self):
        self.publish(self.friend_pair_snapshot(partner_fields={"display_id": "Lin"}))
        self.signed_in_account()

        for request_number, display_id in ((93, "Lin"), (94, " lin "), (95, "LIN")):
            with self.subTest(display_id=display_id):
                taken = self.account_queue_operation(
                    request_number, "RENAME_REGISTRATION", display_id=display_id
                )
                self.assertEqual(409, taken.status_code, taken.get_json())
                self.assertEqual(
                    "当前队列中已经有相同昵称的登记。", taken.get_json()["error"]
                )

        # At another machine as well: the queue is one venue.
        self.publish(
            self.friend_pair_snapshot(
                revision=5, partner_fields={"display_id": "Lin"}, partner_machine="B"
            )
        )
        elsewhere = self.account_queue_operation(96, "RENAME_REGISTRATION", display_id="Lin")
        self.assertEqual(409, elsewhere.status_code, elsewhere.get_json())

        self.publish(
            self.friend_pair_snapshot(
                revision=6, own_fields={"online_registration_pending_check_in": True}
            )
        )
        pending = self.account_queue_operation(
            97, "RENAME_REGISTRATION", display_id="新昵称", expected_pending_check_in=True
        )
        self.assertEqual(409, pending.status_code, pending.get_json())
        self.assertEqual(
            "线上登记完成现场签到后，才能进行这项操作。", pending.get_json()["error"]
        )
        self.assertEqual([], self.pending_command_payloads())

    # 将本次选择保存为默认游玩偏好，以后不再询问 (2026-11-28).

    def remember_preference_join(self, request_number, **fields):
        return self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": f"00000000-0000-0000-0000-0000000006{request_number}",
                "qq": "12345678",
                "machine_id": "A",
                **fields,
            },
        )

    def test_online_join_refuses_remember_preference(self):
        # Anyone may join for a QQ number, but not change that profile's default preference: the
        # website has no such row, and the field is refused rather than ignored (2026-11-28).
        self.publish(self.remote_ready_snapshot(default_preference="ASK_EVERY_TIME"))
        for request_number, value in ((10, True), (11, False)):
            refused = self.remember_preference_join(
                request_number, preference="SOLO", remember_preference=value
            )
            self.assertEqual(400, refused.status_code, refused.get_json())
            self.assertEqual("请求包含不支持的线上登记字段", refused.get_json()["error"])
        self.signed_in_account()
        own = self.remember_preference_join(12, preference="SOLO", remember_preference=True)
        self.assertEqual(400, own.status_code, own.get_json())
        self.assertEqual([], self.pending_command_payloads())

        # Only joining on the phone page knows the field.
        self.publish(self.postponement_snapshot(revision=6))
        by_bot = self.bot_operation(15, "LEAVE_QUEUE", remember_preference=True)
        self.assertEqual(400, by_bot.status_code, by_bot.get_json())
        by_account = self.account_queue_operation(16, "LEAVE_QUEUE", remember_preference=True)
        self.assertEqual(400, by_account.status_code, by_account.get_json())
        self.assertEqual(
            "请求包含不支持的个人排队操作字段。", by_account.get_json()["error"]
        )

    def test_mobile_registration_carries_remember_preference_only_when_ticked(self):
        def submit(revision, session_number, request_suffix, default_preference, **fields):
            snapshot = self.remote_ready_snapshot(
                revision=revision, default_preference=default_preference
            )
            # A later profile revision, so the server takes this default preference.
            profile_revision = revision - 77
            snapshot["private_player_profiles"][0]["profile_revision"] = profile_revision
            self.publish(snapshot)
            token = self.open_mobile_session(snapshot, session_number)
            return self.client.post(
                f"/api/queue-mobile/sessions/{token}/submit",
                json={
                    "request_id": f"00000000-0000-0000-0000-000000000{request_suffix}",
                    "profile_id": self.profile_id,
                    "expected_profile_revision": profile_revision,
                    **fields,
                },
            )

        def last_payload_and_reject(response):
            self.assertEqual(202, response.status_code, response.get_json())
            payload = self.pending_command_payloads()[-1]
            self.complete_command(response.get_json()["command_id"], "REJECTED")
            return payload

        not_a_boolean = submit(
            81, 71, "871", "ASK_EVERY_TIME", preference="SOLO", remember_preference="true"
        )
        self.assertEqual(400, not_a_boolean.status_code)
        self.assertEqual(
            "remember_preference 必须是布尔值。", not_a_boolean.get_json()["error"]
        )

        ticked = last_payload_and_reject(
            submit(82, 72, "872", "ASK_EVERY_TIME", preference="SOLO", remember_preference=True)
        )
        self.assertEqual("SOLO", ticked["preference"])
        self.assertIs(True, ticked["remember_preference"])

        unticked = last_payload_and_reject(
            submit(83, 73, "873", "ASK_EVERY_TIME", preference="SOLO", remember_preference=False)
        )
        self.assertNotIn("remember_preference", unticked)

        # A profile with a fixed default preference is not asked, so nothing is saved.
        fixed_default = last_payload_and_reject(
            submit(84, 74, "874", "OPEN_TO_JOIN", remember_preference=True)
        )
        self.assertNotIn("remember_preference", fixed_default)

    def test_mobile_registration_of_a_new_profile_carries_remember_preference(self):
        snapshot = self.remote_ready_snapshot(revision=90)
        self.publish(snapshot)
        token = self.open_mobile_session(snapshot, 75)
        new_profile = self.mobile_new_profile()
        new_profile["default_preference"] = "ASK_EVERY_TIME"

        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000875",
                "new_profile": new_profile,
                "preference": "OPEN_TO_JOIN",
                "remember_preference": True,
            },
        )

        self.assertEqual(202, submitted.status_code, submitted.get_json())
        payload = self.pending_command_payloads()[-1]
        self.assertEqual("OPEN_TO_JOIN", payload["preference"])
        self.assertIs(True, payload["remember_preference"])
        self.assertEqual("ASK_EVERY_TIME", payload["profile"]["profile"]["default_preference"])

    def test_mobile_session_reports_the_waits_and_the_closing_time(self):
        snapshot = self.paired_remote_snapshot(91)
        snapshot["machines"]["A"]["new_registration_estimated_wait_minutes"] = 45
        snapshot["machines"]["B"]["new_registration_estimated_wait_minutes"] = 15
        snapshot["business_hours"] = {
            "enabled": True,
            "outside": False,
            "closing_soon": True,
            "closing_grace": False,
            "closes_at": 2_000_000,
            "registration_closes_at": None,
        }
        self.publish(snapshot)
        token = self.open_mobile_session(snapshot, 76)

        opened = self.client.get(f"/api/queue-mobile/sessions/{token}").get_json()
        lookup = self.client.post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        ).get_json()

        # Under the names, and with the values, the online join reads.
        self.assertEqual(lookup["machines"], opened["machines"])
        self.assertEqual(lookup["business_hours"], opened["business_hours"])
        machines = {machine["id"]: machine for machine in opened["machines"]}
        self.assertEqual(45, machines["A"]["estimated_wait_minutes"])
        self.assertEqual(15, machines["B"]["estimated_wait_minutes"])
        self.assertEqual("B", machines["A"]["paired_machine_id"])
        self.assertIs(True, machines["B"]["available"])
        self.assertEqual(2_000_000, opened["business_hours"]["closes_at"])
        self.assertEqual("B", opened["session"]["paired_machine_id"])

        # Without business hours the page gets the same empty state as the online join.
        plain = self.remote_ready_snapshot(revision=92)
        self.publish(plain)
        plain_token = self.open_mobile_session(plain, 77)
        plain_opened = self.client.get(f"/api/queue-mobile/sessions/{plain_token}").get_json()
        self.assertIs(False, plain_opened["business_hours"]["enabled"])
        self.assertIsNone(plain_opened["business_hours"]["closes_at"])
        self.assertEqual(
            [None, None],
            [machine["paired_machine_id"] for machine in plain_opened["machines"]],
        )

    def test_fixed_pair_shares_skip_one_turn(self):
        def pair_snapshot(revision, second_skips):
            snapshot = self.remote_ready_snapshot(revision=revision)
            first = self.registration("a" * 24, "公开昵称")
            second = self.registration("c" * 24, "固定搭档")
            for registration in (first, second):
                registration.update(
                    preference="OPEN_TO_JOIN", fixed_pair=True, fixed_pair_id="f" * 24
                )
            first["skips_one_turn"] = True
            second["skips_one_turn"] = second_skips
            snapshot["machines"]["A"]["waiting_positions"] = [
                {
                    "index": 1,
                    "position_id": "b" * 24,
                    "fixed_pair": True,
                    "estimated_wait_minutes": 0,
                    "registrations": [first, second],
                }
            ]
            snapshot["machines"]["A"]["registration_count"] = 2
            snapshot["machines"]["A"]["waiting_position_count"] = 1
            return snapshot

        self.publish(pair_snapshot(4, True))
        mismatched = self.client.post(
            "/api/queue-status", json=pair_snapshot(5, False), headers=self.headers
        )
        self.assertEqual(400, mismatched.status_code)
        self.assertIn("固定组合可用状态不一致", mismatched.get_json()["error"])

    def test_skip_one_turn_reaches_player_account_bot_and_management(self):
        snapshot = self.management_control_snapshot(with_registration=True)[0]
        snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0].update(
            skips_one_turn=True,
            temporary_away_skipped_turns=1,
            defer_one_round_used=True,
            online_registration_not_played=True,
        )
        response = self.client.post(
            "/api/queue-status",
            json=snapshot,
            headers=self.schema_eight_terminal_headers(),
        )
        self.assertEqual(204, response.status_code, response.get_json())
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        completed = self.client.post(
            f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
            json={"password": "first-password"},
        )
        self.assertEqual(201, completed.status_code, completed.get_json())

        account = self.client.get("/api/player-account/queue").get_json()[
            "registrations"
        ][0]
        bot_player = self.client.post(
            "/api/queue-bot/players", json={"qq": "12345678"}, headers=self.bot_headers
        ).get_json()["players"][0]
        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        machine_a = next(
            machine for machine in overview["queue"]["machines"] if machine["id"] == "A"
        )
        managed = machine_a["waiting_positions"][0]["registrations"][0]

        for label, registration in (
            ("account", account),
            ("bot", bot_player),
            ("management", managed),
        ):
            with self.subTest(label):
                self.assertIs(True, registration["skips_one_turn"])
                self.assertIs(False, registration["deferred_once"])
                self.assertIs(False, registration["temporarily_away"])
                self.assertEqual(1, registration["temporary_away_skipped_turns"])
                self.assertIs(True, registration["defer_one_round_used"])
                self.assertIs(True, registration["online_registration_not_played"])

    def test_skip_one_turn_is_forwarded_like_defer_one_round(self):
        self.publish(self.postponement_snapshot())

        skip = self.bot_operation(80, "SKIP_ONE_TURN", **self.bot_confirmation_context())
        commands = self.pending_command_payloads()

        self.assertEqual(202, skip.status_code, skip.get_json())
        self.assertEqual(["SKIP_ONE_TURN"], [command["operation"] for command in commands])
        self.assertEqual("a" * 24, commands[0]["registration_id"])
        self.assertEqual("NONE", commands[0]["expected_absence_status"])

    def test_cancel_skip_one_turn_confirms_the_skip_one_turn_state(self):
        self.publish(
            self.postponement_snapshot(skips_one_turn=True, temporary_away_skipped_turns=1)
        )

        stale = self.bot_operation(
            81,
            "CANCEL_SKIP_ONE_TURN",
            **self.bot_confirmation_context(expected_temporary_away_skipped_turns=1),
        )
        cancel = self.bot_operation(
            82,
            "CANCEL_SKIP_ONE_TURN",
            **self.bot_confirmation_context(
                expected_absence_status="SKIP_ONE_TURN",
                expected_temporary_away_skipped_turns=1,
            ),
        )
        commands = self.pending_command_payloads()

        self.assertEqual(409, stale.status_code, stale.get_json())
        self.assertIn("确认期间登记状态已经变化", stale.get_json()["error"])
        self.assertEqual(202, cancel.status_code, cancel.get_json())
        self.assertEqual(
            ["CANCEL_SKIP_ONE_TURN"], [command["operation"] for command in commands]
        )
        self.assertEqual("SKIP_ONE_TURN", commands[0]["expected_absence_status"])
        self.assertEqual(1, commands[0]["expected_temporary_away_skipped_turns"])

    def test_skip_one_turn_is_refused_for_the_playing_position(self):
        snapshot = self.remote_ready_snapshot(with_registration=True)
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        machine = snapshot["machines"]["A"]
        registration = machine["waiting_positions"][0]["registrations"][0]
        machine["playing"] = [registration]
        machine["playing_started_at"] = 900_000
        machine["waiting_positions"] = []
        machine["waiting_position_count"] = 0
        self.publish(snapshot)

        response = self.bot_operation(
            83,
            "SKIP_ONE_TURN",
            **self.bot_confirmation_context(expected_position="PLAYING"),
        )

        self.assertEqual(409, response.status_code, response.get_json())
        self.assertEqual(
            "处于游玩位置的登记不能轮空一次，请先在现场终端撤回至等待顺序。",
            response.get_json()["error"],
        )
        self.assertEqual([], self.pending_command_payloads())

    def test_used_defer_one_round_is_refused_until_the_registration_has_played(self):
        self.publish(self.postponement_snapshot(defer_one_round_used=True))

        defer = self.bot_operation(84, "DEFER_ONE_ROUND")
        self.assertEqual(409, defer.status_code, defer.get_json())
        self.assertEqual(
            "这份登记已暂缓过一次，游玩一轮之后才能再次暂缓。",
            defer.get_json()["error"],
        )
        self.assertEqual([], self.pending_command_payloads())

        # The other two remain.
        skip = self.bot_operation(85, "SKIP_ONE_TURN")
        self.assertEqual(202, skip.status_code, skip.get_json())

    def test_checked_in_online_registration_cannot_be_postponed_before_playing(self):
        self.publish(self.postponement_snapshot(online_registration_not_played=True))

        for request_number, operation in (
            (86, "DEFER_ONE_ROUND"),
            (87, "SKIP_ONE_TURN"),
            (88, "TEMPORARILY_LEAVE"),
        ):
            with self.subTest(operation):
                response = self.bot_operation(request_number, operation)
                self.assertEqual(409, response.status_code, response.get_json())
                self.assertEqual(
                    "已签到的线上登记在游玩一轮之前不能延后。",
                    response.get_json()["error"],
                )
        self.assertEqual([], self.pending_command_payloads())

        # Leaving the queue stays possible.
        leave = self.bot_operation(89, "LEAVE_QUEUE")
        self.assertEqual(202, leave.status_code, leave.get_json())

    # A registration that plays alone may let an open registration behind it pass over it
    # (maintainer, 2026-11-26).

    def passing_snapshot(self, revision=4, profile_registration="PASSED", **fields):
        """
        Machine A waits as 小林, 小王 and 小张 in their real order: 小王 plays alone and allows
        passing, 小张 passes over 小王 and plays with 小林. The registration of the signed-in
        profile ("a" * 24) is 小王, or with [profile_registration] "PASSER" 小张.
        """
        snapshot = self.remote_ready_snapshot(revision=revision, with_registration=True)
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        profile_id, other_id = "a" * 24, "d" * 24
        passed_id, passer_id = (
            (profile_id, other_id)
            if profile_registration == "PASSED"
            else (other_id, profile_id)
        )
        front = self.registration("c" * 24, "小林")
        front["preference"] = "OPEN_TO_JOIN"
        passer = self.registration(passer_id, "小张")
        passer.update(preference="OPEN_TO_JOIN", passing_over=[passed_id])
        passed = self.registration(passed_id, "小王")
        passed["allows_passing"] = True
        snapshot["machines"]["A"]["waiting_positions"] = [
            {
                "index": 1,
                "position_id": "b" * 24,
                "fixed_pair": False,
                "estimated_wait_minutes": 0,
                "registrations": [front, passer],
            },
            {
                "index": 2,
                "position_id": "e" * 24,
                "fixed_pair": False,
                "estimated_wait_minutes": 15,
                "registrations": [passed],
            },
        ]
        snapshot["machines"]["A"]["registration_count"] = 3
        snapshot["machines"]["A"]["waiting_position_count"] = 2
        snapshot.update(fields)
        return snapshot

    def signed_in_account(self):
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        completed = self.client.post(
            f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
            json={"password": "first-password"},
        )
        self.assertEqual(201, completed.status_code, completed.get_json())

    def account_queue_operation(self, request_number, operation, **fields):
        queue_payload = self.client.get("/api/player-account/queue").get_json()
        registration = queue_payload["registrations"][0]
        queue = queue_payload["queue"]
        return self.client.post(
            "/api/player-account/queue-commands",
            json={
                "request_id": f"00000000-0000-0000-0000-0000000007{request_number}",
                "operation": operation,
                "expected_queue_id": queue["queue_id"],
                "expected_registration_id": registration["registration_id"],
                "expected_machine_id": registration["machine_id"],
                "expected_position": registration["position"],
                "expected_fixed_pair_id": registration["fixed_pair_id"],
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
                "expected_machine_configuration_revision": queue[
                    "machine_configuration_revision"
                ],
                "expected_machine_stable_id": registration["machine_stable_id"],
                **fields,
            },
            headers={
                "X-CSRF-Token": self.client.get_cookie("maimai_q_session_csrf").value
            },
        )

    def test_snapshot_keeps_the_passing_fields_and_the_declared_operations(self):
        self.publish(self.passing_snapshot())

        public = self.client.get("/api/queue-status").get_json()
        first, second = public["machines"]["A"]["waiting_positions"]

        self.assertEqual(["a" * 24], first["registrations"][1]["passing_over"])
        self.assertIs(False, first["registrations"][1]["allows_passing"])
        self.assertEqual([], first["registrations"][0]["passing_over"])
        self.assertIs(True, second["registrations"][0]["allows_passing"])
        self.assertEqual([], second["registrations"][0]["passing_over"])
        self.assertEqual(
            CURRENT_TERMINAL_QUEUE_OPERATIONS, public["supported_queue_operations"]
        )

        # Older terminals leave all three out.
        self.publish(self.remote_ready_snapshot(revision=5, with_registration=True))
        public = self.client.get("/api/queue-status").get_json()
        registration = public["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        self.assertIs(False, registration["allows_passing"])
        self.assertEqual([], registration["passing_over"])
        self.assertEqual([], public["supported_queue_operations"])
        self.assertEqual([], public["capabilities"]["queue_operations"])

        # A name this server does not know yet is dropped, not refused, so a newer terminal
        # can be installed before the server is deployed.
        newer = self.remote_ready_snapshot(revision=6, with_registration=True)
        newer["supported_queue_operations"] = ["SKIP_ONE_TURN", "SOME_FUTURE_OPERATION"]
        self.publish(newer)
        public = self.client.get("/api/queue-status").get_json()
        self.assertEqual(["SKIP_ONE_TURN"], public["supported_queue_operations"])

    def test_passing_is_kept_only_for_a_registration_that_plays_alone(self):
        snapshot = self.passing_snapshot()
        passed = snapshot["machines"]["A"]["waiting_positions"][1]["registrations"][0]
        passed["preference"] = "OPEN_TO_JOIN"
        snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][1][
            "passing_over"
        ] = []

        self.publish(snapshot)

        self.assertIs(
            False,
            self.client.get("/api/queue-status").get_json()["machines"]["A"][
                "waiting_positions"
            ][1]["registrations"][0]["allows_passing"],
        )

    def test_a_passed_registration_that_left_is_dropped_not_refused(self):
        # Review 2026-11-27: the registration that was passed left while the pair that passed it
        # played; the terminal went on naming it and every upload was refused until the round
        # ended. The field only decides what is shown, so the unknown id is dropped.
        snapshot = self.passing_snapshot(revision=6)
        passer = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][1]
        known = list(passer["passing_over"])
        passer["passing_over"] = known + ["f" * 24]

        self.publish(snapshot)

        public = self.client.get("/api/queue-status").get_json()
        self.assertEqual(
            known,
            public["machines"]["A"]["waiting_positions"][0]["registrations"][1]["passing_over"],
        )

    def test_snapshot_with_invalid_passing_fields_is_rejected(self):
        def changed(change):
            snapshot = self.passing_snapshot(revision=6)
            change(snapshot)
            return snapshot

        def passer(snapshot):
            return snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][1]

        def passed(snapshot):
            return snapshot["machines"]["A"]["waiting_positions"][1]["registrations"][0]

        cases = (
            (
                "allows_passing 不是布尔值",
                lambda snapshot: passed(snapshot).update(allows_passing="true"),
                "allows_passing 必须是布尔值。",
            ),
            (
                "passing_over 不是数组",
                lambda snapshot: passer(snapshot).update(passing_over="a" * 24),
                "passing_over 必须是最多 20 项的登记编号数组。",
            ),
            (
                "passing_over 超过 20 项",
                lambda snapshot: passer(snapshot).update(
                    passing_over=[f"{index:024x}" for index in range(21)]
                ),
                "passing_over 必须是最多 20 项的登记编号数组。",
            ),
            (
                "passing_over 包含无效编号",
                lambda snapshot: passer(snapshot).update(passing_over=["小王"]),
                "passing_over 中包含无效登记编号。",
            ),
            (
                "passing_over 重复",
                lambda snapshot: passer(snapshot).update(passing_over=["a" * 24, "a" * 24]),
                "passing_over 中不能有重复登记编号。",
            ),
            (
                "passing_over 指向自己",
                lambda snapshot: passer(snapshot).update(passing_over=["d" * 24]),
                "passing_over 不能包含这份登记本身。",
            ),
            (
                "supported_queue_operations 不是数组",
                lambda snapshot: snapshot.update(supported_queue_operations="SKIP_ONE_TURN"),
                "supported_queue_operations 必须是操作名称的数组。",
            ),
            (
                "supported_queue_operations 包含不像操作名称的文本",
                lambda snapshot: snapshot.update(supported_queue_operations=["skip one turn"]),
                "supported_queue_operations 必须是操作名称的数组。",
            ),
            (
                "supported_queue_operations 包含非文本",
                lambda snapshot: snapshot.update(supported_queue_operations=[1]),
                "supported_queue_operations 必须是操作名称的数组。",
            ),
        )
        for label, change, error in cases:
            with self.subTest(label):
                response = self.client.post(
                    "/api/queue-status", json=changed(change), headers=self.headers
                )
                self.assertEqual(400, response.status_code, response.get_json())
                self.assertEqual(error, response.get_json()["error"])

    def test_passing_fields_reach_player_account_and_bot(self):
        def published(revision, profile_registration):
            self.publish(
                self.passing_snapshot(
                    revision=revision, profile_registration=profile_registration
                )
            )
            account = self.client.get("/api/player-account/queue").get_json()[
                "registrations"
            ][0]
            bot_player = self.client.post(
                "/api/queue-bot/players",
                json={"qq": "12345678"},
                headers=self.bot_headers,
            ).get_json()["players"][0]
            return account, bot_player

        self.publish(self.passing_snapshot(revision=90))
        self.signed_in_account()

        for label, registration in zip(("account", "bot"), published(91, "PASSED")):
            with self.subTest(label, side="passed"):
                self.assertIs(True, registration["allows_passing"])
                self.assertEqual([], registration["passing_over"])
        for label, registration in zip(("account", "bot"), published(92, "PASSER")):
            with self.subTest(label, side="passer"):
                self.assertIs(False, registration["allows_passing"])
                self.assertEqual(["d" * 24], registration["passing_over"])

    def test_capabilities_name_the_declared_operations_while_remote_actions_are_possible(self):
        self.publish(self.passing_snapshot(revision=4))
        capabilities = self.client.get("/api/queue-status").get_json()["capabilities"]
        self.assertEqual(CURRENT_TERMINAL_QUEUE_OPERATIONS, capabilities["queue_operations"])

        self.publish(self.passing_snapshot(revision=5, website_remote_enabled=False))
        capabilities = self.client.get("/api/queue-status").get_json()["capabilities"]
        self.assertEqual([], capabilities["queue_operations"])

        self.publish(self.passing_snapshot(revision=6))
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (int(time.time()) - 91,),
            )
            connection.commit()
        finally:
            connection.close()
        capabilities = self.client.get("/api/queue-status").get_json()["capabilities"]
        self.assertEqual([], capabilities["queue_operations"])

    def test_set_allows_passing_is_forwarded_like_the_paired_machine_choice(self):
        self.publish(self.passing_snapshot())

        missing = self.bot_operation(60, "SET_ALLOWS_PASSING")
        invalid = self.bot_operation(61, "SET_ALLOWS_PASSING", allows_passing="true")
        other_operation = self.bot_operation(62, "LEAVE_QUEUE", allows_passing=True)
        created = self.bot_operation(63, "SET_ALLOWS_PASSING", allows_passing=False)
        payloads = self.pending_command_payloads()

        self.assertEqual(400, missing.status_code)
        self.assertEqual("请选择是否允许后方的登记越过这份登记。", missing.get_json()["error"])
        self.assertEqual(400, invalid.status_code)
        self.assertEqual(400, other_operation.status_code)
        self.assertEqual("这项操作不接受 allows_passing。", other_operation.get_json()["error"])
        self.assertEqual(202, created.status_code, created.get_json())
        self.assertEqual(1, len(payloads))
        self.assertEqual("SET_ALLOWS_PASSING", payloads[0]["operation"])
        self.assertIs(False, payloads[0]["allows_passing"])
        self.assertEqual("a" * 24, payloads[0]["registration_id"])

    def test_player_account_and_management_can_set_allows_passing(self):
        self.publish(self.passing_snapshot())
        self.signed_in_account()

        switched = self.account_queue_operation(
            40, "SET_ALLOWS_PASSING", allows_passing=True
        )
        self.assertEqual(202, switched.status_code, switched.get_json())
        self.assertIs(True, self.pending_command_payloads()[0]["allows_passing"])
        self.complete_command(switched.get_json()["command_id"], "APPLIED")

        snapshot, terminal_headers = self.management_schema_eight_snapshot()
        snapshot.update(
            {
                key: value
                for key, value in self.passing_snapshot(revision=7).items()
                if key in {"machines", "private_player_contacts", "supported_queue_operations"}
            }
        )
        self.upgrade_snapshot_to_schema_v7(snapshot)
        snapshot["schema_version"] = 8
        snapshot["revision"] = 7
        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )
        self.assertEqual(204, published.status_code, published.get_json())
        managed = self.client.post(
            "/api/queue-management/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000975",
                "profile_id": self.profile_id,
                "operation": "SET_ALLOWS_PASSING",
                "allows_passing": False,
                "expected_queue_id": snapshot["queue_id"],
                "expected_registration_id": "a" * 24,
                "expected_machine_id": "A",
                "expected_position": "WAITING",
                "expected_fixed_pair_id": None,
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
                "expected_machine_configuration_revision": 1,
                "expected_machine_stable_id": snapshot["machines"]["A"]["stable_id"],
            },
            headers=self.management_headers,
        )
        self.assertEqual(202, managed.status_code, managed.get_json())
        self.assertEqual("SET_ALLOWS_PASSING", managed.get_json()["payload"]["operation"])
        self.assertIs(False, managed.get_json()["payload"]["allows_passing"])

    def test_passing_cannot_be_allowed_at_a_machine_for_one_player(self):
        snapshot = self.remote_ready_snapshot(revision=8, with_registration=True)
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        self.upgrade_snapshot_to_schema_v6(snapshot, capacities={"A": 1})
        self.publish(snapshot)

        refused = self.bot_operation(64, "SET_ALLOWS_PASSING", allows_passing=True)
        cleared = self.bot_operation(65, "SET_ALLOWS_PASSING", allows_passing=False)

        self.assertEqual(409, refused.status_code, refused.get_json())
        self.assertEqual(
            "当前机台仅能容纳一人游玩，不能设置这项选择。", refused.get_json()["error"]
        )
        self.assertEqual(202, cleared.status_code, cleared.get_json())

    def test_online_join_carries_allows_passing_for_a_registration_that_plays_alone(self):
        def join(request_number, **fields):
            return self.client.post(
                "/api/queue-online/join",
                json={
                    "request_id": f"00000000-0000-0000-0000-0000000006{request_number}",
                    "qq": "12345678",
                    "machine_id": "A",
                    **fields,
                },
            )

        snapshot = self.remote_ready_snapshot(revision=9, default_preference="ASK_EVERY_TIME")
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        self.publish(snapshot)

        open_to_join = join(10, preference="OPEN_TO_JOIN", allows_passing=True)
        invalid = join(11, preference="SOLO", allows_passing=1)
        created = join(12, preference="SOLO", allows_passing=True)
        payloads = self.pending_command_payloads()

        self.assertEqual(400, open_to_join.status_code)
        self.assertEqual(
            "只有单人游玩的登记可以允许后方的登记越过。", open_to_join.get_json()["error"]
        )
        self.assertEqual(400, invalid.status_code)
        self.assertEqual(202, created.status_code, created.get_json())
        self.assertEqual(1, len(payloads))
        self.assertEqual("SOLO", payloads[0]["preference"])
        self.assertIs(True, payloads[0]["allows_passing"])

        # A profile that always allows others to join resolves to OPEN_TO_JOIN.
        snapshot = self.remote_ready_snapshot(revision=10, default_preference="OPEN_TO_JOIN")
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        snapshot["private_player_profiles"][0].update(profile_revision=4, updated_at=960_000)
        self.complete_command(created.get_json()["command_id"], "REJECTED")
        self.publish(snapshot)
        resolved = join(13, allows_passing=True)
        self.assertEqual(409, resolved.status_code, resolved.get_json())
        self.assertEqual(
            "只有单人游玩的登记可以允许后方的登记越过。", resolved.get_json()["error"]
        )

    def test_operations_a_terminal_has_not_declared_are_refused(self):
        not_updated = "现场终端尚未更新，暂不能使用这项操作。"
        # An older terminal sends no list.
        self.publish(self.remote_ready_snapshot(revision=11, with_registration=True))

        for request_number, operation, fields in (
            (66, "SKIP_ONE_TURN", {}),
            (67, "CANCEL_SKIP_ONE_TURN", {}),
            (68, "SET_ALLOWS_PASSING", {"allows_passing": True}),
            (69, "SET_ALLOWS_PASSING", {"allows_passing": False}),
        ):
            with self.subTest(operation, **fields):
                response = self.bot_operation(request_number, operation, **fields)
                self.assertEqual(409, response.status_code, response.get_json())
                self.assertEqual(not_updated, response.get_json()["error"])
        management = self.client.post(
            "/api/queue-management/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000976",
                "profile_id": self.profile_id,
                "operation": "SKIP_ONE_TURN",
            },
            headers=self.management_headers,
        )
        self.assertEqual(409, management.status_code, management.get_json())
        self.assertEqual(not_updated, management.get_json()["error"])
        self.assertEqual([], self.pending_command_payloads())

        # Everything else keeps working as before.
        deferred = self.bot_operation(70, "DEFER_ONE_ROUND")
        self.assertEqual(202, deferred.status_code, deferred.get_json())
        self.complete_command(deferred.get_json()["command_id"], "APPLIED")

        # Joining needs a terminal that knows the choice only when it is turned on.
        self.publish(self.remote_ready_snapshot(revision=12))
        join_request = {"qq": "12345678", "machine_id": "A"}
        ticked = self.client.post(
            "/api/queue-online/join",
            json={
                **join_request,
                "request_id": "00000000-0000-0000-0000-000000000671",
                "allows_passing": True,
            },
        )
        self.assertEqual(409, ticked.status_code, ticked.get_json())
        self.assertEqual(not_updated, ticked.get_json()["error"])
        unticked = self.client.post(
            "/api/queue-online/join",
            json={**join_request, "request_id": "00000000-0000-0000-0000-000000000672"},
        )
        self.assertEqual(202, unticked.status_code, unticked.get_json())
        self.assertNotIn("allows_passing", self.pending_command_payloads()[0])

    def test_each_operation_needs_its_own_declaration(self):
        snapshot = self.passing_snapshot(revision=13)
        snapshot["supported_queue_operations"] = [
            name for name in CURRENT_TERMINAL_QUEUE_OPERATIONS if name != "SET_ALLOWS_PASSING"
        ]
        self.publish(snapshot)

        refused = self.bot_operation(71, "SET_ALLOWS_PASSING", allows_passing=False)
        skipped = self.bot_operation(72, "SKIP_ONE_TURN")

        self.assertEqual(409, refused.status_code, refused.get_json())
        self.assertEqual(
            "现场终端尚未更新，暂不能使用这项操作。", refused.get_json()["error"]
        )
        self.assertEqual(202, skipped.status_code, skipped.get_json())
        self.assertNotIn(
            "SET_ALLOWS_PASSING",
            self.client.get("/api/queue-status").get_json()["capabilities"][
                "queue_operations"
            ],
        )

    # A fixed pair may let the registrations behind pass as well, one choice for both of its
    # registrations (maintainer, 2026-11-27; docs/plans/fixed-pair-pass-plan-2026-11.md).

    def fixed_pair_passing_snapshot(
        self, revision=4, *, supported=True, pair_allows_passing=(True, True), **fields
    ):
        """
        Machine A waits as 小林, the fixed pair of 公开昵称 and 固定搭档, and 小张 in their real
        order. The pair lets others pass: 小张 passes over both of its registrations and plays
        with 小林. The registration of the signed-in profile ("a" * 24) is 公开昵称.
        """
        snapshot = self.remote_ready_snapshot(revision=revision, with_registration=True)
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        if supported:
            snapshot["fixed_pair_passing_supported"] = True
        first = self.registration("a" * 24, "公开昵称")
        second = self.registration("f" * 24, "固定搭档")
        for registration, allows_passing in zip((first, second), pair_allows_passing):
            registration.update(
                preference="OPEN_TO_JOIN", fixed_pair=True, fixed_pair_id="9" * 24
            )
            if allows_passing:
                registration["allows_passing"] = True
        front = self.registration("c" * 24, "小林")
        front["preference"] = "OPEN_TO_JOIN"
        passer = self.registration("d" * 24, "小张")
        passer["preference"] = "OPEN_TO_JOIN"
        if all(pair_allows_passing):
            passer["passing_over"] = ["a" * 24, "f" * 24]
        snapshot["machines"]["A"]["waiting_positions"] = [
            {
                "index": 1,
                "position_id": "b" * 24,
                "fixed_pair": False,
                "estimated_wait_minutes": 0,
                "registrations": [front, passer],
            },
            {
                "index": 2,
                "position_id": "e" * 24,
                "fixed_pair": True,
                "estimated_wait_minutes": 15,
                "registrations": [first, second],
            },
        ]
        snapshot["machines"]["A"]["registration_count"] = 4
        snapshot["machines"]["A"]["waiting_position_count"] = 2
        snapshot.update(fields)
        return snapshot

    def test_fixed_pair_keeps_the_passing_choice_only_when_both_registrations_carry_it(self):
        def pair(snapshot_payload):
            return snapshot_payload["machines"]["A"]["waiting_positions"][1]["registrations"]

        self.publish(self.fixed_pair_passing_snapshot(revision=20))
        public = self.client.get("/api/queue-status").get_json()
        passer = public["machines"]["A"]["waiting_positions"][0]["registrations"][1]
        self.assertEqual([True, True], [entry["allows_passing"] for entry in pair(public)])
        self.assertEqual(["a" * 24, "f" * 24], passer["passing_over"])
        self.assertIs(True, public["fixed_pair_passing_supported"])

        # The account's own queue and the Bot's list carry the choice as for one that plays
        # alone.
        self.signed_in_account()
        account = self.client.get("/api/player-account/queue").get_json()
        self.assertIs(True, account["registrations"][0]["allows_passing"])
        self.assertIs(True, account["registrations"][0]["fixed_pair"])
        bot_player = self.client.post(
            "/api/queue-bot/players", json={"qq": "12345678"}, headers=self.bot_headers
        ).get_json()["players"][0]
        self.assertIs(True, bot_player["allows_passing"])

        # One choice for the pair: a pair whose registrations disagree is shown without it.
        self.publish(
            self.fixed_pair_passing_snapshot(revision=21, pair_allows_passing=(True, False))
        )
        public = self.client.get("/api/queue-status").get_json()
        self.assertEqual([False, False], [entry["allows_passing"] for entry in pair(public)])

    def test_fixed_pair_passing_support_is_reported_where_the_operations_are(self):
        def reported(snapshot, *, mobile_session=True):
            self.publish(snapshot)
            pages = (
                self.client.get("/api/queue-status").get_json()["capabilities"][
                    "fixed_pair_passing_supported"
                ],
                self.client.get("/api/player-account/queue").get_json()["queue"][
                    "fixed_pair_passing_supported"
                ],
            )
            if not mobile_session:
                return pages
            token = self.open_mobile_session(snapshot, snapshot["revision"])
            return (
                *pages,
                self.client.get(f"/api/queue-mobile/sessions/{token}").get_json()[
                    "capabilities"
                ]["fixed_pair_passing_supported"],
            )

        self.publish(self.fixed_pair_passing_snapshot(revision=30))
        self.signed_in_account()

        self.assertEqual(
            (True, True, True), reported(self.fixed_pair_passing_snapshot(revision=31))
        )
        # An older terminal leaves the field out.
        self.assertEqual(
            (False, False, False),
            reported(self.fixed_pair_passing_snapshot(revision=32, supported=False)),
        )
        # Like queue_operations, only while remote actions are possible; the phone page
        # cannot be opened then.
        self.assertEqual(
            (False, False),
            reported(
                self.fixed_pair_passing_snapshot(revision=33, website_remote_enabled=False),
                mobile_session=False,
            ),
        )
        not_a_boolean = self.client.post(
            "/api/queue-status",
            json=self.fixed_pair_passing_snapshot(
                revision=34, fixed_pair_passing_supported="yes"
            ),
            headers=self.headers,
        )
        self.assertEqual(400, not_a_boolean.status_code)
        self.assertEqual(
            "fixed_pair_passing_supported 必须是布尔值。", not_a_boolean.get_json()["error"]
        )

    def test_fixed_pair_member_can_set_allows_passing_where_the_terminal_supports_it(self):
        self.publish(
            self.fixed_pair_passing_snapshot(revision=40, pair_allows_passing=(False, False))
        )
        self.signed_in_account()

        switched = self.account_queue_operation(41, "SET_ALLOWS_PASSING", allows_passing=True)
        payloads = self.pending_command_payloads()

        self.assertEqual(202, switched.status_code, switched.get_json())
        self.assertEqual(1, len(payloads))
        self.assertEqual("SET_ALLOWS_PASSING", payloads[0]["operation"])
        self.assertIs(True, payloads[0]["allows_passing"])
        self.assertEqual("a" * 24, payloads[0]["registration_id"])
        self.assertEqual("9" * 24, payloads[0]["expected_fixed_pair_id"])

        # Turning it off again, here through the Bot.
        self.complete_command(switched.get_json()["command_id"], "APPLIED")
        self.publish(self.fixed_pair_passing_snapshot(revision=41))
        cleared = self.bot_operation(73, "SET_ALLOWS_PASSING", allows_passing=False)
        self.assertEqual(202, cleared.status_code, cleared.get_json())
        self.assertIs(False, self.pending_command_payloads()[0]["allows_passing"])

    def test_fixed_pair_member_is_refused_where_the_terminal_does_not_support_it(self):
        # An older terminal knows SET_ALLOWS_PASSING only for a registration that plays alone.
        self.publish(
            self.fixed_pair_passing_snapshot(
                revision=42, supported=False, pair_allows_passing=(False, False)
            )
        )
        self.signed_in_account()

        by_account = self.account_queue_operation(42, "SET_ALLOWS_PASSING", allows_passing=True)
        by_bot = self.bot_operation(74, "SET_ALLOWS_PASSING", allows_passing=True)

        for response in (by_account, by_bot):
            self.assertEqual(409, response.status_code, response.get_json())
            self.assertEqual(
                "现场终端尚未更新，暂不能使用这项操作。", response.get_json()["error"]
            )
        self.assertEqual([], self.pending_command_payloads())
        # Refused, so nothing is noted about the explanation either.
        self.assertIs(False, self.terminal_profile()["passing_introduced"])

        # A registration outside a fixed pair is not affected.
        self.publish(self.passing_snapshot(revision=43))
        alone = self.account_queue_operation(43, "SET_ALLOWS_PASSING", allows_passing=True)
        self.assertEqual(202, alone.status_code, alone.get_json())

    # The explanation of letting others pass, shown the first time a profile turns a passing
    # tick box on; kept like the explanation of the two machines.

    def profile_was_shown_the_passing_explanation(self):
        return self.terminal_profile()["passing_introduced"]

    def test_passing_explanation_record_of_a_profile_stays_once_it_is_set(self):
        def upload(revision, **fields):
            response = self.client.post(
                "/api/queue-status",
                json=self.uploaded_profile_snapshot(revision, **fields),
                headers=self.headers,
            )
            return response.status_code

        def lookup():
            return self.client.post(
                "/api/queue-online/profile", json={"qq": "12345678"}
            ).get_json()["profile"]["passing_introduced"]

        self.assertEqual(204, upload(50))
        not_yet = (self.profile_was_shown_the_passing_explanation(), lookup())
        self.assertEqual(204, upload(51, passing_introduced=True))
        shown = (self.profile_was_shown_the_passing_explanation(), lookup())
        self.assertEqual(204, upload(52))
        after_upload_without_the_key = self.profile_was_shown_the_passing_explanation()
        self.assertEqual(204, upload(53, passing_introduced=False))
        after_upload_with_false = self.profile_was_shown_the_passing_explanation()
        not_a_boolean = self.client.post(
            "/api/queue-status",
            json=self.uploaded_profile_snapshot(54, passing_introduced=1),
            headers=self.headers,
        )

        self.assertEqual((False, False), not_yet)
        self.assertEqual((True, True), shown)
        self.assertIs(True, after_upload_without_the_key)
        self.assertIs(True, after_upload_with_false)
        self.assertEqual(400, not_a_boolean.status_code)
        self.assertEqual("passing_introduced 必须是布尔值。", not_a_boolean.get_json()["error"])
        # The other explanation is a record of its own.
        self.assertIs(False, self.profile_was_shown_the_explanation())

    def test_account_turning_a_passing_tick_box_on_records_the_explanation(self):
        def account_record():
            return self.client.get("/api/player-account").get_json()["account"]["profile"][
                "passing_introduced"
            ]

        # A registration that plays alone: turning the box off says nothing, turning it on does.
        self.publish(self.passing_snapshot(revision=60))
        self.signed_in_account()
        before = account_record()
        cleared = self.account_queue_operation(44, "SET_ALLOWS_PASSING", allows_passing=False)
        after_clearing = account_record()
        self.complete_command(cleared.get_json()["command_id"], "APPLIED")
        ticked = self.account_queue_operation(45, "SET_ALLOWS_PASSING", allows_passing=True)

        self.assertIs(False, before)
        self.assertEqual(202, cleared.status_code, cleared.get_json())
        self.assertIs(False, after_clearing)
        self.assertEqual(202, ticked.status_code, ticked.get_json())
        self.assertIs(True, account_record())
        self.assertIs(True, self.profile_was_shown_the_passing_explanation())
        self.assertIs(False, self.profile_was_shown_the_explanation())

    def test_fixed_pair_member_turning_the_tick_box_on_records_the_explanation(self):
        self.publish(
            self.fixed_pair_passing_snapshot(revision=61, pair_allows_passing=(False, False))
        )
        self.signed_in_account()

        ticked = self.account_queue_operation(46, "SET_ALLOWS_PASSING", allows_passing=True)

        self.assertEqual(202, ticked.status_code, ticked.get_json())
        self.assertIs(True, self.profile_was_shown_the_passing_explanation())

    def test_bot_turning_the_passing_tick_box_on_records_nothing(self):
        # The Bot shows no explanation, so its requests say nothing about one.
        self.publish(self.passing_snapshot(revision=62))

        ticked = self.bot_operation(76, "SET_ALLOWS_PASSING", allows_passing=True)

        self.assertEqual(202, ticked.status_code, ticked.get_json())
        self.complete_command(ticked.get_json()["command_id"], "APPLIED")
        self.assertIs(False, self.profile_was_shown_the_passing_explanation())

    def test_online_join_with_the_passing_tick_box_on_records_the_explanation_once_applied(self):
        # As for the two machines: an online join only names a QQ number, so only a join the
        # terminal has carried out is recorded.
        def join(request_number, allows_passing):
            return self.client.post(
                "/api/queue-online/join",
                json={
                    "request_id": f"00000000-0000-0000-0000-0000000006{request_number}",
                    "qq": "12345678",
                    "machine_id": "A",
                    "preference": "SOLO",
                    "allows_passing": allows_passing,
                },
            )

        snapshot = self.remote_ready_snapshot(revision=63, default_preference="ASK_EVERY_TIME")
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        self.publish(snapshot)

        refused = join(21, True)
        after_request = self.profile_was_shown_the_passing_explanation()
        self.complete_command(refused.get_json()["command_id"], "REJECTED")
        after_refusal = self.profile_was_shown_the_passing_explanation()
        applied = join(22, True)
        self.complete_command(applied.get_json()["command_id"], "APPLIED")

        self.assertEqual(202, refused.status_code, refused.get_json())
        self.assertIs(False, after_request)
        self.assertIs(False, after_refusal)
        self.assertEqual(202, applied.status_code, applied.get_json())
        self.assertIs(True, self.profile_was_shown_the_passing_explanation())
        self.assertIs(False, self.profile_was_shown_the_explanation())

    def test_applied_online_join_with_the_passing_tick_box_off_records_nothing(self):
        snapshot = self.remote_ready_snapshot(revision=67, default_preference="SOLO")
        snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
        self.publish(snapshot)

        applied = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000623",
                "qq": "12345678",
                "machine_id": "A",
                "allows_passing": False,
            },
        )
        self.complete_command(applied.get_json()["command_id"], "APPLIED")

        self.assertEqual(202, applied.status_code, applied.get_json())
        self.assertIs(False, self.profile_was_shown_the_passing_explanation())

    def test_mobile_submit_with_the_passing_tick_box_on_records_the_explanation(self):
        def submit(revision, session_number, request_suffix, allows_passing):
            snapshot = self.remote_ready_snapshot(revision=revision, default_preference="SOLO")
            profile_revision = revision - 60
            snapshot["private_player_profiles"][0]["profile_revision"] = profile_revision
            snapshot["supported_queue_operations"] = CURRENT_TERMINAL_QUEUE_OPERATIONS
            self.publish(snapshot)
            token = self.open_mobile_session(snapshot, session_number)
            opened = self.client.get(f"/api/queue-mobile/sessions/{token}", query_string={"remembered": self.profile_id}).get_json()
            submitted = self.client.post(
                f"/api/queue-mobile/sessions/{token}/submit",
                json={
                    "request_id": f"00000000-0000-0000-0000-000000000{request_suffix}",
                    "profile_id": self.profile_id,
                    "expected_profile_revision": profile_revision,
                    "allows_passing": allows_passing,
                },
            )
            return opened, submitted

        opened, unticked = submit(64, 74, "874", False)
        self.assertIs(False, opened["profiles"][0]["passing_introduced"])
        self.assertEqual(202, unticked.status_code, unticked.get_json())
        self.assertIs(False, self.profile_was_shown_the_passing_explanation())
        self.complete_command(unticked.get_json()["command_id"], "REJECTED")

        _, ticked = submit(65, 75, "875", True)
        self.assertEqual(202, ticked.status_code, ticked.get_json())
        self.assertIs(True, self.profile_was_shown_the_passing_explanation())
        reopened, _ = submit(66, 76, "876", False)
        self.assertIs(True, reopened["profiles"][0]["passing_introduced"])

    def test_management_app_may_postpone_despite_the_player_limits(self):
        snapshot, terminal_headers = self.management_schema_eight_snapshot(
            with_registration=True
        )
        registration = snapshot["machines"]["A"]["waiting_positions"][0]["registrations"][0]
        registration.update(defer_one_round_used=True, online_registration_not_played=True)
        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )
        self.assertEqual(204, published.status_code, published.get_json())

        by_profile = self.client.post(
            "/api/queue-management/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000990",
                "profile_id": self.profile_id,
                "operation": "DEFER_ONE_ROUND",
                "expected_queue_id": snapshot["queue_id"],
                "expected_registration_id": registration["registration_id"],
                "expected_machine_id": "A",
                "expected_position": "WAITING",
                "expected_fixed_pair_id": None,
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
                "expected_machine_configuration_revision": 1,
                "expected_machine_stable_id": snapshot["machines"]["A"]["stable_id"],
            },
            headers=self.management_headers,
        )
        by_registration = self.client.post(
            "/api/queue-management/terminal-actions",
            json=self.management_terminal_action_body(
                snapshot,
                30,
                action="SKIP_ONE_TURN",
                registration_ids=[registration["registration_id"]],
            ),
            headers=self.management_headers,
        )

        self.assertEqual(202, by_profile.status_code, by_profile.get_json())
        self.assertEqual("DEFER_ONE_ROUND", by_profile.get_json()["payload"]["operation"])
        self.assertEqual(202, by_registration.status_code, by_registration.get_json())
        self.assertEqual("SKIP_ONE_TURN", by_registration.get_json()["payload"]["action"])

    def test_management_cannot_skip_one_turn_for_the_playing_position(self):
        snapshot, terminal_headers = self.management_schema_eight_snapshot(
            with_registration=True
        )
        machine = snapshot["machines"]["A"]
        registration = machine["waiting_positions"][0]["registrations"][0]
        machine["playing"] = [registration]
        machine["playing_started_at"] = 900_000
        machine["waiting_positions"] = []
        machine["waiting_position_count"] = 0
        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )
        self.assertEqual(204, published.status_code, published.get_json())

        by_registration = self.client.post(
            "/api/queue-management/terminal-actions",
            json=self.management_terminal_action_body(
                snapshot,
                31,
                action="SKIP_ONE_TURN",
                registration_ids=[registration["registration_id"]],
            ),
            headers=self.management_headers,
        )

        self.assertEqual(409, by_registration.status_code, by_registration.get_json())
        self.assertEqual(
            "处于游玩位置的登记不能轮空一次，请先在现场终端撤回至等待顺序。",
            by_registration.get_json()["error"],
        )

    def test_fixed_pair_cancel_temporary_leave_is_forwarded_for_terminal_validation(self):
        snapshot = self.remote_ready_snapshot()
        first = self.registration("a" * 24, "公开昵称")
        second = self.registration("c" * 24, "固定搭档")
        for registration in (first, second):
            registration.update(
                preference="OPEN_TO_JOIN",
                fixed_pair=True,
                fixed_pair_id="f" * 24,
            )
        snapshot["machines"]["A"]["waiting_positions"] = [
            {
                "index": 1,
                "position_id": "b" * 24,
                "fixed_pair": True,
                "estimated_wait_minutes": 0,
                "registrations": [first, second],
            }
        ]
        snapshot["machines"]["A"]["registration_count"] = 2
        snapshot["machines"]["A"]["waiting_position_count"] = 1
        snapshot["private_player_contacts"] = [
            {
                "registration_id": first["registration_id"],
                "profile_id": self.profile_id,
                "qq_number": "12345678",
            }
        ]
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        players = self.client.post(
            "/api/queue-bot/players",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()["players"]
        self.assertEqual("f" * 24, players[0]["fixed_pair_id"])

        changed_pair = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000423",
                "actor_qq": "12345678",
                "operation": "LEAVE_QUEUE",
                "expected_queue_id": snapshot["queue_id"],
                "expected_registration_id": first["registration_id"],
                "expected_machine_id": "A",
                "expected_position": "WAITING",
                "expected_fixed_pair_id": "e" * 24,
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
            },
            headers=self.bot_headers,
        )
        self.assertEqual(409, changed_pair.status_code)
        self.assertIn("登记状态已经变化", changed_pair.get_json()["error"])

        response = self.client.post(
            "/api/queue-bot/queue-commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000424",
                "actor_qq": "12345678",
                "operation": "CANCEL_TEMPORARY_LEAVE",
            },
            headers=self.bot_headers,
        )

        self.assertEqual(202, response.status_code)
        command = response.get_json()
        self.assertEqual("CANCEL_TEMPORARY_LEAVE", command["payload"]["operation"])
        self.assertEqual(first["registration_id"], command["payload"]["registration_id"])
        self.assertEqual("WAITING", command["payload"]["expected_position"])
        self.assertEqual("f" * 24, command["payload"]["expected_fixed_pair_id"])
        self.assertEqual("NONE", command["payload"]["expected_absence_status"])
        self.assertEqual(
            0, command["payload"]["expected_temporary_away_skipped_turns"]
        )
        self.assertFalse(command["payload"]["expected_pending_check_in"])

    def test_disabling_onebot_does_not_reject_a_pending_website_join(self):
        enabled = self.remote_ready_snapshot(revision=4)
        self.client.post("/api/queue-status", json=enabled, headers=self.headers)
        command_id = "00000000-0000-0000-0000-000000000406"
        created = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": command_id,
                "qq": "12345678",
                "machine_id": "A",
            },
        )

        disabled = self.remote_ready_snapshot(revision=5)
        disabled["onebot_sync_enabled"] = False
        published = self.client.post(
            "/api/queue-status", json=disabled, headers=self.headers
        )
        pending = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]

        self.assertEqual(202, created.status_code)
        self.assertEqual(204, published.status_code)
        self.assertEqual([command_id], [item["command_id"] for item in pending])

    def test_disabling_server_sync_rejects_only_unclaimed_website_work(self):
        enabled = self.remote_ready_snapshot(revision=6)
        second_profile = copy.deepcopy(enabled["private_player_profiles"][0])
        second_profile.update(
            profile_id="00000000-0000-0000-0000-000000000902",
            nickname="第二名玩家",
            qq_number="87654321",
        )
        enabled["private_player_profiles"].append(second_profile)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=enabled, headers=self.headers
            ).status_code,
        )

        website_command_id = "00000000-0000-0000-0000-000000000461"
        website_command = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": website_command_id,
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        bot_command_id = "00000000-0000-0000-0000-000000000462"
        bot_command = self.client.patch(
            "/api/queue-bot/profiles/00000000-0000-0000-0000-000000000902",
            json={
                "request_id": bot_command_id,
                "actor_qq": "87654321",
                "nickname": "第二名玩家新昵称",
            },
            headers=self.bot_headers,
        )
        session_id = "00000000-0000-0000-0000-000000000463"
        mobile_session = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": session_id,
                "queue_id": enabled["queue_id"],
                "machine_id": "B",
            },
            headers=self.headers,
        )
        self.assertEqual(202, website_command.status_code)
        self.assertEqual(202, bot_command.status_code)
        self.assertEqual(201, mobile_session.status_code)

        disabled = copy.deepcopy(enabled)
        disabled["revision"] += 1
        disabled["website_remote_enabled"] = False
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=disabled, headers=self.headers
            ).status_code,
        )
        website_result = self.client.get(
            f"/api/queue-online/commands/{website_command_id}"
        ).get_json()
        bot_result = self.client.get(
            f"/api/queue-bot/commands/{bot_command_id}", headers=self.bot_headers
        ).get_json()
        invalidated = self.client.get(
            f"/api/queue-mobile/sessions/{mobile_session.get_json()['session_token']}"
        )
        invalidated_result = self.client.get(
            f"/api/queue-mobile/sessions/{mobile_session.get_json()['session_token']}/result"
        )

        self.assertEqual("REJECTED", website_result["status"])
        self.assertEqual("SYNC_DISABLED", website_result["result_source"])
        self.assertEqual("PENDING", bot_result["status"])
        self.assertEqual(409, invalidated.status_code)
        self.assertEqual("SESSION_INVALIDATED", invalidated.get_json()["code"])
        self.assertEqual(409, invalidated_result.status_code)
        self.assertEqual("SESSION_INVALIDATED", invalidated_result.get_json()["code"])

        reopened = copy.deepcopy(disabled)
        reopened["revision"] += 1
        reopened["website_remote_enabled"] = True
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=reopened, headers=self.headers
            ).status_code,
        )
        still_invalid = self.client.get(
            f"/api/queue-mobile/sessions/{mobile_session.get_json()['session_token']}"
        )
        pending = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        self.assertEqual(409, still_invalid.status_code)
        self.assertEqual([bot_command_id], [item["command_id"] for item in pending])

    def test_disabling_server_sync_leaves_a_claimed_command_to_terminal_result(self):
        enabled = self.remote_ready_snapshot(revision=8)
        self.client.post("/api/queue-status", json=enabled, headers=self.headers)
        command_id = "00000000-0000-0000-0000-000000000464"
        created = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": command_id,
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        claimed = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        self.assertEqual(202, created.status_code)
        self.assertEqual([command_id], [item["command_id"] for item in claimed])

        disabled = copy.deepcopy(enabled)
        disabled["revision"] += 1
        disabled["website_remote_enabled"] = False
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=disabled, headers=self.headers
            ).status_code,
        )
        pending = self.client.get(
            f"/api/queue-online/commands/{command_id}"
        ).get_json()
        completed = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={
                "status": "REJECTED",
                "detail": "与服务端同步已关闭，这次操作没有执行。",
            },
            headers=self.headers,
        ).get_json()

        self.assertEqual("PENDING", pending["status"])
        self.assertEqual("REJECTED", completed["status"])
        self.assertEqual("TERMINAL", completed["result_source"])

    def test_rejects_pending_online_registration_in_playing_position(self):
        snapshot = self.remote_ready_snapshot(with_registration=True, pending_check_in=True)
        registration = snapshot["machines"]["A"]["waiting_positions"][0][
            "registrations"
        ][0]
        snapshot["machines"]["A"]["playing"] = [registration]
        snapshot["machines"]["A"]["playing_started_at"] = 900_000
        snapshot["machines"]["A"]["waiting_positions"] = []

        response = self.client.post(
            "/api/queue-status", json=snapshot, headers=self.headers
        )

        self.assertEqual(400, response.status_code)
        self.assertIn("待签到登记不能处于游玩位置", response.get_json()["error"])

    def test_profile_and_queue_commands_for_the_same_player_cannot_overlap(self):
        snapshot = self.remote_ready_snapshot()
        self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        queue_command = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000407",
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        profile_command = self.client.patch(
            f"/api/queue-bot/profiles/{self.profile_id}",
            json={
                "request_id": "00000000-0000-0000-0000-000000000408",
                "actor_qq": "12345678",
                "nickname": "不应并发更新",
            },
            headers=self.bot_headers,
        )

        self.assertEqual(202, queue_command.status_code)
        self.assertEqual(409, profile_command.status_code)
        self.assertEqual(
            "已有一项操作正在等待终端处理。",
            profile_command.get_json()["error"],
        )

    def test_version_status_uses_real_reports_for_all_three_clients(self):
        snapshot = self.snapshot()
        snapshot["terminal"]["app_version"] = "0.10.0"
        with patch("app.time.time", return_value=1_234):
            published = self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            )
            identity = self.client.post(
                "/api/queue-bot/identity",
                json={
                    "bot_qq": "87654321",
                    "bot_version": "0.4.0",
                    "website_version": "v0.13.2",
                },
                headers=self.bot_headers,
            )
            versions = self.client.get("/api/queue-versions")

        self.assertEqual(204, published.status_code)
        self.assertEqual(200, identity.status_code)
        self.assertEqual("0.13.2", identity.get_json()["website_version"])
        self.assertEqual(200, versions.status_code)
        payload = versions.get_json()
        self.assertEqual(1_234_000, payload["checked_at"])
        self.assertNotIn("bot_qq", payload)
        self.assertEqual(
            {
                "name": "现场终端",
                "current_version": "0.10.0",
                "latest_version": "1.0.1",
                "status": "UPDATE_AVAILABLE",
                "updated_at": 1_234_000,
            },
            payload["components"]["terminal"],
        )
        self.assertEqual(
            "1.0.0", payload["components"]["website"]["latest_version"]
        )
        self.assertEqual(
            "UPDATE_AVAILABLE", payload["components"]["website"]["status"]
        )
        self.assertEqual("LATEST", payload["components"]["bot"]["status"])

    def test_version_status_is_unknown_without_reports_or_valid_release_config(self):
        self.app.config["LATEST_TERMINAL_VERSION"] = "not-a-version"

        response = self.client.get("/api/queue-versions")

        self.assertEqual(200, response.status_code)
        components = response.get_json()["components"]
        self.assertEqual(
            {
                "name": "现场终端",
                "current_version": None,
                "latest_version": None,
                "status": "UNKNOWN",
                "updated_at": None,
            },
            components["terminal"],
        )
        self.assertEqual("UNKNOWN", components["website"]["status"])
        self.assertEqual("UNKNOWN", components["bot"]["status"])

    def test_version_status_compares_prereleases_and_versions_ahead(self):
        self.app.config["LATEST_BOT_VERSION"] = "0.3.12"
        self.app.config["LATEST_WEBSITE_VERSION"] = "0.10.2"
        identity = self.client.post(
            "/api/queue-bot/identity",
            json={
                "bot_qq": "87654321",
                "bot_version": "0.3.13-beta.1",
                "website_version": "0.10.2-beta.2",
            },
            headers=self.bot_headers,
        )

        self.assertEqual(200, identity.status_code)
        components = self.client.get("/api/queue-versions").get_json()["components"]
        self.assertEqual("AHEAD", components["bot"]["status"])
        self.assertEqual("UPDATE_AVAILABLE", components["website"]["status"])

    # --- /api/versions (docs/plans/version-api-plan.md) ---

    def write_site_version(self, version):
        site = Path(self.app.config["SITE_ROOT"])
        site.mkdir(parents=True, exist_ok=True)
        (site / "queue-client-version.json").write_text(
            json.dumps({"version": version}), encoding="utf-8"
        )

    def test_versions_shows_the_player_app_package_the_venue_offers(self):
        self.enable_release_check(
            {
                "mobile": {"version": "1.1.1", "build": 4},
                "server": {"version": SERVER_VERSION},
            }
        )
        _, without_package = self.versions()
        Path(self.app.config["MOBILE_UPDATE_MANIFEST"]).write_text(
            json.dumps(
                {
                    "versionCode": 3,
                    "versionName": "1.1.0",
                    "tag": "v1.1.0",
                    "asset": "maimai-Q-1.1.0-3-mobile.apk",
                    "sha256": "0" * 64,
                }
            ),
            encoding="utf-8",
        )
        _, with_package = self.versions()

        self.assertEqual("UNAVAILABLE", without_package["mobile"]["status"])
        self.assertFalse(without_package["mobile"]["available"])
        self.assertEqual(MOBILE_NOT_OFFERED_NOTICE, without_package["mobile"]["notice"])
        mobile = with_package["mobile"]
        self.assertEqual("PROJECT_UPDATE", mobile["status"])
        self.assertEqual({"version": "1.1.0", "build": 3}, mobile["offered"])
        self.assertEqual({"version": "1.1.0", "build": 3}, mobile["current"])
        self.assertEqual("1.1.1", mobile["published"]["version"])

    def write_terminal_manifest(self, version, build):
        Path(self.app.config["TERMINAL_UPDATE_MANIFEST"]).write_text(
            json.dumps(
                {
                    "versionCode": build,
                    "versionName": version,
                    "tag": f"v{version}",
                    "asset": f"maimai-Q-{version}-{build}-terminal.apk",
                    "sha256": "0" * 64,
                }
            ),
            encoding="utf-8",
        )

    def publish_terminal(self, version, build=None):
        snapshot = self.snapshot()
        snapshot["terminal"]["app_version"] = version
        if build is not None:
            snapshot["terminal"]["app_build"] = build
        response = self.client.post("/api/queue-status", json=snapshot, headers=self.headers)
        self.assertEqual(204, response.status_code)

    def enable_release_check(self, components, tag="v1.0.2"):
        calls = []

        def fetcher(repository):
            calls.append(repository)
            if isinstance(components, Exception):
                raise components
            return {"tag": tag, "components": components}

        self.app.config["RELEASE_CHECK_ENABLED"] = True
        self.app.config["RELEASE_FETCHER"] = fetcher
        return calls

    def versions(self):
        response = self.client.get("/api/versions")
        self.assertEqual(200, response.status_code)
        self.assertEqual("no-store, max-age=0", response.headers["Cache-Control"])
        payload = response.get_json()
        return payload, {component["key"]: component for component in payload["components"]}

    def test_versions_lists_five_components_in_order_with_their_names(self):
        self.publish_terminal("1.0.1", 75)
        self.write_terminal_manifest("1.0.1", 75)
        self.write_site_version("1.0.1")
        self.enable_release_check(
            {
                "terminal": {"version": "1.0.2", "build": 76},
                "server": {"version": SERVER_VERSION},
                "website": {"version": "1.0.2"},
            }
        )

        with patch("app.time.time", return_value=5_000):
            payload, components = self.versions()

        self.assertEqual(
            ["terminal", "mobile", "server", "website", "bot"],
            [component["key"] for component in payload["components"]],
        )
        self.assertEqual(
            ["现场终端", "移动端", "服务端", "网页端", "QQ Bot"],
            [component["name"] for component in payload["components"]],
        )
        self.assertEqual(
            {"enabled": True, "release": "v1.0.2", "checked_at": 5_000_000, "failed": False},
            payload["published"],
        )
        terminal = components["terminal"]
        self.assertEqual("PROJECT_UPDATE", terminal["status"])
        self.assertEqual(TERMINAL_UPDATE_NOT_OFFERED_NOTICE, terminal["notice"])
        self.assertEqual("1.0.1", terminal["current"]["version"])
        self.assertEqual(75, terminal["current"]["build"])
        self.assertEqual({"version": "1.0.1", "build": 75}, terminal["offered"])
        self.assertEqual({"version": "1.0.2", "build": 76}, terminal["published"])
        self.assertEqual("LATEST", components["server"]["status"])
        self.assertEqual({"version": SERVER_VERSION}, components["server"]["current"])
        self.assertEqual("PROJECT_UPDATE", components["website"]["status"])
        self.assertEqual({"version": "1.0.1"}, components["website"]["current"])
        self.assertNotIn("notice", components["website"])
        bot = components["bot"]
        self.assertEqual(
            {"available": False, "status": "UNAVAILABLE", "notice": BOT_UNAVAILABLE_NOTICE},
            {key: bot[key] for key in ("available", "status", "notice")},
        )
        self.assertIsNone(bot["current"])

    def test_versions_terminal_has_an_update_when_the_venue_offers_a_newer_build(self):
        self.publish_terminal("1.0.1", 75)
        self.write_terminal_manifest("1.0.2", 76)
        self.enable_release_check({"terminal": {"version": "1.0.2", "build": 76}})

        _, components = self.versions()

        self.assertEqual("UPDATE_AVAILABLE", components["terminal"]["status"])
        self.assertEqual(TERMINAL_UPDATE_OFFERED_NOTICE, components["terminal"]["notice"])

    def test_versions_terminal_builds_tell_apart_one_version(self):
        # The update check compares build numbers; so does this list.
        self.publish_terminal("1.0.1", 74)
        self.write_terminal_manifest("1.0.1", 75)
        self.enable_release_check({"terminal": {"version": "1.0.1", "build": 75}})

        _, components = self.versions()
        self.assertEqual("UPDATE_AVAILABLE", components["terminal"]["status"])

        self.publish_terminal("1.0.1", 75)
        _, components = self.versions()
        self.assertEqual("LATEST", components["terminal"]["status"])
        self.assertNotIn("notice", components["terminal"])

    def test_versions_without_a_release_check_leave_comparisons_unknown(self):
        self.publish_terminal("1.0.1", 75)
        self.write_site_version("1.0.1")

        payload, components = self.versions()

        self.assertEqual(
            {"enabled": False, "release": None, "checked_at": None, "failed": False},
            payload["published"],
        )
        for key in ("terminal", "server", "website"):
            self.assertEqual("UNKNOWN", components[key]["status"])
            self.assertIsNone(components[key]["published"])
        self.assertEqual({"version": "1.0.1"}, components["website"]["current"])

    def test_versions_older_terminal_without_build_compares_versions(self):
        self.publish_terminal("1.0.0")
        self.enable_release_check({"terminal": {"version": "1.0.1", "build": 75}})

        _, components = self.versions()

        self.assertNotIn("build", components["terminal"]["current"])
        self.assertEqual("PROJECT_UPDATE", components["terminal"]["status"])

    def test_versions_ask_github_once_per_interval(self):
        calls = self.enable_release_check({"server": {"version": SERVER_VERSION}})

        with patch("app.time.time", return_value=1_000):
            self.versions()
            self.versions()
        with patch("app.time.time", return_value=1_000 + 21_599):
            self.versions()
        self.assertEqual(1, len(calls))
        with patch("app.time.time", return_value=1_000 + 21_600):
            payload, _ = self.versions()
        self.assertEqual(2, len(calls))
        self.assertEqual(22_600_000, payload["published"]["checked_at"])

    def test_versions_failed_release_check_keeps_the_last_answer_and_retries_later(self):
        calls = self.enable_release_check({"server": {"version": "99.0.0"}})
        with patch("app.time.time", return_value=1_000):
            self.versions()
        self.app.config["RELEASE_FETCHER"] = lambda repository: calls.append(repository) or (
            _ for _ in ()
        ).throw(OSError("timed out"))

        with patch("app.time.time", return_value=1_000 + 21_600):
            payload, components = self.versions()
        self.assertTrue(payload["published"]["failed"])
        self.assertEqual(1_000_000, payload["published"]["checked_at"])
        self.assertEqual("PROJECT_UPDATE", components["server"]["status"])

        with patch("app.time.time", return_value=1_000 + 21_600 + 599):
            self.versions()
        self.assertEqual(2, len(calls))
        with patch("app.time.time", return_value=1_000 + 21_600 + 600):
            self.versions()
        self.assertEqual(3, len(calls))

    def test_versions_check_again_soon_while_the_venue_is_ahead_of_the_release(self):
        # The venue is deployed before the release is published: until GitHub has it, the next
        # request asks again, at most once a minute (maintainer, 2026-11-28: “立刻查询”).
        self.write_site_version(SERVER_VERSION)
        calls = self.enable_release_check({"server": {"version": "1.0.0"}, "website": {"version": "1.0.0"}},
                                          tag="v1.0.0")
        with patch("app.time.time", return_value=1_000):
            _, components = self.versions()
        self.assertEqual("AHEAD", components["server"]["status"])
        self.assertEqual(1, len(calls))
        with patch("app.time.time", return_value=1_000 + 59):
            self.versions()
        self.assertEqual(1, len(calls))
        with patch("app.time.time", return_value=1_000 + 60):
            self.versions()
        self.assertEqual(2, len(calls))

        self.enable_release_check(
            {"server": {"version": SERVER_VERSION}, "website": {"version": SERVER_VERSION}},
            tag="v" + SERVER_VERSION,
        )
        self.app.config["RELEASE_FETCHER"] = (lambda fetch: lambda repository: calls.append(repository) or fetch(repository))(
            self.app.config["RELEASE_FETCHER"]
        )
        with patch("app.time.time", return_value=1_000 + 120):
            _, components = self.versions()
        self.assertEqual(3, len(calls))
        self.assertEqual("LATEST", components["server"]["status"])
        self.assertEqual("LATEST", components["website"]["status"])
        # Caught up: back to the full interval.
        with patch("app.time.time", return_value=1_000 + 120 + 21_599):
            self.versions()
        self.assertEqual(3, len(calls))
        with patch("app.time.time", return_value=1_000 + 120 + 21_600):
            self.versions()
        self.assertEqual(4, len(calls))

    def test_versions_an_offered_terminal_ahead_of_the_release_also_checks_again_soon(self):
        self.write_terminal_manifest("1.0.2", 76)
        calls = self.enable_release_check({"terminal": {"version": "1.0.2", "build": 75}})
        with patch("app.time.time", return_value=1_000):
            self.versions()
        with patch("app.time.time", return_value=1_060):
            self.versions()
        self.assertEqual(2, len(calls))

    def test_versions_first_failed_release_check_reports_nothing_published(self):
        self.enable_release_check(OSError("timed out"))

        payload, components = self.versions()

        self.assertEqual(
            {"enabled": True, "release": None, "checked_at": None, "failed": True},
            payload["published"],
        )
        self.assertEqual("UNKNOWN", components["server"]["status"])

    def test_versions_ignore_an_invalid_repository(self):
        calls = self.enable_release_check({"server": {"version": SERVER_VERSION}})
        self.app.config["RELEASE_REPOSITORY"] = "https://github.com/someone/else"

        payload, _ = self.versions()

        self.assertEqual([], calls)
        self.assertFalse(payload["published"]["enabled"])

    def test_versions_report_the_bot_when_it_is_available(self):
        self.app.config["BOT_AVAILABLE"] = True
        self.enable_release_check({"bot": {"version": "0.5.0"}})
        identity = self.client.post(
            "/api/queue-bot/identity",
            json={"bot_qq": "87654321", "bot_version": "0.4.0"},
            headers=self.bot_headers,
        )
        self.assertEqual(200, identity.status_code)

        _, components = self.versions()

        self.assertTrue(components["bot"]["available"])
        self.assertEqual("0.4.0", components["bot"]["current"]["version"])
        self.assertEqual("PROJECT_UPDATE", components["bot"]["status"])
        self.assertNotIn("notice", components["bot"])

    def test_snapshot_rejects_an_invalid_terminal_build(self):
        snapshot = self.snapshot()
        snapshot["terminal"]["app_build"] = "75"

        response = self.client.post("/api/queue-status", json=snapshot, headers=self.headers)

        self.assertEqual(400, response.status_code)

    def test_legacy_versions_prefer_what_the_venue_has_deployed(self):
        self.write_terminal_manifest("1.0.1", 75)
        self.write_site_version("1.0.1")
        self.app.config["LATEST_TERMINAL_VERSION"] = "0.13.6"
        self.app.config["LATEST_WEBSITE_VERSION"] = "0.13.4"

        components = self.client.get("/api/queue-versions").get_json()["components"]

        self.assertEqual("1.0.1", components["terminal"]["latest_version"])
        self.assertEqual("1.0.1", components["website"]["current_version"])
        self.assertEqual("1.0.1", components["website"]["latest_version"])
        self.assertEqual("LATEST", components["website"]["status"])

    def test_fetch_published_release_reads_release_json_or_falls_back_to_the_tag(self):
        release = {
            "tag_name": "v1.0.2",
            "assets": [
                {"name": "maimai-Q-1.0.2-76-terminal.apk", "url": "https://api.github.com/x/1"},
                {"name": "release.json", "url": "https://api.github.com/repos/o/r/releases/assets/2"},
            ],
        }
        manifest = {
            "components": {
                "terminal": {"version": "1.0.2", "build": 76},
                "server": {"version": "1.0.2"},
                "website": {"version": "v1.0.2"},
                "bot": {"version": "not a version"},
            }
        }
        requested = []

        def fake_read(url, headers, max_bytes):
            requested.append((url, headers["Accept"]))
            return json.dumps(release if url.endswith("/latest") else manifest).encode()

        with patch("app.read_url_bytes", side_effect=fake_read):
            result = fetch_published_release("o/r")

        self.assertEqual(
            [
                ("https://api.github.com/repos/o/r/releases/latest", "application/vnd.github+json"),
                ("https://api.github.com/repos/o/r/releases/assets/2", "application/octet-stream"),
            ],
            requested,
        )
        self.assertEqual("v1.0.2", result["tag"])
        self.assertEqual(
            {
                "terminal": {"version": "1.0.2", "build": 76},
                "server": {"version": "1.0.2"},
                "website": {"version": "1.0.2"},
            },
            result["components"],
        )

        release["assets"] = []
        with patch("app.read_url_bytes", side_effect=fake_read):
            result = fetch_published_release("o/r")
        self.assertEqual(
            {key: {"version": "1.0.2"} for key in ("terminal", "server", "website")},
            result["components"],
        )

    def test_legacy_bot_heartbeat_clears_stale_bot_version_but_preserves_site_report(self):
        with patch("app.time.time", return_value=100):
            first = self.client.post(
                "/api/queue-bot/identity",
                json={
                    "bot_qq": "87654321",
                    "bot_version": "0.3.12",
                    "website_version": "0.10.1",
                },
                headers=self.bot_headers,
            )
        with patch("app.time.time", return_value=200):
            legacy = self.client.post(
                "/api/queue-bot/identity",
                json={"bot_qq": "87654321"},
                headers=self.bot_headers,
            )

        self.assertEqual(200, first.status_code)
        self.assertEqual(200, legacy.status_code)
        payload = legacy.get_json()
        self.assertIsNone(payload["bot_version"])
        self.assertIsNone(payload["bot_version_updated_at"])
        self.assertEqual("0.10.1", payload["website_version"])
        self.assertEqual(100_000, payload["website_version_updated_at"])
        self.assertEqual(200_000, payload["updated_at"])

    def test_bot_identity_rejects_invalid_or_unknown_version_fields(self):
        invalid_version = self.client.post(
            "/api/queue-bot/identity",
            json={"bot_qq": "87654321", "bot_version": "0.3"},
            headers=self.bot_headers,
        )
        invalid_prerelease = self.client.post(
            "/api/queue-bot/identity",
            json={"bot_qq": "87654321", "website_version": "0.10.1-beta.01"},
            headers=self.bot_headers,
        )
        unknown_field = self.client.post(
            "/api/queue-bot/identity",
            json={"bot_qq": "87654321", "version": "0.3.12"},
            headers=self.bot_headers,
        )

        self.assertEqual(400, invalid_version.status_code)
        self.assertIn("有效的语义版本号", invalid_version.get_json()["error"])
        self.assertEqual(400, invalid_prerelease.status_code)
        self.assertEqual(400, unknown_field.status_code)

    def test_bot_identity_and_mobile_registration_session_are_private_and_one_time(self):
        snapshot = self.remote_ready_snapshot(revision=20)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        identity = self.client.post(
            "/api/queue-bot/identity",
            json={"bot_qq": "87654321"},
            headers=self.bot_headers,
        )
        self.assertEqual(200, identity.status_code)

        session_id = "00000000-0000-0000-0000-000000000820"
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": session_id,
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        )
        self.assertEqual(201, created.status_code)
        token = created.get_json()["session_token"]
        registration_url = created.get_json()["registration_url"]
        self.assertIn("/queue-status?mobile_registration=", registration_url)
        self.assertNotIn("abcccc.top", registration_url)

        opened = self.client.get(f"/api/queue-mobile/sessions/{token}", query_string={"remembered": self.profile_id})
        self.assertEqual(200, opened.status_code)
        opened_payload = opened.get_json()
        self.assertEqual("87654321", opened_payload["bot_qq"])
        self.assertEqual(1, len(opened_payload["profiles"]))
        self.assertIsNone(opened_payload["profiles"][0]["qq_number"])
        self.assertTrue(opened_payload["profiles"][0]["qq_present"])
        self.assertFalse(opened_payload["profiles"][0]["qq_public"])

        command_id = "00000000-0000-0000-0000-000000000821"
        submission = {
            "request_id": command_id,
            "profile_id": self.profile_id,
            "expected_profile_revision": 3,
        }
        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json=submission,
        )
        self.assertEqual(202, submitted.status_code)
        repeated = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json=submission,
        )
        self.assertEqual(200, repeated.status_code)
        self.assertEqual(command_id, repeated.get_json()["command_id"])
        self.assertEqual("PENDING", repeated.get_json()["status"])
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        command = next(value for value in commands if value["command_id"] == command_id)
        self.assertEqual("MOBILE_DEVICE_REGISTRATION", command["type"])
        self.assertEqual("MOBILE_DEVICE", command["payload"]["operation_source"])
        self.assertNotIn("online_registration_pending_check_in", command["payload"])

        completed = self.client.post(
            f"/api/queue-terminal/commands/{command_id}/result",
            json={"status": "APPLIED", "detail": "已通过移动设备加入排队。"},
            headers=self.headers,
        )
        self.assertEqual(200, completed.status_code)
        result = self.client.get(
            f"/api/queue-mobile/sessions/{token}/result"
        ).get_json()
        self.assertEqual("APPLIED", result["status"])
        self.assertEqual(self.profile_id, result["profile_id"])

        reused = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000822",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )
        self.assertEqual(409, reused.status_code)

    def test_mobile_profile_search_skips_a_legacy_profile_without_public_id(self):
        snapshot = self.remote_ready_snapshot(revision=20)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000824",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        )
        self.assertEqual(201, created.status_code)
        token = created.get_json()["session_token"]

        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE player_profile SET public_player_id = NULL WHERE profile_id = ?",
                (self.profile_id,),
            )
            connection.commit()
        finally:
            connection.close()

        searched = self.client.get(
            f"/api/queue-mobile/sessions/{token}?q=999999"
        )
        self.assertEqual(200, searched.status_code)
        self.assertEqual([], searched.get_json()["profiles"])

    def test_mobile_registration_allows_rejoining_after_the_previous_registration_left(self):
        active_snapshot = self.remote_ready_snapshot(revision=20, with_registration=True)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=active_snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000823",
                "queue_id": active_snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        token = created["session_token"]
        submission = {
            "request_id": "00000000-0000-0000-0000-000000000824",
            "profile_id": self.profile_id,
            "expected_profile_revision": 3,
        }

        while_active = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit", json=submission
        )
        self.assertEqual(409, while_active.status_code)
        self.assertEqual(
            "这名玩家已经有一份正在排队的登记。",
            while_active.get_json()["error"],
        )
        self.assertEqual(
            "PLAYER_ALREADY_REGISTERED",
            while_active.get_json()["code"],
        )

        departed_snapshot = self.remote_ready_snapshot(revision=21)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=departed_snapshot, headers=self.headers
            ).status_code,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            retained_contact_count = connection.execute(
                "SELECT COUNT(*) FROM queue_private_contact WHERE queue_id = ?",
                (active_snapshot["queue_id"],),
            ).fetchone()[0]
        finally:
            connection.close()

        after_departure = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit", json=submission
        )
        self.assertEqual(1, retained_contact_count)
        self.assertEqual(202, after_departure.status_code)

    def test_mobile_registration_requires_explicit_completion_for_legacy_profiles(self):
        snapshot = self.remote_ready_snapshot(revision=21)
        legacy_profile = snapshot["private_player_profiles"][0]
        legacy_profile.update(
            setup_version=0,
            notification_enabled=True,
            notify_queue_changes=False,
            notify_playing_position=True,
            notify_online_check_in=False,
            notify_absence=True,
            notify_machine_status=True,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000830",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        token = created["session_token"]
        opened_profile = self.client.get(
            f"/api/queue-mobile/sessions/{token}", query_string={"remembered": self.profile_id}
        ).get_json()["profiles"][0]
        # The four kinds as the older switches were chosen: 登记变动 is on because one of the two
        # it took the place of was, and the older switches say the same.
        self.assertTrue(opened_profile["notify_turn"])
        self.assertFalse(opened_profile["notify_check_in"])
        self.assertTrue(opened_profile["notify_registration"])
        self.assertTrue(opened_profile["notify_venue"])
        self.assertTrue(opened_profile["notify_queue_changes"])
        self.assertTrue(opened_profile["notify_playing_position"])
        self.assertFalse(opened_profile["notify_online_check_in"])
        self.assertTrue(opened_profile["notify_absence"])
        self.assertTrue(opened_profile["notify_machine_status"])

        missing_completion = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000831",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )
        self.assertEqual(400, missing_completion.status_code)

        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000832",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
                "profile_completion": {
                    "qq_visibility": "TERMINAL_ONLY",
                    "notification_enabled": True,
                    "notify_queue_changes": False,
                    "notify_playing_position": True,
                    "notify_online_check_in": False,
                    "notify_absence": True,
                    "notify_machine_status": True,
                },
            },
        )
        self.assertEqual(202, submitted.status_code)
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        completion = next(
            value for value in commands
            if value["command_id"] == "00000000-0000-0000-0000-000000000832"
        )["payload"]["profile"]["completion"]
        self.assertEqual(
            {
                "notify_turn": True,
                "notify_check_in": False,
                "notify_registration": True,
                "notify_venue": True,
                "notify_queue_changes": True,
                "notify_playing_position": True,
                "notify_online_check_in": False,
                "notify_absence": True,
                "notify_machine_status": True,
            },
            {key: value for key, value in completion.items() if key.startswith("notify_")},
        )

    def test_mobile_registration_keeps_the_profile_used_by_the_current_terminal(self):
        stale_snapshot = self.remote_ready_snapshot(revision=21)
        stale_snapshot["private_player_profiles"][0]["setup_version"] = 0
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=stale_snapshot, headers=self.headers
            ).status_code,
        )
        original_public_player_id = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        ).get_json()["profiles"][0]["public_player_id"]
        alias_id = "00000000-0000-0000-0000-000000000902"
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE player_profile SET received_at = 1 WHERE profile_id = ?",
                (self.profile_id,),
            )
            connection.commit()
        finally:
            connection.close()

        snapshot = self.remote_ready_snapshot(revision=22)
        current_profile = snapshot["private_player_profiles"][0]
        current_profile.update(
            profile_id=alias_id,
            qq_number=None,
            usage_count=37,
            setup_version=0,
            profile_revision=1,
            created_at=700_000,
            updated_at=850_000,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )

        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000833",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        token = created["session_token"]
        opened = self.client.get(
            f"/api/queue-mobile/sessions/{token}", query_string={"remembered": alias_id}
        ).get_json()

        self.assertEqual(
            [alias_id],
            [profile["profile_id"] for profile in opened["profiles"]],
        )
        self.assertEqual(alias_id, opened["profile_aliases"][self.profile_id])
        synced_profiles = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        ).get_json()
        self.assertEqual(
            [alias_id],
            [profile["profile_id"] for profile in synced_profiles["profiles"]],
        )
        self.assertEqual(
            alias_id,
            synced_profiles["profile_aliases"][self.profile_id],
        )

        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000834",
                "profile_id": alias_id,
                "expected_profile_revision": 1,
                "profile_completion": {
                    "qq_number": "12345678",
                    "qq_visibility": "TERMINAL_ONLY",
                    "notification_enabled": True,
                    "notify_queue_changes": True,
                    "notify_playing_position": False,
                    "notify_online_check_in": True,
                    "notify_absence": True,
                    "notify_machine_status": False,
                },
            },
        )

        self.assertEqual(202, submitted.status_code)
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        command = next(
            item
            for item in commands
            if item["command_id"] == "00000000-0000-0000-0000-000000000834"
        )
        self.assertEqual(alias_id, command["payload"]["profile"]["profile_id"])
        self.assertEqual(1, command["payload"]["profile"]["expected_profile_revision"])

        completed_snapshot = copy.deepcopy(snapshot)
        completed_snapshot["revision"] = 23
        completed_snapshot["private_player_profiles"][0].update(
            qq_number="12345678",
            setup_version=1,
            profile_revision=2,
            updated_at=900_000,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=completed_snapshot, headers=self.headers
            ).status_code,
        )
        completed_profiles = self.client.post(
            "/api/queue-bot/profiles",
            json={"qq": "12345678"},
            headers=self.bot_headers,
        ).get_json()

        self.assertEqual(
            [alias_id],
            [profile["profile_id"] for profile in completed_profiles["profiles"]],
        )
        self.assertEqual("12345678", completed_profiles["profiles"][0]["qq_number"])
        self.assertEqual({}, completed_profiles["profile_aliases"])
        self.assertEqual(
            [original_public_player_id],
            completed_profiles["profiles"][0]["public_player_id_aliases"],
        )

        new_session = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000836",
                "queue_id": completed_snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        searched_by_old_public_id = self.client.get(
            f"/api/queue-mobile/sessions/{new_session['session_token']}"
            f"?q={original_public_player_id}"
        ).get_json()["profiles"]
        terminal_profiles = self.client.get(
            "/api/queue-terminal/profiles", headers=self.headers
        ).get_json()["profiles"]

        self.assertEqual([alias_id], [profile["profile_id"] for profile in searched_by_old_public_id])
        self.assertEqual(
            [original_public_player_id],
            searched_by_old_public_id[0]["public_player_id_aliases"],
        )
        self.assertEqual(
            [original_public_player_id],
            terminal_profiles[0]["public_player_id_aliases"],
        )

    def test_profile_aliases_are_resolved_before_qq_search_in_the_same_second(self):
        alias_id = "00000000-0000-0000-0000-000000000902"
        with patch("app.time.time", return_value=1_700_000_000):
            original = self.remote_ready_snapshot(revision=21)
            self.assertEqual(
                204,
                self.client.post(
                    "/api/queue-status", json=original, headers=self.headers
                ).status_code,
            )

            current = self.remote_ready_snapshot(revision=22)
            current["private_player_profiles"][0].update(
                profile_id=alias_id,
                qq_number=None,
                setup_version=0,
                profile_revision=1,
                created_at=700_000,
                updated_at=850_000,
            )
            self.assertEqual(
                204,
                self.client.post(
                    "/api/queue-status", json=current, headers=self.headers
                ).status_code,
            )

            created = self.client.post(
                "/api/queue-terminal/mobile-registration-sessions",
                json={
                    "request_id": "00000000-0000-0000-0000-000000000835",
                    "queue_id": current["queue_id"],
                    "machine_id": "A",
                },
                headers=self.headers,
            ).get_json()
            mobile_profiles = self.client.get(
                f"/api/queue-mobile/sessions/{created['session_token']}?q=12345678"
            ).get_json()["profiles"]
            bot_profiles = self.client.post(
                "/api/queue-bot/profiles",
                json={"qq": "12345678"},
                headers=self.bot_headers,
            ).get_json()["profiles"]
            website_profile = self.client.post(
                "/api/queue-online/profile", json={"qq": "12345678"}
            )
            bot_join = self.client.post(
                "/api/queue-bot/queue-commands",
                json={
                    "request_id": "00000000-0000-0000-0000-000000000836",
                    "actor_qq": "12345678",
                    "operation": "JOIN_QUEUE",
                    "machine_id": "A",
                },
                headers=self.bot_headers,
            )

        self.assertEqual([alias_id], [profile["profile_id"] for profile in mobile_profiles])
        self.assertEqual([alias_id], [profile["profile_id"] for profile in bot_profiles])
        self.assertIsNone(bot_profiles[0]["qq_number"])
        self.assertEqual(409, website_profile.status_code)
        self.assertEqual("PROFILE_SYNC_PENDING", website_profile.get_json()["code"])
        self.assertIn("补全并保存 QQ", website_profile.get_json()["error"])
        self.assertEqual(409, bot_join.status_code)
        self.assertEqual("PROFILE_SYNC_PENDING", bot_join.get_json()["code"])

    def test_mobile_registration_can_create_a_complete_player_profile(self):
        snapshot = self.remote_ready_snapshot(revision=22)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000840",
                "queue_id": snapshot["queue_id"],
                "machine_id": "B",
            },
            headers=self.headers,
        ).get_json()

        command_id = "00000000-0000-0000-0000-000000000841"
        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{created['session_token']}/submit",
            json={
                "request_id": command_id,
                "preference": "SOLO",
                "new_profile": {
                    "nickname": "移动新玩家",
                    "gender": "FEMALE",
                    "default_preference": "ASK_EVERY_TIME",
                    "qq_number": "87654321",
                    "qq_visibility": "PUBLIC_WEBSITE",
                    "notification_enabled": True,
                    "notify_queue_changes": True,
                    "notify_playing_position": False,
                    "notify_online_check_in": True,
                    "notify_absence": True,
                    "notify_machine_status": False,
                },
            },
        )
        self.assertEqual(202, submitted.status_code)

        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        command = next(value for value in commands if value["command_id"] == command_id)
        payload = command["payload"]
        profile = payload["profile"]
        self.assertEqual("MOBILE_DEVICE_REGISTRATION", command["type"])
        self.assertEqual("MOBILE_DEVICE", payload["operation_source"])
        self.assertEqual("B", payload["machine_id"])
        self.assertEqual("87654321", payload["actor_qq"])
        self.assertEqual("SOLO", payload["preference"])
        self.assertEqual("NEW", profile["mode"])
        self.assertEqual("移动新玩家", profile["profile"]["nickname"])
        self.assertEqual("PUBLIC_WEBSITE", profile["profile"]["qq_visibility"])
        self.assertEqual(1, profile["profile"]["setup_version"])
        self.assertIsNone(profile.get("expected_profile_revision"))
        self.assertIsNone(profile.get("completion"))
        UUID(profile["profile_id"])

    def test_mobile_registration_profile_conflicts_return_actionable_codes(self):
        snapshot = self.remote_ready_snapshot(revision=23)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000842",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        endpoint = f"/api/queue-mobile/sessions/{created['session_token']}/submit"

        def new_profile_submission(request_id, nickname, qq_number):
            return {
                "request_id": request_id,
                "preference": "OPEN_TO_JOIN",
                "new_profile": {
                    "nickname": nickname,
                    "gender": "UNDISCLOSED",
                    "default_preference": "OPEN_TO_JOIN",
                    "qq_number": qq_number,
                    "qq_visibility": "TERMINAL_ONLY",
                    "notification_enabled": True,
                    "notify_queue_changes": True,
                    "notify_playing_position": False,
                    "notify_online_check_in": True,
                    "notify_absence": True,
                    "notify_machine_status": False,
                },
            }

        duplicate_qq = self.client.post(
            endpoint,
            json=new_profile_submission(
                "00000000-0000-0000-0000-000000000843",
                "移动新玩家",
                "12345678",
            ),
        )
        duplicate_nickname = self.client.post(
            endpoint,
            json=new_profile_submission(
                "00000000-0000-0000-0000-000000000844",
                "公开昵称",
                "87654321",
            ),
        )

        self.assertEqual(409, duplicate_qq.status_code)
        self.assertEqual("QQ_ALREADY_USED", duplicate_qq.get_json()["code"])
        self.assertEqual(409, duplicate_nickname.status_code)
        self.assertEqual(
            "NICKNAME_ALREADY_USED", duplicate_nickname.get_json()["code"]
        )

    def test_mobile_registration_rechecks_machine_state_before_submission(self):
        snapshot = self.remote_ready_snapshot(revision=23)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000850",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()

        stopped = copy.deepcopy(snapshot)
        stopped["revision"] += 1
        stopped["machines"]["A"].update(
            operational=False,
            stop_reason="MAINTENANCE",
            stopped_at=1_000_100,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=stopped, headers=self.headers
            ).status_code,
        )

        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{created['session_token']}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000851",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )
        self.assertEqual(409, submitted.status_code)
        self.assertEqual("MACHINE_STOPPED", submitted.get_json()["code"])
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        self.assertFalse(any(
            command["command_id"] == "00000000-0000-0000-0000-000000000851"
            for command in commands
        ))

    def test_single_player_mobile_registration_skips_preference_and_carries_revision(self):
        snapshot = self.remote_ready_snapshot(
            revision=46,
            default_preference="ASK_EVERY_TIME",
        )
        self.upgrade_snapshot_to_schema_v6(
            snapshot,
            capacities={"A": 1, "B": 2},
            configuration_revision=14,
        )
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000854",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        opened = self.client.get(
            f"/api/queue-mobile/sessions/{created['session_token']}"
        ).get_json()

        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{created['session_token']}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000855",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        command = next(
            value
            for value in commands
            if value["command_id"] == "00000000-0000-0000-0000-000000000855"
        )

        self.assertEqual(1, opened["session"]["machine_configuration"]["capacity"])
        self.assertEqual(14, opened["session"]["machine_configuration_revision"])
        self.assertEqual(202, submitted.status_code)
        self.assertEqual("SOLO", command["payload"]["preference"])
        self.assertEqual(14, command["payload"]["machine_configuration_revision"])

    def test_mobile_registration_rechecks_queue_closure_before_submission(self):
        snapshot = self.remote_ready_snapshot(revision=24)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000852",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        submission = {
            "request_id": "00000000-0000-0000-0000-000000000853",
            "profile_id": self.profile_id,
            "expected_profile_revision": 3,
        }

        closed = copy.deepcopy(snapshot)
        closed["revision"] += 1
        closed["registration_open"] = False
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=closed, headers=self.headers
            ).status_code,
        )
        rejected = self.client.post(
            f"/api/queue-mobile/sessions/{created['session_token']}/submit",
            json=submission,
        )

        self.assertEqual(409, rejected.status_code)
        self.assertEqual("REGISTRATION_CLOSED", rejected.get_json()["code"])
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        self.assertFalse(any(
            command["command_id"] == submission["request_id"]
            for command in commands
        ))

        reopened = copy.deepcopy(closed)
        reopened["revision"] += 1
        reopened["registration_open"] = True
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=reopened, headers=self.headers
            ).status_code,
        )
        accepted = self.client.post(
            f"/api/queue-mobile/sessions/{created['session_token']}/submit",
            json=submission,
        )
        self.assertEqual(202, accepted.status_code)

    def test_mobile_registration_session_rejects_offline_or_disabled_online_registration(self):
        snapshot = self.remote_ready_snapshot(revision=25)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ? WHERE id = 1",
                (int(time.time()) - 91,),
            )
            connection.commit()
        finally:
            connection.close()
        offline = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000856",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        )
        self.assertEqual(503, offline.status_code)
        self.assertIn("终端暂时离线", offline.get_json()["error"])

        enabled_again = copy.deepcopy(snapshot)
        enabled_again["revision"] += 1
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=enabled_again, headers=self.headers
            ).status_code,
        )
        disabled = copy.deepcopy(enabled_again)
        disabled["revision"] += 1
        disabled["queue_rules"]["allow_online_registration"] = False
        disabled_response = self.client.post(
            "/api/queue-status", json=disabled, headers=self.headers
        )
        self.assertEqual(204, disabled_response.status_code)
        rejected = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000857",
                "queue_id": disabled["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        )
        self.assertEqual(409, rejected.status_code)
        self.assertEqual("系统规则不允许线上登记。", rejected.get_json()["error"])

    def test_mobile_registration_rechecks_online_registration_switch_before_submission(self):
        snapshot = self.remote_ready_snapshot(revision=26)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000858",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        )
        self.assertEqual(201, created.status_code)

        disabled = copy.deepcopy(snapshot)
        disabled["revision"] += 1
        disabled["queue_rules"]["allow_online_registration"] = False
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=disabled, headers=self.headers
            ).status_code,
        )

        rejected = self.client.post(
            f"/api/queue-mobile/sessions/{created.get_json()['session_token']}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000859",
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )

        self.assertEqual(409, rejected.status_code)
        self.assertEqual("ONLINE_REGISTRATION_DISABLED", rejected.get_json()["code"])
        commands = self.client.get(
            "/api/queue-terminal/commands", headers=self.headers
        ).get_json()["commands"]
        self.assertFalse(any(
            command["command_id"] == "00000000-0000-0000-0000-000000000859"
            for command in commands
        ))

    def test_mobile_registration_request_id_collision_returns_conflict(self):
        snapshot = self.remote_ready_snapshot(revision=25)
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=self.headers
            ).status_code,
        )
        created = self.client.post(
            "/api/queue-terminal/mobile-registration-sessions",
            json={
                "request_id": "00000000-0000-0000-0000-000000000858",
                "queue_id": snapshot["queue_id"],
                "machine_id": "A",
            },
            headers=self.headers,
        ).get_json()
        command_id = "00000000-0000-0000-0000-000000000859"
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                """
                INSERT INTO terminal_command
                    (command_id, device_id, command_type, payload, status, created_at)
                VALUES (?, ?, ?, ?, 'APPLIED', ?)
                """,
                (
                    command_id,
                    "terminal-1",
                    "QUEUE_OPERATION",
                    '{"operation":"JOIN_QUEUE"}',
                    int(time.time()),
                ),
            )
            connection.commit()
        finally:
            connection.close()
        response = self.client.post(
            f"/api/queue-mobile/sessions/{created['session_token']}/submit",
            json={
                "request_id": command_id,
                "profile_id": self.profile_id,
                "expected_profile_revision": 3,
            },
        )
        self.assertEqual(409, response.status_code)
        self.assertEqual("REQUEST_ID_CONFLICT", response.get_json()["code"])

    # Review of 2026-11-27: the pending-command guards of the management app, request bodies
    # that cannot be stored, names with control characters and the event of a new queue.

    def management_two_player_snapshot(self):
        """Machine A holds the registration of the stored profile, machine B a temporary one."""
        snapshot, terminal_headers = self.management_control_snapshot(with_registration=True)
        temporary = self.registration("c" * 24, "临时登记")
        temporary["registration_type"] = "TEMPORARY"
        snapshot["machines"]["B"]["waiting_positions"] = [
            {
                "index": 1,
                "position_id": "d" * 24,
                "fixed_pair": False,
                "estimated_wait_minutes": 0,
                "registrations": [temporary],
            }
        ]
        snapshot["machines"]["B"]["registration_count"] = 1
        snapshot["machines"]["B"]["waiting_position_count"] = 1
        published = self.client.post(
            "/api/queue-status", json=snapshot, headers=terminal_headers
        )
        self.assertEqual(204, published.status_code, published.get_json())
        return snapshot

    def management_leave_command(
        self, snapshot, request_number, registration_id, machine_id, **fields
    ):
        return self.client.post(
            "/api/queue-management/queue-commands",
            json={
                "request_id": f"00000000-0000-0000-0000-0000000006{request_number}",
                "operation": "LEAVE_QUEUE",
                "expected_queue_id": snapshot["queue_id"],
                "expected_registration_id": registration_id,
                "expected_machine_id": machine_id,
                "expected_position": "WAITING",
                "expected_fixed_pair_id": None,
                "expected_absence_status": "NONE",
                "expected_temporary_away_skipped_turns": 0,
                "expected_pending_check_in": False,
                "expected_machine_configuration_revision": 1,
                **fields,
            },
            headers=self.management_headers,
        )

    def test_management_queue_commands_for_different_players_do_not_block_each_other(self):
        # Every management command carries an empty actor_qq; it used to be compared, so the
        # second command got 409 while any first one was pending.
        snapshot = self.management_two_player_snapshot()

        other_player = self.management_leave_command(snapshot, 10, "c" * 24, "B")
        this_player = self.management_leave_command(
            snapshot, 11, "a" * 24, "A", profile_id=self.profile_id
        )
        same_registration = self.management_leave_command(snapshot, 12, "a" * 24, "A")
        same_profile = self.management_leave_command(
            snapshot, 13, "a" * 24, "A", profile_id=self.profile_id
        )

        self.assertEqual(202, other_player.status_code, other_player.get_json())
        self.assertEqual(202, this_player.status_code, this_player.get_json())
        self.assertEqual("", this_player.get_json()["payload"]["actor_qq"])
        for refused in (same_registration, same_profile):
            self.assertEqual(409, refused.status_code, refused.get_json())
            self.assertEqual("已有一项操作正在等待终端处理。", refused.get_json()["error"])
        self.assertEqual(
            ["c" * 24, "a" * 24],
            [payload["registration_id"] for payload in self.pending_command_payloads()],
        )

    def test_management_command_by_profile_waits_for_one_that_targets_its_registration(self):
        snapshot = self.management_two_player_snapshot()

        by_registration = self.management_leave_command(snapshot, 20, "a" * 24, "A")
        by_profile = self.management_leave_command(
            snapshot, 21, "a" * 24, "A", profile_id=self.profile_id
        )

        self.assertEqual(202, by_registration.status_code, by_registration.get_json())
        self.assertEqual(409, by_profile.status_code, by_profile.get_json())
        self.assertEqual("已有一项操作正在等待终端处理。", by_profile.get_json()["error"])

    def test_management_profile_update_is_not_blocked_by_a_command_for_another_player(self):
        snapshot = self.management_two_player_snapshot()

        def update(request_number, nickname):
            return self.client.patch(
                f"/api/queue-management/profiles/{self.profile_id}",
                json={
                    "request_id": f"00000000-0000-0000-0000-0000000006{request_number}",
                    "nickname": nickname,
                },
                headers=self.management_headers,
            )

        other_player = self.management_leave_command(snapshot, 30, "c" * 24, "B")
        first_update = update(31, "管理昵称")
        second_update = update(32, "另一昵称")

        self.assertEqual(202, other_player.status_code, other_player.get_json())
        self.assertEqual(202, first_update.status_code, first_update.get_json())
        self.assertEqual(409, second_update.status_code, second_update.get_json())
        self.assertEqual("已有一项操作正在等待终端处理。", second_update.get_json()["error"])

    def test_management_action_for_a_profile_with_a_pending_action_is_refused(self):
        # One pending command of a type per profile (terminal_command_one_pending_profile).
        # The check of this endpoint is per machine, so the same profile submitted for the
        # other machine used to fail on the index with an unhandled error.
        snapshot, terminal_headers = self.management_control_snapshot()
        self.assertEqual(
            204,
            self.client.post(
                "/api/queue-status", json=snapshot, headers=terminal_headers
            ).status_code,
        )

        def add_registration(request_number, machine_id):
            body = self.management_terminal_action_body(
                snapshot,
                request_number,
                action="ADD_PROFILE_REGISTRATION",
                profile_id=self.profile_id,
            )
            body["machine_id"] = machine_id
            body["expected_machine_stable_id"] = snapshot["machines"][machine_id]["stable_id"]
            return self.client.post(
                "/api/queue-management/terminal-actions",
                json=body,
                headers=self.management_headers,
            )

        at_machine_a = add_registration(40, "A")
        at_machine_b = add_registration(41, "B")

        self.assertEqual(202, at_machine_a.status_code, at_machine_a.get_json())
        self.assertEqual(409, at_machine_b.status_code, at_machine_b.get_json())
        self.assertEqual(
            "这名玩家已有一项操作正在等待终端处理。", at_machine_b.get_json()["error"]
        )
        self.assertEqual(
            ["A"], [payload["machine_id"] for payload in self.pending_command_payloads()]
        )

    def test_management_check_in_waits_for_the_pending_join_of_the_same_profile(self):
        # The terminal may publish the new registration before it reports the result of the
        # join that created it. The join names the profile but no registration, so the check
        # by registration did not see it and the insert failed on the index.
        snapshot, terminal_headers = self.management_control_snapshot()
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)
        joined = self.client.post(
            "/api/queue-online/join",
            json={
                "request_id": "00000000-0000-0000-0000-000000000650",
                "qq": "12345678",
                "machine_id": "A",
            },
        )
        with_registration, _ = self.management_control_snapshot(with_registration=True)
        with_registration["revision"] = snapshot["revision"] + 1
        waiting_position = with_registration["machines"]["A"]["waiting_positions"][0]
        waiting_position["registrations"][0]["online_registration_pending_check_in"] = True
        waiting_position["estimated_wait_minutes"] = None
        published = self.client.post(
            "/api/queue-status", json=with_registration, headers=terminal_headers
        )

        check_in = self.client.post(
            "/api/queue-management/commands",
            json={
                "request_id": "00000000-0000-0000-0000-000000000651",
                "operation": "CHECK_IN",
                "registration_id": "a" * 24,
                "expected_queue_id": with_registration["queue_id"],
                "expected_machine_id": "A",
                "expected_position": "WAITING",
                "expected_pending_check_in": True,
                "expected_machine_configuration_revision": 1,
            },
            headers=self.management_headers,
        )

        self.assertEqual(202, joined.status_code, joined.get_json())
        self.assertEqual(204, published.status_code, published.get_json())
        self.assertEqual(409, check_in.status_code, check_in.get_json())
        self.assertEqual(
            "这份登记已有一项操作正在等待终端处理。", check_in.get_json()["error"]
        )
        self.assertEqual(
            ["JOIN_QUEUE"],
            [payload["operation"] for payload in self.pending_command_payloads()],
        )

    def test_request_json_that_the_database_cannot_store_is_refused(self):
        # JSON allows integers of any size and lone surrogates; SQLite stores neither.
        snapshot = self.remote_ready_snapshot(with_registration=True)
        self.publish(snapshot)
        too_large = 2**63
        lone_surrogate = chr(0xD800)

        def changed_snapshot(change):
            changed = copy.deepcopy(snapshot)
            changed["revision"] = snapshot["revision"] + 1
            change(changed)
            return self.client.post("/api/queue-status", json=changed, headers=self.headers)

        def set_event_time(changed):
            changed["recent_events"] = [
                self.event("00000000-0000-0000-0000-000000000661", "OTHER", too_large)
            ]

        def set_profile_time(changed):
            changed["private_player_profiles"][0]["last_used_at"] = too_large

        def set_registration_name(changed):
            registration = changed["machines"]["A"]["waiting_positions"][0]["registrations"][0]
            registration["display_id"] = "昵称" + lone_surrogate

        def set_event_detail(changed):
            event = self.event("00000000-0000-0000-0000-000000000662", "OTHER", 1_000_100)
            event["detail"] = lone_surrogate
            changed["recent_events"] = [event]

        responses = {
            "event time": changed_snapshot(set_event_time),
            "profile time": changed_snapshot(set_profile_time),
            "registration name": changed_snapshot(set_registration_name),
            "event detail": changed_snapshot(set_event_detail),
            "bot cursor": self.client.post(
                "/api/queue-bot/events", json={"after": too_large}, headers=self.bot_headers
            ),
            "bot nickname": self.client.patch(
                f"/api/queue-bot/profiles/{self.profile_id}",
                json={
                    "request_id": "00000000-0000-0000-0000-000000000663",
                    "actor_qq": "12345678",
                    "nickname": "昵称" + lone_surrogate,
                },
                headers=self.bot_headers,
            ),
            "management nickname": self.client.patch(
                f"/api/queue-management/profiles/{self.profile_id}",
                json={
                    "request_id": "00000000-0000-0000-0000-000000000664",
                    "nickname": lone_surrogate,
                },
                headers=self.management_headers,
            ),
            "key": self.client.post(
                "/api/queue-online/profile", json={"qq": "12345678", lone_surrogate: 1}
            ),
            "nested": self.client.post(
                "/api/queue-online/profile", json={"qq": [{"value": -too_large - 1}]}
            ),
        }

        for label, response in responses.items():
            with self.subTest(label=label):
                self.assertEqual(400, response.status_code, response.get_json())
                self.assertEqual(
                    "请求内容包含超出范围的整数或无效字符。", response.get_json()["error"]
                )
        # Nothing of the refused requests was kept.
        self.assertEqual(
            snapshot["revision"], self.client.get("/api/queue-status").get_json()["revision"]
        )
        self.assertEqual([], self.pending_command_payloads())
        # The largest and smallest integers SQLite stores are still read as before.
        largest = self.client.post(
            "/api/queue-bot/events", json={"after": too_large - 1}, headers=self.bot_headers
        )
        self.assertEqual(200, largest.status_code, largest.get_json())
        self.assertEqual([], largest.get_json()["events"])

    def test_cursor_in_the_query_string_beyond_the_database_range_is_refused(self):
        self.publish(self.remote_ready_snapshot())
        too_large = 2**63

        bot_events = self.client.get(
            f"/api/queue-bot/events?after={too_large}", headers=self.bot_headers
        )
        public_logs = self.client.get(f"/api/queue-logs?before={too_large}")
        largest_cursor = self.client.get(f"/api/queue-logs?before={too_large - 1}")

        self.assertEqual(400, bot_events.status_code, bot_events.get_json())
        self.assertEqual("after 或 limit 数值无效。", bot_events.get_json()["error"])
        self.assertEqual(400, public_logs.status_code, public_logs.get_json())
        self.assertEqual("before 数值无效。", public_logs.get_json()["error"])
        self.assertEqual(200, largest_cursor.status_code, largest_cursor.get_json())

    def test_nickname_with_a_line_break_or_control_character_is_refused(self):
        snapshot, terminal_headers = self.management_schema_eight_snapshot()
        self.client.post("/api/queue-status", json=snapshot, headers=terminal_headers)
        nicknames = (
            "甲\n乙", "甲\r乙", "甲\t乙", "甲\x00乙", "甲\x1b乙", "甲\x7f乙", "甲\x85乙",
            "甲 乙", "甲 乙",
        )

        for index, nickname in enumerate(nicknames):
            with self.subTest(nickname=ascii(nickname)):
                by_management = self.client.patch(
                    f"/api/queue-management/profiles/{self.profile_id}",
                    json={
                        "request_id": f"00000000-0000-0000-0000-00000000067{index}",
                        "nickname": nickname,
                    },
                    headers=self.management_headers,
                )
                by_bot = self.client.patch(
                    f"/api/queue-bot/profiles/{self.profile_id}",
                    json={
                        "request_id": f"00000000-0000-0000-0000-00000000068{index}",
                        "actor_qq": "12345678",
                        "nickname": nickname,
                    },
                    headers=self.bot_headers,
                )
                for response in (by_management, by_bot):
                    self.assertEqual(400, response.status_code, response.get_json())
                    self.assertEqual("昵称不能包含换行、制表符等控制字符，请重新填写。", response.get_json()["error"])
        self.assertEqual([], self.pending_command_payloads())

        # White space around a name is trimmed as before, and the length rule is unchanged.
        trimmed = self.client.patch(
            f"/api/queue-management/profiles/{self.profile_id}",
            json={
                "request_id": "00000000-0000-0000-0000-000000000690",
                "nickname": "\n 一二三四五六七八九十一二三四五六七八 \t",
            },
            headers=self.management_headers,
        )
        self.assertEqual(202, trimmed.status_code, trimmed.get_json())
        self.assertEqual(
            "一二三四五六七八九十一二三四五六七八", trimmed.get_json()["payload"]["nickname"]
        )

    def test_web_and_mobile_forms_refuse_a_nickname_with_a_control_character(self):
        snapshot = self.paired_remote_snapshot(76)
        self.publish(snapshot)

        creation_token = self.open_profile_creation(71)
        created = self.client.post(
            f"/api/player-profile-creation/sessions/{creation_token}/complete",
            json=self.profile_creation_body(nickname="网页\n玩家"),
        )
        mobile_token = self.open_mobile_session(snapshot, 72)
        submitted = self.client.post(
            f"/api/queue-mobile/sessions/{mobile_token}/submit",
            json={
                "request_id": "00000000-0000-0000-0000-000000000691",
                "new_profile": self.mobile_new_profile(nickname="移动\r玩家"),
            },
        )
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        )
        account = self.client.post(
            f"/api/player-account/bindings/{binding.get_json()['binding_token']}/complete",
            json={"password": "first-password"},
        )
        updated = self.client.patch(
            "/api/player-account/profile",
            json={
                "expected_profile_revision": account.get_json()["account"]["profile"][
                    "profile_revision"
                ],
                "nickname": "网页\t昵称",
            },
            headers={"X-CSRF-Token": self.client.get_cookie("maimai_q_session_csrf").value},
        )

        self.assertEqual(201, account.status_code, account.get_json())
        for response in (created, submitted, updated):
            self.assertEqual(400, response.status_code, response.get_json())
            self.assertEqual("昵称不能包含换行、制表符等控制字符，请重新填写。", response.get_json()["error"])
        self.assertEqual([], self.pending_command_payloads())
        self.assertEqual("公开昵称", self.terminal_profile()["nickname"])

    def test_new_queue_reset_event_only_reaches_players_whose_registration_it_cleared(self):
        # The contacts of a queue keep players who left it earlier. Only those whose
        # registration was still in the last snapshot of the old queue are told of the new one.
        staying = self.registration("a" * 24, "公开昵称")
        leaving = self.registration("e" * 24, "已经退出")
        leaving_profile = self.player_profile()
        leaving_profile.update(
            profile_id="00000000-0000-0000-0000-000000000902",
            nickname="已经退出",
            qq_number="87654321",
        )
        profiles = [self.player_profile(), leaving_profile]

        def old_queue(revision, playing):
            snapshot = self.snapshot(revision=revision)
            snapshot["schema_version"] = 3
            snapshot["machines"]["A"] = self.machine(name="左侧 · 机台 A", playing=playing)
            snapshot["private_player_profiles"] = profiles
            snapshot["private_player_contacts"] = [
                {
                    "registration_id": registration["registration_id"],
                    "profile_id": profile["profile_id"],
                    "qq_number": profile["qq_number"],
                }
                for registration, profile in zip((staying, leaving), profiles)
                if registration in playing
            ]
            return snapshot

        new_queue = self.snapshot(queue_id="00000000-0000-0000-0000-000000000002", revision=6)
        new_queue["schema_version"] = 3
        new_queue["machines"]["A"] = self.machine(name="左侧 · 机台 A")
        new_queue["private_player_profiles"] = profiles
        new_queue["private_player_contacts"] = []
        reset_event = self.event(
            "00000000-0000-0000-0000-000000000196", "QUEUE_RESET", 1_000_200
        )
        reset_event.update(
            machine_id=None,
            title="已开始新的队列",
            detail="未载入上次保存的 1 份登记，已从空队列开始。",
            registration_ids=[],
        )
        new_queue["recent_events"] = [reset_event]

        for snapshot in (old_queue(4, [staying, leaving]), old_queue(5, [staying]), new_queue):
            self.publish(snapshot)
        events = self.client.post(
            "/api/queue-bot/events", json={"after": 0}, headers=self.bot_headers
        ).get_json()["events"]
        public_logs = self.client.get("/api/queue-logs").get_json()["logs"]

        self.assertEqual(["QUEUE_RESET"], [event["type"] for event in events])
        self.assertEqual(
            ["12345678"],
            [player["qq_number"] for player in events[0]["affected_players"]],
        )
        self.assertEqual([staying["registration_id"]], public_logs[0]["registration_ids"])

    # --- the website's push notifications (1.2.0) -------------------------------------------------

    push_endpoint = "https://push.example.test/send/abcdef"
    second_profile_id = "00000000-0000-0000-0000-000000000902"

    def enable_push(self, statuses=None):
        """Push with a key of this test; the messages are kept instead of sent, at once."""
        key_path = Path(self.temporary_directory.name) / "vapid.pem"
        if not key_path.exists():
            key_path.write_bytes(webpush.generate_private_key_pem())
        sent = []
        statuses = {} if statuses is None else statuses

        def sender(endpoint, body, headers, timeout):
            sent.append({"endpoint": endpoint, "body": body, "headers": headers, "timeout": timeout})
            status = statuses.get(endpoint, 201)
            if isinstance(status, Exception):
                raise status
            return webpush.PushResult(status)

        self.app.config.update(
            VAPID_PRIVATE_KEY_PATH=str(key_path),
            PUSH_SENDER=sender,
            PUSH_DISPATCHER=lambda job: job(),
        )
        return sent, webpush.VapidKey.from_file(key_path)

    @staticmethod
    def browser_keys():
        """A browser's subscription keys, and what it decrypts with."""
        key = ec.generate_private_key(ec.SECP256R1())
        auth = os.urandom(16)
        keys = {
            "p256dh": webpush.b64url_encode(webpush.uncompressed_point(key.public_key())),
            "auth": webpush.b64url_encode(auth),
        }
        return key, auth, keys

    @staticmethod
    def csrf_headers(client):
        cookie = client.get_cookie("maimai_q_session_csrf")
        return {"X-CSRF-Token": cookie.value} if cookie is not None else {}

    def subscribe(self, client=None, endpoint=None, keys=None, **fields):
        client = client or self.client
        return client.post(
            "/api/player-account/push/subscriptions",
            json={
                "endpoint": endpoint or self.push_endpoint,
                "keys": keys or self.browser_keys()[2],
                **fields,
            },
            headers=self.csrf_headers(client),
        )

    def push_subscribed(self, client, endpoint=None):
        answer = client.get(
            "/api/player-account/push/subscriptions/status",
            query_string={"endpoint": endpoint or self.push_endpoint},
        )
        self.assertEqual(200, answer.status_code, answer.get_json())
        return answer.get_json()["subscribed"]

    def push_subscriptions(self):
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        try:
            return [
                dict(row)
                for row in connection.execute("SELECT * FROM player_push_subscription ORDER BY id")
            ]
        finally:
            connection.close()

    def two_profile_snapshot(self, revision=4):
        snapshot = self.remote_ready_snapshot(revision=revision)
        other = self.player_profile()
        other.update(profile_id=self.second_profile_id, nickname="另一玩家", qq_number="23456789")
        snapshot["private_player_profiles"].append(other)
        return snapshot

    def bound_client(self, profile_id, password="push-password"):
        client = self.app.test_client()
        binding = client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": profile_id},
            headers=self.headers,
        ).get_json()
        completed = client.post(
            f"/api/player-account/bindings/{binding['binding_token']}/complete",
            json={"password": password},
        )
        self.assertEqual(201, completed.status_code, completed.get_json())
        return client

    def signed_in_web_client(self, password="app-password"):
        client = self.app.test_client()
        login = client.post(
            "/api/player-account/login", json={"qq": "12345678", "password": password}
        )
        self.assertEqual(200, login.status_code, login.get_json())
        return client

    def noticed_snapshot(self, revision, *events):
        snapshot = self.remote_ready_snapshot(revision=revision, with_registration=True)
        snapshot["player_notices_supported"] = True
        snapshot["recent_events"] = list(events)
        return snapshot

    def test_the_push_public_key_is_given_only_while_push_is_configured(self):
        url = "/api/player-account/push/public-key"
        answer = self.client.get(url)
        self.assertEqual(503, answer.status_code)
        self.assertEqual(
            {"ok": False, "code": "PUSH_NOT_CONFIGURED", "error": "服务端尚未配置推送。"},
            answer.get_json(),
        )
        _, key = self.enable_push()
        # No session is needed.
        answer = self.app.test_client().get(url)
        self.assertEqual(200, answer.status_code)
        self.assertEqual({"ok": True, "public_key": key.application_server_key}, answer.get_json())

        # The push services are told whom to contact: without a subject, and without the public
        # site's address to stand for it, push stays off.
        self.app.config.update(PUBLIC_SITE_URL="", VAPID_SUBJECT="")
        with self.assertLogs("maimai_q.push", "ERROR"):
            self.assertEqual(503, self.client.get(url).status_code)
        self.app.config.update(VAPID_SUBJECT="mailto:admin@example.test")
        self.assertEqual(200, self.client.get(url).status_code)
        self.app.config.update(VAPID_SUBJECT="admin@example.test")
        with self.assertLogs("maimai_q.push", "ERROR"):
            self.assertEqual(503, self.client.get(url).status_code)
        self.app.config.update(VAPID_SUBJECT="mailto:admin@example.test")

        # A key file that is missing or is no key.
        broken = Path(self.temporary_directory.name) / "broken.pem"
        for path in (Path(self.temporary_directory.name) / "missing.pem", broken):
            broken.write_text("not a key")
            self.app.config["VAPID_PRIVATE_KEY_PATH"] = str(path)
            with self.assertLogs("maimai_q.push", "ERROR") as logs:
                self.assertEqual(503, self.client.get(url).status_code)
            self.assertNotIn(str(path), "".join(logs.output))

    def test_push_subscriptions_need_the_account_session_and_its_csrf_token(self):
        self.enable_push()
        url = "/api/player-account/push/subscriptions"
        anonymous = self.app.test_client()
        refused = anonymous.post(url, json={"endpoint": self.push_endpoint, "keys": self.browser_keys()[2]})
        self.assertEqual(401, refused.status_code)
        self.assertEqual("ACCOUNT_LOGIN_REQUIRED", refused.get_json()["code"])
        account = self.bind_web_account()

        without_token = self.client.post(
            url, json={"endpoint": self.push_endpoint, "keys": self.browser_keys()[2]}
        )
        self.assertEqual(403, without_token.status_code)
        self.assertEqual("CSRF_TOKEN_INVALID", without_token.get_json()["code"])
        self.assertEqual([], self.push_subscriptions())

        saved = self.subscribe(device="Chrome · Android")
        self.assertEqual(201, saved.status_code, saved.get_json())
        self.assertEqual({"ok": True}, saved.get_json())
        [row] = self.push_subscriptions()
        self.assertEqual(account["account_id"], row["account_id"])
        self.assertEqual(self.session_row(account["account_id"], "WEB")["session_id"], row["session_id"])
        self.assertEqual("Chrome · Android", row["user_agent"])
        self.assertEqual(0, row["failure_count"])
        self.assertIsNone(row["last_success_at"])

        self.assertTrue(self.push_subscribed(self.client))
        self.assertFalse(self.push_subscribed(self.client, "https://push.example.test/send/other"))
        status_url = "/api/player-account/push/subscriptions/status"
        self.assertEqual(
            401, anonymous.get(status_url, query_string={"endpoint": self.push_endpoint}).status_code
        )
        self.assertEqual(400, self.client.get(status_url).status_code)

        # Switching it off needs the token too.
        refused_delete = self.client.delete(url, json={"endpoint": self.push_endpoint})
        self.assertEqual(403, refused_delete.status_code)
        self.assertTrue(self.push_subscribed(self.client))
        self.assertEqual(401, anonymous.delete(url, json={"endpoint": self.push_endpoint}).status_code)
        deleted = self.client.delete(
            url, json={"endpoint": self.push_endpoint}, headers=self.csrf_headers(self.client)
        )
        self.assertEqual(204, deleted.status_code)
        self.assertFalse(self.push_subscribed(self.client))
        self.assertEqual([], self.push_subscriptions())
        # The browser may call DELETE from another origin.
        self.assertIn("DELETE", deleted.headers["Access-Control-Allow-Methods"])

        # The player app's token in the header needs no CSRF token.
        token = self.mobile_login().get_json()["session_token"]
        from_app = self.app.test_client().post(
            url,
            json={"endpoint": self.push_endpoint, "keys": self.browser_keys()[2]},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(201, from_app.status_code, from_app.get_json())

    def test_push_subscriptions_are_checked_before_they_are_kept(self):
        self.enable_push()
        self.bind_web_account()
        keys = self.browser_keys()[2]
        point = webpush.b64url_decode(keys["p256dh"])
        url = "/api/player-account/push/subscriptions"
        refused = [
            ({"endpoint": "http://push.example.test/send/1", "keys": keys}, "endpoint"),
            ({"endpoint": "https://push.example.test/" + "x" * 1024, "keys": keys}, "endpoint"),
            ({"endpoint": "https://192.0.2.1/send/1", "keys": keys}, "endpoint"),
            ({"endpoint": "https://[2001:db8::1]/send/1", "keys": keys}, "endpoint"),
            ({"endpoint": "https://localhost/send/1", "keys": keys}, "endpoint"),
            ({"endpoint": "https://push.local/send/1", "keys": keys}, "endpoint"),
            ({"endpoint": "https://push/send/1", "keys": keys}, "endpoint"),
            ({"endpoint": "https://push.example.test:8443/send/1", "keys": keys}, "endpoint"),
            ({"endpoint": "https://user:pw@push.example.test/send/1", "keys": keys}, "endpoint"),
            ({"endpoint": "https://push.example.test/send 1", "keys": keys}, "endpoint"),
            ({"endpoint": 1, "keys": keys}, "endpoint"),
            ({"keys": keys}, "endpoint"),
            ({"endpoint": self.push_endpoint}, "keys"),
            ({"endpoint": self.push_endpoint, "keys": {"p256dh": keys["p256dh"]}}, "keys"),
            (
                {"endpoint": self.push_endpoint, "keys": {**keys, "auth": webpush.b64url_encode(os.urandom(15))}},
                "keys.auth",
            ),
            (
                {"endpoint": self.push_endpoint, "keys": {**keys, "p256dh": webpush.b64url_encode(point[:64])}},
                "keys.p256dh",
            ),
            (
                # 65 bytes, but no point on the curve.
                {"endpoint": self.push_endpoint, "keys": {**keys, "p256dh": webpush.b64url_encode(b"\x04" + b"\x01" * 64)}},
                "keys.p256dh",
            ),
            ({"endpoint": self.push_endpoint, "keys": {**keys, "auth": "+/+/+/+/+/+/+/+/+/+/+w"}}, "keys.auth"),
            ({"endpoint": self.push_endpoint, "keys": keys, "device": "x" * 61}, "device"),
            ({"endpoint": self.push_endpoint, "keys": keys, "device": "一\n二"}, "device"),
            ({"endpoint": self.push_endpoint, "keys": keys, "expirationTime": "soon"}, "expirationTime"),
        ]
        for body, field in refused:
            answer = self.client.post(url, json=body, headers=self.csrf_headers(self.client))
            self.assertEqual(400, answer.status_code, body)
            self.assertEqual("PUSH_SUBSCRIPTION_INVALID", answer.get_json()["code"], body)
            self.assertEqual(field, answer.get_json()["field"], body)
        for body in ([self.push_endpoint], {"endpoint": self.push_endpoint, "keys": keys, "other": 1}):
            answer = self.client.post(url, json=body, headers=self.csrf_headers(self.client))
            self.assertEqual(400, answer.status_code, body)
            self.assertNotIn("code", answer.get_json())
        self.assertEqual([], self.push_subscriptions())

        # What PushSubscription.toJSON() gives is taken as it is; padded keys are kept unpadded.
        padded = {name: value + "=" * (-len(value) % 4) for name, value in keys.items()}
        accepted = self.client.post(
            url,
            json={"endpoint": self.push_endpoint, "expirationTime": None, "keys": padded},
            headers={**self.csrf_headers(self.client), "User-Agent": "浏览器" * 40},
        )
        self.assertEqual(201, accepted.status_code, accepted.get_json())
        [row] = self.push_subscriptions()
        self.assertEqual((keys["p256dh"], keys["auth"]), (row["p256dh"], row["auth"]))
        # Without a description the browser's own, shortened.
        self.assertEqual(60, len(row["user_agent"]))

        # While push is off no subscription is kept.
        self.app.config["VAPID_PRIVATE_KEY_PATH"] = ""
        off = self.subscribe(endpoint="https://push.example.test/send/2")
        self.assertEqual(503, off.status_code)
        self.assertEqual("PUSH_NOT_CONFIGURED", off.get_json()["code"])
        self.assertEqual(1, len(self.push_subscriptions()))

    def test_an_endpoint_moves_to_the_account_signed_in_and_an_account_keeps_ten(self):
        self.enable_push()
        self.publish(self.two_profile_snapshot())
        first = self.bound_client(self.profile_id)
        second = self.bound_client(self.second_profile_id)
        self.assertEqual(201, self.subscribe(first).status_code)
        self.assertEqual(201, self.subscribe(second).status_code)

        [row] = self.push_subscriptions()
        second_account = second.get("/api/player-account").get_json()["account"]["account_id"]
        self.assertEqual(second_account, row["account_id"])
        self.assertFalse(self.push_subscribed(first))
        self.assertTrue(self.push_subscribed(second))
        # Nobody switches off another account's browser.
        self.assertEqual(
            204,
            first.delete(
                "/api/player-account/push/subscriptions",
                json={"endpoint": self.push_endpoint},
                headers=self.csrf_headers(first),
            ).status_code,
        )
        self.assertTrue(self.push_subscribed(second))

        # An account keeps its ten latest browsers.
        for number in range(11):
            self.assertEqual(
                201,
                self.subscribe(first, endpoint=f"https://push.example.test/send/{number}").status_code,
            )
        first_account = first.get("/api/player-account").get_json()["account"]["account_id"]
        kept = [row["endpoint"] for row in self.push_subscriptions() if row["account_id"] == first_account]
        self.assertEqual([f"https://push.example.test/send/{number}" for number in range(1, 11)], kept)
        self.assertTrue(self.push_subscribed(second))

    def test_signing_out_and_password_changes_end_the_push_subscriptions_of_those_sessions(self):
        self.enable_push()
        self.bind_web_account()
        other = self.signed_in_web_client()
        third = self.signed_in_web_client()
        for client, name in ((self.client, "a"), (other, "b"), (third, "c")):
            self.assertEqual(
                201, self.subscribe(client, endpoint=f"https://push.example.test/send/{name}").status_code
            )

        def kept():
            return [row["endpoint"][-1] for row in self.push_subscriptions()]

        logout = other.post("/api/player-account/logout", headers=self.csrf_headers(other))
        self.assertEqual(200, logout.status_code)
        self.assertEqual(["a", "c"], kept())

        changed = self.client.post(
            "/api/player-account/password",
            json={
                "current_password": "app-password",
                "new_password": "changed-password",
                "new_password_confirmation": "changed-password",
            },
            headers=self.csrf_headers(self.client),
        )
        self.assertEqual(200, changed.status_code, changed.get_json())
        # The other sessions are signed out, and their browsers are no longer notified.
        self.assertEqual(["a"], kept())

        reset = self.client.post(
            f"/api/queue-management/profiles/{self.profile_id}/password",
            json={"new_password": "reset-password", "new_password_confirmation": "reset-password"},
            headers=self.management_headers,
        )
        self.assertEqual(200, reset.status_code, reset.get_json())
        self.assertEqual([], kept())

    def test_an_account_that_ends_takes_its_push_subscriptions_along(self):
        self.enable_push()
        self.bind_web_account()
        self.assertEqual(201, self.subscribe().status_code)
        self.assertEqual(
            201, self.subscribe(self.signed_in_web_client(), endpoint="https://push.example.test/send/2").status_code
        )
        # The account is deleted when the profile comes back unbound (see
        # test_unbound_profile_invalidates_stale_account_and_sessions); deleting the profile in
        # the management app ends it the same way (invalidate_player_account_for_profile).
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE player_profile SET web_account_bound = 0, web_profile_revision = 0"
                " WHERE profile_id = ?",
                (self.profile_id,),
            )
            connection.commit()
        finally:
            connection.close()
        self.publish(self.remote_ready_snapshot(revision=5))
        self.assertEqual([], self.push_subscriptions())

    def test_the_terminals_notices_are_pushed_to_the_players_browsers(self):
        sent, key = self.enable_push()
        self.bind_web_account()
        browser, auth, keys = self.browser_keys()
        self.assertEqual(201, self.subscribe(keys=keys).status_code)
        before = int(time.time() * 1000)
        turn_event = self.noticed_event(
            1,
            self.player_notice(
                "PLAYING", "TURN", topic="turn", title="现在轮到你游玩", text="请前往左侧·机台 A。"
            ),
        )
        venue_event = self.noticed_event(
            2,
            self.player_notice("MACHINE_STOPPED", "VENUE", topic="venue", quiet=True),
            # Another player's registration.
            self.player_notice("REMOVED", registration_id="f" * 24),
        )
        self.publish(self.noticed_snapshot(5, turn_event, venue_event))

        self.assertEqual([self.push_endpoint] * 2, [message["endpoint"] for message in sent])
        turn, venue = sent
        self.assertEqual(
            {
                "title": "现在轮到你游玩",
                "body": "请前往左侧·机台 A。",
                "topic": "turn",
                "category": "TURN",
                "url": "https://queue.example.test/queue-status",
                "notice_id": f"{turn_event['event_id']}:0",
                "registration_id": "a" * 24,
                "quiet": False,
            },
            {
                name: value
                for name, value in json.loads(decrypt_message(turn["body"], browser, auth)).items()
                if name != "sent_at"
            },
        )
        sent_at = json.loads(decrypt_message(turn["body"], browser, auth))["sent_at"]
        self.assertGreaterEqual(sent_at, before)
        self.assertEqual("high", turn["headers"]["Urgency"])
        self.assertEqual("600", turn["headers"]["TTL"])
        self.assertEqual("aes128gcm", turn["headers"]["Content-Encoding"])
        self.assertEqual(webpush.topic_header("a" * 24, "turn"), turn["headers"]["Topic"])
        self.assertLessEqual(len(turn["headers"]["Topic"]), 32)
        token, public_key = turn["headers"]["Authorization"][len("vapid t="):].split(", k=")
        self.assertEqual(key.application_server_key, public_key)
        claims = verify_vapid_token(token, key.public_point)
        self.assertEqual("https://push.example.test", claims["aud"])
        # The public site stands for the subject while none is configured.
        self.assertEqual("https://queue.example.test/queue-status", claims["sub"])
        self.assertLessEqual(claims["exp"] - time.time(), 24 * 60 * 60)
        self.assertLessEqual(turn["timeout"], 10)

        venue_message = json.loads(decrypt_message(venue["body"], browser, auth))
        self.assertEqual(("VENUE", True), (venue_message["category"], venue_message["quiet"]))
        self.assertEqual("normal", venue["headers"]["Urgency"])
        self.assertEqual("3600", venue["headers"]["TTL"])
        self.assertIsNotNone(self.push_subscriptions()[0]["last_success_at"])

        # The same events again send nothing: they are stored once.
        self.publish(self.noticed_snapshot(6, turn_event, venue_event))
        self.assertEqual(2, len(sent))
        # And a notice is sent once, whichever server process takes it up first.
        jobs = []
        self.app.config["PUSH_DISPATCHER"] = jobs.append
        self.publish(
            self.noticed_snapshot(
                7, self.noticed_event(3, self.player_notice("CHECKED_IN", "CHECK_IN", topic="check_in"))
            )
        )
        self.assertEqual((1, 2), (len(jobs), len(sent)))
        jobs[0]()
        jobs[0]()
        self.assertEqual(3, len(sent))
        self.assertEqual("high", sent[-1]["headers"]["Urgency"])

    def test_pushes_follow_the_players_notification_settings(self):
        sent, _ = self.enable_push()
        self.bind_web_account()
        self.assertEqual(201, self.subscribe().status_code)
        profile = self.client.get("/api/player-account").get_json()["account"]["profile"]
        changed = self.client.patch(
            "/api/player-account/profile",
            json={"expected_profile_revision": profile["profile_revision"], "notify_venue": False},
            headers=self.csrf_headers(self.client),
        )
        self.assertEqual(200, changed.status_code, changed.get_json())

        def turn(number):
            return self.noticed_event(number, self.player_notice("PLAYING", "TURN", topic="turn"))

        self.publish(
            self.noticed_snapshot(
                5, turn(1), self.noticed_event(2, self.player_notice("MACHINE_STOPPED", "VENUE", topic="venue"))
            )
        )
        self.assertEqual(1, len(sent))

        # Settings changed after the upload, before the push goes out, are read again.
        jobs = []
        self.app.config["PUSH_DISPATCHER"] = jobs.append

        def set_profile(**columns):
            connection = sqlite3.connect(self.database_path)
            try:
                connection.execute(
                    "UPDATE player_profile SET "
                    + ", ".join(f"{column} = ?" for column in columns)
                    + " WHERE profile_id = ?",
                    (*columns.values(), self.profile_id),
                )
                connection.commit()
            finally:
                connection.close()

        self.publish(self.noticed_snapshot(6, turn(3)))
        set_profile(notification_enabled=0)
        jobs.pop()()
        self.assertEqual(1, len(sent))
        set_profile(notification_enabled=1)
        self.publish(self.noticed_snapshot(7, turn(4)))
        set_profile(notify_turn=0)
        jobs.pop()()
        self.assertEqual(1, len(sent))
        set_profile(notify_turn=1)
        self.publish(self.noticed_snapshot(8, turn(5)))
        jobs.pop()()
        self.assertEqual(2, len(sent))

    def test_a_push_service_that_no_longer_knows_a_browser_ends_its_subscription(self):
        gone, failing, flaky, fine = (f"https://push.example.test/send/{name}" for name in ("gone", "failing", "flaky", "fine"))
        statuses = {gone: 410, failing: 500, flaky: 503}
        sent, _ = self.enable_push(statuses)
        self.bind_web_account()
        for endpoint in (gone, failing, flaky, fine):
            self.assertEqual(201, self.subscribe(endpoint=endpoint).status_code)

        def rows():
            return {row["endpoint"]: row for row in self.push_subscriptions()}

        def notices(number):
            return [
                self.noticed_event(number, self.player_notice("PLAYING", "TURN", topic="turn")),
                self.noticed_event(number + 1, self.player_notice("REMOVED")),
            ]

        with self.assertLogs("maimai_q.push", "INFO") as logs:
            self.publish(self.noticed_snapshot(5, *notices(1)))
        # Told once that it is gone, the browser is not tried again.
        self.assertEqual(1, [message["endpoint"] for message in sent].count(gone))
        self.assertNotIn(gone, rows())
        self.assertEqual((2, 2, 0), tuple(rows()[endpoint]["failure_count"] for endpoint in (failing, flaky, fine)))
        self.assertIsNotNone(rows()[fine]["last_success_at"])
        # The log names the push service, never the browser's address.
        self.assertFalse(any("/send/" in line for line in logs.output))

        # A success ends a run of failures; five in a row end the subscription.
        statuses[flaky] = 201
        with self.assertLogs("maimai_q.push", "WARNING"):
            self.publish(self.noticed_snapshot(6, *notices(3), self.noticed_event(5, self.player_notice("LEFT"))))
        self.assertNotIn(failing, rows())
        self.assertEqual(0, rows()[flaky]["failure_count"])

        # A sender that breaks is a failure like any other, and the upload goes on.
        statuses[fine] = OSError("unreachable")
        with self.assertLogs("maimai_q.push", "WARNING"):
            self.publish(self.noticed_snapshot(7, self.noticed_event(6, self.player_notice("LEFT"))))
        self.assertEqual(1, rows()[fine]["failure_count"])
        # 404 ends it as 410 does.
        statuses[fine] = 404
        with self.assertLogs("maimai_q.push", "INFO"):
            self.publish(self.noticed_snapshot(8, self.noticed_event(7, self.player_notice("LEFT"))))
        self.assertEqual({flaky}, set(rows()))

    def test_late_notices_are_not_pushed_and_nothing_is_without_a_key(self):
        sent, _ = self.enable_push()
        self.bind_web_account()
        browser, auth, keys = self.browser_keys()
        self.assertEqual(201, self.subscribe(keys=keys).status_code)
        snapshot = self.noticed_snapshot(
            5,
            self.noticed_event(1, self.player_notice("PLAYING", "TURN", topic="turn")),
            self.noticed_event(2, self.player_notice("REMOVED")),
        )
        # A terminal catching up: the first happened 11 minutes before it uploaded, by its clock.
        snapshot["recent_events"][0]["occurred_at"] = snapshot["captured_at"] - 11 * 60 * 1000
        snapshot["recent_events"][1]["occurred_at"] = snapshot["captured_at"] - 9 * 60 * 1000
        self.publish(snapshot)
        self.assertEqual(
            [f"{snapshot['recent_events'][1]['event_id']}:0"],
            [
                json.loads(decrypt_message(message["body"], browser, auth))["notice_id"]
                for message in sent
            ],
        )

        # Without a key the notices are stored for the app as before, and nothing is pushed.
        self.app.config["VAPID_PRIVATE_KEY_PATH"] = ""
        self.publish(self.noticed_snapshot(6, self.noticed_event(3, self.player_notice("LEFT"))))
        self.assertEqual(1, len(sent))
        connection = sqlite3.connect(self.database_path)
        try:
            stored = connection.execute(
                "SELECT event_id, pushed_at FROM queue_event_notice ORDER BY event_id"
            ).fetchall()
        finally:
            connection.close()
        self.assertEqual(3, len(stored))
        self.assertIsNone(stored[-1][1])

        # Push that cannot even start never fails the upload.
        self.enable_push()

        def broken(job):
            raise RuntimeError("no threads")

        self.app.config["PUSH_DISPATCHER"] = broken
        with self.assertLogs("maimai_q.push", "ERROR"):
            self.publish(self.noticed_snapshot(7, self.noticed_event(4, self.player_notice("LEFT"))))

    # --- 扫码签到 while no registration can be made (1.2.0) -------------------------------------

    def open_on_site(self, number, code, machine_id=None, headers=None):
        body = {"request_id": f"00000000-0000-0000-0000-000000000f{number:02d}", "code": code}
        if machine_id is not None:
            body["machine_id"] = machine_id
        return self.app.test_client().post(
            "/api/queue-mobile/on-site", json=body, headers=headers or {}
        )

    def test_without_sign_in_a_code_that_opens_no_registration_still_offers_the_check_in(self):
        closed = self.remote_ready_snapshot(revision=4)
        closed["registration_open"] = False
        self.publish(closed)
        answer = self.open_on_site(1, self.on_site_code())
        self.assertEqual(409, answer.status_code)
        self.assertEqual(
            {
                "ok": False,
                "code": "CHECK_IN_ONLY",
                "error": "现场当前未使用登记排队。",
                "refusal_code": "REGISTRATION_CLOSED",
                "check_in_allowed": True,
            },
            answer.get_json(),
        )

        grace = self.remote_ready_snapshot(revision=5)
        grace["business_hours"] = {
            "enabled": True,
            "outside": True,
            "closing_soon": False,
            "closing_grace": True,
            "closes_at": None,
            "registration_closes_at": 2_200_000,
        }
        self.publish(grace)
        answer = self.open_on_site(2, self.on_site_code())
        self.assertEqual(409, answer.status_code)
        self.assertEqual(
            ("CHECK_IN_ONLY", "闭店收尾期间不再接收新的排队登记。", "REGISTRATION_CLOSED", True),
            tuple(answer.get_json()[key] for key in ("code", "error", "refusal_code", "check_in_allowed")),
        )

        self.publish(self.stopped_machine_snapshot(revision=6))
        answer = self.open_on_site(3, self.on_site_code(machine_id="A"), machine_id="A")
        self.assertEqual(409, answer.status_code)
        self.assertEqual(
            ("CHECK_IN_ONLY", "MACHINE_STOPPED"),
            (answer.get_json()["code"], answer.get_json()["refusal_code"]),
        )
        self.assertIn("已停止使用", answer.get_json()["error"])
        # The other machine's code still opens a registration.
        self.assertEqual(201, self.open_on_site(4, self.on_site_code(machine_id="B"), machine_id="B").status_code)

        self.publish(self.remote_ready_snapshot(revision=7, allow_online_registration=False))
        answer = self.open_on_site(5, self.on_site_code())
        self.assertEqual(
            ("CHECK_IN_ONLY", "ONLINE_REGISTRATION_DISABLED"),
            (answer.get_json()["code"], answer.get_json()["refusal_code"]),
        )

        # With the sync switched off nothing can be checked in either: the answer is as before.
        off = self.remote_ready_snapshot(revision=8)
        off["website_remote_enabled"] = False
        self.publish(off)
        answer = self.open_on_site(6, self.on_site_code())
        self.assertEqual(409, answer.status_code)
        self.assertEqual("SYNC_DISABLED", answer.get_json()["code"])
        self.assertNotIn("check_in_allowed", answer.get_json())

        # A signed-in player who has nothing to check in is told the reason as before.
        closed = self.remote_ready_snapshot(revision=9)
        closed["registration_open"] = False
        self.publish(closed)
        bearer = self.mobile_bearer_for_bound_profile()
        answer = self.open_on_site(7, self.on_site_code(), headers=bearer)
        self.assertEqual(409, answer.status_code)
        self.assertEqual(
            {"ok": False, "code": "REGISTRATION_CLOSED", "error": "现场当前未使用登记排队。"},
            answer.get_json(),
        )

    def test_a_signed_in_player_is_checked_in_by_the_code_while_no_registration_can_be_made(self):
        snapshot = self.remote_ready_snapshot(with_registration=True, pending_check_in=True)
        snapshot["on_site_code_supported"] = True
        snapshot["registration_open"] = False
        self.publish(snapshot)
        code = self.on_site_code()
        self.assertEqual("CHECK_IN_ONLY", self.open_on_site(10, code).get_json()["code"])

        # 登录并签到: the same code, now with the player's session.
        bearer = self.mobile_bearer_for_bound_profile()
        answer = self.open_on_site(11, code, headers=bearer)
        self.assertEqual(202, answer.status_code, answer.get_json())
        self.assertEqual("CHECK_IN", answer.get_json()["kind"])
        payload = self.pending_command_payloads()[-1]
        self.assertEqual(("CHECK_IN", "a" * 24, True), (payload["operation"], payload["registration_id"], payload["on_site"]))

        # The website's session works the same way (with its CSRF token).
        stopped = self.stopped_machine_snapshot(revision=5)
        stopped["machines"]["A"]["waiting_positions"][0]["registrations"][0][
            "online_registration_pending_check_in"
        ] = True
        stopped["on_site_code_supported"] = True
        self.client.post(
            f"/api/queue-terminal/commands/{answer.get_json()['command']['command_id']}/result",
            json={"status": "REJECTED", "detail": "测试"},
            headers=self.headers,
        )
        self.publish(stopped)
        web = self.signed_in_web_client()
        machine_code = self.on_site_code(machine_id="A")
        checked_in = web.post(
            "/api/queue-mobile/on-site",
            json={"request_id": "00000000-0000-0000-0000-000000000f12", "code": machine_code, "machine_id": "A"},
            headers=self.csrf_headers(web),
        )
        self.assertEqual(202, checked_in.status_code, checked_in.get_json())
        self.assertEqual("CHECK_IN", checked_in.get_json()["kind"])

    def test_the_online_lookup_names_the_machine_the_profile_joined_last(self):
        # The website's 确认加入排队 selects it again, as the terminal and the phone page do.
        def looked_up(revision, last_joined_machine):
            snapshot = self.paired_remote_snapshot(revision)
            profile = snapshot["private_player_profiles"][0]
            if last_joined_machine is not None:
                profile["last_joined_machine"] = last_joined_machine
                profile["last_joined_at"] = 1_800_000_000_000 + revision
            profile["profile_revision"] = revision
            profile["updated_at"] = profile["created_at"] + revision
            self.publish(snapshot)
            answer = self.client.post("/api/queue-online/profile", json={"qq": "12345678"})
            self.assertEqual(200, answer.status_code, answer.get_json())
            return answer.get_json()["profile"]

        never = looked_up(70, None)
        self.assertIsNone(never["last_joined_machine_id"])
        self.assertIsNone(never["last_joined_at"])
        machine_b = looked_up(71, "0" * 31 + "2")
        self.assertEqual("B", machine_b["last_joined_machine_id"])
        self.assertEqual(1_800_000_000_071, machine_b["last_joined_at"])
        # A machine no longer configured is not named, nor when.
        removed = looked_up(72, "f" * 32)
        self.assertIsNone(removed["last_joined_machine_id"])
        self.assertIsNone(removed["last_joined_at"])

    def remote_ready_snapshot(
        self,
        revision=4,
        default_preference="OPEN_TO_JOIN",
        with_registration=False,
        pending_check_in=False,
        allow_online_registration=True,
    ):
        snapshot = self.snapshot(revision=revision)
        snapshot.update(
            schema_version=5,
            website_remote_enabled=True,
            onebot_sync_enabled=True,
            queue_rules={
                "allow_defer_one_round": True,
                "allow_temporary_leave": True,
                "allow_online_registration": allow_online_registration,
            },
        )
        profile = self.player_profile()
        profile["default_preference"] = default_preference
        snapshot["private_player_profiles"] = [profile]
        snapshot["private_player_contacts"] = []
        snapshot["machines"]["A"] = self.machine(name="左侧 · 机台 A")
        snapshot["machines"]["B"] = self.machine(name="右侧 · 机台 B")
        snapshot["machines"]["A"]["new_registration_estimated_wait_minutes"] = 0
        snapshot["machines"]["B"]["new_registration_estimated_wait_minutes"] = 0
        if with_registration:
            registration = self.registration("a" * 24, "公开昵称")
            registration["online_registration_pending_check_in"] = pending_check_in
            snapshot["machines"]["A"]["waiting_positions"] = [
                {
                    "index": 1,
                    "position_id": "b" * 24,
                    "fixed_pair": False,
                    "estimated_wait_minutes": None if pending_check_in else 0,
                    "registrations": [registration],
                }
            ]
            snapshot["machines"]["A"]["registration_count"] = 1
            snapshot["machines"]["A"]["waiting_position_count"] = 1
            snapshot["private_player_contacts"] = [
                {
                    "registration_id": registration["registration_id"],
                    "profile_id": self.profile_id,
                    "qq_number": "12345678",
                }
            ]
        return snapshot

    @staticmethod
    def upgrade_snapshot_to_schema_v6(
        snapshot,
        capacities=None,
        configuration_revision=1,
    ):
        capacities = capacities or {}
        snapshot["schema_version"] = 6
        snapshot["machine_configuration_revision"] = configuration_revision
        for machine_id, machine in snapshot["machines"].items():
            suffix = f" · 机台 {machine_id}"
            remark = (
                machine["name"][: -len(suffix)]
                if machine["name"].endswith(suffix)
                else machine["name"]
            )
            machine["remark"] = remark
            machine["configuration"] = {
                "game_type": "MAIMAI_DX",
                "custom_game_type": None,
                "server": "HIDDEN",
                "custom_server": None,
                "game_version": None,
                "game_version_visible": False,
                "capacity": capacities.get(machine_id, 2),
                "solo_round_minutes": 12,
                "shared_round_minutes": 15,
            }

    @classmethod
    def upgrade_snapshot_to_schema_v7(
        cls,
        snapshot,
        group_assignments=None,
        groups=None,
        default_group_id=None,
    ):
        cls.upgrade_snapshot_to_schema_v6(snapshot)
        snapshot["schema_version"] = 7
        groups = groups or [{"id": "1" * 32, "name": "分组 1"}]
        default_group_id = default_group_id or groups[0]["id"]
        group_assignments = group_assignments or {}
        snapshot["machine_groups"] = groups
        snapshot["default_machine_group_id"] = default_group_id
        for index, (machine_id, machine) in enumerate(snapshot["machines"].items(), start=1):
            machine["stable_id"] = f"{index:032x}"
            machine["group_id"] = group_assignments.get(machine_id, groups[0]["id"])

    def snapshot(
        self,
        queue_id="00000000-0000-0000-0000-000000000001",
        revision=4,
    ):
        return {
            "schema_version": 1,
            "queue_id": queue_id,
            "revision": revision,
            "captured_at": 1_000_000,
            "registration_open": True,
            "terminal": {
                "id": "ignored-client-id",
                "online": True,
                "app_version": "0.2.0",
                "last_seen_at": 1_000_000,
            },
            "machines": {
                "A": self.machine(
                    name="左侧 · 机台 A",
                    playing=[self.registration("a" * 24, "公开昵称")]
                ),
                "B": self.machine(name="右侧 · 机台 B"),
            },
        }

    @staticmethod
    def machine(name, playing=None):
        playing = playing or []
        return {
            "id": "ignored",
            "name": name,
            "operational": True,
            "stop_reason": None,
            "stop_reason_detail": None,
            "stopped_at": None,
            "playing_started_at": 900_000 if playing else None,
            "registration_count": len(playing),
            "waiting_position_count": 0,
            "playing": playing,
            "waiting_positions": [],
        }

    @staticmethod
    def registration(registration_id, display_id):
        return {
            "registration_id": registration_id,
            "display_id": display_id,
            "preference": "SOLO",
            "deferred_once": False,
            "temporarily_away": False,
            "temporary_away_skipped_turns": 0,
            "fixed_pair": False,
            "fixed_pair_id": None,
            "no_show_count": 0,
            "last_no_show_action_was_defer": False,
            "registration_type": "PLAYER_PROFILE",
            "created_at": 800_000,
            "last_played_at": None,
        }

    @staticmethod
    def event(event_id, event_type, occurred_at):
        return {
            "event_id": event_id,
            "occurred_at": occurred_at,
            "machine_id": "A",
            "type": event_type,
            "title": "机台 A · 队列已更新",
            "detail": "“公开昵称”的排队状态已更新。",
            "registration_ids": ["a" * 24],
        }

    def player_profile(self):
        return {
            "profile_id": self.profile_id,
            "nickname": "公开昵称",
            "gender": "UNDISCLOSED",
            "default_preference": "OPEN_TO_JOIN",
            "qq_number": "12345678",
            "usage_count": 3,
            "last_used_at": 900_000,
            "qq_visibility": "TERMINAL_ONLY",
            "notification_enabled": True,
            "notify_queue_changes": True,
            "notify_playing_position": False,
            "notify_online_check_in": True,
            "notify_absence": True,
            "notify_machine_status": False,
            "setup_version": 1,
            "profile_revision": 3,
            "created_at": 800_000,
            "updated_at": 950_000,
        }


if __name__ == "__main__":
    unittest.main()
