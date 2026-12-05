import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
import urllib.request
import warnings
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit
from uuid import UUID, uuid4

from flask import (
    Flask,
    Request,
    current_app,
    g,
    has_request_context,
    jsonify,
    make_response,
    request,
    send_file,
)

try:
    import webpush
except ImportError:  # pragma: no cover - webpush.py or cryptography not deployed
    # The server goes on without the website's push notifications (push_configuration).
    webpush = None


PUBLIC_SCHEMA_VERSION = 8
SUPPORTED_SCHEMA_VERSIONS = {1, 2, 3, 4, 5, 6, 7, 8}
MAX_PAYLOAD_BYTES = 1024 * 1024
MAX_AVATAR_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_AVATAR_REQUEST_BYTES = MAX_AVATAR_UPLOAD_BYTES + 256 * 1024
MAX_AVATAR_SOURCE_PIXELS = 25_000_000
PLAYER_AVATAR_EDGE_PIXELS = 512
MAX_REGISTRATIONS_PER_MACHINE = 20
MAX_MACHINE_COUNT = 10
MAX_PLANNED_ROUND_MINUTES = 120
MAX_ESTIMATED_WAIT_MINUTES = (
    MAX_REGISTRATIONS_PER_MACHINE * MAX_PLANNED_ROUND_MINUTES
)
MAX_EVENT_REGISTRATION_IDS = MAX_REGISTRATIONS_PER_MACHINE * MAX_MACHINE_COUNT
MAX_PLAYER_PROFILES = 500
MAX_RECENT_PLAYER_USAGE_EVENTS = 16
MAX_EVENTS_PER_SNAPSHOT = 200
MAX_PRIVATE_CONTACTS = (
    MAX_REGISTRATIONS_PER_MACHINE * MAX_MACHINE_COUNT + MAX_EVENTS_PER_SNAPSHOT * 2
)
MAX_STORED_EVENTS_PER_QUEUE = 2_000
MAX_LOG_PAGE_SIZE = 100
MAX_STOP_REASON_DETAIL_CHARACTERS = 40
PUBLIC_ID_PATTERN = re.compile(r"^[0-9a-f]{24}$")
MACHINE_INTERNAL_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
QQ_NUMBER_PATTERN = re.compile(r"^[0-9]{5,12}$")
PLAYER_PUBLIC_ID_PATTERN = re.compile(r"^[0-9]{6}$")
PLAYER_AVATAR_REFERENCE_PATTERN = re.compile(r"^[0-9a-f]{64}$")
MOBILE_SESSION_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
# The terminal's on-site code (S7, plan 7.1): <minute>.<signature>, worked out by the terminal
# itself every minute from its sync token, shown on the home page and in the join flow.
JOIN_CODE_PATTERN = re.compile(r"^(\d{1,12})\.([A-Za-z0-9_-]{16})$")
JOIN_CODE_STEP_SECONDS = 60
# A code is accepted for this many minutes after it was shown (and one minute early, for the
# clocks of the terminal and the server not agreeing): a photo sent away soon goes stale.
JOIN_CODE_STEPS_BACK = 3
JOIN_CODE_STEPS_AHEAD = 1
JOIN_CODE_KEY_LABEL = b"maimai-q/on-site-code/v1"
PLAYER_ACCOUNT_SESSION_COOKIE = "maimai_q_session"
# Who holds a player session. A WEB session lives in the browser's HttpOnly cookie and its
# writes need the CSRF token; a MOBILE session is the player app's token, sent in the
# Authorization header, which a browser never adds on its own, so it needs no CSRF token.
# The two are kept apart: a web token is not accepted in the header, nor a mobile one in
# the cookie.
PLAYER_SESSION_CLIENT_WEB = "WEB"
PLAYER_SESSION_CLIENT_MOBILE = "MOBILE"
PLAYER_SESSION_CLIENTS = {PLAYER_SESSION_CLIENT_WEB, PLAYER_SESSION_CLIENT_MOBILE}
PLAYER_ACCOUNT_PASSWORD_MIN_LENGTH = 8
PLAYER_ACCOUNT_PASSWORD_MAX_LENGTH = 128
PLAYER_ACCOUNT_SESSION_TOKEN_BYTES = 32
PLAYER_ACCOUNT_BINDING_TOKEN_BYTES = 32
PLAYER_PROFILE_CREATION_TOKEN_BYTES = 32
PLAYER_ACCOUNT_LOOKUP_ACTION = "login_lookup_request"
PLAYER_ACCOUNT_SCRYPT_N = 2**14
PLAYER_ACCOUNT_SCRYPT_R = 8
PLAYER_ACCOUNT_SCRYPT_P = 1
SEMANTIC_VERSION_PATTERN = re.compile(
    r"^v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
# The version of this project server code, shown by /api/versions as 服务端. Raised with every
# release (docs/plans/version-api-plan.md).
SERVER_VERSION = "1.2.1"
# Where the project publishes its releases. A deployer running a fork sets QUEUE_RELEASE_REPOSITORY.
DEFAULT_RELEASE_REPOSITORY = "tsuba-abcccc/maimai-q"
RELEASE_REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
RELEASE_CHECK_TIMEOUT_SECONDS = 2.5
RELEASE_CHECK_RETRY_SECONDS = 600
# While the venue runs something newer than the release last read, the next request asks again,
# but not twice within this many seconds: anonymous GitHub API calls are limited to 60 an hour
# per address, and each check makes two (maintainer, 2026-11-28: “高于公开版本就立刻查询”).
RELEASE_CHECK_AHEAD_SECONDS = 60
RELEASE_MANIFEST_MAX_BYTES = 64 * 1024
RELEASE_API_MAX_BYTES = 2 * 1024 * 1024
VERSION_COMPONENT_KEYS = ("terminal", "mobile", "server", "website", "bot")
VERSION_COMPONENT_NAMES = {
    "terminal": "现场终端",
    # The player app (2026-11-28). Its version on a phone is not known here: the venue's version
    # is the installation package it offers, which the app compares its own version with.
    "mobile": "移动端",
    "server": "服务端",
    "website": "网页端",
    "bot": "QQ Bot",
}
BOT_UNAVAILABLE_NOTICE = "QQ Bot 正在重构，将随新版本恢复。"
TERMINAL_UPDATE_OFFERED_NOTICE = "可在现场终端的“应用详情”中点击“检查更新”安装。"
TERMINAL_UPDATE_NOT_OFFERED_NOTICE = "机厅部署新版本后，现场终端才能检查到这次更新。"
MOBILE_NOT_OFFERED_NOTICE = "这个机厅尚未提供移动端安装包。"
PREFERENCES = {"SOLO", "OPEN_TO_JOIN"}
STOP_REASONS = {"NOT_POWERED_ON", "NETWORK_DISCONNECTED", "MAINTENANCE", "OTHER"}
REGISTRATION_TYPES = {"TEMPORARY", "PLAYER_PROFILE"}
PLAYER_GENDERS = {"MALE", "FEMALE", "UNDISCLOSED"}
PROFILE_PREFERENCES = {"SOLO", "OPEN_TO_JOIN", "ASK_EVERY_TIME"}
QQ_VISIBILITIES = {"TERMINAL_ONLY", "PUBLIC_WEBSITE"}
NOTIFICATION_FIELDS = (
    "notification_enabled",
    "notify_queue_changes",
    "notify_playing_position",
    "notify_online_check_in",
    "notify_absence",
    "notify_machine_status",
)
# The four kinds of 排队通知 from the version after 1.1.0 on (docs/plans/notifications-plan-2026-11.md)
# and where a profile keeps them. The five older switches above stay for older clients; a profile
# that has only those is read as notice_settings says.
NOTICE_SETTING_FIELDS = {
    "TURN": "notify_turn",
    "CHECK_IN": "notify_check_in",
    "REGISTRATION": "notify_registration",
    "VENUE": "notify_venue",
}
OLDER_NOTICE_FIELDS = NOTIFICATION_FIELDS[1:]
PLAYER_NOTICE_WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z_]*")
# What a profile had when nobody had ever changed its notifications.
OLDER_NOTICE_DEFAULTS = {
    "notify_queue_changes": True,
    "notify_playing_position": False,
    "notify_online_check_in": True,
    "notify_absence": True,
    "notify_machine_status": False,
}
BOT_PROFILE_UPDATE_FIELDS = (
    "nickname",
    "gender",
    "default_preference",
    "qq_visibility",
    *NOTIFICATION_FIELDS,
    "setup_version",
)
PROFILE_UPDATE_COMMAND = "UPDATE_PLAYER_PROFILE"
PROFILE_DELETE_COMMAND = "DELETE_PLAYER_PROFILE"
QUEUE_OPERATION_COMMAND = "QUEUE_OPERATION"
MANAGEMENT_QUEUE_ACTION_COMMAND = "MANAGEMENT_QUEUE_ACTION"
MOBILE_REGISTRATION_COMMAND = "MOBILE_DEVICE_REGISTRATION"
TERMINAL_POLICY_COMMAND = "UPDATE_TERMINAL_POLICY"
REGISTRATION_AVAILABILITY_COMMAND = "SET_REGISTRATION_AVAILABILITY"
TERMINAL_SETTINGS_COMMAND = "UPDATE_TERMINAL_SETTINGS"
MACHINE_STATUS_COMMAND = "UPDATE_MACHINE_STATUS"
QUEUE_OPERATIONS = {
    "JOIN_QUEUE",
    "DEFER_ONE_ROUND",
    "CANCEL_DEFER_ONE_ROUND",
    "SKIP_ONE_TURN",
    "CANCEL_SKIP_ONE_TURN",
    "TEMPORARILY_LEAVE",
    "CANCEL_TEMPORARY_LEAVE",
    "TRANSFER_MACHINE",
    "CHANGE_PLAY_PREFERENCE",
    "LEAVE_QUEUE",
    "CHECK_IN",
    "SET_PAIRED_MACHINE_QUEUEING",
    "SET_ALLOWS_PASSING",
    "CREATE_FIXED_PAIR",
    "RENAME_REGISTRATION",
}
# The remote operations a terminal may name in supported_queue_operations: those above and the
# two that reach it as other commands (mobile registration and the management order).
KNOWN_TERMINAL_QUEUE_OPERATIONS = QUEUE_OPERATIONS | {"CREATE_REGISTRATION", "REORDER_QUEUE"}
# Operations that terminals older than 2026-11-26 cannot carry out (the last two: older than
# 2026-11-28). An older terminal drops a command it cannot read, which leaves the player waiting
# until the command times out, so these are sent only to a terminal whose snapshot names them in
# supported_queue_operations. Older terminals send no such list; everything else keeps working
# for them as before.
TERMINAL_DECLARED_QUEUE_OPERATIONS = {
    "SKIP_ONE_TURN",
    "CANCEL_SKIP_ONE_TURN",
    "SET_ALLOWS_PASSING",
    "CREATE_FIXED_PAIR",
    "RENAME_REGISTRATION",
}
# 与朋友共同游玩 with a registration that already waits at the same machine, and 修改登记昵称
# (2026-11-28). Only the signed-in website account of the registration's profile may ask for
# them; the management app has its own actions of the same names.
ACCOUNT_ONLY_QUEUE_OPERATIONS = {"CREATE_FIXED_PAIR", "RENAME_REGISTRATION"}
# The terminal's own sentences for these two (RemoteQueueOperations.kt). It checks everything
# again; the server says them before a command is queued.
FIXED_PAIR_PARTNER_UNKNOWN_REFUSAL = "未能确定朋友的登记，请重新选择。"
FIXED_PAIR_PARTNER_NOT_WAITING_REFUSAL = (
    "朋友的登记已经不在这台机台的等待顺序中，请重新选择。"
)
FIXED_PAIR_PLAYING_POSITION_REFUSAL = (
    "这份登记处于游玩位置。请在本轮结束、这份登记回到等待顺序后，再组成固定组合。"
)
FIXED_PAIR_ALREADY_FORMED_REFUSAL = "这两份登记已经组成固定组合。"
FIXED_PAIR_OWN_ALREADY_PAIRED_REFUSAL = "这份登记已经属于固定组合，请先解除固定组合。"
FIXED_PAIR_PARTNER_PENDING_CHECK_IN_REFUSAL = (
    "这份线上登记尚未完成现场签到，签到后才能组成固定组合。"
)
FIXED_PAIR_WHILE_POSTPONED_REFUSAL = (
    "将暂缓一次、将轮空一次或暂时离开的登记不能组成固定组合，请先取消该状态。"
)
REGISTRATION_DISPLAY_ID_LENGTH_REFUSAL = "登记昵称应为 1 至 18 个字符，请重新填写。"
REGISTRATION_DISPLAY_ID_TAKEN_REFUSAL = "当前队列中已经有相同昵称的登记。"
TERMINAL_NOT_UPDATED_DETAIL = "现场终端尚未更新，暂不能使用这项操作。"
MAX_SUPPORTED_QUEUE_OPERATIONS = 64
QUEUE_OPERATION_NAME_PATTERN = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
# The terminal's own words for a machine for one player, where passing has no meaning.
SINGLE_PLAYER_MACHINE_PASSING_REFUSAL = "当前机台仅能容纳一人游玩，不能设置这项选择。"
SOLO_ONLY_PASSING_REFUSAL = "只有单人游玩的登记可以允许后方的登记越过。"
MAX_PASSING_OVER = 20
MANAGEMENT_QUEUE_ACTIONS = {
    "ADD_TEMPORARY_REGISTRATION",
    "ADD_PROFILE_REGISTRATION",
    "FINISH_ROUND",
    "END_ROUND_ONLY",
    "REMOVE_CURRENT_ROUND_AND_START_NEXT",
    "ENTER_PLAYING_POSITION",
    "RESTART_PLAYING_TIMER",
    "RESTART_PENDING_CHECK_IN_TIMERS",
    "RESTART_MACHINE_TIMERS",
    "RETURN_PLAYING_TO_WAITING_FRONT",
    "MOVE_WAITING_REGISTRATION_INTO_CURRENT_ROUND",
    "ADVANCE_TO_WAITING_POSITION",
    "DEFER_ONE_ROUND",
    "CANCEL_DEFER_ONE_ROUND",
    "SKIP_ONE_TURN",
    "CANCEL_SKIP_ONE_TURN",
    "TEMPORARILY_LEAVE",
    "CANCEL_TEMPORARY_LEAVE",
    "CHANGE_PREFERENCE",
    "CREATE_FIXED_PAIR",
    "CREATE_FIXED_PAIR_WITH_REGISTRATION",
    "RELEASE_FIXED_PAIR",
    "RENAME_REGISTRATION",
    "CLAIM_WITH_PLAYER_PROFILE",
    "MARK_NO_SHOW",
    "CHECK_IN",
    "REMOVE_REGISTRATIONS",
    "MOVE_WAITING_POSITION",
    "REPLACE_WAITING_POSITIONS",
    "REPLACE_REGISTRATION_ORDER",
    "TRANSFER_REGISTRATIONS",
    "SET_PAIRED_MACHINE_QUEUEING",
}
NO_SHOW_RESOLUTIONS = {
    "DEFER_ONE_ROUND",
    "DEFER_GROUP_ONE_ROUND",
    "MOVE_TO_TAIL",
    "REMOVE",
}
RESULT_SOURCE_TERMINAL = "TERMINAL"
RESULT_SOURCE_SERVER_TIMEOUT = "SERVER_TIMEOUT"
RESULT_SOURCE_SERVER_MIGRATION = "SERVER_MIGRATION"
RESULT_SOURCE_BOT_DISABLED = "BOT_DISABLED"
RESULT_SOURCE_SYNC_DISABLED = "SYNC_DISABLED"
COMMAND_TIMEOUT_DETAIL = "终端未在有效时间内处理这次操作，请重新提交。"
# What COMMAND_TIMEOUT_DETAIL said before; rows written with it are still recognised.
LEGACY_COMMAND_TIMEOUT_DETAIL = "终端未在有效时间内处理这次修改，请重新提交。"
PLAYING_POSITION_DEFER_REFUSAL = (
    "处于游玩位置的登记不能暂缓一次，请先在现场终端撤回至等待顺序。"
)
PLAYING_POSITION_TEMPORARY_LEAVE_REFUSAL = (
    "处于游玩位置的登记不能暂时离开，请先在现场终端撤回至等待顺序。"
)
PLAYING_POSITION_SKIP_ONE_TURN_REFUSAL = (
    "处于游玩位置的登记不能轮空一次，请先在现场终端撤回至等待顺序。"
)
PLAYING_POSITION_REFUSALS = {
    "DEFER_ONE_ROUND": PLAYING_POSITION_DEFER_REFUSAL,
    "SKIP_ONE_TURN": PLAYING_POSITION_SKIP_ONE_TURN_REFUSAL,
    "TEMPORARILY_LEAVE": PLAYING_POSITION_TEMPORARY_LEAVE_REFUSAL,
}
# 暂缓一次 can be used once until the registration has played a round (maintainer,
# 2026-11-25). The terminal reports it as defer_one_round_used.
DEFER_ONE_ROUND_USED_REFUSAL = "这份登记已暂缓过一次，游玩一轮之后才能再次暂缓。"
# An online registration that has been checked in but has not played a round yet can be
# postponed only through the management app; the terminal reports it as
# online_registration_not_played.
ONLINE_REGISTRATION_NOT_PLAYED_REFUSAL = (
    "已签到的线上登记在游玩一轮之前不能延后。"
)
# What a request confirms about the absence state of a registration; see
# registration_absence_status.
ABSENCE_STATUSES = {"NONE", "DEFER_ONE_ROUND", "SKIP_ONE_TURN", "TEMPORARILY_AWAY"}
BOT_DISABLED_DETAIL = "QQ Bot 联动已关闭，这次操作没有执行。"
SYNC_DISABLED_DETAIL = "与服务端同步已关闭，这次操作没有执行。"
MOBILE_SESSION_INVALIDATED_DETAIL = "这次移动设备登记已经失效，请在终端重新打开移动设备登记。"
TAKEOVER_QUEUE_CONTEXT_CHANGED_DETAIL = (
    "现场终端已经接管，原队列或机台配置发生变化，这次操作没有执行，"
    "请重新查询后再提交。"
)
TERMINAL_INSTANCE_CONFLICT_DETAIL = "另一个终端应用正在同步，请关闭重复打开的应用后重试。"
APPLIED_JOIN_SYNC_GUARD_SECONDS = 30
SYNC_MODES = {"test", "takeover"}
MACHINE_NAMES = {
    "A": "左侧·机台 A",
    "B": "右侧·机台 B",
    "C": "中间左侧·机台 C",
    "D": "中间右侧·机台 D",
    "E": "第 5 台·机台 E",
    "F": "第 6 台·机台 F",
    "G": "第 7 台·机台 G",
    "H": "第 8 台·机台 H",
    "I": "第 9 台·机台 I",
    "J": "第 10 台·机台 J",
}
DEFAULT_MACHINE_GROUP_ID = "00000000000000000000000000000001"
MAX_MACHINE_GROUP_NAME_CHARACTERS = 12
MAX_MACHINE_REMARK_CHARACTERS = 8
MAX_MACHINE_TYPE_CHARACTERS = 24
MAX_MACHINE_SERVER_CHARACTERS = 24
MAX_GAME_VERSION_CHARACTERS = 40
MAX_VENUE_NAME_CHARACTERS = 40
MAX_TERMINAL_NAME_CHARACTERS = 24
VENUE_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
VENUE_CODE_LENGTH = 8
# Only remove horizontal spacing around the middle dot.  A broad ``\s*``
# would also consume a line break, joining otherwise separate log lines.
MIDDLE_DOT_SPACING_PATTERN = re.compile(
    r"[^\S\r\n\u2028\u2029]*·[^\S\r\n\u2028\u2029]*"
)
MACHINE_GAME_TYPES = {
    "MAIMAI_DX",
    "CHUNITHM",
    "ONGEKI",
    "DANCE_CUBE",
    "TAIKO_NO_TATSUJIN",
    "OTHER",
}
SERVER_CONFIGURABLE_GAME_TYPES = {"MAIMAI_DX", "CHUNITHM", "ONGEKI"}
MACHINE_SERVERS = {
    "CHINA",
    "INTERNATIONAL",
    "JAPAN",
    "DABING",
    "RINNET",
    "OTHER",
    "HIDDEN",
}
PUBLIC_EVENT_TYPES = {
    "REGISTRATION_ADDED",
    "REGISTRATION_REMOVED",
    "REGISTRATION_UPDATED",
    "QUEUE_REORDERED",
    "PLAYING_CHANGED",
    "NO_SHOW_DEFERRED",
    "NO_SHOW_MOVED_TO_TAIL",
    "NO_SHOW_REMOVED",
    "TEMPORARY_AWAY_EXPIRED",
    "ONLINE_REGISTRATION_ADDED",
    "ONLINE_CHECK_IN_COMPLETED",
    "ONLINE_CHECK_IN_TIMED_OUT",
    "ONLINE_CHECK_IN_MISSED",
    "ABSENCE_CHANGED",
    "MACHINE_STOPPED",
    "MACHINE_RESTORED",
    "REGISTRATION_OPENED",
    "REGISTRATION_CLOSED",
    "QUEUE_RESTORED",
    "QUEUE_RESET",
    "OTHER",
}
PUBLIC_NOTIFICATION_CATEGORIES = {
    "QUEUE_CHANGES",
    "PLAYING_POSITION",
    "ONLINE_CHECK_IN",
    "ABSENCE",
    "MACHINE_STATUS",
}
OPERATION_SOURCES = {
    "ON_SITE_TERMINAL",
    "QQ_BOT",
    "SYSTEM_AUTOMATIC",
    "WEBSITE_REMOTE",
    "MOBILE_DEVICE",
    "MANAGEMENT_APP",
    # 移动端 (the player app, design 3.8): its commands stay WEBSITE_REMOTE, which every terminal
    # reads, and carry operation_client = MOBILE; a terminal that knows this logs them here.
    "MOBILE_APP",
}

REQUIRED_DATABASE_COLUMNS = {
    "queue_snapshot": {"instance_id", "instance_generation", "venue_id"},
    "venue": {
        "venue_id",
        "venue_code",
        "profile_scope_id",
        "display_name",
        "business_hours_json",
        "created_at",
        "updated_at",
    },
    "registered_terminal": {
        "terminal_id",
        "venue_id",
        "display_name",
        "role",
        "created_at",
        "updated_at",
        "last_seen_at",
    },
    "player_profile": {
        "public_player_id",
        "avatar_reference",
        "web_account_bound",
        "terminal_editing_allowed",
        "visited_venues_public",
        "web_profile_revision",
        "paired_machine_queueing_introduced",
        "last_allows_passing",
        "passing_introduced",
        "last_joined_machine",
        "last_joined_at",
        "notify_turn",
        "notify_check_in",
        "notify_registration",
        "notify_venue",
    },
    "player_account": {
        "account_id",
        "profile_scope_id",
        "profile_id",
        "password_salt",
        "password_hash",
        "created_at",
        "updated_at",
        "password_changed_at",
    },
    "player_web_session": {
        "session_id",
        "account_id",
        "token_hash",
        "csrf_hash",
        "created_at",
        "last_seen_at",
        "expires_at",
        "revoked_at",
        "client",
    },
    "player_binding_session": {
        "binding_id",
        "profile_scope_id",
        "profile_id",
        "token_hash",
        "created_by_terminal",
        "created_at",
        "expires_at",
        "consumed_at",
        "invalidated_at",
        "check_in",
    },
    "player_profile_creation_session": {
        "session_id",
        "session_token",
        "profile_scope_id",
        "created_by_terminal",
        "created_instance_id",
        "created_instance_generation",
        "created_at",
        "expires_at",
        "status",
        "consumed_at",
        "profile_id",
        "account_id",
    },
    "pending_player_profile_sync": {
        "profile_scope_id",
        "profile_id",
        "created_at",
    },
    "deleted_player_profile": {
        "profile_scope_id",
        "profile_id",
        "deleted_at",
        "command_id",
    },
    "player_auth_limit": {
        "action",
        "subject_hash",
        "window_started_at",
        "failure_count",
        "blocked_until",
    },
    "player_public_id_alias": {
        "profile_scope_id",
        "public_player_id",
        "canonical_profile_id",
        "created_at",
    },
    "terminal_command": {
        "claimed_at",
        "claimed_terminal",
        "claimed_instance",
        "result_registration_id",
        "result_source",
    },
    "queue_event": {
        "operation_source",
        "notification_categories",
        "machine_stable_id",
        "machine_name",
    },
    "queue_event_recipient": {"stored_at", "for_bot", "for_app"},
    "queue_event_notice": {"stored_at", "pushed_at"},
    "player_push_subscription": {
        "id",
        "account_id",
        "session_id",
        "endpoint",
        "p256dh",
        "auth",
        "user_agent",
        "created_at",
        "updated_at",
        "last_success_at",
        "failure_count",
    },
    "mobile_registration_session": {"machine_stable_id"},
    "service_identity": {
        "bot_version",
        "bot_version_updated_at",
        "website_version",
        "website_version_updated_at",
    },
}


SQLITE_INTEGER_MINIMUM = -(2**63)
SQLITE_INTEGER_MAXIMUM = 2**63 - 1
UNSTORABLE_REQUEST_JSON_DETAIL = "请求内容包含超出范围的整数或无效字符。"


class UnstorableRequestJson(Exception):
    """Request JSON that holds something SQLite cannot store; see request_json_is_storable."""


def request_json_is_storable(value: Any) -> bool:
    """
    Whether every integer of a parsed request body fits SQLite's 64-bit INTEGER and every
    string, keys included, is valid Unicode. JSON allows integers of any size, and an escape
    for one half of a surrogate pair decodes to a lone surrogate, which cannot be encoded as
    UTF-8; either would otherwise end the request with an unhandled error where it reaches
    the database.
    """
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            if not item.isascii():
                try:
                    item.encode("utf-8")
                except UnicodeEncodeError:
                    return False
        elif isinstance(item, bool):
            continue
        elif isinstance(item, int):
            if not SQLITE_INTEGER_MINIMUM <= item <= SQLITE_INTEGER_MAXIMUM:
                return False
        elif isinstance(item, dict):
            pending.extend(item)
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return True


class QueueRequest(Request):
    _json_storable_checked = False

    @property
    def max_content_length(self) -> int:
        if self.path == "/api/player-account/avatar":
            return MAX_AVATAR_REQUEST_BYTES
        return MAX_PAYLOAD_BYTES

    def get_json(self, force: bool = False, silent: bool = False, cache: bool = True) -> Any:
        """
        The parsed body, checked once per request: every endpoint reads its JSON here, so a
        body that cannot be stored is refused with 400 before any field of it is used
        (register_routes answers UnstorableRequestJson).
        """
        value = super().get_json(force=force, silent=silent, cache=cache)
        if not self._json_storable_checked:
            if not request_json_is_storable(value):
                raise UnstorableRequestJson()
            self._json_storable_checked = True
        return value


class ValidationError(ValueError):
    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        field: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.field = field
        self.details = details or {}


def validation_error_payload(error: ValidationError) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": False, "error": str(error)}
    if error.code is not None:
        payload["code"] = error.code
    if error.field is not None:
        payload["field"] = error.field
    if error.details:
        payload["details"] = error.details
    return payload


def deterministic_player_public_id_start(
    profile_scope_id: str, profile_id: str
) -> int:
    digest = hashlib.sha256(
        f"{profile_scope_id}:{profile_id}".encode("utf-8")
    ).digest()
    return int.from_bytes(digest[:8], "big") % 1_000_000


def allocate_player_public_id(
    connection: sqlite3.Connection,
    *,
    profile_scope_id: str,
    profile_id: str,
) -> str:
    occupied = {
        row[0]
        for row in connection.execute(
            """
            SELECT public_player_id FROM player_profile
            WHERE device_id = ? AND public_player_id IS NOT NULL
            UNION
            SELECT public_player_id FROM player_public_id_alias
            WHERE profile_scope_id = ?
            """,
            (profile_scope_id, profile_scope_id),
        ).fetchall()
    }
    start = deterministic_player_public_id_start(profile_scope_id, profile_id)
    for offset in range(1_000_000):
        candidate = f"{(start + offset) % 1_000_000:06d}"
        if candidate not in occupied:
            return candidate
    raise RuntimeError("玩家编号空间已经用尽")


def public_player_id_owner(
    connection: sqlite3.Connection,
    *,
    profile_scope_id: str,
    public_player_id: str,
) -> str | None:
    row = connection.execute(
        """
        SELECT profile_id FROM player_profile
        WHERE device_id = ? AND public_player_id = ?
        UNION ALL
        SELECT canonical_profile_id FROM player_public_id_alias
        WHERE profile_scope_id = ? AND public_player_id = ?
        LIMIT 1
        """,
        (
            profile_scope_id,
            public_player_id,
            profile_scope_id,
            public_player_id,
        ),
    ).fetchone()
    return row[0] if row is not None else None


def preserve_player_public_id_alias(
    connection: sqlite3.Connection,
    *,
    profile_scope_id: str,
    public_player_id: str | None,
    canonical_profile_id: str,
    created_at: int,
    previous_profile_id: str | None = None,
) -> None:
    if public_player_id is None:
        return
    owner = public_player_id_owner(
        connection,
        profile_scope_id=profile_scope_id,
        public_player_id=public_player_id,
    )
    if owner not in (None, canonical_profile_id, previous_profile_id):
        raise RuntimeError("玩家编号已经属于另一份玩家资料")
    connection.execute(
        """
        INSERT INTO player_public_id_alias
            (profile_scope_id, public_player_id, canonical_profile_id, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(profile_scope_id, public_player_id) DO UPDATE SET
            canonical_profile_id = excluded.canonical_profile_id
        """,
        (
            profile_scope_id,
            public_player_id,
            canonical_profile_id,
            created_at,
        ),
    )


def read_player_public_id_aliases(
    connection: sqlite3.Connection,
    *,
    profile_scope_id: str,
) -> dict[str, list[str]]:
    aliases: dict[str, list[str]] = {}
    for public_player_id, canonical_profile_id in connection.execute(
        """
        SELECT public_player_id, canonical_profile_id
        FROM player_public_id_alias
        WHERE profile_scope_id = ?
        ORDER BY public_player_id
        """,
        (profile_scope_id,),
    ).fetchall():
        aliases.setdefault(canonical_profile_id, []).append(public_player_id)
    return aliases


def normalize_existing_player_public_ids(connection: sqlite3.Connection) -> None:
    rows = connection.execute(
        """
        SELECT device_id, profile_id, public_player_id
        FROM player_profile
        ORDER BY device_id, profile_id
        """
    ).fetchall()
    occupied_by_scope: dict[str, set[str]] = {}
    for profile_scope_id, public_player_id in connection.execute(
        """
        SELECT profile_scope_id, public_player_id
        FROM player_public_id_alias
        WHERE public_player_id IS NOT NULL
        """
    ).fetchall():
        if PLAYER_PUBLIC_ID_PATTERN.fullmatch(public_player_id or ""):
            occupied_by_scope.setdefault(profile_scope_id, set()).add(public_player_id)
    for profile_scope_id, profile_id, public_player_id in rows:
        occupied = occupied_by_scope.setdefault(profile_scope_id, set())
        normalized = (
            public_player_id
            if isinstance(public_player_id, str)
            and PLAYER_PUBLIC_ID_PATTERN.fullmatch(public_player_id)
            and public_player_id not in occupied
            else None
        )
        if normalized is None:
            start = deterministic_player_public_id_start(profile_scope_id, profile_id)
            for offset in range(1_000_000):
                candidate = f"{(start + offset) % 1_000_000:06d}"
                if candidate not in occupied:
                    normalized = candidate
                    break
        if normalized is None:
            raise RuntimeError("玩家编号空间已经用尽")
        occupied.add(normalized)
        if normalized != public_player_id:
            connection.execute(
                """
                UPDATE player_profile SET public_player_id = ?
                WHERE device_id = ? AND profile_id = ?
                """,
                (normalized, profile_scope_id, profile_id),
            )


def create_app(config: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.request_class = QueueRequest
    # A self-hosted/public build must never silently emit the maintainer's
    # origin.  Deployment files provide this value explicitly; an omitted
    # value leaves CORS disabled until the operator configures their own site.
    configured_cors_origin = os.getenv("QUEUE_CORS_ORIGIN", "").strip()
    configured_public_site_url = os.getenv("QUEUE_PUBLIC_SITE_URL", "").strip()
    if not configured_public_site_url:
        configured_public_site_url = (
            f"{configured_cors_origin.rstrip('/')}/queue-status"
            if configured_cors_origin
            else ""
        )
    app.config.update(
        DATABASE_PATH=os.getenv(
            "QUEUE_DATABASE_PATH",
            str(Path(__file__).resolve().parent / "data" / "queue.db"),
        ),
        SYNC_TOKEN=os.getenv("QUEUE_SYNC_TOKEN", ""),
        BOT_TOKEN=os.getenv("QUEUE_BOT_TOKEN", ""),
        MANAGEMENT_TOKEN=os.getenv("QUEUE_MANAGEMENT_TOKEN", ""),
        PROFILE_SCOPE_ID=os.getenv("QUEUE_PROFILE_SCOPE_ID", "default"),
        ALLOWED_DEVICE_ID=os.getenv("QUEUE_DEVICE_ID", ""),
        PRIMARY_DEVICE_ID=os.getenv("QUEUE_PRIMARY_DEVICE_ID", ""),
        ONLINE_TIMEOUT_SECONDS=int(os.getenv("QUEUE_ONLINE_TIMEOUT_SECONDS", "90")),
        # A test sync ends when its terminal has not been heard of for this long: longer than a
        # moment in the background, but not long enough to keep the players on a test left behind.
        TEST_SESSION_LEASE_SECONDS=int(os.getenv("QUEUE_TEST_SESSION_LEASE_SECONDS", "180")),
        COMMAND_TIMEOUT_SECONDS=int(os.getenv("QUEUE_COMMAND_TIMEOUT_SECONDS", "600")),
        COMMAND_CLAIM_LEASE_SECONDS=int(
            os.getenv("QUEUE_COMMAND_CLAIM_LEASE_SECONDS", "15")
        ),
        COMMAND_RETENTION_SECONDS=int(
            os.getenv("QUEUE_COMMAND_RETENTION_SECONDS", "2592000")
        ),
        EVENT_RECIPIENT_RETENTION_SECONDS=int(
            os.getenv("QUEUE_EVENT_RECIPIENT_RETENTION_SECONDS", "2592000")
        ),
        MOBILE_SESSION_TTL_SECONDS=int(
            os.getenv("QUEUE_MOBILE_SESSION_TTL_SECONDS", "600")
        ),
        MOBILE_SESSION_RETENTION_SECONDS=int(
            os.getenv("QUEUE_MOBILE_SESSION_RETENTION_SECONDS", "86400")
        ),
        PLAYER_ACCOUNT_SESSION_TTL_SECONDS=int(
            os.getenv("QUEUE_PLAYER_SESSION_TTL_SECONDS", "2592000")
        ),
        # The player app stays signed in while it is used: each use within this time moves
        # the end forward (90 days by default, decided by the maintainer on 2026-11-28).
        PLAYER_ACCOUNT_MOBILE_SESSION_TTL_SECONDS=int(
            os.getenv("QUEUE_PLAYER_MOBILE_SESSION_TTL_SECONDS", "7776000")
        ),
        # The player app asks for its player's status every 5 to 15 seconds while the player
        # has a registration; more than this many requests a minute from one session are
        # refused (counted in each server process).
        PLAYER_STATUS_LIMIT_PER_MINUTE=int(
            os.getenv("QUEUE_PLAYER_STATUS_LIMIT_PER_MINUTE", "60")
        ),
        PLAYER_BINDING_SESSION_TTL_SECONDS=int(
            os.getenv("QUEUE_PLAYER_BINDING_TTL_SECONDS", "600")
        ),
        PLAYER_PROFILE_CREATION_SESSION_TTL_SECONDS=int(
            os.getenv("QUEUE_PLAYER_PROFILE_CREATION_TTL_SECONDS", "600")
        ),
        PLAYER_PROFILE_CREATION_SESSION_RETENTION_SECONDS=int(
            os.getenv(
                "QUEUE_PLAYER_PROFILE_CREATION_SESSION_RETENTION_SECONDS",
                os.getenv("QUEUE_PLAYER_PROFILE_CREATION_RETENTION_SECONDS", "86400"),
            )
        ),
        PLAYER_AUTH_LIMIT_WINDOW_SECONDS=int(
            os.getenv("QUEUE_PLAYER_AUTH_LIMIT_WINDOW_SECONDS", "900")
        ),
        PLAYER_AUTH_LIMIT_BLOCK_SECONDS=int(
            os.getenv("QUEUE_PLAYER_AUTH_LIMIT_BLOCK_SECONDS", "900")
        ),
        PLAYER_AUTH_LIMIT_FAILURES=int(
            os.getenv("QUEUE_PLAYER_AUTH_LIMIT_FAILURES", "5")
        ),
        PLAYER_AUTH_LOOKUP_LIMIT_REQUESTS=int(
            os.getenv("QUEUE_PLAYER_AUTH_LOOKUP_LIMIT_REQUESTS", "30")
        ),
        PLAYER_ACCOUNT_COOKIE_SECURE=os.getenv(
            "QUEUE_PLAYER_COOKIE_SECURE", "true"
        ).strip().lower() not in {"0", "false", "no"},
        PLAYER_ACCOUNT_SITE_URL=os.getenv(
            "QUEUE_PLAYER_ACCOUNT_SITE_URL", ""
        ).strip().rstrip("/"),
        PLAYER_AVATAR_DIRECTORY=os.getenv(
            "QUEUE_PLAYER_AVATAR_DIRECTORY", ""
        ).strip(),
        CORS_ORIGIN=configured_cors_origin,
        PUBLIC_SITE_URL=configured_public_site_url.rstrip("/"),
        LATEST_TERMINAL_VERSION=os.getenv(
            "QUEUE_LATEST_TERMINAL_VERSION", "1.0.1"
        ),
        LATEST_WEBSITE_VERSION=os.getenv(
            "QUEUE_LATEST_WEBSITE_VERSION", "1.0.0"
        ),
        LATEST_BOT_VERSION=os.getenv("QUEUE_LATEST_BOT_VERSION", "0.4.0"),
        # /api/versions reads what this venue has deployed from these files, at the places the
        # project's Nginx example uses; a missing file only leaves that version unknown.
        SITE_ROOT=os.getenv("QUEUE_SITE_ROOT", "/var/www/queue-site/dist").strip(),
        TERMINAL_UPDATE_MANIFEST=os.getenv(
            "QUEUE_TERMINAL_UPDATE_MANIFEST",
            "/var/www/queue-site/terminal-updates/terminal-update.json",
        ).strip(),
        # The player app's package this venue offers, in the same format as the terminal's.
        MOBILE_UPDATE_MANIFEST=os.getenv(
            "QUEUE_MOBILE_UPDATE_MANIFEST",
            "/var/www/queue-site/mobile-updates/mobile-update.json",
        ).strip(),
        # The project's latest release, asked from GitHub Releases. Venue terminals cannot reach
        # GitHub; this server can (the API answers in under a second, 2026-11-28).
        RELEASE_REPOSITORY=os.getenv(
            "QUEUE_RELEASE_REPOSITORY", DEFAULT_RELEASE_REPOSITORY
        ).strip(),
        RELEASE_CHECK_ENABLED=os.getenv("QUEUE_RELEASE_CHECK", "on").strip().lower()
        not in {"0", "false", "no", "off"},
        RELEASE_CHECK_INTERVAL_SECONDS=max(
            600, int(os.getenv("QUEUE_RELEASE_CHECK_INTERVAL_SECONDS", "21600"))
        ),
        RELEASE_FETCHER=fetch_published_release,
        # The QQ Bot is paused in 1.0.x (maintainer, 2026-11-27); /api/versions says so.
        BOT_AVAILABLE=os.getenv("QUEUE_BOT_AVAILABLE", "false").strip().lower()
        in {"1", "true", "yes", "on"},
        # The website's push notifications (1.2.0): off while no key file is named. The key is
        # made by generate_vapid_key.py and stays out of the repository and the database.
        VAPID_PRIVATE_KEY_PATH=os.getenv("QUEUE_VAPID_PRIVATE_KEY_PATH", "").strip(),
        # Who runs the server, for the push services (RFC 8292): a mailto: address or an https
        # URL. Empty means the public site URL.
        VAPID_SUBJECT=os.getenv("QUEUE_VAPID_SUBJECT", "").strip(),
        PUSH_SENDER=webpush.post_message if webpush is not None else None,
        PUSH_DISPATCHER=dispatch_push_job,
        MAX_CONTENT_LENGTH=MAX_AVATAR_REQUEST_BYTES,
        JSON_AS_ASCII=False,
    )
    if config:
        app.config.update(config)

    if not app.config["PLAYER_AVATAR_DIRECTORY"]:
        app.config["PLAYER_AVATAR_DIRECTORY"] = str(
            Path(app.config["DATABASE_PATH"]).resolve().parent / "avatars"
        )
    Path(app.config["PLAYER_AVATAR_DIRECTORY"]).mkdir(parents=True, exist_ok=True)

    initialize_database(
        app.config["DATABASE_PATH"],
        profile_scope_id=app.config["PROFILE_SCOPE_ID"],
    )
    remove_stale_test_databases(app.config["DATABASE_PATH"])
    register_routes(app)
    return app


def connect_database(path: str, *, existing: bool = False) -> sqlite3.Connection:
    connection = (
        sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=rw", uri=True, timeout=10)
        if existing
        else sqlite3.connect(path, timeout=10)
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA secure_delete = ON")
    return connection


@contextmanager
def open_official_database():
    """The venue's own data, also while a test sync is shown."""
    connection = connect_database(current_app.config["DATABASE_PATH"])
    try:
        yield connection
    finally:
        connection.close()


@contextmanager
def open_database():
    """The data of this request: the venue's own, or the copy of the test sync it belongs to."""
    session = request_test_session()
    if session is None:
        connection = connect_database(current_app.config["DATABASE_PATH"])
    else:
        try:
            # Never created anew: a request that outlives its test must not write anywhere.
            connection = connect_database(
                test_database_path(current_app.config["DATABASE_PATH"], session["session_id"]),
                existing=True,
            )
        except sqlite3.OperationalError as error:
            raise TestSessionEnded() from error
    try:
        yield connection
    finally:
        connection.close()


# --- test sync (docs/plans/test-sync-plan-2026-12.md) ---------------------------------------------
# A test sync works on a copy of the whole database, made when it starts and deleted when it ends.
# The terminal that tests and the players' pages and apps are served from the copy; every other
# terminal, the management app and the Bot go on with the venue's own data, which a test cannot
# reach. Which request belongs to it is decided in one place, request_test_session.

TEST_SESSION_HEADER = "X-Queue-Test-Session"
TEST_SESSION_ENDED_DETAIL = "测试同步已经结束，这次操作没有执行，请重新提交。"
TEST_DATABASE_PREFIX = "test-sync-"
# More than any test brings about.
TEST_EVENT_IDS = 100_000
REQUEST_TEST_SESSION = "maimai_q.test_session"


class TestSessionEnded(Exception):
    """The test sync of this request ended while it was being answered."""


def test_database_path(database_path: str, session_id: str) -> str:
    return str(Path(database_path).resolve().parent / f"{TEST_DATABASE_PREFIX}{session_id}.db")


def remove_test_database(database_path: str, session_id: str) -> None:
    path = Path(test_database_path(database_path, session_id))
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)


def remove_stale_test_databases(database_path: str) -> None:
    """What a server that stopped in the middle of a test left behind."""
    connection = connect_database(database_path)
    try:
        # A worker that starts while another one copies for a test waits for it: until then the
        # copy has no session and would be taken for a leftover.
        connection.execute("BEGIN IMMEDIATE")
        active = {
            row["session_id"] for row in connection.execute("SELECT session_id FROM test_session")
        }
        for path in Path(database_path).resolve().parent.glob(f"{TEST_DATABASE_PREFIX}*"):
            session_id = path.name[len(TEST_DATABASE_PREFIX):].split(".", 1)[0]
            if session_id not in active:
                path.unlink(missing_ok=True)
        connection.rollback()
    finally:
        connection.close()


def active_test_session() -> sqlite3.Row | None:
    with open_official_database() as connection:
        session = connection.execute("SELECT * FROM test_session WHERE id = 1").fetchone()
    if session is None:
        return None
    if session["expires_at"] <= int(time.time()):
        end_test_session(session["session_id"])
        return None
    return session


def request_test_session() -> sqlite3.Row | None:
    """The test sync this request belongs to, decided once for the whole request."""
    if not has_request_context():
        return None
    if REQUEST_TEST_SESSION not in request.environ:
        session = active_test_session()
        request.environ[REQUEST_TEST_SESSION] = (
            session if session is not None and request_belongs_to_test(session) else None
        )
    return request.environ[REQUEST_TEST_SESSION]


def is_terminal_request() -> bool:
    return request.path.startswith("/api/queue-terminal/") or (
        request.path == "/api/queue-status" and request.method == "POST"
    )


def request_belongs_to_test(session: sqlite3.Row) -> bool:
    if (
        request.path == "/healthz"
        or request.path == "/api/queue-terminal/test-session"
        or request.path.startswith(("/api/queue-management/", "/api/queue-bot/"))
    ):
        return False
    if is_terminal_request():
        if request.headers.get("X-Device-ID", "").strip() != session["device_id"]:
            return False
        # A terminal that names its test names it in everything that belongs to it; what it sends
        # without is the venue's. Terminals up to 1.1.2 name none.
        return not session["named"] or (
            request.headers.get(TEST_SESSION_HEADER, "").strip() == session["session_id"]
        )
    # Players see the test from the terminal's first upload on.
    return bool(session["visible"])


def start_test_session(device_id: str, *, named: bool) -> sqlite3.Row | None:
    """
    Copies the venue's data for [device_id] to test on, with no queue. Null when another terminal
    is testing. A test of the same terminal that is still open is dropped.
    """
    database_path = current_app.config["DATABASE_PATH"]
    now = int(time.time())
    session_id = str(uuid4())
    replaced: str | None = None
    with open_official_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute("SELECT * FROM test_session WHERE id = 1").fetchone()
        if current is not None:
            if current["expires_at"] > now and current["device_id"] != device_id:
                connection.rollback()
                return None
            replaced = current["session_id"]
        path = test_database_path(database_path, session_id)
        try:
            copy_database_for_test(database_path, path)
        except Exception:
            remove_test_database(database_path, session_id)
            raise
        leave_event_ids_to_test(connection)
        connection.execute(
            """
            INSERT INTO test_session
                (id, session_id, device_id, named, started_at, expires_at, visible)
            VALUES (1, ?, ?, ?, ?, ?, 0)
            ON CONFLICT(id) DO UPDATE SET
                session_id = excluded.session_id,
                device_id = excluded.device_id,
                named = excluded.named,
                started_at = excluded.started_at,
                expires_at = excluded.expires_at,
                visible = 0
            """,
            (
                session_id,
                device_id,
                int(named),
                now,
                now + current_app.config["TEST_SESSION_LEASE_SECONDS"],
            ),
        )
        session = connection.execute("SELECT * FROM test_session WHERE id = 1").fetchone()
        connection.commit()
    if replaced is not None:
        discard_test_data(replaced)
    return session


def leave_event_ids_to_test(connection: sqlite3.Connection) -> None:
    """
    The ids after the copy belong to the test. An app that followed the test asks for what came
    after the last id it saw; the venue's events from here on must come after all of those.
    """
    connection.execute(
        """
        INSERT INTO sqlite_sequence (name, seq)
        SELECT 'queue_event', 0
        WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'queue_event')
        """
    )
    connection.execute(
        "UPDATE sqlite_sequence SET seq = seq + ? WHERE name = 'queue_event'",
        (TEST_EVENT_IDS,),
    )


def copy_database_for_test(database_path: str, path: str) -> None:
    source = connect_database(database_path)
    target = connect_database(path)
    try:
        source.backup(target)
        target.execute("PRAGMA journal_mode = WAL")
        # The test starts with an empty queue, and nothing open of the venue's goes on in it.
        for table in (
            "test_session",
            "queue_snapshot",
            "queue_private_contact",
            "queue_event_recipient",
            "queue_event_notice",
            "terminal_command",
        ):
            target.execute(f"DELETE FROM {table}")
        target.execute(
            "UPDATE mobile_registration_session SET status = 'INVALIDATED' WHERE status = 'OPEN'"
        )
        # The pictures the test did not bring (discard_test_data).
        target.execute(
            "CREATE TABLE test_sync_avatar AS SELECT DISTINCT avatar_reference"
            " FROM player_profile WHERE avatar_reference IS NOT NULL"
        )
        target.commit()
    finally:
        target.close()
        source.close()


def extend_test_session(session_id: str, *, visible: bool) -> None:
    """[visible]: the queue was uploaded, the players are served from the copy from now on."""
    with open_official_database() as connection:
        connection.execute(
            "UPDATE test_session SET expires_at = ?, visible = MAX(visible, ?) WHERE session_id = ?",
            (
                int(time.time()) + current_app.config["TEST_SESSION_LEASE_SECONDS"],
                int(visible),
                session_id,
            ),
        )
        connection.commit()


def end_test_session(session_id: str) -> bool:
    with open_official_database() as connection:
        ended = connection.execute(
            "DELETE FROM test_session WHERE session_id = ?", (session_id,)
        ).rowcount
        connection.commit()
    discard_test_data(session_id)
    return bool(ended)


def discard_test_data(session_id: str) -> None:
    database_path = current_app.config["DATABASE_PATH"]
    path = test_database_path(database_path, session_id)
    if Path(path).is_file():

        def references(source: str, table: str) -> set[str]:
            connection = connect_database(source)
            try:
                return {
                    row["avatar_reference"]
                    for row in connection.execute(
                        f"SELECT avatar_reference FROM {table} WHERE avatar_reference IS NOT NULL"
                    )
                }
            finally:
                connection.close()

        # Uploaded in the test, and nowhere else: a picture the venue had when the test started is
        # kept also when it has another one since, as terminals may still name it.
        for reference in (
            references(path, "player_profile")
            - references(path, "test_sync_avatar")
            - references(database_path, "player_profile")
        ):
            (
                Path(current_app.config["PLAYER_AVATAR_DIRECTORY"]) / f"{reference}.webp"
            ).unlink(missing_ok=True)
    remove_test_database(database_path, session_id)


def test_session_ended_response():
    return jsonify(
        {"ok": False, "code": "TEST_SESSION_ENDED", "error": TEST_SESSION_ENDED_DETAIL}
    ), 409


def read_or_change_test_session():
    """GET, POST and DELETE /api/queue-terminal/test-session."""
    device_id = request.headers.get("X-Device-ID", "").strip()
    if not device_id or len(device_id) > 128:
        return jsonify({"ok": False, "error": "终端编号无效。"}), 400
    if request.method == "DELETE":
        session = active_test_session()
        if session is not None and session["device_id"] == device_id:
            supplied = request.headers.get(TEST_SESSION_HEADER, "").strip()
            if not supplied or supplied == session["session_id"]:
                end_test_session(session["session_id"])
        return jsonify({"ok": True, "active": None})
    if request.method == "POST":
        session = start_test_session(device_id, named=True)
        if session is None:
            return jsonify(
                {
                    "ok": False,
                    "code": "TEST_SESSION_BUSY",
                    "error": "另一台终端正在测试同步，结束后才能开始。",
                }
            ), 409
        return jsonify({"ok": True, "active": serialize_test_session(session, device_id)}), 201
    session = active_test_session()
    if (
        session is not None
        and session["device_id"] == device_id
        and request.headers.get(TEST_SESSION_HEADER, "").strip() == session["session_id"]
    ):
        # The terminal looks after its test: it stays open also while its queue does not go through.
        extend_test_session(session["session_id"], visible=False)
        session = active_test_session()
    with open_official_database() as connection:
        row = connection.execute(
            "SELECT device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
    official = None
    if row is not None:
        snapshot = json.loads(row["payload"])
        official = {
            "online": int(time.time()) - row["received_at"]
            <= current_app.config["ONLINE_TIMEOUT_SECONDS"],
            "this_terminal": row["device_id"] == device_id,
            "registration_count": len(list(snapshot_registration_ids(snapshot))),
        }
    return jsonify(
        {
            "ok": True,
            "active": serialize_test_session(session, device_id) if session else None,
            "official": official,
        }
    )


def serialize_test_session(session: sqlite3.Row, device_id: str) -> dict[str, Any]:
    return {
        "session_id": session["session_id"] if session["device_id"] == device_id else None,
        "this_terminal": session["device_id"] == device_id,
        "started_at": session["started_at"] * 1000,
        "expires_at": session["expires_at"] * 1000,
        "lease_seconds": current_app.config["TEST_SESSION_LEASE_SECONDS"],
    }


def shows_test_data(snapshot: dict[str, Any]) -> bool:
    return bool(snapshot.get("test_data", False)) or request_test_session() is not None


def generate_venue_code(connection: sqlite3.Connection) -> str:
    for _ in range(128):
        candidate = "".join(
            secrets.choice(VENUE_CODE_ALPHABET) for _ in range(VENUE_CODE_LENGTH)
        )
        if connection.execute(
            "SELECT 1 FROM venue WHERE venue_code = ?", (candidate,)
        ).fetchone() is None:
            return candidate
    raise RuntimeError("无法生成唯一机厅编号")


def initialize_database(database_path: str, *, profile_scope_id: str = "default") -> None:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    try:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA secure_delete = ON")
        # Gunicorn workers import the app concurrently. Serialize schema inspection and
        # ALTER TABLE statements so two fresh workers cannot add the same column.
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS venue (
                venue_id TEXT PRIMARY KEY,
                venue_code TEXT NOT NULL UNIQUE,
                profile_scope_id TEXT NOT NULL UNIQUE,
                display_name TEXT,
                business_hours_json TEXT,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )
            """
        )
        venue_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(venue)")
        }
        if "business_hours_json" not in venue_columns:
            connection.execute(
                "ALTER TABLE venue ADD COLUMN business_hours_json TEXT"
            )
        # The terminal's settings, kept for the venue and not for a terminal: a replaced or reset
        # terminal has a new id, and gets them back (docs/plans/settings-sync-plan-2026-11.md).
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS venue_synced_settings (
                venue_id TEXT PRIMARY KEY,
                settings_json TEXT NOT NULL,
                revision INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                terminal_id TEXT NOT NULL,
                FOREIGN KEY(venue_id) REFERENCES venue(venue_id)
            )
            """
        )
        # Every replaced version, as it was stored, readable or not: a mistake at a terminal
        # must not lose the venue's settings (maintainer, 2026-11-30).
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS venue_synced_settings_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                venue_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                settings_json TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                terminal_id TEXT NOT NULL,
                replaced_at INTEGER NOT NULL,
                replaced_by_terminal_id TEXT NOT NULL
            )
            """
        )
        active_venue = connection.execute(
            "SELECT venue_id FROM venue WHERE profile_scope_id = ?",
            (profile_scope_id,),
        ).fetchone()
        if active_venue is None:
            now = int(time.time())
            connection.execute(
                """
                INSERT INTO venue
                    (venue_id, venue_code, profile_scope_id, display_name,
                     created_at, updated_at)
                VALUES (?, ?, ?, NULL, ?, ?)
                """,
                (
                    str(uuid4()),
                    generate_venue_code(connection),
                    profile_scope_id,
                    now,
                    now,
                ),
            )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS registered_terminal (
                terminal_id TEXT PRIMARY KEY,
                venue_id TEXT NOT NULL,
                display_name TEXT,
                role TEXT NOT NULL DEFAULT 'AUTHORITATIVE',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                last_seen_at INTEGER,
                FOREIGN KEY(venue_id) REFERENCES venue(venue_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS queue_snapshot (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                queue_id TEXT NOT NULL,
                revision INTEGER NOT NULL,
                payload TEXT NOT NULL,
                device_id TEXT NOT NULL,
                instance_id TEXT NOT NULL,
                instance_generation INTEGER NOT NULL,
                venue_id TEXT,
                received_at INTEGER NOT NULL
            )
            """
        )
        queue_snapshot_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(queue_snapshot)")
        }
        for column_name, declaration in (
            ("instance_id", "TEXT NOT NULL DEFAULT ''"),
            ("instance_generation", "INTEGER NOT NULL DEFAULT 0"),
            ("venue_id", "TEXT"),
        ):
            if column_name not in queue_snapshot_columns:
                connection.execute(
                    f"ALTER TABLE queue_snapshot ADD COLUMN {column_name} {declaration}"
                )
        connection.execute(
            """
            UPDATE queue_snapshot
            SET instance_id = device_id
            WHERE instance_id = ''
            """
        )
        connection.execute(
            """
            UPDATE queue_snapshot
            SET venue_id = (
                SELECT venue_id FROM venue WHERE profile_scope_id = ?
            )
            WHERE venue_id IS NULL
            """,
            (profile_scope_id,),
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS terminal_command (
                command_id TEXT PRIMARY KEY,
                device_id TEXT NOT NULL,
                command_type TEXT NOT NULL,
                payload TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                completed_at INTEGER,
                result_detail TEXT,
                result_registration_id TEXT,
                claimed_at INTEGER,
                claimed_terminal TEXT,
                claimed_instance TEXT,
                result_source TEXT
            )
            """
        )
        terminal_command_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(terminal_command)")
        }
        for column_name, declaration in (
            ("claimed_at", "INTEGER"),
            ("claimed_terminal", "TEXT"),
            ("claimed_instance", "TEXT"),
            ("result_registration_id", "TEXT"),
            ("result_source", "TEXT"),
        ):
            if column_name not in terminal_command_columns:
                connection.execute(
                    f"ALTER TABLE terminal_command ADD COLUMN {column_name} {declaration}"
                )
        connection.execute(
            """
            UPDATE terminal_command
            SET result_source = CASE
                WHEN status = 'REJECTED' AND result_detail IN (?, ?) THEN ?
                WHEN status != 'PENDING' THEN ?
                ELSE NULL
            END
            WHERE result_source IS NULL
            """,
            (
                COMMAND_TIMEOUT_DETAIL,
                LEGACY_COMMAND_TIMEOUT_DETAIL,
                RESULT_SOURCE_SERVER_TIMEOUT,
                RESULT_SOURCE_TERMINAL,
            ),
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS terminal_command_pending
            ON terminal_command(device_id, status, created_at)
            """
        )
        pending_profile_commands = connection.execute(
            """
            SELECT command_id, device_id, command_type,
                   json_extract(payload, '$.profile_id') AS profile_id
            FROM terminal_command
            WHERE status = 'PENDING' AND command_type = 'UPDATE_PLAYER_PROFILE'
            ORDER BY created_at, command_id
            """
        ).fetchall()
        seen_pending_profiles: set[tuple[str, str, str]] = set()
        duplicate_pending_command_ids = []
        for command_id, device_id, command_type, profile_id in pending_profile_commands:
            identity = (device_id, command_type, profile_id or "")
            if identity in seen_pending_profiles:
                duplicate_pending_command_ids.append((int(time.time()), command_id))
            else:
                seen_pending_profiles.add(identity)
        connection.executemany(
            """
            UPDATE terminal_command
            SET status = 'REJECTED', completed_at = ?,
                result_detail = '检测到重复的待处理命令，请重新提交。',
                result_source = ?
            WHERE command_id = ?
            """,
            [
                (completed_at, RESULT_SOURCE_SERVER_MIGRATION, command_id)
                for completed_at, command_id in duplicate_pending_command_ids
            ],
        )
        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS terminal_command_one_pending_profile
            ON terminal_command(
                device_id,
                command_type,
                json_extract(payload, '$.profile_id')
            )
            WHERE status = 'PENDING'
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_profile (
                device_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                nickname TEXT NOT NULL,
                gender TEXT NOT NULL,
                default_preference TEXT NOT NULL,
                qq_number TEXT,
                usage_count INTEGER NOT NULL,
                last_used_at INTEGER,
                recent_usage_at TEXT NOT NULL DEFAULT '[]',
                qq_visibility TEXT NOT NULL DEFAULT 'TERMINAL_ONLY',
                notification_enabled INTEGER NOT NULL DEFAULT 1,
                notify_queue_changes INTEGER NOT NULL DEFAULT 1,
                notify_playing_position INTEGER NOT NULL DEFAULT 0,
                notify_online_check_in INTEGER NOT NULL DEFAULT 1,
                notify_absence INTEGER NOT NULL DEFAULT 1,
                notify_machine_status INTEGER NOT NULL DEFAULT 0,
                notify_turn INTEGER,
                notify_check_in INTEGER,
                notify_registration INTEGER,
                notify_venue INTEGER,
                setup_version INTEGER NOT NULL DEFAULT 0,
                profile_revision INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL,
                profile_updated_at INTEGER NOT NULL,
                public_player_id TEXT,
                avatar_reference TEXT,
                web_account_bound INTEGER NOT NULL DEFAULT 0,
                terminal_editing_allowed INTEGER NOT NULL DEFAULT 1,
                visited_venues_public INTEGER NOT NULL DEFAULT 1,
                web_profile_revision INTEGER NOT NULL DEFAULT 0,
                paired_machine_queueing_introduced INTEGER NOT NULL DEFAULT 0,
                last_allows_passing INTEGER NOT NULL DEFAULT 0,
                passing_introduced INTEGER NOT NULL DEFAULT 0,
                last_joined_machine TEXT,
                last_joined_at INTEGER,
                received_at INTEGER NOT NULL,
                PRIMARY KEY(device_id, profile_id)
            )
            """
        )
        player_profile_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(player_profile)")
        }
        for column_name, declaration in (
            ("qq_visibility", "TEXT NOT NULL DEFAULT 'TERMINAL_ONLY'"),
            ("notification_enabled", "INTEGER NOT NULL DEFAULT 1"),
            ("notify_queue_changes", "INTEGER NOT NULL DEFAULT 1"),
            ("notify_playing_position", "INTEGER NOT NULL DEFAULT 0"),
            ("notify_online_check_in", "INTEGER NOT NULL DEFAULT 1"),
            ("notify_absence", "INTEGER NOT NULL DEFAULT 1"),
            ("notify_machine_status", "INTEGER NOT NULL DEFAULT 0"),
            ("notify_turn", "INTEGER"),
            ("notify_check_in", "INTEGER"),
            ("notify_registration", "INTEGER"),
            ("notify_venue", "INTEGER"),
            ("setup_version", "INTEGER NOT NULL DEFAULT 0"),
            ("profile_revision", "INTEGER NOT NULL DEFAULT 1"),
            ("public_player_id", "TEXT"),
            ("avatar_reference", "TEXT"),
            ("web_account_bound", "INTEGER NOT NULL DEFAULT 0"),
            ("terminal_editing_allowed", "INTEGER NOT NULL DEFAULT 1"),
            ("visited_venues_public", "INTEGER NOT NULL DEFAULT 1"),
            ("web_profile_revision", "INTEGER NOT NULL DEFAULT 0"),
            ("recent_usage_at", "TEXT NOT NULL DEFAULT '[]'"),
            ("paired_machine_queueing_introduced", "INTEGER NOT NULL DEFAULT 0"),
            ("last_allows_passing", "INTEGER NOT NULL DEFAULT 0"),
            ("passing_introduced", "INTEGER NOT NULL DEFAULT 0"),
            ("last_joined_machine", "TEXT"),
            ("last_joined_at", "INTEGER"),
        ):
            if column_name not in player_profile_columns:
                connection.execute(
                    f"ALTER TABLE player_profile ADD COLUMN {column_name} {declaration}"
                )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS player_profile_qq
            ON player_profile(device_id, qq_number)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_public_id_alias (
                profile_scope_id TEXT NOT NULL,
                public_player_id TEXT NOT NULL,
                canonical_profile_id TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                PRIMARY KEY(profile_scope_id, public_player_id)
            )
            """
        )
        normalize_existing_player_public_ids(connection)
        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS player_profile_unique_public_id
            ON player_profile(device_id, public_player_id)
            WHERE public_player_id IS NOT NULL
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS test_session (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                session_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                named INTEGER NOT NULL,
                started_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                visible INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS current_player_profile (
                profile_scope_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                PRIMARY KEY(profile_scope_id, profile_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_account (
                account_id TEXT PRIMARY KEY,
                profile_scope_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                password_salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                password_changed_at INTEGER NOT NULL,
                UNIQUE(profile_scope_id, profile_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_web_session (
                session_id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                csrf_hash TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                last_seen_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                revoked_at INTEGER,
                FOREIGN KEY(account_id) REFERENCES player_account(account_id)
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS player_web_session_account
            ON player_web_session(account_id, expires_at)
            """
        )
        player_web_session_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(player_web_session)")
        }
        if "client" not in player_web_session_columns:
            connection.execute(
                "ALTER TABLE player_web_session "
                "ADD COLUMN client TEXT NOT NULL DEFAULT 'WEB'"
            )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_binding_session (
                binding_id TEXT PRIMARY KEY,
                profile_scope_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                created_by_terminal TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                consumed_at INTEGER,
                invalidated_at INTEGER,
                check_in INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        player_binding_session_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(player_binding_session)")
        }
        if "check_in" not in player_binding_session_columns:
            connection.execute(
                "ALTER TABLE player_binding_session "
                "ADD COLUMN check_in INTEGER NOT NULL DEFAULT 0"
            )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS player_binding_session_profile
            ON player_binding_session(profile_scope_id, profile_id, expires_at)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS pending_player_profile_sync (
                profile_scope_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                PRIMARY KEY(profile_scope_id, profile_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS deleted_player_profile (
                profile_scope_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                deleted_at INTEGER NOT NULL,
                command_id TEXT NOT NULL,
                PRIMARY KEY(profile_scope_id, profile_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_profile_creation_session (
                session_id TEXT PRIMARY KEY,
                session_token TEXT NOT NULL UNIQUE,
                profile_scope_id TEXT NOT NULL,
                created_by_terminal TEXT NOT NULL,
                created_instance_id TEXT NOT NULL DEFAULT '',
                created_instance_generation INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                status TEXT NOT NULL,
                consumed_at INTEGER,
                profile_id TEXT,
                account_id TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS player_profile_creation_session_expiry
            ON player_profile_creation_session(expires_at, consumed_at)
            """
        )
        player_profile_creation_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(player_profile_creation_session)"
            )
        }
        for column_name, declaration in (
            ("created_instance_id", "TEXT NOT NULL DEFAULT ''"),
            ("created_instance_generation", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if column_name not in player_profile_creation_columns:
                connection.execute(
                    "ALTER TABLE player_profile_creation_session "
                    f"ADD COLUMN {column_name} {declaration}"
                )
        # Sessions created before runtime-instance binding was introduced used
        # the stable terminal ID as their effective instance identity. Backfill
        # that compatibility value so an in-flight QR is not invalidated merely
        # because the server schema was upgraded.
        connection.execute(
            """
            UPDATE player_profile_creation_session
            SET created_instance_id = created_by_terminal
            WHERE created_instance_id = ''
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_auth_limit (
                action TEXT NOT NULL,
                subject_hash TEXT NOT NULL,
                window_started_at INTEGER NOT NULL,
                failure_count INTEGER NOT NULL,
                blocked_until INTEGER,
                PRIMARY KEY(action, subject_hash)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS service_identity (
                profile_scope_id TEXT PRIMARY KEY,
                bot_qq TEXT NOT NULL,
                bot_version TEXT,
                bot_version_updated_at INTEGER,
                website_version TEXT,
                website_version_updated_at INTEGER,
                updated_at INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS release_check (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                repository TEXT NOT NULL,
                release_tag TEXT,
                components TEXT,
                succeeded_at INTEGER,
                attempted_at INTEGER NOT NULL,
                failed INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        service_identity_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(service_identity)")
        }
        for column_name, declaration in (
            ("bot_version", "TEXT"),
            ("bot_version_updated_at", "INTEGER"),
            ("website_version", "TEXT"),
            ("website_version_updated_at", "INTEGER"),
        ):
            if column_name not in service_identity_columns:
                connection.execute(
                    f"ALTER TABLE service_identity ADD COLUMN {column_name} {declaration}"
                )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS mobile_registration_session (
                session_id TEXT PRIMARY KEY,
                session_token TEXT NOT NULL UNIQUE,
                queue_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                machine_id TEXT NOT NULL,
                machine_stable_id TEXT,
                status TEXT NOT NULL,
                command_id TEXT,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                submitted_at INTEGER,
                UNIQUE(command_id)
            )
            """
        )
        mobile_registration_session_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(mobile_registration_session)"
            )
        }
        if "machine_stable_id" not in mobile_registration_session_columns:
            connection.execute(
                "ALTER TABLE mobile_registration_session "
                "ADD COLUMN machine_stable_id TEXT"
            )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS mobile_registration_session_expiry
            ON mobile_registration_session(expires_at, submitted_at)
            """
        )
        duplicate_profile_contacts = connection.execute(
            """
            SELECT device_id, qq_number
            FROM player_profile
            WHERE qq_number IS NOT NULL
            GROUP BY device_id, qq_number
            HAVING COUNT(*) > 1
            """
        ).fetchall()
        connection.executemany(
            """
            UPDATE player_profile
            SET qq_number = NULL
            WHERE device_id = ? AND qq_number = ?
            """,
            duplicate_profile_contacts,
        )
        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS player_profile_unique_qq
            ON player_profile(device_id, qq_number)
            WHERE qq_number IS NOT NULL
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS queue_event (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                queue_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                occurred_at INTEGER NOT NULL,
                machine_id TEXT,
                machine_stable_id TEXT,
                machine_name TEXT,
                event_type TEXT NOT NULL,
                title TEXT NOT NULL,
                detail TEXT NOT NULL,
                operation_source TEXT NOT NULL DEFAULT 'ON_SITE_TERMINAL',
                notification_categories TEXT NOT NULL DEFAULT '[]',
                registration_ids TEXT NOT NULL,
                UNIQUE(queue_id, event_id)
            )
            """
        )
        queue_event_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(queue_event)")
        }
        if "operation_source" not in queue_event_columns:
            connection.execute(
                """
                ALTER TABLE queue_event
                ADD COLUMN operation_source TEXT NOT NULL DEFAULT 'ON_SITE_TERMINAL'
                """
            )
        if "notification_categories" not in queue_event_columns:
            connection.execute(
                """
                ALTER TABLE queue_event
                ADD COLUMN notification_categories TEXT NOT NULL DEFAULT '[]'
                """
            )
        if "machine_stable_id" not in queue_event_columns:
            connection.execute(
                """
                ALTER TABLE queue_event
                ADD COLUMN machine_stable_id TEXT
                """
            )
        if "machine_name" not in queue_event_columns:
            connection.execute(
                """
                ALTER TABLE queue_event
                ADD COLUMN machine_name TEXT
                """
            )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS queue_event_queue_order
            ON queue_event(queue_id, id DESC)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS queue_event_recipient (
                queue_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                registration_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                qq_number TEXT NOT NULL,
                stored_at INTEGER NOT NULL,
                for_bot INTEGER NOT NULL DEFAULT 1,
                for_app INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY(queue_id, event_id, registration_id)
            )
            """
        )
        event_recipient_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(queue_event_recipient)")
        }
        if "stored_at" not in event_recipient_columns:
            connection.execute(
                "ALTER TABLE queue_event_recipient ADD COLUMN stored_at INTEGER"
            )
        for column_name in ("for_bot", "for_app"):
            if column_name not in event_recipient_columns:
                connection.execute(
                    "ALTER TABLE queue_event_recipient "
                    f"ADD COLUMN {column_name} INTEGER NOT NULL DEFAULT 1"
                )
        connection.execute(
            "UPDATE queue_event_recipient SET stored_at = ? WHERE stored_at IS NULL",
            (int(time.time()),),
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS queue_event_recipient_queue
            ON queue_event_recipient(queue_id, event_id)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS queue_event_recipient_retention
            ON queue_event_recipient(stored_at)
            """
        )
        # What one player is told about one registration, in words of its own (player_notices
        # of the events, terminals after 1.1.0).
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS queue_event_notice (
                queue_id TEXT NOT NULL,
                event_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                registration_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                qq_number TEXT NOT NULL,
                kind TEXT NOT NULL,
                category TEXT NOT NULL,
                topic TEXT NOT NULL,
                title TEXT NOT NULL,
                text TEXT NOT NULL,
                later_text TEXT,
                quiet INTEGER NOT NULL,
                stored_at INTEGER NOT NULL,
                pushed_at INTEGER,
                PRIMARY KEY(queue_id, event_id, position, registration_id)
            )
            """
        )
        event_notice_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(queue_event_notice)")
        }
        if "pushed_at" not in event_notice_columns:
            # When the notice was taken up for the website's push notifications: each is sent
            # once, by whichever server process gets it first.
            connection.execute("ALTER TABLE queue_event_notice ADD COLUMN pushed_at INTEGER")
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS queue_event_notice_profile
            ON queue_event_notice(profile_id, queue_id, event_id)
            """
        )
        # The browsers that receive the website's push notifications of a player account (1.2.0).
        # Each belongs to the account signed in when it was saved, and to that session: signing
        # out ends it. Only the push job reads them; no answer and no log shows them.
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS player_push_subscription (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                session_id TEXT,
                endpoint TEXT NOT NULL UNIQUE,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                user_agent TEXT,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                last_success_at INTEGER,
                failure_count INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS player_push_subscription_account
            ON player_push_subscription(account_id, updated_at)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS player_push_subscription_session
            ON player_push_subscription(session_id)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS queue_event_notice_retention
            ON queue_event_notice(stored_at)
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS retired_queue (
                queue_id TEXT PRIMARY KEY,
                retired_at INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS queue_private_contact (
                queue_id TEXT NOT NULL,
                registration_id TEXT NOT NULL,
                player_id TEXT NOT NULL,
                qq_number TEXT NOT NULL,
                updated_at INTEGER NOT NULL,
                PRIMARY KEY(queue_id, registration_id),
                UNIQUE(queue_id, player_id)
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS queue_private_contact_qq
            ON queue_private_contact(queue_id, qq_number)
            """
        )
        connection.commit()
    finally:
        connection.close()


def register_routes(app: Flask) -> None:
    @app.before_request
    def refuse_requests_of_an_ended_test():
        supplied = request.headers.get(TEST_SESSION_HEADER, "").strip()
        if not supplied or request.path == "/api/queue-terminal/test-session":
            return None
        session = request_test_session()
        if is_terminal_request() and (session is None or session["session_id"] != supplied):
            return test_session_ended_response()
        return None

    @app.errorhandler(TestSessionEnded)
    def test_session_ended(_error):
        return test_session_ended_response()

    @app.after_request
    def add_response_headers(response):
        origin = current_app.config["CORS_ORIGIN"]
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = (
            "Authorization, Content-Type, X-Device-ID, X-Queue-Schema-Version, "
            "X-Queue-Venue-ID, X-CSRF-Token, "
            "X-Queue-Sync-Mode, X-Queue-Test-Session, X-Terminal-Instance-ID, "
            "X-Terminal-Instance-Generation"
        )
        if origin:
            response.headers["Access-Control-Allow-Credentials"] = "true"
        if request.path.startswith("/api/player-avatars/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            response.headers.pop("Pragma", None)
        else:
            response.headers["Cache-Control"] = "no-store, max-age=0"
            response.headers["Pragma"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Vary"] = "Origin"
        return response

    @app.errorhandler(413)
    def payload_too_large(_error):
        message = (
            "头像文件不能超过 8 MB。"
            if request.path == "/api/player-account/avatar"
            else "队列数据超过大小限制。"
        )
        return jsonify({"ok": False, "error": message}), 413

    @app.errorhandler(UnstorableRequestJson)
    def unstorable_request_json(_error):
        return jsonify({"ok": False, "error": UNSTORABLE_REQUEST_JSON_DETAIL}), 400

    @app.get("/healthz")
    def health():
        try:
            with open_database() as connection:
                connection.execute("SELECT 1").fetchone()
                for table_name, required_columns in REQUIRED_DATABASE_COLUMNS.items():
                    actual_columns = {
                        row[1]
                        for row in connection.execute(
                            f"PRAGMA table_info({table_name})"
                        )
                    }
                    if not required_columns <= actual_columns:
                        return jsonify(
                            {
                                "status": "error",
                                "service": "maimai-queue-status",
                                "error": "database_schema_not_ready",
                            }
                        ), 503
        except sqlite3.Error:
            return jsonify(
                {
                    "status": "error",
                    "service": "maimai-queue-status",
                    "error": "database_unavailable",
                }
            ), 503
        return jsonify({"status": "ok", "service": "maimai-queue-status"})

    @app.route("/api/queue-status", methods=["GET", "POST", "OPTIONS"])
    def queue_status():
        if request.method == "OPTIONS":
            return "", 204
        if request.method == "GET":
            return read_snapshot()
        return publish_snapshot()

    @app.get("/api/queue-management/overview")
    def queue_management_overview():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return read_management_overview()

    @app.patch("/api/queue-management/terminal-policy")
    def queue_management_update_terminal_policy():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_terminal_policy_command()

    @app.patch("/api/queue-management/terminal-settings")
    def queue_management_update_terminal_settings():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_terminal_settings_command()

    @app.patch("/api/queue-management/registration-availability")
    def queue_management_update_registration_availability():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_registration_availability_command()

    @app.patch("/api/queue-management/machine-status")
    def queue_management_update_machine_status():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_machine_status_command()

    @app.post("/api/queue-management/commands")
    def queue_management_create_command():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_queue_command()

    @app.post("/api/queue-management/queue-commands")
    def queue_management_create_queue_command():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_queue_operation_command()

    @app.post("/api/queue-management/terminal-actions")
    def queue_management_create_terminal_action():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_terminal_queue_action()

    @app.post("/api/queue-management/queue-reorders")
    def queue_management_create_queue_reorder():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_queue_reorder_command()

    @app.post("/api/queue-management/registrations")
    def queue_management_create_registration():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_registration_command()

    @app.get("/api/queue-management/commands/<command_id>")
    def queue_management_command(command_id: str):
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return read_management_command(command_id)

    @app.patch("/api/queue-management/profiles/<profile_id>")
    def queue_management_update_profile(profile_id: str):
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_profile_update_command(profile_id, operation_source="MANAGEMENT_APP")

    @app.delete("/api/queue-management/profiles/<profile_id>")
    def queue_management_delete_profile(profile_id: str):
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return create_management_profile_delete_command(profile_id)

    @app.post("/api/queue-management/profiles/<profile_id>/password")
    def queue_management_update_password(profile_id: str):
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return update_management_player_password(profile_id)

    @app.get("/api/queue-logs")
    def queue_logs():
        return read_queue_logs()

    @app.get("/api/queue-management/logs")
    def queue_management_logs():
        authorization_error = authorize_management()
        if authorization_error is not None:
            return authorization_error
        return read_queue_logs()

    @app.get("/api/queue-versions")
    def queue_versions():
        return read_queue_versions()

    # One version list for every client (maintainer, 2026-11-28): the website, the management
    # app and the terminal read this; /api/queue-versions stays for 1.0.0 clients.
    @app.get("/api/versions")
    def versions():
        return read_versions()

    @app.route("/api/queue-terminal/installation", methods=["GET", "POST"])
    def queue_terminal_installation():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        return read_or_update_terminal_installation()

    @app.route("/api/queue-terminal/venue-settings", methods=["GET", "PUT"])
    def queue_terminal_venue_settings():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return read_or_update_venue_settings()

    @app.route("/api/queue-terminal/synced-settings", methods=["GET", "PUT"])
    def queue_terminal_synced_settings():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return read_or_update_synced_settings()

    @app.post("/api/queue-terminal/player-bindings")
    def queue_terminal_create_player_binding():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return create_player_binding_session()

    @app.post("/api/queue-terminal/player-profile-sessions")
    def queue_terminal_create_player_profile_session():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return create_player_profile_creation_session()

    @app.get("/api/player-account/bindings/<binding_token>")
    def player_account_binding(binding_token: str):
        return read_player_binding_session(binding_token)

    @app.post("/api/player-account/bindings/<binding_token>/complete")
    def player_account_complete_binding(binding_token: str):
        return complete_player_binding_session(binding_token)

    @app.get("/api/player-profile-creation/sessions/<session_token>")
    def player_profile_creation_session(session_token: str):
        return read_player_profile_creation_session(session_token)

    @app.post("/api/player-profile-creation/sessions/<session_token>/complete")
    def player_profile_creation_complete(session_token: str):
        return complete_player_profile_creation_session(session_token)

    @app.post("/api/player-account/login")
    def player_account_login():
        return login_player_account()

    @app.post("/api/player-account/login-lookup")
    def player_account_login_lookup():
        return lookup_player_account_login()

    @app.get("/api/player-account")
    def player_account_current():
        return read_current_player_account()

    @app.patch("/api/player-account/profile")
    def player_account_update_profile():
        return update_current_player_account_profile()

    @app.post("/api/player-account/avatar")
    def player_account_update_avatar():
        return update_current_player_account_avatar()

    @app.get("/api/player-avatars/<avatar_reference>.webp")
    def player_avatar(avatar_reference: str):
        return read_player_avatar(avatar_reference)

    @app.post("/api/player-account/password")
    def player_account_update_password():
        return update_current_player_account_password()

    @app.get("/api/player-account/queue")
    def player_account_queue():
        return read_current_player_account_queue()

    @app.post("/api/player-account/queue-commands")
    def player_account_queue_command():
        return create_player_account_queue_operation_command()

    @app.post("/api/player-account/logout")
    def player_account_logout():
        return logout_player_account()

    @app.get("/api/player-account/status")
    def player_account_status():
        return read_current_player_account_status()

    @app.get("/api/player-account/push/public-key")
    def player_account_push_public_key():
        return read_push_public_key()

    @app.route("/api/player-account/push/subscriptions", methods=["POST", "DELETE"])
    def player_account_push_subscriptions():
        if request.method == "DELETE":
            return delete_push_subscription()
        return save_push_subscription()

    @app.get("/api/player-account/push/subscriptions/status")
    def player_account_push_subscription_status():
        return read_push_subscription_status()

    @app.route("/api/queue-bot/players", methods=["GET", "POST"])
    def queue_bot_players():
        authorization_error = authorize_bot_link()
        if authorization_error is not None:
            return authorization_error
        return read_bot_players()

    @app.route("/api/queue-bot/events", methods=["GET", "POST"])
    def queue_bot_events():
        authorization_error = authorize_bot_link()
        if authorization_error is not None:
            return authorization_error
        return read_bot_events()

    @app.route("/api/queue-bot/profiles", methods=["GET", "POST"])
    def queue_bot_profiles():
        authorization_error = authorize_bot_link()
        if authorization_error is not None:
            return authorization_error
        return read_bot_profiles()

    @app.patch("/api/queue-bot/profiles/<profile_id>")
    def queue_bot_update_profile(profile_id: str):
        authorization_error = authorize_bot_link()
        if authorization_error is not None:
            return authorization_error
        return create_profile_update_command(profile_id)

    @app.post("/api/queue-bot/queue-commands")
    def queue_bot_create_queue_command():
        authorization_error = authorize_bot_link()
        if authorization_error is not None:
            return authorization_error
        return create_bot_queue_operation_command()

    @app.get("/api/queue-bot/commands/<command_id>")
    def queue_bot_command(command_id: str):
        authorization_error = authorize_bot_link()
        if authorization_error is not None:
            return authorization_error
        return read_bot_command(command_id)

    @app.post("/api/queue-bot/identity")
    def queue_bot_identity():
        authorization_error = authorize_bot()
        if authorization_error is not None:
            return authorization_error
        return update_bot_identity()

    @app.post("/api/queue-online/profile")
    def queue_online_profile():
        return read_online_profile()

    @app.post("/api/queue-online/join")
    def queue_online_join():
        return create_website_join_command()

    @app.get("/api/queue-online/commands/<command_id>")
    def queue_online_command(command_id: str):
        return read_website_command(command_id)

    @app.get("/api/queue-terminal/commands")
    def queue_terminal_commands():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return read_terminal_commands()

    @app.route("/api/queue-terminal/test-session", methods=["GET", "POST", "DELETE"])
    def queue_terminal_test_session():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return read_or_change_test_session()

    @app.get("/api/queue-terminal/profiles")
    def queue_terminal_profiles():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return read_synced_profiles(allow_qq_filter=False)

    @app.post("/api/queue-terminal/mobile-registration-sessions")
    def queue_terminal_create_mobile_registration_session():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return create_mobile_registration_session()

    @app.get("/api/queue-terminal/on-site-code")
    def queue_terminal_on_site_code():
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return read_on_site_code_settings()

    @app.post("/api/queue-mobile/on-site")
    def queue_mobile_on_site():
        return open_on_site_code()

    @app.get("/api/queue-mobile/sessions/<session_token>")
    def queue_mobile_registration_session(session_token: str):
        return read_mobile_registration_session(session_token)

    @app.post("/api/queue-mobile/sessions/<session_token>/submit")
    def queue_mobile_registration_submit(session_token: str):
        return submit_mobile_registration_session(session_token)

    @app.get("/api/queue-mobile/sessions/<session_token>/result")
    def queue_mobile_registration_result(session_token: str):
        return read_mobile_registration_result(session_token)

    @app.post("/api/queue-terminal/commands/<command_id>/result")
    def queue_terminal_command_result(command_id: str):
        authorization_error = authorize_terminal()
        if authorization_error is not None:
            return authorization_error
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        return complete_terminal_command(command_id)


def player_account_token_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def player_avatar_url(avatar_reference: Any) -> str | None:
    if not isinstance(avatar_reference, str):
        return None
    reference = avatar_reference.strip()
    if PLAYER_AVATAR_REFERENCE_PATTERN.fullmatch(reference) is None:
        return None
    origin = current_app.config.get("CORS_ORIGIN", "").strip().rstrip("/")
    if not origin:
        origin = request.host_url.rstrip("/")
    return f"{origin}/api/player-avatars/{reference}.webp"


def avatar_reference_from_wire(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 512:
        raise ValidationError("avatar_url 无效。")
    candidate = value.strip()
    if not candidate:
        return None
    if PLAYER_AVATAR_REFERENCE_PATTERN.fullmatch(candidate):
        return candidate
    parsed = urlsplit(candidate)
    if parsed.query or parsed.fragment or parsed.path is None:
        raise ValidationError("avatar_url 无效。")
    match = re.fullmatch(r"/api/player-avatars/([0-9a-f]{64})\.webp", parsed.path)
    if match is None:
        raise ValidationError("avatar_url 无效。")
    return match.group(1)


def normalize_avatar_upload(raw: bytes) -> bytes:
    if not raw or len(raw) > MAX_AVATAR_UPLOAD_BYTES:
        raise ValidationError("头像文件不能超过 8 MB。", code="AVATAR_TOO_LARGE")
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
    except ImportError as error:
        raise ValidationError(
            "服务端暂未启用头像处理，请联系管理员。", code="AVATAR_UNAVAILABLE"
        ) from error
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            source = Image.open(BytesIO(raw))
            if source.width <= 0 or source.height <= 0:
                raise ValidationError("头像图片尺寸无效。", code="AVATAR_INVALID")
            if source.width * source.height > MAX_AVATAR_SOURCE_PIXELS:
                raise ValidationError("头像图片分辨率过大，请选择较小的图片。", code="AVATAR_INVALID")
            source.load()
        normalized = ImageOps.fit(
            source.convert("RGBA" if "A" in source.getbands() else "RGB"),
            (PLAYER_AVATAR_EDGE_PIXELS, PLAYER_AVATAR_EDGE_PIXELS),
            method=Image.Resampling.LANCZOS,
            centering=(0.5, 0.5),
        )
        output = BytesIO()
        normalized.save(output, format="WEBP", quality=88, method=6)
        result = output.getvalue()
    except ValidationError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
    ) as error:
        raise ValidationError("无法读取这张图片，请选择常见的图片文件。", code="AVATAR_INVALID") from error
    if not result or len(result) > MAX_AVATAR_UPLOAD_BYTES:
        raise ValidationError("头像处理后文件过大，请选择尺寸更小的图片。", code="AVATAR_TOO_LARGE")
    return result


def persist_avatar_bytes(avatar_reference: str, content: bytes) -> Path:
    directory = Path(current_app.config["PLAYER_AVATAR_DIRECTORY"])
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{avatar_reference}.webp"
    if path.is_file():
        return path
    temporary_path = directory / f".{avatar_reference}.{secrets.token_hex(8)}.tmp"
    try:
        with temporary_path.open("xb") as output:
            output.write(content)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return path


def read_player_avatar(avatar_reference: str):
    if PLAYER_AVATAR_REFERENCE_PATTERN.fullmatch(avatar_reference) is None:
        return jsonify({"ok": False, "error": "头像不存在。"}), 404
    path = Path(current_app.config["PLAYER_AVATAR_DIRECTORY"]) / f"{avatar_reference}.webp"
    if not path.is_file():
        return jsonify({"ok": False, "error": "头像不存在。"}), 404
    return send_file(path, mimetype="image/webp", max_age=31536000, conditional=True)


def invalidate_player_account_for_profile(
    connection: sqlite3.Connection,
    *,
    profile_scope_id: str,
    profile_id: str,
    now: int,
    only_with_account: bool = False,
) -> None:
    """Invalidate stale web credentials when a profile is no longer bound.

    With ``only_with_account`` nothing happens unless an account row exists.
    Every snapshot upload passes it for each unbound profile: without it the
    upload also invalidated a binding session that had just been opened, so the
    QR code died at the terminal's next upload, at most 30 seconds later
    (review 2026-11-27).

    A profile can be imported from another terminal or database snapshot with
    ``web_account_bound`` cleared while the account tables still contain the
    old credential. Revoke every session and pending binding before removing
    the account row so the profile can be bound again without an orphaned
    login path.
    """
    account_rows = connection.execute(
        """
        SELECT account_id FROM player_account
        WHERE profile_scope_id = ? AND profile_id = ?
        """,
        (profile_scope_id, profile_id),
    ).fetchall()
    account_ids = [row["account_id"] for row in account_rows]
    if only_with_account and not account_ids:
        return
    if account_ids:
        connection.executemany(
            """
            UPDATE player_web_session
            SET revoked_at = COALESCE(revoked_at, ?)
            WHERE account_id = ?
            """,
            [(now, account_id) for account_id in account_ids],
        )
        # The account is gone: none of its browsers is told anything any more.
        connection.executemany(
            "DELETE FROM player_push_subscription WHERE account_id = ?",
            [(account_id,) for account_id in account_ids],
        )
    connection.execute(
        """
        UPDATE player_binding_session
        SET invalidated_at = COALESCE(invalidated_at, ?)
        WHERE profile_scope_id = ? AND profile_id = ?
          AND consumed_at IS NULL
        """,
        (now, profile_scope_id, profile_id),
    )
    connection.execute(
        """
        DELETE FROM player_account
        WHERE profile_scope_id = ? AND profile_id = ?
        """,
        (profile_scope_id, profile_id),
    )


def validate_player_account_password(value: Any) -> str:
    if not isinstance(value, str):
        raise ValidationError("请输入账户密码。", code="PASSWORD_REQUIRED", field="password")
    if len(value) < PLAYER_ACCOUNT_PASSWORD_MIN_LENGTH:
        raise ValidationError(
            f"密码至少需要 {PLAYER_ACCOUNT_PASSWORD_MIN_LENGTH} 个字符。",
            code="PASSWORD_TOO_SHORT",
            field="password",
        )
    if len(value) > PLAYER_ACCOUNT_PASSWORD_MAX_LENGTH or len(value.encode("utf-8")) > 512:
        raise ValidationError(
            f"密码不能超过 {PLAYER_ACCOUNT_PASSWORD_MAX_LENGTH} 个字符。",
            code="PASSWORD_TOO_LONG",
            field="password",
        )
    if value.isspace():
        raise ValidationError("密码不能只包含空格。", code="PASSWORD_INVALID", field="password")
    return value


def hash_player_account_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=PLAYER_ACCOUNT_SCRYPT_N,
        r=PLAYER_ACCOUNT_SCRYPT_R,
        p=PLAYER_ACCOUNT_SCRYPT_P,
        dklen=32,
    )


def player_auth_subject(action: str, value: str) -> str:
    return hashlib.sha256(f"{action}\0{value}".encode("utf-8")).hexdigest()


def player_auth_limit_error(
    connection: sqlite3.Connection,
    *,
    action: str,
    subject_hash: str,
    now: int,
):
    row = connection.execute(
        """
        SELECT blocked_until FROM player_auth_limit
        WHERE action = ? AND subject_hash = ?
        """,
        (action, subject_hash),
    ).fetchone()
    if row is None or row["blocked_until"] is None or row["blocked_until"] <= now:
        return None
    return jsonify(
        {
            "ok": False,
            "code": "AUTH_RATE_LIMITED",
            "error": "尝试次数过多，请稍后再试。",
            "retry_after": row["blocked_until"] - now,
        }
    ), 429


def record_player_auth_attempt(
    connection: sqlite3.Connection,
    *,
    action: str,
    subject_hash: str,
    now: int,
    limit: int | None = None,
) -> None:
    window_seconds = max(60, current_app.config["PLAYER_AUTH_LIMIT_WINDOW_SECONDS"])
    block_seconds = max(60, current_app.config["PLAYER_AUTH_LIMIT_BLOCK_SECONDS"])
    failure_limit = max(
        2,
        limit
        if limit is not None
        else current_app.config["PLAYER_AUTH_LIMIT_FAILURES"],
    )
    row = connection.execute(
        """
        SELECT window_started_at, failure_count, blocked_until
        FROM player_auth_limit WHERE action = ? AND subject_hash = ?
        """,
        (action, subject_hash),
    ).fetchone()
    if row is None or row["window_started_at"] <= now - window_seconds:
        window_started_at = now
        failure_count = 1
    else:
        window_started_at = row["window_started_at"]
        failure_count = row["failure_count"] + 1
    blocked_until = now + block_seconds if failure_count >= failure_limit else None
    connection.execute(
        """
        INSERT INTO player_auth_limit
            (action, subject_hash, window_started_at, failure_count, blocked_until)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(action, subject_hash) DO UPDATE SET
            window_started_at = excluded.window_started_at,
            failure_count = excluded.failure_count,
            blocked_until = excluded.blocked_until
        """,
        (action, subject_hash, window_started_at, failure_count, blocked_until),
    )


def record_player_auth_failure(
    connection: sqlite3.Connection,
    *,
    action: str,
    subject_hash: str,
    now: int,
) -> None:
    """Record a failed password or binding verification attempt."""
    record_player_auth_attempt(
        connection,
        action=action,
        subject_hash=subject_hash,
        now=now,
    )


def clear_player_auth_failures(
    connection: sqlite3.Connection, *, action: str, subject_hash: str
) -> None:
    connection.execute(
        "DELETE FROM player_auth_limit WHERE action = ? AND subject_hash = ?",
        (action, subject_hash),
    )


def player_account_cookie_options() -> dict[str, Any]:
    return {
        "secure": bool(current_app.config["PLAYER_ACCOUNT_COOKIE_SECURE"]),
        "samesite": "Lax",
        "path": "/",
    }


def set_player_account_cookies(
    response,
    *,
    session_token: str,
    csrf_token: str,
    max_age: int,
) -> None:
    options = player_account_cookie_options()
    response.set_cookie(
        PLAYER_ACCOUNT_SESSION_COOKIE,
        session_token,
        max_age=max_age,
        httponly=True,
        **options,
    )
    response.set_cookie(
        f"{PLAYER_ACCOUNT_SESSION_COOKIE}_csrf",
        csrf_token,
        max_age=max_age,
        httponly=False,
        **options,
    )


def clear_player_account_cookies(response) -> None:
    options = player_account_cookie_options()
    response.delete_cookie(
        PLAYER_ACCOUNT_SESSION_COOKIE,
        httponly=True,
        **options,
    )
    response.delete_cookie(
        f"{PLAYER_ACCOUNT_SESSION_COOKIE}_csrf",
        httponly=False,
        **options,
    )


def player_session_ttl_seconds(client: str) -> int:
    if client == PLAYER_SESSION_CLIENT_MOBILE:
        return max(300, current_app.config["PLAYER_ACCOUNT_MOBILE_SESSION_TTL_SECONDS"])
    return max(300, current_app.config["PLAYER_ACCOUNT_SESSION_TTL_SECONDS"])


def create_player_web_session(
    connection: sqlite3.Connection,
    *,
    account_id: str,
    now: int,
    client: str = PLAYER_SESSION_CLIENT_WEB,
) -> tuple[str, str, int]:
    session_token = secrets.token_urlsafe(PLAYER_ACCOUNT_SESSION_TOKEN_BYTES)
    csrf_token = secrets.token_urlsafe(PLAYER_ACCOUNT_SESSION_TOKEN_BYTES)
    ttl_seconds = player_session_ttl_seconds(client)
    expires_at = now + ttl_seconds
    connection.execute(
        """
        INSERT INTO player_web_session
            (session_id, account_id, token_hash, csrf_hash, created_at,
             last_seen_at, expires_at, revoked_at, client)
        VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)
        """,
        (
            str(uuid4()),
            account_id,
            player_account_token_hash(session_token),
            player_account_token_hash(csrf_token),
            now,
            now,
            expires_at,
            client,
        ),
    )
    return session_token, csrf_token, ttl_seconds


def read_player_session_client(source: dict[str, Any]) -> str:
    """The client a sign-in asks a session for: the website by default, or the app."""
    client = source.get("client", PLAYER_SESSION_CLIENT_WEB)
    if not isinstance(client, str) or client not in PLAYER_SESSION_CLIENTS:
        raise ValidationError("登录客户端类型无效。", code="INVALID_SESSION_CLIENT")
    return client


def player_session_response(
    payload: dict[str, Any],
    *,
    client: str,
    session_token: str,
    csrf_token: str,
    ttl_seconds: int,
    now: int,
):
    """The answer to a sign-in: cookies for the website, the token itself for the app."""
    if client == PLAYER_SESSION_CLIENT_MOBILE:
        return make_response(
            jsonify(
                {
                    **payload,
                    "session_token": session_token,
                    "session_expires_at": now + ttl_seconds,
                }
            )
        )
    response = make_response(jsonify({**payload, "csrf_token": csrf_token}))
    set_player_account_cookies(
        response,
        session_token=session_token,
        csrf_token=csrf_token,
        max_age=ttl_seconds,
    )
    return response


def player_session_bearer_token() -> str | None:
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return None
    token = token.strip()
    return token if token else None


def current_player_account_session(
    connection: sqlite3.Connection,
) -> tuple[sqlite3.Row, sqlite3.Row] | None:
    bearer_token = player_session_bearer_token()
    g.player_session_bearer = bearer_token is not None
    if bearer_token is not None:
        session_token, client = bearer_token, PLAYER_SESSION_CLIENT_MOBILE
    else:
        session_token = request.cookies.get(PLAYER_ACCOUNT_SESSION_COOKIE, "")
        client = PLAYER_SESSION_CLIENT_WEB
    if not session_token or len(session_token) > 256:
        return None
    now = int(time.time())
    session = connection.execute(
        """
        SELECT * FROM player_web_session
        WHERE token_hash = ? AND client = ? AND revoked_at IS NULL AND expires_at > ?
        """,
        (player_account_token_hash(session_token), client, now),
    ).fetchone()
    if session is None:
        return None
    account = connection.execute(
        """
        SELECT account.*, profile.nickname, profile.qq_number,
               profile.public_player_id, profile.gender,
               profile.avatar_reference,
               profile.default_preference, profile.qq_visibility,
               profile.notification_enabled, profile.notify_queue_changes,
               profile.notify_playing_position, profile.notify_online_check_in,
               profile.notify_absence, profile.notify_machine_status,
               profile.notify_turn, profile.notify_check_in, profile.notify_registration, profile.notify_venue,
               profile.setup_version, profile.profile_revision,
               profile.web_account_bound, profile.terminal_editing_allowed,
               profile.visited_venues_public, profile.web_profile_revision,
               profile.paired_machine_queueing_introduced,
               profile.last_allows_passing, profile.passing_introduced,
               profile.profile_updated_at, venue.venue_id, venue.venue_code,
               venue.display_name AS venue_name
        FROM player_account AS account
        JOIN player_profile AS profile
          ON profile.device_id = account.profile_scope_id
         AND profile.profile_id = account.profile_id
         AND profile.web_account_bound = 1
        JOIN venue ON venue.profile_scope_id = account.profile_scope_id
        WHERE account.account_id = ?
        """,
        (session["account_id"],),
    ).fetchone()
    if account is None:
        return None
    if session["last_seen_at"] <= now - 300:
        if client == PLAYER_SESSION_CLIENT_MOBILE:
            # The app stays signed in while it is used (sliding end, unlike the website).
            connection.execute(
                """
                UPDATE player_web_session SET last_seen_at = ?, expires_at = ?
                WHERE session_id = ?
                """,
                (now, now + player_session_ttl_seconds(client), session["session_id"]),
            )
        else:
            connection.execute(
                "UPDATE player_web_session SET last_seen_at = ? WHERE session_id = ?",
                (now, session["session_id"]),
            )
    return session, account


def require_player_account_csrf(session: sqlite3.Row):
    if session["client"] == PLAYER_SESSION_CLIENT_MOBILE and g.get("player_session_bearer"):
        # The app's token travels in the Authorization header, which no other site can
        # make a browser send, so a forged request cannot carry it.
        return None
    header_token = request.headers.get("X-CSRF-Token", "")
    cookie_token = request.cookies.get(f"{PLAYER_ACCOUNT_SESSION_COOKIE}_csrf", "")
    if (
        not header_token
        or not cookie_token
        or not hmac.compare_digest(header_token, cookie_token)
        or not hmac.compare_digest(
            player_account_token_hash(header_token), session["csrf_hash"]
        )
    ):
        return jsonify(
            {
                "ok": False,
                "code": "CSRF_TOKEN_INVALID",
                "error": "页面验证信息已经失效，请刷新页面后重试。",
            }
        ), 403
    return None


def notice_settings_from_older(values: dict[str, bool]) -> dict[str, bool]:
    """The four kinds out of the five older switches a player chose.

    Two of the older ones became one kind: it is on when either was, so that nothing a player
    asked for is lost.
    """
    return {
        "notify_turn": bool(values["notify_playing_position"]),
        "notify_check_in": bool(values["notify_online_check_in"]),
        "notify_registration": bool(
            values["notify_queue_changes"] or values["notify_absence"]
        ),
        "notify_venue": bool(values["notify_machine_status"]),
    }


def older_notice_settings(settings: dict[str, bool]) -> dict[str, bool]:
    """The five older switches that say the same as the four kinds, for older clients."""
    return {
        "notify_queue_changes": settings["notify_registration"],
        "notify_playing_position": settings["notify_turn"],
        "notify_online_check_in": settings["notify_check_in"],
        "notify_absence": settings["notify_registration"],
        "notify_machine_status": settings["notify_venue"],
    }


def notice_settings(profile) -> dict[str, bool]:
    """Which of the four kinds a profile is told of.

    One that has only the older switches and never changed them is told of all four; otherwise
    they are read as the player chose them (maintainer, 2026-11-30).
    """
    stored = {field: profile[field] for field in NOTICE_SETTING_FIELDS.values()}
    if all(value is not None for value in stored.values()):
        return {field: bool(value) for field, value in stored.items()}
    older = {field: bool(profile[field]) for field in OLDER_NOTICE_FIELDS}
    if older == OLDER_NOTICE_DEFAULTS:
        return {field: True for field in NOTICE_SETTING_FIELDS.values()}
    return notice_settings_from_older(older)


def notice_settings_payload(profile) -> dict[str, bool]:
    """The settings a client shows: the four kinds, and the older switches saying the same."""
    settings = notice_settings(profile)
    return {
        "notification_enabled": bool(profile["notification_enabled"]),
        **older_notice_settings(settings),
        **settings,
    }


def changed_notice_settings(profile, requested: dict[str, Any]) -> dict[str, bool]:
    """A profile's settings after [requested], from a client that knows the four kinds or not."""
    settings = notice_settings(profile)
    newer = {
        field: requested[field]
        for field in NOTICE_SETTING_FIELDS.values()
        if field in requested
    }
    older = {field: requested[field] for field in OLDER_NOTICE_FIELDS if field in requested}
    if newer:
        settings = {**settings, **newer}
    elif older:
        settings = notice_settings_from_older({**older_notice_settings(settings), **older})
    return {
        "notification_enabled": bool(
            requested.get("notification_enabled", profile["notification_enabled"])
        ),
        **older_notice_settings(settings),
        **settings,
    }


def read_all_notice_settings(source: dict[str, Any]) -> dict[str, bool]:
    """The settings of a profile being created: the four kinds, or an older client's five."""
    enabled = read_boolean(source, "notification_enabled")
    if any(field in source for field in NOTICE_SETTING_FIELDS.values()):
        settings = {
            field: read_boolean(source, field) for field in NOTICE_SETTING_FIELDS.values()
        }
    else:
        older = {field: read_boolean(source, field) for field in OLDER_NOTICE_FIELDS}
        settings = (
            {field: True for field in NOTICE_SETTING_FIELDS.values()}
            if older == OLDER_NOTICE_DEFAULTS
            else notice_settings_from_older(older)
        )
    return {"notification_enabled": enabled, **older_notice_settings(settings), **settings}


def notice_setting_fields_of(source: dict[str, Any]) -> set[str]:
    """The fields read_all_notice_settings expects, as far as [source] knows the four kinds."""
    if any(field in source for field in NOTICE_SETTING_FIELDS.values()):
        return {"notification_enabled", *NOTICE_SETTING_FIELDS.values()}
    return set(NOTIFICATION_FIELDS)


def serialize_player_account(account: sqlite3.Row) -> dict[str, Any]:
    return {
        "account_id": account["account_id"],
        "profile": {
            "profile_id": account["profile_id"],
            "public_player_id": account["public_player_id"],
            "avatar_url": player_avatar_url(account["avatar_reference"]),
            "nickname": account["nickname"],
            "qq_number": account["qq_number"],
            "gender": account["gender"],
            "default_preference": account["default_preference"],
            "qq_visibility": account["qq_visibility"],
            **notice_settings_payload(account),
            "setup_complete": account["setup_version"] > 0,
            "profile_revision": account["profile_revision"],
            "web_account_bound": bool(account["web_account_bound"]),
            "terminal_editing_allowed": bool(account["terminal_editing_allowed"]),
            "visited_venues_public": bool(account["visited_venues_public"]),
            "web_profile_revision": account["web_profile_revision"],
            "paired_machine_queueing_introduced": bool(
                account["paired_machine_queueing_introduced"]
            ),
            "last_allows_passing": bool(account["last_allows_passing"]),
            "passing_introduced": bool(account["passing_introduced"]),
            "updated_at": account["profile_updated_at"],
        },
        "venue": {
            "id": account["venue_id"],
            "code": account["venue_code"],
            "name": account["venue_name"],
        },
    }


def create_player_binding_session():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    profile_id = parse_uuid_text(source.get("profile_id"))
    if profile_id is None:
        return jsonify({"ok": False, "error": "玩家资料编号无效。"}), 400
    # The terminal opened the binding from 扫码签到 of an online registration without an account:
    # completing it also checks that registration in (maintainer, 2026-11-30: “绑定后自动完成本次签到”).
    check_in = source.get("check_in", False)
    if type(check_in) is not bool:
        return jsonify({"ok": False, "error": "check_in 必须是布尔值。"}), 400
    site_url = current_app.config["PLAYER_ACCOUNT_SITE_URL"] or current_app.config[
        "PUBLIC_SITE_URL"
    ]
    if not site_url:
        return jsonify(
            {
                "ok": False,
                "code": "PLAYER_ACCOUNT_SITE_NOT_CONFIGURED",
                "error": "服务端尚未配置玩家账户页面，请联系管理员。",
            }
        ), 503
    device_id = request.headers.get("X-Device-ID", "").strip()
    try:
        instance_id, instance_generation = read_terminal_instance_identity(device_id)
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        venue = read_active_venue(connection)
        snapshot = connection.execute(
            """
            SELECT device_id, instance_id, instance_generation, payload
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if not terminal_instance_matches(
            snapshot, device_id, instance_id, instance_generation
        ):
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "STALE_TERMINAL_INSTANCE",
                    "error": TERMINAL_INSTANCE_CONFLICT_DETAIL,
                }
            ), 409
        profile = connection.execute(
            """
            SELECT profile_id, public_player_id, nickname, qq_number, setup_version,
                   web_account_bound
            FROM player_profile
            WHERE device_id = ? AND profile_id = ?
              AND profile_id IN (
                  SELECT profile_id FROM current_player_profile
                  WHERE profile_scope_id = ?
              )
            """,
            (venue["profile_scope_id"], profile_id, venue["profile_scope_id"]),
        ).fetchone()
        if profile is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "没有找到当前玩家资料。"}), 404
        if profile["setup_version"] <= 0 or profile["qq_number"] is None:
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "PLAYER_PROFILE_INCOMPLETE",
                    "error": "请先在现场终端补全玩家资料，再绑定玩家账户。",
                }
            ), 409
        account = connection.execute(
            """
            SELECT account_id FROM player_account
            WHERE profile_scope_id = ? AND profile_id = ?
            """,
            (venue["profile_scope_id"], profile_id),
        ).fetchone()
        if account is not None and profile["web_account_bound"]:
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "PLAYER_ACCOUNT_ALREADY_BOUND",
                    "error": "这份玩家资料已经绑定玩家账户，请直接登录，在账户中管理资料和密码。",
                }
            ), 409
        if account is not None:
            # An imported profile may have lost its binding flag while the
            # account row survived. Remove that orphan before issuing a new
            # binding, otherwise completion could create a session for an
            # account id that the upsert would silently replace.
            invalidate_player_account_for_profile(
                connection,
                profile_scope_id=venue["profile_scope_id"],
                profile_id=profile_id,
                now=now,
            )
        binding_token = secrets.token_urlsafe(PLAYER_ACCOUNT_BINDING_TOKEN_BYTES)
        binding_id = str(uuid4())
        expires_at = now + max(
            60, current_app.config["PLAYER_BINDING_SESSION_TTL_SECONDS"]
        )
        connection.execute(
            """
            UPDATE player_binding_session SET invalidated_at = ?
            WHERE profile_scope_id = ? AND profile_id = ?
              AND consumed_at IS NULL AND invalidated_at IS NULL AND expires_at > ?
            """,
            (now, venue["profile_scope_id"], profile_id, now),
        )
        connection.execute(
            """
            INSERT INTO player_binding_session
                (binding_id, profile_scope_id, profile_id, token_hash,
                 created_by_terminal, created_at, expires_at, consumed_at,
                 invalidated_at, check_in)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)
            """,
            (
                binding_id,
                venue["profile_scope_id"],
                profile_id,
                player_account_token_hash(binding_token),
                device_id,
                now,
                expires_at,
                int(check_in),
            ),
        )
        connection.commit()
    separator = "&" if "?" in site_url else "?"
    binding_url = (
        f"{site_url}{separator}{urlencode({'account_binding': binding_token})}"
        if site_url
        else None
    )
    return jsonify(
        {
            "binding_id": binding_id,
            "binding_token": binding_token,
            "binding_url": binding_url,
            "expires_at": expires_at * 1000,
            "profile": {
                "profile_id": profile["profile_id"],
                "public_player_id": profile["public_player_id"],
                "nickname": profile["nickname"],
                "qq_number": profile["qq_number"],
            },
        }
    ), 201


def read_player_binding_row(
    connection: sqlite3.Connection, binding_token: str
) -> sqlite3.Row | None:
    if not MOBILE_SESSION_TOKEN_PATTERN.fullmatch(binding_token):
        return None
    return connection.execute(
        """
        SELECT binding.*, profile.public_player_id, profile.nickname,
               profile.qq_number, profile.setup_version, venue.venue_id,
               venue.venue_code, venue.display_name AS venue_name,
               account.account_id
        FROM player_binding_session AS binding
        JOIN player_profile AS profile
          ON profile.device_id = binding.profile_scope_id
         AND profile.profile_id = binding.profile_id
        JOIN venue ON venue.profile_scope_id = binding.profile_scope_id
        LEFT JOIN player_account AS account
          ON account.profile_scope_id = binding.profile_scope_id
         AND account.profile_id = binding.profile_id
         AND profile.web_account_bound = 1
        WHERE binding.token_hash = ?
        """,
        (player_account_token_hash(binding_token),),
    ).fetchone()


def player_binding_state_error(binding: sqlite3.Row | None, now: int):
    if binding is None:
        return jsonify({"ok": False, "error": "绑定页面无效，请回到现场终端重新生成二维码。"}), 404
    if binding["consumed_at"] is not None:
        return jsonify(
            {
                "ok": False,
                "code": "PLAYER_BINDING_USED",
                "error": "这次绑定已经完成，请直接登录。",
            }
        ), 409
    if binding["invalidated_at"] is not None or binding["expires_at"] <= now:
        return jsonify(
            {
                "ok": False,
                "code": "PLAYER_BINDING_EXPIRED",
                "error": "绑定页面已经失效，请回到现场终端重新生成二维码。",
            }
        ), 410
    if binding["account_id"] is not None:
        return jsonify(
            {
                "ok": False,
                "code": "PLAYER_ACCOUNT_ALREADY_BOUND",
                "error": "这份玩家资料已经绑定玩家账户，请直接登录，在账户中管理资料和密码。",
            }
        ), 409
    if binding["setup_version"] <= 0 or binding["qq_number"] is None:
        return jsonify(
            {
                "ok": False,
                "code": "PLAYER_PROFILE_INCOMPLETE",
                "error": "玩家资料尚未补全，请先回到现场终端补全玩家资料。",
            }
        ), 409
    return None


def read_player_binding_session(binding_token: str):
    now = int(time.time())
    with open_database() as connection:
        binding = read_player_binding_row(connection, binding_token)
    state_error = player_binding_state_error(binding, now)
    if state_error is not None:
        return state_error
    return jsonify(
        {
            "binding_id": binding["binding_id"],
            "expires_at": binding["expires_at"] * 1000,
            # Completing it also checks the player's online registration in.
            "check_in": bool(binding["check_in"]),
            "profile": {
                "profile_id": binding["profile_id"],
                "public_player_id": binding["public_player_id"],
                "nickname": binding["nickname"],
                "qq_number": binding["qq_number"],
            },
            "venue": {
                "id": binding["venue_id"],
                "code": binding["venue_code"],
                "name": binding["venue_name"],
            },
        }
    )


def complete_player_binding_session(binding_token: str):
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    try:
        password = validate_player_account_password(source.get("password"))
        client = read_player_session_client(source)
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    now = int(time.time())
    subject_hash = player_auth_subject("binding", binding_token)
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        limit_error = player_auth_limit_error(
            connection,
            action="binding",
            subject_hash=subject_hash,
            now=now,
        )
        if limit_error is not None:
            connection.commit()
            return limit_error
        binding = read_player_binding_row(connection, binding_token)
        state_error = player_binding_state_error(binding, now)
        if state_error is not None:
            record_player_auth_failure(
                connection,
                action="binding",
                subject_hash=subject_hash,
                now=now,
            )
            connection.commit()
            return state_error
        salt = secrets.token_bytes(16)
        password_hash = hash_player_account_password(password, salt)
        account_id = binding["account_id"] or str(uuid4())
        connection.execute(
            """
            INSERT INTO player_account
                (account_id, profile_scope_id, profile_id, password_salt,
                 password_hash, created_at, updated_at, password_changed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_scope_id, profile_id) DO UPDATE SET
                password_salt = excluded.password_salt,
                password_hash = excluded.password_hash,
                updated_at = excluded.updated_at,
                password_changed_at = excluded.password_changed_at
            """,
            (
                account_id,
                binding["profile_scope_id"],
                binding["profile_id"],
                salt,
                password_hash,
                now,
                now,
                now,
            ),
        )
        connection.execute(
            "UPDATE player_web_session SET revoked_at = ? WHERE account_id = ? AND revoked_at IS NULL",
            (now, account_id),
        )
        delete_push_subscriptions_of_ended_sessions(connection, account_id)
        if binding["account_id"] is None:
            connection.execute(
                """
                UPDATE player_profile
                SET web_account_bound = 1,
                    terminal_editing_allowed = 0,
                    visited_venues_public = 1,
                    qq_visibility = 'PUBLIC_WEBSITE',
                    web_profile_revision = web_profile_revision + 1,
                    profile_revision = profile_revision + 1,
                    profile_updated_at = ?
                WHERE device_id = ? AND profile_id = ?
                """,
                (
                    now * 1000,
                    binding["profile_scope_id"],
                    binding["profile_id"],
                ),
            )
        connection.execute(
            "UPDATE player_binding_session SET consumed_at = ? WHERE binding_id = ?",
            (now, binding["binding_id"]),
        )
        session_token, csrf_token, ttl_seconds = create_player_web_session(
            connection, account_id=account_id, now=now, client=client
        )
        clear_player_auth_failures(
            connection, action="binding", subject_hash=subject_hash
        )
        check_in = (
            check_in_after_binding(connection, binding, client, now)
            if binding["check_in"]
            else None
        )
        connection.commit()
        session_account = current_player_account_session_for_id(connection, account_id)
    return player_session_response(
        {
            "ok": True,
            "account": serialize_player_account(session_account),
            **({"check_in": check_in} if check_in is not None else {}),
        },
        client=client,
        session_token=session_token,
        csrf_token=csrf_token,
        ttl_seconds=ttl_seconds,
        now=now,
    ), 201


def check_in_after_binding(
    connection: sqlite3.Connection, binding: sqlite3.Row, client: str, now: int
) -> dict[str, Any] | None:
    """The check-in of the online registration whose 扫码签到 opened this binding: the code of the
    binding stood on the terminal, so whoever completes it stands in front of it. None when the
    registration no longer waits for a check-in; the binding itself is done either way."""
    snapshot_row = connection.execute(
        "SELECT queue_id, device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
    ).fetchone()
    if snapshot_row is None:
        return None
    snapshot = json.loads(snapshot_row["payload"])
    queue_storage_id, profile_scope_id = snapshot_storage_context(snapshot_row, snapshot)
    if binding["profile_scope_id"] != profile_scope_id:
        return None
    pending = waiting_for_check_in(
        connection, queue_storage_id, snapshot, binding["profile_id"]
    )
    if pending is None:
        return None
    if not snapshot_is_online(snapshot_row):
        return {"error": "现场终端暂时离线，请稍后重试。"}
    payload, _ = create_on_site_check_in_command(
        connection,
        str(uuid4()),
        snapshot_row,
        snapshot,
        pending,
        binding["profile_id"],
        client,
        now,
    )
    return payload


def waiting_for_check_in(
    connection: sqlite3.Connection,
    queue_storage_id: str,
    snapshot: dict[str, Any],
    profile_id: str,
) -> dict[str, Any] | None:
    """The online registration of the profile that waits in line and for its check-in."""
    for context in find_profile_registration_contexts(
        connection, queue_storage_id, snapshot, profile_id
    ):
        if context["position"] == "WAITING" and context["registration"].get(
            "online_registration_pending_check_in", False
        ):
            return context
    return None


def cleanup_player_profile_creation_sessions(
    connection: sqlite3.Connection, now: int
) -> None:
    retention = max(
        1, current_app.config["PLAYER_PROFILE_CREATION_SESSION_RETENTION_SECONDS"]
    )
    connection.execute(
        """
        DELETE FROM player_profile_creation_session
        WHERE COALESCE(consumed_at, expires_at) <= ?
        """,
        (now - retention,),
    )
    connection.execute(
        """
        DELETE FROM pending_player_profile_sync
        WHERE created_at <= ?
          AND profile_id NOT IN (
              SELECT profile_id
              FROM player_account
              WHERE profile_scope_id = pending_player_profile_sync.profile_scope_id
          )
        """,
        (now - retention,),
    )


def find_player_profile_creation_session(
    connection: sqlite3.Connection, session_token: str
) -> sqlite3.Row | None:
    if MOBILE_SESSION_TOKEN_PATTERN.fullmatch(session_token) is None:
        return None
    return connection.execute(
        """
        SELECT session.*,
               venue.venue_id, venue.venue_code,
               venue.display_name AS venue_name
        FROM player_profile_creation_session AS session
        JOIN venue ON venue.profile_scope_id = session.profile_scope_id
        WHERE session.session_token = ?
        """,
        (session_token,),
    ).fetchone()


def serialize_player_profile_creation_session(
    row: sqlite3.Row,
) -> dict[str, Any]:
    site_url = current_app.config["PLAYER_ACCOUNT_SITE_URL"] or current_app.config[
        "PUBLIC_SITE_URL"
    ]
    separator = "&" if "?" in site_url else "?"
    return {
        "session_id": row["session_id"],
        "status": row["status"],
        "created_at": row["created_at"] * 1000,
        "expires_at": row["expires_at"] * 1000,
        "profile_id": row["profile_id"],
        # The settings of 排队通知 may be given as the four kinds (read_all_notice_settings).
        "four_notification_kinds": True,
        "profile_creation_url": (
            f"{site_url}{separator}"
            f"{urlencode({'player_profile_creation': row['session_token']})}"
            if site_url
            else None
        ),
        "venue": {
            "id": row["venue_id"],
            "code": row["venue_code"],
            "name": row["venue_name"],
        },
    }


def create_player_profile_creation_session():
    source = request.get_json(silent=True)
    if not isinstance(source, dict) or set(source) != {"request_id"}:
        return jsonify({"ok": False, "error": "创建玩家账户的会话参数不完整。"}), 400
    try:
        session_id = read_uuid(source, "request_id")
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    site_url = current_app.config["PLAYER_ACCOUNT_SITE_URL"] or current_app.config[
        "PUBLIC_SITE_URL"
    ]
    if not site_url:
        return jsonify(
            {
                "ok": False,
                "code": "PLAYER_ACCOUNT_SITE_NOT_CONFIGURED",
                "error": "服务端尚未配置公开网页地址，暂不能生成玩家资料二维码。",
            }
        ), 503

    device_id = request.headers.get("X-Device-ID", "").strip()
    try:
        instance_id, instance_generation = read_terminal_instance_identity(device_id)
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    now = int(time.time())
    expires_at = now + max(
        60, current_app.config["PLAYER_PROFILE_CREATION_SESSION_TTL_SECONDS"]
    )
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_player_profile_creation_sessions(connection, now)
        existing = connection.execute(
            "SELECT * FROM player_profile_creation_session WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if existing is not None:
            if (
                existing["created_by_terminal"] != device_id
                or existing["created_instance_id"] != instance_id
                or existing["created_instance_generation"] != instance_generation
            ):
                connection.rollback()
                return jsonify(
                    {
                        "ok": False,
                        "code": "PLAYER_PROFILE_CREATION_INSTANCE_CONFLICT",
                        "error": "现场终端应用已经变化，请重新打开玩家资料创建页面。",
                    }
                ), 409
            connection.commit()
            existing = find_player_profile_creation_session(
                connection, existing["session_token"]
            )
            return jsonify(serialize_player_profile_creation_session(existing)), 200

        snapshot_row = connection.execute(
            """
            SELECT queue_id, device_id, instance_id, instance_generation,
                   payload, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "现场终端尚未同步排队状态。"}), 404
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify(
                {"ok": False, "error": "现场终端暂时离线，暂不能创建玩家账户。"}
            ), 503
        if snapshot_row["device_id"] != device_id:
            connection.rollback()
            return jsonify({"ok": False, "error": "当前终端不是正在同步的终端。"}), 409
        if not terminal_instance_matches(
            snapshot_row, device_id, instance_id, instance_generation
        ):
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "STALE_TERMINAL_INSTANCE",
                    "error": TERMINAL_INSTANCE_CONFLICT_DETAIL,
                }
            ), 409
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot.get("website_remote_enabled", False):
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "WEBSITE_SYNC_DISABLED",
                    "error": "与服务端同步已关闭，暂不能创建玩家账户。",
                }
            ), 409
        _, profile_scope_id = snapshot_storage_context(snapshot_row, snapshot)
        session_token = secrets.token_urlsafe(PLAYER_PROFILE_CREATION_TOKEN_BYTES)
        connection.execute(
            """
            INSERT INTO player_profile_creation_session
                (session_id, session_token, profile_scope_id,
                 created_by_terminal, created_instance_id,
                 created_instance_generation, created_at, expires_at, status,
                 consumed_at, profile_id, account_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', NULL, NULL, NULL)
            """,
            (
                session_id,
                session_token,
                profile_scope_id,
                device_id,
                instance_id,
                instance_generation,
                now,
                expires_at,
            ),
        )
        connection.commit()
        created = find_player_profile_creation_session(connection, session_token)
    return jsonify(serialize_player_profile_creation_session(created)), 201


def player_profile_creation_state_error(
    session: sqlite3.Row | None, now: int
):
    if session is None:
        return jsonify({"ok": False, "error": "玩家资料创建页面无效，请回到现场终端重新生成二维码。"}), 404
    if session["status"] == "COMPLETED" or session["consumed_at"] is not None:
        return jsonify(
            {
                "ok": False,
                "code": "PLAYER_PROFILE_CREATION_USED",
                "error": "这次玩家账户已经创建完成，请直接登录。",
            }
        ), 409
    if session["expires_at"] <= now:
        return jsonify(
            {
                "ok": False,
                "code": "PLAYER_PROFILE_CREATION_EXPIRED",
                "error": "玩家资料创建页面已经失效，请回到现场终端重新生成二维码。",
            }
        ), 410
    return None


def read_player_profile_creation_session(session_token: str):
    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_player_profile_creation_sessions(connection, now)
        session = find_player_profile_creation_session(connection, session_token)
        connection.commit()
    state_error = player_profile_creation_state_error(session, now)
    if state_error is not None:
        return state_error
    return jsonify(serialize_player_profile_creation_session(session))


def complete_player_profile_creation_session(session_token: str):
    source = request.get_json(silent=True)
    required_fields = {
        "nickname",
        "gender",
        "default_preference",
        "qq_number",
        "password",
        "password_confirmation",
        *notice_setting_fields_of(source if isinstance(source, dict) else {}),
    }
    # The player app also says which client the new session is for ("client").
    if not isinstance(source, dict) or set(source) - {"client"} != required_fields:
        return jsonify(
            {"ok": False, "error": "请填写完整的玩家资料和账户密码。"}
        ), 400
    try:
        client = read_player_session_client(source)
        nickname = read_player_name(source, "nickname", maximum_length=18)
        gender = read_choice(source, "gender", PLAYER_GENDERS)
        default_preference = read_choice(
            source, "default_preference", PROFILE_PREFERENCES
        )
        qq_number = read_qq_number(source, "qq_number")
        password = validate_player_account_password(source.get("password"))
        password_confirmation = validate_player_account_password(
            source.get("password_confirmation")
        )
        if password != password_confirmation:
            raise ValidationError("两次输入的密码不一致。", code="PASSWORD_MISMATCH")
        notifications = read_all_notice_settings(source)
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400

    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_player_profile_creation_sessions(connection, now)
        session = find_player_profile_creation_session(connection, session_token)
        state_error = player_profile_creation_state_error(session, now)
        if state_error is not None:
            connection.rollback()
            return state_error

        snapshot_row = connection.execute(
            """
            SELECT queue_id, device_id, instance_id, instance_generation,
                   payload, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None or snapshot_row["device_id"] != session[
            "created_by_terminal"
        ]:
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "PLAYER_PROFILE_CREATION_STALE",
                    "error": "现场终端连接已经变化，请回到现场终端重新生成二维码。",
                }
            ), 409
        if not terminal_instance_matches(
            snapshot_row,
            session["created_by_terminal"],
            session["created_instance_id"],
            session["created_instance_generation"],
        ):
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "PLAYER_PROFILE_CREATION_STALE",
                    "error": "现场终端已经重新启动，请回到终端重新生成二维码。",
                }
            ), 409
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify(
                {"ok": False, "error": "现场终端暂时离线，请稍后重试。"}
            ), 503
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot.get("website_remote_enabled", False):
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "PLAYER_PROFILE_CREATION_UNAVAILABLE",
                    "error": "现场终端已关闭扫码创建玩家账户，请在现场终端重新打开二维码。",
                }
            ), 409
        _, profile_scope_id = snapshot_storage_context(snapshot_row, snapshot)
        if profile_scope_id != session["profile_scope_id"]:
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "PLAYER_PROFILE_CREATION_STALE",
                    "error": "现场机厅已经变化，请回到终端重新生成二维码。",
                }
            ), 409
        duplicate = connection.execute(
            """
            SELECT profile_id, nickname, qq_number, web_account_bound
            FROM player_profile
            WHERE device_id = ?
              AND (lower(nickname) = lower(?) OR qq_number = ?)
            LIMIT 1
            """,
            (profile_scope_id, nickname, qq_number),
        ).fetchone()
        if duplicate is not None:
            if duplicate["qq_number"] == qq_number:
                connection.rollback()
                # A QQ already on a player profile cannot start a second, separate player
                # account (maintainer, 2026-11-29): log in, or bind that profile at the terminal.
                if duplicate["web_account_bound"]:
                    return jsonify(
                        {
                            "ok": False,
                            "code": "QQ_ALREADY_USED",
                            "qq_state": "ACCOUNT",
                            "error": "这个 QQ 已绑定玩家账户，请直接登录。",
                        }
                    ), 409
                return jsonify(
                    {
                        "ok": False,
                        "code": "QQ_ALREADY_USED",
                        "qq_state": "PROFILE",
                        "error": (
                            "这个 QQ 已绑定玩家资料，不能另外创建玩家账户。请回到现场终端，"
                            "在玩家资料库中打开这份资料，选择“绑定玩家账户”。"
                        ),
                    }
                ), 409
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "NICKNAME_ALREADY_USED",
                    "error": "这个昵称已经用于其他玩家资料，请更换一个昵称。",
                }
            ), 409

        profile_id = str(uuid4())
        account_id = str(uuid4())
        public_player_id = allocate_player_public_id(
            connection,
            profile_scope_id=profile_scope_id,
            profile_id=profile_id,
        )
        created_at_millis = now * 1000
        connection.execute(
            """
            INSERT INTO player_profile
                (device_id, profile_id, nickname, gender, default_preference,
                 qq_number, usage_count, last_used_at, qq_visibility,
                 notification_enabled, notify_queue_changes,
                 notify_playing_position, notify_online_check_in,
                 notify_absence, notify_machine_status,
                 notify_turn, notify_check_in, notify_registration, notify_venue,
                 setup_version,
                 profile_revision, created_at, profile_updated_at,
                 public_player_id, avatar_reference, web_account_bound,
                 terminal_editing_allowed, visited_venues_public,
                 web_profile_revision, received_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, NULL, 'PUBLIC_WEBSITE', ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    1, 1, ?, ?, ?, NULL, 1, 0, 1, 1, ?)
            """,
            (
                profile_scope_id,
                profile_id,
                nickname,
                gender,
                default_preference,
                qq_number,
                int(notifications["notification_enabled"]),
                int(notifications["notify_queue_changes"]),
                int(notifications["notify_playing_position"]),
                int(notifications["notify_online_check_in"]),
                int(notifications["notify_absence"]),
                int(notifications["notify_machine_status"]),
                int(notifications["notify_turn"]),
                int(notifications["notify_check_in"]),
                int(notifications["notify_registration"]),
                int(notifications["notify_venue"]),
                created_at_millis,
                created_at_millis,
                public_player_id,
                now,
            ),
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO current_player_profile(profile_scope_id, profile_id)
            VALUES (?, ?)
            """,
            (profile_scope_id, profile_id),
        )
        connection.execute(
            """
            INSERT INTO pending_player_profile_sync(profile_scope_id, profile_id, created_at)
            VALUES (?, ?, ?)
            ON CONFLICT(profile_scope_id, profile_id) DO UPDATE SET
                created_at = excluded.created_at
            """,
            (profile_scope_id, profile_id, now),
        )
        salt = secrets.token_bytes(16)
        password_hash = hash_player_account_password(password, salt)
        connection.execute(
            """
            INSERT INTO player_account
                (account_id, profile_scope_id, profile_id, password_salt,
                 password_hash, created_at, updated_at, password_changed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_id,
                profile_scope_id,
                profile_id,
                salt,
                password_hash,
                now,
                now,
                now,
            ),
        )
        connection.execute(
            """
            UPDATE player_profile_creation_session
            SET status = 'COMPLETED', consumed_at = ?, profile_id = ?, account_id = ?
            WHERE session_id = ? AND status = 'OPEN'
            """,
            (now, profile_id, account_id, session["session_id"]),
        )
        session_token_value, csrf_token, ttl_seconds = create_player_web_session(
            connection, account_id=account_id, now=now, client=client
        )
        full_account = current_player_account_session_for_id(connection, account_id)
        connection.commit()

    return player_session_response(
        {
            "ok": True,
            "session_id": session["session_id"],
            "profile_id": profile_id,
            "account": serialize_player_account(full_account),
        },
        client=client,
        session_token=session_token_value,
        csrf_token=csrf_token,
        ttl_seconds=ttl_seconds,
        now=now,
    ), 201


def current_player_account_session_for_id(
    connection: sqlite3.Connection, account_id: str
) -> sqlite3.Row:
    return connection.execute(
        """
        SELECT account.*, profile.nickname, profile.qq_number,
               profile.public_player_id, profile.gender,
               profile.avatar_reference,
               profile.default_preference, profile.qq_visibility,
               profile.notification_enabled, profile.notify_queue_changes,
               profile.notify_playing_position, profile.notify_online_check_in,
               profile.notify_absence, profile.notify_machine_status,
               profile.notify_turn, profile.notify_check_in, profile.notify_registration, profile.notify_venue,
               profile.setup_version, profile.profile_revision,
               profile.web_account_bound, profile.terminal_editing_allowed,
               profile.visited_venues_public, profile.web_profile_revision,
               profile.paired_machine_queueing_introduced,
               profile.last_allows_passing, profile.passing_introduced,
               profile.profile_updated_at, venue.venue_id, venue.venue_code,
               venue.display_name AS venue_name
        FROM player_account AS account
        JOIN player_profile AS profile
          ON profile.device_id = account.profile_scope_id
         AND profile.profile_id = account.profile_id
         AND profile.web_account_bound = 1
        JOIN venue ON venue.profile_scope_id = account.profile_scope_id
        WHERE account.account_id = ?
        """,
        (account_id,),
    ).fetchone()


def lookup_player_account_login():
    """Return what a QQ number has: a player account, only a local player profile, or nothing.

    The staged login UI needs to decide whether to render a password field, and what to tell
    a QQ without an account (maintainer, 2026-11-29: 区分“QQ 已绑定玩家账户”和“QQ 仅绑定了
    本地玩家资料”). `bound` stays for older pages. No profile, account, or venue data is
    returned here (whether a QQ has a profile can already be learnt from online joining);
    authentication still happens exclusively through ``/login``.
    """
    source = request.get_json(silent=True)
    if not isinstance(source, dict) or set(source) != {"qq"}:
        return jsonify({"ok": False, "error": "请求内容必须包含 QQ 号。"}), 400
    qq_number = source.get("qq")
    if not isinstance(qq_number, str) or QQ_NUMBER_PATTERN.fullmatch(qq_number.strip()) is None:
        return jsonify(
            {
                "ok": False,
                "code": "QQ_INVALID",
                "error": "QQ 号必须是 5 至 12 位数字。",
            }
        ), 400
    qq_number = qq_number.strip()
    now = int(time.time())
    subject_hash = player_auth_subject(PLAYER_ACCOUNT_LOOKUP_ACTION, qq_number)
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        limit_error = player_auth_limit_error(
            connection,
            action=PLAYER_ACCOUNT_LOOKUP_ACTION,
            subject_hash=subject_hash,
            now=now,
        )
        if limit_error is not None:
            connection.commit()
            return limit_error
        account = connection.execute(
            """
            SELECT 1
            FROM player_account AS account
            JOIN player_profile AS profile
              ON profile.device_id = account.profile_scope_id
             AND profile.profile_id = account.profile_id
             AND profile.web_account_bound = 1
            JOIN current_player_profile AS current_profile
              ON current_profile.profile_scope_id = account.profile_scope_id
             AND current_profile.profile_id = account.profile_id
            WHERE profile.qq_number = ?
            LIMIT 1
            """,
            (qq_number,),
        ).fetchone()
        profile = None
        if account is None:
            profile = connection.execute(
                """
                SELECT 1
                FROM player_profile AS profile
                JOIN current_player_profile AS current_profile
                  ON current_profile.profile_scope_id = profile.device_id
                 AND current_profile.profile_id = profile.profile_id
                WHERE profile.qq_number = ?
                LIMIT 1
                """,
                (qq_number,),
            ).fetchone()
        # Keep account-existence probing bounded without treating a successful
        # lookup as a failed password attempt. The lookup action has its own,
        # more generous request budget so normal staged-login retries do not
        # lock a player out after a handful of page refreshes.
        record_player_auth_attempt(
            connection,
            action=PLAYER_ACCOUNT_LOOKUP_ACTION,
            subject_hash=subject_hash,
            now=now,
            limit=current_app.config["PLAYER_AUTH_LOOKUP_LIMIT_REQUESTS"],
        )
        connection.commit()
    state = "ACCOUNT" if account is not None else "PROFILE" if profile is not None else "NONE"
    return jsonify({"ok": True, "bound": account is not None, "state": state})


def login_player_account():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    try:
        client = read_player_session_client(source)
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    qq_number = str(source.get("qq", "")).strip()
    password = source.get("password")
    if QQ_NUMBER_PATTERN.fullmatch(qq_number) is None or not isinstance(password, str):
        return jsonify(
            {
                "ok": False,
                "code": "ACCOUNT_LOGIN_FAILED",
                "error": "QQ 或密码不正确。",
            }
        ), 401
    now = int(time.time())
    subject_hash = player_auth_subject("login", qq_number)
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        limit_error = player_auth_limit_error(
            connection, action="login", subject_hash=subject_hash, now=now
        )
        if limit_error is not None:
            connection.commit()
            return limit_error
        account = connection.execute(
            """
            SELECT account.* FROM player_account AS account
            JOIN player_profile AS profile
              ON profile.device_id = account.profile_scope_id
             AND profile.profile_id = account.profile_id
             AND profile.web_account_bound = 1
            JOIN current_player_profile AS current_profile
              ON current_profile.profile_scope_id = account.profile_scope_id
             AND current_profile.profile_id = account.profile_id
            JOIN venue ON venue.profile_scope_id = account.profile_scope_id
            WHERE profile.qq_number = ?
            """,
            (qq_number,),
        ).fetchone()
        supplied_hash = (
            hash_player_account_password(password, bytes(account["password_salt"]))
            if account is not None
            else hash_player_account_password(password, b"\0" * 16)
        )
        if account is None or not hmac.compare_digest(
            supplied_hash, bytes(account["password_hash"])
        ):
            record_player_auth_failure(
                connection,
                action="login",
                subject_hash=subject_hash,
                now=now,
            )
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "ACCOUNT_LOGIN_FAILED",
                    "error": "QQ 或密码不正确。",
                }
            ), 401
        clear_player_auth_failures(
            connection, action="login", subject_hash=subject_hash
        )
        session_token, csrf_token, ttl_seconds = create_player_web_session(
            connection, account_id=account["account_id"], now=now, client=client
        )
        full_account = current_player_account_session_for_id(
            connection, account["account_id"]
        )
        connection.commit()
    return player_session_response(
        {"ok": True, "account": serialize_player_account(full_account)},
        client=client,
        session_token=session_token,
        csrf_token=csrf_token,
        ttl_seconds=ttl_seconds,
        now=now,
    )


def read_current_player_account():
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            response = make_response(
                jsonify(
                    {
                        "ok": False,
                        "code": "ACCOUNT_LOGIN_REQUIRED",
                        "error": "请先登录玩家账户。",
                    }
                ),
                401,
            )
            clear_player_account_cookies(response)
            return response
        session, account = current
        csrf_token = (
            None
            if session["client"] == PLAYER_SESSION_CLIENT_MOBILE
            else request.cookies.get(f"{PLAYER_ACCOUNT_SESSION_COOKIE}_csrf", "")
        )
        connection.commit()
    return jsonify(
        {
            "ok": True,
            "account": serialize_player_account(account),
            "csrf_token": csrf_token,
        }
    )


def update_current_player_account_profile():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    allowed_fields = {
        "expected_profile_revision",
        "nickname",
        "gender",
        "default_preference",
        "qq_number",
        "qq_visibility",
        *NOTIFICATION_FIELDS,
        *NOTICE_SETTING_FIELDS.values(),
        "terminal_editing_allowed",
        "visited_venues_public",
        "current_password",
    }
    if not set(source) <= allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的玩家资料字段。"}), 400
    editable_fields = set(source) - {"expected_profile_revision", "current_password"}
    if not editable_fields:
        return jsonify({"ok": False, "error": "没有需要保存的玩家资料字段。"}), 400
    try:
        expected_revision = read_integer(
            source, "expected_profile_revision", minimum=1, maximum=2**63 - 1
        )
        requested: dict[str, Any] = {}
        if "nickname" in source:
            requested["nickname"] = read_player_name(
                source, "nickname", maximum_length=18
            )
        if "gender" in source:
            requested["gender"] = read_choice(source, "gender", PLAYER_GENDERS)
        if "default_preference" in source:
            requested["default_preference"] = read_choice(
                source, "default_preference", PROFILE_PREFERENCES
            )
        if "qq_number" in source:
            requested["qq_number"] = read_qq_number(source, "qq_number")
        if "qq_visibility" in source:
            requested["qq_visibility"] = read_choice(
                source, "qq_visibility", QQ_VISIBILITIES
            )
        for field in (*NOTIFICATION_FIELDS, *NOTICE_SETTING_FIELDS.values()):
            if field in source:
                requested[field] = read_boolean(source, field)
        for field in ("terminal_editing_allowed", "visited_venues_public"):
            if field in source:
                requested[field] = read_boolean(source, field)
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400

    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "ACCOUNT_LOGIN_REQUIRED",
                    "error": "请先登录玩家账户。",
                }
            ), 401
        session, account = current
        csrf_error = require_player_account_csrf(session)
        if csrf_error is not None:
            connection.rollback()
            return csrf_error
        if account["profile_revision"] != expected_revision:
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "PLAYER_PROFILE_CHANGED",
                    "error": "玩家资料已经更新，请刷新后重试。",
                }
            ), 409

        qq_changed = (
            "qq_number" in requested
            and requested["qq_number"] != account["qq_number"]
        )
        if qq_changed:
            subject_hash = player_auth_subject("qq-change", account["account_id"])
            limit_error = player_auth_limit_error(
                connection,
                action="qq-change",
                subject_hash=subject_hash,
                now=now,
            )
            if limit_error is not None:
                connection.commit()
                return limit_error
            current_password = source.get("current_password")
            if not isinstance(current_password, str) or not hmac.compare_digest(
                hash_player_account_password(
                    current_password, bytes(account["password_salt"])
                ),
                bytes(account["password_hash"]),
            ):
                record_player_auth_failure(
                    connection,
                    action="qq-change",
                    subject_hash=subject_hash,
                    now=now,
                )
                connection.commit()
                return jsonify(
                    {
                        "ok": False,
                        "code": "CURRENT_PASSWORD_INVALID",
                        "field": "current_password",
                        "error": "当前密码不正确，QQ 没有修改。",
                    }
                ), 403
            clear_player_auth_failures(
                connection,
                action="qq-change",
                subject_hash=subject_hash,
            )
            conflict = connection.execute(
                """
                SELECT 1 FROM player_profile
                WHERE device_id = ? AND profile_id != ? AND qq_number = ?
                """,
                (
                    account["profile_scope_id"],
                    account["profile_id"],
                    requested["qq_number"],
                ),
            ).fetchone()
            if conflict is not None:
                connection.commit()
                return jsonify(
                    {
                        "ok": False,
                        "code": "QQ_ALREADY_USED",
                        "field": "qq_number",
                        "error": "这个 QQ 已绑定其他玩家资料。",
                    }
                ), 409

        nickname = requested.get("nickname")
        if nickname is not None and nickname.casefold() != account["nickname"].casefold():
            profile_conflict = connection.execute(
                """
                SELECT 1 FROM player_profile
                WHERE device_id = ? AND profile_id != ? AND lower(nickname) = lower(?)
                """,
                (account["profile_scope_id"], account["profile_id"], nickname),
            ).fetchone()
            queue_conflict = False
            snapshot_row = connection.execute(
                "SELECT device_id, queue_id, payload FROM queue_snapshot WHERE id = 1"
            ).fetchone()
            if snapshot_row is not None:
                snapshot_payload = json.loads(snapshot_row["payload"])
                queue_storage_id = queue_storage_id_for_snapshot(
                    snapshot_row["queue_id"], snapshot_payload, snapshot_row["device_id"]
                )
                for machine in snapshot_payload.get("machines", {}).values():
                    for registration in all_machine_registrations(machine):
                        if str(registration.get("display_id", "")).casefold() != nickname.casefold():
                            continue
                        contact = connection.execute(
                            """
                            SELECT player_id FROM queue_private_contact
                            WHERE queue_id = ? AND registration_id = ?
                            """,
                            (queue_storage_id, registration.get("registration_id")),
                        ).fetchone()
                        if contact is None or contact["player_id"] != account["profile_id"]:
                            queue_conflict = True
                            break
                    if queue_conflict:
                        break
            if profile_conflict is not None or queue_conflict:
                connection.rollback()
                return jsonify(
                    {
                        "ok": False,
                        "code": "NICKNAME_ALREADY_USED",
                        "field": "nickname",
                        "error": "这个昵称已经用于其他玩家资料或当前登记。",
                    }
                ), 409

        update_values = {
            "nickname": account["nickname"],
            "gender": account["gender"],
            "default_preference": account["default_preference"],
            "qq_number": account["qq_number"],
            "qq_visibility": account["qq_visibility"],
            "terminal_editing_allowed": bool(account["terminal_editing_allowed"]),
            "visited_venues_public": bool(account["visited_venues_public"]),
            **requested,
        }
        # As they stand, unless this save is about them: a profile nobody has asked about its
        # notifications keeps only the older switches.
        update_values.update(
            changed_notice_settings(account, requested)
            if any(
                field in requested
                for field in (*OLDER_NOTICE_FIELDS, *NOTICE_SETTING_FIELDS.values())
            )
            else {
                **{
                    field: account[field]
                    for field in (*OLDER_NOTICE_FIELDS, *NOTICE_SETTING_FIELDS.values())
                },
                "notification_enabled": bool(
                    requested.get("notification_enabled", account["notification_enabled"])
                ),
            }
        )
        changed = any(update_values[field] != account[field] for field in update_values)
        if changed:
            updated_at = max(now * 1000, account["profile_updated_at"] + 1)
            connection.execute(
                """
                UPDATE player_profile SET
                    nickname = ?, gender = ?, default_preference = ?,
                    qq_number = ?, qq_visibility = ?,
                    notification_enabled = ?, notify_queue_changes = ?,
                    notify_playing_position = ?, notify_online_check_in = ?,
                    notify_absence = ?, notify_machine_status = ?,
                    notify_turn = ?, notify_check_in = ?,
                    notify_registration = ?, notify_venue = ?,
                    terminal_editing_allowed = ?, visited_venues_public = ?,
                    web_profile_revision = web_profile_revision + 1,
                    profile_revision = profile_revision + 1,
                    profile_updated_at = ?
                WHERE device_id = ? AND profile_id = ?
                """,
                (
                    update_values["nickname"],
                    update_values["gender"],
                    update_values["default_preference"],
                    update_values["qq_number"],
                    update_values["qq_visibility"],
                    int(update_values["notification_enabled"]),
                    int(update_values["notify_queue_changes"]),
                    int(update_values["notify_playing_position"]),
                    int(update_values["notify_online_check_in"]),
                    int(update_values["notify_absence"]),
                    int(update_values["notify_machine_status"]),
                    *(
                        None if update_values[field] is None else int(update_values[field])
                        for field in NOTICE_SETTING_FIELDS.values()
                    ),
                    int(update_values["terminal_editing_allowed"]),
                    int(update_values["visited_venues_public"]),
                    updated_at,
                    account["profile_scope_id"],
                    account["profile_id"],
                ),
            )
        updated_account = current_player_account_session_for_id(
            connection, account["account_id"]
        )
        connection.commit()
    return jsonify(
        {
            "ok": True,
            "changed": changed,
            "account": serialize_player_account(updated_account),
            "sync_status": "WAITING_FOR_TERMINAL" if changed else "CURRENT",
        }
    )


def update_current_player_account_avatar():
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "ACCOUNT_LOGIN_REQUIRED",
                    "error": "请先登录玩家账户。",
                }
            ), 401
        session, account = current
        csrf_error = require_player_account_csrf(session)
        if csrf_error is not None:
            connection.rollback()
            return csrf_error
        account_id = account["account_id"]
        connection.commit()

    if set(request.form) != {"expected_profile_revision"}:
        return jsonify({"ok": False, "error": "头像上传参数不完整。"}), 400
    if set(request.files) != {"avatar"}:
        return jsonify({"ok": False, "error": "请选择一张头像图片。"}), 400
    try:
        expected_revision = int(request.form["expected_profile_revision"])
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "玩家资料版本无效。"}), 400
    if expected_revision < 1 or expected_revision > 2**63 - 1:
        return jsonify({"ok": False, "error": "玩家资料版本无效。"}), 400

    upload = request.files["avatar"]
    raw = upload.stream.read(MAX_AVATAR_UPLOAD_BYTES + 1)
    try:
        normalized = normalize_avatar_upload(raw)
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    avatar_reference = secrets.token_hex(32)
    persisted_avatar_path: Path | None = None
    try:
        with open_database() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = current_player_account_session(connection)
            if current is None or current[1]["account_id"] != account_id:
                connection.rollback()
                return jsonify(
                    {
                        "ok": False,
                        "code": "ACCOUNT_LOGIN_REQUIRED",
                        "error": "登录状态已经变化，请重新登录后再试。",
                    }
                ), 401
            session, account = current
            csrf_error = require_player_account_csrf(session)
            if csrf_error is not None:
                connection.rollback()
                return csrf_error
            if account["profile_revision"] != expected_revision:
                connection.rollback()
                return jsonify(
                    {
                        "ok": False,
                        "code": "PLAYER_PROFILE_CHANGED",
                        "error": "玩家资料已经在其他端更新，请刷新后重试。",
                    }
                ), 409
            persisted_avatar_path = persist_avatar_bytes(avatar_reference, normalized)
            now = int(time.time())
            updated_at = max(now * 1000, account["profile_updated_at"] + 1)
            connection.execute(
                """
                UPDATE player_profile SET
                    avatar_reference = ?,
                    web_profile_revision = web_profile_revision + 1,
                    profile_revision = profile_revision + 1,
                    profile_updated_at = ?
                WHERE device_id = ? AND profile_id = ?
                """,
                (
                    avatar_reference,
                    updated_at,
                    account["profile_scope_id"],
                    account["profile_id"],
                ),
            )
            updated_account = current_player_account_session_for_id(
                connection, account["account_id"]
            )
            connection.commit()
    except Exception:
        if persisted_avatar_path is not None:
            persisted_avatar_path.unlink(missing_ok=True)
        raise
    return jsonify(
        {
            "ok": True,
            "changed": True,
            "account": serialize_player_account(updated_account),
            "sync_status": "WAITING_FOR_TERMINAL",
        }
    )


def update_current_player_account_password():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    current_password = source.get("current_password")
    try:
        new_password = validate_player_account_password(source.get("new_password"))
        confirmation = validate_player_account_password(
            source.get("new_password_confirmation")
        )
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    if new_password != confirmation:
        return jsonify(
            {
                "ok": False,
                "code": "PASSWORD_CONFIRMATION_MISMATCH",
                "field": "new_password_confirmation",
                "error": "两次输入的新密码不一致。",
            }
        ), 400
    if not isinstance(current_password, str):
        return jsonify(
            {
                "ok": False,
                "code": "CURRENT_PASSWORD_REQUIRED",
                "field": "current_password",
                "error": "请输入当前账户密码。",
            }
        ), 400
    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "ACCOUNT_LOGIN_REQUIRED",
                    "error": "请先登录玩家账户。",
                }
            ), 401
        session, account = current
        csrf_error = require_player_account_csrf(session)
        if csrf_error is not None:
            connection.rollback()
            return csrf_error
        subject_hash = player_auth_subject("password-change", account["account_id"])
        limit_error = player_auth_limit_error(
            connection,
            action="password-change",
            subject_hash=subject_hash,
            now=now,
        )
        if limit_error is not None:
            connection.commit()
            return limit_error
        supplied_hash = hash_player_account_password(
            current_password, bytes(account["password_salt"])
        )
        if not hmac.compare_digest(supplied_hash, bytes(account["password_hash"])):
            record_player_auth_failure(
                connection,
                action="password-change",
                subject_hash=subject_hash,
                now=now,
            )
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "CURRENT_PASSWORD_INVALID",
                    "field": "current_password",
                    "error": "当前密码不正确，密码没有修改。",
                }
            ), 403
        clear_player_auth_failures(
            connection,
            action="password-change",
            subject_hash=subject_hash,
        )
        if hmac.compare_digest(
            hash_player_account_password(
                new_password, bytes(account["password_salt"])
            ),
            bytes(account["password_hash"]),
        ):
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "PASSWORD_UNCHANGED",
                    "error": "新密码不能与当前密码相同。",
                }
            ), 400
        salt = secrets.token_bytes(16)
        password_hash = hash_player_account_password(new_password, salt)
        connection.execute(
            """
            UPDATE player_account
            SET password_salt = ?, password_hash = ?,
                password_changed_at = ?, updated_at = ?
            WHERE account_id = ?
            """,
            (salt, password_hash, now, now, account["account_id"]),
        )
        connection.execute(
            """
            UPDATE player_web_session
            SET revoked_at = ?
            WHERE account_id = ? AND session_id != ? AND revoked_at IS NULL
            """,
            (now, account["account_id"], session["session_id"]),
        )
        delete_push_subscriptions_of_ended_sessions(connection, account["account_id"])
        updated_account = current_player_account_session_for_id(
            connection, account["account_id"]
        )
        connection.commit()
    return jsonify(
        {
            "ok": True,
            "account": serialize_player_account(updated_account),
            "message": "密码已修改，这个账户在其他设备上的登录已退出。",
        }
    )


def read_current_player_account_queue():
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "ACCOUNT_LOGIN_REQUIRED",
                    "error": "请先登录玩家账户。",
                }
            ), 401
        _, account = current
        snapshot_row = connection.execute(
            """
            SELECT queue_id, revision, payload, device_id, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None:
            connection.commit()
            return jsonify(
                {
                    "ok": True,
                    "queue": None,
                    "registrations": [],
                    "error": "现场终端尚未同步排队状态。",
                }
            )
        snapshot = json.loads(snapshot_row["payload"])
        queue_storage_id, _ = snapshot_storage_context(snapshot_row, snapshot)
        contexts = find_profile_registration_contexts(
            connection,
            queue_storage_id,
            snapshot,
            account["profile_id"],
        )
        connection.commit()

    now = int(time.time())
    return jsonify(
        {
            "ok": True,
            "queue": serialize_account_queue_context(snapshot_row, snapshot, now),
            "registrations": serialize_account_registrations(snapshot, contexts),
        }
    )


def player_terminal_online(snapshot_row: sqlite3.Row, now: int) -> bool:
    return (
        max(0, now - snapshot_row["received_at"])
        <= current_app.config["ONLINE_TIMEOUT_SECONDS"]
    )


def serialize_account_queue_context(
    snapshot_row: sqlite3.Row, snapshot: dict[str, Any], now: int
) -> dict[str, Any]:
    terminal_online = player_terminal_online(snapshot_row, now)
    remote_actions = bool(
        terminal_online and snapshot.get("website_remote_enabled", False)
    )
    machines = {
        machine_id: serialize_remote_machine(machine_id, machine)
        for machine_id, machine in snapshot.get("machines", {}).items()
    }
    return {
        "queue_id": snapshot_row["queue_id"],
        "revision": snapshot_row["revision"],
        "machine_configuration_revision": snapshot.get(
            "machine_configuration_revision", 1
        ),
        "received_at": snapshot_row["received_at"] * 1000,
        "terminal_online": terminal_online,
        "remote_actions": remote_actions,
        # As capabilities.fixed_pair_passing_supported of the status API.
        "fixed_pair_passing_supported": bool(
            remote_actions and fixed_pair_passing_supported(snapshot)
        ),
        "queue_rules": snapshot.get("queue_rules")
        or normalize_public_queue_rules(None),
        "machines": list(machines.values()),
    }


def serialize_account_registrations(
    snapshot: dict[str, Any], contexts: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    registrations = []
    for context in contexts:
        registration = context["registration"]
        machine = snapshot.get("machines", {}).get(context["machine_id"], {})
        registrations.append(
            {
                "registration_id": registration["registration_id"],
                "display_id": registration["display_id"],
                "machine_id": context["machine_id"],
                "machine_stable_id": context["machine_stable_id"],
                "machine_name": context["machine_name"],
                "machine_operational": context["machine_operational"],
                "position": context["position"],
                "position_index": context["position_index"],
                "estimated_wait_minutes": context["estimated_wait_minutes"],
                "estimated_wait_uncertain": context["estimated_wait_uncertain"],
                # The wait if the system arranges nobody between the two machines, shown on its
                # own line; absent from older terminals.
                "estimated_wait_upper_minutes": context.get("estimated_wait_upper_minutes"),
                # The registration's own wait rather than its position's (see
                # own_estimated_wait_minutes): the website keeps it where it would otherwise
                # show the position's time from the queue page.
                "estimated_wait_is_own": bool(context.get("estimated_wait_is_own", False)),
                "wait_minutes_if_online_missing": registration.get(
                    "wait_minutes_if_online_missing"
                ),
                # In the group that enters a playing position next (即将轮到); older terminals
                # leave it out, and the app then does not remind.
                "next_group": bool(registration.get("next_group", False))
                and context["position"] != "PLAYING",
                # Passing over a registration that plays alone; older terminals leave both out.
                "allows_passing": bool(registration.get("allows_passing", False)),
                "passing_over": list(registration.get("passing_over") or []),
                "preference": registration["preference"],
                "fixed_pair": registration["fixed_pair"],
                "fixed_pair_id": registration["fixed_pair_id"],
                "deferred_once": registration["deferred_once"],
                "skips_one_turn": bool(registration.get("skips_one_turn", False)),
                "temporarily_away": registration["temporarily_away"],
                "temporary_away_skipped_turns": registration[
                    "temporary_away_skipped_turns"
                ],
                "defer_one_round_used": bool(
                    registration.get("defer_one_round_used", False)
                ),
                "online_registration_not_played": bool(
                    registration.get("online_registration_not_played", False)
                ),
                "online_registration_pending_check_in": registration.get(
                    "online_registration_pending_check_in", False
                ),
                # 线上登记，已签到; snapshots stored before the field existed leave it out.
                "online_registration_checked_in": bool(
                    registration.get("online_registration_checked_in", False)
                ),
                "also_queues_at_paired_machine": registration.get(
                    "also_queues_at_paired_machine", False
                ),
                "skips_paired_machine_this_round": bool(
                    registration.get("skips_paired_machine_this_round", False)
                ),
                # A preview at the other machine announces a move, and from when on.
                "paired_arrangement_announced": bool(
                    registration.get("paired_arrangement_announced", False)
                ),
                "paired_arrangement_not_before": registration.get(
                    "paired_arrangement_not_before"
                ),
                "paired_machine_id": machine.get("paired_machine_id"),
                "machine_capacity": machine_capacity(machine),
                # When the registration was created, when its time to check in began and how
                # long that is, for the player app's ongoing notification (its progress, and
                # 请在 HH:mm 前签到; design 4.4, 2026-11-28).
                "created_at": registration.get("created_at"),
                "online_check_in_started_at": registration.get(
                    "online_check_in_started_at", registration.get("created_at")
                ),
                "online_check_in": snapshot_online_check_in(snapshot),
                # In a playing position: since when the round runs, and the nicknames of the
                # other registrations of the same group (已游玩 N 分钟, 与“小雨”共同游玩).
                "playing_started_at": context.get("playing_started_at")
                if context["position"] == "PLAYING"
                else None,
                "partner_display_ids": [
                    other.get("display_id")
                    for other in context.get("position_registrations", [])
                    if isinstance(other, dict)
                    and other.get("registration_id") != registration["registration_id"]
                    and other.get("display_id")
                ],
            }
        )
    return registrations


class SlidingWindowLimiter:
    """At most [limit] requests per key in any [window] seconds, kept in this process only."""

    def __init__(self, window: int = 60, max_keys: int = 10_000):
        self.window = window
        self.max_keys = max_keys
        self.requests: dict[str, deque] = {}
        self.lock = threading.Lock()

    def allow(self, key: str, limit: int, now: float) -> bool:
        with self.lock:
            if len(self.requests) > self.max_keys:
                self.requests = {
                    held_key: times
                    for held_key, times in self.requests.items()
                    if times and times[-1] > now - self.window
                }
            times = self.requests.setdefault(key, deque())
            while times and times[0] <= now - self.window:
                times.popleft()
            if len(times) >= max(1, limit):
                return False
            times.append(now)
            return True


PLAYER_STATUS_LIMITER = SlidingWindowLimiter()


def player_status_rate_limited() -> bool:
    token = player_session_bearer_token() or request.cookies.get(
        PLAYER_ACCOUNT_SESSION_COOKIE, ""
    )
    if not token:
        return False
    return not PLAYER_STATUS_LIMITER.allow(
        player_account_token_hash(token[:256]),
        current_app.config["PLAYER_STATUS_LIMIT_PER_MINUTE"],
        time.monotonic(),
    )


def read_current_player_account_status():
    """What the player app asks every few seconds while its player has a registration.

    "since" is the version the app last saw: the queue batch and the terminal's revision of
    it. While it is unchanged the answer is short and the snapshot is not even parsed.
    "after_event" is the cursor of the last event the app handled for this player; the
    answer lists the player's later events, which are the reminders the app may show. Without
    it the answer gives only the latest cursor, so a fresh start does not replay old events.
    """
    since = request.args.get("since", "").strip()
    after_text = request.args.get("after_event", "").strip()
    after: int | None = None
    if after_text:
        try:
            after = int(after_text)
        except ValueError:
            after = -1
        if not 0 <= after <= SQLITE_INTEGER_MAXIMUM:
            return jsonify({"ok": False, "error": "after_event 数值无效。"}), 400
    if len(since) > 200:
        return jsonify({"ok": False, "error": "since 数值无效。"}), 400
    if player_status_rate_limited():
        return jsonify(
            {
                "ok": False,
                "code": "STATUS_RATE_LIMITED",
                "error": "请求过于频繁，请稍后再试。",
            }
        ), 429

    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "ACCOUNT_LOGIN_REQUIRED",
                    "error": "请先登录玩家账户。",
                }
            ), 401
        _, account = current
        latest_cursor_row = connection.execute(
            "SELECT COALESCE(MAX(id), 0) AS latest FROM queue_event"
        ).fetchone()
        latest_cursor = int(latest_cursor_row["latest"])
        events: list[dict[str, Any]] = []
        if after is not None and after < latest_cursor:
            cleanup_expired_event_recipients(connection, now)
            rows = connection.execute(
                """
                SELECT event.id, event.event_id, event.occurred_at, event.machine_id,
                       event.machine_stable_id, event.machine_name, event.event_type,
                       event.title, event.detail, event.operation_source,
                       event.notification_categories, recipient.registration_id
                FROM queue_event AS event
                JOIN queue_event_recipient AS recipient
                  ON recipient.queue_id = event.queue_id
                 AND recipient.event_id = event.event_id
                WHERE recipient.profile_id = ? AND recipient.for_app = 1 AND event.id > ?
                ORDER BY event.id ASC
                LIMIT ?
                """,
                (account["profile_id"], after, MAX_LOG_PAGE_SIZE),
            ).fetchall()
            seen: set[str] = set()
            for row in rows:
                if row["event_id"] in seen:
                    continue
                seen.add(row["event_id"])
                events.append(
                    {
                        "cursor": row["id"],
                        "event_id": row["event_id"],
                        "occurred_at": row["occurred_at"],
                        "machine_id": row["machine_id"],
                        "machine_stable_id": row["machine_stable_id"],
                        "machine_name": compact_middle_dots(row["machine_name"]),
                        "type": row["event_type"],
                        "title": compact_middle_dots(row["title"]),
                        "detail": compact_middle_dots(row["detail"]),
                        "operation_source": row["operation_source"],
                        "notification_categories": stored_event_notification_categories(row),
                        "registration_id": row["registration_id"],
                    }
                )
            if len(rows) == MAX_LOG_PAGE_SIZE:
                # More are waiting: the app asks again from the last one it got.
                latest_cursor = rows[-1]["id"]
        notices = (
            read_player_notices(connection, account["profile_id"], after, latest_cursor)
            if after is not None and after < latest_cursor
            else []
        )
        snapshot_row = connection.execute(
            "SELECT queue_id, revision, device_id, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            connection.commit()
            return jsonify(
                {
                    "ok": True,
                    "version": "",
                    "changed": since != "",
                    "terminal_online": False,
                    "test_data": request_test_session() is not None,
                    "queue": None,
                    "registrations": [],
                    "events": events,
                    "notices": notices,
                    "latest_event_cursor": latest_cursor,
                }
            )
        version = f"{snapshot_row['queue_id']}:{snapshot_row['revision']}"
        terminal_online = player_terminal_online(snapshot_row, now)
        if since == version:
            connection.commit()
            return jsonify(
                {
                    "ok": True,
                    "version": version,
                    "changed": False,
                    "terminal_online": terminal_online,
                    "test_data": request_test_session() is not None,
                    "events": events,
                    "notices": notices,
                    "latest_event_cursor": latest_cursor,
                }
            )
        full_row = connection.execute(
            """
            SELECT queue_id, revision, payload, device_id, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        snapshot = json.loads(full_row["payload"])
        queue_storage_id, _ = snapshot_storage_context(full_row, snapshot)
        contexts = find_profile_registration_contexts(
            connection, queue_storage_id, snapshot, account["profile_id"]
        )
        connection.commit()
    return jsonify(
        {
            "ok": True,
            "version": f"{full_row['queue_id']}:{full_row['revision']}",
            "changed": True,
            "terminal_online": player_terminal_online(full_row, now),
            # A test sync is shown: what the app does is not kept, and its reminders end with it.
            "test_data": request_test_session() is not None,
            "queue": serialize_account_queue_context(full_row, snapshot, now),
            "registrations": serialize_account_registrations(snapshot, contexts),
            # Whether the terminal says what each player is told; the app then goes by the
            # notices and leaves the events alone.
            "notices_supported": bool(snapshot.get("player_notices_supported", False)),
            "events": events,
            "notices": notices,
            "latest_event_cursor": latest_cursor,
        }
    )


def create_player_account_queue_operation_command():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    allowed_fields = {
        "request_id",
        "operation",
        "target_machine_id",
        "preference",
        "also_queues_at_paired_machine",
        "allows_passing",
        # CREATE_FIXED_PAIR and RENAME_REGISTRATION (2026-11-28).
        "partner_registration_id",
        "display_id",
        "expected_queue_id",
        "expected_registration_id",
        "expected_machine_id",
        "expected_position",
        "expected_fixed_pair_id",
        "expected_absence_status",
        "expected_temporary_away_skipped_turns",
        "expected_pending_check_in",
        "expected_machine_configuration_revision",
        "expected_machine_stable_id",
        "expected_target_machine_stable_id",
    }
    if set(source) - allowed_fields:
        return jsonify(
            {"ok": False, "error": "请求包含不支持的个人排队操作字段。"}
        ), 400
    if source.get("operation") == "JOIN_QUEUE":
        return jsonify(
            {"ok": False, "error": "加入排队请使用网页端的“加入排队”入口。"}
        ), 400
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "ACCOUNT_LOGIN_REQUIRED",
                    "error": "请先登录玩家账户。",
                }
            ), 401
        session, account = current
        csrf_error = require_player_account_csrf(session)
        if csrf_error is not None:
            connection.rollback()
            return csrf_error
        actor_qq = account["qq_number"]
        actor_profile_id = account["profile_id"]
        operation_client = session["client"]
        connection.commit()
    return create_queue_operation_command(
        {**source, "actor_qq": actor_qq},
        "WEBSITE_REMOTE",
        actor_profile_id=actor_profile_id,
        operation_client=operation_client,
    )


def logout_player_account():
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is not None:
            session, _ = current
            csrf_error = require_player_account_csrf(session)
            if csrf_error is not None:
                connection.rollback()
                return csrf_error
            connection.execute(
                "UPDATE player_web_session SET revoked_at = ? WHERE session_id = ?",
                (int(time.time()), session["session_id"]),
            )
            # The browsers this session asked to be notified stop being notified.
            connection.execute(
                "DELETE FROM player_push_subscription WHERE session_id = ?",
                (session["session_id"],),
            )
        connection.commit()
    if current is not None and request_test_session() is not None:
        # Signing out is not undone by the end of a test.
        with open_official_database() as connection:
            connection.execute(
                "UPDATE player_web_session SET revoked_at = ?"
                " WHERE session_id = ? AND revoked_at IS NULL",
                (int(time.time()), current[0]["session_id"]),
            )
            connection.execute(
                "DELETE FROM player_push_subscription WHERE session_id = ?",
                (current[0]["session_id"],),
            )
            connection.commit()
    response = make_response(jsonify({"ok": True}))
    clear_player_account_cookies(response)
    return response


# --- the website's push notifications (1.2.0) -----------------------------------------------------
# Web Push (webpush.py: RFC 8030, 8291 and 8292) of the notices the terminal uploads, to the
# browsers in which a player account asked for them. The website subscribes with the server's
# public key and keeps the subscription with the account; an upload that stores notices hands
# them to a background job after its commit, which sends each notice once.

PUSH_LOGGER = logging.getLogger("maimai_q.push")
PUSH_NOT_CONFIGURED_DETAIL = "服务端尚未配置推送。"
PUSH_SUBSCRIPTION_FIELDS = {"endpoint", "keys", "device", "expirationTime"}
MAX_PUSH_ENDPOINT_CHARACTERS = 1024
MAX_PUSH_KEY_CHARACTERS = 200
MAX_PUSH_DEVICE_CHARACTERS = 60
MAX_PUSH_SUBSCRIPTIONS_PER_ACCOUNT = 10
# A subscription whose messages fail this many times in a row is dropped.
MAX_PUSH_FAILURES = 5
# A notice that happened longer ago than this when the terminal uploaded it is not pushed: a
# terminal catching up after being offline does not ring phones about what is over.
PUSH_NOTICE_MAX_AGE_SECONDS = 10 * 60
PUSH_TIMEOUT_SECONDS = 5
PUSH_URGENT_CATEGORIES = {"TURN", "CHECK_IN"}
# How long a push service keeps a message for a browser that is not reachable.
PUSH_URGENT_TTL_SECONDS = 10 * 60
PUSH_TTL_SECONDS = 60 * 60
PUSH_WORKERS = 2
PUSH_MAX_PENDING_JOBS = 100
PUSH_FORBIDDEN_HOSTS = ("localhost", ".localhost", ".local", ".internal", ".arpa")


class PushJobs:
    """A few threads of this server process that send the push messages.

    At most [max_pending] jobs wait; more are dropped with a warning, so that a push service that
    hangs cannot take the server's memory.
    """

    def __init__(self, workers: int, max_pending: int):
        self.workers = workers
        self.max_pending = max_pending
        self.lock = threading.Lock()
        self.executor: ThreadPoolExecutor | None = None
        self.pending = 0

    def submit(self, job) -> None:
        with self.lock:
            if self.pending >= self.max_pending:
                PUSH_LOGGER.warning("Web push skipped: %s jobs are already waiting", self.pending)
                return
            if self.executor is None:
                # Made in the server process that uses it, not before a fork.
                self.executor = ThreadPoolExecutor(
                    max_workers=self.workers, thread_name_prefix="web-push"
                )
            self.pending += 1

        def run():
            try:
                job()
            except Exception:
                PUSH_LOGGER.exception("Web push job failed")
            finally:
                with self.lock:
                    self.pending -= 1

        self.executor.submit(run)


PUSH_JOBS = PushJobs(PUSH_WORKERS, PUSH_MAX_PENDING_JOBS)


def dispatch_push_job(job) -> None:
    """The default PUSH_DISPATCHER: the job runs in the background (tests run it at once)."""
    PUSH_JOBS.submit(job)


_VAPID_KEYS: dict[str, tuple[Any, Any]] = {}
_VAPID_KEYS_LOCK = threading.Lock()


def load_vapid_key(path: str) -> "webpush.VapidKey | None":
    """The key in [path], read again when the file changes; None when it cannot be used."""
    try:
        stat = os.stat(path)
        version: Any = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        version = None
    with _VAPID_KEYS_LOCK:
        cached = _VAPID_KEYS.get(path)
        if cached is not None and cached[0] == version:
            return cached[1]
        key = None
        if version is None:
            PUSH_LOGGER.error("Web push is off: the VAPID key file cannot be read")
        else:
            try:
                key = webpush.VapidKey.from_file(path)
            except Exception as error:
                PUSH_LOGGER.error(
                    "Web push is off: the VAPID key cannot be used (%s)", type(error).__name__
                )
        _VAPID_KEYS[path] = (version, key)
        return key


def push_configuration_error(message: str) -> None:
    """Logged once for each app and each reason, not at every request."""
    logged = current_app.extensions.setdefault("maimai_q_push_errors", set())
    if message not in logged:
        logged.add(message)
        PUSH_LOGGER.error(message)


def push_configuration() -> "tuple[webpush.VapidKey, str] | None":
    """The server's VAPID key and subject; None while push is not configured."""
    path = (current_app.config.get("VAPID_PRIVATE_KEY_PATH") or "").strip()
    if not path:
        return None
    if webpush is None:
        push_configuration_error(
            "Web push is off: webpush.py or the cryptography package is missing"
        )
        return None
    subject = (current_app.config.get("VAPID_SUBJECT") or "").strip() or (
        current_app.config.get("PUBLIC_SITE_URL") or ""
    ).strip()
    if not webpush.valid_subject(subject):
        # The push services want to know whom to contact (Apple's refuses a message without).
        push_configuration_error(
            "Web push is off: QUEUE_VAPID_SUBJECT is neither a mailto: address nor an https URL"
            f" ({'empty' if not subject else 'invalid'})"
        )
        return None
    key = load_vapid_key(path)
    return None if key is None else (key, subject)


def push_not_configured_response():
    return jsonify(
        {"ok": False, "code": "PUSH_NOT_CONFIGURED", "error": PUSH_NOT_CONFIGURED_DETAIL}
    ), 503


def push_login_required_response():
    return jsonify(
        {"ok": False, "code": "ACCOUNT_LOGIN_REQUIRED", "error": "请先登录玩家账户。"}
    ), 401


def push_subscription_error(message: str, field: str) -> ValidationError:
    return ValidationError(message, code="PUSH_SUBSCRIPTION_INVALID", field=field)


def read_push_endpoint_text(value: Any) -> str:
    """Any endpoint a subscription could have been saved with (deleting and asking)."""
    if not isinstance(value, str) or not value or len(value) > MAX_PUSH_ENDPOINT_CHARACTERS:
        raise push_subscription_error(
            f"推送地址无效：必须是不超过 {MAX_PUSH_ENDPOINT_CHARACTERS} 个字符的 https 地址。",
            "endpoint",
        )
    return value


def read_push_endpoint(value: Any) -> str:
    """The endpoint of a browser's push service, which this server is going to POST to.

    It comes from a browser, so it must be an https URL on port 443 of a host name: not an
    address, not a name of the local network, not with user and password.
    """
    endpoint = read_push_endpoint_text(value)
    invalid = push_subscription_error(
        f"推送地址无效：必须是不超过 {MAX_PUSH_ENDPOINT_CHARACTERS} 个字符的 https 地址。",
        "endpoint",
    )
    if any(character.isspace() or not character.isprintable() for character in endpoint):
        raise invalid
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError as error:
        raise invalid from error
    host = (parts.hostname or "").lower()
    if (
        parts.scheme != "https"
        or not host
        or "." not in host
        or port not in (None, 443)
        or parts.username is not None
        or parts.password is not None
        or parts.fragment
        or host == PUSH_FORBIDDEN_HOSTS[0]
        or host.endswith(PUSH_FORBIDDEN_HOSTS[1:])
    ):
        raise invalid
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return endpoint
    raise invalid


def read_push_keys(value: Any) -> tuple[str, str]:
    """p256dh (an uncompressed P-256 point, 65 bytes) and auth (16 bytes), base64url."""
    if not isinstance(value, dict) or set(value) != {"p256dh", "auth"}:
        raise push_subscription_error("推送密钥无效：必须包含 p256dh 和 auth。", "keys")
    decoded = {}
    for name in ("p256dh", "auth"):
        text = value[name]
        try:
            if not isinstance(text, str) or len(text) > MAX_PUSH_KEY_CHARACTERS:
                raise webpush.WebPushError("not a key")
            decoded[name] = webpush.b64url_decode(text)
            if name == "p256dh":
                webpush.p256_public_key(decoded[name])
            elif len(decoded[name]) != webpush.AUTH_SECRET_BYTES:
                raise webpush.WebPushError("not 16 bytes")
        except webpush.WebPushError as error:
            raise push_subscription_error(
                "推送密钥无效：p256dh 必须是 65 字节的 P-256 公钥，auth 必须是 16 字节，"
                "均使用 base64url 编码。",
                f"keys.{name}",
            ) from error
    return webpush.b64url_encode(decoded["p256dh"]), webpush.b64url_encode(decoded["auth"])


def read_push_device(value: Any) -> str | None:
    """A short description of the browser the website may give, kept for the maintainer."""
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or len(value) > MAX_PUSH_DEVICE_CHARACTERS
        or not value.isprintable()
    ):
        raise push_subscription_error(
            f"设备说明无效：最多 {MAX_PUSH_DEVICE_CHARACTERS} 个字符。", "device"
        )
    return value.strip() or None


def read_push_public_key():
    """GET /api/player-account/push/public-key: what the browser subscribes with."""
    configuration = push_configuration()
    if configuration is None:
        return push_not_configured_response()
    return jsonify({"ok": True, "public_key": configuration[0].application_server_key})


def save_push_subscription():
    """POST /api/player-account/push/subscriptions: this browser is to be notified."""
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    if set(source) - PUSH_SUBSCRIPTION_FIELDS:
        return jsonify({"ok": False, "error": "请求包含不支持的字段。"}), 400
    if push_configuration() is None:
        return push_not_configured_response()
    try:
        endpoint = read_push_endpoint(source.get("endpoint"))
        p256dh, auth = read_push_keys(source.get("keys"))
        device = read_push_device(source.get("device"))
        # PushSubscription.toJSON() has it; the push service decides when a subscription ends.
        expiration = source.get("expirationTime")
        if expiration is not None and type(expiration) not in (int, float):
            raise push_subscription_error("expirationTime 必须是数字或 null。", "expirationTime")
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    user_agent = device or (
        "".join(
            character
            for character in request.headers.get("User-Agent", "")
            if character.isprintable()
        )[:MAX_PUSH_DEVICE_CHARACTERS].strip()
        or None
    )
    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            return push_login_required_response()
        session, account = current
        csrf_error = require_player_account_csrf(session)
        if csrf_error is not None:
            connection.rollback()
            return csrf_error
        # One browser, one subscription: an endpoint saved by another account moves to this one.
        connection.execute(
            """
            INSERT INTO player_push_subscription
                (account_id, session_id, endpoint, p256dh, auth, user_agent,
                 created_at, updated_at, last_success_at, failure_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 0)
            ON CONFLICT(endpoint) DO UPDATE SET
                created_at = CASE WHEN account_id = excluded.account_id
                    THEN created_at ELSE excluded.created_at END,
                last_success_at = CASE WHEN account_id = excluded.account_id
                    THEN last_success_at ELSE NULL END,
                account_id = excluded.account_id,
                session_id = excluded.session_id,
                p256dh = excluded.p256dh,
                auth = excluded.auth,
                user_agent = excluded.user_agent,
                updated_at = excluded.updated_at,
                failure_count = 0
            """,
            (
                account["account_id"],
                session["session_id"],
                endpoint,
                p256dh,
                auth,
                user_agent,
                now,
                now,
            ),
        )
        connection.execute(
            """
            DELETE FROM player_push_subscription
            WHERE account_id = ? AND id NOT IN (
                SELECT id FROM player_push_subscription
                WHERE account_id = ?
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
            )
            """,
            (account["account_id"], account["account_id"], MAX_PUSH_SUBSCRIPTIONS_PER_ACCOUNT),
        )
        connection.commit()
    return jsonify({"ok": True}), 201


def delete_push_subscription():
    """DELETE /api/player-account/push/subscriptions: this browser is no longer to be notified."""
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    if set(source) - {"endpoint"}:
        return jsonify({"ok": False, "error": "请求包含不支持的字段。"}), 400
    try:
        endpoint = read_push_endpoint_text(source.get("endpoint"))
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            return push_login_required_response()
        session, account = current
        csrf_error = require_player_account_csrf(session)
        if csrf_error is not None:
            connection.rollback()
            return csrf_error
        connection.execute(
            "DELETE FROM player_push_subscription WHERE endpoint = ? AND account_id = ?",
            (endpoint, account["account_id"]),
        )
        connection.commit()
    if request_test_session() is not None:
        # Like signing out, switching the notifications off is not undone by the end of a test.
        with open_official_database() as connection:
            connection.execute(
                "DELETE FROM player_push_subscription WHERE endpoint = ? AND account_id = ?",
                (endpoint, account["account_id"]),
            )
            connection.commit()
    return "", 204


def read_push_subscription_status():
    """GET /api/player-account/push/subscriptions/status?endpoint=…: is this browser notified."""
    try:
        endpoint = read_push_endpoint_text(request.args.get("endpoint"))
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = current_player_account_session(connection)
        if current is None:
            connection.commit()
            return push_login_required_response()
        _, account = current
        subscribed = connection.execute(
            "SELECT 1 FROM player_push_subscription WHERE endpoint = ? AND account_id = ?",
            (endpoint, account["account_id"]),
        ).fetchone()
        connection.commit()
    return jsonify({"ok": True, "subscribed": subscribed is not None})


def delete_push_subscriptions_of_ended_sessions(
    connection: sqlite3.Connection, account_id: str
) -> None:
    """The browsers whose sign-in was ended (a password changed or reset) are no longer notified."""
    connection.execute(
        """
        DELETE FROM player_push_subscription
        WHERE account_id = ? AND session_id IN (
            SELECT session_id FROM player_web_session
            WHERE account_id = ? AND revoked_at IS NOT NULL
        )
        """,
        (account_id, account_id),
    )


def queue_notice_pushes(
    notices: list[dict[str, Any]], *, profile_scope_id: str, captured_at: int
) -> None:
    """Hands the notices an upload has just stored to a push job, when push is configured.

    Whatever goes wrong here is logged: the upload has been stored and is answered as such.
    """
    try:
        start_notice_pushes(notices, profile_scope_id=profile_scope_id, captured_at=captured_at)
    except Exception:
        PUSH_LOGGER.exception("Web push could not be started")


def start_notice_pushes(
    notices: list[dict[str, Any]], *, profile_scope_id: str, captured_at: int
) -> None:
    # Measured on the terminal's own clock, which wrote both times.
    fresh = [
        notice
        for notice in notices
        if captured_at - notice["occurred_at"] <= PUSH_NOTICE_MAX_AGE_SECONDS * 1000
    ]
    if not fresh:
        return
    configuration = push_configuration()
    if configuration is None:
        return
    session = request_test_session()
    job = NoticePushJob(
        # The notices of a test sync are in its copy, and so are the subscriptions it reaches.
        database_path=(
            test_database_path(current_app.config["DATABASE_PATH"], session["session_id"])
            if session is not None
            else current_app.config["DATABASE_PATH"]
        ),
        profile_scope_id=profile_scope_id,
        notices=fresh,
        vapid_key=configuration[0],
        subject=configuration[1],
        site_url=(current_app.config.get("PUBLIC_SITE_URL") or "").strip() or None,
        sender=current_app.config["PUSH_SENDER"],
    )
    current_app.config["PUSH_DISPATCHER"](job.run)


class NoticePushJob:
    """Sends the notices of one upload to the subscriptions of their players.

    Runs without the app context and without the request. Each notice is taken up once in the
    database (queue_event_notice.pushed_at), so that no notice is sent twice; the settings are
    read again, as the player may have changed them a moment ago. No transaction is held while
    the push services are asked.
    """

    def __init__(
        self,
        *,
        database_path: str,
        profile_scope_id: str,
        notices: list[dict[str, Any]],
        vapid_key: "webpush.VapidKey",
        subject: str,
        site_url: str | None,
        sender,
    ):
        self.database_path = database_path
        self.profile_scope_id = profile_scope_id
        self.notices = notices
        self.vapid_key = vapid_key
        self.subject = subject
        self.site_url = site_url
        self.sender = sender

    def run(self) -> None:
        try:
            connection = connect_database(self.database_path, existing=True)
        except sqlite3.Error:
            # The test sync it belonged to has ended.
            return
        try:
            deliveries = self.take_up(connection)
            if deliveries:
                self.record(connection, self.send(deliveries))
        finally:
            connection.close()

    def take_up(self, connection: sqlite3.Connection) -> list[tuple[sqlite3.Row, dict[str, Any]]]:
        now = int(time.time())
        deliveries = []
        connection.execute("BEGIN IMMEDIATE")
        try:
            seen = set()
            for notice in self.notices:
                # A notice to every registration of an old queue (registration_id null) can
                # reach one player twice; the player is told once.
                key = (notice["queue_id"], notice["event_id"], notice["position"], notice["profile_id"])
                if key in seen:
                    continue
                seen.add(key)
                taken = connection.execute(
                    """
                    UPDATE queue_event_notice SET pushed_at = ?
                    WHERE queue_id = ? AND event_id = ? AND position = ? AND profile_id = ?
                      AND pushed_at IS NULL
                    """,
                    (now, *key),
                ).rowcount
                if not taken:
                    continue
                profile = connection.execute(
                    """
                    SELECT account.account_id, profile.*
                    FROM player_account AS account
                    JOIN player_profile AS profile
                      ON profile.device_id = account.profile_scope_id
                     AND profile.profile_id = account.profile_id
                     AND profile.web_account_bound = 1
                    WHERE account.profile_scope_id = ? AND account.profile_id = ?
                    """,
                    (self.profile_scope_id, notice["profile_id"]),
                ).fetchone()
                if (
                    profile is None
                    or not profile["notification_enabled"]
                    or not notice_settings(profile)[NOTICE_SETTING_FIELDS[notice["category"]]]
                ):
                    continue
                for subscription in connection.execute(
                    """
                    SELECT id, endpoint, p256dh, auth FROM player_push_subscription
                    WHERE account_id = ? ORDER BY id
                    """,
                    (profile["account_id"],),
                ).fetchall():
                    deliveries.append((subscription, notice))
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        return deliveries

    def message(self, notice: dict[str, Any]) -> bytes:
        return webpush.fit_payload(
            {
                "title": notice["title"],
                "body": notice["text"],
                "topic": notice["topic"],
                "category": notice["category"],
                "url": self.site_url,
                "sent_at": int(time.time() * 1000),
                # As the app reads them: the same notice, the registration it is about, and
                # whether it is shown without a sound.
                "notice_id": f"{notice['event_id']}:{notice['position']}",
                "registration_id": notice["registration_id"],
                "quiet": notice["quiet"],
            }
        )

    def deliver(self, subscription: sqlite3.Row, notice: dict[str, Any]) -> "webpush.PushResult":
        try:
            body = webpush.encrypt(
                self.message(notice),
                webpush.b64url_decode(subscription["p256dh"]),
                webpush.b64url_decode(subscription["auth"]),
            )
            urgent = notice["category"] in PUSH_URGENT_CATEGORIES
            headers = webpush.message_headers(
                self.vapid_key,
                subscription["endpoint"],
                self.subject,
                ttl=PUSH_URGENT_TTL_SECONDS if urgent else PUSH_TTL_SECONDS,
                urgency="high" if urgent else "normal",
                # A later message of the same registration and topic replaces one not yet
                # delivered.
                topic=webpush.topic_header(notice["registration_id"], notice["topic"]),
            )
            result = self.sender(subscription["endpoint"], body, headers, PUSH_TIMEOUT_SECONDS)
        except Exception as error:
            return webpush.PushResult(None, type(error).__name__)
        return result if isinstance(result, webpush.PushResult) else webpush.PushResult(None)

    def send(self, deliveries) -> "list[tuple[sqlite3.Row, webpush.PushResult]]":
        outcomes = []
        gone = set()
        for subscription, notice in deliveries:
            if subscription["id"] in gone:
                continue
            result = self.deliver(subscription, notice)
            outcomes.append((subscription, result))
            if result.gone:
                gone.add(subscription["id"])
        return outcomes

    def record(self, connection: sqlite3.Connection, outcomes) -> None:
        now = int(time.time())
        connection.execute("BEGIN IMMEDIATE")
        try:
            for subscription, result in outcomes:
                # The host only: the rest of an endpoint is the browser's secret.
                host = urlsplit(subscription["endpoint"]).hostname
                if result.delivered:
                    connection.execute(
                        """
                        UPDATE player_push_subscription
                        SET failure_count = 0, last_success_at = ? WHERE id = ?
                        """,
                        (now, subscription["id"]),
                    )
                elif result.gone:
                    connection.execute(
                        "DELETE FROM player_push_subscription WHERE id = ?",
                        (subscription["id"],),
                    )
                    PUSH_LOGGER.info(
                        "Push subscription %s at %s has ended (%s); deleted",
                        subscription["id"], host, result.status,
                    )
                else:
                    connection.execute(
                        """
                        UPDATE player_push_subscription
                        SET failure_count = failure_count + 1 WHERE id = ?
                        """,
                        (subscription["id"],),
                    )
                    dropped = connection.execute(
                        "DELETE FROM player_push_subscription WHERE id = ? AND failure_count >= ?",
                        (subscription["id"], MAX_PUSH_FAILURES),
                    ).rowcount
                    PUSH_LOGGER.warning(
                        "Web push to subscription %s at %s failed (%s)%s",
                        subscription["id"],
                        host,
                        result.status if result.status is not None else result.detail,
                        "; deleted after repeated failures" if dropped else "",
                    )
            connection.commit()
        except BaseException:
            connection.rollback()
            raise


def publish_snapshot():
    authorization_error = authorize_terminal()
    if authorization_error is not None:
        return authorization_error

    schema_header = request.headers.get("X-Queue-Schema-Version", "").strip()
    invalid_schema_header = False
    try:
        requested_schema_version = int(schema_header) if schema_header else None
    except ValueError:
        # Do not silently treat a malformed declaration as a legacy client.
        # That would let a broken/new client skip the schema-8 venue checks.
        requested_schema_version = None
        invalid_schema_header = bool(schema_header)
    if invalid_schema_header:
        return jsonify(
            {
                "ok": False,
                "code": "SCHEMA_VERSION_INVALID",
                "error": "请求头中的队列协议版本无效。",
            }
        ), 400
    if (
        requested_schema_version is not None
        and requested_schema_version not in SUPPORTED_SCHEMA_VERSIONS
    ):
        return jsonify(
            {
                "ok": False,
                "code": "SCHEMA_VERSION_UNSUPPORTED",
                "error": "请求头中的队列协议版本暂不支持。",
            }
        ), 400
    device_id = request.headers.get("X-Device-ID", "").strip()
    if not device_id or len(device_id) > 128:
        return jsonify({"ok": False, "error": "终端编号无效。"}), 400
    try:
        instance_id, instance_generation = read_terminal_instance_identity(device_id)
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    requested_sync_mode = request.headers.get("X-Queue-Sync-Mode", "").strip().lower()
    if requested_sync_mode and requested_sync_mode not in SYNC_MODES:
        return jsonify({"ok": False, "error": "同步方式无效。"}), 400

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400

    try:
        payload_schema_version = read_integer(payload, "schema_version", minimum=1)
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    # Legacy clients did not consistently send a header while migrating
    # between schema revisions. Keep that compatibility path intact, but do
    # not allow either side to disguise a schema-8 request as legacy.
    modern_schema_declared = (
        payload_schema_version >= 8 or requested_schema_version is not None and requested_schema_version >= 8
    )
    if payload_schema_version >= 8 and requested_schema_version is None:
        return jsonify(
            {
                "ok": False,
                "code": "SCHEMA_VERSION_REQUIRED",
                "error": "新版终端同步必须明确声明队列协议版本。",
            }
        ), 400
    if modern_schema_declared and requested_schema_version != payload_schema_version:
        return jsonify(
            {
                "ok": False,
                "code": "SCHEMA_VERSION_MISMATCH",
                "error": "请求头与请求内容中的队列协议版本不一致。",
            }
        ), 400
    if payload_schema_version >= 8 and requested_schema_version >= 8:
        # The header check above runs before parsing the body so that an
        # unverified terminal cannot reach normalization or mutate state.
        venue_error = authorize_terminal_venue()
        if venue_error is not None:
            return venue_error
        # Check the raw venue envelope before normalizing the rest of the
        # snapshot. A stale schema-8 client must receive the identity boundary
        # error even when it also omitted newer fields; otherwise a generic
        # payload error would hide the reason synchronization is paused.
        submitted_venue = payload.get("venue")
        submitted_venue_id = (
            submitted_venue.get("id")
            if isinstance(submitted_venue, dict)
            else None
        )
        submitted_venue_id = parse_uuid_text(submitted_venue_id)
        if submitted_venue_id is None:
            return jsonify(
                {
                    "ok": False,
                    "code": "VENUE_ID_REQUIRED",
                    "error": "新版终端同步必须包含已核对的机厅 ID，本次同步没有执行。",
                }
            ), 409
        header_venue_id = request.headers.get("X-Queue-Venue-ID", "").strip()
        if submitted_venue_id != header_venue_id:
            return jsonify(
                {
                    "ok": False,
                    "code": "VENUE_MISMATCH",
                    "error": "提交的机厅与当前服务器不一致，本次同步没有执行。",
                }
            ), 409

    try:
        normalized = normalize_snapshot(payload, device_id)
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400

    events = normalized.pop("recent_events", [])
    private_contacts = normalized.pop("private_player_contacts", [])
    private_profiles = normalized.pop("private_player_profiles", None)
    queue_id = normalized["queue_id"]
    revision = normalized["revision"]
    website_remote_enabled = normalized["website_remote_enabled"]
    onebot_sync_enabled = normalized["onebot_sync_enabled"]
    current_registration_ids = {
        registration["registration_id"]
        for machine in normalized["machines"].values()
        for registration in all_machine_registrations(machine)
    }
    current_contact_ids = {
        contact["registration_id"] for contact in private_contacts
    }
    now = int(time.time())

    if requested_sync_mode == "test":
        if request_test_session() is None:
            # Terminals up to 1.1.2 only say that they test.
            started = start_test_session(device_id, named=False)
            if started is None:
                return jsonify(
                    {
                        "ok": False,
                        "code": "TEST_SESSION_BUSY",
                        "error": "另一台终端正在测试同步，结束后才能开始。",
                    }
                ), 409
            request.environ[REQUEST_TEST_SESSION] = started
    elif not request.headers.get(TEST_SESSION_HEADER, "").strip():
        testing = active_test_session()
        if testing is not None and testing["device_id"] == device_id:
            # The terminal no longer tests. One up to 1.1.2 says in every upload that it does, so
            # one without is also from a newer app that took its place in the middle of a test.
            end_test_session(testing["session_id"])
            request.environ[REQUEST_TEST_SESSION] = None
    if request_test_session() is not None:
        # In the copy its queue is the only one.
        requested_sync_mode = ""

    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_expired_event_recipients(connection, now)
        venue = read_active_venue(connection)
        submitted_venue = normalized.get("venue")
        submitted_venue_id = (
            submitted_venue.get("id")
            if isinstance(submitted_venue, dict)
            else None
        )
        if payload_schema_version >= 8 and not submitted_venue_id:
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "VENUE_ID_REQUIRED",
                    "error": "新版终端同步必须包含已核对的机厅 ID，本次同步没有执行。",
                }
            ), 409
        if submitted_venue_id is not None and submitted_venue_id != venue["venue_id"]:
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "VENUE_MISMATCH",
                    "error": (
                        "终端绑定的机厅与当前服务器不一致。为防止覆盖其他机厅的队列，"
                        "本次同步没有执行，请在设置中核对服务器与机厅。"
                    ),
                }
            ), 409
        normalized["venue"] = serialize_venue(venue)
        try:
            upsert_registered_terminal(
                connection,
                terminal_id=device_id,
                venue_id=venue["venue_id"],
                display_name=normalized.get("terminal", {}).get("name"),
                seen_at=now,
            )
        except ValidationError as error:
            connection.rollback()
            return jsonify(validation_error_payload(error)), 409
        current = connection.execute(
            """
            SELECT queue_id, revision, payload, device_id, instance_id,
                   instance_generation, venue_id, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        current_payload = json.loads(current["payload"]) if current is not None else None
        primary_device_id = current_app.config["PRIMARY_DEVICE_ID"]
        incoming_is_primary = bool(primary_device_id) and device_id == primary_device_id
        current_is_online = bool(
            current
            and now - current["received_at"]
            <= current_app.config["ONLINE_TIMEOUT_SECONDS"]
        )
        current_instance_changed = bool(
            current
            and current["device_id"] == device_id
            and current["instance_id"] != instance_id
        )

        # There is no existing queue to displace when there is none yet, so the first
        # authenticated terminal establishes the official snapshot without a takeover choice.
        if current is None:
            pass
        elif current["device_id"] == device_id:
            if instance_generation < current["instance_generation"]:
                connection.rollback()
                return jsonify(
                    {
                        "ok": False,
                        "code": "STALE_TERMINAL_INSTANCE",
                        "error": TERMINAL_INSTANCE_CONFLICT_DETAIL,
                    }
                ), 409
            if (
                current_instance_changed
                and instance_generation == current["instance_generation"]
                and current_is_online
            ):
                connection.rollback()
                return jsonify(
                    {
                        "ok": False,
                        "code": "TERMINAL_INSTANCE_CONFLICT",
                        "error": TERMINAL_INSTANCE_CONFLICT_DETAIL,
                    }
                ), 409
        elif incoming_is_primary:
            # The configured primary terminal always restores the official view.
            pass
        else:
            if current_is_online:
                connection.rollback()
                return jsonify(
                    {
                        "ok": False,
                        "code": "TERMINAL_STILL_ONLINE",
                        "error": "另一终端仍在线，暂不能接管同步。",
                    }
                ), 409
            if not requested_sync_mode:
                connection.rollback()
                return sync_mode_required_response(
                    current_payload, normalized, current_is_online
                )

        # A test sync works on a copy of the database (test_session); what is stored here is the
        # venue's own data. Servers up to 1.1.2 kept test data beside it, marked here.
        normalized["test_data"] = False
        queue_storage_id = queue_storage_id_for_snapshot(
            queue_id, normalized, device_id
        )
        profile_scope_id = profile_scope_id_for_snapshot(normalized, device_id)
        current_queue_storage_id = (
            queue_storage_id_for_snapshot(
                current["queue_id"], current_payload, current["device_id"]
            )
            if current is not None
            else None
        )
        deleted_profile_ids = {
            row["profile_id"]
            for row in connection.execute(
                """
                SELECT profile_id FROM deleted_player_profile
                WHERE profile_scope_id = ?
                """,
                (profile_scope_id,),
            ).fetchall()
        }
        # A public QQ was attached to registrations while the snapshot was normalized. A
        # terminal that still holds a profile this server has deleted must not bring that
        # profile's QQ back onto the public page.
        registration_ids_of_deleted_profiles = {
            contact["registration_id"]
            for contact in private_contacts
            if contact["profile_id"] in deleted_profile_ids
        }
        if registration_ids_of_deleted_profiles:
            for machine in normalized["machines"].values():
                for registration in all_machine_registrations(machine):
                    if registration["registration_id"] in registration_ids_of_deleted_profiles:
                        registration["qq_number"] = None
        serialized = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))
        previous_queue_contacts = {}
        if (
            current is not None
            and current["queue_id"] != queue_id
        ):
            # The contacts of a queue also keep players who left it earlier, for events
            # that are replayed. A new queue clears the registrations that were still in the
            # last snapshot of the old one, and only their players are told so.
            cleared_registration_ids = set(snapshot_registration_ids(current_payload))
            previous_queue_contacts = {
                row["registration_id"]: row
                for row in connection.execute(
                    """
                    SELECT registration_id, player_id, qq_number
                    FROM queue_private_contact
                    WHERE queue_id = ?
                    """,
                    (current_queue_storage_id,),
                ).fetchall()
                if row["registration_id"] in cleared_registration_ids
            }
        retired = connection.execute(
            "SELECT 1 FROM retired_queue WHERE queue_id = ?", (queue_storage_id,)
        ).fetchone()

        if retired is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "当前排队批次已经结束，本次同步没有执行。"}), 409

        if current is not None and current_queue_storage_id == queue_storage_id:
            if revision < current["revision"]:
                connection.rollback()
                return jsonify({"ok": False, "error": "服务端已有更新的队列数据，本次同步没有执行。"}), 409
        elif (
            current is not None
            and current["device_id"] == device_id
        ):
            connection.execute(
                "INSERT OR IGNORE INTO retired_queue (queue_id, retired_at) VALUES (?, ?)",
                (current_queue_storage_id, now),
            )

        connection.execute(
            """
            INSERT INTO queue_snapshot
                (id, queue_id, revision, payload, device_id, instance_id,
                 instance_generation, venue_id, received_at)
            VALUES
                (1, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                queue_id = excluded.queue_id,
                revision = excluded.revision,
                payload = excluded.payload,
                device_id = excluded.device_id,
                instance_id = excluded.instance_id,
                instance_generation = excluded.instance_generation,
                venue_id = excluded.venue_id,
                received_at = excluded.received_at
            """,
            (
                queue_id,
                revision,
                serialized,
                device_id,
                instance_id,
                instance_generation,
                venue["venue_id"],
                now,
            ),
        )
        if current_instance_changed:
            if takeover_changes_queue_context(current_payload, normalized):
                connection.execute(
                    """
                    UPDATE terminal_command
                    SET status = 'REJECTED', completed_at = ?, result_detail = ?,
                        result_source = ?
                    WHERE status = 'PENDING' AND device_id = ?
                      AND command_type IN (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        now,
                        TAKEOVER_QUEUE_CONTEXT_CHANGED_DETAIL,
                        RESULT_SOURCE_SERVER_MIGRATION,
                        device_id,
                        QUEUE_OPERATION_COMMAND,
                        MANAGEMENT_QUEUE_ACTION_COMMAND,
                        MOBILE_REGISTRATION_COMMAND,
                        TERMINAL_POLICY_COMMAND,
                        REGISTRATION_AVAILABILITY_COMMAND,
                        TERMINAL_SETTINGS_COMMAND,
                        MACHINE_STATUS_COMMAND,
                        PROFILE_DELETE_COMMAND,
                    ),
                )
            connection.execute(
                """
                UPDATE terminal_command
                SET claimed_at = NULL, claimed_terminal = NULL, claimed_instance = NULL
                WHERE status = 'PENDING' AND device_id = ?
                  AND claimed_instance IS NOT NULL AND claimed_instance != ?
                """,
                (device_id, instance_id),
            )
        if (
            current is not None
            and current_queue_storage_id != queue_storage_id
        ):
            connection.execute(
                "DELETE FROM queue_private_contact WHERE queue_id = ?",
                (current_queue_storage_id,),
            )
        stored_contacts = {
            row["registration_id"]: row
            for row in connection.execute(
                """
                SELECT registration_id, player_id, qq_number
                FROM queue_private_contact
                WHERE queue_id = ?
                """,
                (queue_storage_id,),
            ).fetchall()
            # Deleting a profile removes its contacts; one that is still here for any reason
            # is not carried forward either.
            if row["player_id"] not in deleted_profile_ids
        }
        incoming_contacts = {
            contact["registration_id"]: {
                "registration_id": contact["registration_id"],
                "player_id": contact["profile_id"],
                "qq_number": contact["qq_number"],
            }
            for contact in private_contacts
            if contact["profile_id"] not in deleted_profile_ids
        }
        all_contacts = dict(stored_contacts)
        all_contacts.update(incoming_contacts)
        event_contacts = {
            registration_id: contact
            for registration_id, contact in all_contacts.items()
            if registration_id not in current_registration_ids
            or registration_id in current_contact_ids
        }

        # A snapshot may contain an old registration for a recent event and a new
        # current registration belonging to the same profile. Keep both in
        # event_contacts, but persist at most one contact per profile. Current
        # registrations take priority; otherwise retain the historical contact
        # so a later event can still be routed to its original recipient.
        contacts_to_store = {
            contact["player_id"]: contact
            for registration_id, contact in stored_contacts.items()
            if registration_id not in current_registration_ids
            or registration_id in current_contact_ids
        }
        # incoming_contacts no longer holds the contacts of profiles this server has deleted,
        # so both loops go over it instead of over everything the terminal uploaded.
        for registration_id, normalized_contact in incoming_contacts.items():
            if registration_id not in current_registration_ids:
                contacts_to_store[normalized_contact["player_id"]] = normalized_contact
        for registration_id, normalized_contact in incoming_contacts.items():
            if registration_id in current_registration_ids:
                contacts_to_store[normalized_contact["player_id"]] = normalized_contact
        connection.execute(
            "DELETE FROM queue_private_contact WHERE queue_id = ?",
            (queue_storage_id,),
        )
        connection.executemany(
            """
            INSERT INTO queue_private_contact
                (queue_id, registration_id, player_id, qq_number, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(queue_id, registration_id) DO UPDATE SET
                player_id = excluded.player_id,
                qq_number = excluded.qq_number,
                updated_at = excluded.updated_at
            """,
            [
                (
                    queue_storage_id,
                    contact["registration_id"],
                    contact["player_id"],
                    contact["qq_number"],
                    now,
                )
                for contact in contacts_to_store.values()
            ],
        )
        if private_profiles is not None:
            replace_current_player_profile_ids(
                connection,
                profile_scope_id=profile_scope_id,
                profile_ids={profile["profile_id"] for profile in private_profiles},
            )
            upsert_player_profiles(
                connection,
                profile_scope_id=profile_scope_id,
                terminal_device_id=device_id,
                profiles=private_profiles,
                received_at=now,
            )
        if not website_remote_enabled:
            connection.execute(
                """
                UPDATE terminal_command
                SET status = 'REJECTED', completed_at = ?,
                    result_detail = ?, result_source = ?
                WHERE status = 'PENDING' AND claimed_at IS NULL AND device_id = ? AND (
                    command_type IN (?, ?, ?, ?, ?, ?, ?)
                    OR json_extract(payload, '$.operation_source') = 'WEBSITE_REMOTE'
                )
                """,
                (
                    now,
                    SYNC_DISABLED_DETAIL,
                    RESULT_SOURCE_SYNC_DISABLED,
                    device_id,
                    MOBILE_REGISTRATION_COMMAND,
                    MANAGEMENT_QUEUE_ACTION_COMMAND,
                    TERMINAL_POLICY_COMMAND,
                    REGISTRATION_AVAILABILITY_COMMAND,
                    TERMINAL_SETTINGS_COMMAND,
                    MACHINE_STATUS_COMMAND,
                    PROFILE_DELETE_COMMAND,
                ),
            )
            connection.execute(
                """
                UPDATE mobile_registration_session
                SET status = 'INVALIDATED'
                WHERE status = 'OPEN' AND device_id = ?
                """,
                (device_id,),
            )
        if not onebot_sync_enabled:
            # The Bot is not to send what happened before its link was switched off, nor what
            # happens meanwhile. The player app reads its notifications from the same rows and
            # has nothing to do with the Bot, so they stay.
            connection.execute(
                "UPDATE queue_event_recipient SET for_bot = 0 WHERE queue_id = ?",
                (queue_storage_id,),
            )
            connection.execute(
                """
                UPDATE terminal_command
                SET status = 'REJECTED', completed_at = ?,
                    result_detail = ?, result_source = ?
                WHERE status = 'PENDING' AND claimed_at IS NULL AND device_id = ? AND (
                    command_type = ?
                    OR json_extract(payload, '$.operation_source') = 'QQ_BOT'
                )
                """,
                (
                    now,
                    BOT_DISABLED_DETAIL,
                    RESULT_SOURCE_BOT_DISABLED,
                    device_id,
                    PROFILE_UPDATE_COMMAND,
                ),
            )
        notification_settings = {
            row["profile_id"]: row
            for row in connection.execute(
                """
                SELECT profile_id, notification_enabled, notify_queue_changes,
                       notify_playing_position, notify_online_check_in,
                       notify_absence, notify_machine_status,
                       notify_turn, notify_check_in, notify_registration, notify_venue, setup_version
                FROM player_profile WHERE device_id = ?
                """,
                (profile_scope_id,),
            ).fetchall()
        }
        arrived_registration_ids = {
            notice["registration_id"]
            for event in events
            for notice in event["player_notices"]
            if notice["kind"] == "ARRIVED"
        }
        stored_notices: list[dict[str, Any]] = []
        for event in sorted(events, key=lambda value: value["occurred_at"]):
            event_registration_ids = (
                list(previous_queue_contacts)
                if event["type"] == "QUEUE_RESET" and previous_queue_contacts
                else event["registration_ids"]
            )
            inserted_event = connection.execute(
                """
                INSERT OR IGNORE INTO queue_event
                    (queue_id, event_id, occurred_at, machine_id,
                     machine_stable_id, machine_name, event_type,
                     title, detail, operation_source, notification_categories,
                     registration_ids)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    queue_storage_id,
                    event["event_id"],
                    event["occurred_at"],
                    event["machine_id"],
                    event["machine_stable_id"],
                    event["machine_name"],
                    event["type"],
                    event["title"],
                    event["detail"],
                    event["operation_source"],
                    json.dumps(event["notification_categories"], separators=(",", ":")),
                    json.dumps(event_registration_ids, separators=(",", ":")),
                ),
            )
            is_new_event = inserted_event.rowcount == 1
            if not is_new_event and (
                event["machine_stable_id"] is not None
                or event["machine_name"] is not None
            ):
                connection.execute(
                    """
                    UPDATE queue_event
                    SET machine_stable_id = COALESCE(machine_stable_id, ?),
                        machine_name = COALESCE(machine_name, ?)
                    WHERE queue_id = ? AND event_id = ?
                    """,
                    (
                        event["machine_stable_id"],
                        event["machine_name"],
                        queue_storage_id,
                        event["event_id"],
                    ),
                )
            if is_new_event:
                if event["type"] == "QUEUE_RESET" and previous_queue_contacts:
                    recipient_contacts = previous_queue_contacts.values()
                else:
                    recipient_contacts = (
                        event_contacts[registration_id]
                        for registration_id in event_registration_ids
                        if registration_id in event_contacts
                    )
                recipients = [
                    (
                        contact,
                        # The Bot goes by the older switches until it is rebuilt.
                        onebot_sync_enabled
                        and profile_allows_event_notification(
                            notification_settings.get(contact["player_id"]),
                            event["type"],
                            event["notification_categories"],
                        ),
                        profile_allows_event_in_app(
                            notification_settings.get(contact["player_id"]),
                            event["type"],
                            event["notification_categories"],
                        ),
                    )
                    for contact in recipient_contacts
                ]
                connection.executemany(
                    """
                    INSERT INTO queue_event_recipient
                        (queue_id, event_id, registration_id, profile_id, qq_number,
                         stored_at, for_bot, for_app)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            queue_storage_id,
                            event["event_id"],
                            contact["registration_id"],
                            contact["player_id"],
                            contact["qq_number"],
                            now,
                            int(for_bot),
                            int(for_app),
                        )
                        for contact, for_bot, for_app in recipients
                        if for_bot or for_app
                    ],
                )
                stored_notices += store_event_notices(
                    connection,
                    queue_storage_id=queue_storage_id,
                    event=event,
                    event_contacts=event_contacts,
                    previous_queue_contacts=previous_queue_contacts,
                    notification_settings=notification_settings,
                    arrived_registration_ids=arrived_registration_ids,
                    now=now,
                )
        connection.execute(
            """
            DELETE FROM queue_event
            WHERE queue_id = ? AND id NOT IN (
                SELECT id FROM queue_event
                WHERE queue_id = ?
                ORDER BY id DESC
                LIMIT ?
            )
            """,
            (queue_storage_id, queue_storage_id, MAX_STORED_EVENTS_PER_QUEUE),
        )
        connection.execute(
            """
            DELETE FROM queue_event_recipient
            WHERE queue_id = ? AND event_id NOT IN (
                SELECT event_id FROM queue_event WHERE queue_id = ?
            )
            """,
            (queue_storage_id, queue_storage_id),
        )
        connection.execute(
            """
            DELETE FROM queue_event_notice
            WHERE queue_id = ? AND event_id NOT IN (
                SELECT event_id FROM queue_event WHERE queue_id = ?
            )
            """,
            (queue_storage_id, queue_storage_id),
        )
        if current is not None and current["device_id"] != device_id:
            if takeover_changes_queue_context(current_payload, normalized):
                connection.execute(
                    """
                    UPDATE terminal_command
                    SET status = 'REJECTED', completed_at = ?, result_detail = ?,
                        result_source = ?
                    WHERE status = 'PENDING'
                      AND command_type IN (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        now,
                        TAKEOVER_QUEUE_CONTEXT_CHANGED_DETAIL,
                        RESULT_SOURCE_SERVER_MIGRATION,
                        QUEUE_OPERATION_COMMAND,
                        MANAGEMENT_QUEUE_ACTION_COMMAND,
                        MOBILE_REGISTRATION_COMMAND,
                        TERMINAL_POLICY_COMMAND,
                        REGISTRATION_AVAILABILITY_COMMAND,
                        TERMINAL_SETTINGS_COMMAND,
                        MACHINE_STATUS_COMMAND,
                        PROFILE_DELETE_COMMAND,
                    ),
                )
            connection.execute(
                """
                UPDATE terminal_command
                SET device_id = ?, claimed_at = NULL, claimed_terminal = NULL,
                    claimed_instance = NULL
                WHERE status = 'PENDING'
                """,
                (device_id,),
            )
        connection.commit()

    if request_test_session() is not None:
        extend_test_session(request_test_session()["session_id"], visible=True)
    if stored_notices:
        # After the commit and outside the request: a push service never slows or fails an upload.
        queue_notice_pushes(
            stored_notices,
            profile_scope_id=profile_scope_id,
            captured_at=normalized["captured_at"],
        )
    return "", 204


def applied_bot_profile_update_matches(
    connection: sqlite3.Connection,
    *,
    terminal_device_id: str,
    current: sqlite3.Row,
    incoming: dict[str, Any],
) -> bool:
    if incoming["profile_revision"] != current["profile_revision"] + 1:
        return False
    rows = connection.execute(
        """
        SELECT payload FROM terminal_command
        WHERE device_id = ? AND command_type = ? AND status = 'APPLIED'
          AND json_extract(payload, '$.profile_id') = ?
          AND json_extract(payload, '$.expected_profile_revision') = ?
        ORDER BY completed_at DESC
        LIMIT 5
        """,
        (
            terminal_device_id,
            PROFILE_UPDATE_COMMAND,
            incoming["profile_id"],
            current["profile_revision"],
        ),
    ).fetchall()
    for row in rows:
        payload = json.loads(row["payload"])
        # A terminal that knows the four kinds keeps only those; the older switches it sends
        # along are worked out of them.
        fields = (
            [
                *(field for field in BOT_PROFILE_UPDATE_FIELDS if field not in OLDER_NOTICE_FIELDS),
                *NOTICE_SETTING_FIELDS.values(),
            ]
            if incoming.get("notify_turn") is not None and "notify_turn" in payload
            else BOT_PROFILE_UPDATE_FIELDS
        )
        if all(incoming.get(field) == payload.get(field) for field in fields):
            return True
    return False


def upsert_player_profiles(
    connection: sqlite3.Connection,
    *,
    profile_scope_id: str,
    terminal_device_id: str,
    profiles: list[dict[str, Any]],
    received_at: int,
) -> None:
    for profile in profiles:
        deleted = connection.execute(
            """
            SELECT 1 FROM deleted_player_profile
            WHERE profile_scope_id = ? AND profile_id = ?
            """,
            (profile_scope_id, profile["profile_id"]),
        ).fetchone()
        if deleted is not None:
            # A stale terminal snapshot must not resurrect a profile after a
            # management deletion has been applied.
            connection.execute(
                """
                DELETE FROM pending_player_profile_sync
                WHERE profile_scope_id = ? AND profile_id = ?
                """,
                (profile_scope_id, profile["profile_id"]),
            )
            continue
        # A web-created profile may not be present in the terminal's next
        # snapshot yet. Once the terminal sends this profile back, it has
        # observed the row and the temporary current-index protection can be
        # removed.
        connection.execute(
            """
            DELETE FROM pending_player_profile_sync
            WHERE profile_scope_id = ? AND profile_id = ?
            """,
            (profile_scope_id, profile["profile_id"]),
        )
        current = connection.execute(
            """
            SELECT profile_revision, profile_updated_at, public_player_id,
                   avatar_reference,
                   nickname, gender, default_preference, qq_number,
                   usage_count, last_used_at, recent_usage_at, qq_visibility,
                   notification_enabled, notify_queue_changes,
                   notify_playing_position, notify_online_check_in,
                   notify_absence, notify_machine_status,
                   notify_turn, notify_check_in, notify_registration, notify_venue, setup_version,
                   web_account_bound, terminal_editing_allowed,
                   visited_venues_public, web_profile_revision
            FROM player_profile
            WHERE device_id = ? AND profile_id = ?
            """,
            (profile_scope_id, profile["profile_id"]),
        ).fetchone()
        requested_public_player_id = profile.get("public_player_id")
        current_public_player_id = (
            current["public_player_id"] if current is not None else None
        )
        public_player_id = current_public_player_id
        if public_player_id is None and requested_public_player_id is not None:
            requested_owner = public_player_id_owner(
                connection,
                profile_scope_id=profile_scope_id,
                public_player_id=requested_public_player_id,
            )
            # An identifier preserved in the alias table must remain historical,
            # even when it points at this same canonical profile. Otherwise a
            # stale terminal could silently promote an old identifier back to
            # the profile's current public identifier.
            if requested_owner is None:
                public_player_id = requested_public_player_id
        if public_player_id is None:
            public_player_id = allocate_player_public_id(
                connection,
                profile_scope_id=profile_scope_id,
                profile_id=profile["profile_id"],
            )
        if current is not None:
            profile = {
                **profile,
                "recent_usage_at": merge_recent_usage_history(
                    profile["recent_usage_at"],
                    current["recent_usage_at"],
                    profile["last_used_at"],
                    current["last_used_at"],
                ),
            }
            if profile["notify_turn"] is None:
                # An older terminal. What the four kinds were chosen as stays until the older
                # switches are changed there; then they follow them.
                stored = {field: current[field] for field in NOTICE_SETTING_FIELDS.values()}
                if stored["notify_turn"] is not None and any(
                    profile[field] != bool(current[field]) for field in OLDER_NOTICE_FIELDS
                ):
                    stored = notice_settings_from_older(
                        {field: profile[field] for field in OLDER_NOTICE_FIELDS}
                    )
                profile = {**profile, **stored}
            protected_values_changed = False
            if current["web_account_bound"]:
                incoming_web_revision = profile.get("web_profile_revision", 0)
                authorized_bot_update = applied_bot_profile_update_matches(
                    connection,
                    terminal_device_id=terminal_device_id,
                    current=current,
                    incoming=profile,
                )
                protect_profile_fields = (
                    incoming_web_revision < current["web_profile_revision"]
                    or (
                        not bool(current["terminal_editing_allowed"])
                        and not authorized_bot_update
                    )
                )
                protected_values_changed = any(
                    profile.get(field) != current[field]
                    for field in (
                        "avatar_reference",
                        "qq_number",
                        "terminal_editing_allowed",
                        "visited_venues_public",
                        "web_profile_revision",
                    )
                )
                profile = {
                    **profile,
                    "qq_number": current["qq_number"],
                    "avatar_reference": current["avatar_reference"],
                    "web_account_bound": True,
                    "terminal_editing_allowed": bool(
                        current["terminal_editing_allowed"]
                    ),
                    "visited_venues_public": bool(current["visited_venues_public"]),
                    "web_profile_revision": current["web_profile_revision"],
                    "usage_count": max(profile["usage_count"], current["usage_count"]),
                    "last_used_at": max(
                        filter(
                            lambda value: value is not None,
                            (profile["last_used_at"], current["last_used_at"]),
                        ),
                        default=None,
                    ),
                }
                if protect_profile_fields:
                    protected_fields = (
                        "nickname",
                        "gender",
                        "default_preference",
                        "qq_visibility",
                        "notification_enabled",
                        "notify_queue_changes",
                        "notify_playing_position",
                        "notify_online_check_in",
                        "notify_absence",
                        "notify_machine_status",
                        "setup_version",
                    )
                    profile = {
                        **profile,
                        **{field: current[field] for field in NOTICE_SETTING_FIELDS.values()},
                    }
                    protected_values_changed = protected_values_changed or any(
                        profile.get(field) != current[field]
                        for field in protected_fields
                    )
                    profile = {
                        **profile,
                        **{field: current[field] for field in protected_fields},
                    }
            else:
                profile = {
                    **profile,
                    "avatar_reference": None,
                    "web_account_bound": False,
                    "terminal_editing_allowed": True,
                    "visited_venues_public": True,
                    "web_profile_revision": 0,
                }
                invalidate_player_account_for_profile(
                    connection,
                    profile_scope_id=profile_scope_id,
                    profile_id=profile["profile_id"],
                    now=max(received_at, int(time.time())),
                    only_with_account=True,
                )
            connection.execute(
                """
                UPDATE player_profile SET received_at = ?
                WHERE device_id = ? AND profile_id = ?
                """,
                (received_at, profile_scope_id, profile["profile_id"]),
            )
            if profile["paired_machine_queueing_introduced"]:
                # Not tied to the profile's revision: that the player has been shown the
                # explanation can only ever be added, whichever copy is otherwise newer.
                mark_paired_machine_queueing_introduced(
                    connection, profile_scope_id, profile["profile_id"]
                )
            if profile["passing_introduced"]:
                # The same for the explanation of letting others pass.
                mark_passing_introduced(
                    connection, profile_scope_id, profile["profile_id"]
                )
            if (
                current_public_player_id is None
                and public_player_id is not None
                and not profile["legacy_revision"]
                and profile["profile_revision"] == current["profile_revision"]
            ):
                connection.execute(
                    """
                    UPDATE player_profile
                    SET public_player_id = ?
                    WHERE device_id = ? AND profile_id = ?
                    """,
                    (public_player_id, profile_scope_id, profile["profile_id"]),
                )
            if profile["legacy_revision"]:
                if profile["updated_at"] <= current["profile_updated_at"]:
                    continue
                profile = {
                    **profile,
                    "profile_revision": current["profile_revision"] + 1,
                }
            elif profile["profile_revision"] <= current["profile_revision"]:
                operational_values_changed = (
                    profile["usage_count"] > current["usage_count"]
                    or (
                        profile["last_used_at"] is not None
                        and (
                            current["last_used_at"] is None
                            or profile["last_used_at"] > current["last_used_at"]
                        )
                    )
                    # A stored history from before it was kept by day says the same as the days of
                    # it; only a day that is new is news, or every profile would be saved once
                    # more, as a new revision, with the first snapshot after the update.
                    or profile["recent_usage_at"]
                    != first_usage_of_each_day(
                        decode_recent_usage_history(current["recent_usage_at"])
                    )
                )
                if not operational_values_changed:
                    continue
                profile = {
                    **profile,
                    "profile_revision": current["profile_revision"] + 1,
                }
            elif protected_values_changed:
                profile = {
                    **profile,
                    "profile_revision": max(
                        profile["profile_revision"], current["profile_revision"]
                    ) + 1,
                }
        else:
            detached_from_another_server = bool(
                profile["web_account_bound"]
                or not profile["terminal_editing_allowed"]
                or not profile["visited_venues_public"]
                or profile["web_profile_revision"] > 0
            )
            profile = {
                **profile,
                "avatar_reference": None,
                "web_account_bound": False,
                "terminal_editing_allowed": True,
                "visited_venues_public": True,
                "web_profile_revision": 0,
            }
            if detached_from_another_server:
                # A web account belongs to the server that created it. Advance
                # the profile revision so the terminal accepts this server's
                # unbound state instead of retaining a same-revision flag from
                # its previous endpoint.
                profile = {
                    **profile,
                    "profile_revision": profile["profile_revision"] + 1,
                    "updated_at": max(profile["updated_at"], received_at * 1000),
                }
            invalidate_player_account_for_profile(
                connection,
                profile_scope_id=profile_scope_id,
                profile_id=profile["profile_id"],
                now=max(received_at, int(time.time())),
                only_with_account=True,
            )

        qq_number = profile["qq_number"]
        if qq_number is not None:
            conflicting = connection.execute(
                """
                SELECT profile_id, profile_revision FROM player_profile
                WHERE device_id = ? AND profile_id != ? AND qq_number = ?
                """,
                (profile_scope_id, profile["profile_id"], qq_number),
            ).fetchone()
            conflicting_is_historical_alias = bool(
                conflicting is not None
                and stored_profile_is_historical_alias(
                    connection,
                    profile_scope_id=profile_scope_id,
                    source_profile_id=conflicting["profile_id"],
                    canonical_profile_id=profile["profile_id"],
                )
            )
            if (
                conflicting is not None
                and conflicting["profile_revision"] >= profile["profile_revision"]
                and not conflicting_is_historical_alias
            ):
                continue
            if conflicting_is_historical_alias:
                conflicting_public_id = connection.execute(
                    """
                    SELECT public_player_id FROM player_profile
                    WHERE device_id = ? AND profile_id = ?
                    """,
                    (profile_scope_id, conflicting["profile_id"]),
                ).fetchone()["public_player_id"]
                invalidate_player_account_for_profile(
                    connection,
                    profile_scope_id=profile_scope_id,
                    profile_id=conflicting["profile_id"],
                    now=max(received_at, int(time.time())),
                )
                connection.execute(
                    """
                    DELETE FROM player_profile
                    WHERE device_id = ? AND profile_id = ?
                    """,
                    (profile_scope_id, conflicting["profile_id"]),
                )
                preserve_player_public_id_alias(
                    connection,
                    profile_scope_id=profile_scope_id,
                    public_player_id=conflicting_public_id,
                    canonical_profile_id=profile["profile_id"],
                    created_at=received_at,
                    previous_profile_id=conflicting["profile_id"],
                )
            elif conflicting is not None:
                invalidate_player_account_for_profile(
                    connection,
                    profile_scope_id=profile_scope_id,
                    profile_id=conflicting["profile_id"],
                    now=max(received_at, int(time.time())),
                )
                connection.execute(
                    """
                    UPDATE player_profile
                    SET qq_number = NULL,
                        web_account_bound = 0,
                        terminal_editing_allowed = 1,
                        visited_venues_public = 1,
                        web_profile_revision = 0,
                        profile_revision = profile_revision + 1
                    WHERE device_id = ? AND profile_id != ? AND qq_number = ?
                    """,
                    (profile_scope_id, profile["profile_id"], qq_number),
                )

        connection.execute(
            """
            INSERT INTO player_profile
                (device_id, profile_id, nickname, gender, default_preference,
                 qq_number, usage_count, last_used_at, recent_usage_at, qq_visibility,
                 notification_enabled, notify_queue_changes,
                 notify_playing_position, notify_online_check_in,
                 notify_absence, notify_machine_status,
                 notify_turn, notify_check_in, notify_registration, notify_venue,
                 setup_version,
                 profile_revision, created_at, profile_updated_at,
                 public_player_id, avatar_reference, web_account_bound,
                 terminal_editing_allowed,
                 visited_venues_public, web_profile_revision,
                 paired_machine_queueing_introduced, last_allows_passing,
                 passing_introduced, last_joined_machine, last_joined_at, received_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(device_id, profile_id) DO UPDATE SET
                nickname = excluded.nickname,
                gender = excluded.gender,
                default_preference = excluded.default_preference,
                qq_number = excluded.qq_number,
                usage_count = excluded.usage_count,
                last_used_at = excluded.last_used_at,
                recent_usage_at = excluded.recent_usage_at,
                qq_visibility = excluded.qq_visibility,
                notification_enabled = excluded.notification_enabled,
                notify_queue_changes = excluded.notify_queue_changes,
                notify_playing_position = excluded.notify_playing_position,
                notify_online_check_in = excluded.notify_online_check_in,
                notify_absence = excluded.notify_absence,
                notify_machine_status = excluded.notify_machine_status,
                notify_turn = excluded.notify_turn,
                notify_check_in = excluded.notify_check_in,
                notify_registration = excluded.notify_registration,
                notify_venue = excluded.notify_venue,
                setup_version = excluded.setup_version,
                profile_revision = excluded.profile_revision,
                created_at = excluded.created_at,
                profile_updated_at = excluded.profile_updated_at,
                public_player_id = COALESCE(
                    player_profile.public_player_id,
                    excluded.public_player_id
                ),
                avatar_reference = CASE
                    WHEN player_profile.web_account_bound
                        THEN player_profile.avatar_reference
                    ELSE excluded.avatar_reference
                END,
                web_account_bound = excluded.web_account_bound,
                terminal_editing_allowed = excluded.terminal_editing_allowed,
                visited_venues_public = excluded.visited_venues_public,
                web_profile_revision = excluded.web_profile_revision,
                -- Once the player has been shown the explanation this stays set: the
                -- terminal only ever reports it as true, and the server may have noted
                -- it first when the website or the phone page turned the tick box on.
                paired_machine_queueing_introduced = MAX(
                    player_profile.paired_machine_queueing_introduced,
                    excluded.paired_machine_queueing_introduced
                ),
                -- The player's last answer to the passing tick box, kept by the terminal.
                last_allows_passing = excluded.last_allows_passing,
                -- Whether the player has been shown the explanation of letting others
                -- pass: kept like paired_machine_queueing_introduced, once set it stays.
                passing_introduced = MAX(
                    player_profile.passing_introduced,
                    excluded.passing_introduced
                ),
                -- The machine joined last: a terminal that leaves it out (older versions)
                -- keeps what is stored, and an earlier join never replaces a later one.
                last_joined_machine = CASE
                    WHEN excluded.last_joined_at IS NOT NULL AND (
                        player_profile.last_joined_at IS NULL
                        OR excluded.last_joined_at >= player_profile.last_joined_at
                    ) THEN excluded.last_joined_machine
                    ELSE player_profile.last_joined_machine
                END,
                last_joined_at = CASE
                    WHEN excluded.last_joined_at IS NOT NULL AND (
                        player_profile.last_joined_at IS NULL
                        OR excluded.last_joined_at >= player_profile.last_joined_at
                    ) THEN excluded.last_joined_at
                    ELSE player_profile.last_joined_at
                END,
                received_at = excluded.received_at
            """,
            (
                profile_scope_id,
                profile["profile_id"],
                profile["nickname"],
                profile["gender"],
                profile["default_preference"],
                qq_number,
                profile["usage_count"],
                profile["last_used_at"],
                encode_recent_usage_history(profile["recent_usage_at"]),
                profile["qq_visibility"],
                int(profile["notification_enabled"]),
                int(profile["notify_queue_changes"]),
                int(profile["notify_playing_position"]),
                int(profile["notify_online_check_in"]),
                int(profile["notify_absence"]),
                int(profile["notify_machine_status"]),
                *(
                    None if profile[field] is None else int(profile[field])
                    for field in NOTICE_SETTING_FIELDS.values()
                ),
                profile["setup_version"],
                profile["profile_revision"],
                profile["created_at"],
                profile["updated_at"],
                public_player_id,
                profile["avatar_reference"],
                int(profile["web_account_bound"]),
                int(profile["terminal_editing_allowed"]),
                int(profile["visited_venues_public"]),
                profile["web_profile_revision"],
                int(profile["paired_machine_queueing_introduced"]),
                int(profile["last_allows_passing"]),
                int(profile["passing_introduced"]),
                profile["last_joined_machine"],
                profile["last_joined_at"],
                received_at,
            ),
        )


def replace_current_player_profile_ids(
    connection: sqlite3.Connection,
    *,
    profile_scope_id: str,
    profile_ids: set[str],
) -> None:
    pending_ids = {
        row["profile_id"]
        for row in connection.execute(
            """
            SELECT pending.profile_id
            FROM pending_player_profile_sync AS pending
            JOIN player_profile AS profile
              ON profile.device_id = pending.profile_scope_id
             AND profile.profile_id = pending.profile_id
            WHERE pending.profile_scope_id = ?
              AND profile.web_account_bound = 1
            """,
            (profile_scope_id,),
        ).fetchall()
    }
    deleted_ids = {
        row["profile_id"]
        for row in connection.execute(
            """
            SELECT profile_id FROM deleted_player_profile
            WHERE profile_scope_id = ?
            """,
            (profile_scope_id,),
        ).fetchall()
    }
    effective_profile_ids = (set(profile_ids) | pending_ids) - deleted_ids
    connection.execute(
        "DELETE FROM current_player_profile WHERE profile_scope_id = ?",
        (profile_scope_id,),
    )
    connection.executemany(
        """
        INSERT INTO current_player_profile(profile_scope_id, profile_id)
        VALUES (?, ?)
        """,
        [
            (profile_scope_id, profile_id)
            for profile_id in sorted(effective_profile_ids)
        ],
    )


def read_current_player_profile_ids(
    connection: sqlite3.Connection, profile_scope_id: str
) -> set[str]:
    return {
        row["profile_id"]
        for row in connection.execute(
            """
            SELECT profile_id FROM current_player_profile
            WHERE profile_scope_id = ?
            """,
            (profile_scope_id,),
        ).fetchall()
    }


def read_active_venue(connection: sqlite3.Connection) -> sqlite3.Row:
    venue = connection.execute(
        """
        SELECT venue_id, venue_code, profile_scope_id, display_name,
               business_hours_json,
               created_at, updated_at
        FROM venue WHERE profile_scope_id = ?
        """,
        (current_app.config["PROFILE_SCOPE_ID"],),
    ).fetchone()
    if venue is None:
        raise RuntimeError("当前服务实例缺少机厅身份")
    return venue


def read_stored_venue_business_hours(venue: sqlite3.Row) -> dict[str, Any] | None:
    source = venue["business_hours_json"]
    if not source:
        return None
    try:
        return normalize_venue_business_hours(json.loads(source))
    except (TypeError, ValueError, json.JSONDecodeError, ValidationError):
        # A malformed legacy value must never make the venue or queue endpoint
        # unavailable. Treat it as unconfigured and let the next terminal save
        # replace it with a validated schedule.
        return None


def read_or_update_venue_settings():
    source = request.get_json(silent=True) if request.method == "PUT" else None
    business_hours = None
    if request.method == "PUT":
        if not isinstance(source, dict) or set(source) != {"business_hours"}:
            return jsonify(
                {"ok": False, "error": "请求内容必须只包含 business_hours。"}
            ), 400
        try:
            business_hours = normalize_venue_business_hours(source["business_hours"])
        except ValidationError as error:
            return jsonify(validation_error_payload(error)), 400

    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        venue = read_active_venue(connection)
        if request.method == "PUT":
            connection.execute(
                """
                UPDATE venue
                SET business_hours_json = ?, updated_at = ?
                WHERE venue_id = ?
                """,
                (
                    json.dumps(
                        business_hours,
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    now,
                    venue["venue_id"],
                ),
            )
            venue = read_active_venue(connection)
        connection.commit()
    return jsonify(
        {
            "ok": True,
            "venue": serialize_venue(venue),
            "business_hours": read_stored_venue_business_hours(venue),
        }
    )


SYNCED_SETTINGS_FORMAT = 1
MAX_TERMINAL_SIZE_LEVEL = 50
MAX_SYNCED_SETTINGS_HISTORY = 50


def normalize_synced_settings(source: Any) -> dict[str, Any]:
    """
    The settings a terminal keeps on the server, checked as the management app's settings are
    (normalize_management_machine_settings). Business hours have their own channel
    (venue-settings); tokens, addresses and the switches of syncing itself are never kept here.
    """
    if not isinstance(source, dict):
        raise ValidationError("settings 必须是对象。")
    if source.get("format") != SYNCED_SETTINGS_FORMAT:
        raise ValidationError("这台服务端不支持这个格式的设置。", code="UNSUPPORTED_SETTINGS")
    if set(source) != {
        "format",
        "queue_rules",
        "show_common_play_preview",
        "onebot_sync_enabled",
        "machine_groups",
        "default_machine_group_id",
        "machines",
        "paired_machine_queue_settings",
        "size_level",
    }:
        raise ValidationError("settings 的字段不完整。")
    rules = source["queue_rules"]
    rule_names = ("allow_defer_one_round", "allow_temporary_leave", "allow_online_registration")
    if not isinstance(rules, dict) or set(rules) != set(rule_names):
        raise ValidationError("queue_rules 的字段不完整。")
    machines, groups, default_group_id = normalize_management_machine_settings(source)
    return {
        "format": SYNCED_SETTINGS_FORMAT,
        "queue_rules": {name: read_boolean(rules, name) for name in rule_names},
        "show_common_play_preview": read_boolean(source, "show_common_play_preview"),
        "onebot_sync_enabled": read_boolean(source, "onebot_sync_enabled"),
        "machine_groups": groups,
        "default_machine_group_id": default_group_id,
        "machines": machines,
        "paired_machine_queue_settings": normalize_paired_machine_queue_settings(
            source["paired_machine_queue_settings"],
            {
                machine["stable_id"]: machine["configuration"]["capacity"]
                for machine in machines.values()
            },
        ),
        "size_level": read_integer(
            source, "size_level", minimum=0, maximum=MAX_TERMINAL_SIZE_LEVEL
        ),
    }


def read_synced_settings(
    connection: sqlite3.Connection, venue_id: str
) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT kept.settings_json, kept.revision, kept.updated_at, kept.terminal_id,
               terminal.display_name
        FROM venue_synced_settings AS kept
        LEFT JOIN registered_terminal AS terminal ON terminal.terminal_id = kept.terminal_id
        WHERE kept.venue_id = ?
        """,
        (venue_id,),
    ).fetchone()
    if row is None:
        return None
    try:
        settings = normalize_synced_settings(json.loads(row["settings_json"]))
    except (TypeError, ValueError, json.JSONDecodeError, ValidationError):
        # As for the business hours: a value that can no longer be read counts as none, but
        # keeps its number, so that the next save replaces exactly it.
        settings = None
    return {
        "revision": row["revision"],
        "updated_at": row["updated_at"] * 1000,
        "terminal_id": row["terminal_id"],
        "terminal_name": row["display_name"],
        "settings": settings,
    }


def read_or_update_synced_settings():
    """
    GET and PUT /api/queue-terminal/synced-settings.

    A PUT names the number of the settings it replaces (0 for none yet). When another change
    came in between, nothing is saved and the answer holds what is kept now, so that the person
    at the terminal decides. Only the terminal whose queue is the official one may save, and
    settings that can no longer be read are replaced only when someone confirmed it.
    """
    terminal_id = request.headers.get("X-Device-ID", "").strip()
    if not terminal_id or len(terminal_id) > 100:
        return jsonify({"ok": False, "error": "终端编号无效。"}), 400
    if (
        request.headers.get("X-Queue-Sync-Mode", "").strip().lower() == "test"
        and request_test_session() is None
    ):
        return jsonify(
            {"ok": False, "code": "TEST_DATA", "error": "测试同步不读取也不保存机厅的设置。"}
        ), 409
    source = request.get_json(silent=True) if request.method == "PUT" else None
    settings = expected_revision = None
    confirmed = False
    if request.method == "PUT":
        if not isinstance(source, dict) or set(source) != {
            "expected_revision", "settings", "confirmed",
        }:
            return jsonify(
                {
                    "ok": False,
                    "error": "请求内容必须只包含 expected_revision、settings 和 confirmed。",
                }
            ), 400
        try:
            confirmed = read_boolean(source, "confirmed")
            expected_revision = read_integer(
                source, "expected_revision", minimum=0, maximum=2**53
            )
            settings = normalize_synced_settings(source["settings"])
        except ValidationError as error:
            return jsonify(validation_error_payload(error)), 400

    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        venue = read_active_venue(connection)
        kept = read_synced_settings(connection, venue["venue_id"])
        current_revision = 0 if kept is None else kept["revision"]
        # The same settings again (a repeated request, or both sides changed alike) are no change.
        same = kept is not None and kept["settings"] == settings
        refusal = None
        if request.method == "PUT" and not same:
            if not is_official_terminal(connection, terminal_id):
                refusal = (
                    "NOT_SYNCING_TERMINAL",
                    "只有当前与服务端同步的终端可以保存机厅的设置。",
                )
            elif expected_revision != current_revision:
                refusal = ("SETTINGS_CHANGED", "服务端保存的设置已由其他操作修改。")
            elif kept is not None and kept["settings"] is None and not confirmed:
                refusal = ("SETTINGS_UNREADABLE", "服务端保存的设置无法读取，确认后才能替换。")
            else:
                save_synced_settings(
                    connection, venue["venue_id"], settings, current_revision + 1, terminal_id, now
                )
                kept = read_synced_settings(connection, venue["venue_id"])
        connection.commit()
    if refusal is not None:
        code, detail = refusal
        return jsonify({"ok": False, "code": code, "error": detail, "kept": kept}), 409
    return jsonify({"ok": True, "venue": serialize_venue(venue), "kept": kept})


def is_official_terminal(connection: sqlite3.Connection, terminal_id: str) -> bool:
    """Whether the queue shown to everyone is [terminal_id]'s, and not test data."""
    row = connection.execute(
        "SELECT device_id, payload FROM queue_snapshot WHERE id = 1"
    ).fetchone()
    return (
        row is not None
        and row["device_id"] == terminal_id
    )


def save_synced_settings(
    connection: sqlite3.Connection,
    venue_id: str,
    settings: dict[str, Any],
    revision: int,
    terminal_id: str,
    now: int,
) -> None:
    """Saves the settings and keeps what they replace, in the caller's transaction."""
    connection.execute(
        """
        INSERT INTO venue_synced_settings_history
            (venue_id, revision, settings_json, updated_at, terminal_id,
             replaced_at, replaced_by_terminal_id)
        SELECT venue_id, revision, settings_json, updated_at, terminal_id, ?, ?
        FROM venue_synced_settings WHERE venue_id = ?
        """,
        (now, terminal_id, venue_id),
    )
    connection.execute(
        """
        DELETE FROM venue_synced_settings_history
        WHERE venue_id = ? AND id NOT IN (
            SELECT id FROM venue_synced_settings_history
            WHERE venue_id = ? ORDER BY id DESC LIMIT ?
        )
        """,
        (venue_id, venue_id, MAX_SYNCED_SETTINGS_HISTORY),
    )
    connection.execute(
        """
        INSERT INTO venue_synced_settings
            (venue_id, settings_json, revision, updated_at, terminal_id)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(venue_id) DO UPDATE SET
            settings_json = excluded.settings_json,
            revision = excluded.revision,
            updated_at = excluded.updated_at,
            terminal_id = excluded.terminal_id
        """,
        (
            venue_id,
            json.dumps(settings, ensure_ascii=False, separators=(",", ":")),
            revision,
            now,
            terminal_id,
        ),
    )


def serialize_venue(venue: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": venue["venue_id"],
        "code": venue["venue_code"],
        "name": venue["display_name"],
        "registered": True,
    }


def upsert_registered_terminal(
    connection: sqlite3.Connection,
    *,
    terminal_id: str,
    venue_id: str,
    display_name: str | None,
    seen_at: int,
) -> None:
    normalized_name = display_name.strip() if isinstance(display_name, str) else None
    if normalized_name == "":
        normalized_name = None
    existing = connection.execute(
        "SELECT venue_id FROM registered_terminal WHERE terminal_id = ?",
        (terminal_id,),
    ).fetchone()
    if existing is not None and existing["venue_id"] != venue_id:
        raise ValidationError(
            "此终端已经绑定到另一机厅，不能自动更改归属。",
            code="VENUE_MISMATCH",
        )
    connection.execute(
        """
        INSERT INTO registered_terminal
            (terminal_id, venue_id, display_name, role, created_at, updated_at,
             last_seen_at)
        VALUES (?, ?, ?, 'AUTHORITATIVE', ?, ?, ?)
        ON CONFLICT(terminal_id) DO UPDATE SET
            display_name = COALESCE(excluded.display_name, registered_terminal.display_name),
            updated_at = excluded.updated_at,
            last_seen_at = excluded.last_seen_at
        """,
        (
            terminal_id,
            venue_id,
            normalized_name,
            seen_at,
            seen_at,
            seen_at,
        ),
    )


def read_or_update_terminal_installation():
    terminal_id = request.headers.get("X-Device-ID", "").strip()
    if not terminal_id or len(terminal_id) > 128:
        return jsonify({"ok": False, "error": "终端编号无效。"}), 400
    source = request.get_json(silent=True) if request.method == "POST" else None
    if request.method == "POST":
        if not isinstance(source, dict):
            return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
        if set(source) - {"venue_name", "terminal_name", "venue_id"}:
            return jsonify({"ok": False, "error": "请求包含不支持的安装信息字段。"}), 400
        venue_name = source.get("venue_name")
        terminal_name = source.get("terminal_name")
        submitted_venue_id = source.get("venue_id")
        if venue_name is not None and (
            not isinstance(venue_name, str)
            or not venue_name.strip()
            or len(venue_name.strip()) > MAX_VENUE_NAME_CHARACTERS
        ):
            return jsonify({"ok": False, "error": "机厅名称必须为 1 至 40 个字符。"}), 400
        if terminal_name is not None and (
            not isinstance(terminal_name, str)
            or not terminal_name.strip()
            or len(terminal_name.strip()) > MAX_TERMINAL_NAME_CHARACTERS
        ):
            return jsonify({"ok": False, "error": "终端名称必须为 1 至 24 个字符。"}), 400
        if submitted_venue_id is not None:
            submitted_venue_id = parse_uuid_text(submitted_venue_id)
            if submitted_venue_id is None:
                return jsonify({"ok": False, "error": "机厅 ID 无效。"}), 400

    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        venue = read_active_venue(connection)
        if request.method == "POST" and submitted_venue_id is not None and (
            submitted_venue_id != venue["venue_id"]
        ):
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "VENUE_MISMATCH",
                    "error": "当前服务器属于另一机厅，请核对服务器地址后再继续。",
                }
            ), 409
        if request.method == "POST" and venue_name is not None:
            connection.execute(
                "UPDATE venue SET display_name = ?, updated_at = ? WHERE venue_id = ?",
                (venue_name.strip(), now, venue["venue_id"]),
            )
            venue = read_active_venue(connection)
        try:
            upsert_registered_terminal(
                connection,
                terminal_id=terminal_id,
                venue_id=venue["venue_id"],
                display_name=terminal_name if request.method == "POST" else None,
                seen_at=now,
            )
        except ValidationError as error:
            connection.rollback()
            return jsonify(validation_error_payload(error)), 409
        terminal = connection.execute(
            """
            SELECT terminal_id, display_name, role, created_at, updated_at,
                   last_seen_at
            FROM registered_terminal WHERE terminal_id = ?
            """,
            (terminal_id,),
        ).fetchone()
        connection.commit()
    return jsonify(
        {
            "ok": True,
            "venue": serialize_venue(venue),
            "terminal": {
                "id": terminal["terminal_id"],
                "name": terminal["display_name"],
                "role": terminal["role"],
                "last_seen_at": optional_epoch_millis(terminal["last_seen_at"]),
            },
            "capabilities": {
                "schema_version": PUBLIC_SCHEMA_VERSION,
                "multiple_venues": False,
                "multiple_terminals": False,
            },
        }
    )


def stored_profile_is_historical_alias(
    connection: sqlite3.Connection,
    *,
    profile_scope_id: str,
    source_profile_id: str,
    canonical_profile_id: str,
) -> bool:
    current_profile_ids = read_current_player_profile_ids(
        connection, profile_scope_id
    )
    if (
        canonical_profile_id not in current_profile_ids
        or source_profile_id in current_profile_ids
    ):
        return False
    profiles = connection.execute(
        """
        SELECT profile_id, nickname, gender, default_preference, qq_number,
               setup_version
        FROM player_profile
        WHERE device_id = ? AND profile_id IN (?, ?)
        """,
        (profile_scope_id, source_profile_id, canonical_profile_id),
    ).fetchall()
    profiles_by_id = {profile["profile_id"]: profile for profile in profiles}
    source = profiles_by_id.get(source_profile_id)
    canonical = profiles_by_id.get(canonical_profile_id)
    return bool(
        source is not None
        and canonical is not None
        and are_legacy_profile_aliases(source, canonical)
    )


def sync_mode_required_response(
    current_payload: dict[str, Any] | None,
    incoming_payload: dict[str, Any],
    current_online: bool,
):
    return jsonify(
        {
            "ok": False,
            "code": "SYNC_MODE_REQUIRED",
            "error": "请选择接管同步后再继续。",
            "current_registration_count": snapshot_registration_count(current_payload),
            "local_registration_count": snapshot_registration_count(incoming_payload),
            "current_terminal_online": current_online,
        }
    ), 409


def snapshot_registration_count(snapshot: dict[str, Any] | None) -> int:
    if not snapshot:
        return 0
    return sum(
        machine.get("registration_count", 0)
        for machine in snapshot.get("machines", {}).values()
        if isinstance(machine, dict)
    )


def profile_scope_id_for_snapshot(
    snapshot: dict[str, Any] | None,
    device_id: str,
) -> str:
    # Servers up to 1.1.2 kept the profiles of a test sync under "<scope>:test:<device>".
    return current_app.config["PROFILE_SCOPE_ID"]


def queue_storage_id_for_snapshot(
    queue_id: str,
    snapshot: dict[str, Any] | None,
    device_id: str,
) -> str:
    # Servers up to 1.1.2 kept the queues of a test sync under "test:<device>:<queue_id>".
    return queue_id


def snapshot_storage_context(
    snapshot_row: sqlite3.Row,
    snapshot: dict[str, Any] | None = None,
) -> tuple[str, str]:
    resolved_snapshot = snapshot or json.loads(snapshot_row["payload"])
    return (
        queue_storage_id_for_snapshot(
            snapshot_row["queue_id"], resolved_snapshot, snapshot_row["device_id"]
        ),
        profile_scope_id_for_snapshot(resolved_snapshot, snapshot_row["device_id"]),
    )


def active_profile_scope_id(connection: sqlite3.Connection) -> str:
    snapshot_row = connection.execute(
        "SELECT queue_id, device_id, payload FROM queue_snapshot WHERE id = 1"
    ).fetchone()
    if snapshot_row is None:
        return current_app.config["PROFILE_SCOPE_ID"]
    return snapshot_storage_context(snapshot_row)[1]


def read_snapshot():
    with open_database() as connection:
        row = connection.execute(
            "SELECT payload, device_id, venue_id, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        venue = read_active_venue(connection)
    if row is None:
        return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404

    payload = compact_public_middle_dots(json.loads(row["payload"]))
    now = int(time.time())
    last_seen_seconds = max(0, now - row["received_at"])
    payload["received_at"] = row["received_at"] * 1000
    payload["test_data"] = shows_test_data(payload)
    terminal_online = last_seen_seconds <= current_app.config["ONLINE_TIMEOUT_SECONDS"]
    payload["terminal"] = {
        **payload.get("terminal", {}),
        "id": row["device_id"],
        "online": terminal_online,
        "last_seen_at": row["received_at"] * 1000,
        "last_seen_seconds": last_seen_seconds,
        "offline_after_seconds": current_app.config["ONLINE_TIMEOUT_SECONDS"],
    }
    # Old schema snapshots did not carry venue information. Public readers
    # still receive the active venue without claiming that the old terminal
    # completed the new installation flow.
    payload["venue"] = serialize_venue(venue)
    payload["capabilities"] = public_capabilities(payload, terminal_online)
    return jsonify(payload)


def read_queue_versions():
    with open_database() as connection:
        snapshot_row = connection.execute(
            "SELECT payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        identity = connection.execute(
            """
            SELECT bot_version, bot_version_updated_at,
                   website_version, website_version_updated_at
            FROM service_identity WHERE profile_scope_id = ?
            """,
            (current_app.config["PROFILE_SCOPE_ID"],),
        ).fetchone()

    terminal_version = None
    terminal_updated_at = None
    if snapshot_row is not None:
        payload = json.loads(snapshot_row["payload"])
        terminal = payload.get("terminal")
        if isinstance(terminal, dict):
            terminal_version = terminal.get("app_version")
        terminal_updated_at = snapshot_row["received_at"]
    # For 1.0.0 clients. What this venue has deployed comes before the hand-set variables, which
    # went stale on the maintainer's instance (0.13.6, 0.13.4 in 2026-11).
    offered_terminal = read_offered_terminal_update()
    deployed_website = read_deployed_website_version()

    return jsonify(
        {
            "checked_at": int(time.time()) * 1000,
            "components": {
                "terminal": build_version_component(
                    "现场终端",
                    terminal_version,
                    offered_terminal["version"]
                    if offered_terminal is not None
                    else current_app.config.get("LATEST_TERMINAL_VERSION"),
                    terminal_updated_at,
                ),
                "website": build_version_component(
                    "网页端",
                    deployed_website
                    or (identity["website_version"] if identity is not None else None),
                    deployed_website or current_app.config.get("LATEST_WEBSITE_VERSION"),
                    identity["website_version_updated_at"]
                    if identity is not None and deployed_website is None
                    else None,
                ),
                "bot": build_version_component(
                    "QQ Bot",
                    identity["bot_version"] if identity is not None else None,
                    current_app.config.get("LATEST_BOT_VERSION"),
                    identity["bot_version_updated_at"] if identity is not None else None,
                ),
            },
        }
    )


def read_small_json_file(path_text: str) -> Any:
    """A small JSON file, or None when it is missing, too large or not JSON."""
    if not path_text:
        return None
    try:
        path = Path(path_text)
        if not path.is_file() or path.stat().st_size > RELEASE_MANIFEST_MAX_BYTES:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_deployed_website_version() -> str | None:
    """The website version this venue serves, from the version file in its site directory."""
    root = current_app.config.get("SITE_ROOT") or ""
    if not root:
        return None
    data = read_small_json_file(str(Path(root) / "queue-client-version.json"))
    version = normalize_semantic_version(data.get("version")) if isinstance(data, dict) else None
    return version[0] if version is not None else None


def read_offered_terminal_update() -> dict[str, Any] | None:
    """The terminal update this venue offers: its update manifest, the file the terminal reads."""
    return read_offered_update("TERMINAL_UPDATE_MANIFEST")


def read_offered_mobile_update() -> dict[str, Any] | None:
    """The player app's package this venue offers, from the manifest the app reads."""
    return read_offered_update("MOBILE_UPDATE_MANIFEST")


def read_offered_update(config_key: str) -> dict[str, Any] | None:
    data = read_small_json_file(current_app.config.get(config_key) or "")
    if not isinstance(data, dict):
        return None
    version = normalize_semantic_version(data.get("versionName"))
    build = data.get("versionCode")
    if version is None or type(build) is not int or not 0 < build <= 2_000_000_000:
        return None
    return {"version": version[0], "build": build}


def read_url_bytes(url: str, headers: dict[str, str], max_bytes: int) -> bytes:
    outgoing = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(outgoing, timeout=RELEASE_CHECK_TIMEOUT_SECONDS) as response:
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("response too large")
    return data


def parse_release_components(source: Any) -> dict[str, dict[str, Any]]:
    """The component versions of a release.json: {"components": {"terminal": {"version", "build"}}}."""
    components = source.get("components") if isinstance(source, dict) else None
    parsed: dict[str, dict[str, Any]] = {}
    if not isinstance(components, dict):
        return parsed
    for key in VERSION_COMPONENT_KEYS:
        entry = components.get(key)
        if not isinstance(entry, dict):
            continue
        version = normalize_semantic_version(entry.get("version"))
        if version is None:
            continue
        component: dict[str, Any] = {"version": version[0]}
        build = entry.get("build")
        if type(build) is int and 0 < build <= 2_000_000_000:
            component["build"] = build
        parsed[key] = component
    return parsed


def fetch_published_release(repository: str) -> dict[str, Any]:
    """The project's latest release on GitHub: its tag and the versions in its release.json."""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "maimai-q-server",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    release = json.loads(
        read_url_bytes(
            f"https://api.github.com/repos/{repository}/releases/latest",
            headers,
            RELEASE_API_MAX_BYTES,
        )
    )
    tag = release.get("tag_name") if isinstance(release, dict) else None
    if not isinstance(tag, str) or not tag.strip():
        raise ValueError("release without a tag")
    components: dict[str, dict[str, Any]] = {}
    for asset in release.get("assets") or []:
        if not isinstance(asset, dict) or asset.get("name") != "release.json":
            continue
        asset_url = asset.get("url")
        if isinstance(asset_url, str) and asset_url.startswith("https://api.github.com/"):
            components = parse_release_components(
                json.loads(
                    read_url_bytes(
                        asset_url,
                        {**headers, "Accept": "application/octet-stream"},
                        RELEASE_MANIFEST_MAX_BYTES,
                    )
                )
            )
        break
    if not components:
        # A release made before release.json existed (1.0.0, 1.0.1): the tag is the version of
        # the terminal, the server and the website alike.
        version = normalize_semantic_version(tag.strip())
        if version is not None:
            components = {
                key: {"version": version[0]} for key in ("terminal", "server", "website")
            }
    return {"tag": tag.strip()[:64], "components": components}


def venue_ahead_of(stored_components: str | None) -> bool:
    """
    Whether this server, the deployed website or the offered terminal update is newer than the
    release last read from GitHub. A venue is deployed before the release is published, so this
    is what it looks like until the next check (maintainer, 2026-11-28: “高于公开版本”).
    """
    try:
        published = parse_release_components({"components": json.loads(stored_components or "{}")})
    except ValueError:
        return False
    local = {
        "server": {"version": SERVER_VERSION},
        "website": {"version": read_deployed_website_version()},
        "terminal": read_offered_terminal_update() or {},
    }
    for key, current in local.items():
        if key in published and (compare_component_versions(current, published[key]) or 0) > 0:
            return True
    return False


def published_release_state() -> dict[str, Any]:
    """
    The project's latest release, asked from GitHub at most once per interval. After a failure,
    again after RELEASE_CHECK_RETRY_SECONDS. While this venue runs something newer than the
    release last read (the release is published after the venue is deployed), at the next request
    once RELEASE_CHECK_AHEAD_SECONDS have passed. The attempt is recorded before asking, so
    requests arriving meanwhile use what is stored instead of asking again.
    """
    repository = current_app.config.get("RELEASE_REPOSITORY") or ""
    if not current_app.config.get("RELEASE_CHECK_ENABLED") or not RELEASE_REPOSITORY_PATTERN.fullmatch(
        repository
    ):
        return {"enabled": False, "release": None, "checked_at": None, "failed": False, "components": {}}
    now = int(time.time())
    with open_database() as connection:
        row = connection.execute("SELECT * FROM release_check WHERE id = 1").fetchone()
        if row is not None and row["repository"] != repository:
            connection.execute("DELETE FROM release_check WHERE id = 1")
            row = None
        due = row is None or now - row["attempted_at"] >= (
            RELEASE_CHECK_RETRY_SECONDS
            if row["failed"]
            else RELEASE_CHECK_AHEAD_SECONDS
            if venue_ahead_of(row["components"])
            else current_app.config["RELEASE_CHECK_INTERVAL_SECONDS"]
        )
        if due:
            if row is None:
                connection.execute(
                    "INSERT INTO release_check (id, repository, attempted_at) VALUES (1, ?, ?)",
                    (repository, now),
                )
            else:
                connection.execute(
                    "UPDATE release_check SET attempted_at = ? WHERE id = 1", (now,)
                )
            connection.commit()
    if due:
        try:
            result = current_app.config["RELEASE_FETCHER"](repository)
            components = parse_release_components({"components": result.get("components")})
            with open_database() as connection:
                connection.execute(
                    """
                    UPDATE release_check
                    SET release_tag = ?, components = ?, succeeded_at = ?, failed = 0
                    WHERE id = 1
                    """,
                    (str(result.get("tag") or "")[:64] or None, json.dumps(components), now),
                )
                connection.commit()
        except Exception as error:  # Any network or format problem leaves the last good answer.
            current_app.logger.warning("Release check failed: %s", error)
            with open_database() as connection:
                connection.execute("UPDATE release_check SET failed = 1 WHERE id = 1")
                connection.commit()
    with open_database() as connection:
        row = connection.execute("SELECT * FROM release_check WHERE id = 1").fetchone()
    components = {}
    if row is not None and row["components"]:
        try:
            components = parse_release_components({"components": json.loads(row["components"])})
        except ValueError:
            components = {}
    return {
        "enabled": True,
        "release": row["release_tag"] if row is not None else None,
        "checked_at": optional_epoch_millis(row["succeeded_at"]) if row is not None else None,
        "failed": bool(row["failed"]) if row is not None else False,
        "components": components,
    }


def compare_component_versions(left: dict[str, Any], right: dict[str, Any]) -> int | None:
    """Like compare_semantic_versions; equal versions are told apart by their build numbers."""
    left_version = normalize_semantic_version(left.get("version"))
    right_version = normalize_semantic_version(right.get("version"))
    if left_version is None or right_version is None:
        return None
    comparison = compare_semantic_versions(left_version[1], right_version[1])
    left_build = left.get("build")
    right_build = right.get("build")
    if comparison == 0 and type(left_build) is int and type(right_build) is int:
        return (left_build > right_build) - (left_build < right_build)
    return comparison


def published_version_status(current: dict[str, Any] | None, published: dict[str, Any] | None) -> str:
    if current is None or published is None:
        return "UNKNOWN"
    comparison = compare_component_versions(current, published)
    if comparison is None:
        return "UNKNOWN"
    return "LATEST" if comparison == 0 else "PROJECT_UPDATE" if comparison < 0 else "AHEAD"


def version_component(
    key: str,
    *,
    status: str,
    current: dict[str, Any] | None,
    published: dict[str, Any] | None,
    available: bool = True,
    notice: str | None = None,
    offered: dict[str, Any] | None = None,
) -> dict[str, Any]:
    component: dict[str, Any] = {
        "key": key,
        "name": VERSION_COMPONENT_NAMES[key],
        "available": available,
        "status": status,
        "current": current,
        "published": published,
    }
    if key in ("terminal", "mobile"):
        component["offered"] = offered
    if notice:
        component["notice"] = notice
    return component


def read_versions():
    """
    /api/versions (docs/plans/version-api-plan.md): each component's current version, and the
    project's latest release to compare with; the terminal also with the update this venue offers,
    because that is the only one it can install. Names and notices come from here, so that every
    client shows the same words.
    """
    with open_database() as connection:
        snapshot_row = connection.execute(
            "SELECT payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        identity = connection.execute(
            """
            SELECT bot_version, bot_version_updated_at, website_version
            FROM service_identity WHERE profile_scope_id = ?
            """,
            (current_app.config["PROFILE_SCOPE_ID"],),
        ).fetchone()

    terminal_current = None
    if snapshot_row is not None:
        terminal = json.loads(snapshot_row["payload"]).get("terminal")
        version = (
            normalize_semantic_version(terminal.get("app_version"))
            if isinstance(terminal, dict)
            else None
        )
        if version is not None:
            terminal_current = {"version": version[0]}
            build = terminal.get("app_build")
            if type(build) is int and build > 0:
                terminal_current["build"] = build
            terminal_current["reported_at"] = optional_epoch_millis(snapshot_row["received_at"])

    published = published_release_state()
    published_components = published["components"]
    offered = read_offered_terminal_update()

    terminal_status = published_version_status(
        terminal_current, published_components.get("terminal")
    )
    if (
        terminal_current is not None
        and offered is not None
        and (compare_component_versions(offered, terminal_current) or 0) > 0
    ):
        terminal_status = "UPDATE_AVAILABLE"
    terminal_notice = {
        "UPDATE_AVAILABLE": TERMINAL_UPDATE_OFFERED_NOTICE,
        "PROJECT_UPDATE": TERMINAL_UPDATE_NOT_OFFERED_NOTICE,
    }.get(terminal_status)

    # The player app: the venue's version is the package it offers (current and offered alike).
    offered_mobile = read_offered_mobile_update()
    if offered_mobile is not None:
        mobile = version_component(
            "mobile",
            status=published_version_status(offered_mobile, published_components.get("mobile")),
            current=offered_mobile,
            published=published_components.get("mobile"),
            offered=offered_mobile,
        )
    else:
        mobile = version_component(
            "mobile",
            status="UNAVAILABLE",
            current=None,
            published=published_components.get("mobile"),
            available=False,
            notice=MOBILE_NOT_OFFERED_NOTICE,
        )

    server_current = {"version": SERVER_VERSION}
    website_version = read_deployed_website_version() or (
        normalize_semantic_version(identity["website_version"])[0]
        if identity is not None and normalize_semantic_version(identity["website_version"])
        else None
    )
    website_current = {"version": website_version} if website_version else None

    if current_app.config.get("BOT_AVAILABLE"):
        bot_version = (
            normalize_semantic_version(identity["bot_version"])
            if identity is not None
            else None
        )
        bot_current = (
            {
                "version": bot_version[0],
                "reported_at": optional_epoch_millis(identity["bot_version_updated_at"]),
            }
            if bot_version is not None
            else None
        )
        bot = version_component(
            "bot",
            status=published_version_status(bot_current, published_components.get("bot")),
            current=bot_current,
            published=published_components.get("bot"),
        )
    else:
        bot = version_component(
            "bot",
            status="UNAVAILABLE",
            current=None,
            published=None,
            available=False,
            notice=BOT_UNAVAILABLE_NOTICE,
        )

    return jsonify(
        {
            "format": 1,
            "checked_at": int(time.time()) * 1000,
            "published": {
                "enabled": published["enabled"],
                "release": published["release"],
                "checked_at": published["checked_at"],
                "failed": published["failed"],
            },
            "components": [
                version_component(
                    "terminal",
                    status=terminal_status,
                    current=terminal_current,
                    published=published_components.get("terminal"),
                    offered=offered,
                    notice=terminal_notice,
                ),
                mobile,
                version_component(
                    "server",
                    status=published_version_status(
                        server_current, published_components.get("server")
                    ),
                    current=server_current,
                    published=published_components.get("server"),
                ),
                version_component(
                    "website",
                    status=published_version_status(
                        website_current, published_components.get("website")
                    ),
                    current=website_current,
                    published=published_components.get("website"),
                ),
                bot,
            ],
        }
    )


def build_version_component(
    name: str,
    current_version: Any,
    latest_version: Any,
    updated_at: Any,
) -> dict[str, Any]:
    normalized_current = normalize_semantic_version(current_version)
    normalized_latest = normalize_semantic_version(latest_version)
    if normalized_current is None or normalized_latest is None:
        status = "UNKNOWN"
    else:
        comparison = compare_semantic_versions(
            normalized_current[1], normalized_latest[1]
        )
        status = (
            "LATEST"
            if comparison == 0
            else "UPDATE_AVAILABLE"
            if comparison < 0
            else "AHEAD"
        )
    return {
        "name": name,
        "current_version": normalized_current[0] if normalized_current else None,
        "latest_version": normalized_latest[0] if normalized_latest else None,
        "status": status,
        "updated_at": optional_epoch_millis(updated_at),
    }


def normalize_semantic_version(
    source: Any,
) -> tuple[str, tuple[int, int, int, tuple[str, ...] | None]] | None:
    if not isinstance(source, str):
        return None
    value = source.strip()
    if not value or len(value) > 32:
        return None
    match = SEMANTIC_VERSION_PATTERN.fullmatch(value)
    if match is None:
        return None
    prerelease_text = match.group(4)
    prerelease = tuple(prerelease_text.split(".")) if prerelease_text else None
    if prerelease and any(
        identifier.isdigit()
        and len(identifier) > 1
        and identifier.startswith("0")
        for identifier in prerelease
    ):
        return None
    canonical = value[1:] if value.startswith("v") else value
    return (
        canonical,
        (int(match.group(1)), int(match.group(2)), int(match.group(3)), prerelease),
    )


def compare_semantic_versions(
    left: tuple[int, int, int, tuple[str, ...] | None],
    right: tuple[int, int, int, tuple[str, ...] | None],
) -> int:
    if left[:3] != right[:3]:
        return -1 if left[:3] < right[:3] else 1
    left_prerelease = left[3]
    right_prerelease = right[3]
    if left_prerelease == right_prerelease:
        return 0
    if left_prerelease is None:
        return 1
    if right_prerelease is None:
        return -1
    for left_identifier, right_identifier in zip(left_prerelease, right_prerelease):
        if left_identifier == right_identifier:
            continue
        left_numeric = left_identifier.isdigit()
        right_numeric = right_identifier.isdigit()
        if left_numeric and right_numeric:
            return -1 if int(left_identifier) < int(right_identifier) else 1
        if left_numeric != right_numeric:
            return -1 if left_numeric else 1
        return -1 if left_identifier < right_identifier else 1
    return -1 if len(left_prerelease) < len(right_prerelease) else 1


def optional_epoch_millis(value: Any) -> int | None:
    return value * 1000 if isinstance(value, int) and value >= 0 else None


def read_queue_logs():
    queue_id = request.args.get("queue_id", "").strip()
    before_text = request.args.get("before", "").strip()
    limit_text = request.args.get("limit", "50").strip()
    operation_source = request.args.get("source", "").strip().upper()
    # One registration's log, as 查看日志 in its details lists it (2026-11-28): the entries that
    # name it among the registrations they affect.
    registration_id = request.args.get("registration_id", "").strip().lower()
    if registration_id and not PUBLIC_ID_PATTERN.fullmatch(registration_id):
        return jsonify({"ok": False, "error": "registration_id 登记编号无效。"}), 400
    allowed_sources = {
        "MOBILE_DEVICE",
        "MOBILE_APP",
        "WEBSITE_REMOTE",
        "QQ_BOT",
        "ON_SITE_TERMINAL",
        "MANAGEMENT_APP",
        "SYSTEM_AUTOMATIC",
    }
    if operation_source and operation_source not in allowed_sources:
        return jsonify({"ok": False, "error": "source 来源筛选值无效。"}), 400

    try:
        limit = int(limit_text)
    except ValueError:
        return jsonify({"ok": False, "error": "limit 数值无效。"}), 400
    if not 1 <= limit <= MAX_LOG_PAGE_SIZE:
        return jsonify({"ok": False, "error": "limit 数值无效。"}), 400

    before = None
    if before_text:
        try:
            before = int(before_text)
        except ValueError:
            return jsonify({"ok": False, "error": "before 数值无效。"}), 400
        if not 0 < before <= SQLITE_INTEGER_MAXIMUM:
            return jsonify({"ok": False, "error": "before 数值无效。"}), 400

    with open_database() as connection:
        current = connection.execute(
            "SELECT queue_id, device_id, payload FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if not queue_id:
            if current is None:
                return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
            queue_id = current["queue_id"]
        else:
            try:
                queue_id = str(UUID(queue_id))
            except ValueError:
                return jsonify({"ok": False, "error": "queue_id 必须是 UUID。"}), 400

        queue_storage_id = (
            snapshot_storage_context(current)[0]
            if current is not None and current["queue_id"] == queue_id
            else queue_id
        )

        query = """
            SELECT id, event_id, occurred_at, machine_id, machine_stable_id,
                   machine_name, event_type,
                   title, detail, operation_source, notification_categories,
                   registration_ids
            FROM queue_event
            WHERE queue_id = ?
        """
        parameters: list[Any] = [queue_storage_id]
        if before is not None:
            query += " AND id < ?"
            parameters.append(before)
        if operation_source:
            query += " AND operation_source = ?"
            parameters.append(operation_source)
        if registration_id:
            query += (
                " AND EXISTS (SELECT 1 FROM json_each(queue_event.registration_ids)"
                " WHERE json_each.value = ?)"
            )
            parameters.append(registration_id)
        query += " ORDER BY id DESC LIMIT ?"
        parameters.append(limit + 1)
        rows = connection.execute(query, parameters).fetchall()

    has_more = len(rows) > limit
    visible_rows = rows[:limit]
    logs = [
        {
            "cursor": row["id"],
            "event_id": row["event_id"],
            "occurred_at": row["occurred_at"],
            "machine_id": row["machine_id"],
            "machine_stable_id": row["machine_stable_id"],
            "machine_name": compact_middle_dots(row["machine_name"]),
            "type": row["event_type"],
            "title": compact_middle_dots(row["title"]),
            "detail": compact_middle_dots(row["detail"]),
            "operation_source": row["operation_source"],
            "notification_categories": stored_event_notification_categories(row),
            "registration_ids": json.loads(row["registration_ids"]),
        }
        for row in visible_rows
    ]
    return jsonify(
        {
            "queue_id": queue_id,
            "logs": logs,
            "next_cursor": visible_rows[-1]["id"] if has_more and visible_rows else None,
            "capabilities": public_capabilities(),
        }
    )


def read_bot_players():
    qq_number, filter_error = read_private_qq_filter()
    if filter_error is not None:
        return filter_error

    with open_database() as connection:
        snapshot_row = connection.execute(
            "SELECT queue_id, revision, payload, device_id, received_at "
            "FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        queue_storage_id, profile_scope_id = snapshot_storage_context(
            snapshot_row, snapshot
        )
        query = """
            SELECT contact.registration_id, contact.player_id,
                   CASE WHEN profile.profile_id IS NOT NULL
                        THEN profile.qq_number ELSE contact.qq_number END AS qq_number,
                   contact.updated_at
            FROM queue_private_contact AS contact
            LEFT JOIN player_profile AS profile
              ON profile.device_id = ? AND profile.profile_id = contact.player_id
            WHERE contact.queue_id = ?
        """
        parameters: list[Any] = [profile_scope_id, queue_storage_id]
        if qq_number:
            query += " AND CASE WHEN profile.profile_id IS NOT NULL"
            query += " THEN profile.qq_number ELSE contact.qq_number END = ?"
            parameters.append(qq_number)
        query += " ORDER BY contact.registration_id"
        contacts = connection.execute(query, parameters).fetchall()

    last_seen_seconds = max(0, int(time.time()) - snapshot_row["received_at"])
    terminal_online = last_seen_seconds <= current_app.config["ONLINE_TIMEOUT_SECONDS"]
    bot_remote_enabled = terminal_online and snapshot.get("onebot_sync_enabled", True)
    online_registration = bool(
        bot_remote_enabled
        and snapshot.get("registration_open", True)
        and online_registration_allowed(snapshot)
    )
    registration_context = index_snapshot_registrations(snapshot)
    players = []
    for contact in contacts:
        context = registration_context.get(contact["registration_id"])
        if context is None:
            continue
        players.append(
            {
                "registration_id": contact["registration_id"],
                "profile_id": contact["player_id"],
                "qq_number": contact["qq_number"],
                "display_id": context["registration"]["display_id"],
                "machine_id": context["machine_id"],
                "machine_stable_id": context["machine_stable_id"],
                "machine_name": context["machine_name"],
                "machine_operational": context["machine_operational"],
                "machine_stop_reason": context["machine_stop_reason"],
                "machine_stop_reason_detail": context[
                    "machine_stop_reason_detail"
                ],
                "playing_started_at": context["playing_started_at"],
                "position": context["position"],
                "position_index": context["position_index"],
                "estimated_wait_minutes": context["estimated_wait_minutes"],
                "estimated_wait_uncertain": context["estimated_wait_uncertain"],
                "co_player_display_ids": [
                    registration["display_id"]
                    for registration in context["position_registrations"]
                    if registration["registration_id"] != contact["registration_id"]
                ]
                + (
                    [context["common_play_preview"]["display_id"]]
                    if context.get("common_play_preview") is not None
                    else []
                ),
                "common_play_preview_display_id": (
                    context["common_play_preview"]["display_id"]
                    if context.get("common_play_preview") is not None
                    else None
                ),
                "preference": context["registration"]["preference"],
                "fixed_pair": context["registration"]["fixed_pair"],
                "fixed_pair_id": context["registration"]["fixed_pair_id"],
                "wait_minutes_if_online_missing": context["registration"].get(
                    "wait_minutes_if_online_missing"
                ),
                "allows_passing": bool(
                    context["registration"].get("allows_passing", False)
                ),
                "passing_over": list(context["registration"].get("passing_over") or []),
                "registration_type": context["registration"]["registration_type"],
                "created_at": context["registration"]["created_at"],
                "online_check_in_started_at": context["registration"][
                    "online_check_in_started_at"
                ],
                "last_played_at": context["registration"]["last_played_at"],
                "deferred_once": context["registration"]["deferred_once"],
                "skips_one_turn": bool(
                    context["registration"].get("skips_one_turn", False)
                ),
                "temporarily_away": context["registration"]["temporarily_away"],
                "temporary_away_skipped_turns": context["registration"][
                    "temporary_away_skipped_turns"
                ],
                "defer_one_round_used": bool(
                    context["registration"].get("defer_one_round_used", False)
                ),
                "online_registration_not_played": bool(
                    context["registration"].get("online_registration_not_played", False)
                ),
                "no_show_count": context["registration"]["no_show_count"],
                "last_no_show_action_was_defer": context["registration"][
                    "last_no_show_action_was_defer"
                ],
                "online_registration_pending_check_in": context["registration"].get(
                    "online_registration_pending_check_in", False
                ),
                "updated_at": contact["updated_at"] * 1000,
            }
        )
    return jsonify(
        {
            "queue_id": snapshot_row["queue_id"],
            "machine_configuration_revision": snapshot.get(
                "machine_configuration_revision", 1
            ),
            "revision": snapshot_row["revision"],
            "received_at": snapshot_row["received_at"] * 1000,
            "registration_open": snapshot.get("registration_open", True),
            "test_data": shows_test_data(snapshot),
            "business_hours": snapshot.get("business_hours")
            or normalize_public_business_hours(None),
            "queue_rules": snapshot.get("queue_rules")
            or normalize_public_queue_rules(None),
            "terminal": {
                "online": terminal_online,
                "last_seen_seconds": last_seen_seconds,
            },
            "players": players,
            "capabilities": {
                "read_players": True,
                # Existing-registration operations remain available while the
                # terminal is online and QQ Bot linkage is enabled.  The
                # registration-open switch only controls creating a new online
                # registration; conflating the two made Bot menus advertise
                # actions that the server would reject (and hide valid leave /
                # absence operations when registration was closed).
                "remote_actions": bot_remote_enabled,
                "online_registration": online_registration,
            },
        }
    )


def read_bot_events():
    qq_number, filter_error = read_private_qq_filter({"after", "limit"})
    if filter_error is not None:
        return filter_error
    source = request.get_json(silent=True) if request.method == "POST" else None
    after_text = str(
        source.get("after", 0) if isinstance(source, dict) else request.args.get("after", "0")
    ).strip()
    limit_text = str(
        source.get("limit", 50) if isinstance(source, dict) else request.args.get("limit", "50")
    ).strip()
    try:
        after = int(after_text)
        limit = int(limit_text)
    except ValueError:
        return jsonify({"ok": False, "error": "after 或 limit 数值无效。"}), 400
    if not 0 <= after <= SQLITE_INTEGER_MAXIMUM or not 1 <= limit <= MAX_LOG_PAGE_SIZE:
        return jsonify({"ok": False, "error": "after 或 limit 数值无效。"}), 400

    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_expired_event_recipients(connection, int(time.time()))
        snapshot_row = connection.execute(
            "SELECT queue_id, revision, payload, device_id "
            "FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            connection.commit()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        queue_storage_id, _ = snapshot_storage_context(snapshot_row, snapshot)
        recipient_rows = connection.execute(
            """
            SELECT event_id, registration_id, profile_id, qq_number
            FROM queue_event_recipient
            WHERE queue_id = ? AND for_bot = 1
            """,
            (queue_storage_id,),
        ).fetchall()
        event_rows = connection.execute(
            """
            SELECT id, event_id, occurred_at, machine_id, machine_stable_id,
                   machine_name, event_type,
                   title, detail, operation_source, notification_categories,
                   registration_ids
            FROM queue_event
            WHERE queue_id = ? AND id > ?
            ORDER BY id ASC
            LIMIT ?
            """,
            (queue_storage_id, after, MAX_STORED_EVENTS_PER_QUEUE),
        ).fetchall()
        connection.commit()

    recipients_by_event: dict[str, list[dict[str, str]]] = {}
    for row in recipient_rows:
        recipients_by_event.setdefault(row["event_id"], []).append(
            {
                "registration_id": row["registration_id"],
                "profile_id": row["profile_id"],
                "qq_number": row["qq_number"],
            }
        )
    events = []
    last_scanned_cursor = after
    has_more = False
    for row in event_rows:
        last_scanned_cursor = row["id"]
        affected_players = recipients_by_event.get(row["event_id"], [])
        if qq_number:
            affected_players = [
                player
                for player in affected_players
                if player["qq_number"] == qq_number
            ]
            if not affected_players:
                continue
        events.append(
            {
                "cursor": row["id"],
                "event_id": row["event_id"],
                "occurred_at": row["occurred_at"],
                "machine_id": row["machine_id"],
                "machine_stable_id": row["machine_stable_id"],
                "machine_name": compact_middle_dots(row["machine_name"]),
                "type": row["event_type"],
                "title": compact_middle_dots(row["title"]),
                "detail": compact_middle_dots(row["detail"]),
                "operation_source": row["operation_source"],
                "notification_categories": stored_event_notification_categories(row),
                "affected_players": affected_players,
            }
        )
        if len(events) == limit:
            has_more = row["id"] < event_rows[-1]["id"]
            last_scanned_cursor = row["id"]
            break

    return jsonify(
        {
            "queue_id": snapshot_row["queue_id"],
            "notification_scope_id": queue_storage_id,
            "revision": snapshot_row["revision"],
            "test_data": shows_test_data(snapshot),
            "events": events,
            "next_cursor": last_scanned_cursor,
            "latest_cursor": event_rows[-1]["id"] if event_rows else after,
            "has_more": has_more,
            "capabilities": {
                "related_event_notifications": True,
                "playing_notifications": True,
                "remote_actions": False,
            },
        }
    )


def read_bot_profiles():
    return read_synced_profiles(allow_qq_filter=True)


def update_bot_identity():
    source = request.get_json(silent=True)
    allowed_fields = {"bot_qq", "bot_version", "website_version"}
    if (
        not isinstance(source, dict)
        or "bot_qq" not in source
        or not set(source) <= allowed_fields
    ):
        return jsonify(
            {
                "ok": False,
                "error": "请求内容必须包含 bot_qq，且不能包含未知字段",
            }
        ), 400
    try:
        bot_qq = read_qq_number(source, "bot_qq")
        bot_version = read_optional_semantic_version(source, "bot_version")
        website_version = read_optional_semantic_version(source, "website_version")
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    now = int(time.time())
    with open_database() as connection:
        connection.execute(
            """
            INSERT INTO service_identity (
                profile_scope_id, bot_qq, bot_version, bot_version_updated_at,
                website_version, website_version_updated_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_scope_id) DO UPDATE SET
                bot_qq = excluded.bot_qq,
                bot_version = excluded.bot_version,
                bot_version_updated_at = excluded.bot_version_updated_at,
                website_version = CASE
                    WHEN excluded.website_version IS NOT NULL THEN excluded.website_version
                    ELSE service_identity.website_version
                END,
                website_version_updated_at = CASE
                    WHEN excluded.website_version IS NOT NULL THEN excluded.website_version_updated_at
                    ELSE service_identity.website_version_updated_at
                END,
                updated_at = excluded.updated_at
            """,
            (
                current_app.config["PROFILE_SCOPE_ID"],
                bot_qq,
                bot_version,
                now if bot_version is not None else None,
                website_version,
                now if website_version is not None else None,
                now,
            ),
        )
        identity = connection.execute(
            """
            SELECT bot_version, bot_version_updated_at,
                   website_version, website_version_updated_at
            FROM service_identity WHERE profile_scope_id = ?
            """,
            (current_app.config["PROFILE_SCOPE_ID"],),
        ).fetchone()
        connection.commit()
    return jsonify(
        {
            "ok": True,
            "bot_qq": bot_qq,
            "bot_version": identity["bot_version"],
            "bot_version_updated_at": optional_epoch_millis(
                identity["bot_version_updated_at"]
            ),
            "website_version": identity["website_version"],
            "website_version_updated_at": optional_epoch_millis(
                identity["website_version_updated_at"]
            ),
            "updated_at": now * 1000,
        }
    )


def profile_restore_rank(profile: sqlite3.Row) -> tuple:
    """
    Of two profiles with one nickname a terminal keeps the one it receives first, so the player's
    own comes first: bound to an account, with a QQ, completed, used last. 2026-12-01: a new
    terminal kept two old profiles without a QQ, and left out the ones with a QQ and an account.
    """
    return (
        not profile["web_account_bound"],
        not profile["qq_number"],
        profile["setup_version"] < 1,
        -(profile["last_used_at"] or 0),
        profile["nickname"],
        profile["profile_id"],
    )


def find_superseded_contactless_profiles(profiles: list[sqlite3.Row]) -> dict[str, str]:
    """
    Old profiles without a QQ, which nobody can register with, whose nickname belongs to exactly
    one profile with a QQ: each with that profile. 2026-12-01: a new terminal had kept such a
    profile and left out the player's own, so that the player could neither register nor log in.
    """
    by_nickname: dict[str, list[sqlite3.Row]] = {}
    for profile in profiles:
        by_nickname.setdefault(profile["nickname"].casefold(), []).append(profile)
    superseded: dict[str, str] = {}
    for same_name in by_nickname.values():
        owners = [
            profile
            for profile in same_name
            if profile["qq_number"]
            and (profile["web_account_bound"] or profile["setup_version"] >= 1)
        ]
        if len(owners) != 1:
            continue
        for profile in same_name:
            if not profile["qq_number"] and not profile["web_account_bound"]:
                superseded[profile["profile_id"]] = owners[0]["profile_id"]
    return superseded


def read_synced_profiles(*, allow_qq_filter: bool):
    if allow_qq_filter:
        qq_number, filter_error = read_private_qq_filter()
        if filter_error is not None:
            return filter_error
    else:
        qq_number = request.args.get("qq", "").strip()
    if qq_number and not allow_qq_filter:
        return jsonify({"ok": False, "error": "终端资料接口不支持 qq 参数。"}), 400

    with open_database() as connection:
        snapshot_row = connection.execute(
            """
            SELECT device_id, queue_id, revision, payload, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None:
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        profile_scope_id = snapshot_storage_context(snapshot_row)[1]
        rows = connection.execute(
            """
            SELECT profile_id, nickname, gender, default_preference, qq_number,
                   usage_count, last_used_at, recent_usage_at, qq_visibility,
                   notification_enabled, notify_queue_changes,
                   notify_playing_position, notify_online_check_in,
                   notify_absence, notify_machine_status,
                   notify_turn, notify_check_in, notify_registration, notify_venue, setup_version,
                   profile_revision, created_at, profile_updated_at,
                   public_player_id, avatar_reference, web_account_bound,
                   terminal_editing_allowed, visited_venues_public,
                   web_profile_revision, paired_machine_queueing_introduced,
                   last_allows_passing, passing_introduced,
                   last_joined_machine, last_joined_at, received_at
            FROM player_profile
            WHERE device_id = ?
            ORDER BY nickname, profile_id
            """,
            (profile_scope_id,),
        ).fetchall()
        current_profile_ids = read_current_player_profile_ids(
            connection, profile_scope_id
        )
        profile_aliases = find_mobile_profile_aliases(
            rows, current_profile_ids=current_profile_ids
        )
        public_player_id_aliases = read_player_public_id_aliases(
            connection, profile_scope_id=profile_scope_id
        )
        canonical_rows = [
            row for row in rows if row["profile_id"] not in profile_aliases
        ]
        if not allow_qq_filter:
            # A terminal may hold an old profile without a QQ in the place of the player's own;
            # it merges what is named here (terminals from 1.0.0 on).
            superseded = find_superseded_contactless_profiles(rows)
            owners = set(superseded.values())
            profile_aliases = {
                source: target
                for source, target in profile_aliases.items()
                if source not in owners and target not in superseded
            } | superseded
            canonical_rows = sorted(
                (row for row in rows if row["profile_id"] not in profile_aliases),
                key=profile_restore_rank,
            )
        if qq_number:
            matching_profile_ids = {
                profile_aliases.get(row["profile_id"], row["profile_id"])
                for row in rows
                if row["qq_number"] == qq_number
            }
            canonical_rows = [
                row
                for row in canonical_rows
                if row["profile_id"] in matching_profile_ids
            ]
        identity = connection.execute(
            """
            SELECT bot_qq FROM service_identity WHERE profile_scope_id = ?
            """,
            (current_app.config["PROFILE_SCOPE_ID"],),
        ).fetchone()

    return jsonify(
        {
            "queue_id": snapshot_row["queue_id"],
            "revision": snapshot_row["revision"],
            "bot_qq": identity["bot_qq"] if identity is not None else None,
            "profile_aliases": profile_aliases,
            "profiles": [
                {
                    "profile_id": row["profile_id"],
                    "public_player_id": row["public_player_id"],
                    "avatar_url": player_avatar_url(row["avatar_reference"]),
                    "public_player_id_aliases": public_player_id_aliases.get(
                        row["profile_id"], []
                    ),
                    "nickname": row["nickname"],
                    "gender": row["gender"],
                    "default_preference": row["default_preference"],
                    "qq_number": row["qq_number"],
                    "usage_count": row["usage_count"],
                    "last_used_at": row["last_used_at"],
                    "recent_usage_at": decode_recent_usage_history(
                        row["recent_usage_at"]
                    ),
                    "qq_visibility": row["qq_visibility"],
                    "notification_enabled": bool(row["notification_enabled"]),
                    "notify_queue_changes": bool(row["notify_queue_changes"]),
                    "notify_playing_position": bool(row["notify_playing_position"]),
                    "notify_online_check_in": bool(row["notify_online_check_in"]),
                    "notify_absence": bool(row["notify_absence"]),
                    "notify_machine_status": bool(row["notify_machine_status"]),
                    # The six above as they are stored, for older terminals and the Bot.
                    **notice_settings(row),
                    "web_account_bound": bool(row["web_account_bound"]),
                    "terminal_editing_allowed": bool(row["terminal_editing_allowed"]),
                    "visited_venues_public": bool(row["visited_venues_public"]),
                    "web_profile_revision": row["web_profile_revision"],
                    "paired_machine_queueing_introduced": bool(
                        row["paired_machine_queueing_introduced"]
                    ),
                    "last_allows_passing": bool(row["last_allows_passing"]),
                    "passing_introduced": bool(row["passing_introduced"]),
                    "last_joined_machine": row["last_joined_machine"],
                    "last_joined_at": row["last_joined_at"],
                    "setup_version": row["setup_version"],
                    "profile_revision": row["profile_revision"],
                    "created_at": row["created_at"],
                    "updated_at": row["profile_updated_at"],
                    "synced_at": row["received_at"] * 1000,
                }
                for row in canonical_rows
            ],
            "capabilities": {
                "profile_updates": allow_qq_filter,
                "terminal_is_source_of_truth": True,
            },
        }
    )


def read_private_qq_filter(allowed_extra_fields: set[str] | None = None):
    if request.method == "GET":
        if "qq" in request.args:
            return None, (
                jsonify({"ok": False, "error": "按 QQ 查询请使用 POST JSON 请求体。"}),
                400,
            )
        return "", None

    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return None, (jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400)
    unknown_fields = set(source) - {"qq"} - (allowed_extra_fields or set())
    if unknown_fields:
        return None, (jsonify({"ok": False, "error": "请求包含不支持的查询字段。"}), 400)
    qq_number = source.get("qq", "")
    if not isinstance(qq_number, str) or (
        qq_number and QQ_NUMBER_PATTERN.fullmatch(qq_number) is None
    ):
        return None, (jsonify({"ok": False, "error": "qq 必须是 5 至 12 位数字。"}), 400)
    return qq_number, None


def read_online_profile():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    if set(source) != {"qq"}:
        return jsonify({"ok": False, "error": "请求包含不支持的查询字段。"}), 400
    try:
        qq_number = read_qq_number(source, "qq")
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    with open_database() as connection:
        snapshot_row = connection.execute(
            "SELECT queue_id, device_id, payload, received_at "
            "FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot_is_online(snapshot_row):
            return jsonify(
                {"ok": False, "error": "现场终端暂时离线，暂不能使用线上登记。"}
            ), 503
        if not snapshot.get("website_remote_enabled", False):
            return jsonify(
                {"ok": False, "error": "现场终端已关闭与服务端同步，暂不能使用线上登记。"}
            ), 503
        if snapshot_in_closing_grace(snapshot):
            return jsonify(
                {"ok": False, "error": "闭店收尾期间不再接收新的排队登记。"}
            ), 409
        if not online_registration_allowed(snapshot):
            return jsonify({"ok": False, "error": "系统规则不允许线上登记。"}), 503
        profile = find_player_profile_by_qq(connection, qq_number)
        if profile is None:
            return jsonify(
                {
                    "ok": False,
                    "code": "PROFILE_NOT_FOUND",
                    "error": (
                        "这个 QQ 尚未绑定玩家资料。请先在现场终端的玩家资料库中"
                        "创建资料并填写 QQ。"
                    ),
                }
            ), 404
        if profile["qq_number"] != qq_number:
            return profile_qq_sync_pending_response()
        queue_storage_id, _ = snapshot_storage_context(snapshot_row, snapshot)
        registrations = find_qq_registration_contexts(
            connection, queue_storage_id, snapshot, qq_number
        )

    terminal_online = snapshot_is_online(snapshot_row)
    return jsonify(
        {
            "queue_id": snapshot_row["queue_id"],
            "machine_configuration_revision": snapshot.get(
                "machine_configuration_revision", 1
            ),
            "profile": {
                **serialize_player_profile(profile),
                # The machine the profile joined last, as a machine of the current configuration:
                # the website's 确认加入排队 selects it again, as the terminal and the phone page
                # do (serialize_mobile_profile). Null without a record, or when that machine is no
                # longer configured.
                "last_joined_machine_id": machine_ids_by_stable_id(snapshot).get(
                    profile["last_joined_machine"] or ""
                ),
                # When it joined there (milliseconds), for 上次加入 on the player card; null with
                # the machine.
                "last_joined_at": profile["last_joined_at"]
                if machine_ids_by_stable_id(snapshot).get(profile["last_joined_machine"] or "")
                else None,
            },
            "existing_registration": serialize_registration_context(registrations[0])
            if registrations
            else None,
            "registration_open": snapshot.get("registration_open", True),
            "business_hours": snapshot.get("business_hours")
            or normalize_public_business_hours(None),
            "terminal": {"online": terminal_online},
            "machine_groups": snapshot.get("machine_groups")
            or [{"id": DEFAULT_MACHINE_GROUP_ID, "name": "分组 1"}],
            "default_machine_group_id": snapshot.get(
                "default_machine_group_id", DEFAULT_MACHINE_GROUP_ID
            ),
            "machines": [
                serialize_remote_machine(machine_id, machine)
                for machine_id, machine in snapshot.get("machines", {}).items()
            ],
            "capabilities": {
                "online_registration": bool(
                    terminal_online
                    and snapshot.get("website_remote_enabled", False)
                    and online_registration_allowed(snapshot)
                ),
                "terminal_is_source_of_truth": True,
            },
        }
    )


def create_website_join_command():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    allowed_fields = {
        "request_id",
        "qq",
        "machine_id",
        "preference",
        "also_queues_at_paired_machine",
        "allows_passing",
        "expected_queue_id",
        "expected_machine_configuration_revision",
        "expected_machine_stable_id",
    }
    # No remember_preference (将本次选择保存为默认游玩偏好): anyone may join for a QQ number, but a
    # profile's default preference is not theirs to change, and it is refused rather than
    # ignored (maintainer, 2026-11-28: “忽略不好吧，干脆把这一行去掉都没事”). The phone page,
    # used on site, keeps it.
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的线上登记字段"}), 400
    normalized = dict(source)
    normalized["actor_qq"] = normalized.pop("qq", None)
    normalized["operation"] = "JOIN_QUEUE"
    # The online join needs no account; the player app sends its token anyway, and a valid one
    # marks the command as the app's for the log (移动端).
    operation_client = None
    if player_session_bearer_token() is not None:
        with open_database() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = current_player_account_session(connection)
            connection.commit()
        if current is not None:
            operation_client = current[0]["client"]
    return create_queue_operation_command(normalized, "WEBSITE_REMOTE", operation_client=operation_client)


def create_bot_queue_operation_command():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    allowed_fields = {
        "request_id",
        "actor_qq",
        "operation",
        "machine_id",
        "target_machine_id",
        "preference",
        "also_queues_at_paired_machine",
        "allows_passing",
        "expected_queue_id",
        "expected_registration_id",
        "expected_machine_id",
        "expected_position",
        "expected_fixed_pair_id",
        "expected_absence_status",
        "expected_temporary_away_skipped_turns",
        "expected_pending_check_in",
        "expected_machine_configuration_revision",
        "expected_machine_stable_id",
        "expected_target_machine_stable_id",
    }
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的排队操作字段"}), 400
    return create_queue_operation_command(source, "QQ_BOT")


def create_management_terminal_queue_action():
    """Queue an action from the management app using the on-site terminal model.

    The complete machine position snapshot is checked here and checked again by the
    terminal before the shared queue engine applies the action.
    """
    source = request.get_json(silent=True)
    allowed_fields = {
        "request_id",
        "expected_queue_id",
        "expected_queue_revision",
        "expected_management_policy_revision",
        "expected_machine_configuration_revision",
        "action",
        "machine_id",
        "expected_machine_stable_id",
        "expected_playing_registration_ids",
        "expected_waiting_positions",
        "registration_ids",
        "profile_id",
        "friend_profile_id",
        "display_id",
        "preference",
        "target_machine_id",
        "expected_target_machine_stable_id",
        "source_position_index",
        "destination_position_index",
        "desired_waiting_positions",
        "desired_registration_order",
        "no_show_resolution",
        "also_queues_at_paired_machine",
        "start_next_when_playing_becomes_empty",
        "advance_when_playing_empty",
        "reason",
    }
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的终端队列操作字段。"}), 400

    def read_registration_ids(key: str, *, required: bool = False) -> list[str]:
        value = source.get(key)
        if value is None and not required:
            return []
        if not isinstance(value, list) or len(value) > MAX_REGISTRATIONS_PER_MACHINE:
            raise ValidationError(f"{key} 必须是登记编号数组。")
        result: list[str] = []
        for item in value:
            if not isinstance(item, str) or PUBLIC_ID_PATTERN.fullmatch(item) is None:
                raise ValidationError(f"{key} 中包含无效登记编号。")
            if item in result:
                raise ValidationError(f"{key} 中不能有重复登记编号。")
            result.append(item)
        return result

    def read_position_groups(key: str, *, required: bool = False) -> list[list[str]] | None:
        value = source.get(key)
        if value is None and not required:
            return None
        if not isinstance(value, list) or len(value) > MAX_REGISTRATIONS_PER_MACHINE:
            raise ValidationError(f"{key} 必须是等待位置数组。")
        groups: list[list[str]] = []
        seen: set[str] = set()
        for group in value:
            if not isinstance(group, list) or not 1 <= len(group) <= 2:
                raise ValidationError(f"{key} 中的每个等待位置必须包含一至两份登记。")
            normalized: list[str] = []
            for item in group:
                if not isinstance(item, str) or PUBLIC_ID_PATTERN.fullmatch(item) is None:
                    raise ValidationError(f"{key} 中包含无效登记编号。")
                if item in seen:
                    raise ValidationError(f"{key} 中不能有重复登记编号。")
                seen.add(item)
                normalized.append(item)
            groups.append(normalized)
        return groups

    def optional_uuid(key: str) -> str | None:
        if key not in source or source.get(key) in (None, ""):
            return None
        try:
            return str(UUID(read_string(source, key, maximum_length=36)))
        except ValueError as error:
            raise ValidationError(f"{key} 无效。") from error

    try:
        command_id = read_uuid(source, "request_id")
        expected_queue_id = read_uuid(source, "expected_queue_id")
        expected_queue_revision = read_integer(
            source, "expected_queue_revision", minimum=1, maximum=2**63 - 1
        )
        expected_policy_revision = (
            read_integer(
                source,
                "expected_management_policy_revision",
                minimum=0,
                maximum=2**63 - 1,
            )
            if "expected_management_policy_revision" in source
            else None
        )
        expected_machine_revision = read_integer(
            source,
            "expected_machine_configuration_revision",
            minimum=1,
            maximum=2**63 - 1,
        )
        action = read_choice(source, "action", MANAGEMENT_QUEUE_ACTIONS)
        machine_id = read_optional_machine_id(source, "machine_id")
        if machine_id is None:
            raise ValidationError("machine_id 不能为空。")
        machine_stable_id = read_machine_internal_id(
            source, "expected_machine_stable_id"
        )
        expected_playing = read_registration_ids(
            "expected_playing_registration_ids", required=True
        )
        if len(expected_playing) > 2:
            raise ValidationError("游玩位置最多只能包含两份登记。")
        expected_waiting = read_position_groups("expected_waiting_positions", required=True)
        assert expected_waiting is not None
        registration_ids = read_registration_ids("registration_ids")
        profile_id = optional_uuid("profile_id")
        friend_profile_id = optional_uuid("friend_profile_id")
        display_id = read_optional_string(source, "display_id", maximum_length=18)
        preference = read_optional_choice(source, "preference", PREFERENCES)
        target_machine_id = read_optional_machine_id(source, "target_machine_id")
        target_machine_stable_id = (
            read_machine_internal_id(source, "expected_target_machine_stable_id")
            if "expected_target_machine_stable_id" in source
            else None
        )
        source_position_index = (
            read_integer(source, "source_position_index", minimum=0, maximum=19)
            if "source_position_index" in source
            else None
        )
        destination_position_index = (
            read_integer(source, "destination_position_index", minimum=0, maximum=19)
            if "destination_position_index" in source
            else None
        )
        desired_waiting = read_position_groups("desired_waiting_positions")
        desired_registration_order = (
            read_registration_ids("desired_registration_order", required=True)
            if "desired_registration_order" in source
            else None
        )
        no_show_resolution = read_optional_choice(
            source, "no_show_resolution", NO_SHOW_RESOLUTIONS
        )
        also_queues_at_paired_machine = (
            read_boolean(source, "also_queues_at_paired_machine")
            if "also_queues_at_paired_machine" in source
            else None
        )
        start_next = (
            read_boolean(source, "start_next_when_playing_becomes_empty")
            if "start_next_when_playing_becomes_empty" in source
            else True
        )
        advance_when_empty = (
            read_boolean(source, "advance_when_playing_empty")
            if "advance_when_playing_empty" in source
            else False
        )
        reason = read_optional_string(source, "reason", maximum_length=200) or (
            "管理端执行现场终端队列操作"
        )

        machine_only_actions = {
            "FINISH_ROUND",
            "END_ROUND_ONLY",
            "REMOVE_CURRENT_ROUND_AND_START_NEXT",
            "ENTER_PLAYING_POSITION",
            "RESTART_PLAYING_TIMER",
            "RESTART_PENDING_CHECK_IN_TIMERS",
            "RESTART_MACHINE_TIMERS",
        }
        single_registration_actions = {
            "MOVE_WAITING_REGISTRATION_INTO_CURRENT_ROUND",
            "DEFER_ONE_ROUND",
            "CANCEL_DEFER_ONE_ROUND",
            "SKIP_ONE_TURN",
            "CANCEL_SKIP_ONE_TURN",
            "TEMPORARILY_LEAVE",
            "CANCEL_TEMPORARY_LEAVE",
            "CHANGE_PREFERENCE",
            "RENAME_REGISTRATION",
            "CLAIM_WITH_PLAYER_PROFILE",
            "CHECK_IN",
            "SET_PAIRED_MACHINE_QUEUEING",
        }
        if action in machine_only_actions and registration_ids:
            raise ValidationError("这项机台操作不接受登记编号。")
        if action in single_registration_actions and len(registration_ids) != 1:
            raise ValidationError("这项操作必须指定一份登记。")
        if action in {
            "RETURN_PLAYING_TO_WAITING_FRONT",
            "ADVANCE_TO_WAITING_POSITION",
            "MARK_NO_SHOW",
            "REMOVE_REGISTRATIONS",
            "TRANSFER_REGISTRATIONS",
        } and not registration_ids:
            raise ValidationError("这项操作必须指定至少一份登记。")
        if action in {"CREATE_FIXED_PAIR", "RELEASE_FIXED_PAIR"} and len(registration_ids) != 2:
            raise ValidationError("这项操作必须指定两份登记。")
        if action == "CREATE_FIXED_PAIR_WITH_REGISTRATION" and (
            len(registration_ids) != 1 or (friend_profile_id is None and not display_id)
        ):
            raise ValidationError("请指定原登记以及朋友的玩家资料或临时名称。")
        if action == "ADD_TEMPORARY_REGISTRATION" and (
            registration_ids or not display_id or profile_id is not None
        ):
            raise ValidationError("创建临时登记需要填写名称且不能指定现有登记。")
        if action == "ADD_PROFILE_REGISTRATION" and (
            registration_ids or profile_id is None
        ):
            raise ValidationError("创建玩家登记必须选择玩家资料。")
        if action == "CHANGE_PREFERENCE" and preference is None:
            raise ValidationError("请选择本次游玩偏好。")
        if action == "RENAME_REGISTRATION" and not display_id:
            raise ValidationError("请输入新的登记名称。")
        if action == "CLAIM_WITH_PLAYER_PROFILE" and profile_id is None:
            raise ValidationError("请选择要关联的玩家资料。")
        if action == "MARK_NO_SHOW" and no_show_resolution is None:
            raise ValidationError("请选择未到场处理方式。")
        if action == "SET_PAIRED_MACHINE_QUEUEING":
            if also_queues_at_paired_machine is None:
                raise ValidationError("请选择是否允许系统在两台机台之间安排登记。")
        elif action != "ADD_PROFILE_REGISTRATION" and also_queues_at_paired_machine is not None:
            raise ValidationError("这项操作不接受 also_queues_at_paired_machine。")
        if action == "MOVE_WAITING_POSITION" and (
            source_position_index is None
            or destination_position_index is None
            or source_position_index == destination_position_index
        ):
            raise ValidationError("请选择不同的原等待位置和目标等待位置。")
        if action == "REPLACE_WAITING_POSITIONS" and desired_waiting is None:
            raise ValidationError("请提交新的等待位置顺序。")
        if action == "REPLACE_REGISTRATION_ORDER" and desired_registration_order is None:
            raise ValidationError("请提交新的登记顺序。")
        if action == "TRANSFER_REGISTRATIONS" and (
            target_machine_id is None
            or target_machine_id == machine_id
            or target_machine_stable_id is None
        ):
            raise ValidationError("请选择不同的目标机台并提交稳定身份。")
        if action != "TRANSFER_REGISTRATIONS" and (
            target_machine_id is not None or target_machine_stable_id is not None
        ):
            raise ValidationError("只有转至其他机台可以指定目标机台。")
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    request_identity = {
        "operation_source": "MANAGEMENT_APP",
        "action": action,
        "queue_id": expected_queue_id,
        "queue_revision": expected_queue_revision,
        "expected_management_policy_revision": expected_policy_revision,
        "machine_configuration_revision": expected_machine_revision,
        "machine_id": machine_id,
        "machine_stable_id": machine_stable_id,
        "expected_playing_registration_ids": expected_playing,
        "expected_waiting_positions": expected_waiting,
        "registration_ids": registration_ids,
        "profile_id": profile_id,
        "friend_profile_id": friend_profile_id,
        "display_id": display_id,
        "preference": preference,
        "target_machine_id": target_machine_id,
        "target_machine_stable_id": target_machine_stable_id,
        "source_position_index": source_position_index,
        "destination_position_index": destination_position_index,
        "desired_waiting_positions": desired_waiting,
        "desired_registration_order": desired_registration_order,
        "no_show_resolution": no_show_resolution,
        "start_next_when_playing_becomes_empty": start_next,
        "advance_when_playing_empty": advance_when_empty,
        "reason": reason,
    }
    # Added only when present, so that requests from before the feature keep their identity.
    if also_queues_at_paired_machine is not None:
        request_identity["also_queues_at_paired_machine"] = also_queues_at_paired_machine

    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        existing_command = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        if existing_command is not None:
            existing_payload = json.loads(existing_command["payload"])
            if (
                existing_command["command_type"] != MANAGEMENT_QUEUE_ACTION_COMMAND
                or existing_payload.get("_request") != request_identity
            ):
                connection.rollback()
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            connection.commit()
            return jsonify(serialize_command(existing_command)), 200

        snapshot_row = connection.execute(
            """
            SELECT queue_id, device_id, revision, payload, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场终端暂时离线，暂不能操作队列。"}), 503
        snapshot = json.loads(snapshot_row["payload"])
        if (
            snapshot_row["queue_id"] != expected_queue_id
            or snapshot_row["revision"] != expected_queue_revision
            or snapshot.get("machine_configuration_revision", 1) != expected_machine_revision
            or (
                expected_policy_revision is not None
                and int(snapshot.get("management_policy_revision", 0))
                != expected_policy_revision
            )
        ):
            connection.rollback()
            return jsonify(
                {"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场队列或机台配置已经更新，请刷新后重试。"}
            ), 409
        machine = snapshot.get("machines", {}).get(machine_id)
        if not isinstance(machine, dict):
            connection.rollback()
            return jsonify({"ok": False, "error": "目标机台不存在。"}), 409
        current_stable_id = machine.get("stable_id") or default_machine_stable_id(machine_id)
        if current_stable_id != machine_stable_id:
            connection.rollback()
            return jsonify(
                {"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "目标机台已经变化，请刷新后重试。"}
            ), 409
        current_playing = [
            registration["registration_id"] for registration in machine.get("playing", [])
        ]
        current_waiting = [
            [
                registration["registration_id"]
                for registration in position.get("registrations", [])
            ]
            for position in machine.get("waiting_positions", [])
        ]
        if current_playing != expected_playing or current_waiting != expected_waiting:
            connection.rollback()
            return jsonify(
                {"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场队列位置已经变化，请刷新后重试。"}
            ), 409
        current_registration_ids = set(current_playing)
        current_registration_ids.update(
            registration_id for position in current_waiting for registration_id in position
        )
        if any(registration_id not in current_registration_ids for registration_id in registration_ids):
            connection.rollback()
            return jsonify({"ok": False, "error": "所选登记已经不在目标机台。"}), 409
        if action in PLAYING_POSITION_REFUSALS and any(
            registration_id in current_playing for registration_id in registration_ids
        ):
            connection.rollback()
            return jsonify(
                {"ok": False, "error": PLAYING_POSITION_REFUSALS[action]}
            ), 409
        if also_queues_at_paired_machine is not None and machine.get("paired_machine_id") is None:
            # Only a terminal that knows the feature reports a paired machine, so this also
            # keeps the command away from terminals that could not execute it.
            connection.rollback()
            return jsonify(
                {"ok": False, "error": "系统规则不允许自动在两台机台之间安排登记。"}
            ), 409
        if desired_waiting is not None:
            current_groups = sorted(tuple(sorted(position)) for position in current_waiting)
            desired_groups = sorted(tuple(sorted(position)) for position in desired_waiting)
            if current_groups != desired_groups:
                connection.rollback()
                return jsonify({"ok": False, "error": "新的顺序必须完整保留每个等待位置。"}), 409
        if desired_registration_order is not None:
            current_order = current_playing + [item for position in current_waiting for item in position]
            if (
                desired_registration_order[: len(current_playing)] != current_playing
                or len(desired_registration_order) != len(current_order)
                or set(desired_registration_order) != set(current_order)
            ):
                connection.rollback()
                return jsonify({"ok": False, "error": "新的登记顺序与当前队列不一致。"}), 409
        if target_machine_id is not None:
            target_machine = snapshot.get("machines", {}).get(target_machine_id)
            if not isinstance(target_machine, dict):
                connection.rollback()
                return jsonify({"ok": False, "error": "目标机台不存在。"}), 409
            current_target_stable_id = target_machine.get("stable_id") or default_machine_stable_id(
                target_machine_id
            )
            if current_target_stable_id != target_machine_stable_id:
                connection.rollback()
                return jsonify(
                    {"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "要转入的机台已经变化，请刷新后重试。"}
                ), 409

        pending = connection.execute(
            """
            SELECT 1 FROM terminal_command
            WHERE status = 'PENDING' AND device_id = ?
              AND command_type = ?
              AND json_extract(payload, '$.machine_id') = ?
            LIMIT 1
            """,
            (snapshot_row["device_id"], MANAGEMENT_QUEUE_ACTION_COMMAND, machine_id),
        ).fetchone()
        if pending is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "这台机台已有管理操作正在等待终端处理。"}), 409
        # terminal_command_one_pending_profile allows one pending command of a type per
        # profile. The check above is per machine, so the same profile submitted for another
        # machine has to be refused here; it used to fail on the index.
        if profile_id is not None and connection.execute(
            """
            SELECT 1 FROM terminal_command
            WHERE status = 'PENDING' AND device_id = ?
              AND command_type = ?
              AND json_extract(payload, '$.profile_id') = ?
            LIMIT 1
            """,
            (snapshot_row["device_id"], MANAGEMENT_QUEUE_ACTION_COMMAND, profile_id),
        ).fetchone() is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "这名玩家已有一项操作正在等待终端处理。"}), 409

        queue_storage_id, _ = snapshot_storage_context(snapshot_row, snapshot)
        payload = {
            "_queue_storage_id": queue_storage_id,
            "operation_source": "MANAGEMENT_APP",
            "queue_id": expected_queue_id,
            "queue_revision": expected_queue_revision,
            "expected_management_policy_revision": expected_policy_revision,
            "machine_configuration_revision": expected_machine_revision,
            "action": action,
            "machine_id": machine_id,
            "machine_stable_id": current_stable_id,
            "expected_playing_registration_ids": expected_playing,
            "expected_waiting_positions": expected_waiting,
            "registration_ids": registration_ids,
            "start_next_when_playing_becomes_empty": start_next,
            "advance_when_playing_empty": advance_when_empty,
            "management_reason": reason,
            "management_actor_id": "management-app",
            "_request": request_identity,
        }
        optional_payload = {
            "profile_id": profile_id,
            "friend_profile_id": friend_profile_id,
            "display_id": display_id,
            "preference": preference,
            "target_machine_id": target_machine_id,
            "target_machine_stable_id": target_machine_stable_id,
            "source_position_index": source_position_index,
            "destination_position_index": destination_position_index,
            "desired_waiting_positions": desired_waiting,
            "desired_registration_order": desired_registration_order,
            "no_show_resolution": no_show_resolution,
            "also_queues_at_paired_machine": also_queues_at_paired_machine,
        }
        payload.update({key: value for key, value in optional_payload.items() if value is not None})
        connection.execute(
            """
            INSERT INTO terminal_command
                (command_id, device_id, command_type, payload, status, created_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                command_id,
                snapshot_row["device_id"],
                MANAGEMENT_QUEUE_ACTION_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def create_management_queue_operation_command():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    allowed_fields = {
        "request_id",
        "profile_id",
        "operation",
        "machine_id",
        "target_machine_id",
        "preference",
        "also_queues_at_paired_machine",
        "allows_passing",
        "expected_queue_id",
        "expected_registration_id",
        "expected_machine_id",
        "expected_position",
        "expected_fixed_pair_id",
        "expected_absence_status",
        "expected_temporary_away_skipped_turns",
        "expected_pending_check_in",
        "expected_machine_configuration_revision",
        "expected_machine_stable_id",
        "expected_target_machine_stable_id",
        "reason",
    }
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的管理队列字段。"}), 400
    try:
        profile_id = None
        if "profile_id" in source and source.get("profile_id") not in (None, ""):
            profile_id = str(UUID(read_string(source, "profile_id", maximum_length=36)))
        operation = read_choice(
            source,
            "operation",
            {
                "DEFER_ONE_ROUND",
                "CANCEL_DEFER_ONE_ROUND",
                "SKIP_ONE_TURN",
                "CANCEL_SKIP_ONE_TURN",
                "TEMPORARILY_LEAVE",
                "CANCEL_TEMPORARY_LEAVE",
                "TRANSFER_MACHINE",
                "CHANGE_PLAY_PREFERENCE",
                "LEAVE_QUEUE",
                "SET_PAIRED_MACHINE_QUEUEING",
                "SET_ALLOWS_PASSING",
            },
        )
    except (ValidationError, ValueError) as error:
        detail = str(error) if isinstance(error, ValidationError) else "玩家资料编号无效。"
        return jsonify({"ok": False, "error": detail}), 400
    normalized = dict(source)
    normalized["operation"] = operation
    normalized["actor_qq"] = ""
    normalized.pop("profile_id", None)
    normalized.pop("reason", None)
    return create_queue_operation_command(
        normalized,
        "MANAGEMENT_APP",
        actor_profile_id=profile_id,
    )


def create_management_queue_reorder_command():
    """Create an idempotent management-only waiting-order command.

    The server validates the complete order against the latest terminal snapshot,
    while the terminal remains the final authority and rechecks the same order
    before applying ``ReplaceOrder``.
    """
    source = request.get_json(silent=True)
    allowed_fields = {
        "request_id",
        "expected_queue_id",
        "machine_id",
        "expected_machine_stable_id",
        "expected_machine_configuration_revision",
        "expected_registration_order",
        "registration_order",
        "reason",
    }
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的队列重排字段。"}), 400

    def read_order(key: str) -> list[str]:
        value = source.get(key)
        if not isinstance(value, list) or len(value) > MAX_REGISTRATIONS_PER_MACHINE:
            raise ValidationError(f"{key} 必须是登记编号数组。")
        result: list[str] = []
        for item in value:
            if not isinstance(item, str) or PUBLIC_ID_PATTERN.fullmatch(item) is None:
                raise ValidationError(f"{key} 中包含无效登记编号。")
            if item in result:
                raise ValidationError(f"{key} 中不能有重复登记编号。")
            result.append(item)
        return result

    try:
        command_id = read_uuid(source, "request_id")
        expected_queue_id = read_uuid(source, "expected_queue_id")
        machine_id = read_optional_machine_id(source, "machine_id")
        if machine_id is None:
            raise ValidationError("machine_id 不能为空。")
        expected_machine_stable_id = (
            read_machine_internal_id(source, "expected_machine_stable_id")
            if "expected_machine_stable_id" in source
            else None
        )
        expected_revision = read_integer(
            source,
            "expected_machine_configuration_revision",
            minimum=1,
            maximum=2**63 - 1,
        )
        expected_order = read_order("expected_registration_order")
        desired_order = read_order("registration_order")
        if set(expected_order) != set(desired_order):
            raise ValidationError("新的登记顺序必须包含当前机台的全部登记。")
        reason = read_optional_string(source, "reason", maximum_length=200) or (
            "管理端调整等待顺序"
        )
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    request_identity = {
        "operation_source": "MANAGEMENT_APP",
        "operation": "REORDER_QUEUE",
        "queue_id": expected_queue_id,
        "machine_id": machine_id,
        "expected_machine_stable_id": expected_machine_stable_id,
        "expected_machine_configuration_revision": expected_revision,
        "expected_registration_order": expected_order,
        "registration_order": desired_order,
        "reason": reason,
    }

    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        existing_command = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        if existing_command is not None:
            existing_payload = json.loads(existing_command["payload"])
            if (
                existing_command["command_type"] != QUEUE_OPERATION_COMMAND
                or existing_payload.get("_request") != request_identity
            ):
                connection.rollback()
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            connection.commit()
            return jsonify(serialize_command(existing_command)), 200

        snapshot_row = connection.execute(
            """
            SELECT queue_id, device_id, payload, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场终端暂时离线，暂不能调整队列。"}), 503
        if snapshot_row["queue_id"] != expected_queue_id:
            connection.rollback()
            return jsonify(
                {"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场队列已经更新，请刷新后重试。"}
            ), 409
        snapshot = json.loads(snapshot_row["payload"])
        current_revision = snapshot.get("machine_configuration_revision", 1)
        if current_revision != expected_revision:
            connection.rollback()
            return jsonify(
                {"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场机台配置已经更新，请刷新后重试。"}
            ), 409
        machine = snapshot.get("machines", {}).get(machine_id)
        if not isinstance(machine, dict):
            connection.rollback()
            return jsonify({"ok": False, "error": "目标机台不存在。"}), 409
        current_stable_id = machine.get("stable_id") or default_machine_stable_id(machine_id)
        if expected_machine_stable_id is not None and expected_machine_stable_id != current_stable_id:
            connection.rollback()
            return jsonify(
                {"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "目标机台已经变化，请刷新后重试。"}
            ), 409
        if not machine.get("operational", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "目标机台已停止使用。"}), 409

        current_order = [
            registration["registration_id"]
            for registration in machine.get("playing", [])
        ]
        current_order.extend(
            registration["registration_id"]
            for waiting_position in machine.get("waiting_positions", [])
            for registration in waiting_position.get("registrations", [])
        )
        if current_order != expected_order:
            connection.rollback()
            return jsonify(
                {"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场队列已经更新，请刷新后重试。"}
            ), 409
        playing_count = len(machine.get("playing", []))
        if desired_order[:playing_count] != current_order[:playing_count]:
            connection.rollback()
            return jsonify({"ok": False, "error": "当前游玩位置不能调整顺序。"}), 409
        if desired_order == expected_order:
            connection.rollback()
            return jsonify({"ok": False, "error": "新的顺序与当前顺序相同。"}), 409

        pending = connection.execute(
            """
            SELECT 1 FROM terminal_command
            WHERE status = 'PENDING' AND device_id = ?
              AND command_type = ?
              AND json_extract(payload, '$.operation') = 'REORDER_QUEUE'
              AND json_extract(payload, '$.machine_id') = ?
            LIMIT 1
            """,
            (snapshot_row["device_id"], QUEUE_OPERATION_COMMAND, machine_id),
        ).fetchone()
        if pending is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "这台机台已有顺序调整正在等待终端处理。"}), 409

        queue_storage_id, _ = snapshot_storage_context(snapshot_row, snapshot)
        payload = {
            "_queue_storage_id": queue_storage_id,
            "queue_id": snapshot_row["queue_id"],
            "machine_configuration_revision": expected_revision,
            "operation": "REORDER_QUEUE",
            "operation_source": "MANAGEMENT_APP",
            "machine_id": machine_id,
            "machine_stable_id": current_stable_id,
            "expected_registration_order": expected_order,
            "registration_order": desired_order,
            "management_reason": reason,
            "management_actor_id": "management-app",
            "_request": request_identity,
        }
        connection.execute(
            """
            INSERT INTO terminal_command
                (command_id, device_id, command_type, payload, status, created_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                command_id,
                snapshot_row["device_id"],
                QUEUE_OPERATION_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


MANAGEMENT_CAPABILITIES = {
    "QUEUE_READ_ALL": True,
    "QUEUE_EDIT_ALL": True,
    "QUEUE_REORDER": True,
    "REGISTRATION_CONTROL": True,
    "MACHINE_STATUS_EDIT": True,
    "MACHINE_CONFIGURATION_EDIT": True,
    "BUSINESS_HOURS_EDIT": True,
    "COMMON_PLAY_PREVIEW_EDIT": True,
    "PROFILE_READ_PRIVATE": True,
    "PROFILE_EDIT_ALL": True,
    "PROFILE_DELETE": True,
    "PROFILE_RESET_PASSWORD": True,
    "TERMINAL_POLICY_EDIT": True,
    "AUDIT_READ": True,
}


def create_management_terminal_policy_command():
    source = request.get_json(silent=True)
    allowed_fields = {
        "request_id",
        "expected_queue_id",
        "expected_policy_revision",
        "management_app_bound",
        "allow_online_registration",
        "allow_defer_one_round",
        "allow_temporary_leave",
        "onebot_sync_enabled",
        "reason",
    }
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的终端策略字段。"}), 400
    try:
        request_id = read_uuid(source, "request_id")
        expected_queue_id = read_uuid(source, "expected_queue_id")
        expected_revision = read_integer(
            source,
            "expected_policy_revision",
            minimum=0,
            maximum=2**63 - 2,
        )
        management_app_bound = read_boolean(source, "management_app_bound")
        allow_online_registration = read_boolean(source, "allow_online_registration")
        allow_defer_one_round = read_boolean(source, "allow_defer_one_round")
        allow_temporary_leave = read_boolean(source, "allow_temporary_leave")
        onebot_sync_enabled = read_boolean(source, "onebot_sync_enabled")
        reason = read_optional_string(source, "reason", maximum_length=200) or (
            "管理端更新接管的设置"
        )
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    request_identity = {
        "operation_source": "MANAGEMENT_APP",
        "queue_id": expected_queue_id,
        "expected_policy_revision": expected_revision,
        "management_app_bound": management_app_bound,
        "allow_online_registration": allow_online_registration,
        "allow_defer_one_round": allow_defer_one_round,
        "allow_temporary_leave": allow_temporary_leave,
        "onebot_sync_enabled": onebot_sync_enabled,
        "reason": reason,
    }
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        existing_command = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (request_id,)
        ).fetchone()
        if existing_command is not None:
            existing_payload = json.loads(existing_command["payload"])
            if (
                existing_command["command_type"] != TERMINAL_POLICY_COMMAND
                or existing_payload.get("_request") != request_identity
            ):
                connection.rollback()
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            connection.commit()
            return jsonify(serialize_command(existing_command)), 200

        snapshot_row = connection.execute(
            "SELECT queue_id, device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场终端暂时离线，暂不能更新由管理端接管的设置。"}), 503
        if expected_queue_id != snapshot_row["queue_id"]:
            connection.rollback()
            return jsonify(
                {"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场队列已经更新，请刷新后重试。"}
            ), 409
        if not snapshot.get("management_policy_supported", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "当前现场终端不支持管理端接管设置。"}), 409
        current_revision = int(snapshot.get("management_policy_revision", 0))
        if expected_revision != current_revision:
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "TERMINAL_POLICY_CONTEXT_CHANGED",
                    "error": "由管理端接管的设置已经更新，请刷新后再提交。",
                }
            ), 409
        pending = connection.execute(
            """
            SELECT 1 FROM terminal_command
            WHERE device_id = ? AND status = 'PENDING'
              AND command_type = ?
            LIMIT 1
            """,
            (snapshot_row["device_id"], TERMINAL_POLICY_COMMAND),
        ).fetchone()
        if pending is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "由管理端接管的设置已有修改正在等待处理。"}), 409

        payload = {
            "queue_id": snapshot_row["queue_id"],
            "expected_policy_revision": current_revision,
            "next_policy_revision": current_revision + 1,
            "management_app_bound": management_app_bound,
            "allow_online_registration": allow_online_registration,
            "allow_defer_one_round": allow_defer_one_round,
            "allow_temporary_leave": allow_temporary_leave,
            "onebot_sync_enabled": onebot_sync_enabled,
            "operation_source": "MANAGEMENT_APP",
            "reason": reason,
            "_request": request_identity,
        }
        connection.execute(
            """
            INSERT INTO terminal_command
                (command_id, device_id, command_type, payload, status, created_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                request_id,
                snapshot_row["device_id"],
                TERMINAL_POLICY_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (request_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def normalize_management_machine_settings(
    source: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]], str]:
    machines_source = source.get("machines")
    if not isinstance(machines_source, dict):
        raise ValidationError("machines 必须是对象。")
    configured_machine_ids = list(MACHINE_NAMES)[: len(machines_source)]
    if (
        not 1 <= len(machines_source) <= MAX_MACHINE_COUNT
        or set(machines_source) != set(configured_machine_ids)
    ):
        raise ValidationError("机台必须按 A 至 J 的顺序连续配置 1 至 10 台。")
    groups, default_group_id = normalize_machine_groups(
        source,
        configured_machine_ids=configured_machine_ids,
        schema_version=PUBLIC_SCHEMA_VERSION,
    )
    valid_group_ids = {group["id"] for group in groups}
    machines: dict[str, dict[str, Any]] = {}
    for machine_id in configured_machine_ids:
        item = machines_source[machine_id]
        if not isinstance(item, dict) or set(item) != {
            "stable_id", "group_id", "remark", "configuration"
        }:
            raise ValidationError(f"机台 {machine_id} 的设置字段不完整。")
        stable_id = read_machine_internal_id(item, "stable_id")
        group_id = read_machine_internal_id(item, "group_id")
        if group_id not in valid_group_ids:
            raise ValidationError(f"机台 {machine_id} 引用了不存在的机台分组。")
        remark = read_string(
            item,
            "remark",
            maximum_length=MAX_MACHINE_REMARK_CHARACTERS,
        )
        if not remark.isprintable():
            raise ValidationError(f"机台 {machine_id} 的备注内容无效。")
        configuration = normalize_machine_configuration(
            machine_id,
            item,
            name=f"{remark}·机台 {machine_id}",
            schema_version=PUBLIC_SCHEMA_VERSION,
        )
        machines[machine_id] = {
            "stable_id": stable_id,
            "group_id": group_id,
            "remark": configuration["remark"],
            "configuration": {
                key: value
                for key, value in configuration.items()
                if key != "remark"
            },
        }
    stable_ids = [machine["stable_id"] for machine in machines.values()]
    if len(stable_ids) != len(set(stable_ids)):
        raise ValidationError("机台稳定标识不能重复。")
    if {machine["group_id"] for machine in machines.values()} != valid_group_ids:
        raise ValidationError("每个机台分组都必须至少包含一台机台。")
    return machines, groups, default_group_id


def machine_settings_are_risk_sensitive(
    current_machines: dict[str, Any], desired_machines: dict[str, Any]
) -> bool:
    if list(current_machines) != list(desired_machines):
        return True
    for machine_id, desired in desired_machines.items():
        current = current_machines.get(machine_id)
        if not isinstance(current, dict):
            return True
        if current.get("stable_id") != desired["stable_id"]:
            return True
        current_configuration = current.get("configuration") or {}
        desired_configuration = desired["configuration"]
        for field in ("capacity", "solo_round_minutes", "shared_round_minutes"):
            if current_configuration.get(field) != desired_configuration.get(field):
                return True
    return False


def create_management_terminal_settings_command():
    source = request.get_json(silent=True)
    allowed_fields = {
        "request_id",
        "expected_queue_id",
        "expected_settings_revision",
        "expected_policy_revision",
        "expected_machine_configuration_revision",
        "expected_registration_open",
        "show_common_play_preview",
        "business_hours",
        "machine_groups",
        "default_machine_group_id",
        "machines",
        "paired_machine_queue_settings",
        "reason",
    }
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的终端设置字段。"}), 400
    try:
        request_id = read_uuid(source, "request_id")
        expected_queue_id = read_uuid(source, "expected_queue_id")
        expected_settings_revision = read_integer(
            source, "expected_settings_revision", minimum=0, maximum=2**63 - 2
        )
        expected_policy_revision = read_integer(
            source, "expected_policy_revision", minimum=0, maximum=2**63 - 1
        )
        expected_machine_revision = read_integer(
            source,
            "expected_machine_configuration_revision",
            minimum=1,
            maximum=2**63 - 1,
        )
        expected_registration_open = read_boolean(source, "expected_registration_open")
        show_common_play_preview = read_boolean(source, "show_common_play_preview")
        business_hours = normalize_venue_business_hours(source.get("business_hours"))
        machines, machine_groups, default_group_id = (
            normalize_management_machine_settings(source)
        )
        # Optional: a management app older than the feature does not send it, and the terminal
        # then keeps its own setting. The pairs are checked against the machines as they will
        # be after this command, which may change machines and capacities at the same time.
        paired_machine_queue_settings = (
            normalize_paired_machine_queue_settings(
                source["paired_machine_queue_settings"],
                {
                    machine["stable_id"]: machine["configuration"]["capacity"]
                    for machine in machines.values()
                },
            )
            if source.get("paired_machine_queue_settings") is not None
            else None
        )
        reason = read_optional_string(source, "reason", maximum_length=200) or (
            "管理端更新终端设置"
        )
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    request_identity = {
        "operation_source": "MANAGEMENT_APP",
        "queue_id": expected_queue_id,
        "expected_settings_revision": expected_settings_revision,
        "expected_policy_revision": expected_policy_revision,
        "expected_machine_configuration_revision": expected_machine_revision,
        "expected_registration_open": expected_registration_open,
        "show_common_play_preview": show_common_play_preview,
        "business_hours": business_hours,
        "machine_groups": machine_groups,
        "default_machine_group_id": default_group_id,
        "machines": machines,
        "reason": reason,
    }
    # Added only when present, so that requests from before the feature keep their identity.
    if paired_machine_queue_settings is not None:
        request_identity["paired_machine_queue_settings"] = paired_machine_queue_settings
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        existing = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (request_id,)
        ).fetchone()
        if existing is not None:
            payload = json.loads(existing["payload"])
            if (
                existing["command_type"] != TERMINAL_SETTINGS_COMMAND
                or payload.get("_request") != request_identity
            ):
                connection.rollback()
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            connection.commit()
            return jsonify(serialize_command(existing)), 200

        snapshot_row = connection.execute(
            "SELECT queue_id, device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场终端暂时离线，暂不能更新设置。"}), 503
        if not snapshot.get("management_settings_supported", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "当前现场终端不支持远程设置。"}), 409
        if not snapshot.get("management_app_bound", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "请先绑定并接管现场终端设置。"}), 409
        if (
            paired_machine_queue_settings is not None
            and snapshot.get("paired_machine_queue_settings") is None
        ):
            connection.rollback()
            return jsonify(
                {"ok": False, "error": "当前现场终端不支持远程修改一对机台的设置。"}
            ), 409
        if expected_queue_id != snapshot_row["queue_id"]:
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场队列已经更新，请刷新后再提交。"}), 409
        current_settings_revision = int(snapshot.get("management_settings_revision", 0))
        if expected_settings_revision != current_settings_revision:
            connection.rollback()
            return jsonify({"ok": False, "code": "TERMINAL_SETTINGS_CONTEXT_CHANGED", "error": "终端设置已经更新，请刷新后再提交。"}), 409
        current_policy_revision = int(snapshot.get("management_policy_revision", 0))
        if expected_policy_revision != current_policy_revision:
            connection.rollback()
            return jsonify({"ok": False, "code": "TERMINAL_POLICY_CONTEXT_CHANGED", "error": "由管理端接管的设置已经更新，请刷新后重试。"}), 409
        current_machine_revision = int(snapshot.get("machine_configuration_revision", 1))
        if expected_machine_revision != current_machine_revision:
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场机台配置已经更新，请刷新后再提交。"}), 409
        current_registration_open = bool(
            snapshot.get(
                "registration_control_open",
                snapshot.get("registration_open", True),
            )
        )
        if expected_registration_open != current_registration_open:
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "登记排队状态已经更新，请刷新后再提交。"}), 409
        current_machines = snapshot.get("machines") or {}
        risk_sensitive = machine_settings_are_risk_sensitive(current_machines, machines)
        if risk_sensitive and current_registration_open:
            connection.rollback()
            return jsonify({"ok": False, "error": "请先关闭登记排队，再修改机台数量、游玩容量或计划游玩时间。"}), 409
        current_stable_ids = {
            machine.get("stable_id"): machine
            for machine in current_machines.values()
            if isinstance(machine, dict)
        }
        desired_stable_ids = {machine["stable_id"] for machine in machines.values()}
        blocked_removed = [
            machine
            for stable_id, machine in current_stable_ids.items()
            if stable_id not in desired_stable_ids
            and (
                int(machine.get("registration_count", 0)) > 0
                or not bool(machine.get("operational", False))
            )
        ]
        if blocked_removed:
            connection.rollback()
            return jsonify({"ok": False, "error": "请先清空并恢复要删除的机台，再减少机台数量。"}), 409
        pending = connection.execute(
            "SELECT 1 FROM terminal_command WHERE device_id = ? AND status = 'PENDING' AND command_type = ? LIMIT 1",
            (snapshot_row["device_id"], TERMINAL_SETTINGS_COMMAND),
        ).fetchone()
        if pending is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "终端已有设置修改正在等待处理。"}), 409
        payload = {
            **request_identity,
            "next_settings_revision": current_settings_revision + 1,
            "_request": request_identity,
        }
        connection.execute(
            "INSERT INTO terminal_command (command_id, device_id, command_type, payload, status, created_at) VALUES (?, ?, ?, ?, 'PENDING', ?)",
            (
                request_id,
                snapshot_row["device_id"],
                TERMINAL_SETTINGS_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (request_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def snapshot_registration_ids(snapshot: dict[str, Any]) -> list[str]:
    return sorted(
        registration["registration_id"]
        for machine in (snapshot.get("machines") or {}).values()
        for registration in all_machine_registrations(machine)
    )


def create_management_registration_availability_command():
    source = request.get_json(silent=True)
    allowed_fields = {
        "request_id",
        "expected_queue_id",
        "expected_queue_revision",
        "expected_management_policy_revision",
        "expected_machine_configuration_revision",
        "expected_registration_open",
        "registration_open",
        "expected_registration_ids",
        "confirm_clear_queue",
        "reason",
    }
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的登记开关字段。"}), 400
    try:
        request_id = read_uuid(source, "request_id")
        expected_queue_id = read_uuid(source, "expected_queue_id")
        expected_queue_revision = read_integer(
            source, "expected_queue_revision", minimum=1, maximum=2**63 - 1
        )
        expected_policy_revision = (
            read_integer(
                source,
                "expected_management_policy_revision",
                minimum=0,
                maximum=2**63 - 1,
            )
            if "expected_management_policy_revision" in source
            else None
        )
        expected_machine_revision = read_integer(
            source,
            "expected_machine_configuration_revision",
            minimum=1,
            maximum=2**63 - 1,
        )
        expected_registration_open = read_boolean(source, "expected_registration_open")
        registration_open = read_boolean(source, "registration_open")
        registration_ids_source = source.get("expected_registration_ids")
        if not isinstance(registration_ids_source, list) or len(registration_ids_source) > (
            MAX_REGISTRATIONS_PER_MACHINE * MAX_MACHINE_COUNT
        ):
            raise ValidationError("expected_registration_ids 必须是有效的登记编号数组。")
        expected_registration_ids = sorted(
            read_public_id({"registration_id": value}, "registration_id")
            for value in registration_ids_source
        )
        if len(expected_registration_ids) != len(set(expected_registration_ids)):
            raise ValidationError("expected_registration_ids 不能包含重复编号。")
        confirm_clear_queue = read_boolean(source, "confirm_clear_queue")
        reason = read_optional_string(source, "reason", maximum_length=200) or (
            "管理端开启登记排队" if registration_open else "管理端关闭登记排队"
        )
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    if expected_registration_open == registration_open:
        return jsonify({"ok": False, "error": "登记排队状态没有变化。"}), 400
    if not registration_open and not confirm_clear_queue:
        return jsonify({"ok": False, "error": "关闭登记前必须确认清空当前全部队列。"}), 400
    if registration_open and confirm_clear_queue:
        return jsonify({"ok": False, "error": "开启登记不需要清空确认。"}), 400

    request_identity = {
        "operation_source": "MANAGEMENT_APP",
        "queue_id": expected_queue_id,
        "expected_queue_revision": expected_queue_revision,
        "expected_management_policy_revision": expected_policy_revision,
        "expected_machine_configuration_revision": expected_machine_revision,
        "expected_registration_open": expected_registration_open,
        "registration_open": registration_open,
        "expected_registration_ids": expected_registration_ids,
        "confirm_clear_queue": confirm_clear_queue,
        "reason": reason,
    }

    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        existing = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (request_id,)
        ).fetchone()
        if existing is not None:
            payload = json.loads(existing["payload"])
            if (
                existing["command_type"] != REGISTRATION_AVAILABILITY_COMMAND
                or payload.get("_request") != request_identity
            ):
                connection.rollback()
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            connection.commit()
            return jsonify(serialize_command(existing)), 200
        snapshot_row = connection.execute(
            "SELECT queue_id, revision, device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场终端暂时离线，暂不能开启或关闭登记排队。"}), 503
        if not snapshot.get("management_settings_supported", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "当前现场终端不支持远程登记开关。"}), 409
        if not snapshot.get("management_app_bound", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "请先绑定并接管现场终端设置。"}), 409
        if expected_queue_id != snapshot_row["queue_id"] or expected_queue_revision != snapshot_row["revision"]:
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场队列已经更新，请刷新后再提交。"}), 409
        if expected_machine_revision != int(snapshot.get("machine_configuration_revision", 1)):
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场机台配置已经更新，请刷新后再提交。"}), 409
        if (
            expected_policy_revision is not None
            and expected_policy_revision
            != int(snapshot.get("management_policy_revision", 0))
        ):
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "由管理端接管的设置已经更新，请刷新后再提交。"}), 409
        if expected_registration_open != bool(
            snapshot.get(
                "registration_control_open",
                snapshot.get("registration_open", True),
            )
        ):
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "登记排队状态已经更新，请刷新后再提交。"}), 409
        if expected_registration_ids != snapshot_registration_ids(snapshot):
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "当前队列登记已经更新，请刷新后再提交。"}), 409
        if registration_open and expected_registration_ids:
            connection.rollback()
            return jsonify({"ok": False, "error": "关闭状态下仍有队列登记，请先在现场确认并清空。"}), 409
        pending = connection.execute(
            "SELECT 1 FROM terminal_command WHERE device_id = ? AND status = 'PENDING' AND command_type = ? LIMIT 1",
            (snapshot_row["device_id"], REGISTRATION_AVAILABILITY_COMMAND),
        ).fetchone()
        if pending is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "已有开启或关闭登记排队的操作正在等待终端处理。"}), 409
        payload = {**request_identity, "_request": request_identity}
        connection.execute(
            "INSERT INTO terminal_command (command_id, device_id, command_type, payload, status, created_at) VALUES (?, ?, ?, ?, 'PENDING', ?)",
            (
                request_id,
                snapshot_row["device_id"],
                REGISTRATION_AVAILABILITY_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (request_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def create_management_machine_status_command():
    source = request.get_json(silent=True)
    allowed_fields = {
        "request_id",
        "expected_queue_id",
        "expected_management_policy_revision",
        "expected_machine_configuration_revision",
        "machine_id",
        "expected_machine_stable_id",
        "expected_operational",
        "operational",
        "stop_reason",
        "stop_reason_detail",
        "reason",
    }
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的机台状态字段。"}), 400
    try:
        request_id = read_uuid(source, "request_id")
        expected_queue_id = read_uuid(source, "expected_queue_id")
        expected_policy_revision = (
            read_integer(
                source,
                "expected_management_policy_revision",
                minimum=0,
                maximum=2**63 - 1,
            )
            if "expected_management_policy_revision" in source
            else None
        )
        expected_machine_revision = read_integer(
            source,
            "expected_machine_configuration_revision",
            minimum=1,
            maximum=2**63 - 1,
        )
        machine_id = read_optional_machine_id(source, "machine_id")
        machine_stable_id = read_machine_internal_id(source, "expected_machine_stable_id")
        expected_operational = read_boolean(source, "expected_operational")
        operational = read_boolean(source, "operational")
        stop_reason = read_optional_choice(source, "stop_reason", STOP_REASONS)
        stop_reason_detail = read_optional_string(
            source, "stop_reason_detail", MAX_STOP_REASON_DETAIL_CHARACTERS
        )
        reason = read_optional_string(source, "reason", maximum_length=200) or (
            "管理端恢复机台" if operational else "管理端停止机台"
        )
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    if machine_id is None:
        return jsonify({"ok": False, "error": "machine_id 不能为空。"}), 400
    if expected_operational == operational:
        return jsonify({"ok": False, "error": "机台状态没有变化。"}), 400
    if operational and (stop_reason is not None or stop_reason_detail is not None):
        return jsonify({"ok": False, "error": "恢复机台时不能填写停止原因。"}), 400
    if not operational and stop_reason is None:
        return jsonify({"ok": False, "error": "停止机台时必须选择原因。"}), 400
    if stop_reason != "OTHER" and stop_reason_detail is not None:
        return jsonify({"ok": False, "error": "只有选择其他原因时可以填写补充说明。"}), 400
    if stop_reason == "OTHER" and stop_reason_detail is None:
        return jsonify({"ok": False, "error": "选择其他原因时，请填写补充说明。"}), 400
    request_identity = {
        "operation_source": "MANAGEMENT_APP",
        "queue_id": expected_queue_id,
        "expected_management_policy_revision": expected_policy_revision,
        "expected_machine_configuration_revision": expected_machine_revision,
        "machine_id": machine_id,
        "machine_stable_id": machine_stable_id,
        "expected_operational": expected_operational,
        "operational": operational,
        "stop_reason": stop_reason,
        "stop_reason_detail": stop_reason_detail,
        "reason": reason,
    }
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        existing = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (request_id,)
        ).fetchone()
        if existing is not None:
            payload = json.loads(existing["payload"])
            if (
                existing["command_type"] != MACHINE_STATUS_COMMAND
                or payload.get("_request") != request_identity
            ):
                connection.rollback()
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            connection.commit()
            return jsonify(serialize_command(existing)), 200
        snapshot_row = connection.execute(
            "SELECT queue_id, device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场终端暂时离线，不能修改机台状态。"}), 503
        if not snapshot.get("management_settings_supported", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "当前现场终端不支持远程机台控制。"}), 409
        if not snapshot.get("management_app_bound", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "请先绑定并接管现场终端设置。"}), 409
        if expected_queue_id != snapshot_row["queue_id"]:
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场队列已经更新，请刷新后再提交。"}), 409
        if expected_machine_revision != int(snapshot.get("machine_configuration_revision", 1)):
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "现场机台配置已经更新，请刷新后再提交。"}), 409
        if (
            expected_policy_revision is not None
            and expected_policy_revision
            != int(snapshot.get("management_policy_revision", 0))
        ):
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "由管理端接管的设置已经更新，请刷新后再提交。"}), 409
        machine = (snapshot.get("machines") or {}).get(machine_id)
        if not isinstance(machine, dict) or machine.get("stable_id") != machine_stable_id:
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "目标机台已经更新，请刷新后再提交。"}), 409
        if bool(machine.get("operational", False)) != expected_operational:
            connection.rollback()
            return jsonify({"ok": False, "code": "QUEUE_CONTEXT_CHANGED", "error": "机台状态已经更新，请刷新后再提交。"}), 409
        pending = connection.execute(
            "SELECT 1 FROM terminal_command WHERE device_id = ? AND status = 'PENDING' AND command_type = ? AND json_extract(payload, '$.machine_id') = ? LIMIT 1",
            (snapshot_row["device_id"], MACHINE_STATUS_COMMAND, machine_id),
        ).fetchone()
        if pending is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "这台机台已有状态修改正在等待终端处理。"}), 409
        payload = {**request_identity, "_request": request_identity}
        connection.execute(
            "INSERT INTO terminal_command (command_id, device_id, command_type, payload, status, created_at) VALUES (?, ?, ?, ?, 'PENDING', ?)",
            (
                request_id,
                snapshot_row["device_id"],
                MACHINE_STATUS_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (request_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def read_management_overview():
    with open_database() as connection:
        snapshot_row = connection.execute(
            """
            SELECT queue_id, revision, payload, device_id, venue_id, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None:
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        venue = read_active_venue(connection)
        queue_storage_id, profile_scope_id = snapshot_storage_context(
            snapshot_row, snapshot
        )
        terminal = connection.execute(
            """
            SELECT terminal_id, display_name, role, last_seen_at
            FROM registered_terminal
            WHERE terminal_id = ? AND venue_id = ?
            """,
            (snapshot_row["device_id"], venue["venue_id"]),
        ).fetchone()
        profile_rows = connection.execute(
            "SELECT * FROM player_profile WHERE device_id = ? "
            "ORDER BY nickname COLLATE NOCASE, profile_id",
            (profile_scope_id,),
        ).fetchall()
        profile_by_id = {row["profile_id"]: row for row in profile_rows}
        contact_rows = connection.execute(
            """
            SELECT contact.registration_id, contact.player_id,
                   COALESCE(profile.qq_number, contact.qq_number) AS qq_number
            FROM queue_private_contact AS contact
            LEFT JOIN player_profile AS profile
              ON profile.device_id = ? AND profile.profile_id = contact.player_id
            WHERE contact.queue_id = ?
            """,
            (profile_scope_id, queue_storage_id),
        ).fetchall()

    contact_by_registration_id = {
        row["registration_id"]: row for row in contact_rows
    }

    def serialize_registration(
        registration: dict[str, Any],
        *,
        position: str,
        waiting_position: int | None,
    ) -> dict[str, Any]:
        contact = contact_by_registration_id.get(registration["registration_id"])
        profile_id = contact["player_id"] if contact is not None else None
        profile = profile_by_id.get(profile_id) if profile_id else None
        return {
            "registration_id": registration["registration_id"],
            "display_id": registration["display_id"],
            "profile_id": profile_id,
            "qq_number": contact["qq_number"] if contact is not None else None,
            "preference": registration.get("preference", "SOLO"),
            "registration_type": registration.get("registration_type", "TEMPORARY"),
            "position": position,
            "waiting_position": waiting_position,
            "created_at": registration.get("created_at"),
            "last_played_at": registration.get("last_played_at"),
            "online_registration_pending_check_in": bool(
                registration.get("online_registration_pending_check_in", False)
            ),
            "online_check_in_started_at": registration.get(
                "online_check_in_started_at"
            ),
            "deferred_once": bool(registration.get("deferred_once", False)),
            "skips_one_turn": bool(registration.get("skips_one_turn", False)),
            "temporarily_away": bool(registration.get("temporarily_away", False)),
            "temporary_away_skipped_turns": registration.get(
                "temporary_away_skipped_turns", 0
            ),
            "defer_one_round_used": bool(
                registration.get("defer_one_round_used", False)
            ),
            "online_registration_not_played": bool(
                registration.get("online_registration_not_played", False)
            ),
            "fixed_pair": bool(registration.get("fixed_pair", False)),
            "fixed_pair_id": registration.get("fixed_pair_id"),
            "also_queues_at_paired_machine": bool(
                registration.get("also_queues_at_paired_machine", False)
            ),
            "skips_paired_machine_this_round": bool(
                registration.get("skips_paired_machine_this_round", False)
            ),
            "paired_arrangement_announced": bool(
                registration.get("paired_arrangement_announced", False)
            ),
            "paired_arrangement_not_before": registration.get(
                "paired_arrangement_not_before"
            ),
            "allows_passing": bool(registration.get("allows_passing", False)),
            "passing_over": list(registration.get("passing_over") or []),
            "profile_nickname": profile["nickname"] if profile is not None else None,
        }

    machines = []
    for machine_id, machine in snapshot.get("machines", {}).items():
        playing = [
            serialize_registration(registration, position="PLAYING", waiting_position=None)
            for registration in machine.get("playing", [])
        ]
        waiting_positions = []
        for waiting_position in machine.get("waiting_positions", []):
            waiting_positions.append(
                {
                    "index": waiting_position["index"],
                    "estimated_wait_minutes": waiting_position.get(
                        "estimated_wait_minutes"
                    ),
                    "estimated_wait_uncertain": bool(
                        waiting_position.get("estimated_wait_uncertain", False)
                        and waiting_position.get("estimated_wait_minutes") is not None
                    ),
                    # Snapshots stored before it existed leave it out.
                    "estimated_wait_upper_minutes": waiting_position.get(
                        "estimated_wait_upper_minutes"
                    ),
                    "common_play_preview": waiting_position.get("common_play_preview"),
                    "registrations": [
                        serialize_registration(
                            registration,
                            position="WAITING",
                            waiting_position=waiting_position["index"],
                        )
                        for registration in waiting_position.get("registrations", [])
                    ],
                }
            )
        machines.append(
            {
                "id": machine_id,
                "stable_id": machine.get("stable_id")
                or default_machine_stable_id(machine_id),
                "group_id": machine.get("group_id") or DEFAULT_MACHINE_GROUP_ID,
                "name": machine.get("name", MACHINE_NAMES.get(machine_id, machine_id)),
                "operational": bool(machine.get("operational", False)),
                "stop_reason": machine.get("stop_reason"),
                "stop_reason_detail": machine.get("stop_reason_detail"),
                "playing_started_at": machine.get("playing_started_at"),
                "registration_count": machine.get("registration_count", 0),
                "playing": playing,
                "waiting_positions": waiting_positions,
                "configuration": machine.get("configuration")
                or default_machine_configuration(machine),
                "paired_machine_id": machine.get("paired_machine_id"),
            }
        )

    terminal_payload = snapshot.get("terminal")
    terminal_payload = terminal_payload if isinstance(terminal_payload, dict) else {}
    terminal_name = (
        terminal_payload.get("name")
        or (terminal["display_name"] if terminal is not None else None)
    )
    terminal_last_seen_at = snapshot_row["received_at"]
    terminal_online = snapshot_is_online(snapshot_row)
    testing = active_test_session()
    return jsonify(
        {
            "ok": True,
            "venue": serialize_venue(venue),
            # The management app shows the venue's own data also while a test is shown to the players.
            "test_session": (
                {
                    "started_at": testing["started_at"] * 1000,
                    "this_terminal": testing["device_id"] == snapshot_row["device_id"],
                }
                if testing is not None
                else None
            ),
            "terminal": {
                "id": snapshot_row["device_id"],
                "name": terminal_name,
                "role": terminal["role"] if terminal is not None else "AUTHORITATIVE",
                "online": terminal_online,
                "last_seen_at": terminal_last_seen_at * 1000,
            },
            "queue": {
                "queue_id": snapshot_row["queue_id"],
                "revision": snapshot_row["revision"],
                "machine_configuration_revision": snapshot.get(
                    "machine_configuration_revision", 1
                ),
                "received_at": snapshot_row["received_at"] * 1000,
                "registration_open": bool(
                    snapshot.get(
                        "registration_control_open",
                        snapshot.get("registration_open", True),
                    )
                ),
                "queue_rules": snapshot.get("queue_rules") or {},
                "terminal_policy": {
                    "supported": bool(snapshot.get("management_policy_supported", False)),
                    "management_app_bound": bool(
                        snapshot.get("management_app_bound", False)
                    ),
                    "revision": int(snapshot.get("management_policy_revision", 0)),
                    **(
                        snapshot.get("management_policy")
                        if isinstance(snapshot.get("management_policy"), dict)
                        else {
                            "allow_online_registration": bool(
                                (snapshot.get("queue_rules") or {}).get(
                                    "allow_online_registration", True
                                )
                            ),
                            "allow_defer_one_round": bool(
                                (snapshot.get("queue_rules") or {}).get(
                                    "allow_defer_one_round", True
                                )
                            ),
                            "allow_temporary_leave": bool(
                                (snapshot.get("queue_rules") or {}).get(
                                    "allow_temporary_leave", True
                                )
                            ),
                            "onebot_sync_enabled": bool(
                                snapshot.get("onebot_sync_enabled", True)
                            ),
                        }
                    ),
                },
                "terminal_settings": {
                    "supported": bool(
                        snapshot.get("management_settings_supported", False)
                    ),
                    "revision": int(snapshot.get("management_settings_revision", 0)),
                    "show_common_play_preview": bool(
                        snapshot.get("show_common_play_preview", True)
                    ),
                    "business_hours": (
                        snapshot.get("business_hours_settings")
                        if isinstance(snapshot.get("business_hours_settings"), dict)
                        else read_stored_venue_business_hours(venue)
                    ),
                    "machine_groups": snapshot.get("machine_groups") or [
                        {"id": DEFAULT_MACHINE_GROUP_ID, "name": "分组 1"}
                    ],
                    "default_machine_group_id": snapshot.get(
                        "default_machine_group_id", DEFAULT_MACHINE_GROUP_ID
                    ),
                    # Null when the terminal does not offer this setting to the management app.
                    "paired_machine_queue_settings": snapshot.get(
                        "paired_machine_queue_settings"
                    ),
                },
                "machines": machines,
            },
            "profiles": [serialize_player_profile(profile) for profile in profile_rows],
            "capabilities": {
                **MANAGEMENT_CAPABILITIES,
                "TERMINAL_POLICY_EDIT": bool(
                    snapshot.get("management_policy_supported", False)
                ),
                "REGISTRATION_CONTROL": bool(
                    snapshot.get("management_settings_supported", False)
                ),
                "MACHINE_STATUS_EDIT": bool(
                    snapshot.get("management_settings_supported", False)
                ),
                "MACHINE_CONFIGURATION_EDIT": bool(
                    snapshot.get("management_settings_supported", False)
                ),
                "BUSINESS_HOURS_EDIT": bool(
                    snapshot.get("management_settings_supported", False)
                ),
                "COMMON_PLAY_PREVIEW_EDIT": bool(
                    snapshot.get("management_settings_supported", False)
                ),
                "PAIRED_MACHINE_QUEUE_EDIT": bool(
                    snapshot.get("management_settings_supported", False)
                    and snapshot.get("paired_machine_queue_settings") is not None
                ),
            },
        }
    )


def create_management_queue_command():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    allowed_fields = {
        "request_id",
        "operation",
        "registration_id",
        "expected_queue_id",
        "expected_machine_id",
        "expected_position",
        "expected_pending_check_in",
        "expected_machine_configuration_revision",
        "reason",
    }
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的管理命令字段。"}), 400
    try:
        command_id = read_uuid(source, "request_id")
        operation = read_choice(source, "operation", {"CHECK_IN"})
        registration_id = read_public_id(source, "registration_id")
        expected_queue_id = read_uuid(source, "expected_queue_id")
        expected_machine_id = read_optional_machine_id(source, "expected_machine_id")
        expected_position = read_choice(source, "expected_position", {"WAITING"})
        expected_pending_check_in = read_boolean(source, "expected_pending_check_in")
        expected_machine_configuration_revision = read_integer(
            source,
            "expected_machine_configuration_revision",
            minimum=1,
            maximum=2**63 - 1,
        )
        reason = read_optional_string(source, "reason", maximum_length=200) or (
            "管理端立即签到"
        )
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    if expected_machine_id is None:
        return jsonify({"ok": False, "error": "expected_machine_id 不能为空。"}), 400
    if not expected_pending_check_in:
        return jsonify(
            {"ok": False, "error": "立即签到只能用于待签到的线上登记。"}
        ), 400

    request_identity = {
        "operation_source": "MANAGEMENT_APP",
        "operation": operation,
        "registration_id": registration_id,
        "expected_queue_id": expected_queue_id,
        "expected_machine_id": expected_machine_id,
        "expected_position": expected_position,
        "expected_pending_check_in": expected_pending_check_in,
        "expected_machine_configuration_revision": (
            expected_machine_configuration_revision
        ),
        "reason": reason,
    }

    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        existing_command = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        if existing_command is not None:
            existing_payload = json.loads(existing_command["payload"])
            if (
                existing_command["command_type"] != QUEUE_OPERATION_COMMAND
                or existing_payload.get("_request") != request_identity
            ):
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            connection.commit()
            return jsonify(serialize_command(existing_command)), 200

        snapshot_row = connection.execute(
            """
            SELECT queue_id, device_id, payload, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None:
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot_is_online(snapshot_row):
            return jsonify({"ok": False, "error": "现场终端暂时离线，暂不能立即签到。"}), 503
        if expected_queue_id != snapshot_row["queue_id"]:
            return jsonify(
                {
                    "ok": False,
                    "code": "QUEUE_CONTEXT_CHANGED",
                    "error": "现场队列已经更新，请刷新后重试。",
                }
            ), 409
        current_revision = snapshot.get("machine_configuration_revision", 1)
        if expected_machine_configuration_revision != current_revision:
            return jsonify(
                {
                    "ok": False,
                    "code": "QUEUE_CONTEXT_CHANGED",
                    "error": "现场机台配置已经更新，请刷新后重试。",
                }
            ), 409
        machine = snapshot.get("machines", {}).get(expected_machine_id)
        if not isinstance(machine, dict):
            return jsonify({"ok": False, "error": "目标机台不存在。"}), 409
        if not machine.get("operational", False):
            return jsonify({"ok": False, "error": "目标机台已停止使用。"}), 409
        contexts = index_snapshot_registrations(snapshot)
        context = contexts.get(registration_id)
        if context is None:
            return jsonify({"ok": False, "error": "目标登记已经不在当前队列中。"}), 409
        registration = context["registration"]
        if context["machine_id"] != expected_machine_id or context["position"] != "WAITING":
            return jsonify(
                {"ok": False, "error": "登记所在机台或位置已经变化，请刷新后重试。"}
            ), 409
        if not registration.get("online_registration_pending_check_in", False):
            return jsonify({"ok": False, "error": "这份登记已经完成现场签到。"}), 409

        queue_storage_id, profile_scope_id = snapshot_storage_context(
            snapshot_row, snapshot
        )
        contact = connection.execute(
            """
            SELECT contact.player_id,
                   COALESCE(profile.qq_number, contact.qq_number) AS qq_number
            FROM queue_private_contact AS contact
            LEFT JOIN player_profile AS profile
              ON profile.device_id = ? AND profile.profile_id = contact.player_id
            WHERE contact.queue_id = ? AND contact.registration_id = ?
            """,
            (profile_scope_id, queue_storage_id, registration_id),
        ).fetchone()
        if contact is None:
            return jsonify({"ok": False, "error": "这份登记没有关联玩家资料。"}), 409
        profile = connection.execute(
            "SELECT * FROM player_profile WHERE device_id = ? AND profile_id = ?",
            (profile_scope_id, contact["player_id"]),
        ).fetchone()
        if profile is None or not profile["qq_number"]:
            return jsonify({"ok": False, "error": "玩家资料尚未完成 QQ 关联。"}), 409

        # By profile as well: the join that created this registration names the profile but
        # no registration, and may still be waiting for the terminal's result when the
        # snapshot already shows the registration. terminal_command_one_pending_profile
        # allows one pending command of a type per profile; this used to fail on it.
        pending = connection.execute(
            """
            SELECT 1 FROM terminal_command
            WHERE status = 'PENDING' AND device_id = ?
              AND command_type = ?
              AND (
                  json_extract(payload, '$.registration_id') = ?
                  OR json_extract(payload, '$.profile_id') = ?
              )
            LIMIT 1
            """,
            (
                snapshot_row["device_id"],
                QUEUE_OPERATION_COMMAND,
                registration_id,
                profile["profile_id"],
            ),
        ).fetchone()
        if pending is not None:
            return jsonify({"ok": False, "error": "这份登记已有一项操作正在等待终端处理。"}), 409

        absence_status = registration_absence_status(registration)
        payload = {
            "_queue_storage_id": queue_storage_id,
            "queue_id": snapshot_row["queue_id"],
            "machine_configuration_revision": current_revision,
            "profile_id": profile["profile_id"],
            "actor_qq": profile["qq_number"],
            "operation": operation,
            "operation_source": "MANAGEMENT_APP",
            "registration_id": registration_id,
            "machine_id": expected_machine_id,
            "machine_stable_id": machine.get("stable_id")
            or default_machine_stable_id(expected_machine_id),
            "expected_position": expected_position,
            "expected_fixed_pair_id": registration.get("fixed_pair_id"),
            "expected_absence_status": absence_status,
            "expected_temporary_away_skipped_turns": registration.get(
                "temporary_away_skipped_turns", 0
            ),
            "expected_pending_check_in": True,
            "management_reason": reason,
            "management_actor_id": "management-app",
            "_request": request_identity,
        }
        connection.execute(
            """
            INSERT INTO terminal_command
                (command_id, device_id, command_type, payload, status, created_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                command_id,
                snapshot_row["device_id"],
                QUEUE_OPERATION_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def read_management_command(command_id: str):
    try:
        command_id = str(UUID(command_id))
    except ValueError:
        return jsonify({"ok": False, "error": "命令编号无效。"}), 400
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        expire_pending_commands(connection, int(time.time()))
        row = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        connection.commit()
    if row is None:
        return jsonify({"ok": False, "error": "没有找到这条命令。"}), 404
    payload = json.loads(row["payload"])
    if payload.get("operation_source") != "MANAGEMENT_APP":
        return jsonify({"ok": False, "error": "没有找到这条管理命令。"}), 404
    return jsonify(serialize_command(row))


def recently_applied_join_waiting_for_snapshot(
    connection: sqlite3.Connection,
    *,
    device_id: str,
    queue_storage_id: str,
    actor_qq: str,
    profile_id: str,
    snapshot_received_at: int,
    now: int,
) -> bool:
    row = connection.execute(
        """
        SELECT 1 FROM terminal_command
        WHERE status = 'APPLIED' AND device_id = ?
          AND completed_at IS NOT NULL AND completed_at > ?
          AND completed_at >= ?
          AND (
              (command_type = ? AND json_extract(payload, '$.operation') = 'JOIN_QUEUE')
              OR command_type = ?
          )
          AND COALESCE(
              json_extract(payload, '$._queue_storage_id'),
              CASE WHEN command_type = ?
                   THEN json_extract(payload, '$.queue_id') END
          ) = ?
          AND (
              json_extract(payload, '$.actor_qq') = ?
              OR json_extract(payload, '$.profile_id') = ?
              OR json_extract(payload, '$.profile.profile_id') = ?
          )
        LIMIT 1
        """,
        (
            device_id,
            now - APPLIED_JOIN_SYNC_GUARD_SECONDS,
            snapshot_received_at,
            QUEUE_OPERATION_COMMAND,
            MOBILE_REGISTRATION_COMMAND,
            QUEUE_OPERATION_COMMAND,
            queue_storage_id,
            actor_qq,
            profile_id,
            profile_id,
        ),
    ).fetchone()
    return row is not None


def player_join_syncing_response():
    return jsonify(
        {
            "ok": False,
            "code": "PLAYER_OPERATION_SYNCING",
            "error": "上一次提交的登记已由现场终端保存，正在同步最新队列，请稍后查看。",
        }
    ), 409


def create_queue_operation_command(
    source: dict[str, Any],
    operation_source: str,
    *,
    actor_profile_id: str | None = None,
    operation_client: str | None = None,
):
    try:
        command_id = read_uuid(source, "request_id")
        actor_qq = (
            (read_optional_string(source, "actor_qq", maximum_length=12) or "")
            if operation_source == "MANAGEMENT_APP"
            else read_qq_number(source, "actor_qq")
        )
        operation = read_choice(source, "operation", QUEUE_OPERATIONS)
        machine_id = read_optional_machine_id(source, "machine_id")
        target_machine_id = read_optional_machine_id(source, "target_machine_id")
        preference = read_optional_choice(source, "preference", PREFERENCES)
        # None means the request does not mention it, which is what every client older than
        # the feature sends.
        also_queues_at_paired_machine = (
            read_boolean(source, "also_queues_at_paired_machine")
            if "also_queues_at_paired_machine" in source
            else None
        )
        if operation == "SET_PAIRED_MACHINE_QUEUEING":
            if also_queues_at_paired_machine is None:
                raise ValidationError("请选择是否允许系统在两台机台之间安排登记。")
        elif operation != "JOIN_QUEUE" and also_queues_at_paired_machine is not None:
            raise ValidationError("这项操作不接受 also_queues_at_paired_machine。")
        # Whether the registration lets an open registration behind it pass over it. Like the
        # choice above, None means the request does not mention it.
        allows_passing = (
            read_boolean(source, "allows_passing") if "allows_passing" in source else None
        )
        if operation == "SET_ALLOWS_PASSING":
            if allows_passing is None:
                raise ValidationError("请选择是否允许后方的登记越过这份登记。")
        # A fixed pair formed online may be given its passing choice in the same request.
        elif (
            operation not in {"JOIN_QUEUE", "CREATE_FIXED_PAIR"}
            and allows_passing is not None
        ):
            raise ValidationError("这项操作不接受 allows_passing。")
        if operation in ACCOUNT_ONLY_QUEUE_OPERATIONS and not (
            operation_source == "WEBSITE_REMOTE" and actor_profile_id is not None
        ):
            raise ValidationError("不支持这项排队操作。")
        # The friend's registration of CREATE_FIXED_PAIR, as its public id.
        partner_registration_id = None
        if operation == "CREATE_FIXED_PAIR":
            if source.get("partner_registration_id") is None:
                raise ValidationError(FIXED_PAIR_PARTNER_UNKNOWN_REFUSAL)
            partner_registration_id = read_public_id(source, "partner_registration_id")
        elif "partner_registration_id" in source:
            raise ValidationError("这项操作不接受 partner_registration_id。")
        # The new nickname of RENAME_REGISTRATION.
        display_id = None
        if operation == "RENAME_REGISTRATION":
            display_id = read_registration_display_id(source, "display_id")
        elif "display_id" in source:
            raise ValidationError("这项操作不接受 display_id。")
        # 将本次选择保存为默认游玩偏好，以后不再询问: only while joining. None means the request does
        # not mention it.
        remember_preference = (
            read_boolean(source, "remember_preference")
            if "remember_preference" in source
            else None
        )
        if operation != "JOIN_QUEUE" and remember_preference is not None:
            raise ValidationError("这项操作不接受 remember_preference。")
        if (
            operation == "JOIN_QUEUE"
            and allows_passing
            and preference is not None
            and preference != "SOLO"
        ):
            raise ValidationError(SOLO_ONLY_PASSING_REFUSAL)
        expected_field_names = {
            "expected_queue_id",
            "expected_registration_id",
            "expected_machine_id",
            "expected_position",
            "expected_fixed_pair_id",
            "expected_absence_status",
            "expected_temporary_away_skipped_turns",
            "expected_pending_check_in",
        }
        expected_configuration_revision_field = (
            "expected_machine_configuration_revision"
        )
        expected_machine_stable_id = (
            read_machine_internal_id(source, "expected_machine_stable_id")
            if "expected_machine_stable_id" in source
            else None
        )
        expected_target_machine_stable_id = (
            read_machine_internal_id(source, "expected_target_machine_stable_id")
            if "expected_target_machine_stable_id" in source
            else None
        )
        expected_join_field_names = {
            "expected_queue_id",
            expected_configuration_revision_field,
        }
        expected_context = None
        expected_join_context = None
        supplied_expected_fields: set[str] = set()
        if operation == "JOIN_QUEUE":
            supplied_join_fields = expected_join_field_names.intersection(source)
            registration_detail_fields = expected_field_names - {"expected_queue_id"}
            if registration_detail_fields.intersection(source):
                raise ValidationError("加入排队不接受登记确认状态。")
            if supplied_join_fields and supplied_join_fields != expected_join_field_names:
                raise ValidationError("加入排队确认字段不完整。")
            if supplied_join_fields:
                expected_join_context = {
                    "queue_id": read_uuid(source, "expected_queue_id"),
                    "machine_configuration_revision": read_integer(
                        source,
                        "expected_machine_configuration_revision",
                        minimum=1,
                        maximum=2**63 - 1,
                    ),
                    "machine_stable_id": expected_machine_stable_id,
                }
            elif expected_machine_stable_id is not None:
                raise ValidationError("加入排队确认字段不完整。")
            if expected_target_machine_stable_id is not None:
                raise ValidationError("加入排队不接受目标机台确认字段。")
        else:
            supplied_expected_fields = expected_field_names.intersection(source)
            if (
                supplied_expected_fields
                and supplied_expected_fields != expected_field_names
            ):
                raise ValidationError("确认状态字段不完整。")
            if (
                expected_configuration_revision_field in source
                and supplied_expected_fields != expected_field_names
            ):
                raise ValidationError("确认状态字段不完整。")
            if (
                (expected_machine_stable_id is not None or
                 expected_target_machine_stable_id is not None)
                and supplied_expected_fields != expected_field_names
            ):
                raise ValidationError("确认状态字段不完整。")
        if operation != "JOIN_QUEUE" and supplied_expected_fields:
            expected_context = {
                "queue_id": read_uuid(source, "expected_queue_id"),
                "registration_id": read_public_id(source, "expected_registration_id"),
                "machine_id": read_optional_machine_id(source, "expected_machine_id"),
                "position": read_choice(source, "expected_position", {"PLAYING", "WAITING"}),
                "fixed_pair_id": read_optional_public_id(
                    source, "expected_fixed_pair_id"
                ),
                "absence_status": read_choice(
                    source,
                    "expected_absence_status",
                    ABSENCE_STATUSES,
                ),
                "temporary_away_skipped_turns": read_integer(
                    source,
                    "expected_temporary_away_skipped_turns",
                    minimum=0,
                    maximum=3,
                ),
                "pending_check_in": read_boolean(source, "expected_pending_check_in"),
                "machine_configuration_revision": read_integer(
                    source,
                    expected_configuration_revision_field,
                    minimum=1,
                    maximum=2**63 - 1,
                )
                if expected_configuration_revision_field in source
                else None,
                "machine_stable_id": expected_machine_stable_id,
                "target_machine_stable_id": expected_target_machine_stable_id,
            }
            if expected_context["machine_id"] is None:
                raise ValidationError("expected_machine_id 不能为空。")
            if (
                expected_target_machine_stable_id is not None
                and operation != "TRANSFER_MACHINE"
            ):
                raise ValidationError("只有转至其他机台可以提交目标机台确认字段。")
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    request_identity = {
        "operation_source": operation_source,
        "actor_qq": actor_qq,
        "operation": operation,
        "machine_id": machine_id,
        "target_machine_id": target_machine_id,
        "preference": preference,
        "expected_context": expected_context,
        "expected_join_context": expected_join_context,
    }
    if actor_profile_id is not None:
        request_identity["actor_profile_id"] = actor_profile_id
    # Added only when present, so that a repeated request from before the feature still
    # matches the identity stored with its command.
    if also_queues_at_paired_machine is not None:
        request_identity["also_queues_at_paired_machine"] = also_queues_at_paired_machine
    if allows_passing is not None:
        request_identity["allows_passing"] = allows_passing
    if partner_registration_id is not None:
        request_identity["partner_registration_id"] = partner_registration_id
    if display_id is not None:
        request_identity["display_id"] = display_id
    if remember_preference:
        request_identity["remember_preference"] = True
    # Sent by the player app's session only; terminals before 1.1.0 ignore it.
    if operation_client == PLAYER_SESSION_CLIENT_MOBILE:
        request_identity["operation_client"] = PLAYER_SESSION_CLIENT_MOBILE

    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        connection.commit()
        connection.execute("BEGIN IMMEDIATE")

        existing_command = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        if existing_command is not None:
            existing_payload = json.loads(existing_command["payload"])
            if (
                existing_command["command_type"] != QUEUE_OPERATION_COMMAND
                or existing_payload.get("_request") != request_identity
            ):
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            return jsonify(serialize_command(existing_command)), 200

        snapshot_row = connection.execute(
            "SELECT queue_id, device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        queue_storage_id, _ = snapshot_storage_context(snapshot_row, snapshot)
        if expected_join_context is not None and (
            expected_join_context["queue_id"] != snapshot_row["queue_id"]
            or expected_join_context["machine_configuration_revision"]
            != snapshot.get("machine_configuration_revision", 1)
        ):
            return jsonify(
                {
                    "ok": False,
                    "code": "QUEUE_CONTEXT_CHANGED",
                    "error": "现场队列或机台配置已更新，请重新查询玩家资料后再提交。",
                }
            ), 409
        if (
            expected_join_context is not None
            and expected_join_context["machine_stable_id"] is not None
        ):
            selected_machine = snapshot.get("machines", {}).get(machine_id or "")
            selected_machine_stable_id = (
                selected_machine.get("stable_id")
                if isinstance(selected_machine, dict)
                else None
            )
            if selected_machine_stable_id != expected_join_context["machine_stable_id"]:
                return jsonify(
                    {
                        "ok": False,
                        "code": "QUEUE_CONTEXT_CHANGED",
                        "error": "所选机台已经变化，请重新查询玩家资料后再提交。",
                    }
                ), 409
        if (
            expected_context is not None
            and expected_context["machine_configuration_revision"] is not None
            and expected_context["machine_configuration_revision"]
            != snapshot.get("machine_configuration_revision", 1)
        ):
            return jsonify(
                {
                    "ok": False,
                    "code": "QUEUE_CONTEXT_CHANGED",
                    "error": "现场机台配置已更新，请重新查询排队状态后再操作。",
                }
            ), 409
        availability_error = remote_operation_availability_error(
            snapshot_row, snapshot, operation_source, operation
        )
        if availability_error is not None:
            detail, status_code = availability_error
            return jsonify({"ok": False, "error": detail}), status_code
        if not terminal_declares_queue_operation(snapshot, operation, allows_passing):
            return jsonify({"ok": False, "error": TERMINAL_NOT_UPDATED_DETAIL}), 409

        profile = (
            find_player_profile_by_id(connection, actor_profile_id)
            if actor_profile_id is not None
            else find_player_profile_by_qq(connection, actor_qq)
        )
        management_snapshot_target = (
            operation_source == "MANAGEMENT_APP" and actor_profile_id is None
        )
        if profile is None and not management_snapshot_target:
            return jsonify(
                {
                    "ok": False,
                    "code": "PROFILE_NOT_FOUND",
                    "error": (
                        "这个 QQ 尚未绑定玩家资料。请先在现场终端的玩家资料库中"
                        "创建资料并填写 QQ。"
                    ),
                }
            ), 404
        if (
            profile is not None
            and operation_source != "MANAGEMENT_APP"
            and profile["qq_number"] != actor_qq
        ):
            return profile_qq_sync_pending_response()
        if management_snapshot_target:
            target_registration_id = (
                expected_context["registration_id"]
                if expected_context is not None
                else None
            )
            target_context = (
                index_snapshot_registrations(snapshot).get(target_registration_id)
                if target_registration_id is not None
                else None
            )
            if target_context is None:
                return jsonify(
                    {
                        "ok": False,
                        "code": "REGISTRATION_NOT_FOUND",
                        "error": "管理操作必须指定当前队列中的登记。",
                    }
                ), 409
            registration_contexts = [target_context]
        else:
            registration_contexts = (
                find_profile_registration_contexts(
                    connection,
                    queue_storage_id,
                    snapshot,
                    actor_profile_id,
                )
                if actor_profile_id is not None
                else find_qq_registration_contexts(
                    connection,
                    queue_storage_id,
                    snapshot,
                    actor_qq,
                )
            )
        if (
            operation == "JOIN_QUEUE"
            and not registration_contexts
            and recently_applied_join_waiting_for_snapshot(
                connection,
                device_id=snapshot_row["device_id"],
                queue_storage_id=queue_storage_id,
                actor_qq=actor_qq,
                profile_id=profile["profile_id"],
                snapshot_received_at=snapshot_row["received_at"],
                now=now,
            )
        ):
            return player_join_syncing_response()

        desired, validation_error = build_queue_operation_payload(
            snapshot=snapshot,
            queue_id=snapshot_row["queue_id"],
            profile=profile,
            actor_qq=actor_qq,
            operation=operation,
            operation_source=operation_source,
            machine_id=machine_id,
            target_machine_id=target_machine_id,
            preference=preference,
            also_queues_at_paired_machine=also_queues_at_paired_machine,
            allows_passing=allows_passing,
            partner_registration_id=partner_registration_id,
            display_id=display_id,
            remember_preference=remember_preference is True,
            expected_context=expected_context,
            registration_contexts=registration_contexts,
            request_identity=request_identity,
        )
        if validation_error is not None:
            detail, status_code = validation_error
            return jsonify({"ok": False, "error": detail}), status_code
        # The public queue UUID can intentionally be reused by a temporary test
        # snapshot. Keep server-side duplicate guards scoped to the actual data
        # set without exposing this internal identifier to clients.
        desired["_queue_storage_id"] = queue_storage_id
        if actor_profile_id is not None and operation_source == "WEBSITE_REMOTE":
            desired["profile_identity_verified"] = True

        if management_snapshot_target:
            pending = connection.execute(
                """
                SELECT 1 FROM terminal_command
                WHERE status = 'PENDING' AND device_id = ?
                  AND command_type = ?
                  AND json_extract(payload, '$.registration_id') = ?
                LIMIT 1
                """,
                (
                    snapshot_row["device_id"],
                    QUEUE_OPERATION_COMMAND,
                    expected_context["registration_id"],
                ),
            ).fetchone()
        else:
            pending = pending_player_command(
                connection,
                snapshot_row["device_id"],
                actor_qq=actor_qq,
                profile_id=profile["profile_id"],
                # A management command that names the profile also waits for one that
                # targets the same registration without naming its profile.
                registration_id=(
                    desired.get("registration_id")
                    if operation_source == "MANAGEMENT_APP"
                    else None
                ),
            )
        if pending is not None:
            return jsonify({"ok": False, "error": "已有一项操作正在等待终端处理。"}), 409

        if (
            operation_source == "WEBSITE_REMOTE"
            and actor_profile_id is not None
            and also_queues_at_paired_machine is True
            and operation in {"JOIN_QUEUE", "SET_PAIRED_MACHINE_QUEUEING"}
        ):
            # The website showed the explanation before the player could send this, and the
            # request comes from the signed-in account of this profile. An online join that
            # names a QQ number needs no sign-in and anybody can send it, so it records
            # nothing here; see complete_terminal_command.
            mark_paired_machine_queueing_introduced(
                connection,
                snapshot_storage_context(snapshot_row, snapshot)[1],
                profile["profile_id"],
            )
        if (
            operation_source == "WEBSITE_REMOTE"
            and actor_profile_id is not None
            and allows_passing is True
            and operation in {"JOIN_QUEUE", "SET_ALLOWS_PASSING", "CREATE_FIXED_PAIR"}
        ):
            # The same for the explanation of letting others pass. For a fixed pair it is
            # noted for the profile that turned the tick box on, not for its partner.
            mark_passing_introduced(
                connection,
                snapshot_storage_context(snapshot_row, snapshot)[1],
                profile["profile_id"],
            )
        connection.execute(
            """
            INSERT INTO terminal_command
                (command_id, device_id, command_type, payload, status, created_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                command_id,
                snapshot_row["device_id"],
                QUEUE_OPERATION_COMMAND,
                json.dumps(desired, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def pending_player_command(
    connection: sqlite3.Connection,
    device_id: str,
    *,
    actor_qq: str,
    profile_id: str,
    registration_id: str | None = None,
):
    """
    A command of this player that still waits for the terminal, or None.

    A player is told by the QQ that acts and by the profile. The management app names no QQ:
    every command it sends carries an empty actor_qq, which identifies nobody, so it is left
    out of the comparison (commands for different players used to block each other on it).
    With [registration_id], a queue operation that targets the same registration counts as
    well, whether or not it names the profile.
    """
    conditions = ["json_extract(payload, '$.profile_id') = ?"]
    parameters: list[Any] = [device_id, profile_id]
    if actor_qq:
        conditions.append("json_extract(payload, '$.actor_qq') = ?")
        parameters.append(actor_qq)
    if registration_id is not None:
        conditions.append(
            "(command_type = ? AND json_extract(payload, '$.registration_id') = ?)"
        )
        parameters.extend([QUEUE_OPERATION_COMMAND, registration_id])
    return connection.execute(
        f"""
        SELECT 1 FROM terminal_command
        WHERE status = 'PENDING' AND device_id = ? AND ({" OR ".join(conditions)})
        LIMIT 1
        """,
        parameters,
    ).fetchone()


def build_queue_operation_payload(
    *,
    snapshot: dict[str, Any],
    queue_id: str,
    profile: sqlite3.Row | None,
    actor_qq: str,
    operation: str,
    operation_source: str,
    machine_id: str | None,
    target_machine_id: str | None,
    preference: str | None,
    expected_context: dict[str, Any] | None,
    registration_contexts: list[dict[str, Any]],
    request_identity: dict[str, Any],
    also_queues_at_paired_machine: bool | None = None,
    allows_passing: bool | None = None,
    partner_registration_id: str | None = None,
    display_id: str | None = None,
    remember_preference: bool = False,
):
    payload = {
        "queue_id": queue_id,
        "machine_configuration_revision": snapshot.get(
            "machine_configuration_revision", 1
        ),
        "actor_qq": actor_qq,
        "operation": operation,
        "operation_source": operation_source,
        "_request": request_identity,
    }
    # The player app's commands (design 3.8): terminals from 1.1.0 log them as 移动端.
    if request_identity.get("operation_client"):
        payload["operation_client"] = request_identity["operation_client"]
    if profile is not None:
        payload["profile_id"] = profile["profile_id"]

    if operation == "JOIN_QUEUE":
        if expected_context is not None:
            return None, ("加入排队不接受登记确认状态。", 400)
        if snapshot_in_closing_grace(snapshot):
            return None, ("闭店收尾期间不再接收新的排队登记。", 409)
        if not online_registration_allowed(snapshot):
            return None, ("系统规则不允许线上登记。", 409)
        if registration_contexts:
            return None, ("已经有一份正在排队的登记，不能重复加入。", 409)
        if not snapshot.get("registration_open", True):
            return None, ("现场当前未使用登记排队，暂不能线上加入排队。", 409)
        machine = snapshot.get("machines", {}).get(machine_id or "")
        if machine is None:
            return None, ("请选择有效的排队机台。", 400)
        payload["machine_stable_id"] = machine.get(
            "stable_id"
        ) or default_machine_stable_id(machine_id or "")
        if not machine.get("operational", False):
            return None, (f"{machine['name']} 已停止使用，暂不能加入。", 409)
        if machine.get("registration_count", 0) >= MAX_REGISTRATIONS_PER_MACHINE:
            return None, (f"{machine['name']} 的登记已满，请选择其他机台。", 409)
        # Whether the preference was asked for: only then can it be saved as the default.
        preference_was_asked = False
        if machine_capacity(machine) == 1:
            resolved_preference = "SOLO"
        else:
            if profile is None:
                return None, ("线上加入排队必须关联玩家资料。", 409)
            default_preference = profile["default_preference"]
            if default_preference == "ASK_EVERY_TIME":
                if preference not in PREFERENCES:
                    return None, ("请选择本次游玩偏好。", 400)
                resolved_preference = preference
                preference_was_asked = True
            else:
                if preference is not None and preference != default_preference:
                    return None, ("这份玩家资料使用固定的默认游玩偏好。", 409)
                resolved_preference = default_preference
        payload.update(
            {
                "machine_id": machine_id,
                "preference": resolved_preference,
            }
        )
        # The terminal then stores the chosen preference as the profile's default. Sent only
        # when ticked, and only where the terminal offers the tick row itself: the profile
        # asks every time and the machine takes two players. Elsewhere it means nothing and
        # is left out, as the terminal ignores it there.
        if remember_preference and preference_was_asked:
            payload["remember_preference"] = True
        if also_queues_at_paired_machine is not None:
            # The tick box on the page decides for this registration alone; a profile
            # carries no setting for it.
            if machine.get("paired_machine_id") is None:
                return None, (f"{machine['name']} 不属于一对机台，不能自动在两台机台之间安排登记。", 409)
            payload["also_queues_at_paired_machine"] = also_queues_at_paired_machine
        if allows_passing is not None:
            # Like the tick box above, for this registration alone.
            if allows_passing and machine_capacity(machine) == 1:
                return None, (SINGLE_PLAYER_MACHINE_PASSING_REFUSAL, 409)
            if allows_passing and resolved_preference != "SOLO":
                return None, (SOLO_ONLY_PASSING_REFUSAL, 409)
            payload["allows_passing"] = allows_passing
        return payload, None

    if len(registration_contexts) != 1:
        return None, ("当前没有可以执行此操作的排队登记。", 409)
    context = registration_contexts[0]
    registration = context["registration"]
    if expected_context is not None:
        current_absence_status = registration_absence_status(registration)
        if (
            expected_context["queue_id"] != queue_id
            or expected_context["registration_id"] != registration.get("registration_id")
        ):
            return None, ("确认期间现场队列或登记已经变化，请重新查询后再操作。", 409)
        if (
            expected_context["machine_id"] != context["machine_id"]
            or expected_context["position"] != context["position"]
        ):
            return None, ("确认期间登记所在机台或位置已经变化，请重新查询后再操作。", 409)
        if (
            expected_context["fixed_pair_id"]
            != registration.get("fixed_pair_id")
            or expected_context["absence_status"] != current_absence_status
            or expected_context["temporary_away_skipped_turns"]
            != registration.get("temporary_away_skipped_turns", 0)
            or expected_context["pending_check_in"]
            != registration.get("online_registration_pending_check_in", False)
        ):
            return None, ("确认期间登记状态已经变化，请重新查询后再操作。", 409)
    source_machine = snapshot.get("machines", {}).get(context["machine_id"])
    if source_machine is None:
        return None, ("确认期间登记所在机台已经变化，请重新查询后再操作。", 409)
    # Nobody is held at a machine that cannot be played on: leaving the queue and moving to
    # another machine stay possible while it is stopped. Everything else waits.
    if not source_machine.get("operational", False) and operation not in {
        "LEAVE_QUEUE",
        "TRANSFER_MACHINE",
    }:
        return None, (
            f"{source_machine['name']} 已停止使用，恢复正常使用前只能退出排队或转至其他机台。",
            409,
        )
    source_machine_stable_id = source_machine.get(
        "stable_id"
    ) or default_machine_stable_id(context["machine_id"])
    if (
        expected_context is not None
        and expected_context["machine_stable_id"] is not None
        and expected_context["machine_stable_id"] != source_machine_stable_id
    ):
        return None, ("确认期间登记所在机台已经变化，请重新查询后再操作。", 409)
    payload["machine_stable_id"] = source_machine_stable_id
    pending_check_in = registration.get("online_registration_pending_check_in", False)
    if pending_check_in and operation != "LEAVE_QUEUE":
        return None, ("线上登记完成现场签到后，才能进行这项操作。", 409)

    queue_rules = snapshot.get("queue_rules") or normalize_public_queue_rules(None)
    if operation in PLAYING_POSITION_REFUSALS:
        if operation == "DEFER_ONE_ROUND" and not queue_rules["allow_defer_one_round"]:
            return None, ("系统规则不允许暂缓一次。", 409)
        if operation == "TEMPORARILY_LEAVE" and not queue_rules["allow_temporary_leave"]:
            return None, ("系统规则不允许暂时离开。", 409)
        # Deferring, skipping a turn and leaving temporarily are for registrations that
        # wait; the terminal refuses them for the playing position, where they would put
        # the player first in line for the next round.
        if context["position"] == "PLAYING":
            return None, (PLAYING_POSITION_REFUSALS[operation], 409)
        # Only the management app may postpone these. The terminal checks both again; this
        # gives the player the reason before the command is queued.
        if operation_source != "MANAGEMENT_APP":
            if registration.get("online_registration_not_played", False):
                return None, (ONLINE_REGISTRATION_NOT_PLAYED_REFUSAL, 409)
            if operation == "DEFER_ONE_ROUND" and registration.get(
                "defer_one_round_used", False
            ):
                return None, (DEFER_ONE_ROUND_USED_REFUSAL, 409)
    elif operation in {
        "CANCEL_DEFER_ONE_ROUND",
        "CANCEL_SKIP_ONE_TURN",
        "CANCEL_TEMPORARY_LEAVE",
    }:
        # The public snapshot may lag behind the terminal by one publish cycle.
        # The terminal owns the current absence state and performs the final check.
        pass
    elif operation == "TRANSFER_MACHINE":
        if context["position"] == "PLAYING":
            return None, ("处于游玩位置的登记不能转至其他机台。", 409)
        target_machine = snapshot.get("machines", {}).get(target_machine_id or "")
        if target_machine is None or target_machine_id == context["machine_id"]:
            return None, ("请选择其他可用机台。", 400)
        if not target_machine.get("operational", False):
            return None, (f"{target_machine['name']} 已停止使用，暂不能转入。", 409)
        if target_machine.get("registration_count", 0) >= MAX_REGISTRATIONS_PER_MACHINE:
            return None, (f"{target_machine['name']} 的登记已满，暂不能转入。", 409)
        target_machine_stable_id = target_machine.get(
            "stable_id"
        ) or default_machine_stable_id(target_machine_id or "")
        if (
            expected_context is not None
            and expected_context["target_machine_stable_id"] is not None
            and expected_context["target_machine_stable_id"]
            != target_machine_stable_id
        ):
            return None, ("确认期间要转入的机台已经变化，请重新选择。", 409)
        if machine_capacity(target_machine) == 1 and registration.get("fixed_pair"):
            return None, (f"{target_machine['name']} 仅能容纳一人游玩，请先解除固定组合再转入。", 409)
        payload["target_machine_id"] = target_machine_id
        payload["target_machine_stable_id"] = target_machine_stable_id
    elif operation == "CHANGE_PLAY_PREFERENCE":
        if machine_capacity(source_machine) == 1:
            return None, (f"{source_machine['name']} 仅能容纳一人游玩，不能更改游玩偏好。", 409)
        if preference not in PREFERENCES:
            return None, ("请选择本次游玩偏好。", 400)
        payload["preference"] = preference
    elif operation == "SET_PAIRED_MACHINE_QUEUEING":
        # Only a terminal that knows the feature reports a paired machine, so this also keeps
        # the command away from terminals that could not execute it.
        if source_machine.get("paired_machine_id") is None:
            return None, ("系统规则不允许自动在两台机台之间安排登记。", 409)
        if also_queues_at_paired_machine and registration.get("fixed_pair"):
            return None, ("固定组合只能在当前机台游玩。", 409)
        payload["also_queues_at_paired_machine"] = bool(also_queues_at_paired_machine)
    elif operation == "SET_ALLOWS_PASSING":
        if allows_passing and machine_capacity(source_machine) == 1:
            return None, (SINGLE_PLAYER_MACHINE_PASSING_REFUSAL, 409)
        # A member of a fixed pair sets the choice for both registrations of the pair. An
        # older terminal knows the operation only for a registration that plays alone and
        # would refuse; it is told apart by fixed_pair_passing_supported.
        if registration.get("fixed_pair") and not fixed_pair_passing_supported(snapshot):
            return None, (TERMINAL_NOT_UPDATED_DETAIL, 409)
        # Whether a registration outside a fixed pair plays alone is left to the terminal:
        # the website sends this right after CHANGE_PLAY_PREFERENCE, and the snapshot here
        # may not show the new preference yet.
        payload["allows_passing"] = bool(allows_passing)
    elif operation == "RENAME_REGISTRATION":
        # A registration that still has to check in was refused above. The terminal answers
        # a nickname that is the registration's own already; one that another registration
        # of the queue carries is refused, at any machine, as on the terminal.
        folded_display_id = (display_id or "").casefold()
        if any(
            other["registration_id"] != registration["registration_id"]
            and str(other.get("display_id", "")).strip().casefold() == folded_display_id
            for machine in snapshot.get("machines", {}).values()
            for other in all_machine_registrations(machine)
        ):
            return None, (REGISTRATION_DISPLAY_ID_TAKEN_REFUSAL, 409)
        payload["display_id"] = display_id
    elif operation == "CREATE_FIXED_PAIR":
        # In the terminal's order and words. The terminal decides the order of the pair: it
        # may move the pair back, or refuse because somebody else would play later.
        if machine_capacity(source_machine) == 1:
            return None, (f"{source_machine['name']} 仅能容纳一人游玩，不能组成固定组合。", 409)
        if context["position"] == "PLAYING":
            return None, (FIXED_PAIR_PLAYING_POSITION_REFUSAL, 409)
        if partner_registration_id == registration["registration_id"]:
            return None, (FIXED_PAIR_PARTNER_UNKNOWN_REFUSAL, 409)
        partner_context = index_snapshot_registrations(snapshot).get(
            partner_registration_id or ""
        )
        if (
            partner_context is None
            or partner_context["machine_id"] != context["machine_id"]
            or partner_context["position"] != "WAITING"
        ):
            return None, (FIXED_PAIR_PARTNER_NOT_WAITING_REFUSAL, 409)
        partner = partner_context["registration"]
        if registration.get("fixed_pair"):
            if registration.get("fixed_pair_id") == partner.get("fixed_pair_id"):
                return None, (FIXED_PAIR_ALREADY_FORMED_REFUSAL, 409)
            return None, (FIXED_PAIR_OWN_ALREADY_PAIRED_REFUSAL, 409)
        if partner.get("fixed_pair"):
            return None, (f"“{partner['display_id']}”已经属于固定组合。", 409)
        if partner.get("online_registration_pending_check_in", False):
            return None, (FIXED_PAIR_PARTNER_PENDING_CHECK_IN_REFUSAL, 409)
        if (
            registration_absence_status(registration) != "NONE"
            or registration_absence_status(partner) != "NONE"
        ):
            return None, (FIXED_PAIR_WHILE_POSTPONED_REFUSAL, 409)
        payload["partner_registration_id"] = partner_registration_id
        if allows_passing is not None:
            # The pair lets others pass from the start: only a terminal that knows the
            # choice of a fixed pair can take it.
            if allows_passing and not fixed_pair_passing_supported(snapshot):
                return None, (TERMINAL_NOT_UPDATED_DETAIL, 409)
            payload["allows_passing"] = allows_passing
    elif operation != "LEAVE_QUEUE":
        return None, ("不支持这项排队操作。", 400)

    payload.update(
        {
            "registration_id": registration["registration_id"],
            "machine_id": context["machine_id"],
            "expected_position": context["position"],
            "expected_fixed_pair_id": registration.get("fixed_pair_id"),
            "expected_absence_status": registration_absence_status(registration),
            "expected_temporary_away_skipped_turns": registration.get(
                "temporary_away_skipped_turns", 0
            ),
            "expected_pending_check_in": pending_check_in,
        }
    )
    return payload, None


def terminal_declares_queue_operation(
    snapshot: dict[str, Any], operation: str, allows_passing: bool | None
) -> bool:
    """
    Whether the terminal of the snapshot can carry out the operation, as far as that has to be
    asked; see TERMINAL_DECLARED_QUEUE_OPERATIONS. Joining with the passing choice turned on
    needs a terminal that knows the choice.
    """
    required = (
        "SET_ALLOWS_PASSING"
        if operation == "JOIN_QUEUE" and allows_passing is True
        else operation
    )
    if required not in TERMINAL_DECLARED_QUEUE_OPERATIONS:
        return True
    declared = snapshot.get("supported_queue_operations")
    return isinstance(declared, list) and required in declared


def fixed_pair_passing_supported(snapshot: Any) -> bool:
    """
    Whether the terminal of the snapshot lets a fixed pair allow the registrations behind to
    pass (2026-11-27), and so accepts SET_ALLOWS_PASSING for a member of one, as one choice
    for both registrations. The terminal says so at the top of its snapshot; the operation
    itself is older, so its name in supported_queue_operations does not tell. Older terminals
    leave the field out.
    """
    return isinstance(snapshot, dict) and snapshot.get("fixed_pair_passing_supported") is True


def registration_absence_status(registration: dict[str, Any]) -> str:
    """The absence state of a registration as requests confirm it (ABSENCE_STATUSES)."""
    if registration.get("deferred_once", False):
        return "DEFER_ONE_ROUND"
    if registration.get("skips_one_turn", False):
        return "SKIP_ONE_TURN"
    if registration.get("temporarily_away", False):
        return "TEMPORARILY_AWAY"
    return "NONE"


def mark_paired_machine_queueing_introduced(
    connection: sqlite3.Connection, profile_scope_id: str, profile_id: str
) -> None:
    """Notes that the player of this profile has been shown the explanation.

    The website and the phone page show it the first time the tick box is turned on for a
    profile. Where the request can only come from the player, that is from a signed-in
    account or from a phone that scanned the code on the terminal, the server records it
    when it accepts the request, so that the pages do not show it again before the terminal
    has reported the same. An online join that only names a QQ number can be sent by
    anybody; it is recorded once the terminal reports that it carried the request out.
    Requests of the Bot and of the management app show nothing and therefore record
    nothing. Once set it stays set.
    """
    connection.execute(
        """
        UPDATE player_profile
        SET paired_machine_queueing_introduced = 1
        WHERE device_id = ? AND profile_id = ?
          AND paired_machine_queueing_introduced = 0
        """,
        (profile_scope_id, profile_id),
    )


def mark_passing_introduced(
    connection: sqlite3.Connection, profile_scope_id: str, profile_id: str
) -> None:
    """Notes that the player of this profile has been shown the explanation of letting the
    registrations behind pass (2026-11-27).

    Recorded on the same occasions as mark_paired_machine_queueing_introduced, for a request
    that turns the passing tick box on: of a registration that plays alone, or of a fixed
    pair, where it counts for the profile that sent the request. Once set it stays set.
    """
    connection.execute(
        """
        UPDATE player_profile
        SET passing_introduced = 1
        WHERE device_id = ? AND profile_id = ?
          AND passing_introduced = 0
        """,
        (profile_scope_id, profile_id),
    )


def record_explanation_shown_for_applied_command(
    connection: sqlite3.Connection, command: sqlite3.Row
) -> None:
    """Records the explanations for a website request the terminal has carried out.

    See mark_paired_machine_queueing_introduced and mark_passing_introduced. A request the
    terminal refuses, or never answers, leaves the profile as it was.
    """
    payload = json.loads(command["payload"])
    profile_id = payload.get("profile_id")
    if payload.get("operation_source") != "WEBSITE_REMOTE" or not isinstance(profile_id, str):
        return
    operation = payload.get("operation")
    paired_machine_queueing_shown = payload.get(
        "also_queues_at_paired_machine"
    ) is True and operation in {"JOIN_QUEUE", "SET_PAIRED_MACHINE_QUEUEING"}
    passing_shown = payload.get("allows_passing") is True and operation in {
        "JOIN_QUEUE",
        "SET_ALLOWS_PASSING",
        "CREATE_FIXED_PAIR",
    }
    if not paired_machine_queueing_shown and not passing_shown:
        return
    profile_scope_id = current_app.config["PROFILE_SCOPE_ID"]
    if paired_machine_queueing_shown:
        mark_paired_machine_queueing_introduced(connection, profile_scope_id, profile_id)
    if passing_shown:
        mark_passing_introduced(connection, profile_scope_id, profile_id)


def paired_machine_queueing_available(snapshot: Any) -> bool:
    """
    Whether the venue currently has a pair of machines between which the system may arrange
    registrations. The phone page offers the tick box for that only where this is true.
    """
    if not isinstance(snapshot, dict):
        return False
    machines = snapshot.get("machines")
    if not isinstance(machines, dict):
        return False
    return any(
        isinstance(machine, dict) and machine.get("paired_machine_id") is not None
        for machine in machines.values()
    )


def read_website_command(command_id: str):
    try:
        command_id = str(UUID(command_id))
    except ValueError:
        return jsonify({"ok": False, "error": "命令编号无效。"}), 400
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        expire_pending_commands(connection, int(time.time()))
        row = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        connection.commit()
    if row is None:
        return jsonify({"ok": False, "error": "没有找到这条命令。"}), 404
    payload = json.loads(row["payload"])
    if payload.get("operation_source") != "WEBSITE_REMOTE":
        return jsonify({"ok": False, "error": "没有找到这条命令。"}), 404
    request_identity = payload.get("_request")
    account_profile_id = (
        request_identity.get("actor_profile_id")
        if isinstance(request_identity, dict)
        else None
    )
    if account_profile_id:
        # Account queue actions are private. Public online-join commands do
        # not carry actor_profile_id and remain readable without a login.
        with open_database() as connection:
            current = current_player_account_session(connection)
        if current is None or current[1]["profile_id"] != account_profile_id:
            return jsonify({"ok": False, "error": "没有找到这条命令。"}), 404
    command = serialize_command(row)
    command.pop("payload", None)
    return jsonify(command)


def cleanup_mobile_registration_sessions(
    connection: sqlite3.Connection, now: int
) -> None:
    retention = max(1, current_app.config["MOBILE_SESSION_RETENTION_SECONDS"])
    connection.execute(
        """
        DELETE FROM mobile_registration_session
        WHERE COALESCE(submitted_at, expires_at) <= ?
        """,
        (now - retention,),
    )


def create_mobile_registration_session():
    source = request.get_json(silent=True)
    required_fields = {"request_id", "queue_id", "machine_id"}
    allowed_fields = required_fields | {"machine_stable_id"}
    if (
        not isinstance(source, dict)
        or not required_fields <= set(source)
        or not set(source) <= allowed_fields
    ):
        return jsonify({"ok": False, "error": "移动设备登记会话参数不完整"}), 400
    try:
        session_id = read_uuid(source, "request_id")
        queue_id = read_uuid(source, "queue_id")
        machine_id = read_optional_machine_id(source, "machine_id")
        if machine_id is None:
            raise ValidationError("machine_id 机台编号无效。")
        machine_stable_id = (
            read_machine_internal_id(source, "machine_stable_id")
            if "machine_stable_id" in source
            else None
        )
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    if not current_app.config.get("PUBLIC_SITE_URL", "").strip():
        return jsonify(
            {
                "ok": False,
                "error": "服务端尚未配置网页端地址，暂不能生成移动设备登记二维码。",
            }
        ), 503

    device_id = request.headers.get("X-Device-ID", "").strip()
    now = int(time.time())
    expires_at = now + max(60, current_app.config["MOBILE_SESSION_TTL_SECONDS"])
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_mobile_registration_sessions(connection, now)
        existing = connection.execute(
            "SELECT * FROM mobile_registration_session WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if existing is not None:
            if (
                existing["queue_id"] != queue_id
                or existing["device_id"] != device_id
                or existing["machine_id"] != machine_id
                or (
                    machine_stable_id is not None
                    and existing["machine_stable_id"] != machine_stable_id
                )
            ):
                return jsonify({"ok": False, "error": "request_id 已用于其他登记会话。"}), 409
            connection.commit()
            return jsonify(serialize_mobile_session(existing)), 200

        snapshot_row = connection.execute(
            "SELECT queue_id, device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        if not snapshot_is_online(snapshot_row):
            return jsonify(
                {"ok": False, "error": "现场终端暂时离线，暂不能使用移动设备登记。"}
            ), 503
        if snapshot_row["device_id"] != device_id:
            return jsonify({"ok": False, "error": "当前终端不是正在同步的终端。"}), 409
        if snapshot_row["queue_id"] != queue_id:
            return jsonify({"ok": False, "error": "排队批次已经变化，请重新打开移动设备登记。"}), 409
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot.get("website_remote_enabled", False):
            return jsonify({"ok": False, "error": "与服务端同步已关闭，暂不能使用移动设备登记。"}), 409
        if snapshot_in_closing_grace(snapshot):
            return jsonify({"ok": False, "error": "闭店收尾期间不再接收新的排队登记。"}), 409
        if not online_registration_allowed(snapshot):
            return jsonify({"ok": False, "error": "系统规则不允许线上登记。"}), 409
        if not snapshot.get("registration_open", True):
            return jsonify({"ok": False, "error": "现场当前未使用登记排队。"}), 409
        machine = snapshot.get("machines", {}).get(machine_id)
        if machine is None:
            return jsonify({"ok": False, "error": "所选机台不存在。"}), 404
        current_machine_stable_id = machine.get("stable_id") or default_machine_stable_id(
            machine_id
        )
        if (
            machine_stable_id is not None
            and machine_stable_id != current_machine_stable_id
        ):
            return jsonify({"ok": False, "error": "所选机台已经变化，请重新打开登记页面。"}), 409
        if not machine.get("operational", False):
            return jsonify({"ok": False, "error": f"{machine['name']} 已停止使用。"}), 409
        if machine.get("registration_count", 0) >= MAX_REGISTRATIONS_PER_MACHINE:
            return jsonify({"ok": False, "error": f"{machine['name']} 的登记已满。"}), 409

        session_token = secrets.token_urlsafe(32)
        connection.execute(
            """
            INSERT INTO mobile_registration_session
                (session_id, session_token, queue_id, device_id, machine_id,
                 machine_stable_id, status, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)
            """,
            (
                session_id,
                session_token,
                queue_id,
                device_id,
                machine_id,
                current_machine_stable_id,
                now,
                expires_at,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM mobile_registration_session WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    return jsonify(serialize_mobile_session(created)), 201


ON_SITE_CODE_LIMITER = SlidingWindowLimiter()
ON_SITE_CODE_LIMIT_PER_MINUTE = 60
# One displayed code opens only this many registration sessions, so that one photograph of it
# cannot be turned into any number of anonymous registrations. Counted over the time the code lives.
ON_SITE_CODE_SESSION_LIMITER = SlidingWindowLimiter(window=300)
ON_SITE_CODE_SESSIONS_PER_CODE = 20
# Searches of the profile library, per registration session.
MOBILE_SEARCH_LIMITER = SlidingWindowLimiter()
MOBILE_SEARCH_LIMIT_PER_MINUTE = 60
# Without a signed-in player: a part of a nickname has at least this many characters, and at
# most this many profiles are found.
MOBILE_SEARCH_MIN_NICKNAME_PART = 2
MOBILE_SEARCH_MAX_RESULTS = 20


def on_site_code_key() -> bytes | None:
    """The key of the on-site codes, derived from the sync token the terminal and the server share."""
    token = configured_auth_token("SYNC_TOKEN", "BOT_TOKEN")
    if token is None:
        return None
    return hmac.new(token, JOIN_CODE_KEY_LABEL, hashlib.sha256).digest()


def on_site_code_signature(key: bytes, device_id: str, step: int, machine_id: str | None) -> str:
    """16 characters: the first 12 bytes of HMAC-SHA256 over the terminal, the minute and the machine."""
    message = f"{device_id}\n{step}\n{machine_id or ''}".encode("utf-8")
    digest = hmac.new(key, message, hashlib.sha256).digest()[:12]
    return base64.urlsafe_b64encode(digest).decode("ascii")


def on_site_code_is_current(
    code: str, machine_id: str | None, device_id: str, now: float
) -> bool:
    """Whether [code] was shown by the terminal [device_id] within the last few minutes."""
    match = JOIN_CODE_PATTERN.fullmatch(code)
    key = on_site_code_key()
    if match is None or key is None:
        return False
    step = int(match.group(1))
    current = int(now // JOIN_CODE_STEP_SECONDS)
    if not current - JOIN_CODE_STEPS_BACK <= step <= current + JOIN_CODE_STEPS_AHEAD:
        return False
    expected = on_site_code_signature(key, device_id, step, machine_id)
    return hmac.compare_digest(expected.encode("ascii"), match.group(2).encode("ascii"))


def read_on_site_code_settings():
    """What the terminal needs to draw its on-site codes (GET /api/queue-terminal/on-site-code)."""
    site_url = current_app.config.get("PUBLIC_SITE_URL", "").strip()
    return jsonify(
        {
            "ok": True,
            "version": 1,
            "site_url": site_url or None,
            "step_seconds": JOIN_CODE_STEP_SECONDS,
            # The terminal counts the minutes by the server's clock, so that a terminal clock
            # that is a little off does not make its codes stale.
            "server_time": int(time.time() * 1000),
        }
    )


def mobile_machine_refusal(
    snapshot: dict[str, Any], machine_id: str, machine_stable_id: str | None
):
    """Why a mobile registration cannot go to [machine_id] now, or the machine."""
    machine = snapshot.get("machines", {}).get(machine_id)
    if machine is None:
        return "目标机台已经不存在。", 409, "MACHINE_NOT_FOUND"
    current_machine_stable_id = machine.get("stable_id") or default_machine_stable_id(
        machine_id
    )
    if machine_stable_id is not None and machine_stable_id != current_machine_stable_id:
        return "目标机台已经变化，请在终端重新打开移动设备登记。", 409, "MACHINE_CHANGED"
    if not machine.get("operational", False):
        return f"{machine['name']}已停止使用。", 409, "MACHINE_STOPPED"
    if machine.get("registration_count", 0) >= MAX_REGISTRATIONS_PER_MACHINE:
        return f"{machine['name']}的登记已满。", 409, "MACHINE_FULL"
    return machine


def open_on_site_code():
    """POST /api/queue-mobile/on-site: a phone has read the terminal's on-site code (S7).

    The player signed in (the app, or the website with its page token) whose registration
    waits to be checked in is checked in at once (maintainer 2026-11-30: “如果他已经有线上
    登记，就签到”); anyone else gets a mobile registration session, for the machine of the
    code or, for a code without one, for the machine they choose on the phone.
    """
    source = request.get_json(silent=True)
    if not isinstance(source, dict) or set(source) - {"request_id", "code", "machine_id"}:
        return jsonify({"ok": False, "error": "请求包含不支持的字段。"}), 400
    try:
        request_id = read_uuid(source, "request_id")
        code = source.get("code")
        if not isinstance(code, str) or len(code) > 64:
            raise ValidationError("code 无效。")
        machine_id = read_optional_machine_id(source, "machine_id")
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    address = (request.headers.get("X-Real-IP") or request.remote_addr or "")[:64]
    if not ON_SITE_CODE_LIMITER.allow(address, ON_SITE_CODE_LIMIT_PER_MINUTE, time.monotonic()):
        return jsonify(
            {"ok": False, "code": "RATE_LIMITED", "error": "请求过于频繁，请稍后再试。"}
        ), 429
    if not current_app.config.get("PUBLIC_SITE_URL", "").strip():
        return jsonify(
            {"ok": False, "error": "服务端尚未配置网页端地址，暂不能使用移动设备登记。"}
        ), 503

    now = time.time()
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_mobile_registration_sessions(connection, int(now))
        existing = connection.execute(
            "SELECT * FROM mobile_registration_session WHERE session_id = ?",
            (request_id,),
        ).fetchone()
        if existing is not None:
            connection.commit()
            return jsonify({"kind": "JOIN", **serialize_mobile_session(existing)}), 200
        snapshot_row = connection.execute(
            "SELECT queue_id, device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot_row is None:
            connection.commit()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        if not on_site_code_is_current(code, machine_id, snapshot_row["device_id"], now):
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "CODE_STALE",
                    "error": "这张二维码已经更换，请扫描终端上正在显示的二维码。",
                }
            ), 410
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot_is_online(snapshot_row):
            connection.commit()
            return jsonify(
                {"ok": False, "code": "TERMINAL_OFFLINE", "error": "现场终端暂时离线，请稍后重试。"}
            ), 503

        current = current_player_account_session(connection)
        if current is not None:
            session_row, account = current
            queue_storage_id, profile_scope_id = snapshot_storage_context(
                snapshot_row, snapshot
            )
            if account["profile_scope_id"] == profile_scope_id:
                pending = waiting_for_check_in(
                    connection, queue_storage_id, snapshot, account["profile_id"]
                )
                if pending is not None:
                    csrf_error = require_player_account_csrf(session_row)
                    if csrf_error is not None:
                        connection.commit()
                        return csrf_error
                    payload, status_code = create_on_site_check_in_command(
                        connection,
                        request_id,
                        snapshot_row,
                        snapshot,
                        pending,
                        account["profile_id"],
                        session_row["client"],
                        now,
                    )
                    connection.commit()
                    return jsonify(payload), status_code

        refusal = mobile_join_refusal(snapshot)
        if refusal is not None:
            connection.commit()
            return on_site_join_refusal_response(refusal, signed_in=current is not None)
        machine_stable_id = None
        if machine_id is not None:
            machine = mobile_machine_refusal(snapshot, machine_id, None)
            if isinstance(machine, tuple):
                connection.commit()
                return on_site_join_refusal_response(machine, signed_in=current is not None)
            machine_stable_id = machine.get("stable_id") or default_machine_stable_id(machine_id)
        if not ON_SITE_CODE_SESSION_LIMITER.allow(
            code, ON_SITE_CODE_SESSIONS_PER_CODE, time.monotonic()
        ):
            connection.commit()
            return jsonify(
                {"ok": False, "code": "RATE_LIMITED", "error": "请求过于频繁，请稍后再试。"}
            ), 429
        session_token = secrets.token_urlsafe(32)
        created_at = int(now)
        connection.execute(
            """
            INSERT INTO mobile_registration_session
                (session_id, session_token, queue_id, device_id, machine_id,
                 machine_stable_id, status, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)
            """,
            (
                request_id,
                session_token,
                snapshot_row["queue_id"],
                snapshot_row["device_id"],
                # "" is a session whose machine the phone chooses at submit.
                machine_id or "",
                machine_stable_id,
                created_at,
                created_at + max(60, current_app.config["MOBILE_SESSION_TTL_SECONDS"]),
            ),
        )
        created = connection.execute(
            "SELECT * FROM mobile_registration_session WHERE session_id = ?",
            (request_id,),
        ).fetchone()
        connection.commit()
    return jsonify({"kind": "JOIN", **serialize_mobile_session(created)}), 201


# The refusals of a new registration after which the terminal's code still checks a player in:
# the terminal goes on showing it, and the check-in goes through the terminal as before. With the
# sync switched off it cannot, and a code of a machine that is gone was never shown.
ON_SITE_CHECK_IN_ONLY_REFUSALS = {
    "REGISTRATION_CLOSED",
    "ONLINE_REGISTRATION_DISABLED",
    "MACHINE_STOPPED",
    "MACHINE_FULL",
}


def on_site_join_refusal_response(refusal: tuple[str, int, str], *, signed_in: bool):
    """Why the on-site code opens no registration.

    Nobody is signed in, so the player may still have an online registration to check in: the
    answer says so (CHECK_IN_ONLY, from 1.2.0), and the website offers 登录并签到 under the reason;
    signing in and sending the same code again checks in. Websites before 1.2.0 read the error as
    before. A signed-in player was looked for a registration to check in already.
    """
    detail, status_code, error_code = refusal
    if not signed_in and error_code in ON_SITE_CHECK_IN_ONLY_REFUSALS:
        return jsonify(
            {
                "ok": False,
                "code": "CHECK_IN_ONLY",
                "error": detail,
                "refusal_code": error_code,
                "check_in_allowed": True,
            }
        ), 409
    return jsonify({"ok": False, "code": error_code, "error": detail}), status_code


def mobile_join_refusal(snapshot: dict[str, Any]):
    """Why no mobile registration can be made now, whatever the machine; None when one can."""
    if not snapshot.get("website_remote_enabled", False):
        return "与服务端同步已关闭，暂不能使用移动设备登记。", 409, "SYNC_DISABLED"
    if snapshot_in_closing_grace(snapshot):
        return "闭店收尾期间不再接收新的排队登记。", 409, "REGISTRATION_CLOSED"
    if not online_registration_allowed(snapshot):
        return "系统规则不允许线上登记。", 409, "ONLINE_REGISTRATION_DISABLED"
    if not snapshot.get("registration_open", True):
        return "现场当前未使用登记排队。", 409, "REGISTRATION_CLOSED"
    return None


def create_on_site_check_in_command(
    connection: sqlite3.Connection,
    command_id: str,
    snapshot_row: sqlite3.Row,
    snapshot: dict[str, Any],
    context: dict[str, Any],
    profile_id: str,
    client: str,
    now: float,
) -> tuple[dict[str, Any], int]:
    """The check-in of the player's own online registration (T2): carried out by the terminal as
    已到场, because the code proves that the player stands in front of it."""
    if not snapshot.get("on_site_code_supported", False):
        return {
            "ok": False,
            "code": "TERMINAL_OUTDATED",
            "error": "现场终端版本过旧，请在终端上点击“已到场”。",
        }, 409
    registration = context["registration"]
    registration_id = registration["registration_id"]
    machine_id = context["machine_id"]
    machine = snapshot.get("machines", {}).get(machine_id) or {}
    queue_storage_id, profile_scope_id = snapshot_storage_context(snapshot_row, snapshot)
    profile = connection.execute(
        "SELECT * FROM player_profile WHERE device_id = ? AND profile_id = ?",
        (profile_scope_id, profile_id),
    ).fetchone()
    if profile is None or not profile["qq_number"]:
        return {"ok": False, "error": "玩家资料尚未完成 QQ 关联。"}, 409
    pending = connection.execute(
        """
        SELECT 1 FROM terminal_command
        WHERE status = 'PENDING' AND device_id = ? AND command_type = ?
          AND (json_extract(payload, '$.registration_id') = ?
               OR json_extract(payload, '$.profile_id') = ?)
        LIMIT 1
        """,
        (snapshot_row["device_id"], QUEUE_OPERATION_COMMAND, registration_id, profile["profile_id"]),
    ).fetchone()
    if pending is not None:
        return {
            "ok": False,
            "code": "PLAYER_OPERATION_PENDING",
            "error": "这份登记已有一项操作正在等待终端处理。",
        }, 409
    payload = {
        "_queue_storage_id": queue_storage_id,
        "queue_id": snapshot_row["queue_id"],
        "machine_configuration_revision": snapshot.get("machine_configuration_revision", 1),
        "profile_id": profile["profile_id"],
        "actor_qq": profile["qq_number"],
        "operation": "CHECK_IN",
        "operation_source": "WEBSITE_REMOTE",
        # Proven on site by the terminal's code; 1.1.0 terminals check in such a command.
        "on_site": True,
        # The signed-in session owns this profile. Terminals ignore a website command on a
        # registration without this mark (isValidQueueOperationCommand), as the account's other
        # commands carry it; without it no scan check-in was ever carried out (2026-12-05).
        "profile_identity_verified": True,
        "registration_id": registration_id,
        "machine_id": machine_id,
        "machine_stable_id": machine.get("stable_id") or default_machine_stable_id(machine_id),
        "expected_position": "WAITING",
        "expected_fixed_pair_id": registration.get("fixed_pair_id"),
        "expected_absence_status": registration_absence_status(registration),
        "expected_temporary_away_skipped_turns": registration.get(
            "temporary_away_skipped_turns", 0
        ),
        "expected_pending_check_in": True,
        # Only this player reads the result (read_website_command).
        "_request": {"actor_profile_id": profile["profile_id"], "operation": "CHECK_IN", "on_site": True},
    }
    if client == PLAYER_SESSION_CLIENT_MOBILE:
        payload["operation_client"] = "MOBILE"
    connection.execute(
        """
        INSERT INTO terminal_command
            (command_id, device_id, command_type, payload, status, created_at)
        VALUES (?, ?, ?, ?, 'PENDING', ?)
        """,
        (
            command_id,
            snapshot_row["device_id"],
            QUEUE_OPERATION_COMMAND,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            int(now),
        ),
    )
    command = connection.execute(
        "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
    ).fetchone()
    return {
        "kind": "CHECK_IN",
        "registration_id": registration_id,
        "machine_id": machine_id,
        "command": serialize_command(command),
    }, 202


def serialize_mobile_session(row: sqlite3.Row) -> dict[str, Any]:
    token = row["session_token"]
    return {
        "session_id": row["session_id"],
        "session_token": token,
        "queue_id": row["queue_id"],
        # None: opened from the on-site code without a machine, chosen on the phone.
        "machine_id": row["machine_id"] or None,
        "machine_stable_id": row["machine_stable_id"],
        "status": row["status"],
        "command_id": row["command_id"],
        "created_at": row["created_at"] * 1000,
        "expires_at": row["expires_at"] * 1000,
        "registration_url": (
            f"{current_app.config['PUBLIC_SITE_URL']}?mobile_registration={token}"
        ),
    }


def find_mobile_session(connection: sqlite3.Connection, session_token: str):
    if MOBILE_SESSION_TOKEN_PATTERN.fullmatch(session_token) is None:
        return None
    return connection.execute(
        "SELECT * FROM mobile_registration_session WHERE session_token = ?",
        (session_token,),
    ).fetchone()


def validate_open_mobile_session(
    connection: sqlite3.Connection,
    session: sqlite3.Row,
    now: int,
):
    if session["status"] == "INVALIDATED":
        return (
            MOBILE_SESSION_INVALIDATED_DETAIL,
            409,
            "SESSION_INVALIDATED",
        )
    if session["status"] != "OPEN":
        return "这次移动设备登记已经提交。", 409, "SESSION_SUBMITTED"
    if session["expires_at"] <= now:
        return "移动设备登记二维码已过期，请在终端重新打开移动设备登记。", 410, "SESSION_EXPIRED"
    snapshot_row = connection.execute(
        "SELECT queue_id, device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
    ).fetchone()
    if snapshot_row is None:
        return "排队终端暂未同步。", 404, "TERMINAL_NOT_READY"
    if (
        snapshot_row["queue_id"] != session["queue_id"]
        or snapshot_row["device_id"] != session["device_id"]
    ):
        return "这次移动设备登记已经失效，请在终端重新打开。", 409, "SESSION_STALE"
    if not snapshot_is_online(snapshot_row):
        return "现场终端暂时离线，请稍后重试。", 503, "TERMINAL_OFFLINE"
    snapshot = json.loads(snapshot_row["payload"])
    if not snapshot.get("website_remote_enabled", False):
        return "与服务端同步已关闭，暂不能使用移动设备登记。", 503, "WEBSITE_SYNC_DISABLED"
    if snapshot_in_closing_grace(snapshot):
        return "闭店收尾期间不再接收新的排队登记。", 409, "REGISTRATION_CLOSED"
    if not online_registration_allowed(snapshot):
        return "系统规则不允许线上登记。", 409, "ONLINE_REGISTRATION_DISABLED"
    if not snapshot.get("registration_open", True):
        return "现场当前未使用登记排队。", 409, "REGISTRATION_CLOSED"
    if session["machine_id"] == "":
        # Opened from the on-site code without a machine: the phone chooses it at submit.
        return snapshot_row, snapshot, None
    machine = mobile_machine_refusal(
        snapshot, session["machine_id"], session["machine_stable_id"]
    )
    if isinstance(machine, tuple):
        return machine
    return snapshot_row, snapshot, machine


def read_mobile_registration_session(session_token: str):
    query = request.args.get("q", "").strip()
    if len(query) > 32:
        return jsonify({"ok": False, "error": "搜索内容过长。"}), 400
    if query and not MOBILE_SEARCH_LIMITER.allow(
        session_token[:64], MOBILE_SEARCH_LIMIT_PER_MINUTE, time.monotonic()
    ):
        return jsonify(
            {"ok": False, "code": "RATE_LIMITED", "error": "请求过于频繁，请稍后再试。"}
        ), 429
    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_mobile_registration_sessions(connection, now)
        session = find_mobile_session(connection, session_token)
        if session is None:
            connection.commit()
            return jsonify({"ok": False, "error": "没有找到这次移动设备登记。"}), 404
        validation = validate_open_mobile_session(connection, session, now)
        if isinstance(validation[0], str):
            detail, status_code, code = validation
            connection.commit()
            return jsonify({"ok": False, "code": code, "error": detail}), status_code
        snapshot_row, snapshot, machine = validation
        _, profile_scope_id = snapshot_storage_context(snapshot_row, snapshot)
        # The player app signs in first and registers its own player only, so it is given
        # that one profile and never the venue's profile library (2026-11-28).
        own_profile_id = None
        if player_session_bearer_token() is not None:
            own_profile_error, own_profile_id = mobile_app_own_profile(
                connection, profile_scope_id
            )
            if own_profile_error is not None:
                connection.commit()
                return own_profile_error
        # Without a signed-in player (the app, or the website's player account) only a search
        # finds profiles, and the one profile this browser chose last time, which it names.
        search_only = own_profile_id is None and current_player_account_session(connection) is None
        remembered_profile_id = request.args.get("remembered", "").strip()[:64]
        profiles = connection.execute(
            """
            SELECT profile_id, nickname, gender, default_preference, qq_number,
                   avatar_reference,
                   usage_count, last_used_at, qq_visibility,
                   notification_enabled, notify_queue_changes,
                   notify_playing_position, notify_online_check_in,
                   notify_absence, notify_machine_status,
                   notify_turn, notify_check_in, notify_registration, notify_venue, setup_version,
                   profile_revision, public_player_id,
                   paired_machine_queueing_introduced, last_allows_passing,
                   passing_introduced, last_joined_machine, last_joined_at, received_at
            FROM player_profile
            WHERE device_id = ?
            ORDER BY usage_count DESC, COALESCE(last_used_at, 0) DESC,
                     nickname, profile_id
            """,
            (profile_scope_id,),
        ).fetchall()
        current_profile_ids = read_current_player_profile_ids(
            connection, profile_scope_id
        )
        profile_aliases = find_mobile_profile_aliases(
            profiles, current_profile_ids=current_profile_ids
        )
        public_player_id_aliases = read_player_public_id_aliases(
            connection, profile_scope_id=profile_scope_id
        )
        canonical_profiles = [
            profile
            for profile in profiles
            if profile["profile_id"] not in profile_aliases
        ]
        if query:
            folded_query = query.casefold()

            # A QQ is found only by the whole number: many are hidden, and finding one by a part
            # of it would give it away digit by digit. Without a signed-in player the same holds
            # for the player number, and a part of a nickname has at least two characters, so
            # that nobody lists the venue's profiles with the code on the home page.
            def found(profile) -> bool:
                nickname = profile["nickname"].casefold()
                public_player_ids = [
                    profile["public_player_id"],
                    *public_player_id_aliases.get(
                        profile_aliases.get(profile["profile_id"], profile["profile_id"]), []
                    ),
                ]
                if profile["qq_number"] and query == profile["qq_number"]:
                    return True
                if search_only:
                    return (
                        folded_query == nickname
                        or query in public_player_ids
                        or (
                            len(folded_query) >= MOBILE_SEARCH_MIN_NICKNAME_PART
                            and folded_query in nickname
                        )
                    )
                return folded_query in nickname or any(
                    query in public_player_id
                    for public_player_id in public_player_ids
                    if public_player_id
                )

            matching_profile_ids = {
                profile_aliases.get(profile["profile_id"], profile["profile_id"])
                for profile in profiles
                if found(profile)
            }
            canonical_profiles = [
                profile
                for profile in canonical_profiles
                if profile["profile_id"] in matching_profile_ids
            ]
        profiles = canonical_profiles
        if search_only:
            if not query:
                remembered_profile_id = profile_aliases.get(
                    remembered_profile_id, remembered_profile_id
                )
                profiles = [
                    profile
                    for profile in profiles
                    if remembered_profile_id and profile["profile_id"] == remembered_profile_id
                ]
            profiles = profiles[:MOBILE_SEARCH_MAX_RESULTS]
            returned_profile_ids = {profile["profile_id"] for profile in profiles}
            profile_aliases = {
                alias: profile_id
                for alias, profile_id in profile_aliases.items()
                if profile_id in returned_profile_ids
            }
        if own_profile_id is not None:
            profiles = [
                profile for profile in profiles if profile["profile_id"] == own_profile_id
            ]
            profile_aliases = {}
            public_player_id_aliases = {
                own_profile_id: public_player_id_aliases.get(own_profile_id, [])
            }
        identity = connection.execute(
            "SELECT bot_qq FROM service_identity WHERE profile_scope_id = ?",
            (profile_scope_id,),
        ).fetchone()
        connection.commit()
    return jsonify(
        {
            "session": {
                "session_id": session["session_id"],
                "queue_id": session["queue_id"],
                # None: opened from the on-site code without a machine; the phone chooses one
                # of "machines" below and names it at submit (design J1-p2).
                "machine_id": session["machine_id"] or None,
                "machine_name": machine["name"] if machine is not None else None,
                "machine_configuration_revision": snapshot.get(
                    "machine_configuration_revision", 1
                ),
                "machine_configuration": (
                    machine.get("configuration") or default_machine_configuration(machine)
                )
                if machine is not None
                else None,
                "expires_at": session["expires_at"] * 1000,
                **(
                    mobile_session_paired_machine(snapshot, machine)
                    if machine is not None
                    else {"paired_machine_id": None, "paired_machine_name": None}
                ),
                "paired_machine_queueing_available": paired_machine_queueing_available(
                    snapshot
                ),
            },
            # Without a signed-in player only a search finds profiles (decided 2026-11-28,
            # plan 12.10): the code on the terminal's home page can be read by anyone.
            "search_only": search_only,
            # For 新登记预计等待 and the warning that a new registration may not play before
            # closing time, under the names the online join reads them by
            # (read_online_profile): every machine with the wait of a new registration
            # (estimated_wait_minutes) and its paired machine, and the business hours with
            # closes_at.
            "business_hours": snapshot.get("business_hours")
            or normalize_public_business_hours(None),
            "machines": [
                serialize_remote_machine(machine_id, machine)
                for machine_id, machine in snapshot.get("machines", {}).items()
            ],
            "profiles": [
                serialize_mobile_profile(
                    row,
                    public_player_id_aliases=public_player_id_aliases.get(
                        row["profile_id"], []
                    ),
                    machine_ids_by_stable_id=machine_ids_by_stable_id(snapshot),
                )
                for row in profiles
            ],
            "profile_aliases": profile_aliases,
            "bot_qq": identity["bot_qq"] if identity is not None else None,
            "capabilities": {
                "create_profile": True,
                "complete_profile": True,
                "edit_complete_profile": False,
                "terminal_is_source_of_truth": True,
                # What the terminal can carry out, as for the status page: the phone page
                # offers 允许后方的登记越过 only when it names SET_ALLOWS_PASSING.
                "queue_operations": list(snapshot.get("supported_queue_operations") or []),
                "fixed_pair_passing_supported": fixed_pair_passing_supported(snapshot),
            },
        }
    )


def mobile_app_own_profile(
    connection: sqlite3.Connection, profile_scope_id: str
):
    """The signed-in profile of the player app, or the answer that refuses the request."""
    current = current_player_account_session(connection)
    if current is None:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "ACCOUNT_LOGIN_REQUIRED",
                    "error": "请先登录玩家账户。",
                }
            ),
            401,
        ), None
    _, account = current
    if account["profile_scope_id"] != profile_scope_id:
        return (
            jsonify(
                {
                    "ok": False,
                    "code": "ACCOUNT_OTHER_VENUE",
                    "error": "当前登录的玩家账户不属于这个机厅。",
                }
            ),
            409,
        ), None
    return None, account["profile_id"]


def mobile_session_paired_machine(
    snapshot: dict[str, Any], machine: dict[str, Any]
) -> dict[str, Any]:
    """The machine paired with the session's machine, for the choice to queue at both."""
    paired_machine_id = machine.get("paired_machine_id")
    paired_machine = snapshot.get("machines", {}).get(paired_machine_id or "")
    if paired_machine is None:
        return {"paired_machine_id": None, "paired_machine_name": None}
    return {
        "paired_machine_id": paired_machine_id,
        "paired_machine_name": paired_machine["name"],
    }


def machine_ids_by_stable_id(snapshot: dict[str, Any]) -> dict[str, str]:
    """The machines of the current configuration by their internal id (stable_id)."""
    return {
        (machine.get("stable_id") or default_machine_stable_id(machine_id)): machine_id
        for machine_id, machine in snapshot.get("machines", {}).items()
        if isinstance(machine, dict) and machine_id in MACHINE_NAMES
    }


def serialize_mobile_profile(
    profile: sqlite3.Row | None,
    *,
    public_player_id_aliases: list[str] | None = None,
    machine_ids_by_stable_id: dict[str, str] | None = None,
) -> dict[str, Any]:
    qq_is_public = profile["qq_visibility"] == "PUBLIC_WEBSITE"
    last_joined_machine = (
        profile["last_joined_machine"] if "last_joined_machine" in profile.keys() else None
    )
    return {
        "profile_id": profile["profile_id"],
        "public_player_id": profile["public_player_id"],
        "public_player_id_aliases": public_player_id_aliases or [],
        "nickname": profile["nickname"],
        "gender": profile["gender"],
        "default_preference": profile["default_preference"],
        "qq_number": profile["qq_number"] if qq_is_public else None,
        "qq_present": bool(profile["qq_number"]),
        "qq_public": qq_is_public,
        **notice_settings_payload(profile),
        "usage_count": profile["usage_count"],
        "last_used_at": profile["last_used_at"],
        "setup_complete": bool(profile["setup_version"] >= 1 and profile["qq_number"]),
        "profile_revision": profile["profile_revision"],
        "paired_machine_queueing_introduced": (
            "paired_machine_queueing_introduced" in profile.keys()
            and bool(profile["paired_machine_queueing_introduced"])
        ),
        # Where the passing tick box starts for this profile (the player's last answer).
        "last_allows_passing": (
            "last_allows_passing" in profile.keys()
            and bool(profile["last_allows_passing"])
        ),
        # Whether this profile's player has been shown the explanation of letting others pass.
        "passing_introduced": (
            "passing_introduced" in profile.keys()
            and bool(profile["passing_introduced"])
        ),
        # The machine the profile joined last, as a machine of the current configuration
        # (join-flow-redesign-2026-12): the phone page selects it again, as the terminal does.
        # Null without a record, or when that machine is no longer configured.
        "last_joined_machine_id": (machine_ids_by_stable_id or {}).get(last_joined_machine or ""),
        # When (milliseconds), for 上次加入 on the confirm page; null with the machine.
        "last_joined_at": profile["last_joined_at"]
        if "last_joined_at" in profile.keys()
        and (machine_ids_by_stable_id or {}).get(last_joined_machine or "")
        else None,
    }


def are_legacy_profile_aliases(
    first: sqlite3.Row, second: sqlite3.Row
) -> bool:
    return bool(
        first["profile_id"] != second["profile_id"]
        and first["nickname"].casefold() == second["nickname"].casefold()
        and first["gender"] == second["gender"]
        and first["default_preference"] == second["default_preference"]
        and not (first["qq_number"] and second["qq_number"])
        and (
            (not first["qq_number"] and first["setup_version"] < 1)
            or (not second["qq_number"] and second["setup_version"] < 1)
        )
    )


def find_mobile_profile_aliases(
    profiles: list[sqlite3.Row],
    *,
    current_profile_ids: set[str] | None = None,
) -> dict[str, str]:
    by_identity: dict[tuple[str, str, str], list[sqlite3.Row]] = {}
    for profile in profiles:
        identity = (
            profile["nickname"].casefold(),
            profile["gender"],
            profile["default_preference"],
        )
        by_identity.setdefault(identity, []).append(profile)

    aliases: dict[str, str] = {}
    for matching_profiles in by_identity.values():
        contact_profiles = [profile for profile in matching_profiles if profile["qq_number"]]
        if len(contact_profiles) > 1:
            continue
        if current_profile_ids is not None:
            current_profiles = [
                profile
                for profile in matching_profiles
                if profile["profile_id"] in current_profile_ids
            ]
            if len(current_profiles) != 1:
                continue
            canonical = current_profiles[0]
        elif len(contact_profiles) == 1:
            canonical = contact_profiles[0]
        else:
            continue
        for candidate in matching_profiles:
            if are_legacy_profile_aliases(candidate, canonical):
                aliases[candidate["profile_id"]] = canonical["profile_id"]
    return aliases


def normalize_mobile_profile_settings(
    source: Any,
    *,
    require_identity_fields: bool,
    existing_qq: str | None = None,
) -> dict[str, Any]:
    if not isinstance(source, dict):
        raise ValidationError("玩家资料设置不完整。")
    required = {"qq_visibility", *notice_setting_fields_of(source)}
    if require_identity_fields:
        required.update({"nickname", "gender", "default_preference", "qq_number"})
    elif existing_qq is None:
        required.add("qq_number")
    if set(source) != required:
        raise ValidationError("请确认并保存全部玩家资料设置。")

    settings = {
        "qq_visibility": read_choice(source, "qq_visibility", QQ_VISIBILITIES),
    }
    settings.update(read_all_notice_settings(source))
    if require_identity_fields:
        settings.update(
            {
                "nickname": read_player_name(source, "nickname", maximum_length=18),
                "gender": read_choice(source, "gender", PLAYER_GENDERS),
                "default_preference": read_choice(
                    source, "default_preference", PROFILE_PREFERENCES
                ),
            }
        )
    qq_number = existing_qq
    if "qq_number" in source:
        qq_number = read_qq_number(source, "qq_number")
    settings["qq_number"] = qq_number
    settings["setup_version"] = 1
    return settings


def resolve_mobile_registration_preference(
    default_preference: str, requested_preference: Any
) -> str:
    if default_preference == "ASK_EVERY_TIME":
        if not isinstance(requested_preference, str) or requested_preference not in PREFERENCES:
            raise ValidationError("请选择本次游玩偏好。")
        return requested_preference
    if requested_preference is not None and requested_preference != default_preference:
        raise ValidationError("玩家资料的默认游玩偏好已经变化，请重新确认。")
    return default_preference


def submit_mobile_registration_session(session_token: str):
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    allowed_fields = {
        "request_id",
        "profile_id",
        "expected_profile_revision",
        "profile_completion",
        "new_profile",
        "preference",
        "also_queues_at_paired_machine",
        "allows_passing",
        # 将本次选择保存为默认游玩偏好 (2026-11-28).
        "remember_preference",
        # The machine chosen on the phone, for a session opened from the on-site code
        # without one (design J1-p2).
        "machine_id",
    }
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的移动设备登记字段。"}), 400
    try:
        command_id = read_uuid(source, "request_id")
        # None when the page did not ask, as with a client older than the feature.
        also_queues_at_paired_machine = (
            read_boolean(source, "also_queues_at_paired_machine")
            if "also_queues_at_paired_machine" in source
            else None
        )
        # The answer to 允许后方的登记越过 (2026-11-27); None when the page did not offer it.
        allows_passing = (
            read_boolean(source, "allows_passing") if "allows_passing" in source else None
        )
        # 将本次选择保存为默认游玩偏好，以后不再询问 (2026-11-28); absent means not ticked.
        remember_preference = (
            read_boolean(source, "remember_preference")
            if "remember_preference" in source
            else False
        )
        requested_machine_id = read_optional_machine_id(source, "machine_id")
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    profile_id_value = source.get("profile_id")
    new_profile_source = source.get("new_profile")
    if (profile_id_value is None) == (new_profile_source is None):
        return jsonify({"ok": False, "error": "请选择一份玩家资料或创建资料。"}), 400

    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_mobile_registration_sessions(connection, now)
        expire_pending_commands(connection, now)
        session = find_mobile_session(connection, session_token)
        if session is None:
            connection.commit()
            return jsonify({"ok": False, "error": "没有找到这次移动设备登记。"}), 404
        if player_session_bearer_token() is not None:
            # The player app registers its own player only (see the session read).
            own_snapshot_row = connection.execute(
                "SELECT queue_id, device_id, payload FROM queue_snapshot WHERE id = 1"
            ).fetchone()
            own_scope_id = (
                snapshot_storage_context(own_snapshot_row)[1]
                if own_snapshot_row is not None
                else current_app.config["PROFILE_SCOPE_ID"]
            )
            own_profile_error, own_profile_id = mobile_app_own_profile(
                connection, own_scope_id
            )
            if own_profile_error is not None:
                connection.commit()
                return own_profile_error
            if new_profile_source is not None or profile_id_value != own_profile_id:
                connection.commit()
                return jsonify(
                    {
                        "ok": False,
                        "code": "MOBILE_OWN_PROFILE_ONLY",
                        "error": "移动端只能使用本人的玩家资料登记。",
                    }
                ), 403
        if session["status"] == "SUBMITTED":
            if session["command_id"] != command_id:
                connection.commit()
                return jsonify({"ok": False, "error": "这次移动设备登记已经提交。"}), 409
            command = connection.execute(
                "SELECT * FROM terminal_command WHERE command_id = ?",
                (command_id,),
            ).fetchone()
            if command is None:
                connection.commit()
                return jsonify(
                    {
                        "ok": False,
                        "code": "SESSION_COMMAND_UNAVAILABLE",
                        "error": "这次移动设备登记的处理记录已失效，请重新打开登记页面。",
                    }
                ), 409
            connection.commit()
            return jsonify(serialize_mobile_command_result(command, session)), 200
        validation = validate_open_mobile_session(connection, session, now)
        if isinstance(validation[0], str):
            detail, status_code, code = validation
            connection.commit()
            return jsonify({"ok": False, "code": code, "error": detail}), status_code
        snapshot_row, snapshot, machine = validation
        chosen_machine_id = session["machine_id"]
        chosen_machine_stable_id = session["machine_stable_id"]
        if machine is None:
            if requested_machine_id is None:
                connection.commit()
                return jsonify(
                    {"ok": False, "code": "MACHINE_REQUIRED", "error": "请选择排队机台。"}
                ), 400
            machine = mobile_machine_refusal(snapshot, requested_machine_id, None)
            if isinstance(machine, tuple):
                connection.commit()
                detail, status_code, code = machine
                return jsonify({"ok": False, "code": code, "error": detail}), status_code
            chosen_machine_id = requested_machine_id
            chosen_machine_stable_id = machine.get("stable_id") or default_machine_stable_id(
                requested_machine_id
            )
        elif requested_machine_id is not None and requested_machine_id != chosen_machine_id:
            connection.commit()
            return jsonify(
                {"ok": False, "error": "这次移动设备登记的机台已经确定，不能更换。"}
            ), 400
        single_player_machine = machine_capacity(machine) == 1

        # request_id is the command's global primary key, not just a key within
        # this mobile session. Reject a collision before doing any profile work
        # so a stale/reused client request can never turn into an HTTP 500 on
        # the INSERT below.
        existing_command = connection.execute(
            "SELECT 1 FROM terminal_command WHERE command_id = ?",
            (command_id,),
        ).fetchone()
        if existing_command is not None:
            return jsonify(
                {"ok": False, "code": "REQUEST_ID_CONFLICT", "error": "request_id 已用于其他命令。"}
            ), 409

        try:
            queue_storage_id, profile_scope_id = snapshot_storage_context(
                snapshot_row, snapshot
            )
            if profile_id_value is not None:
                profile_id = read_uuid(source, "profile_id")
                profile = connection.execute(
                    """
                    SELECT profile_id, nickname, gender, default_preference, qq_number,
                           qq_visibility, notification_enabled, notify_queue_changes,
                           notify_playing_position, notify_online_check_in,
                           notify_absence, notify_machine_status,
                           notify_turn, notify_check_in, notify_registration, notify_venue, setup_version,
                           profile_revision, received_at
                    FROM player_profile
                    WHERE device_id = ? AND profile_id = ?
                    """,
                    (profile_scope_id, profile_id),
                ).fetchone()
                if profile is None:
                    return jsonify(
                        {
                            "ok": False,
                            "code": "PROFILE_NOT_FOUND",
                            "error": "这份玩家资料已经不存在。",
                        }
                    ), 404
                expected_revision = read_integer(
                    source,
                    "expected_profile_revision",
                    minimum=1,
                    maximum=2**63 - 1,
                )
                if expected_revision != profile["profile_revision"]:
                    return jsonify(
                        {
                            "ok": False,
                            "code": "PROFILE_UPDATED",
                            "error": "玩家资料已经更新，请重新选择后再提交。",
                        }
                    ), 409
                completion_source = source.get("profile_completion")
                profile_is_complete = bool(
                    profile["setup_version"] >= 1 and profile["qq_number"]
                )
                if profile_is_complete:
                    if completion_source is not None:
                        raise ValidationError("完整玩家资料不能在此页面编辑。")
                    profile_settings = None
                    actor_qq = profile["qq_number"]
                else:
                    profile_settings = normalize_mobile_profile_settings(
                        completion_source,
                        require_identity_fields=False,
                        existing_qq=profile["qq_number"],
                    )
                    actor_qq = profile_settings["qq_number"]
                resolved_preference = (
                    "SOLO"
                    if single_player_machine
                    else resolve_mobile_registration_preference(
                        profile["default_preference"], source.get("preference")
                    )
                )
                nickname = profile["nickname"]
                profile_default_preference = profile["default_preference"]
                command_profile = {
                    "mode": "EXISTING",
                    "profile_id": profile_id,
                    "expected_profile_revision": expected_revision,
                    "completion": profile_settings,
                }
            else:
                if source.get("profile_completion") is not None:
                    raise ValidationError("创建资料不能同时提交补全资料内容。")
                if source.get("expected_profile_revision") is not None:
                    raise ValidationError("创建资料不能包含旧资料版本。")
                profile_settings = normalize_mobile_profile_settings(
                    new_profile_source,
                    require_identity_fields=True,
                )
                actor_qq = profile_settings["qq_number"]
                nickname = profile_settings["nickname"]
                resolved_preference = (
                    "SOLO"
                    if single_player_machine
                    else resolve_mobile_registration_preference(
                        profile_settings["default_preference"], source.get("preference")
                    )
                )
                profile_id = str(uuid4())
                profile_default_preference = profile_settings["default_preference"]
                command_profile = {
                    "mode": "NEW",
                    "profile_id": profile_id,
                    "profile": profile_settings,
                }
        except (ValidationError, ValueError) as error:
            return jsonify(
                {
                    "ok": False,
                    "code": "PROFILE_SETTINGS_INVALID",
                    "error": str(error) or "玩家资料编号无效。",
                }
            ), 400

        if allows_passing is True:
            if not terminal_declares_queue_operation(snapshot, "JOIN_QUEUE", True):
                return jsonify(
                    {"ok": False, "code": "TERMINAL_NOT_UPDATED", "error": TERMINAL_NOT_UPDATED_DETAIL}
                ), 409
            if single_player_machine:
                return jsonify(
                    {"ok": False, "code": "SINGLE_PLAYER_MACHINE", "error": SINGLE_PLAYER_MACHINE_PASSING_REFUSAL}
                ), 409
            if resolved_preference != "SOLO":
                return jsonify(
                    {"ok": False, "code": "PASSING_NEEDS_SOLO", "error": SOLO_ONLY_PASSING_REFUSAL}
                ), 409

        if also_queues_at_paired_machine is not None:
            # The tick box on the page decides for this registration alone; a profile
            # carries no setting for it.
            if machine.get("paired_machine_id") is None:
                return jsonify(
                    {
                        "ok": False,
                        "code": "PAIRED_MACHINE_QUEUE_UNAVAILABLE",
                        "error": f"{machine['name']}不属于一对机台，不能在两台机台之间安排登记。",
                    }
                ), 409

        duplicates = connection.execute(
            """
            SELECT profile_id, nickname, gender, default_preference, qq_number,
                   setup_version, received_at
            FROM player_profile
            WHERE device_id = ? AND profile_id != ?
              AND (lower(nickname) = lower(?) OR qq_number = ?)
            """,
            (profile_scope_id, profile_id, nickname, actor_qq),
        ).fetchall()
        current_profile_ids = read_current_player_profile_ids(
            connection, profile_scope_id
        )
        duplicate = next(
            (
                candidate
                for candidate in duplicates
                # A profile that is no longer in the terminal's library holds no nickname or
                # QQ: the terminal checks its own library only (MobileDeviceRegistration.kt).
                # 2026-11-30: an old profile of a player's nickname, gone from the library,
                # kept the player from registering with their own account.
                if (not current_profile_ids or candidate["profile_id"] in current_profile_ids)
                and not (
                    profile_id_value is not None
                    and profile["profile_id"] in current_profile_ids
                    and candidate["profile_id"] not in current_profile_ids
                    and are_legacy_profile_aliases(candidate, profile)
                )
            ),
            None,
        )
        if duplicate is not None:
            duplicate_qq = duplicate["qq_number"] == actor_qq
            return jsonify(
                {
                    "ok": False,
                    "code": (
                        "QQ_ALREADY_USED"
                        if duplicate_qq
                        else "NICKNAME_ALREADY_USED"
                    ),
                    "error": (
                        "这个 QQ 已绑定其他玩家资料。"
                        if duplicate_qq
                        else "这个昵称已经用于其他玩家资料。"
                    ),
                }
            ), 409

        active_registration_ids = {
            row["registration_id"]
            for row in connection.execute(
                """
                SELECT registration_id FROM queue_private_contact
                WHERE queue_id = ? AND (player_id = ? OR qq_number = ?)
                """,
                (queue_storage_id, profile_id, actor_qq),
            ).fetchall()
        }
        current_registration_ids = set(index_snapshot_registrations(snapshot))
        if active_registration_ids & current_registration_ids:
            return jsonify(
                {
                    "ok": False,
                    "code": "PLAYER_ALREADY_REGISTERED",
                    "error": "这名玩家已经有一份正在排队的登记。",
                }
            ), 409
        if any(
            registration["display_id"].casefold() == nickname.casefold()
            for machine in snapshot.get("machines", {}).values()
            for registration in all_machine_registrations(machine)
        ):
            return jsonify(
                {
                    "ok": False,
                    "code": "NICKNAME_IN_QUEUE",
                    "error": "这个昵称已经用于当前队列中的其他登记。",
                }
            ), 409
        if recently_applied_join_waiting_for_snapshot(
            connection,
            device_id=snapshot_row["device_id"],
            queue_storage_id=queue_storage_id,
            actor_qq=actor_qq,
            profile_id=profile_id,
            snapshot_received_at=snapshot_row["received_at"],
            now=now,
        ):
            return player_join_syncing_response()
        pending = connection.execute(
            """
            SELECT 1 FROM terminal_command
            WHERE status = 'PENDING' AND device_id = ? AND (
                json_extract(payload, '$.actor_qq') = ?
                OR json_extract(payload, '$.profile.profile_id') = ?
                OR json_extract(payload, '$.profile_id') = ?
            )
            """,
            (snapshot_row["device_id"], actor_qq, profile_id, profile_id),
        ).fetchone()
        if pending is not None:
            return jsonify(
                {
                    "ok": False,
                    "code": "PLAYER_OPERATION_PENDING",
                    "error": "这名玩家已有一项操作正在等待终端处理。",
                }
            ), 409

        payload = {
            "_queue_storage_id": queue_storage_id,
            "queue_id": session["queue_id"],
            "machine_configuration_revision": snapshot.get(
                "machine_configuration_revision", 1
            ),
            "machine_id": chosen_machine_id,
            "machine_stable_id": chosen_machine_stable_id,
            "actor_qq": actor_qq,
            "preference": resolved_preference,
            "operation_source": "MOBILE_DEVICE",
            "session_id": session["session_id"],
            "profile": command_profile,
        }
        if also_queues_at_paired_machine is not None:
            payload["also_queues_at_paired_machine"] = also_queues_at_paired_machine
        if allows_passing is not None:
            payload["allows_passing"] = allows_passing
        # As for an online join (build_queue_operation_payload): sent only when ticked and
        # only where the preference was asked for.
        if (
            remember_preference
            and not single_player_machine
            and profile_default_preference == "ASK_EVERY_TIME"
        ):
            payload["remember_preference"] = True
        if also_queues_at_paired_machine is True and profile_id_value is not None:
            # The phone page showed the explanation before the player could send this. A
            # profile that this very command creates does not exist here yet; the terminal
            # reports it together with the profile.
            mark_paired_machine_queueing_introduced(connection, profile_scope_id, profile_id)
        if allows_passing is True and profile_id_value is not None:
            # The same for the explanation of letting others pass.
            mark_passing_introduced(connection, profile_scope_id, profile_id)
        connection.execute(
            """
            INSERT INTO terminal_command
                (command_id, device_id, command_type, payload, status, created_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                command_id,
                snapshot_row["device_id"],
                MOBILE_REGISTRATION_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.execute(
            """
            UPDATE mobile_registration_session
            SET status = 'SUBMITTED', command_id = ?, submitted_at = ?,
                machine_id = ?, machine_stable_id = ?
            WHERE session_id = ? AND status = 'OPEN'
            """,
            (command_id, now, chosen_machine_id, chosen_machine_stable_id, session["session_id"]),
        )
        connection.commit()
        command = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        submitted = connection.execute(
            "SELECT * FROM mobile_registration_session WHERE session_id = ?",
            (session["session_id"],),
        ).fetchone()
    return jsonify(serialize_mobile_command_result(command, submitted)), 202


def serialize_mobile_command_result(
    command: sqlite3.Row | None, session: sqlite3.Row
) -> dict[str, Any]:
    profile_id = None
    if command is not None:
        try:
            payload = json.loads(command["payload"])
            profile_id = payload.get("profile", {}).get("profile_id")
        except (TypeError, ValueError, AttributeError):
            profile_id = None
    return {
        "session_id": session["session_id"],
        "command_id": session["command_id"],
        "status": command["status"] if command is not None else "UNAVAILABLE",
        "profile_id": profile_id,
        "created_at": command["created_at"] * 1000 if command is not None else None,
        "completed_at": (
            command["completed_at"] * 1000
            if command is not None and command["completed_at"]
            else None
        ),
        "result_detail": command["result_detail"] if command is not None else None,
    }


def read_mobile_registration_result(session_token: str):
    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        cleanup_mobile_registration_sessions(connection, now)
        expire_pending_commands(connection, now)
        session = find_mobile_session(connection, session_token)
        if session is None:
            connection.commit()
            return jsonify({"ok": False, "error": "没有找到这次移动设备登记。"}), 404
        if session["status"] == "INVALIDATED":
            connection.commit()
            return jsonify(
                {
                    "ok": False,
                    "code": "SESSION_INVALIDATED",
                    "error": MOBILE_SESSION_INVALIDATED_DETAIL,
                }
            ), 409
        if session["status"] != "SUBMITTED" or not session["command_id"]:
            connection.commit()
            if session["expires_at"] <= now:
                return jsonify(
                    {
                        "ok": False,
                        "code": "SESSION_EXPIRED",
                        "error": "移动设备登记二维码已过期，请在终端重新打开。",
                    }
                ), 410
            return jsonify({"status": "OPEN", "session_id": session["session_id"]})
        command = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?",
            (session["command_id"],),
        ).fetchone()
        connection.commit()
    return jsonify(serialize_mobile_command_result(command, session))


def find_player_profile_by_id(
    connection: sqlite3.Connection, profile_id: str
):
    profile_scope_id = active_profile_scope_id(connection)
    return connection.execute(
        """
        SELECT profile_id, nickname, gender, default_preference, qq_number,
               avatar_reference,
               usage_count, last_used_at, qq_visibility,
               notification_enabled, notify_queue_changes,
               notify_playing_position, notify_online_check_in,
               notify_absence, notify_machine_status,
               notify_turn, notify_check_in, notify_registration, notify_venue, setup_version,
               profile_revision, created_at, profile_updated_at,
               public_player_id, web_account_bound, terminal_editing_allowed,
               visited_venues_public, web_profile_revision,
               paired_machine_queueing_introduced, last_allows_passing,
               passing_introduced, received_at
        FROM player_profile
        WHERE device_id = ? AND profile_id = ?
        """,
        (profile_scope_id, profile_id),
    ).fetchone()


def find_player_profile_by_qq(connection: sqlite3.Connection, qq_number: str):
    profile_scope_id = active_profile_scope_id(connection)
    profiles = connection.execute(
        """
        SELECT profile_id, nickname, gender, default_preference, qq_number,
               avatar_reference,
               usage_count, last_used_at, qq_visibility,
               notification_enabled, notify_queue_changes,
               notify_playing_position, notify_online_check_in,
               notify_absence, notify_machine_status,
               notify_turn, notify_check_in, notify_registration, notify_venue, setup_version,
               profile_revision, created_at, profile_updated_at,
               public_player_id, web_account_bound, terminal_editing_allowed,
               visited_venues_public, web_profile_revision,
               paired_machine_queueing_introduced, last_allows_passing,
               passing_introduced, last_joined_machine, last_joined_at, received_at
        FROM player_profile
        WHERE device_id = ?
        """,
        (profile_scope_id,),
    ).fetchall()
    matching_profile = next(
        (profile for profile in profiles if profile["qq_number"] == qq_number),
        None,
    )
    if matching_profile is None:
        return None
    aliases = find_mobile_profile_aliases(
        profiles,
        current_profile_ids=read_current_player_profile_ids(
            connection, profile_scope_id
        ),
    )
    canonical_id = aliases.get(
        matching_profile["profile_id"], matching_profile["profile_id"]
    )
    return next(
        (profile for profile in profiles if profile["profile_id"] == canonical_id),
        None,
    )


def profile_qq_sync_pending_response():
    return jsonify(
        {
            "ok": False,
            "code": "PROFILE_SYNC_PENDING",
            "error": (
                "这份玩家资料尚未在现场终端完成 QQ 关联。"
                "请先在现场终端的玩家资料库补全并保存 QQ，再使用线上登记。"
            ),
        }
    ), 409


def serialize_player_profile(profile: sqlite3.Row) -> dict[str, Any]:
    return {
        "profile_id": profile["profile_id"],
        "public_player_id": profile["public_player_id"],
        "avatar_url": player_avatar_url(
            profile["avatar_reference"]
            if "avatar_reference" in profile.keys()
            else None
        ),
        "nickname": profile["nickname"],
        "gender": profile["gender"],
        "default_preference": profile["default_preference"],
        "qq_number": profile["qq_number"],
        "usage_count": profile["usage_count"],
        "last_used_at": profile["last_used_at"],
        "qq_visibility": profile["qq_visibility"],
        **notice_settings_payload(profile),
        "setup_version": profile["setup_version"],
        "profile_revision": profile["profile_revision"],
        "created_at": profile["created_at"],
        "updated_at": profile["profile_updated_at"],
        "web_account_bound": bool(profile["web_account_bound"]),
        "terminal_editing_allowed": bool(profile["terminal_editing_allowed"]),
        "visited_venues_public": bool(profile["visited_venues_public"]),
        "web_profile_revision": profile["web_profile_revision"],
        "paired_machine_queueing_introduced": (
            "paired_machine_queueing_introduced" in profile.keys()
            and bool(profile["paired_machine_queueing_introduced"])
        ),
        # Where the passing tick box starts for this profile (the player's last answer).
        "last_allows_passing": (
            "last_allows_passing" in profile.keys()
            and bool(profile["last_allows_passing"])
        ),
        # Whether this profile's player has been shown the explanation of letting others pass.
        "passing_introduced": (
            "passing_introduced" in profile.keys()
            and bool(profile["passing_introduced"])
        ),
    }

def find_qq_registration_contexts(
    connection: sqlite3.Connection,
    queue_id: str,
    snapshot: dict[str, Any],
    qq_number: str,
) -> list[dict[str, Any]]:
    profile_scope_id = active_profile_scope_id(connection)
    registration_ids = {
        row["registration_id"]
        for row in connection.execute(
            """
            SELECT contact.registration_id
            FROM queue_private_contact AS contact
            LEFT JOIN player_profile AS profile
              ON profile.device_id = ? AND profile.profile_id = contact.player_id
            WHERE contact.queue_id = ?
              AND CASE WHEN profile.profile_id IS NOT NULL
                       THEN profile.qq_number ELSE contact.qq_number END = ?
            """,
            (profile_scope_id, queue_id, qq_number),
        ).fetchall()
    }
    indexed = index_snapshot_registrations(snapshot)
    return [indexed[value] for value in registration_ids if value in indexed]


def find_profile_registration_contexts(
    connection: sqlite3.Connection,
    queue_id: str,
    snapshot: dict[str, Any],
    profile_id: str,
) -> list[dict[str, Any]]:
    registration_ids = {
        row["registration_id"]
        for row in connection.execute(
            """
            SELECT registration_id FROM queue_private_contact
            WHERE queue_id = ? AND player_id = ?
            """,
            (queue_id, profile_id),
        ).fetchall()
    }
    indexed = index_snapshot_registrations(snapshot)
    return [indexed[value] for value in registration_ids if value in indexed]


def serialize_registration_context(context: dict[str, Any]) -> dict[str, Any]:
    registration = context["registration"]
    return {
        "registration_id": registration["registration_id"],
        "display_id": registration["display_id"],
        "machine_id": context["machine_id"],
        "position": context["position"],
        "position_index": context["position_index"],
        "online_registration_pending_check_in": registration.get(
            "online_registration_pending_check_in", False
        ),
        "temporary_away_skipped_turns": registration.get("temporary_away_skipped_turns", 0),
    }


def serialize_remote_machine(machine_id: str, machine: dict[str, Any]) -> dict[str, Any]:
    unavailable_reason = None
    if not machine.get("operational", False):
        unavailable_reason = "机台已停止使用"
    elif machine.get("registration_count", 0) >= MAX_REGISTRATIONS_PER_MACHINE:
        unavailable_reason = "登记已满"
    return {
        "id": machine_id,
        "stable_id": machine.get("stable_id") or default_machine_stable_id(machine_id),
        "group_id": machine.get("group_id") or DEFAULT_MACHINE_GROUP_ID,
        "name": machine["name"],
        "operational": machine["operational"],
        "registration_count": machine.get("registration_count", 0),
        "estimated_wait_minutes": machine.get(
            "new_registration_estimated_wait_minutes"
        ),
        "configuration": machine.get("configuration")
        or default_machine_configuration(machine),
        "capacity": machine_capacity(machine),
        "available": unavailable_reason is None,
        "unavailable_reason": unavailable_reason,
        # The other machine of the pair whose registrations may queue at both; null otherwise.
        "paired_machine_id": machine.get("paired_machine_id"),
    }


def default_machine_configuration(machine: dict[str, Any]) -> dict[str, Any]:
    return {
        "remark": machine.get("remark") or compact_middle_dots(
            machine.get("name", "")
        ).split("·", 1)[0],
        "game_type": "MAIMAI_DX",
        "custom_game_type": None,
        "server": "HIDDEN",
        "custom_server": None,
        "game_version": None,
        "game_version_visible": False,
        "capacity": 2,
        "solo_round_minutes": 12,
        "shared_round_minutes": 15,
    }


def machine_capacity(machine: dict[str, Any]) -> int:
    configuration = machine.get("configuration")
    if isinstance(configuration, dict) and configuration.get("capacity") in {1, 2}:
        return configuration["capacity"]
    return 2


def snapshot_is_online(snapshot_row: sqlite3.Row) -> bool:
    return int(time.time()) - snapshot_row["received_at"] <= current_app.config[
        "ONLINE_TIMEOUT_SECONDS"
    ]


def remote_operation_availability_error(
    snapshot_row: sqlite3.Row,
    snapshot: dict[str, Any],
    operation_source: str,
    operation: str,
):
    if not snapshot_is_online(snapshot_row):
        return "现场终端暂时离线，暂不能执行远程排队操作。", 503
    if operation_source == "WEBSITE_REMOTE" and not snapshot.get(
        "website_remote_enabled", False
    ):
        return "现场终端已关闭与服务端同步，暂不能执行远程排队操作。", 503
    if operation_source == "QQ_BOT" and not snapshot.get("onebot_sync_enabled", True):
        return "现场终端已关闭 QQ Bot 联动。", 503
    if operation == "JOIN_QUEUE" and snapshot_in_closing_grace(snapshot):
        return "闭店收尾期间不再接收新的排队登记。", 409
    if operation == "JOIN_QUEUE" and not online_registration_allowed(snapshot):
        return "系统规则不允许线上登记。", 503
    return None


def read_optional_machine_id(source: dict[str, Any], key: str) -> str | None:
    value = source.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 8:
        raise ValidationError(f"{key} 机台编号无效。")
    return value.strip().upper()


def create_profile_update_command(
    profile_id: str, *, operation_source: str = "QQ_BOT"
):
    management_request = operation_source == "MANAGEMENT_APP"
    try:
        profile_id = str(UUID(profile_id))
    except ValueError:
        return jsonify({"ok": False, "error": "玩家资料编号无效。"}), 400
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    try:
        command_id = read_uuid(source, "request_id")
        actor_qq = (
            (read_optional_string(source, "actor_qq", maximum_length=12) or "")
            if management_request
            else read_qq_number(source, "actor_qq")
        )
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    allowed_update_fields = {
        "nickname",
        "gender",
        "default_preference",
        "qq_visibility",
        "notification_enabled",
        "notify_queue_changes",
        "notify_playing_position",
        "notify_online_check_in",
        "notify_absence",
        "notify_machine_status",
        *NOTICE_SETTING_FIELDS.values(),
    }
    if management_request:
        allowed_update_fields.update({"terminal_editing_allowed", "visited_venues_public"})
    supplied_update_fields = allowed_update_fields.intersection(source)
    if not supplied_update_fields:
        return jsonify({"ok": False, "error": "没有需要更新的玩家资料字段。"}), 400
    unknown_fields = set(source) - allowed_update_fields - {"request_id", "actor_qq"}
    if unknown_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的玩家资料字段。"}), 400
    try:
        requested_update = {}
        if "nickname" in source:
            requested_update["nickname"] = read_player_name(
                source, "nickname", maximum_length=18
            )
        if "gender" in source:
            requested_update["gender"] = read_choice(source, "gender", PLAYER_GENDERS)
        if "default_preference" in source:
            requested_update["default_preference"] = read_choice(
                source, "default_preference", PROFILE_PREFERENCES
            )
        if "qq_visibility" in source:
            requested_update["qq_visibility"] = read_choice(
                source, "qq_visibility", QQ_VISIBILITIES
            )
        for key in (
            "notification_enabled",
            "notify_queue_changes",
            "notify_playing_position",
            "notify_online_check_in",
            "notify_absence",
            "notify_machine_status",
            *NOTICE_SETTING_FIELDS.values(),
        ):
            if key in source:
                requested_update[key] = read_boolean(source, key)
        for key in ("terminal_editing_allowed", "visited_venues_public"):
            if key in source:
                if not management_request:
                    raise ValidationError("QQ Bot 不能修改是否允许现场终端编辑资料和是否公开去过的机厅。")
                requested_update[key] = read_boolean(source, key)
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    request_identity = {
        "operation_source": operation_source,
        "profile_id": profile_id,
        "actor_qq": actor_qq,
        "update": requested_update,
    }

    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        connection.commit()
        connection.execute("BEGIN IMMEDIATE")
        snapshot = connection.execute(
            "SELECT device_id, payload, received_at FROM queue_snapshot WHERE id = 1"
        ).fetchone()
        if snapshot is None:
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        existing_command = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        if existing_command is not None:
            existing_payload = json.loads(existing_command["payload"])
            if (
                existing_command["command_type"] != PROFILE_UPDATE_COMMAND
                or existing_payload.get("_request") != request_identity
            ):
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            return jsonify(serialize_command(existing_command)), 200

        if not snapshot_is_online(snapshot):
            return jsonify(
                {"ok": False, "error": "现场终端暂时离线，暂不能修改玩家资料。"}
            ), 503
        snapshot_payload = json.loads(snapshot["payload"])
        if (
            not management_request
            and snapshot_payload.get("onebot_sync_enabled", True) is False
        ):
            return jsonify({"ok": False, "error": "QQ Bot 联动已关闭。"}), 503

        profile_scope_id = active_profile_scope_id(connection)
        profile = connection.execute(
            """
            SELECT profile_id, nickname, gender, default_preference, qq_number,
                   qq_visibility, notification_enabled, notify_queue_changes,
                   notify_playing_position, notify_online_check_in,
                   notify_absence, notify_machine_status,
                   notify_turn, notify_check_in, notify_registration, notify_venue, setup_version,
                   profile_revision, profile_updated_at,
                   terminal_editing_allowed, visited_venues_public
            FROM player_profile
            WHERE device_id = ? AND profile_id = ?
            """,
            (profile_scope_id, profile_id),
        ).fetchone()
        if profile is None:
            return jsonify({"ok": False, "error": "没有找到这份玩家资料。"}), 404
        if not management_request and profile["qq_number"] != actor_qq:
            return jsonify({"ok": False, "error": "只能修改当前 QQ 对应的玩家资料。"}), 403

        desired = {
            "profile_id": profile_id,
            "qq_number": profile["qq_number"] or "",
            "actor_qq": actor_qq,
            "operation_source": operation_source,
            "expected_updated_at": profile["profile_updated_at"],
            "expected_profile_revision": profile["profile_revision"],
            "nickname": requested_update.get("nickname", profile["nickname"]),
            "gender": requested_update.get("gender", profile["gender"]),
            "default_preference": requested_update.get(
                "default_preference", profile["default_preference"]
            ),
            "qq_visibility": requested_update.get(
                "qq_visibility", profile["qq_visibility"]
            ),
            **changed_notice_settings(profile, requested_update),
            # The Bot goes by the older switches until it is rebuilt: unless the four kinds
            # were set, those it did not ask about stay as they are.
            **(
                {}
                if any(field in requested_update for field in NOTICE_SETTING_FIELDS.values())
                else {
                    field: requested_update.get(field, bool(profile[field]))
                    for field in OLDER_NOTICE_FIELDS
                }
            ),
            "terminal_editing_allowed": (
                requested_update.get(
                    "terminal_editing_allowed",
                    bool(profile["terminal_editing_allowed"]),
                )
                if management_request
                else None
            ),
            "visited_venues_public": (
                requested_update.get(
                    "visited_venues_public",
                    bool(profile["visited_venues_public"]),
                )
                if management_request
                else None
            ),
            "setup_version": profile["setup_version"],
            "_request": request_identity,
        }
        if not management_request:
            desired.pop("terminal_editing_allowed", None)
            desired.pop("visited_venues_public", None)

        duplicate_nickname = connection.execute(
            """
            SELECT 1 FROM player_profile
            WHERE device_id = ? AND profile_id != ? AND lower(nickname) = lower(?)
            """,
            (profile_scope_id, profile_id, desired["nickname"]),
        ).fetchone()
        if duplicate_nickname is not None:
            return jsonify({"ok": False, "error": "这个昵称已经用于其他玩家资料。"}), 409

        pending = pending_player_command(
            connection,
            snapshot["device_id"],
            actor_qq=actor_qq,
            profile_id=profile_id,
        )
        if pending is not None:
            return jsonify({"ok": False, "error": "已有一项操作正在等待终端处理。"}), 409

        connection.execute(
            """
            INSERT INTO terminal_command
                (command_id, device_id, command_type, payload, status, created_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                command_id,
                snapshot["device_id"],
                PROFILE_UPDATE_COMMAND,
                json.dumps(desired, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def create_management_profile_delete_command(profile_id: str):
    try:
        profile_id = str(UUID(profile_id))
    except ValueError:
        return jsonify({"ok": False, "error": "玩家资料编号无效。"}), 400
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    allowed_fields = {
        "request_id",
        "expected_profile_revision",
        "expected_updated_at",
        "reason",
        "confirm",
    }
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的删除资料字段。"}), 400
    try:
        command_id = read_uuid(source, "request_id")
        expected_revision = read_integer(
            source, "expected_profile_revision", minimum=1, maximum=2**63 - 1
        )
        expected_updated_at = read_integer(
            source, "expected_updated_at", minimum=1, maximum=2**63 - 1
        )
        reason = read_optional_string(source, "reason", maximum_length=200) or (
            "管理端删除玩家资料"
        )
        if source.get("confirm") is not True:
            raise ValidationError("必须明确确认删除玩家资料。")
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400

    request_identity = {
        "operation_source": "MANAGEMENT_APP",
        "profile_id": profile_id,
        "expected_profile_revision": expected_revision,
        "expected_updated_at": expected_updated_at,
        "reason": reason,
        "confirm": True,
    }
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        existing = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        if existing is not None:
            payload = json.loads(existing["payload"])
            if (
                existing["command_type"] != PROFILE_DELETE_COMMAND
                or payload.get("_request") != request_identity
            ):
                connection.rollback()
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            connection.commit()
            return jsonify(serialize_command(existing)), 200

        snapshot_row = connection.execute(
            """
            SELECT queue_id, device_id, payload, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场终端暂时离线，不能删除玩家资料。"}), 503
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot.get("management_policy_supported", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "当前现场终端不支持管理端删除玩家资料。"}), 409
        if not snapshot.get("management_app_bound", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "请先绑定并接管现场终端设置。"}), 409

        queue_storage_id, profile_scope_id = snapshot_storage_context(snapshot_row, snapshot)
        profile = connection.execute(
            """
            SELECT profile_id, profile_revision, profile_updated_at
            FROM player_profile
            WHERE device_id = ? AND profile_id = ?
            """,
            (profile_scope_id, profile_id),
        ).fetchone()
        if profile is None:
            tombstone = connection.execute(
                """
                SELECT 1 FROM deleted_player_profile
                WHERE profile_scope_id = ? AND profile_id = ?
                """,
                (profile_scope_id, profile_id),
            ).fetchone()
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "PROFILE_ALREADY_DELETED" if tombstone else "PROFILE_NOT_FOUND",
                    "error": "这份玩家资料已经删除。" if tombstone else "没有找到这份玩家资料。",
                }
            ), 404
        if (
            profile["profile_revision"] != expected_revision
            or profile["profile_updated_at"] != expected_updated_at
        ):
            connection.rollback()
            return jsonify(
                {"ok": False, "code": "PROFILE_CONTEXT_CHANGED", "error": "玩家资料已经更新，请刷新后重试。"}
            ), 409
        if find_profile_registration_contexts(
            connection, queue_storage_id, snapshot, profile_id
        ):
            connection.rollback()
            return jsonify({"ok": False, "error": "玩家资料仍关联当前登记，请先退出排队或移除登记后再删除。"}), 409
        pending = connection.execute(
            """
            SELECT 1 FROM terminal_command
            WHERE device_id = ? AND status = 'PENDING'
              AND json_extract(payload, '$.profile_id') = ?
            LIMIT 1
            """,
            (snapshot_row["device_id"], profile_id),
        ).fetchone()
        if pending is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "这份玩家资料已有操作正在等待现场终端处理。"}), 409

        payload = {
            "operation_source": "MANAGEMENT_APP",
            "profile_id": profile_id,
            "expected_updated_at": expected_updated_at,
            "expected_profile_revision": expected_revision,
            "reason": reason,
            "profile_scope_id": profile_scope_id,
            "queue_id": snapshot_row["queue_id"],
            "_queue_storage_id": queue_storage_id,
            "_request": request_identity,
        }
        connection.execute(
            """
            INSERT INTO terminal_command
                (command_id, device_id, command_type, payload, status, created_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                command_id,
                snapshot_row["device_id"],
                PROFILE_DELETE_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def create_management_registration_command():
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    allowed_fields = {
        "request_id",
        "profile_id",
        "expected_queue_id",
        "expected_machine_id",
        "expected_machine_stable_id",
        "expected_machine_configuration_revision",
        "preference",
        "reason",
    }
    if set(source) - allowed_fields:
        return jsonify({"ok": False, "error": "请求包含不支持的创建登记字段。"}), 400
    try:
        command_id = read_uuid(source, "request_id")
        profile_id = str(UUID(read_string(source, "profile_id", maximum_length=36)))
        expected_queue_id = read_uuid(source, "expected_queue_id")
        expected_machine_id = read_optional_machine_id(source, "expected_machine_id")
        expected_machine_stable_id = (
            read_machine_internal_id(source, "expected_machine_stable_id")
            if "expected_machine_stable_id" in source
            else None
        )
        expected_revision = read_integer(
            source,
            "expected_machine_configuration_revision",
            minimum=1,
            maximum=2**63 - 1,
        )
        preference = read_optional_choice(source, "preference", PREFERENCES)
        reason = read_optional_string(source, "reason", maximum_length=200) or (
            "管理端创建登记"
        )
    except (ValidationError, ValueError) as error:
        detail = str(error) if isinstance(error, ValidationError) else "玩家资料编号无效。"
        return jsonify({"ok": False, "error": detail}), 400
    if expected_machine_id is None:
        return jsonify({"ok": False, "error": "expected_machine_id 不能为空。"}), 400

    request_identity = {
        "operation_source": "MANAGEMENT_APP",
        "operation": "CREATE_REGISTRATION",
        "profile_id": profile_id,
        "expected_queue_id": expected_queue_id,
        "expected_machine_id": expected_machine_id,
        "expected_machine_stable_id": expected_machine_stable_id,
        "expected_machine_configuration_revision": expected_revision,
        "preference": preference,
        "reason": reason,
    }
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        existing_command = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        if existing_command is not None:
            existing_payload = json.loads(existing_command["payload"])
            if (
                existing_command["command_type"] != QUEUE_OPERATION_COMMAND
                or existing_payload.get("_request") != request_identity
            ):
                connection.rollback()
                return jsonify({"ok": False, "error": "request_id 已用于其他命令。"}), 409
            connection.commit()
            return jsonify(serialize_command(existing_command)), 200

        snapshot_row = connection.execute(
            """
            SELECT queue_id, device_id, payload, received_at
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if snapshot_row is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "排队终端暂未同步。"}), 404
        snapshot = json.loads(snapshot_row["payload"])
        if not snapshot_is_online(snapshot_row):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场终端暂时离线，暂不能创建登记。"}), 503
        if expected_queue_id != snapshot_row["queue_id"]:
            connection.rollback()
            return jsonify({"ok": False, "error": "现场队列已经更新，请刷新后重试。"}), 409
        if expected_revision != snapshot.get("machine_configuration_revision", 1):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场机台配置已经更新，请刷新后重试。"}), 409
        if not snapshot.get("registration_open", True):
            connection.rollback()
            return jsonify({"ok": False, "error": "现场当前未使用登记排队，暂不能创建登记。"}), 409
        machine = snapshot.get("machines", {}).get(expected_machine_id)
        if not isinstance(machine, dict):
            connection.rollback()
            return jsonify({"ok": False, "error": "目标机台不存在。"}), 409
        machine_stable_id = machine.get("stable_id") or default_machine_stable_id(
            expected_machine_id
        )
        if expected_machine_stable_id is not None and expected_machine_stable_id != machine_stable_id:
            connection.rollback()
            return jsonify({"ok": False, "error": "目标机台已经变化，请刷新后重试。"}), 409
        if not machine.get("operational", False):
            connection.rollback()
            return jsonify({"ok": False, "error": "目标机台已停止使用。"}), 409
        if machine.get("registration_count", 0) >= MAX_REGISTRATIONS_PER_MACHINE:
            connection.rollback()
            return jsonify({"ok": False, "error": "目标机台的登记已满。"}), 409

        queue_storage_id, profile_scope_id = snapshot_storage_context(snapshot_row, snapshot)
        profile = connection.execute(
            """
            SELECT * FROM player_profile
            WHERE device_id = ? AND profile_id = ?
            """,
            (profile_scope_id, profile_id),
        ).fetchone()
        if profile is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "没有找到这份玩家资料。"}), 404
        registration_contexts = find_profile_registration_contexts(
            connection, queue_storage_id, snapshot, profile_id
        )
        if registration_contexts:
            connection.rollback()
            return jsonify({"ok": False, "error": "这名玩家已经有一份正在排队的登记。"}), 409
        capacity = machine_capacity(machine)
        if capacity == 1:
            resolved_preference = "SOLO"
        elif profile["default_preference"] == "ASK_EVERY_TIME":
            if preference not in PREFERENCES:
                connection.rollback()
                return jsonify({"ok": False, "error": "请选择本次游玩偏好。"}), 400
            resolved_preference = preference
        else:
            if preference is not None and preference != profile["default_preference"]:
                connection.rollback()
                return jsonify({"ok": False, "error": "玩家资料的默认游玩偏好已经变化。"}), 409
            resolved_preference = profile["default_preference"]
        pending = connection.execute(
            """
            SELECT 1 FROM terminal_command
            WHERE status = 'PENDING' AND device_id = ?
              AND json_extract(payload, '$.profile_id') = ?
            LIMIT 1
            """,
            (snapshot_row["device_id"], profile_id),
        ).fetchone()
        if pending is not None:
            connection.rollback()
            return jsonify({"ok": False, "error": "这名玩家已有一项操作正在等待终端处理。"}), 409
        payload = {
            "_queue_storage_id": queue_storage_id,
            "queue_id": snapshot_row["queue_id"],
            "machine_configuration_revision": expected_revision,
            "profile_id": profile_id,
            "actor_qq": profile["qq_number"] or "",
            "operation": "CREATE_REGISTRATION",
            "operation_source": "MANAGEMENT_APP",
            "machine_id": expected_machine_id,
            "machine_stable_id": machine_stable_id,
            "preference": resolved_preference,
            "management_reason": reason,
            "management_actor_id": "management-app",
            "_request": request_identity,
        }
        connection.execute(
            """
            INSERT INTO terminal_command
                (command_id, device_id, command_type, payload, status, created_at)
            VALUES (?, ?, ?, ?, 'PENDING', ?)
            """,
            (
                command_id,
                snapshot_row["device_id"],
                QUEUE_OPERATION_COMMAND,
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                now,
            ),
        )
        connection.commit()
        created = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
    return jsonify(serialize_command(created)), 202


def update_management_player_password(profile_id: str):
    try:
        profile_id = str(UUID(profile_id))
    except ValueError:
        return jsonify({"ok": False, "error": "玩家资料编号无效。"}), 400
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    try:
        new_password = validate_player_account_password(source.get("new_password"))
        confirmation = validate_player_account_password(
            source.get("new_password_confirmation")
        )
    except ValidationError as error:
        return jsonify(validation_error_payload(error)), 400
    if new_password != confirmation:
        return jsonify(
            {
                "ok": False,
                "code": "PASSWORD_CONFIRMATION_MISMATCH",
                "error": "两次输入的新密码不一致。",
            }
        ), 400
    now = int(time.time())
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        profile_scope_id = active_profile_scope_id(connection)
        profile = connection.execute(
            """
            SELECT profile_id, web_account_bound
            FROM player_profile
            WHERE device_id = ? AND profile_id = ?
            """,
            (profile_scope_id, profile_id),
        ).fetchone()
        if profile is None:
            connection.rollback()
            return jsonify({"ok": False, "error": "没有找到这份玩家资料。"}), 404
        account = connection.execute(
            """
            SELECT * FROM player_account
            WHERE profile_scope_id = ? AND profile_id = ?
            """,
            (profile_scope_id, profile_id),
        ).fetchone()
        if account is None or not profile["web_account_bound"]:
            connection.rollback()
            return jsonify(
                {"ok": False, "error": "这份玩家资料尚未绑定玩家账户，暂不能修改密码。"}
            ), 409
        salt = secrets.token_bytes(16)
        password_hash = hash_player_account_password(new_password, salt)
        connection.execute(
            """
            UPDATE player_account
            SET password_salt = ?, password_hash = ?,
                password_changed_at = ?, updated_at = ?
            WHERE account_id = ?
            """,
            (salt, password_hash, now, now, account["account_id"]),
        )
        connection.execute(
            """
            UPDATE player_web_session
            SET revoked_at = COALESCE(revoked_at, ?)
            WHERE account_id = ?
            """,
            (now, account["account_id"]),
        )
        delete_push_subscriptions_of_ended_sessions(connection, account["account_id"])
        connection.commit()
    return jsonify(
        {
            "ok": True,
            "profile_id": profile_id,
            "detail": "玩家账户密码已修改，原有登录会话已全部退出。",
        }
    ), 200


def read_bot_command(command_id: str):
    try:
        command_id = str(UUID(command_id))
    except ValueError:
        return jsonify({"ok": False, "error": "命令编号无效。"}), 400
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        expire_pending_commands(connection, int(time.time()))
        row = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        connection.commit()
    if row is None:
        return jsonify({"ok": False, "error": "没有找到这条命令。"}), 404
    return jsonify(serialize_command(row))


def read_terminal_commands():
    device_id = request.headers.get("X-Device-ID", "").strip()
    try:
        instance_id, instance_generation = read_terminal_instance_identity(device_id)
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400
    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        expire_pending_commands(connection, now)
        current_terminal = connection.execute(
            """
            SELECT device_id, instance_id, instance_generation
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if not terminal_instance_matches(
            current_terminal,
            device_id,
            instance_id,
            instance_generation,
        ):
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "STALE_TERMINAL_INSTANCE",
                    "error": TERMINAL_INSTANCE_CONFLICT_DETAIL,
                }
            ), 409
        lease_seconds = max(1, current_app.config["COMMAND_CLAIM_LEASE_SECONDS"])
        command_ids = [
            row["command_id"]
            for row in connection.execute(
                """
                SELECT command_id FROM terminal_command
                WHERE device_id = ? AND status = 'PENDING'
                  AND (
                      claimed_at IS NULL OR claimed_instance IS NULL
                      OR claimed_at <= ?
                  )
                ORDER BY created_at, command_id
                LIMIT 20
                """,
                (device_id, now - lease_seconds),
            ).fetchall()
        ]
        rows = []
        if command_ids:
            placeholders = ",".join("?" for _ in command_ids)
            connection.execute(
                f"""
                UPDATE terminal_command
                SET claimed_at = ?, claimed_terminal = ?, claimed_instance = ?
                WHERE command_id IN ({placeholders})
                  AND device_id = ? AND status = 'PENDING'
                  AND (
                      claimed_at IS NULL OR claimed_instance IS NULL
                      OR claimed_at <= ?
                  )
                """,
                (
                    now,
                    device_id,
                    instance_id,
                    *command_ids,
                    device_id,
                    now - lease_seconds,
                ),
            )
            rows = connection.execute(
                f"""
                SELECT * FROM terminal_command
                WHERE command_id IN ({placeholders})
                  AND device_id = ? AND status = 'PENDING'
                  AND claimed_terminal = ? AND claimed_instance = ?
                  AND claimed_at = ?
                ORDER BY created_at, command_id
                """,
                (*command_ids, device_id, device_id, instance_id, now),
            ).fetchall()
        connection.commit()
    return jsonify({"commands": [serialize_command(row) for row in rows]})


def finalize_player_profile_deletion(
    connection: sqlite3.Connection,
    command: sqlite3.Row,
    *,
    deleted_at: int,
) -> None:
    payload = json.loads(command["payload"])
    profile_id = payload.get("profile_id")
    profile_scope_id = payload.get("profile_scope_id")
    if not isinstance(profile_id, str) or not isinstance(profile_scope_id, str):
        raise RuntimeError("删除玩家资料命令缺少资料范围")
    connection.execute(
        """
        INSERT INTO deleted_player_profile
            (profile_scope_id, profile_id, deleted_at, command_id)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(profile_scope_id, profile_id) DO UPDATE SET
            deleted_at = excluded.deleted_at,
            command_id = excluded.command_id
        """,
        (profile_scope_id, profile_id, deleted_at, command["command_id"]),
    )
    invalidate_player_account_for_profile(
        connection,
        profile_scope_id=profile_scope_id,
        profile_id=profile_id,
        now=deleted_at,
    )
    connection.execute(
        """
        DELETE FROM player_profile_creation_session
        WHERE profile_scope_id = ? AND profile_id = ?
        """,
        (profile_scope_id, profile_id),
    )
    connection.execute(
        """
        DELETE FROM player_binding_session
        WHERE profile_scope_id = ? AND profile_id = ?
        """,
        (profile_scope_id, profile_id),
    )
    connection.execute(
        """
        DELETE FROM pending_player_profile_sync
        WHERE profile_scope_id = ? AND profile_id = ?
        """,
        (profile_scope_id, profile_id),
    )
    connection.execute(
        """
        DELETE FROM current_player_profile
        WHERE profile_scope_id = ? AND profile_id = ?
        """,
        (profile_scope_id, profile_id),
    )
    connection.execute(
        """
        DELETE FROM queue_private_contact
        WHERE player_id = ?
        """,
        (profile_id,),
    )
    connection.execute(
        """
        DELETE FROM queue_event_recipient
        WHERE profile_id = ?
        """,
        (profile_id,),
    )
    connection.execute("DELETE FROM queue_event_notice WHERE profile_id = ?", (profile_id,))
    connection.execute(
        """
        DELETE FROM player_public_id_alias
        WHERE profile_scope_id = ? AND canonical_profile_id = ?
        """,
        (profile_scope_id, profile_id),
    )
    connection.execute(
        """
        DELETE FROM player_profile
        WHERE device_id = ? AND profile_id = ?
        """,
        (profile_scope_id, profile_id),
    )


def complete_terminal_command(command_id: str):
    try:
        command_id = str(UUID(command_id))
    except ValueError:
        return jsonify({"ok": False, "error": "命令编号无效。"}), 400
    source = request.get_json(silent=True)
    if not isinstance(source, dict):
        return jsonify({"ok": False, "error": "请求内容必须是 JSON 对象。"}), 400
    status = source.get("status")
    detail = source.get("detail", "")
    if status not in {"APPLIED", "REJECTED"}:
        return jsonify({"ok": False, "error": "命令结果状态无效。"}), 400
    if not isinstance(detail, str) or len(detail) > 500:
        return jsonify({"ok": False, "error": "命令结果说明无效。"}), 400
    detail = detail.strip()
    result_registration_id = source.get("result_registration_id")
    if result_registration_id is not None:
        if (
            status != "APPLIED"
            or not isinstance(result_registration_id, str)
            or PUBLIC_ID_PATTERN.fullmatch(result_registration_id) is None
        ):
            return jsonify({"ok": False, "error": "命令结果中的登记编号无效。"}), 400
    device_id = request.headers.get("X-Device-ID", "").strip()
    try:
        instance_id, instance_generation = read_terminal_instance_identity(device_id)
    except ValidationError as error:
        return jsonify({"ok": False, "error": str(error)}), 400

    with open_database() as connection:
        connection.execute("BEGIN IMMEDIATE")
        expire_pending_commands(connection, int(time.time()))
        row = connection.execute(
            "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
        ).fetchone()
        if row is None:
            return jsonify({"ok": False, "error": "没有找到这条命令。"}), 404
        if row["device_id"] != device_id:
            connection.rollback()
            return jsonify({"ok": False, "error": "此命令不属于当前终端。"}), 403
        current_terminal = connection.execute(
            """
            SELECT device_id, instance_id, instance_generation
            FROM queue_snapshot WHERE id = 1
            """
        ).fetchone()
        if not terminal_instance_matches(
            current_terminal,
            device_id,
            instance_id,
            instance_generation,
        ):
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "STALE_TERMINAL_INSTANCE",
                    "error": TERMINAL_INSTANCE_CONFLICT_DETAIL,
                }
            ), 409
        late_timeout_result = (
            row["status"] == "REJECTED"
            and row["result_source"] == RESULT_SOURCE_SERVER_TIMEOUT
            and row["claimed_at"] is not None
            and row["claimed_terminal"] == device_id
            and row["claimed_instance"] == instance_id
        )
        result_can_be_written = row["status"] == "PENDING" or late_timeout_result
        if result_can_be_written and row["claimed_instance"] != instance_id:
            connection.rollback()
            return jsonify(
                {
                    "ok": False,
                    "code": "COMMAND_NOT_CLAIMED",
                    "error": "此命令未由当前终端实例领取，请等待终端重新获取。",
                }
            ), 409
        if result_can_be_written:
            connection.execute(
                """
                UPDATE terminal_command
                SET status = ?, completed_at = ?, result_detail = ?,
                    result_registration_id = ?, result_source = ?
                WHERE command_id = ? AND device_id = ?
                  AND (
                      status = 'PENDING'
                      OR (
                          status = 'REJECTED' AND result_source = ?
                          AND claimed_at IS NOT NULL AND claimed_terminal = ?
                          AND claimed_instance = ?
                      )
                  )
                """,
                (
                    status,
                    int(time.time()),
                    detail or None,
                    result_registration_id,
                    RESULT_SOURCE_TERMINAL,
                    command_id,
                    device_id,
                    RESULT_SOURCE_SERVER_TIMEOUT,
                    device_id,
                    instance_id,
                ),
            )
            if status == "APPLIED" and row["command_type"] == PROFILE_DELETE_COMMAND:
                finalize_player_profile_deletion(
                    connection,
                    row,
                    deleted_at=int(time.time()),
                )
            if status == "APPLIED" and row["command_type"] == QUEUE_OPERATION_COMMAND:
                record_explanation_shown_for_applied_command(connection, row)
            connection.commit()
            row = connection.execute(
                "SELECT * FROM terminal_command WHERE command_id = ?", (command_id,)
            ).fetchone()
        else:
            connection.commit()
    return jsonify(serialize_command(row))


def expire_pending_commands(connection: sqlite3.Connection, now: int) -> None:
    timeout_seconds = max(1, current_app.config["COMMAND_TIMEOUT_SECONDS"])
    connection.execute(
        """
        UPDATE terminal_command
        SET status = 'REJECTED', completed_at = ?,
            result_detail = ?, result_source = ?
        WHERE status = 'PENDING' AND created_at <= ?
        """,
        (
            now,
            COMMAND_TIMEOUT_DETAIL,
            RESULT_SOURCE_SERVER_TIMEOUT,
            now - timeout_seconds,
        ),
    )
    retention_seconds = max(1, current_app.config["COMMAND_RETENTION_SECONDS"])
    connection.execute(
        """
        DELETE FROM terminal_command
        WHERE status != 'PENDING' AND completed_at IS NOT NULL AND completed_at <= ?
        """,
        (now - retention_seconds,),
    )


def serialize_command(row: sqlite3.Row) -> dict[str, Any]:
    payload = json.loads(row["payload"])
    payload.pop("_queue_storage_id", None)
    return {
        "command_id": row["command_id"],
        "type": row["command_type"],
        "payload": payload,
        "status": row["status"],
        "created_at": row["created_at"] * 1000,
        "claimed_at": row["claimed_at"] * 1000 if row["claimed_at"] else None,
        "claimed_terminal": row["claimed_terminal"],
        "claimed_instance": row["claimed_instance"],
        "completed_at": row["completed_at"] * 1000 if row["completed_at"] else None,
        "result_source": row["result_source"],
        "result_detail": row["result_detail"],
        "result_registration_id": row["result_registration_id"],
    }


def profile_allows_event_notification(
    settings: sqlite3.Row | None,
    event_type: str,
    notification_categories: list[str] | None = None,
) -> bool:
    if (
        settings is None
        or not settings["notification_enabled"]
    ):
        return False
    categories = notification_categories or [notification_category_for_event_type(event_type)]
    return any(bool(settings[notification_field_for_category(category)]) for category in categories)


def profile_allows_event_in_app(
    settings: sqlite3.Row | None,
    event_type: str,
    notification_categories: list[str] | None = None,
) -> bool:
    """Whether the player app is given an event of a terminal that sends no notices of its own.

    The four kinds decide. 游玩位置变化 alone is the round moving on, which no longer notifies
    anybody: the app works out 即将轮到 and 现在轮到本人游玩 by itself.
    """
    if settings is None or not settings["notification_enabled"]:
        return False
    kinds = notice_settings(settings)
    categories = notification_categories or [notification_category_for_event_type(event_type)]
    return any(
        kinds[field]
        for category in categories
        if (field := {
            "QUEUE_CHANGES": "notify_registration",
            "ABSENCE": "notify_registration",
            "ONLINE_CHECK_IN": "notify_check_in",
            "MACHINE_STATUS": "notify_venue",
        }.get(category))
        is not None
    )


def store_event_notices(
    connection: sqlite3.Connection,
    *,
    queue_storage_id: str,
    event: dict[str, Any],
    event_contacts: dict[str, dict[str, Any]],
    previous_queue_contacts: dict[str, dict[str, Any]],
    notification_settings: dict[str, sqlite3.Row],
    arrived_registration_ids: set[str],
    now: int,
) -> list[dict[str, Any]]:
    """Keeps what each player is told of an event, as far as their settings ask for it.

    Answers what it kept, for the website's push notifications (queue_notice_pushes).
    """
    rows = []
    for position, notice in enumerate(event["player_notices"]):
        if notice["kind"] == "PLAYING" and notice["registration_id"] in arrived_registration_ids:
            # The system moved it to the other machine of its pair, which says the same and more.
            continue
        if notice["registration_id"] is None:
            contacts = list((previous_queue_contacts or {}).values())
        else:
            contact = event_contacts.get(notice["registration_id"])
            contacts = [contact] if contact is not None else []
        for contact in contacts:
            settings = notification_settings.get(contact["player_id"])
            if (
                settings is None
                or not settings["notification_enabled"]
                or not notice_settings(settings)[NOTICE_SETTING_FIELDS[notice["category"]]]
            ):
                continue
            rows.append(
                (
                    queue_storage_id,
                    event["event_id"],
                    position,
                    contact["registration_id"],
                    contact["player_id"],
                    contact["qq_number"],
                    notice["kind"],
                    notice["category"],
                    notice["topic"],
                    notice["title"],
                    notice["text"],
                    notice["later_text"],
                    int(notice["quiet"]),
                    now,
                )
            )
    connection.executemany(
        """
        INSERT OR IGNORE INTO queue_event_notice
            (queue_id, event_id, position, registration_id, profile_id, qq_number,
             kind, category, topic, title, text, later_text, quiet, stored_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    return [
        {
            "queue_id": row[0],
            "event_id": row[1],
            "position": row[2],
            "registration_id": row[3],
            "profile_id": row[4],
            "category": row[7],
            "topic": row[8],
            "title": row[9],
            "text": row[10],
            "quiet": bool(row[12]),
            "occurred_at": event["occurred_at"],
        }
        for row in rows
    ]


def notification_category_for_event_type(event_type: str) -> str:
    if event_type == "PLAYING_CHANGED":
        return "PLAYING_POSITION"
    if event_type in {
        "ONLINE_REGISTRATION_ADDED",
        "ONLINE_CHECK_IN_COMPLETED",
        "ONLINE_CHECK_IN_TIMED_OUT",
        "ONLINE_CHECK_IN_MISSED",
    }:
        return "ONLINE_CHECK_IN"
    if event_type in {
        "NO_SHOW_DEFERRED",
        "NO_SHOW_MOVED_TO_TAIL",
        "NO_SHOW_REMOVED",
        "TEMPORARY_AWAY_EXPIRED",
        "ABSENCE_CHANGED",
    }:
        return "ABSENCE"
    if event_type in {
        "MACHINE_STOPPED",
        "MACHINE_RESTORED",
        "REGISTRATION_OPENED",
        "REGISTRATION_CLOSED",
    }:
        return "MACHINE_STATUS"
    return "QUEUE_CHANGES"


def notification_field_for_category(category: str) -> str:
    return {
        "QUEUE_CHANGES": "notify_queue_changes",
        "PLAYING_POSITION": "notify_playing_position",
        "ONLINE_CHECK_IN": "notify_online_check_in",
        "ABSENCE": "notify_absence",
        "MACHINE_STATUS": "notify_machine_status",
    }[category]


def stored_event_notification_categories(row: sqlite3.Row) -> list[str]:
    try:
        categories = json.loads(row["notification_categories"])
    except (TypeError, ValueError, json.JSONDecodeError):
        categories = []
    valid = [
        category
        for category in categories
        if category in PUBLIC_NOTIFICATION_CATEGORIES
    ] if isinstance(categories, list) else []
    return valid or [notification_category_for_event_type(row["event_type"])]


def cleanup_expired_event_recipients(
    connection: sqlite3.Connection, now: int
) -> None:
    retention_seconds = max(
        1, current_app.config["EVENT_RECIPIENT_RETENTION_SECONDS"]
    )
    for table in ("queue_event_recipient", "queue_event_notice"):
        connection.execute(
            f"DELETE FROM {table} WHERE stored_at <= ?",
            (now - retention_seconds,),
        )


def index_snapshot_registrations(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for machine_id, machine in snapshot.get("machines", {}).items():
        machine_context = {
            "machine_stable_id": machine.get("stable_id")
            or default_machine_stable_id(machine_id),
            "machine_name": machine["name"],
            "machine_operational": machine["operational"],
            "machine_stop_reason": machine["stop_reason"],
            "machine_stop_reason_detail": machine["stop_reason_detail"],
            "playing_started_at": machine["playing_started_at"],
        }
        for registration in machine.get("playing", []):
            indexed[registration["registration_id"]] = {
                "registration": registration,
                "position_registrations": machine.get("playing", []),
                "machine_id": machine_id,
                "position": "PLAYING",
                "position_index": None,
                "estimated_wait_minutes": 0 if machine["operational"] else None,
                "estimated_wait_uncertain": False,
                "estimated_wait_upper_minutes": None,
                **machine_context,
            }
        for waiting_position in machine.get("waiting_positions", []):
            for registration in waiting_position.get("registrations", []):
                # The registration's own wait where the terminal sent one that differs from
                # its position's; snapshots stored before it existed leave it out.
                own_minutes = registration.get("own_estimated_wait_minutes")
                if own_minutes is not None:
                    estimated_wait_minutes = own_minutes
                    estimated_wait_uncertain = bool(
                        registration.get("own_estimated_wait_uncertain", False)
                    )
                    estimated_wait_upper_minutes = registration.get(
                        "own_estimated_wait_upper_minutes"
                    )
                else:
                    estimated_wait_minutes = waiting_position["estimated_wait_minutes"]
                    # Snapshots stored before the flag existed leave it out.
                    estimated_wait_uncertain = bool(
                        waiting_position.get("estimated_wait_uncertain", False)
                        and estimated_wait_minutes is not None
                    )
                    estimated_wait_upper_minutes = waiting_position.get(
                        "estimated_wait_upper_minutes"
                    )
                indexed[registration["registration_id"]] = {
                    "registration": registration,
                    "position_registrations": waiting_position.get("registrations", []),
                    "common_play_preview": waiting_position.get(
                        "common_play_preview"
                    ),
                    "machine_id": machine_id,
                    "position": "WAITING",
                    "position_index": waiting_position["index"],
                    "estimated_wait_minutes": estimated_wait_minutes,
                    "estimated_wait_uncertain": estimated_wait_uncertain,
                    "estimated_wait_upper_minutes": estimated_wait_upper_minutes,
                    "estimated_wait_is_own": own_minutes is not None,
                    **machine_context,
                }
    return indexed


def public_capabilities(
    snapshot: dict[str, Any] | None = None,
    terminal_online: bool = False,
) -> dict[str, Any]:
    remote_actions = bool(
        snapshot
        and terminal_online
        and snapshot.get("website_remote_enabled", False)
    )
    online_registration = bool(
        remote_actions
        and snapshot.get("registration_open", True)
        and online_registration_allowed(snapshot)
    )
    # The remote operations the terminal has declared, while the website may send any; the
    # website offers 轮空一次 and the passing tick box only where they are named. Older
    # servers leave this out.
    queue_operations = (
        list(snapshot.get("supported_queue_operations") or []) if remote_actions else []
    )
    return {
        "public_logs": True,
        "local_self_marking": True,
        "registration_qq": True,
        "remote_actions": remote_actions,
        "online_registration": online_registration,
        "queue_operations": queue_operations,
        # Whether a member of a fixed pair may send SET_ALLOWS_PASSING; the website shows the
        # pair's tick box only then. Like queue_operations, only while it can be acted on.
        "fixed_pair_passing_supported": bool(
            remote_actions and fixed_pair_passing_supported(snapshot)
        ),
        "transport": "polling",
    }


def online_registration_allowed(snapshot: dict[str, Any]) -> bool:
    queue_rules = snapshot.get("queue_rules")
    rule_allows = not isinstance(queue_rules, dict) or queue_rules.get(
        "allow_online_registration", True
    ) is not False
    return rule_allows and not snapshot_in_closing_grace(snapshot)


def snapshot_in_closing_grace(snapshot: dict[str, Any]) -> bool:
    business_hours = snapshot.get("business_hours")
    return isinstance(business_hours, dict) and business_hours.get(
        "closing_grace", False
    ) is True


def takeover_changes_queue_context(
    current_snapshot: dict[str, Any] | None,
    incoming_snapshot: dict[str, Any],
) -> bool:
    if not isinstance(current_snapshot, dict):
        return True
    if current_snapshot.get("queue_id") != incoming_snapshot.get("queue_id"):
        return True
    return snapshot_machine_identity(current_snapshot) != snapshot_machine_identity(
        incoming_snapshot
    )


def snapshot_machine_identity(snapshot: dict[str, Any]) -> dict[str, str]:
    machines = snapshot.get("machines")
    if not isinstance(machines, dict):
        return {}
    return {
        machine_id: (
            machine.get("stable_id")
            if isinstance(machine, dict) and isinstance(machine.get("stable_id"), str)
            else default_machine_stable_id(machine_id)
        )
        for machine_id, machine in machines.items()
    }


def read_terminal_instance_identity(device_id: str) -> tuple[str, int]:
    instance_id = request.headers.get("X-Terminal-Instance-ID", "").strip()
    generation_source = request.headers.get(
        "X-Terminal-Instance-Generation", ""
    ).strip()
    if not instance_id and not generation_source:
        # Terminals from before runtime-instance coordination use their stable device ID.
        return device_id, 0
    if not instance_id or not generation_source:
        raise ValidationError("终端运行实例信息不完整。")
    try:
        instance_id = str(UUID(instance_id))
    except ValueError as error:
        raise ValidationError("终端运行实例编号无效。") from error
    try:
        instance_generation = int(generation_source)
    except ValueError as error:
        raise ValidationError("终端运行实例代次无效。") from error
    if instance_generation < 1 or instance_generation > 2**63 - 1:
        raise ValidationError("终端运行实例代次无效。")
    return instance_id, instance_generation


def terminal_instance_matches(
    snapshot: sqlite3.Row | None,
    device_id: str,
    instance_id: str,
    instance_generation: int,
) -> bool:
    return bool(
        snapshot is not None
        and snapshot["device_id"] == device_id
        and snapshot["instance_id"] == instance_id
        and snapshot["instance_generation"] == instance_generation
    )


def authorize_terminal():
    expected_token = configured_auth_token("SYNC_TOKEN", "BOT_TOKEN")
    if expected_token is None:
        return jsonify({"ok": False, "error": "服务器认证配置无效。"}), 503

    authorization = request.headers.get("Authorization", "")
    supplied_token = authorization[7:] if authorization.startswith("Bearer ") else ""
    try:
        supplied_token_bytes = supplied_token.encode("utf-8")
    except UnicodeEncodeError:
        supplied_token_bytes = b""
    if not hmac.compare_digest(supplied_token_bytes, expected_token):
        return jsonify({"ok": False, "error": "终端认证失败，请核对终端同步令牌。"}), 401

    allowed_device_id = current_app.config["ALLOWED_DEVICE_ID"]
    supplied_device_id = request.headers.get("X-Device-ID", "").strip()
    if allowed_device_id and not hmac.compare_digest(supplied_device_id, allowed_device_id):
        return jsonify({"ok": False, "error": "此终端未获准同步。"}), 403
    return None


def authorize_terminal_venue():
    """Bind schema 8 private terminal operations to the verified venue.

    Schema 1-7 clients predate venue identity and remain supported by the
    single-venue compatibility path. A schema 8 client must provide the active
    venue ID so replacing a service behind the same URL cannot expose another
    venue's private profiles or commands during the next identity probe window.
    """
    schema_header = request.headers.get("X-Queue-Schema-Version", "").strip()
    try:
        schema_version = int(schema_header)
    except ValueError:
        return jsonify({"ok": False, "error": "队列协议版本无效。"}), 400
    if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        return jsonify({"ok": False, "error": "不支持的队列协议版本"}), 400
    if schema_version < 8:
        return None

    submitted_venue_id = request.headers.get("X-Queue-Venue-ID", "").strip()
    try:
        submitted_venue_id = str(UUID(submitted_venue_id))
    except (TypeError, ValueError):
        return jsonify(
            {
                "ok": False,
                "code": "VENUE_ID_REQUIRED",
                "error": "终端尚未提供已核对的机厅 ID，私有资料和远程操作已暂停。",
            }
        ), 409
    with open_database() as connection:
        venue = read_active_venue(connection)
    if submitted_venue_id != venue["venue_id"]:
        return jsonify(
            {
                "ok": False,
                "code": "VENUE_MISMATCH",
                "error": (
                    "终端绑定的机厅与当前服务器不一致。为防止读取其他机厅的数据或执行其他机厅的操作，"
                    "私有资料和远程操作已暂停，请在设置中核对服务器与机厅。"
                ),
            }
        ), 409
    return None


def authorize_bot():
    expected_token = configured_auth_token("BOT_TOKEN", "SYNC_TOKEN")
    if expected_token is None:
        return jsonify({"ok": False, "error": "服务器认证配置无效。"}), 503

    authorization = request.headers.get("Authorization", "")
    supplied_token = authorization[7:] if authorization.startswith("Bearer ") else ""
    try:
        supplied_token_bytes = supplied_token.encode("utf-8")
    except UnicodeEncodeError:
        supplied_token_bytes = b""
    if not hmac.compare_digest(supplied_token_bytes, expected_token):
        return jsonify({"ok": False, "error": "Bot 认证失败。"}), 401
    return None


def authorize_bot_link():
    authorization_error = authorize_bot()
    if authorization_error is not None:
        return authorization_error
    with open_database() as connection:
        row = connection.execute(
            "SELECT payload FROM queue_snapshot WHERE id = 1"
        ).fetchone()
    if row is not None:
        snapshot = json.loads(row["payload"])
        if snapshot.get("onebot_sync_enabled", True) is False:
            return jsonify({"ok": False, "error": "QQ Bot 联动已关闭。"}), 503
    return None


def authorize_management():
    """Authenticate the management app with its own high-entropy token.

    Management access is deliberately separate from terminal and Bot access. A
    deployment that accidentally configures the same token for two roles is
    rejected instead of silently widening either credential's permissions.
    """
    expected_token = configured_management_auth_token()
    if expected_token is None:
        return jsonify({"ok": False, "error": "管理端鉴权配置无效。"}), 503

    authorization = request.headers.get("Authorization", "")
    supplied_token = authorization[7:] if authorization.startswith("Bearer ") else ""
    try:
        supplied_token_bytes = supplied_token.encode("utf-8")
    except UnicodeEncodeError:
        supplied_token_bytes = b""
    if not hmac.compare_digest(supplied_token_bytes, expected_token):
        return jsonify({"ok": False, "error": "管理端认证失败，请核对管理令牌。"}), 401
    return None


def configured_auth_token(token_key: str, other_token_key: str) -> bytes | None:
    token = current_app.config.get(token_key)
    if not isinstance(token, str):
        return None
    try:
        token_bytes = token.encode("utf-8")
    except UnicodeEncodeError:
        return None
    if len(token_bytes) < 32:
        return None

    other_token = current_app.config.get(other_token_key)
    if isinstance(other_token, str) and other_token:
        try:
            other_token_bytes = other_token.encode("utf-8")
        except UnicodeEncodeError:
            other_token_bytes = b""
        if hmac.compare_digest(token_bytes, other_token_bytes):
            return None
    return token_bytes


def configured_management_auth_token() -> bytes | None:
    token = current_app.config.get("MANAGEMENT_TOKEN")
    if not isinstance(token, str):
        return None
    try:
        token_bytes = token.encode("utf-8")
    except UnicodeEncodeError:
        return None
    if len(token_bytes) < 32:
        return None
    for other_key in ("SYNC_TOKEN", "BOT_TOKEN"):
        other_token = current_app.config.get(other_key)
        if not isinstance(other_token, str) or not other_token:
            continue
        try:
            other_token_bytes = other_token.encode("utf-8")
        except UnicodeEncodeError:
            other_token_bytes = b""
        if hmac.compare_digest(token_bytes, other_token_bytes):
            return None
    return token_bytes


def normalize_snapshot(payload: dict[str, Any], device_id: str) -> dict[str, Any]:
    schema_version = read_integer(payload, "schema_version", minimum=1)
    if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        raise ValidationError("不支持的队列数据版本")

    queue_id = read_uuid(payload, "queue_id")
    revision = read_integer(payload, "revision", minimum=1, maximum=2**63 - 1)
    machine_configuration_revision = (
        read_integer(
            payload,
            "machine_configuration_revision",
            minimum=1,
            maximum=2**63 - 1,
        )
        if schema_version >= 6
        else 1
    )
    captured_at = read_integer(payload, "captured_at", minimum=1)
    registration_open = read_boolean(payload, "registration_open")
    website_remote_enabled = payload.get("website_remote_enabled", False)
    if type(website_remote_enabled) is not bool:
        raise ValidationError("website_remote_enabled 必须是布尔值。")
    onebot_sync_enabled = payload.get("onebot_sync_enabled", True)
    if type(onebot_sync_enabled) is not bool:
        raise ValidationError("onebot_sync_enabled 必须是布尔值。")
    # 1.1.0 terminals show the on-site codes (S7) and carry out the check-ins they open.
    on_site_code_supported = payload.get("on_site_code_supported", False)
    if type(on_site_code_supported) is not bool:
        raise ValidationError("on_site_code_supported 必须是布尔值。")
    player_notices_supported = payload.get("player_notices_supported", False)
    if type(player_notices_supported) is not bool:
        raise ValidationError("player_notices_supported 必须是布尔值。")
    online_check_in = normalize_online_check_in(payload.get("online_check_in"))
    queue_rules = normalize_public_queue_rules(payload.get("queue_rules"))
    terminal_policy = normalize_terminal_policy(
        payload,
        queue_rules=queue_rules,
        onebot_sync_enabled=onebot_sync_enabled,
    )
    terminal_settings = normalize_terminal_settings(payload)
    business_hours = normalize_public_business_hours(payload.get("business_hours"))
    terminal = payload.get("terminal")
    if not isinstance(terminal, dict):
        raise ValidationError("terminal 必须是对象。")
    app_version = read_optional_string(terminal, "app_version", maximum_length=32)
    # The build number, which the update check compares (terminal 1.0.2 and later).
    app_build = read_optional_integer(terminal, "app_build", minimum=1, maximum=2_000_000_000)
    terminal_name = (
        read_optional_string(terminal, "name", maximum_length=MAX_TERMINAL_NAME_CHARACTERS)
        if schema_version >= 8
        else None
    )
    venue = normalize_submitted_venue(payload.get("venue")) if schema_version >= 8 else None

    machines_source = payload.get("machines")
    if not isinstance(machines_source, dict):
        raise ValidationError("machines 必须是对象。")
    configured_machine_ids = list(MACHINE_NAMES)[: len(machines_source)]
    if (
        not 1 <= len(machines_source) <= MAX_MACHINE_COUNT
        or set(machines_source) != set(configured_machine_ids)
    ):
        raise ValidationError("机台必须按 A 至 J 的顺序连续配置 1 至 10 台。")

    machine_groups, default_machine_group_id = normalize_machine_groups(
        payload,
        configured_machine_ids=configured_machine_ids,
        schema_version=schema_version,
    )
    valid_machine_group_ids = {group["id"] for group in machine_groups}

    machines = {
        machine_id: normalize_machine(
            machine_id,
            machines_source[machine_id],
            allow_custom_name=schema_version >= 2,
            schema_version=schema_version,
            valid_machine_group_ids=valid_machine_group_ids,
        )
        for machine_id in configured_machine_ids
    }
    stable_machine_ids = [machine["stable_id"] for machine in machines.values()]
    if len(stable_machine_ids) != len(set(stable_machine_ids)):
        raise ValidationError("机台稳定标识不能重复。")
    used_machine_group_ids = {machine["group_id"] for machine in machines.values()}
    if used_machine_group_ids != valid_machine_group_ids:
        raise ValidationError("每个机台分组都必须至少包含一台机台。")
    registration_ids = [
        registration["registration_id"]
        for machine in machines.values()
        for registration in all_machine_registrations(machine)
    ]
    if len(registration_ids) != len(set(registration_ids)):
        raise ValidationError("登记公开编号不能重复。")
    known_registration_ids = set(registration_ids)
    # passing_over only decides what is shown. An id that is not in this snapshot (the passed
    # registration left while the pair that passed it played) is dropped; refusing the whole
    # upload for it once kept the queue page out of date until the round ended (review
    # 2026-11-27).
    for machine in machines.values():
        for registration in all_machine_registrations(machine):
            registration["passing_over"] = [
                passed_id
                for passed_id in registration["passing_over"]
                if passed_id in known_registration_ids
            ]
    supported_queue_operations = normalize_supported_queue_operations(
        payload.get("supported_queue_operations")
    )
    # Whether the terminal lets a fixed pair allow passing; see fixed_pair_passing_supported.
    snapshot_fixed_pair_passing_supported = read_optional_flag(
        payload, "fixed_pair_passing_supported"
    )
    validate_paired_machines(machines)
    paired_machine_queue_settings = normalize_snapshot_paired_machine_queue_settings(
        payload.get("paired_machine_queue_settings"), machines
    )

    recent_events = normalize_public_events(payload.get("recent_events", []))
    private_player_profiles = (
        normalize_private_profiles(
            payload.get("private_player_profiles", []),
            schema_version=schema_version,
        )
        if schema_version >= 3
        else None
    )
    private_player_contacts = normalize_private_contacts(
        payload.get("private_player_contacts", []) if schema_version >= 3 else [],
        machines,
        private_player_profiles or [],
        recent_events,
    )
    attach_public_registration_contacts(machines, private_player_contacts)

    return {
        "schema_version": PUBLIC_SCHEMA_VERSION,
        "queue_id": queue_id,
        "revision": revision,
        "machine_configuration_revision": machine_configuration_revision,
        "captured_at": captured_at,
        "registration_open": registration_open,
        "website_remote_enabled": website_remote_enabled,
        "onebot_sync_enabled": onebot_sync_enabled,
        "on_site_code_supported": on_site_code_supported,
        "player_notices_supported": player_notices_supported,
        "online_check_in": online_check_in,
        "queue_rules": queue_rules,
        "management_policy_supported": terminal_policy["supported"],
        "management_app_bound": terminal_policy["management_app_bound"],
        "management_policy_revision": terminal_policy["revision"],
        "management_policy": terminal_policy["policy"],
        "management_settings_supported": terminal_settings["supported"],
        "management_settings_revision": terminal_settings["revision"],
        "show_common_play_preview": terminal_settings["show_common_play_preview"],
        "registration_control_open": terminal_settings["registration_control_open"],
        "business_hours_settings": terminal_settings["business_hours"],
        "business_hours": business_hours,
        "terminal": {
            "id": device_id,
            "name": terminal_name,
            "online": True,
            "app_version": app_version,
            "app_build": app_build,
            "last_seen_at": captured_at,
        },
        "venue": venue,
        "machine_groups": machine_groups,
        "default_machine_group_id": default_machine_group_id,
        "machines": machines,
        "paired_machine_queue_settings": paired_machine_queue_settings,
        "supported_queue_operations": supported_queue_operations,
        "fixed_pair_passing_supported": snapshot_fixed_pair_passing_supported,
        "recent_events": recent_events,
        "private_player_contacts": private_player_contacts,
        "private_player_profiles": private_player_profiles,
    }


def normalize_private_profiles(
    source: Any, *, schema_version: int
) -> list[dict[str, Any]]:
    if not isinstance(source, list):
        raise ValidationError("private_player_profiles 必须是数组。")
    if len(source) > MAX_PLAYER_PROFILES:
        raise ValidationError("玩家资料数量超过限制。")

    profiles = []
    for value in source:
        if not isinstance(value, dict):
            raise ValidationError("private_player_profiles 包含无效资料。")
        qq_number = value.get("qq_number")
        if qq_number is not None and (
            not isinstance(qq_number, str)
            or QQ_NUMBER_PATTERN.fullmatch(qq_number) is None
        ):
            raise ValidationError("玩家资料 QQ 号必须是 5 至 12 位数字。")
        if schema_version >= 5:
            qq_visibility = read_choice(value, "qq_visibility", QQ_VISIBILITIES)
            notification_enabled = read_boolean(value, "notification_enabled")
            notify_queue_changes = read_boolean(value, "notify_queue_changes")
            notify_playing_position = read_boolean(value, "notify_playing_position")
            notify_online_check_in = read_boolean(value, "notify_online_check_in")
            notify_absence = read_boolean(value, "notify_absence")
            notify_machine_status = read_boolean(value, "notify_machine_status")
            # Terminals after 1.1.0 say the four kinds as well.
            four_kinds = (
                {
                    field: read_boolean(value, field)
                    for field in NOTICE_SETTING_FIELDS.values()
                }
                if any(field in value for field in NOTICE_SETTING_FIELDS.values())
                else {field: None for field in NOTICE_SETTING_FIELDS.values()}
            )
            setup_version = read_integer(
                value, "setup_version", minimum=0, maximum=2**31 - 1
            )
            profile_revision = read_integer(
                value, "profile_revision", minimum=1, maximum=2**63 - 1
            )
        else:
            qq_visibility = "TERMINAL_ONLY"
            notification_enabled = True
            notify_queue_changes = True
            notify_playing_position = False
            notify_online_check_in = True
            notify_absence = True
            notify_machine_status = False
            four_kinds = {field: None for field in NOTICE_SETTING_FIELDS.values()}
            setup_version = 0
            profile_revision = 1
        public_player_id = (
            read_optional_player_public_id(value, "public_player_id")
            if schema_version >= 8
            else None
        )
        if schema_version >= 8:
            avatar_reference = avatar_reference_from_wire(value.get("avatar_url"))
            if avatar_reference is not None:
                avatar_path = (
                    Path(current_app.config["PLAYER_AVATAR_DIRECTORY"])
                    / f"{avatar_reference}.webp"
                )
                if not avatar_path.is_file():
                    raise ValidationError("玩家资料头像不存在。")
            web_account_bound = (
                read_boolean(value, "web_account_bound")
                if "web_account_bound" in value else False
            )
            terminal_editing_allowed = (
                read_boolean(value, "terminal_editing_allowed")
                if "terminal_editing_allowed" in value else True
            )
            visited_venues_public = (
                read_boolean(value, "visited_venues_public")
                if "visited_venues_public" in value else True
            )
            web_profile_revision = (
                read_integer(
                    value, "web_profile_revision", minimum=0, maximum=2**63 - 1
                )
                if "web_profile_revision" in value else 0
            )
        else:
            avatar_reference = None
            web_account_bound = False
            terminal_editing_allowed = True
            visited_venues_public = True
            web_profile_revision = 0
        # Whether the player has been shown the explanation of letting the system arrange a
        # registration between the two machines of a pair. The terminal sends it only when
        # it is true, in every schema version.
        paired_machine_queueing_introduced = (
            read_boolean(value, "paired_machine_queueing_introduced")
            if "paired_machine_queueing_introduced" in value else False
        )
        # The player's last answer to the passing tick box (2026-11-26); older terminals
        # leave it out.
        last_allows_passing = (
            read_boolean(value, "last_allows_passing")
            if "last_allows_passing" in value else False
        )
        # Whether the player has been shown the explanation of letting others pass
        # (2026-11-27). Like paired_machine_queueing_introduced, sent only when true.
        passing_introduced = (
            read_boolean(value, "passing_introduced")
            if "passing_introduced" in value else False
        )
        # The machine the profile joined last and when (join-flow-redesign-2026-12): sent
        # together once known; older terminals leave both out.
        last_joined_machine = read_optional_string(value, "last_joined_machine", maximum_length=32)
        last_joined_at = read_optional_integer(value, "last_joined_at", minimum=1)
        if last_joined_machine is not None and MACHINE_INTERNAL_ID_PATTERN.fullmatch(last_joined_machine) is None:
            raise ValidationError("last_joined_machine 必须是机台内部编号。")
        if (last_joined_machine is None) != (last_joined_at is None):
            raise ValidationError("last_joined_machine 和 last_joined_at 必须同时提供。")
        last_used_at = read_optional_integer(value, "last_used_at", minimum=1)
        recent_usage_at = normalize_recent_usage_history(
            value.get("recent_usage_at") if "recent_usage_at" in value else None,
            last_used_at=last_used_at,
        )
        profiles.append(
            {
                "profile_id": read_uuid(value, "profile_id"),
                "nickname": read_string(value, "nickname", maximum_length=18),
                "gender": read_choice(value, "gender", PLAYER_GENDERS),
                "default_preference": read_choice(
                    value, "default_preference", PROFILE_PREFERENCES
                ),
                "qq_number": qq_number,
                "usage_count": read_integer(
                    value, "usage_count", minimum=0, maximum=2**31 - 1
                ),
                "last_used_at": last_used_at,
                "recent_usage_at": recent_usage_at,
                "qq_visibility": qq_visibility,
                "notification_enabled": notification_enabled,
                "notify_queue_changes": notify_queue_changes,
                "notify_playing_position": notify_playing_position,
                "notify_online_check_in": notify_online_check_in,
                "notify_absence": notify_absence,
                "notify_machine_status": notify_machine_status,
                **four_kinds,
                "setup_version": setup_version,
                "profile_revision": profile_revision,
                "public_player_id": public_player_id,
                "avatar_reference": avatar_reference,
                "web_account_bound": web_account_bound,
                "terminal_editing_allowed": terminal_editing_allowed,
                "visited_venues_public": visited_venues_public,
                "web_profile_revision": web_profile_revision,
                "paired_machine_queueing_introduced": paired_machine_queueing_introduced,
                "last_allows_passing": last_allows_passing,
                "passing_introduced": passing_introduced,
                "last_joined_machine": last_joined_machine,
                "last_joined_at": last_joined_at,
                "legacy_revision": schema_version < 5,
                "created_at": read_integer(value, "created_at", minimum=1),
                "updated_at": read_integer(value, "updated_at", minimum=1),
            }
        )
    profile_ids = [profile["profile_id"] for profile in profiles]
    if len(profile_ids) != len(set(profile_ids)):
        raise ValidationError("玩家资料编号不能重复。")
    nickname_keys = [profile["nickname"].casefold() for profile in profiles]
    if len(nickname_keys) != len(set(nickname_keys)):
        raise ValidationError("玩家资料昵称不能重复。")
    qq_numbers = [profile["qq_number"] for profile in profiles if profile["qq_number"]]
    if len(qq_numbers) != len(set(qq_numbers)):
        raise ValidationError("玩家资料 QQ 号不能重复。")
    return profiles


def first_usage_of_each_day(timestamps: Any) -> list[int]:
    """
    The first time of each business day (from 5 in the morning, China time), the newest days.

    Several registrations on one day are one visit for the terminal's 推荐排序; keeping each of
    them would push the older days out (docs/plans/recommended-order-2026-11.md).
    """
    days: dict[int, int] = {}
    for value in sorted(set(timestamps)):
        days.setdefault((value + 3 * 3_600_000) // 86_400_000, value)
    return sorted(days.values())[-MAX_RECENT_PLAYER_USAGE_EVENTS:]


def normalize_recent_usage_history(
    source: Any, *, last_used_at: int | None
) -> list[int] | None:
    if source is None:
        return None
    if not isinstance(source, list):
        raise ValidationError("玩家资料近期使用记录必须是数组。")
    if len(source) > MAX_RECENT_PLAYER_USAGE_EVENTS:
        raise ValidationError("玩家资料近期使用记录数量超过限制。")
    timestamps = [
        read_integer(
            {"used_at": value},
            "used_at",
            minimum=1,
            maximum=2**63 - 1,
        )
        for value in source
    ]
    if last_used_at is not None:
        timestamps.append(last_used_at)
    return first_usage_of_each_day(timestamps)


def decode_recent_usage_history(source: Any) -> list[int]:
    try:
        decoded = json.loads(source) if isinstance(source, str) else source
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    if not isinstance(decoded, list):
        return []
    return sorted(
        {
            value
            for value in decoded
            if isinstance(value, int) and not isinstance(value, bool) and value > 0
        }
    )[-MAX_RECENT_PLAYER_USAGE_EVENTS:]


def merge_recent_usage_history(
    incoming: list[int] | None,
    stored: Any,
    incoming_last_used_at: int | None,
    stored_last_used_at: int | None,
) -> list[int]:
    timestamps = decode_recent_usage_history(stored)
    if incoming is None:
        # Older terminals do not send a history field. Preserve the already
        # stored history without manufacturing a new operational change from
        # last_used_at on every legacy snapshot.
        return timestamps
    timestamps.extend(incoming)
    for last_used_at in (incoming_last_used_at, stored_last_used_at):
        if last_used_at is not None and last_used_at > 0:
            timestamps.append(last_used_at)
    return first_usage_of_each_day(timestamps)


def encode_recent_usage_history(timestamps: list[int] | None) -> str:
    return json.dumps(timestamps or [], separators=(",", ":"))


def normalize_submitted_venue(source: Any) -> dict[str, Any] | None:
    if source is None:
        return None
    if not isinstance(source, dict) or set(source) != {"id"}:
        raise ValidationError("venue 必须只包含机厅 ID。")
    return {"id": read_uuid(source, "id")}


def read_optional_player_public_id(source: dict[str, Any], key: str) -> str | None:
    value = source.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or PLAYER_PUBLIC_ID_PATTERN.fullmatch(value) is None:
        raise ValidationError("玩家编号必须是六位数字。")
    return value


def normalize_private_contacts(
    source: Any,
    machines: dict[str, dict[str, Any]],
    private_profiles: list[dict[str, Any]],
    recent_events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not isinstance(source, list):
        raise ValidationError("private_player_contacts 必须是数组。")
    if len(source) > MAX_PRIVATE_CONTACTS:
        raise ValidationError("QQ 绑定数量超过限制。")

    registrations = {
        registration["registration_id"]: registration
        for machine in machines.values()
        for registration in all_machine_registrations(machine)
    }
    event_registration_ids = {
        registration_id
        for event in recent_events
        for registration_id in event["registration_ids"]
    }
    profiles = {profile["profile_id"]: profile for profile in private_profiles}
    contacts: list[dict[str, Any]] = []
    for value in source:
        if not isinstance(value, dict):
            raise ValidationError("private_player_contacts 包含无效绑定。")
        registration_id = read_public_id(value, "registration_id")
        profile_id = read_uuid(value, "profile_id")
        qq_number = value.get("qq_number")
        if not isinstance(qq_number, str) or QQ_NUMBER_PATTERN.fullmatch(qq_number) is None:
            raise ValidationError("qq_number 必须是 5 至 12 位数字。")
        registration = registrations.get(registration_id)
        if registration is None and registration_id not in event_registration_ids:
            raise ValidationError("QQ 绑定必须引用当前登记或最近事件中的登记。")
        if registration is not None and registration["registration_type"] != "PLAYER_PROFILE":
            raise ValidationError("临时登记不能包含 QQ 绑定。")
        profile = profiles.get(profile_id)
        if profile is None or profile["qq_number"] != qq_number:
            raise ValidationError("QQ 绑定与玩家资料不一致。")
        contacts.append(
            {
                "registration_id": registration_id,
                "profile_id": profile_id,
                "qq_number": qq_number,
                "public_qq": profile["qq_visibility"] == "PUBLIC_WEBSITE",
            }
        )

    registration_ids = [contact["registration_id"] for contact in contacts]
    if len(registration_ids) != len(set(registration_ids)):
        raise ValidationError("QQ 绑定的登记编号不能重复。")
    current_profile_ids = [
        contact["profile_id"]
        for contact in contacts
        if contact["registration_id"] in registrations
    ]
    if len(current_profile_ids) != len(set(current_profile_ids)):
        raise ValidationError("同一玩家资料不能关联多份当前登记。")
    return contacts


def normalize_public_events(source: Any) -> list[dict[str, Any]]:
    if not isinstance(source, list):
        raise ValidationError(
            "最近事件列表无效：recent_events 必须是数组。",
            code="invalid_recent_events",
            field="recent_events",
        )
    if len(source) > MAX_EVENTS_PER_SNAPSHOT:
        raise ValidationError(
            f"最近事件列表无效：最多只能上传 {MAX_EVENTS_PER_SNAPSHOT} 条事件。",
            code="too_many_recent_events",
            field="recent_events",
        )

    events = []
    first_index_by_event_id: dict[str, int] = {}
    for index, value in enumerate(source):
        try:
            event = normalize_public_event(value)
            previous_index = first_index_by_event_id.get(event["event_id"])
            if previous_index is not None:
                raise ValidationError(
                    f"事件编号重复：与最近事件第 {previous_index + 1} 条使用了同一编号。",
                    code="duplicate_recent_event_id",
                    field="event_id",
                )
            first_index_by_event_id[event["event_id"]] = index
            events.append(event)
        except ValidationError as error:
            raise contextualize_public_event_error(error, index, value) from error
    return events


def contextualize_public_event_error(
    error: ValidationError,
    index: int,
    source: Any,
) -> ValidationError:
    field = f"recent_events[{index}]"
    if error.field:
        field = f"{field}.{error.field}"

    title = None
    event_id = None
    if isinstance(source, dict):
        raw_title = source.get("title")
        if isinstance(raw_title, str):
            normalized_title = raw_title.strip()
            if normalized_title and normalized_title.isprintable():
                title = normalized_title[:120]
        raw_event_id = source.get("event_id")
        if isinstance(raw_event_id, str):
            normalized_event_id = raw_event_id.strip()
            if normalized_event_id and normalized_event_id.isprintable():
                event_id = normalized_event_id[:64]

    label = f"最近事件第 {index + 1} 条"
    if title is not None:
        label += f"《{title}》"
    message_lines = [f"{label}的{error}", f"字段：{field}"]
    if event_id is not None:
        message_lines.append(f"事件编号：{event_id}")

    details: dict[str, Any] = {
        "event_index": index,
        "event_number": index + 1,
    }
    if title is not None:
        details["event_title"] = title
    if event_id is not None:
        details["event_id"] = event_id
    return ValidationError(
        "\n".join(message_lines),
        code=error.code or "invalid_recent_event",
        field=field,
        details=details,
    )


def normalize_public_business_hours(source: Any) -> dict[str, Any]:
    if source is None:
        return {
            "enabled": False,
            "outside": False,
            "closing_soon": False,
            "closing_grace": False,
            "closes_at": None,
            "registration_closes_at": None,
        }
    if not isinstance(source, dict):
        raise ValidationError("business_hours 必须是对象。")
    allowed_fields = {
        "enabled",
        "outside",
        "closing_soon",
        "closing_grace",
        "closes_at",
        "registration_closes_at",
    }
    if set(source) - allowed_fields:
        raise ValidationError("business_hours 包含不支持的字段。")
    values = {
        "enabled": source.get("enabled", False),
        "outside": source.get("outside", False),
        "closing_soon": source.get("closing_soon", False),
        "closing_grace": source.get("closing_grace", False),
    }
    if any(type(value) is not bool for value in values.values()):
        raise ValidationError("business_hours 状态必须是布尔值。")
    closes_at = source.get("closes_at")
    if closes_at is not None and (type(closes_at) is not int or closes_at < 1):
        raise ValidationError("business_hours.closes_at 数值无效。")
    registration_closes_at = source.get("registration_closes_at")
    if registration_closes_at is not None and (
        type(registration_closes_at) is not int or registration_closes_at < 1
    ):
        raise ValidationError("business_hours.registration_closes_at 数值无效。")
    if not values["enabled"]:
        return {
            "enabled": False,
            "outside": False,
            "closing_soon": False,
            "closing_grace": False,
            "closes_at": None,
            "registration_closes_at": None,
        }
    if values["outside"] and values["closing_soon"]:
        raise ValidationError("非营业时间不能同时处于闭店提醒状态。")
    if values["closing_grace"] and not values["outside"]:
        raise ValidationError("营业时间内不能处于闭店收尾状态。")
    if values["closing_grace"] != (registration_closes_at is not None):
        raise ValidationError("闭店收尾状态与登记关闭时间不一致。")
    return {
        **values,
        "closes_at": closes_at,
        "registration_closes_at": registration_closes_at,
    }


def normalize_venue_business_hours(source: Any) -> dict[str, Any]:
    """Validate the venue-owned weekly schedule, not its computed live state."""
    if not isinstance(source, dict):
        raise ValidationError("营业时间配置必须是对象。")
    allowed_fields = {"enabled", "use_weekly_schedule", "default_hours", "weekly_hours"}
    if set(source) - allowed_fields:
        raise ValidationError("营业时间配置包含不支持的字段。")
    enabled = source.get("enabled", False)
    use_weekly = source.get("use_weekly_schedule", False)
    if type(enabled) is not bool or type(use_weekly) is not bool:
        raise ValidationError("营业时间开关必须是布尔值。")

    def normalize_daily(value: Any, field: str) -> dict[str, int]:
        if not isinstance(value, dict) or set(value) - {"opening_minutes", "closing_minutes"}:
            raise ValidationError(f"{field} 必须包含开店和闭店分钟数。")
        opening = value.get("opening_minutes", 600)
        closing = value.get("closing_minutes", 1320)
        if (
            type(opening) is not int
            or type(closing) is not int
            or not 0 <= opening < 1440
            or not 0 <= closing < 1440
        ):
            raise ValidationError(f"{field} 的时间必须是 0 至 1439 分钟。")
        return {"opening_minutes": opening, "closing_minutes": closing}

    default_hours = normalize_daily(source.get("default_hours", {}), "default_hours")
    weekly_source = source.get("weekly_hours", {})
    if not isinstance(weekly_source, dict):
        raise ValidationError("weekly_hours 必须是对象。")
    valid_days = {
        "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY",
        "FRIDAY", "SATURDAY", "SUNDAY",
    }
    if set(weekly_source) - valid_days:
        raise ValidationError("weekly_hours 包含无效的星期。")
    weekly_hours = {
        day: normalize_daily(weekly_source.get(day, default_hours), f"weekly_hours.{day}")
        for day in sorted(valid_days)
    }
    return {
        "enabled": enabled,
        "use_weekly_schedule": use_weekly,
        "default_hours": default_hours,
        "weekly_hours": weekly_hours,
    }


# Terminals before 1.1.0 remove an online registration that has not checked in after 30 minutes
# or at its first turn; they do not say so in their snapshots.
ONLINE_CHECK_IN_BEFORE_1_1_0 = {"minutes": 30, "skipped_turns": 0, "scan": False}


def normalize_online_check_in(source: Any) -> dict[str, int]:
    """How long an online registration may wait for its check-in, how many turns it may miss
    before it is removed, and whether the player checks in by scanning only, as the terminal
    carries it out."""
    if source is None:
        return dict(ONLINE_CHECK_IN_BEFORE_1_1_0)
    if not isinstance(source, dict):
        raise ValidationError("online_check_in 必须是对象。")
    return {
        "minutes": read_integer(source, "minutes", minimum=1, maximum=24 * 60),
        "skipped_turns": read_integer(source, "skipped_turns", minimum=0, maximum=3),
        "scan": read_optional_flag(source, "scan"),
    }


def snapshot_online_check_in(snapshot: dict[str, Any]) -> dict[str, int]:
    return snapshot.get("online_check_in") or dict(ONLINE_CHECK_IN_BEFORE_1_1_0)


def normalize_public_queue_rules(source: Any) -> dict[str, bool]:
    if source is None:
        return {
            "allow_defer_one_round": True,
            "allow_temporary_leave": True,
            "allow_online_registration": True,
        }
    if not isinstance(source, dict):
        raise ValidationError("queue_rules 必须是对象。")
    allow_online_registration = source.get("allow_online_registration", True)
    if type(allow_online_registration) is not bool:
        raise ValidationError("allow_online_registration 必须是布尔值。")
    return {
        "allow_defer_one_round": read_boolean(source, "allow_defer_one_round"),
        "allow_temporary_leave": read_boolean(source, "allow_temporary_leave"),
        "allow_online_registration": allow_online_registration,
    }


def normalize_terminal_policy(
    payload: dict[str, Any],
    *,
    queue_rules: dict[str, bool],
    onebot_sync_enabled: bool,
) -> dict[str, Any]:
    """Normalize the optional management-app ownership state in a snapshot.

    The fields were added without changing the negotiated protocol version so
    older terminals remain valid. A terminal is considered controllable only
    when it explicitly advertises support; all absent fields retain the values
    already exposed through ``queue_rules`` and ``onebot_sync_enabled``.
    """
    supported = payload.get("management_policy_supported", False)
    if type(supported) is not bool:
        raise ValidationError("management_policy_supported 必须是布尔值。")
    if not supported:
        return {
            "supported": False,
            "management_app_bound": False,
            "revision": 0,
            "policy": {
                "allow_online_registration": queue_rules["allow_online_registration"],
                "allow_defer_one_round": queue_rules["allow_defer_one_round"],
                "allow_temporary_leave": queue_rules["allow_temporary_leave"],
                "onebot_sync_enabled": onebot_sync_enabled,
            },
        }

    management_app_bound = payload.get("management_app_bound", False)
    if type(management_app_bound) is not bool:
        raise ValidationError("management_app_bound 必须是布尔值。")
    revision = read_integer(
        payload,
        "management_policy_revision",
        minimum=0,
        maximum=2**63 - 1,
    )
    policy_source = payload.get("management_policy")
    if policy_source is None:
        policy_source = {}
    if not isinstance(policy_source, dict):
        raise ValidationError("management_policy 必须是对象。")

    def read_policy_boolean(name: str, fallback: bool) -> bool:
        value = policy_source.get(name, fallback)
        if type(value) is not bool:
            raise ValidationError(f"management_policy.{name} 必须是布尔值。")
        return value

    policy = {
        "allow_online_registration": read_policy_boolean(
            "allow_online_registration", queue_rules["allow_online_registration"]
        ),
        "allow_defer_one_round": read_policy_boolean(
            "allow_defer_one_round", queue_rules["allow_defer_one_round"]
        ),
        "allow_temporary_leave": read_policy_boolean(
            "allow_temporary_leave", queue_rules["allow_temporary_leave"]
        ),
        "onebot_sync_enabled": read_policy_boolean(
            "onebot_sync_enabled", onebot_sync_enabled
        ),
    }
    return {
        "supported": True,
        "management_app_bound": management_app_bound,
        "revision": revision,
        "policy": policy,
    }


def normalize_terminal_settings(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize the terminal-advertised management settings contract.

    Older terminals do not send these fields and remain readable, but the
    management API must not create settings commands for them.
    """
    supported = payload.get("management_settings_supported", False)
    if type(supported) is not bool:
        raise ValidationError("management_settings_supported 必须是布尔值。")
    if not supported:
        return {
            "supported": False,
            "revision": 0,
            "show_common_play_preview": True,
            "registration_control_open": bool(payload.get("registration_open", True)),
            "business_hours": None,
        }
    revision = read_integer(
        payload,
        "management_settings_revision",
        minimum=0,
        maximum=2**63 - 1,
    )
    show_common_play_preview = payload.get("show_common_play_preview")
    if type(show_common_play_preview) is not bool:
        raise ValidationError("show_common_play_preview 必须是布尔值。")
    registration_control_open = payload.get("registration_control_open")
    if type(registration_control_open) is not bool:
        raise ValidationError("registration_control_open 必须是布尔值。")
    business_hours = normalize_venue_business_hours(
        payload.get("business_hours_settings")
    )
    return {
        "supported": True,
        "revision": revision,
        "show_common_play_preview": show_common_play_preview,
        "registration_control_open": registration_control_open,
        "business_hours": business_hours,
    }


def normalize_public_event(source: Any) -> dict[str, Any]:
    if not isinstance(source, dict):
        raise ValidationError(
            "内容无效：每条事件都必须是对象。",
            code="invalid_recent_event",
        )
    machine_id = source.get("machine_id")
    if machine_id is not None and (
        not isinstance(machine_id, str) or machine_id not in MACHINE_NAMES
    ):
        raise ValidationError(
            "机台编号无效：必须为空或使用 A 至 J 中已配置的编号。",
            code="invalid_recent_event_machine_id",
            field="machine_id",
        )
    machine_stable_id = source.get("machine_stable_id")
    if machine_stable_id is not None and (
        not isinstance(machine_stable_id, str)
        or MACHINE_INTERNAL_ID_PATTERN.fullmatch(machine_stable_id) is None
    ):
        raise ValidationError(
            "机台稳定标识无效：必须为空或使用 32 位小写十六进制标识。",
            code="invalid_recent_event_machine_stable_id",
            field="machine_stable_id",
        )

    raw_machine_name = source.get("machine_name")
    if (
        machine_id is None
        and machine_stable_id is None
        and raw_machine_name == "null"
    ):
        # Terminal 0.10.0/0.10.1 could deserialize a JSON null as the literal
        # string "null" after a restart.  Accept only that exact historical
        # shape; all other machine identity attached to a system event remains
        # invalid.
        machine_name = None
    else:
        try:
            machine_name = read_optional_string(source, "machine_name", 120)
        except ValidationError as error:
            raise ValidationError(
                f"机台名称无效：{str(error).rstrip('。')}。",
                code="invalid_recent_event_machine_name",
                field="machine_name",
            ) from error
    machine_name = compact_middle_dots(machine_name)
    if machine_id is None and (machine_stable_id is not None or machine_name is not None):
        if machine_stable_id is not None:
            identity_label = "机台稳定标识"
            identity_field = "machine_stable_id"
        else:
            identity_label = "机台名称"
            identity_field = "machine_name"
        raise ValidationError(
            f"{identity_label}无效：系统事件不应关联单一机台。",
            code="system_event_has_machine_identity",
            field=identity_field,
        )
    registration_ids = source.get("registration_ids")
    if (
        not isinstance(registration_ids, list)
        or len(registration_ids) > MAX_EVENT_REGISTRATION_IDS
    ):
        raise ValidationError(
            f"登记编号列表无效：必须是数组且不能超过 {MAX_EVENT_REGISTRATION_IDS} 项。",
            code="invalid_recent_event_registration_ids",
            field="registration_ids",
        )
    normalized_registration_ids = []
    first_registration_index_by_id: dict[str, int] = {}
    for registration_index, value in enumerate(registration_ids):
        try:
            registration_id = read_public_id(
                {"registration_id": value}, "registration_id"
            )
        except ValidationError as error:
            raise ValidationError(
                "登记编号无效：必须使用 24 位小写十六进制公开编号。",
                code="invalid_recent_event_registration_id",
                field=f"registration_ids[{registration_index}]",
            ) from error
        previous_index = first_registration_index_by_id.get(registration_id)
        if previous_index is not None:
            raise ValidationError(
                f"登记编号重复：与列表第 {previous_index + 1} 项相同。",
                code="duplicate_recent_event_registration_id",
                field=f"registration_ids[{registration_index}]",
            )
        first_registration_index_by_id[registration_id] = registration_index
        normalized_registration_ids.append(registration_id)
    operation_source = source.get("operation_source", "ON_SITE_TERMINAL")
    if not isinstance(operation_source, str) or operation_source not in OPERATION_SOURCES:
        raise ValidationError(
            "操作来源无效：终端上传了不支持的来源类型。",
            code="invalid_recent_event_operation_source",
            field="operation_source",
        )
    try:
        event_type = read_choice(source, "type", PUBLIC_EVENT_TYPES)
    except ValidationError as error:
        raise ValidationError(
            "事件类型无效：终端上传了不支持的事件类型。",
            code="invalid_recent_event_type",
            field="type",
        ) from error
    categories_source = source.get("notification_categories")
    if categories_source is None:
        notification_categories = [notification_category_for_event_type(event_type)]
    else:
        if not isinstance(categories_source, list) or not 1 <= len(categories_source) <= 5:
            raise ValidationError(
                "通知类别无效：必须包含 1 至 5 个类别。",
                code="invalid_recent_event_notification_categories",
                field="notification_categories",
            )
        if any(
            not isinstance(category, str)
            or category not in PUBLIC_NOTIFICATION_CATEGORIES
            for category in categories_source
        ):
            invalid_index = next(
                index
                for index, category in enumerate(categories_source)
                if not isinstance(category, str)
                or category not in PUBLIC_NOTIFICATION_CATEGORIES
            )
            raise ValidationError(
                "通知类别无效：终端上传了不支持的类别。",
                code="invalid_recent_event_notification_category",
                field=f"notification_categories[{invalid_index}]",
            )
        if len(categories_source) != len(set(categories_source)):
            seen_categories: set[str] = set()
            duplicate_index = 0
            for index, category in enumerate(categories_source):
                if category in seen_categories:
                    duplicate_index = index
                    break
                seen_categories.add(category)
            raise ValidationError(
                "通知类别重复：同一类别只能填写一次。",
                code="duplicate_recent_event_notification_category",
                field=f"notification_categories[{duplicate_index}]",
            )
        notification_categories = categories_source
    player_notices = normalize_player_notices(source.get("player_notices"))
    try:
        event_id = read_uuid(source, "event_id")
    except ValidationError as error:
        raise ValidationError(
            "事件编号无效：必须使用 UUID。",
            code="invalid_recent_event_id",
            field="event_id",
        ) from error
    try:
        occurred_at = read_integer(source, "occurred_at", minimum=1)
    except ValidationError as error:
        raise ValidationError(
            "发生时间无效：必须是正整数时间戳。",
            code="invalid_recent_event_occurred_at",
            field="occurred_at",
        ) from error
    try:
        title = compact_middle_dots(read_string(source, "title", maximum_length=120))
    except ValidationError as error:
        raise ValidationError(
            "标题无效：必须是 1 至 120 个字符的文本。",
            code="invalid_recent_event_title",
            field="title",
        ) from error
    try:
        detail = compact_middle_dots(read_string(source, "detail", maximum_length=2_000))
    except ValidationError as error:
        raise ValidationError(
            "说明无效：必须是 1 至 2000 个字符的文本。",
            code="invalid_recent_event_detail",
            field="detail",
        ) from error
    return {
        "event_id": event_id,
        "occurred_at": occurred_at,
        "machine_id": machine_id,
        "machine_stable_id": machine_stable_id,
        "machine_name": machine_name,
        "type": event_type,
        "title": title,
        "detail": detail,
        "operation_source": operation_source,
        "notification_categories": notification_categories,
        "registration_ids": normalized_registration_ids,
        "player_notices": player_notices,
    }


def normalize_player_notices(source: Any) -> list[dict[str, Any]]:
    """What an event tells the player of one registration each; terminals after 1.1.0."""
    if source is None:
        return []
    if not isinstance(source, list) or len(source) > MAX_EVENT_REGISTRATION_IDS:
        raise ValidationError(
            f"玩家通知列表无效：必须是数组且不能超过 {MAX_EVENT_REGISTRATION_IDS} 项。",
            code="invalid_recent_event_player_notices",
            field="player_notices",
        )
    notices = []
    for index, value in enumerate(source):
        try:
            if not isinstance(value, dict):
                raise ValidationError("每条玩家通知都必须是对象。")
            kind = read_string(value, "kind", maximum_length=40)
            topic = read_string(value, "topic", maximum_length=40)
            if not all(
                PLAYER_NOTICE_WORD_PATTERN.fullmatch(word) for word in (kind, topic)
            ):
                raise ValidationError("玩家通知的种类无效。")
            notices.append(
                {
                    "registration_id": (
                        None
                        if value.get("registration_id") is None
                        else read_public_id(value, "registration_id")
                    ),
                    "kind": kind,
                    "category": read_choice(
                        value, "category", set(NOTICE_SETTING_FIELDS)
                    ),
                    "topic": topic,
                    "title": compact_middle_dots(
                        read_string(value, "title", maximum_length=120)
                    ),
                    "text": compact_middle_dots(
                        read_string(value, "text", maximum_length=2000)
                    ),
                    "later_text": compact_middle_dots(
                        read_optional_string(value, "later_text", 2000)
                    ),
                    "quiet": read_boolean(value, "quiet"),
                }
            )
        except ValidationError as error:
            raise ValidationError(
                f"玩家通知无效：{str(error).rstrip('。')}。",
                code="invalid_recent_event_player_notice",
                field=f"player_notices[{index}]",
            ) from error
    return notices


def read_player_notices(
    connection: sqlite3.Connection, profile_id: str, after: int, until: int
) -> list[dict[str, Any]]:
    """A player's notices of the events after one cursor up to another, oldest first."""
    return [
        {
            "cursor": row["id"],
            "notice_id": f"{row['event_id']}:{row['position']}",
            "occurred_at": row["occurred_at"],
            "registration_id": row["registration_id"],
            "kind": row["kind"],
            "category": row["category"],
            "topic": row["topic"],
            "title": row["title"],
            "text": row["text"],
            "quiet": bool(row["quiet"]),
        }
        for row in connection.execute(
            """
            SELECT event.id, event.event_id, event.occurred_at, notice.position,
                   notice.registration_id, notice.kind, notice.category, notice.topic,
                   notice.title, notice.text, notice.quiet
            FROM queue_event AS event
            JOIN queue_event_notice AS notice
              ON notice.queue_id = event.queue_id AND notice.event_id = event.event_id
            WHERE notice.profile_id = ? AND event.id > ? AND event.id <= ?
            ORDER BY event.id ASC, notice.position ASC
            LIMIT ?
            """,
            (profile_id, after, until, MAX_STORED_EVENTS_PER_QUEUE),
        ).fetchall()
    ]


def normalize_machine_groups(
    payload: dict[str, Any],
    *,
    configured_machine_ids: list[str],
    schema_version: int,
) -> tuple[list[dict[str, str]], str]:
    if schema_version < 7:
        return (
            [{"id": DEFAULT_MACHINE_GROUP_ID, "name": "分组 1"}],
            DEFAULT_MACHINE_GROUP_ID,
        )

    source = payload.get("machine_groups")
    if not isinstance(source, list) or not 1 <= len(source) <= len(configured_machine_ids):
        raise ValidationError("机台分组数量必须为 1 至当前机台数量。")
    groups: list[dict[str, str]] = []
    for index, item in enumerate(source):
        if not isinstance(item, dict) or set(item) != {"id", "name"}:
            raise ValidationError(f"第 {index + 1} 个机台分组字段不完整。")
        group_id = read_machine_internal_id(item, "id")
        name = read_string(item, "name", MAX_MACHINE_GROUP_NAME_CHARACTERS)
        if not name.isprintable():
            raise ValidationError(f"第 {index + 1} 个机台分组名称内容无效。")
        groups.append({"id": group_id, "name": name})
    group_ids = [group["id"] for group in groups]
    if len(group_ids) != len(set(group_ids)):
        raise ValidationError("机台分组标识不能重复。")
    default_group_id = read_machine_internal_id(payload, "default_machine_group_id")
    if default_group_id not in set(group_ids):
        raise ValidationError("默认机台分组不存在。")
    return groups, default_group_id


def default_machine_stable_id(machine_id: str) -> str:
    return f"{list(MACHINE_NAMES).index(machine_id) + 1:032x}"


def normalize_machine(
    machine_id: str,
    source: Any,
    *,
    allow_custom_name: bool = False,
    schema_version: int = 1,
    valid_machine_group_ids: set[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(source, dict):
        raise ValidationError(f"机台 {machine_id} 必须是对象。")

    name = normalize_machine_name(machine_id, source, allow_custom_name)
    configuration = normalize_machine_configuration(
        machine_id,
        source,
        name=name,
        schema_version=schema_version,
    )
    stable_id = (
        read_machine_internal_id(source, "stable_id")
        if schema_version >= 7
        else default_machine_stable_id(machine_id)
    )
    group_id = (
        read_machine_internal_id(source, "group_id")
        if schema_version >= 7
        else DEFAULT_MACHINE_GROUP_ID
    )
    if valid_machine_group_ids is not None and group_id not in valid_machine_group_ids:
        raise ValidationError(f"机台 {machine_id} 引用了不存在的机台分组。")
    operational = read_boolean(source, "operational")
    stop_reason = read_optional_choice(source, "stop_reason", STOP_REASONS)
    stop_reason_detail = read_optional_string(
        source, "stop_reason_detail", MAX_STOP_REASON_DETAIL_CHARACTERS
    )
    if operational and stop_reason is not None:
        raise ValidationError(f"正常使用的机台 {machine_id} 不能包含停止原因。")
    if not operational and stop_reason is None:
        raise ValidationError(f"停止使用的机台 {machine_id} 必须包含停止原因。")
    if stop_reason != "OTHER" and stop_reason_detail is not None:
        raise ValidationError(f"机台 {machine_id} 仅能为其他原因补充说明。")

    playing = normalize_registration_list(source.get("playing"), f"机台 {machine_id} 游玩位置")
    if len(playing) > 2:
        raise ValidationError(f"机台 {machine_id} 游玩位置不能超过 2 个登记。")
    if any(registration["online_registration_pending_check_in"] for registration in playing):
        raise ValidationError(f"机台 {machine_id} 的待签到登记不能处于游玩位置。")
    validate_registration_group(playing, f"机台 {machine_id} 游玩位置")
    if configuration["capacity"] == 1 and len(playing) > 1:
        raise ValidationError(f"机台 {machine_id} 的游玩容量为 1，游玩位置不能超过 1 个登记。")

    positions_source = source.get("waiting_positions")
    if not isinstance(positions_source, list):
        raise ValidationError(f"机台 {machine_id} 的 waiting_positions 必须是数组。")
    waiting_positions = [
        normalize_waiting_position(machine_id, index, position)
        for index, position in enumerate(positions_source)
    ]

    registration_count = len(playing) + sum(
        len(position["registrations"]) for position in waiting_positions
    )
    if registration_count > MAX_REGISTRATIONS_PER_MACHINE:
        raise ValidationError(f"机台 {machine_id} 超过 20 个登记。")

    position_ids = [position["position_id"] for position in waiting_positions]
    if len(position_ids) != len(set(position_ids)):
        raise ValidationError(f"机台 {machine_id} 的等待位置编号不能重复。")

    registrations_by_id = {
        registration["registration_id"]: registration
        for registration in playing
    }
    registrations_by_id.update(
        {
            registration["registration_id"]: registration
            for position in waiting_positions
            for registration in position["registrations"]
        }
    )
    for position in waiting_positions:
        preview = position["common_play_preview"]
        if preview is None:
            continue
        previewed = registrations_by_id.get(preview["registration_id"])
        if previewed is None:
            raise ValidationError(f"机台 {machine_id} 的共同游玩预览登记不存在。")
        position_registration_ids = {
            registration["registration_id"]
            for registration in position["registrations"]
        }
        if preview["registration_id"] in position_registration_ids:
            raise ValidationError(f"机台 {machine_id} 的共同游玩预览不能重复当前位置登记。")
        if previewed["display_id"] != preview["display_id"]:
            raise ValidationError(f"机台 {machine_id} 的共同游玩预览昵称不一致。")
        if (
            len(position["registrations"]) != 1
            or position["registrations"][0]["preference"] != "OPEN_TO_JOIN"
            or position["registrations"][0]["fixed_pair"]
            or previewed["preference"] != "OPEN_TO_JOIN"
            or previewed["fixed_pair"]
        ):
            raise ValidationError(f"机台 {machine_id} 的共同游玩预览与游玩偏好不一致。")

    if configuration["capacity"] == 1:
        registrations = [
            *playing,
            *[
                registration
                for position in waiting_positions
                for registration in position["registrations"]
            ],
        ]
        if any(
            registration["preference"] != "SOLO" or registration["fixed_pair"]
            for registration in registrations
        ):
            raise ValidationError(
                f"机台 {machine_id} 的游玩容量为 1，登记必须使用单人游玩且不能组成固定组合。"
            )
        if any(len(position["registrations"]) != 1 for position in waiting_positions):
            raise ValidationError(f"机台 {machine_id} 的游玩容量为 1，等待位置只能包含 1 个登记。")
        if any(position["common_play_preview"] is not None for position in waiting_positions):
            raise ValidationError(f"机台 {machine_id} 的游玩容量为 1，不能包含共同游玩预览。")

    paired_machine_id = normalize_paired_machine_id(machine_id, source)
    if paired_machine_id is None and any(
        registration["also_queues_at_paired_machine"]
        for registration in registrations_by_id.values()
    ):
        raise ValidationError(
            f"机台 {machine_id} 不属于一对机台，不能自动在两台机台之间安排登记。"
        )
    paired_waiting_positions = normalize_paired_waiting_positions(
        machine_id,
        source.get("paired_waiting_positions"),
        paired_machine_id=paired_machine_id,
        operational=operational,
        capacity=configuration["capacity"],
        waiting_registration_ids={
            registration["registration_id"]
            for position in waiting_positions
            for registration in position["registrations"]
        },
    )

    playing_started_at = read_optional_integer(
        source, "playing_started_at", minimum=1
    )
    new_registration_estimated_wait_minutes = read_optional_integer(
        source,
        "new_registration_estimated_wait_minutes",
        minimum=0,
        maximum=MAX_ESTIMATED_WAIT_MINUTES,
    )
    if not operational:
        playing_started_at = None
        new_registration_estimated_wait_minutes = None
        waiting_positions = [
            {
                **position,
                "estimated_wait_minutes": None,
                "estimated_wait_uncertain": False,
            }
            for position in waiting_positions
        ]

    return {
        "id": machine_id,
        "stable_id": stable_id,
        "group_id": group_id,
        "name": name,
        "remark": configuration["remark"],
        "configuration": configuration,
        "operational": operational,
        "stop_reason": stop_reason,
        "stop_reason_detail": stop_reason_detail,
        "stopped_at": read_optional_integer(source, "stopped_at", minimum=1),
        "playing_started_at": playing_started_at,
        "registration_count": registration_count,
        "waiting_position_count": len(waiting_positions),
        "new_registration_estimated_wait_minutes": new_registration_estimated_wait_minutes,
        "playing": playing,
        "waiting_positions": waiting_positions,
        "paired_machine_id": paired_machine_id,
        "paired_waiting_positions": paired_waiting_positions,
    }


def normalize_machine_configuration(
    machine_id: str,
    source: dict[str, Any],
    *,
    name: str,
    schema_version: int,
) -> dict[str, Any]:
    suffix = f"·机台 {machine_id}"
    remark = name[: -len(suffix)] if name.endswith(suffix) else name
    if schema_version < 6:
        return {
            "remark": remark,
            "game_type": "MAIMAI_DX",
            "custom_game_type": None,
            "server": "HIDDEN",
            "custom_server": None,
            "game_version": None,
            "game_version_visible": False,
            "capacity": 2,
            "solo_round_minutes": 12,
            "shared_round_minutes": 15,
        }

    submitted_remark = read_string(
        source,
        "remark",
        maximum_length=MAX_MACHINE_REMARK_CHARACTERS,
    )
    if submitted_remark != remark:
        raise ValidationError(f"机台 {machine_id} 的备注与名称不一致。")
    configuration = source.get("configuration")
    if not isinstance(configuration, dict):
        raise ValidationError(f"机台 {machine_id} 的 configuration 必须是对象。")
    allowed_fields = {
        "game_type",
        "custom_game_type",
        "server",
        "custom_server",
        "game_version",
        "game_version_visible",
        "capacity",
        "solo_round_minutes",
        "shared_round_minutes",
    }
    if set(configuration) != allowed_fields:
        raise ValidationError(f"机台 {machine_id} 的 configuration 字段不完整。")

    game_type = read_choice(configuration, "game_type", MACHINE_GAME_TYPES)
    custom_game_type = read_optional_string(
        configuration,
        "custom_game_type",
        MAX_MACHINE_TYPE_CHARACTERS,
    )
    if game_type == "OTHER" and custom_game_type is None:
        raise ValidationError(f"机台 {machine_id} 选择其他游戏类型时必须填写名称。")
    if game_type != "OTHER" and custom_game_type is not None:
        raise ValidationError(f"机台 {machine_id} 仅能为其他游戏类型填写自定义名称。")

    server = read_choice(configuration, "server", MACHINE_SERVERS)
    custom_server = read_optional_string(
        configuration,
        "custom_server",
        MAX_MACHINE_SERVER_CHARACTERS,
    )
    if game_type not in SERVER_CONFIGURABLE_GAME_TYPES and server != "HIDDEN":
        raise ValidationError(f"机台 {machine_id} 的游戏类型不支持配置服务器。")
    if server == "OTHER" and custom_server is None:
        raise ValidationError(f"机台 {machine_id} 选择其他服务器时必须填写名称。")
    if server != "OTHER" and custom_server is not None:
        raise ValidationError(f"机台 {machine_id} 仅能为其他服务器填写自定义名称。")

    game_version = read_optional_string(
        configuration,
        "game_version",
        MAX_GAME_VERSION_CHARACTERS,
    )
    game_version_visible = read_boolean(configuration, "game_version_visible")
    if game_version_visible and game_version is None:
        raise ValidationError(f"机台 {machine_id} 显示游戏版本前必须填写版本。")
    capacity = read_integer(configuration, "capacity", minimum=1, maximum=2)
    return {
        "remark": remark,
        "game_type": game_type,
        "custom_game_type": custom_game_type,
        "server": server,
        "custom_server": custom_server,
        "game_version": game_version if game_version_visible else None,
        "game_version_visible": game_version_visible,
        "capacity": capacity,
        "solo_round_minutes": read_integer(
            configuration,
            "solo_round_minutes",
            minimum=1,
            maximum=MAX_PLANNED_ROUND_MINUTES,
        ),
        "shared_round_minutes": read_integer(
            configuration,
            "shared_round_minutes",
            minimum=1,
            maximum=MAX_PLANNED_ROUND_MINUTES,
        ),
    }


def normalize_machine_name(
    machine_id: str, source: dict[str, Any], allow_custom_name: bool
) -> str:
    if not allow_custom_name:
        return MACHINE_NAMES[machine_id]

    suffix = f"·机台 {machine_id}"
    legacy_suffix = f" · 机台 {machine_id}"
    name = read_string(
        source,
        "name",
        maximum_length=MAX_MACHINE_REMARK_CHARACTERS + len(legacy_suffix),
    )
    name = compact_middle_dots(name)
    if not name.endswith(suffix):
        raise ValidationError(f"机台 {machine_id} 名称必须以“{suffix.strip()}”结尾。")
    remark = name[: -len(suffix)]
    if not remark or remark != remark.strip() or len(remark) > MAX_MACHINE_REMARK_CHARACTERS:
        raise ValidationError(f"机台 {machine_id} 备注必须为 1 至 8 个字符。")
    return f"{remark}{suffix}"


def compact_middle_dots(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    return MIDDLE_DOT_SPACING_PATTERN.sub("·", value)


def compact_public_middle_dots(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: compact_public_middle_dots(item) for key, item in value.items()}
    if isinstance(value, list):
        return [compact_public_middle_dots(item) for item in value]
    return compact_middle_dots(value)


def normalize_paired_machine_queue_settings(
    source: Any, capacity_by_stable_id: dict[str, int]
) -> dict[str, Any]:
    """
    The venue setting for queueing at two machines: whether it is on, and which machines form
    pairs, named by their stable ids. A machine belongs to at most one pair, and both machines
    of a pair have the same play capacity.
    """
    if not isinstance(source, dict):
        raise ValidationError("paired_machine_queue_settings 必须是对象。")
    if set(source) != {"enabled", "pairs"}:
        raise ValidationError("paired_machine_queue_settings 必须正好包含 enabled 和 pairs。")
    enabled = read_boolean(source, "enabled")
    pairs_source = source["pairs"]
    if not isinstance(pairs_source, list) or len(pairs_source) > MAX_MACHINE_COUNT // 2:
        raise ValidationError("一对机台的设置无效。")
    used_stable_ids: set[str] = set()
    pairs: list[list[str]] = []
    for item in pairs_source:
        if (
            not isinstance(item, list)
            or len(item) != 2
            or not all(
                isinstance(stable_id, str)
                and MACHINE_INTERNAL_ID_PATTERN.fullmatch(stable_id) is not None
                for stable_id in item
            )
        ):
            raise ValidationError("一对机台必须是两个机台内部标识。")
        first, second = item
        if first == second or first in used_stable_ids or second in used_stable_ids:
            raise ValidationError("一台机台最多属于一对机台。")
        if first not in capacity_by_stable_id or second not in capacity_by_stable_id:
            raise ValidationError("一对机台引用了不存在的机台。")
        if capacity_by_stable_id[first] != capacity_by_stable_id[second]:
            raise ValidationError("一对机台的游玩容量必须相同。")
        used_stable_ids.update(item)
        pairs.append([first, second])
    return {"enabled": enabled, "pairs": pairs}


def normalize_snapshot_paired_machine_queue_settings(
    source: Any, machines: dict[str, dict[str, Any]]
) -> dict[str, Any] | None:
    """
    The setting as the terminal reports it. A terminal that sends it can also apply changes to
    it from the management app; null means the terminal does not offer that.
    """
    if source is None:
        return None
    settings = normalize_paired_machine_queue_settings(
        source,
        {
            machine["stable_id"]: machine["configuration"]["capacity"]
            for machine in machines.values()
        },
    )
    # The pairs the queue actually uses must be the ones the setting names.
    machine_id_by_stable_id = {
        machine["stable_id"]: machine_id for machine_id, machine in machines.items()
    }
    expected_partner: dict[str, str] = {}
    if settings["enabled"]:
        for first, second in settings["pairs"]:
            first_id = machine_id_by_stable_id[first]
            second_id = machine_id_by_stable_id[second]
            expected_partner[first_id] = second_id
            expected_partner[second_id] = first_id
    for machine_id, machine in machines.items():
        if machine["paired_machine_id"] != expected_partner.get(machine_id):
            raise ValidationError(
                f"机台 {machine_id} 的 paired_machine_id 与一对机台的设置不一致。"
            )
    return settings


def normalize_paired_machine_id(machine_id: str, source: dict[str, Any]) -> str | None:
    """The other machine of the pair whose registrations may queue at both machines."""
    value = source.get("paired_machine_id")
    if value is None:
        return None
    if not isinstance(value, str) or value not in MACHINE_NAMES or value == machine_id:
        raise ValidationError(f"机台 {machine_id} 的 paired_machine_id 无效。")
    return value


def normalize_paired_waiting_positions(
    machine_id: str,
    source: Any,
    *,
    paired_machine_id: str | None,
    operational: bool,
    capacity: int,
    waiting_registration_ids: set[str],
) -> list[dict[str, Any]] | None:
    """
    The waiting order of a paired machine as players should see it: its own waiting
    registrations together with registrations of the other machine that are expected to
    play here first. Registrations are referred to by their public id only; whether a
    referenced preview really waits at the other machine is checked across machines in
    validate_paired_machines.
    """
    if source is None:
        return None
    label = f"机台 {machine_id} 的 paired_waiting_positions"
    if not isinstance(source, list) or not source:
        raise ValidationError(f"{label} 必须是非空数组或 null。")
    if paired_machine_id is None:
        raise ValidationError(
            f"机台 {machine_id} 不属于一对机台，不能包含另一机台的登记预览。"
        )
    if not operational:
        raise ValidationError(f"停止使用的机台 {machine_id} 不能包含另一机台的登记预览。")
    if len(source) > 2 * MAX_REGISTRATIONS_PER_MACHINE:
        raise ValidationError(f"{label} 超过数量限制。")

    positions = []
    seen_registration_ids: set[str] = set()
    for index, position_source in enumerate(source):
        if not isinstance(position_source, dict):
            raise ValidationError(f"{label} 的位置必须是对象。")
        entries_source = position_source.get("registrations")
        if not isinstance(entries_source, list) or not 1 <= len(entries_source) <= 2:
            raise ValidationError(f"{label} 的每个位置必须包含 1 或 2 个登记。")
        if capacity == 1 and len(entries_source) != 1:
            raise ValidationError(
                f"机台 {machine_id} 的游玩容量为 1，paired_waiting_positions 的每个位置只能包含 1 个登记。"
            )
        entries = []
        for entry_source in entries_source:
            if not isinstance(entry_source, dict):
                raise ValidationError(f"{label} 包含无效登记。")
            registration_id = read_public_id(entry_source, "registration_id")
            if registration_id in seen_registration_ids:
                raise ValidationError(f"{label} 不能重复包含同一份登记。")
            seen_registration_ids.add(registration_id)
            entries.append(
                {
                    "registration_id": registration_id,
                    "paired_place_preview": read_boolean(
                        entry_source, "paired_place_preview"
                    ),
                }
            )
        common_play_preview = normalize_common_play_preview(
            position_source.get("common_play_preview")
        )
        if capacity == 1 and common_play_preview is not None:
            raise ValidationError(f"机台 {machine_id} 的游玩容量为 1，不能包含共同游玩预览。")
        position_id = read_public_id(position_source, "position_id")
        estimated_wait_minutes = read_optional_integer(
            position_source,
            "estimated_wait_minutes",
            minimum=0,
            maximum=MAX_ESTIMATED_WAIT_MINUTES,
        )
        position = {
            "index": index + 1,
            "position_id": position_id,
            "estimated_wait_minutes": estimated_wait_minutes,
            "estimated_wait_uncertain": read_estimated_wait_uncertain(
                position_source, estimated_wait_minutes
            ),
            "registrations": entries,
            "common_play_preview": common_play_preview,
        }
        # Stored only where the terminal sent it, so older positions keep their shape.
        upper_minutes = read_estimated_wait_upper_minutes(
            position_source, "estimated_wait_upper_minutes", estimated_wait_minutes
        )
        if upper_minutes is not None:
            position["estimated_wait_upper_minutes"] = upper_minutes
        positions.append(position)

    position_ids = [position["position_id"] for position in positions]
    if len(position_ids) != len(set(position_ids)):
        raise ValidationError(f"{label} 的位置编号不能重复。")
    own_registration_ids = {
        entry["registration_id"]
        for position in positions
        for entry in position["registrations"]
        if not entry["paired_place_preview"]
    }
    if own_registration_ids != waiting_registration_ids:
        raise ValidationError(f"{label} 必须正好包含当前机台等待中的全部登记。")
    if len(own_registration_ids) == len(seen_registration_ids):
        raise ValidationError(f"{label} 没有另一机台的登记预览时必须为 null。")
    return positions


def registration_holds_paired_place(registration: dict[str, Any]) -> bool:
    """Whether a waiting registration currently also holds a place at the paired machine."""
    return (
        registration["also_queues_at_paired_machine"]
        and not registration.get("skips_paired_machine_this_round", False)
        and not registration["fixed_pair"]
        and not registration["deferred_once"]
        and not registration.get("skips_one_turn", False)
        and not registration["temporarily_away"]
        and not registration["online_registration_pending_check_in"]
    )


def validate_paired_machines(machines: dict[str, dict[str, Any]]) -> None:
    """Checks, across machines, the pairs and the previews that refer to the other machine."""
    for machine_id, machine in machines.items():
        partner_id = machine["paired_machine_id"]
        if partner_id is None:
            continue
        partner = machines.get(partner_id)
        if partner is None or partner["paired_machine_id"] != machine_id:
            raise ValidationError(
                f"机台 {machine_id} 与机台 {partner_id} 必须互为一对机台。"
            )
        if partner["configuration"]["capacity"] != machine["configuration"]["capacity"]:
            raise ValidationError(
                f"机台 {machine_id} 与机台 {partner_id} 的游玩容量不同，不能设为一对机台。"
            )
        positions = machine["paired_waiting_positions"]
        if positions is None:
            continue

        own_registrations = {
            registration["registration_id"]: registration
            for registration in all_machine_registrations(machine)
        }
        place_holders = {
            registration["registration_id"]: registration
            for position in partner["waiting_positions"]
            for registration in position["registrations"]
            if registration_holds_paired_place(registration)
        }
        for position in positions:
            entries = position["registrations"]
            for entry in entries:
                if (
                    entry["paired_place_preview"]
                    and entry["registration_id"] not in place_holders
                ):
                    raise ValidationError(
                        f"机台 {machine_id} 的另一机台登记预览必须是正在机台 {partner_id} "
                        "等待并已允许系统在两台机台之间安排的登记。"
                    )
            preview = position["common_play_preview"]
            if preview is None:
                continue
            previewed = own_registrations.get(
                preview["registration_id"]
            ) or place_holders.get(preview["registration_id"])
            if previewed is None:
                raise ValidationError(f"机台 {machine_id} 的共同游玩预览登记不存在。")
            if any(
                entry["registration_id"] == preview["registration_id"]
                for entry in entries
            ):
                raise ValidationError(
                    f"机台 {machine_id} 的共同游玩预览不能重复当前位置登记。"
                )
            if previewed["display_id"] != preview["display_id"]:
                raise ValidationError(f"机台 {machine_id} 的共同游玩预览昵称不一致。")
            positioned = (
                own_registrations.get(entries[0]["registration_id"])
                or place_holders.get(entries[0]["registration_id"])
                if len(entries) == 1
                else None
            )
            if (
                positioned is None
                or positioned["preference"] != "OPEN_TO_JOIN"
                or positioned["fixed_pair"]
                or previewed["preference"] != "OPEN_TO_JOIN"
                or previewed["fixed_pair"]
            ):
                raise ValidationError(
                    f"机台 {machine_id} 的共同游玩预览与游玩偏好不一致。"
                )


def normalize_waiting_position(machine_id: str, index: int, source: Any) -> dict[str, Any]:
    if not isinstance(source, dict):
        raise ValidationError(f"机台 {machine_id} 的等待位置必须是对象。")
    registrations = normalize_registration_list(
        source.get("registrations"), f"机台 {machine_id} 位置 {index + 1}"
    )
    if not 1 <= len(registrations) <= 2:
        raise ValidationError(f"机台 {machine_id} 的每个等待位置必须包含 1 或 2 份登记。")
    validate_registration_group(registrations, f"机台 {machine_id} 位置 {index + 1}")

    fixed_pair = read_boolean(source, "fixed_pair")
    actual_fixed_pair = registrations[0]["fixed_pair"] if registrations else False
    if fixed_pair != actual_fixed_pair:
        raise ValidationError(f"机台 {machine_id} 位置 {index + 1} 的固定组合状态不一致。")

    position_id = read_public_id(source, "position_id")
    estimated_wait_minutes = read_optional_integer(
        source,
        "estimated_wait_minutes",
        minimum=0,
        maximum=MAX_ESTIMATED_WAIT_MINUTES,
    )
    return {
        "index": index + 1,
        "position_id": position_id,
        "fixed_pair": fixed_pair,
        "estimated_wait_minutes": estimated_wait_minutes,
        "estimated_wait_uncertain": read_estimated_wait_uncertain(
            source, estimated_wait_minutes
        ),
        "estimated_wait_upper_minutes": read_estimated_wait_upper_minutes(
            source, "estimated_wait_upper_minutes", estimated_wait_minutes
        ),
        "registrations": registrations,
        "common_play_preview": normalize_common_play_preview(
            source.get("common_play_preview")
        ),
    }


def normalize_common_play_preview(source: Any) -> dict[str, str] | None:
    if source is None:
        return None
    if not isinstance(source, dict):
        raise ValidationError("共同游玩预览必须是对象或 null。")
    return {
        "registration_id": read_public_id(source, "registration_id"),
        "display_id": read_string(source, "display_id", maximum_length=18),
    }


def normalize_registration_list(source: Any, label: str) -> list[dict[str, Any]]:
    if not isinstance(source, list):
        raise ValidationError(f"{label} 的登记必须是数组。")
    return [normalize_registration(value, label) for value in source]


def normalize_registration(source: Any, label: str) -> dict[str, Any]:
    if not isinstance(source, dict):
        raise ValidationError(f"{label}包含无效登记。")
    fixed_pair = read_boolean(source, "fixed_pair")
    fixed_pair_id = read_optional_public_id(source, "fixed_pair_id")
    if fixed_pair != (fixed_pair_id is not None):
        raise ValidationError(f"{label}的固定组合编号不一致。")
    temporarily_away = source.get("temporarily_away", False)
    if type(temporarily_away) is not bool:
        raise ValidationError("temporarily_away 必须是布尔值。")
    # 将轮空一次: at its next turn the registration goes to the tail, which counts one skipped
    # turn in temporary_away_skipped_turns, and the state ends. Older terminals leave it out.
    skips_one_turn = read_optional_flag(source, "skips_one_turn")
    # The turns the registration has missed since it last played. Terminals from 2026-11-28
    # on send the count at all times, so that 轮空一次 and 暂时离开 can say it before they are
    # confirmed; older ones send it only while one of the two states is set.
    temporary_away_skipped_turns = source.get("temporary_away_skipped_turns", 0)
    if (
        type(temporary_away_skipped_turns) is not int
        or temporary_away_skipped_turns < 0
        or temporary_away_skipped_turns > 3
    ):
        raise ValidationError("temporary_away_skipped_turns 数值无效。")
    deferred_once = read_boolean(source, "deferred_once")
    if sum((deferred_once, skips_one_turn, temporarily_away)) > 1:
        raise ValidationError("登记最多只能处于将暂缓一次、将轮空一次和暂时离开中的一种状态。")
    # 暂缓一次 has been used and the registration has not played a round since; and an
    # online registration has been checked in but has not played a round yet. Both only
    # restrict what players may ask for; older terminals leave them out.
    defer_one_round_used = read_optional_flag(source, "defer_one_round_used")
    online_registration_not_played = read_optional_flag(
        source, "online_registration_not_played"
    )
    no_show_count = read_integer(source, "no_show_count", minimum=0, maximum=10_000)
    last_no_show_action_was_defer = read_boolean(
        source, "last_no_show_action_was_defer"
    )
    if no_show_count == 0 and last_no_show_action_was_defer:
        raise ValidationError("没有未到场记录时不能包含上次处理方式。")
    online_registration_pending_check_in = source.get(
        "online_registration_pending_check_in", False
    )
    if type(online_registration_pending_check_in) is not bool:
        raise ValidationError("online_registration_pending_check_in 必须是布尔值。")
    registration_type = read_choice(source, "registration_type", REGISTRATION_TYPES)
    if online_registration_pending_check_in and registration_type != "PLAYER_PROFILE":
        raise ValidationError("待签到的线上登记必须关联玩家资料。")
    if online_registration_pending_check_in and (
        deferred_once or skips_one_turn or temporarily_away
    ):
        raise ValidationError("待签到的线上登记不能处于将暂缓一次、将轮空一次或暂时离开状态。")
    # 线上登记，已签到: an online registration that has completed its on-site check-in
    # (2026-11-28). It only decides what is shown, so it is not kept for a registration that
    # still waits for its check-in rather than refused. Older terminals leave it out.
    online_registration_checked_in = (
        read_optional_flag(source, "online_registration_checked_in")
        and not online_registration_pending_check_in
    )
    also_queues_at_paired_machine = source.get("also_queues_at_paired_machine", False)
    if type(also_queues_at_paired_machine) is not bool:
        raise ValidationError("also_queues_at_paired_machine 必须是布尔值。")
    if also_queues_at_paired_machine and fixed_pair:
        raise ValidationError(f"{label}的固定组合登记不能在两台机台之间安排。")
    # Only a registration of a player profile can be arranged between two machines: a temporary
    # one cannot be told that it is about to be moved.
    if also_queues_at_paired_machine and registration_type != "PLAYER_PROFILE":
        raise ValidationError(f"{label}的临时登记不能在两台机台之间安排。")
    # The registration gave up its place at the paired machine until it has played a round.
    # The terminal keeps this flag independently of the player's choice above, so it may be
    # set while that choice is off.
    skips_paired_machine_this_round = source.get(
        "skips_paired_machine_this_round", False
    )
    if type(skips_paired_machine_this_round) is not bool:
        raise ValidationError("skips_paired_machine_this_round 必须是布尔值。")
    # A preview at the other machine announces that this registration may be moved there, and
    # from when on. The moment is left out while the terminal holds the count. Both only mean
    # something for a registration whose choice above is on; without it they are not kept.
    paired_arrangement_announced = source.get("paired_arrangement_announced", False)
    if type(paired_arrangement_announced) is not bool:
        raise ValidationError("paired_arrangement_announced 必须是布尔值。")
    paired_arrangement_not_before = source.get("paired_arrangement_not_before")
    if paired_arrangement_not_before is not None:
        if (
            type(paired_arrangement_not_before) is not int
            or paired_arrangement_not_before < 0
        ):
            raise ValidationError("paired_arrangement_not_before 数值无效。")
        if not paired_arrangement_announced:
            raise ValidationError(
                "paired_arrangement_not_before 只能与 paired_arrangement_announced 一同出现。"
            )
    if not also_queues_at_paired_machine:
        paired_arrangement_announced = False
        paired_arrangement_not_before = None
    # The wait estimate counts pending online registrations as checking in. When some of those
    # ahead may not, this is the earlier wait the registration then has (maintainer,
    # 2026-11-26); the terminal sends it only when it is shown earlier. Older terminals leave it
    # out.
    wait_minutes_if_online_missing = read_optional_integer(
        source, "wait_minutes_if_online_missing", minimum=0, maximum=100_000
    )
    # A waiting position shows the earlier of its two registrations. Where that is the other
    # one's, which may be arranged to the other machine of a pair, this is this registration's
    # own wait as the terminal shows it to it (review 2026-11-27); sent only where it differs.
    # Older terminals leave both out.
    own_estimated_wait_minutes = read_optional_integer(
        source, "own_estimated_wait_minutes", minimum=0, maximum=100_000
    )
    own_estimated_wait_uncertain = (
        read_optional_flag(source, "own_estimated_wait_uncertain")
        and own_estimated_wait_minutes is not None
    )
    own_estimated_wait_upper_minutes = read_estimated_wait_upper_minutes(
        source, "own_estimated_wait_upper_minutes", own_estimated_wait_minutes
    )
    # The wait if the registration stays at its machine, which the dialog of its preview at the
    # other machine of a pair sets beside its own wait (2026-11-28); the terminal sends it only
    # where the two differ, and only a registration that may be arranged elsewhere has it.
    # Older terminals leave both out.
    estimated_wait_here_minutes = read_optional_integer(
        source, "estimated_wait_here_minutes", minimum=0, maximum=100_000
    )
    if not also_queues_at_paired_machine:
        estimated_wait_here_minutes = None
    estimated_wait_here_uncertain = (
        read_optional_flag(source, "estimated_wait_here_uncertain")
        and estimated_wait_here_minutes is not None
    )
    # A registration that plays alone may let an open registration behind it pass over it and
    # play with the open registration ahead of it (maintainer, 2026-11-26), and so may a fixed
    # pair (2026-11-27), whose two registrations then both carry the choice; see
    # validate_registration_group. The terminal sends the choice only while it applies; it is
    # not kept for any other registration. passing_over names the registrations that allow
    # this and that this one passes over: while it waits, as the terminal plans it; in the
    # playing position, as it happened in this round. Whether the ids belong to this snapshot
    # is checked in normalize_snapshot. Older terminals leave both out.
    preference = read_choice(source, "preference", PREFERENCES)
    allows_passing = read_optional_flag(source, "allows_passing")
    # A waiting registration of the group that enters a playing position next, which the
    # player app reminds (即将轮到, 2026-11-28). Older terminals leave it out.
    next_group = read_optional_flag(source, "next_group")
    if preference != "SOLO" and not fixed_pair:
        allows_passing = False
    passing_over = read_passing_over(source)
    registration_id = read_public_id(source, "registration_id")
    if registration_id in passing_over:
        raise ValidationError("passing_over 不能包含这份登记本身。")
    created_at = read_integer(source, "created_at", minimum=1)
    online_check_in_started_at = source.get("online_check_in_started_at", created_at)
    if type(online_check_in_started_at) is not int or online_check_in_started_at < 1:
        raise ValidationError("online_check_in_started_at 数值无效。")

    return {
        "registration_id": registration_id,
        "display_id": read_string(source, "display_id", maximum_length=18),
        "preference": preference,
        "deferred_once": deferred_once,
        "skips_one_turn": skips_one_turn,
        "temporarily_away": temporarily_away,
        "temporary_away_skipped_turns": temporary_away_skipped_turns,
        "defer_one_round_used": defer_one_round_used,
        "online_registration_not_played": online_registration_not_played,
        "fixed_pair": fixed_pair,
        "fixed_pair_id": fixed_pair_id,
        "no_show_count": no_show_count,
        "last_no_show_action_was_defer": last_no_show_action_was_defer,
        "online_registration_pending_check_in": online_registration_pending_check_in,
        "online_registration_checked_in": online_registration_checked_in,
        "also_queues_at_paired_machine": also_queues_at_paired_machine,
        "skips_paired_machine_this_round": skips_paired_machine_this_round,
        "paired_arrangement_announced": paired_arrangement_announced,
        "paired_arrangement_not_before": paired_arrangement_not_before,
        "wait_minutes_if_online_missing": wait_minutes_if_online_missing,
        "own_estimated_wait_minutes": own_estimated_wait_minutes,
        "own_estimated_wait_uncertain": own_estimated_wait_uncertain,
        "own_estimated_wait_upper_minutes": own_estimated_wait_upper_minutes,
        "estimated_wait_here_minutes": estimated_wait_here_minutes,
        "estimated_wait_here_uncertain": estimated_wait_here_uncertain,
        "allows_passing": allows_passing,
        "next_group": next_group,
        "passing_over": passing_over,
        "registration_type": registration_type,
        "created_at": created_at,
        "online_check_in_started_at": online_check_in_started_at,
        "last_played_at": read_optional_integer(source, "last_played_at", minimum=1),
    }


def read_passing_over(source: dict[str, Any]) -> list[str]:
    """The registration ids of passing_over; absent or null means none."""
    value = source.get("passing_over")
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_PASSING_OVER:
        raise ValidationError("passing_over 必须是最多 20 项的登记编号数组。")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or PUBLIC_ID_PATTERN.fullmatch(item) is None:
            raise ValidationError("passing_over 中包含无效登记编号。")
        if item in result:
            raise ValidationError("passing_over 中不能有重复登记编号。")
        result.append(item)
    return result


def normalize_supported_queue_operations(source: Any) -> list[str]:
    """
    The remote operations the terminal can carry out, in the order it names them. Older
    terminals leave the list out, which means none of TERMINAL_DECLARED_QUEUE_OPERATIONS.
    A name this server does not know is dropped rather than refused, so that a newer terminal
    can declare a new operation before the server that handles it is deployed.
    """
    if source is None:
        return []
    if not isinstance(source, list) or len(source) > MAX_SUPPORTED_QUEUE_OPERATIONS:
        raise ValidationError("supported_queue_operations 必须是操作名称的数组。")
    result: list[str] = []
    for item in source:
        if not isinstance(item, str) or QUEUE_OPERATION_NAME_PATTERN.fullmatch(item) is None:
            raise ValidationError("supported_queue_operations 必须是操作名称的数组。")
        if item in KNOWN_TERMINAL_QUEUE_OPERATIONS and item not in result:
            result.append(item)
    return result


def validate_registration_group(registrations: list[dict[str, Any]], label: str) -> None:
    fixed_registrations = [registration for registration in registrations if registration["fixed_pair"]]
    if not fixed_registrations:
        return
    if len(registrations) != 2 or len(fixed_registrations) != 2:
        raise ValidationError(f"{label}的固定组合必须正好包含 2 个登记。")
    pair_ids = {registration["fixed_pair_id"] for registration in fixed_registrations}
    if len(pair_ids) != 1:
        raise ValidationError(f"{label}的固定组合编号不一致。")
    absence_states = {
        (
            registration["deferred_once"],
            registration["skips_one_turn"],
            registration["temporarily_away"],
            registration["temporary_away_skipped_turns"],
            registration["online_registration_pending_check_in"],
        )
        for registration in fixed_registrations
    }
    if len(absence_states) != 1:
        raise ValidationError(f"{label}的固定组合可用状态不一致。")
    # Letting others pass is one choice for the pair: it counts only when both registrations
    # carry it. Like passing_over it only decides what is shown, so a pair that disagrees is
    # shown without the choice rather than refused.
    pair_allows_passing = all(
        registration["allows_passing"] for registration in fixed_registrations
    )
    for registration in fixed_registrations:
        registration["allows_passing"] = pair_allows_passing


def all_machine_registrations(machine: dict[str, Any]):
    yield from machine["playing"]
    for position in machine["waiting_positions"]:
        yield from position["registrations"]


def attach_public_registration_contacts(
    machines: dict[str, dict[str, Any]], contacts: list[dict[str, Any]]
) -> None:
    qq_by_registration_id = {
        contact["registration_id"]: contact["qq_number"]
        for contact in contacts
        if contact["public_qq"]
    }
    for machine in machines.values():
        for registration in all_machine_registrations(machine):
            registration["qq_number"] = qq_by_registration_id.get(
                registration["registration_id"]
            )


def read_string(source: dict[str, Any], key: str, maximum_length: int) -> str:
    value = source.get(key)
    if not isinstance(value, str):
        raise ValidationError(f"{key} 必须是文本。")
    value = value.strip()
    if not value or len(value) > maximum_length:
        raise ValidationError(f"{key} 长度无效。")
    return value


def contains_control_characters(value: str) -> bool:
    """
    Whether the text holds a C0 or C1 control character, which includes tab, line feed and
    carriage return, or one of the Unicode line and paragraph separators.
    """
    return any(
        unicodedata.category(character) in {"Cc", "Zl", "Zp"} for character in value
    )


# How a refused nickname is named to the player, by field (2026-11-28: the field name itself,
# “nickname 长度或内容无效。”, used to reach players).
PLAYER_NAME_LABELS = {"nickname": "昵称", "display_id": "登记昵称"}


def read_player_name(source: dict[str, Any], key: str, maximum_length: int) -> str:
    """
    A nickname that a player, the Bot or the management app submits: read_string, and no
    line breaks or control characters inside it. The length rule is that of read_string; both
    refusals are sentences a player can act on.
    """
    label = PLAYER_NAME_LABELS.get(key)
    value = source.get(key)
    if label is not None and isinstance(value, str):
        if not 1 <= len(value.strip()) <= maximum_length:
            raise ValidationError(f"{label}应为 1 至 {maximum_length} 个字符，请重新填写。")
    value = read_string(source, key, maximum_length)
    if contains_control_characters(value):
        if label is not None:
            raise ValidationError(f"{label}不能包含换行、制表符等控制字符，请重新填写。")
        raise ValidationError(f"{key} 长度或内容无效。")
    return value


def read_registration_display_id(source: dict[str, Any], key: str) -> str:
    """
    The nickname of one registration as RENAME_REGISTRATION submits it: trimmed, 1 to 18
    characters counted as the terminal counts them (code points), and nothing a player
    nickname may not hold (read_player_name). A wrong length is answered in the terminal's
    own sentence.
    """
    value = source.get(key)
    if not isinstance(value, str):
        raise ValidationError(f"{key} 必须是文本。")
    if not 1 <= len(value.strip()) <= 18:
        raise ValidationError(REGISTRATION_DISPLAY_ID_LENGTH_REFUSAL)
    return read_player_name(source, key, maximum_length=18)


def read_optional_string(
    source: dict[str, Any], key: str, maximum_length: int
) -> str | None:
    value = source.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{key} 必须是文本。")
    value = value.strip()
    if not value:
        return None
    if len(value) > maximum_length or not value.isprintable():
        raise ValidationError(f"{key} 长度或内容无效。")
    return value


def read_optional_semantic_version(source: dict[str, Any], key: str) -> str | None:
    value = source.get(key)
    if value is None:
        return None
    normalized = normalize_semantic_version(value)
    if normalized is None:
        raise ValidationError(f"{key} 必须是有效的语义版本号。")
    return normalized[0]


def read_qq_number(source: dict[str, Any], key: str) -> str:
    value = source.get(key)
    if not isinstance(value, str) or QQ_NUMBER_PATTERN.fullmatch(value) is None:
        raise ValidationError(f"{key} 必须是 5 至 12 位 QQ 号。")
    return value


def read_boolean(source: dict[str, Any], key: str) -> bool:
    value = source.get(key)
    if type(value) is not bool:
        raise ValidationError(f"{key} 必须是布尔值。")
    return value


def read_optional_flag(source: dict[str, Any], key: str) -> bool:
    """A boolean that older terminals leave out; absent or null means false."""
    value = source.get(key)
    if value is None:
        return False
    if type(value) is not bool:
        raise ValidationError(f"{key} 必须是布尔值。")
    return value


def read_integer(
    source: dict[str, Any],
    key: str,
    minimum: int,
    maximum: int | None = None,
) -> int:
    value = source.get(key)
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise ValidationError(f"{key} 数值无效。")
    return value


def read_optional_integer(
    source: dict[str, Any],
    key: str,
    minimum: int,
    maximum: int | None = None,
) -> int | None:
    if source.get(key) is None:
        return None
    return read_integer(source, key, minimum, maximum)


def read_estimated_wait_upper_minutes(
    source: dict[str, Any], key: str, estimated_wait_minutes: int | None
) -> int | None:
    """
    For an uncertain wait: the wait if the system arranges no registration between the two
    machines of a pair, which the terminal sends only where it lies 24 minutes or more after
    the shown time (2026-11-28). Clients show it on its own line with its condition:
    系统未在两台机台之间安排登记时，……约 M 分钟后游玩。 Kept only beside an uncertain
    estimate; older terminals leave it out.
    """
    value = read_optional_integer(source, key, minimum=0, maximum=MAX_ESTIMATED_WAIT_MINUTES)
    if value is None or estimated_wait_minutes is None:
        return None
    uncertain_key = key.replace("_upper_minutes", "_uncertain")
    if source.get(uncertain_key) is not True or value <= estimated_wait_minutes:
        return None
    return value


def read_estimated_wait_uncertain(
    source: dict[str, Any], estimated_wait_minutes: int | None
) -> bool:
    """
    Whether a position's wait estimate may be inaccurate because the system may move
    registrations between the two machines of a pair. Older terminals leave it out, which
    means false; a position without an estimate is never marked.
    """
    value = source.get("estimated_wait_uncertain")
    if value is None:
        return False
    if type(value) is not bool:
        raise ValidationError("estimated_wait_uncertain 必须是布尔值。")
    return value and estimated_wait_minutes is not None


def read_choice(source: dict[str, Any], key: str, choices: set[str]) -> str:
    value = source.get(key)
    # The type is checked first: a list or an object cannot be looked up in a set and would
    # otherwise end the request with an unhandled error instead of a validation message.
    if not isinstance(value, str) or value not in choices:
        raise ValidationError(f"{key} 选项无效。")
    return value


def read_optional_choice(
    source: dict[str, Any], key: str, choices: set[str]
) -> str | None:
    if source.get(key) is None:
        return None
    return read_choice(source, key, choices)


def parse_uuid_text(value: Any) -> str | None:
    """
    The canonical text of a UUID that was given as a string, or None for anything else.
    `UUID()` itself fails with an AttributeError on a number or a list, which callers that
    only expect a ValueError would let through as an unhandled error.
    """
    if not isinstance(value, str):
        return None
    try:
        return str(UUID(value))
    except ValueError:
        return None


def read_uuid(source: dict[str, Any], key: str) -> str:
    value = source.get(key)
    if not isinstance(value, str):
        raise ValidationError(f"{key} 必须是 UUID。")
    try:
        return str(UUID(value))
    except ValueError as error:
        raise ValidationError(f"{key} 必须是 UUID。") from error


def read_public_id(source: dict[str, Any], key: str) -> str:
    value = source.get(key)
    if not isinstance(value, str) or PUBLIC_ID_PATTERN.fullmatch(value) is None:
        raise ValidationError(f"{key} 公开编号无效。")
    return value


def read_machine_internal_id(source: dict[str, Any], key: str) -> str:
    value = source.get(key)
    if not isinstance(value, str) or MACHINE_INTERNAL_ID_PATTERN.fullmatch(value) is None:
        raise ValidationError(f"{key} 机台内部标识无效。")
    return value


def read_optional_public_id(source: dict[str, Any], key: str) -> str | None:
    if source.get(key) is None:
        return None
    return read_public_id(source, key)


app = create_app()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8080")), debug=False)
