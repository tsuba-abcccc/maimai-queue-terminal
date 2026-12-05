"""Test sync (docs/plans/test-sync-plan-2026-12.md): a copy of the venue's data that leaves no trace."""

import json
import sqlite3
import time
import unittest
from io import BytesIO
from pathlib import Path

import test_app

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


class TestSyncTest(unittest.TestCase):
    test_device = "terminal-test"

    # The helpers of the other tests, without the tests themselves.
    for _name in (
        "profile_id",
        "sync_token",
        "bot_token",
        "management_token",
        "tearDown",
        "publish",
        "snapshot",
        "machine",
        "event",
        "registration",
        "player_profile",
        "remote_ready_snapshot",
        "push_endpoint",
        "enable_push",
        "browser_keys",
        "csrf_headers",
        "subscribe",
        "push_subscriptions",
        "player_notice",
        "noticed_event",
    ):
        locals()[_name] = vars(test_app.QueueStatusApiTest)[_name]

    def setUp(self):
        test_app.QueueStatusApiTest.setUp(self)
        self.app.config["ALLOWED_DEVICE_ID"] = ""
        self.official = self.remote_ready_snapshot(revision=4, with_registration=True)
        self.publish(self.official)
        self.phone = self.app.test_client()
        binding = self.client.post(
            "/api/queue-terminal/player-bindings",
            json={"profile_id": self.profile_id},
            headers=self.headers,
        ).get_json()
        bound = self.phone.post(
            f"/api/player-account/bindings/{binding['binding_token']}/complete",
            json={"password": "first-password"},
        )
        self.assertEqual(201, bound.status_code, bound.get_json())

    # --- helpers --------------------------------------------------------------------------------

    def rows(self, path=None, *, but=("test_session", "sqlite_sequence")):
        """Everything in a database, table by table; the ids a test is left are not the venue's data."""
        connection = sqlite3.connect(path or self.database_path)
        try:
            tables = [
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
                )
            ]
            return {
                table: sorted(map(repr, connection.execute(f"SELECT * FROM {table}").fetchall()))
                for table in tables
                if table not in but
            }
        finally:
            connection.close()

    def assert_venue_data(self, before):
        after = self.rows()
        self.assertEqual(set(before), set(after))
        for table in before:
            self.assertEqual(before[table], after[table], table)

    def copies(self):
        return sorted(
            path.name for path in Path(self.temporary_directory.name).glob("test-sync-*.db")
        )

    def start(self, device=None, status=201):
        response = self.client.post(
            "/api/queue-terminal/test-session",
            headers={**self.headers, "X-Device-ID": device or self.test_device},
        )
        self.assertEqual(status, response.status_code, response.get_json())
        if status != 201:
            return response.get_json()
        session = response.get_json()["active"]
        return {
            **self.headers,
            "X-Device-ID": device or self.test_device,
            "X-Queue-Test-Session": session["session_id"],
        }

    def its_snapshot(self, revision=1):
        snapshot = self.remote_ready_snapshot(revision=revision)
        snapshot["queue_id"] = "00000000-0000-0000-0000-0000000000aa"
        return snapshot

    def upload(self, headers, revision=1, status=204):
        response = self.client.post(
            "/api/queue-status", json=self.its_snapshot(revision), headers=headers
        )
        self.assertEqual(status, response.status_code, response.get_json())
        return response.get_json()

    def started(self):
        headers = self.start()
        self.upload(headers)
        return headers

    def end(self, headers):
        response = self.client.delete("/api/queue-terminal/test-session", headers=headers)
        self.assertEqual(200, response.status_code, response.get_json())

    def shown(self):
        return self.client.get("/api/queue-status").get_json()

    def expire(self):
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute("UPDATE test_session SET expires_at = ?", (int(time.time()) - 1,))
            connection.commit()
        finally:
            connection.close()

    # --- what is shown --------------------------------------------------------------------------

    def test_players_see_the_test_from_its_first_upload_until_it_ends(self):
        self.assertFalse(self.shown()["test_data"])
        headers = self.start()
        self.assertEqual("terminal-1", self.shown()["terminal"]["id"])
        self.assertFalse(self.shown()["test_data"])

        self.upload(headers)

        self.assertTrue(self.shown()["test_data"])
        self.assertEqual(self.test_device, self.shown()["terminal"]["id"])
        self.end(headers)
        self.assertFalse(self.shown()["test_data"])
        self.assertEqual(self.official["queue_id"], self.shown()["queue_id"])
        self.assertEqual([], self.copies())

    def test_a_test_starts_while_the_venues_terminal_is_online_and_it_goes_on_unnoticed(self):
        headers = self.started()
        later = self.remote_ready_snapshot(revision=9, with_registration=True)
        self.publish(later)
        self.assertEqual(self.test_device, self.shown()["terminal"]["id"])
        # Another terminal taking over becomes the official one, and is not shown either.
        self.expire_official()
        taken = self.client.post(
            "/api/queue-status",
            json=self.remote_ready_snapshot(revision=20),
            headers={
                **self.headers,
                "X-Device-ID": "terminal-2",
                "X-Queue-Sync-Mode": "takeover",
            },
        )
        self.assertEqual(204, taken.status_code, taken.get_json())
        self.assertEqual(self.test_device, self.shown()["terminal"]["id"])
        self.end(headers)
        self.assertEqual("terminal-2", self.shown()["terminal"]["id"])

    def expire_official(self):
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute(
                "UPDATE queue_snapshot SET received_at = ?", (int(time.time()) - 91,)
            )
            connection.commit()
        finally:
            connection.close()

    def test_the_management_app_and_the_bot_keep_the_venues_data(self):
        self.started()
        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        self.assertIn(self.official["queue_id"], json.dumps(overview))
        self.assertNotIn(self.its_snapshot()["queue_id"], json.dumps(overview))
        self.assertFalse(overview["test_session"]["this_terminal"])
        self.assertAlmostEqual(
            time.time() * 1000, overview["test_session"]["started_at"], delta=5_000
        )
        players = self.client.get("/api/queue-bot/players", headers=self.bot_headers).get_json()
        self.assertEqual(self.official["queue_id"], players["queue_id"])
        self.assertFalse(players["test_data"])

    def test_every_route_is_known_to_belong_to_one_side(self):
        # A new route has to be put here, and so be thought of.
        terminal = {
            "/api/queue-terminal/installation",
            "/api/queue-terminal/venue-settings",
            "/api/queue-terminal/synced-settings",
            "/api/queue-terminal/player-bindings",
            "/api/queue-terminal/player-profile-sessions",
            "/api/queue-terminal/commands",
            "/api/queue-terminal/commands/<command_id>/result",
            "/api/queue-terminal/profiles",
            "/api/queue-terminal/mobile-registration-sessions",
            "/api/queue-terminal/on-site-code",
        }
        players = {
            "/api/queue-status",
            "/api/queue-logs",
            "/api/queue-versions",
            "/api/versions",
            "/api/queue-online/profile",
            "/api/queue-online/join",
            "/api/queue-online/commands/<command_id>",
            "/api/queue-mobile/on-site",
            "/api/queue-mobile/sessions/<session_token>",
            "/api/queue-mobile/sessions/<session_token>/submit",
            "/api/queue-mobile/sessions/<session_token>/result",
            "/api/player-account",
            "/api/player-account/profile",
            "/api/player-account/avatar",
            "/api/player-account/password",
            "/api/player-account/queue",
            "/api/player-account/queue-commands",
            "/api/player-account/status",
            "/api/player-account/login",
            "/api/player-account/login-lookup",
            "/api/player-account/logout",
            # The website's push notifications (1.2.0): a subscription saved in a test is the
            # copy's; one switched off is switched off in the venue's data too.
            "/api/player-account/push/public-key",
            "/api/player-account/push/subscriptions",
            "/api/player-account/push/subscriptions/status",
            "/api/player-account/bindings/<binding_token>",
            "/api/player-account/bindings/<binding_token>/complete",
            "/api/player-profile-creation/sessions/<session_token>",
            "/api/player-profile-creation/sessions/<session_token>/complete",
            "/api/player-avatars/<avatar_reference>.webp",
        }
        rest = {
            rule.rule
            for rule in self.app.url_map.iter_rules()
            if rule.rule not in terminal | players and not rule.rule.startswith("/static")
        }
        venue_only = {
            rule for rule in rest if rule.startswith(("/api/queue-management/", "/api/queue-bot/"))
        }
        self.assertEqual({"/healthz", "/api/queue-terminal/test-session"}, rest - venue_only)
        self.started()
        with sqlite3.connect(self.database_path) as connection:
            connection.row_factory = sqlite3.Row
            session = connection.execute("SELECT * FROM test_session").fetchone()
        import app as server

        def belongs(path, device=None, method="GET", named=True):
            headers = {"X-Device-ID": device} if device else {}
            if device == self.test_device and named:
                headers["X-Queue-Test-Session"] = session["session_id"]
            with self.app.test_request_context(path, method=method, headers=headers):
                return server.request_belongs_to_test(session)

        for rule in players:
            self.assertTrue(belongs(rule), rule)
            self.assertTrue(belongs(rule, "terminal-1"), rule)
        for rule in terminal:
            self.assertTrue(belongs(rule, self.test_device), rule)
            self.assertFalse(belongs(rule, self.test_device, named=False), rule)
            self.assertFalse(belongs(rule, "terminal-1"), rule)
        for rule in venue_only | {"/healthz", "/api/queue-terminal/test-session"}:
            self.assertFalse(belongs(rule, self.test_device), rule)
        self.assertTrue(belongs("/api/queue-status", self.test_device, "POST"))
        self.assertFalse(belongs("/api/queue-status", "terminal-1", "POST"))

    # --- nothing of the venue's is touched ------------------------------------------------------

    def test_everything_done_in_a_test_leaves_the_venues_data_as_it_was(self):
        before = self.rows()
        headers = self.started()
        anyone = self.app.test_client()

        def did(response, *expected):
            self.assertIn(response.status_code, expected or (200, 201, 202, 204), response.get_json())
            return response.get_json()

        # The terminal.
        did(
            self.client.post(
                "/api/queue-terminal/installation",
                json={"venue_name": "测试改名", "terminal_name": "测试终端"},
                headers=headers,
            )
        )
        installation = did(self.client.get("/api/queue-terminal/installation", headers=headers))
        self.assertEqual("测试改名", installation["venue"]["name"])
        profiles = did(self.client.get("/api/queue-terminal/profiles", headers=headers))
        self.assertEqual([self.profile_id], [item["profile_id"] for item in profiles["profiles"]])
        other = self.player_profile()
        other.update(
            profile_id="00000000-0000-0000-0000-000000000955",
            nickname="测试资料",
            qq_number="55555555",
        )
        later = self.its_snapshot(2)
        later["private_player_profiles"].append(other)
        later["recent_events"] = [
            self.event("00000000-0000-0000-0000-00000000f001", "NO_SHOW_DEFERRED", 1_000_001)
        ]
        did(self.client.post("/api/queue-status", json=later, headers=headers))
        # A player of the venue, signed in before the test.
        csrf = {"X-CSRF-Token": self.phone.get_cookie("maimai_q_session_csrf").value}
        account = did(self.phone.get("/api/player-account"))["account"]
        revision = account["profile"]["profile_revision"]
        renamed = did(
            self.phone.patch(
                "/api/player-account/profile",
                json={"expected_profile_revision": revision, "nickname": "测试昵称"},
                headers=csrf,
            )
        )
        self.assertEqual("测试昵称", renamed["account"]["profile"]["nickname"])
        if Image is not None:
            picture = BytesIO()
            Image.new("RGB", (8, 8), "red").save(picture, "PNG")
            picture.seek(0)
            did(
                self.phone.post(
                    "/api/player-account/avatar",
                    data={
                        "expected_profile_revision": str(
                            renamed["account"]["profile"]["profile_revision"]
                        ),
                        "avatar": (picture, "avatar.png"),
                    },
                    content_type="multipart/form-data",
                    headers=csrf,
                )
            )
        did(
            self.phone.post(
                "/api/player-account/password",
                json={
                    "current_password": "first-password",
                    "new_password": "second-password",
                    "new_password_confirmation": "second-password",
                },
                headers=csrf,
            )
        )
        # Binding an account, and creating a profile by phone.
        binding = did(
            self.client.post(
                "/api/queue-terminal/player-bindings",
                json={"profile_id": other["profile_id"]},
                headers=headers,
            )
        )
        did(
            anyone.post(
                f"/api/player-account/bindings/{binding['binding_token']}/complete",
                json={"password": "other-password"},
            )
        )
        creation = did(
            self.client.post(
                "/api/queue-terminal/player-profile-sessions",
                json={"request_id": "00000000-0000-0000-0000-000000000951"},
                headers=headers,
            )
        )
        token = creation["profile_creation_url"].split("player_profile_creation=", 1)[1]
        did(
            self.app.test_client().post(
                f"/api/player-profile-creation/sessions/{token}/complete",
                json={
                    "request_id": "00000000-0000-0000-0000-000000000952",
                    "nickname": "测试建档玩家",
                    "gender": "UNDISCLOSED",
                    "default_preference": "ASK_EVERY_TIME",
                    "qq_number": "23456789",
                    "qq_visibility": "PUBLIC_WEBSITE",
                    "password": "mobile-password",
                    "password_confirmation": "mobile-password",
                    "notification_enabled": True,
                    "notify_queue_changes": True,
                    "notify_playing_position": False,
                    "notify_online_check_in": True,
                    "notify_absence": True,
                    "notify_machine_status": False,
                },
            ),
            201,
            400,
        )
        did(
            anyone.post(
                "/api/player-account/login",
                json={"qq": "55555555", "password": "other-password"},
            )
        )
        did(
            anyone.post(
                "/api/player-account/login", json={"qq": "55555555", "password": "wrong-one"}
            ),
            401,
        )
        # Registering by phone and online; the terminal carries it out.
        session = did(
            self.client.post(
                "/api/queue-terminal/mobile-registration-sessions",
                json={
                    "request_id": "00000000-0000-0000-0000-000000000871",
                    "queue_id": later["queue_id"],
                    "machine_id": "A",
                },
                headers=headers,
            )
        )
        did(anyone.get(f"/api/queue-mobile/sessions/{session['session_token']}"))
        joined = did(
            anyone.post(
                "/api/queue-online/join",
                json={
                    "request_id": "00000000-0000-0000-0000-000000000872",
                    "qq": "55555555",
                    "machine_id": "A",
                },
            )
        )
        commands = did(self.client.get("/api/queue-terminal/commands", headers=headers))
        self.assertIn(
            joined["command_id"], [item["command_id"] for item in commands["commands"]]
        )
        did(
            self.client.post(
                f"/api/queue-terminal/commands/{joined['command_id']}/result",
                json={"status": "APPLIED", "detail": "测试"},
                headers=headers,
            )
        )
        did(self.phone.get("/api/player-account/status"))
        did(anyone.get("/api/queue-logs"))

        self.assert_venue_data(before)
        self.end(headers)
        self.assert_venue_data(before)
        self.assertEqual([], self.copies())
        self.assertEqual(
            [], sorted(path.name for path in (Path(self.temporary_directory.name) / "avatars").glob("*"))
        )
        # As if nothing had happened, for the venue's terminal and the player.
        self.publish(self.remote_ready_snapshot(revision=5, with_registration=True))
        signed_in = self.app.test_client()
        old_password = signed_in.post(
            "/api/player-account/login", json={"qq": "12345678", "password": "first-password"}
        )
        self.assertEqual(200, old_password.status_code, old_password.get_json())

    def test_the_events_of_a_test_come_before_the_venues_next_ones(self):
        """An app that followed the test must not take what comes after it for something it knows."""

        def latest():
            return self.phone.get("/api/player-account/status").get_json()["latest_event_cursor"]

        def events(snapshot, *ids):
            return {
                **snapshot,
                "recent_events": [
                    self.event(
                        f"00000000-0000-0000-0000-0000000000{number:02d}",
                        "ABSENCE_CHANGED",
                        990_000 + number,
                    )
                    for number in ids
                ],
            }

        def official(revision, *ids):
            self.publish(events(self.remote_ready_snapshot(revision=revision, with_registration=True), *ids))

        official(5, 11)
        before = latest()
        headers = self.start()
        response = self.client.post(
            "/api/queue-status", json=events(self.its_snapshot(), 12, 13), headers=headers
        )
        self.assertEqual(204, response.status_code, response.get_json())
        seen = latest()
        self.assertGreater(seen, before)
        # The venue's terminal goes on meanwhile.
        official(6, 11, 14)
        self.assertEqual(seen, latest())
        self.end(headers)
        meanwhile = latest()
        self.assertGreater(meanwhile, seen)
        official(7, 11, 14, 15)
        self.assertGreater(latest(), meanwhile)

    def test_the_app_is_told_that_a_test_is_shown(self):
        def status(**arguments):
            return self.phone.get("/api/player-account/status", query_string=arguments).get_json()

        self.assertFalse(status()["test_data"])
        headers = self.start()
        self.assertFalse(status()["test_data"])
        self.upload(headers)
        shown = status()
        self.assertTrue(shown["test_data"])
        # Also in the short answer.
        unchanged = status(since=shown["version"])
        self.assertFalse(unchanged["changed"])
        self.assertTrue(unchanged["test_data"])
        self.end(headers)
        after = status(since=shown["version"])
        self.assertTrue(after["changed"])
        self.assertFalse(after["test_data"])
        overview = self.client.get(
            "/api/queue-management/overview", headers=self.management_headers
        ).get_json()
        self.assertIsNone(overview["test_session"])

    def test_the_venues_terminal_works_on_during_a_test(self):
        self.started()
        waiting = self.client.post(
            f"/api/queue-management/queue-commands",
            json={},
            headers=self.management_headers,
        )
        self.assertNotEqual(404, waiting.status_code)
        self.publish(self.remote_ready_snapshot(revision=7, with_registration=True))
        commands = self.client.get("/api/queue-terminal/commands", headers=self.headers)
        self.assertEqual(200, commands.status_code, commands.get_json())
        profiles = self.client.get("/api/queue-terminal/profiles", headers=self.headers)
        self.assertEqual(200, profiles.status_code, profiles.get_json())

    # --- players --------------------------------------------------------------------------------

    def test_a_signed_in_player_stays_signed_in_through_the_start_and_the_end(self):
        headers = self.started()
        self.assertEqual(200, self.phone.get("/api/player-account").status_code)
        during = self.app.test_client()
        login = during.post(
            "/api/player-account/login", json={"qq": "12345678", "password": "first-password"}
        )
        self.assertEqual(200, login.status_code, login.get_json())
        self.end(headers)
        self.assertEqual(200, self.phone.get("/api/player-account").status_code)
        # A sign-in during the test belongs to the test.
        self.assertIsNone(during.get("/api/player-account").get_json().get("account"))

    def test_signing_out_during_a_test_holds_after_it(self):
        token = self.phone.get_cookie("maimai_q_session").value
        headers = self.started()
        csrf = {"X-CSRF-Token": self.phone.get_cookie("maimai_q_session_csrf").value}
        self.assertEqual(
            200, self.phone.post("/api/player-account/logout", headers=csrf).status_code
        )
        self.end(headers)
        again = self.app.test_client()
        again.set_cookie("maimai_q_session", token)
        self.assertIsNone(again.get("/api/player-account").get_json().get("account"))

    # --- the end --------------------------------------------------------------------------------

    def test_a_test_ends_when_its_terminal_stops_uploading(self):
        headers = self.started()
        before = self.rows()
        self.expire()
        self.assertEqual("terminal-1", self.shown()["terminal"]["id"])
        self.assertEqual([], self.copies())
        # What the terminal still sends goes nowhere.
        self.assertEqual("TEST_SESSION_ENDED", self.upload(headers, 2, 409)["code"])
        for path in ("profiles", "commands", "installation"):
            refused = self.client.get(f"/api/queue-terminal/{path}", headers=headers)
            self.assertEqual("TEST_SESSION_ENDED", refused.get_json()["code"])
        renamed = self.client.post(
            "/api/queue-terminal/installation",
            json={"venue_name": "晚到的改名", "terminal_name": "测试终端"},
            headers=headers,
        )
        self.assertEqual("TEST_SESSION_ENDED", renamed.get_json()["code"])
        self.assert_venue_data(before)

    def test_every_upload_prolongs_the_test(self):
        headers = self.started()
        connection = sqlite3.connect(self.database_path)
        try:
            connection.execute("UPDATE test_session SET expires_at = ?", (int(time.time()) + 5,))
            connection.commit()
        finally:
            connection.close()
        self.upload(headers, 2)
        connection = sqlite3.connect(self.database_path)
        try:
            left = connection.execute("SELECT expires_at FROM test_session").fetchone()[0]
        finally:
            connection.close()
        self.assertGreater(left, int(time.time()) + 60)

    def test_the_terminals_check_prolongs_the_test_but_does_not_show_it(self):
        headers = self.start()

        def look(headers):
            connection = sqlite3.connect(self.database_path)
            try:
                connection.execute("UPDATE test_session SET expires_at = ?", (int(time.time()) + 5,))
                connection.commit()
            finally:
                connection.close()
            payload = self.client.get(
                "/api/queue-terminal/test-session", headers=headers
            ).get_json()
            connection = sqlite3.connect(self.database_path)
            try:
                return payload, *connection.execute(
                    "SELECT expires_at - CAST(strftime('%s', 'now') AS INTEGER), visible"
                    " FROM test_session"
                ).fetchone()
            finally:
                connection.close()

        payload, left, visible = look(headers)
        self.assertTrue(payload["active"]["this_terminal"])
        self.assertGreater(left, 60)
        self.assertEqual(0, visible)
        # Once the players see it, they go on seeing it.
        self.upload(headers)
        self.assertEqual(1, look(headers)[2])
        # Only the terminal that tests looks after it.
        other = {**headers, "X-Device-ID": "terminal-1"}
        payload, left, _ = look(other)
        self.assertFalse(payload["active"]["this_terminal"])
        self.assertIsNone(payload["active"]["session_id"])
        self.assertLess(left, 60)
        unnamed = {key: value for key, value in headers.items() if key != "X-Queue-Test-Session"}
        self.assertLess(look(unnamed)[1], 60)

    def test_a_request_that_outlives_the_test_writes_nowhere(self):
        headers = self.started()
        before = self.rows()
        import app as server

        with self.app.test_request_context("/api/queue-online/join", method="POST"):
            self.assertIsNotNone(server.request_test_session())
            self.end(headers)
            with self.assertRaises(server.TestSessionEnded):
                with server.open_database():
                    pass
        self.assertEqual([], self.copies())
        self.assert_venue_data(before)

    def test_a_picture_replaced_during_a_test_is_not_taken_for_one_of_the_test(self):
        pictures = Path(self.app.config["PLAYER_AVATAR_DIRECTORY"])
        pictures.mkdir(parents=True, exist_ok=True)

        def use(reference):
            (pictures / f"{reference}.webp").write_bytes(b"picture")
            connection = sqlite3.connect(self.database_path)
            try:
                connection.execute("UPDATE player_profile SET avatar_reference = ?", (reference,))
                connection.commit()
            finally:
                connection.close()

        use("a" * 64)
        headers = self.started()
        use("b" * 64)
        self.end(headers)
        self.assertEqual(
            ["a" * 64 + ".webp", "b" * 64 + ".webp"],
            sorted(path.name for path in pictures.glob("*.webp")),
        )

    def test_only_one_terminal_tests_and_starting_again_starts_afresh(self):
        first = self.started()
        self.assertEqual("TEST_SESSION_BUSY", self.start("terminal-3", 409)["code"])
        second = self.start()
        self.assertEqual(1, len(self.copies()))
        self.assertEqual("TEST_SESSION_ENDED", self.upload(first, 2, 409)["code"])
        self.upload(second, 1)
        self.end(second)
        third = self.start("terminal-3")
        self.assertNotEqual(second["X-Queue-Test-Session"], third["X-Queue-Test-Session"])

    def test_turning_the_test_off_by_taking_over_ends_it(self):
        headers = self.started()
        self.expire_official()
        taken = self.client.post(
            "/api/queue-status",
            json=self.its_snapshot(3),
            headers={
                **self.headers,
                "X-Device-ID": self.test_device,
                "X-Queue-Sync-Mode": "takeover",
            },
        )
        self.assertEqual(204, taken.status_code, taken.get_json())
        self.assertFalse(self.shown()["test_data"])
        self.assertEqual(self.test_device, self.shown()["terminal"]["id"])
        self.assertEqual([], self.copies())

    def test_a_restarted_server_goes_on_with_a_test_and_drops_leftovers(self):
        headers = self.started()
        leftover = Path(self.temporary_directory.name) / "test-sync-left.db"
        leftover.write_bytes(b"")
        import app as server

        server.remove_stale_test_databases(self.database_path)
        self.assertFalse(leftover.exists())
        self.assertEqual(1, len(self.copies()))
        self.upload(headers, 2)

    def test_what_the_testing_terminal_sends_without_the_test_is_the_venues(self):
        # The venue's own terminal tests: what it still had to send of before goes where it belongs.
        command = self.app.test_client().post(
            "/api/queue-online/profile", json={"qq": "12345678"}
        )
        self.assertNotEqual(404, command.status_code)
        headers = self.start("terminal-1")
        self.upload(headers)
        before = self.rows()
        mine = self.client.get("/api/queue-terminal/commands", headers=self.headers)
        self.assertEqual(200, mine.status_code, mine.get_json())
        self.assertTrue(self.shown()["test_data"])
        # An upload without it means that the terminal no longer tests.
        self.publish(self.remote_ready_snapshot(revision=9, with_registration=True))
        self.assertFalse(self.shown()["test_data"])
        self.assertEqual([], self.copies())
        self.assertNotEqual(before["queue_snapshot"], self.rows()["queue_snapshot"])

    # --- older terminals and what the terminal asks before it starts -----------------------------

    def test_a_terminal_up_to_1_1_2_tests_on_a_copy_as_well(self):
        before = self.rows()
        older = {**self.headers, "X-Device-ID": self.test_device, "X-Queue-Sync-Mode": "test"}
        self.upload(older)
        self.assertTrue(self.shown()["test_data"])
        self.upload(older, 2)
        self.assert_venue_data(before)
        self.expire()
        self.assertFalse(self.shown()["test_data"])
        # It keeps on saying that it tests.
        self.upload(older, 3)
        self.assertTrue(self.shown()["test_data"])
        self.assert_venue_data(before)

    def test_a_terminal_updated_in_the_middle_of_an_older_test_is_the_venues_again(self):
        older = {**self.headers, "X-Device-ID": self.test_device, "X-Queue-Sync-Mode": "test"}
        self.upload(older)
        self.assertTrue(self.shown()["test_data"])
        # The newer app does not go on testing, and says nothing of a test.
        newer = {**self.headers, "X-Device-ID": self.test_device}
        self.expire_official()
        self.upload(newer, 2, 409)
        self.assertFalse(self.shown()["test_data"])
        self.assertEqual([], self.copies())
        self.assertEqual(self.official["queue_id"], self.shown()["queue_id"])

    def test_the_venues_own_terminal_updated_in_the_middle_of_an_older_test_goes_on(self):
        own = {**self.headers, "X-Device-ID": self.headers["X-Device-ID"]}
        self.upload({**own, "X-Queue-Sync-Mode": "test"})
        self.assertTrue(self.shown()["test_data"])
        self.publish(self.remote_ready_snapshot(revision=9, with_registration=True))
        self.assertFalse(self.shown()["test_data"])
        self.assertEqual([], self.copies())

    def test_the_terminal_reads_what_is_going_on_before_it_starts(self):
        headers = {**self.headers, "X-Device-ID": self.test_device}
        idle = self.client.get("/api/queue-terminal/test-session", headers=headers).get_json()
        self.assertIsNone(idle["active"])
        self.assertEqual(
            {"online": True, "this_terminal": False, "registration_count": 1}, idle["official"]
        )
        self.start("terminal-3")
        busy = self.client.get("/api/queue-terminal/test-session", headers=headers).get_json()
        self.assertFalse(busy["active"]["this_terminal"])
        self.assertIsNone(busy["active"]["session_id"])
        self.assertEqual(
            401, self.client.get("/api/queue-terminal/test-session").status_code
        )

    def test_a_tests_notices_are_pushed_from_its_copy_and_switching_off_reaches_the_venue(self):
        # The players' apps follow the test, and so do their browsers; a browser switched off in
        # the middle of a test stays off when it ends, as a player signed out does.
        sent, _ = self.enable_push()
        self.assertEqual(201, self.subscribe(self.phone).status_code)
        headers = self.start()
        snapshot = self.remote_ready_snapshot(revision=1, with_registration=True)
        snapshot["queue_id"] = "00000000-0000-0000-0000-0000000000aa"
        snapshot["player_notices_supported"] = True
        snapshot["recent_events"] = [
            self.noticed_event(1, self.player_notice("PLAYING", "TURN", topic="turn"))
        ]
        response = self.client.post("/api/queue-status", json=snapshot, headers=headers)
        self.assertEqual(204, response.status_code, response.get_json())
        self.assertEqual([self.push_endpoint], [message["endpoint"] for message in sent])

        before = self.rows()
        switched_off = self.phone.delete(
            "/api/player-account/push/subscriptions",
            json={"endpoint": self.push_endpoint},
            headers=self.csrf_headers(self.phone),
        )
        self.assertEqual(204, switched_off.status_code)
        self.end(headers)
        self.assertEqual([], self.push_subscriptions())
        after = self.rows()
        self.assertEqual(
            {name: rows for name, rows in before.items() if name != "player_push_subscription"},
            {name: rows for name, rows in after.items() if name != "player_push_subscription"},
        )


if __name__ == "__main__":
    unittest.main()
