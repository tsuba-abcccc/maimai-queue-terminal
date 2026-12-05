#!/usr/bin/env python3
"""Install a maimai Q release package on a venue's server, back it up first, and undo it.

Run on the server as root, usually through deploy.sh or server-apply.sh:

    server_apply.py --config venue.env apply maimai-q-1.0.2.tar.gz [--only server,site,terminal,mobile]
                    [--hold-terminal] [--force]
    server_apply.py --config venue.env open-terminal 1.0.2 [--force]
    server_apply.py --config venue.env rollback <backup name> [--with-database]
    server_apply.py --config venue.env list-backups
    server_apply.py --config venue.env status

Every step stops at the first failure and puts back what it had already changed. The venue's own
settings (tokens, domain) stay in the server's environment file; this script never reads it.
Python 3.8 or later, standard library only.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

PROJECT_CERTIFICATE_SHA256 = "daa2e919d2f8d956c0a93417aae601e6ec658edc5ae7c9673830c53f649ec925"
BACKUP_MARKER = ".maimai-q-backup"
PREVIOUS_SITE_MARKER = ".maimai-q-previous-site"
PARTS = ("server", "site", "terminal", "mobile")
LABELS = {"server": "服务端", "site": "网页端", "terminal": "现场终端更新", "mobile": "移动端更新"}
# Where each kind of package is in release.json, in the package and on the server.
UPDATES = {
    "terminal": {"directory": "UPDATES_DIR", "manifest": "terminal-update.json", "folder": "terminal",
                 "record": "manifest", "who": "终端"},
    "mobile": {"directory": "MOBILE_UPDATES_DIR", "manifest": "mobile-update.json", "folder": "mobile",
               "record": "mobile_manifest", "who": "移动端"},
}
DEFAULTS = {
    "SERVER_DIR": "/opt/maimai-queue-status",
    "SERVER_VENV": "",
    "SERVICE_NAME": "maimai-queue-status",
    "SERVER_PORT": "8081",
    "DATABASE_PATH": "/var/lib/maimai-queue-status/queue.db",
    "SITE_DIR": "/var/www/queue-site/dist",
    "UPDATES_DIR": "/var/www/queue-site/terminal-updates",
    # Empty: mobile-updates beside the terminal's folder.
    "MOBILE_UPDATES_DIR": "",
    "BACKUP_DIR": "/var/backups/maimai-queue-status",
    "KEEP_BACKUPS": "5",
    "KEEP_PREVIOUS_SITES": "2",
    "CERTIFICATE_SHA256": PROJECT_CERTIFICATE_SHA256,
    "RESTART_COMMAND": "",
    "STOP_COMMAND": "",
    "PIP_INSTALL": "auto",
    "HEALTH_TIMEOUT_SECONDS": "40",
}


class Failure(Exception):
    """A step that cannot go on; the message is shown to the deployer as it is."""


def say(message):
    print(message, flush=True)


# ---------------------------------------------------------------- configuration


def read_config(path):
    """KEY=value lines as written for the shell; quotes around a value are removed."""
    values = dict(DEFAULTS)
    with open(path, encoding="utf-8") as source:
        for number, raw in enumerate(source, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            match = re.fullmatch(r"([A-Z][A-Z0-9_]*)=(.*)", line)
            if not match:
                raise Failure("配置文件第 {} 行看不懂：{}".format(number, line))
            key, value = match.groups()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            values[key] = value
    if not values["SERVER_VENV"]:
        values["SERVER_VENV"] = os.path.join(values["SERVER_DIR"], "venv")
    return values


# ---------------------------------------------------------------- small helpers


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    try:
        with open(path, encoding="utf-8") as source:
            return json.load(source)
    except (OSError, ValueError):
        return None


def timestamp():
    return datetime.datetime.now().strftime("%Y%m%d%H%M%S")


def owner_of(path):
    info = os.stat(path)
    return info.st_uid, info.st_gid


def chown_like(path, reference_owner):
    if reference_owner is None or os.geteuid() != 0:
        return
    os.chown(path, *reference_owner)


def install_file(source, target, mode=0o644, owner=None):
    """Writes the file beside the target first, then renames it over: never half a file."""
    directory = os.path.dirname(target)
    handle, temporary = tempfile.mkstemp(prefix=".maimai-q-", dir=directory)
    os.close(handle)
    try:
        shutil.copyfile(source, temporary)
        os.chmod(temporary, mode)
        chown_like(temporary, owner)
        os.replace(temporary, target)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def write_json_file(target, data, owner=None):
    directory = os.path.dirname(target)
    handle, temporary = tempfile.mkstemp(prefix=".maimai-q-", suffix=".new", dir=directory)
    with os.fdopen(handle, "w", encoding="utf-8") as output:
        json.dump(data, output, ensure_ascii=False, indent=2)
        output.write("\n")
    os.chmod(temporary, 0o644)
    chown_like(temporary, owner)
    os.replace(temporary, target)


def set_tree_modes(root, owner=None):
    for directory, subdirectories, files in os.walk(root):
        os.chmod(directory, 0o755)
        chown_like(directory, owner)
        for name in files:
            path = os.path.join(directory, name)
            os.chmod(path, 0o644)
            chown_like(path, owner)


def http_get(url, timeout=5):
    request = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


# ---------------------------------------------------------------- the package


def extract_package(package, staging):
    """Unpacks into staging; refuses links, absolute paths and paths leaving the package."""
    with tarfile.open(package, "r:gz") as archive:
        members = archive.getmembers()
        tops = set()
        for member in members:
            name = member.name
            if name.startswith("/") or ".." in name.split("/"):
                raise Failure("发布包里有不安全的路径：{}".format(name))
            if not (member.isfile() or member.isdir()):
                raise Failure("发布包里有链接或特殊文件：{}".format(name))
            tops.add(name.split("/")[0])
        if len(tops) != 1:
            raise Failure("发布包的顶层应当只有一个目录。")
        for member in members:
            if hasattr(tarfile, "data_filter"):  # Python 3.12+ and recent security releases
                archive.extract(member, staging, filter="data")
            else:
                archive.extract(member, staging)
    root = os.path.join(staging, tops.pop())
    if not os.path.isfile(os.path.join(root, "release.json")):
        raise Failure("发布包里没有 release.json。")
    return root


def verify_package(root, config):
    sums = os.path.join(root, "SHA256SUMS")
    if not os.path.isfile(sums):
        raise Failure("发布包里没有 SHA256SUMS。")
    listed = {}
    with open(sums, encoding="utf-8") as source:
        for line in source:
            line = line.strip()
            if not line:
                continue
            digest, name = line.split(None, 1)
            listed[name.lstrip("*")] = digest
    present = set()
    for directory, _, files in os.walk(root):
        for name in files:
            relative = os.path.relpath(os.path.join(directory, name), root)
            if relative != "SHA256SUMS":
                present.add(relative)
    if present != set(listed):
        missing = sorted(set(listed) - present)
        extra = sorted(present - set(listed))
        raise Failure("发布包内容与 SHA256SUMS 不符。缺少：{}；多出：{}".format(missing[:5], extra[:5]))
    for name, digest in listed.items():
        if sha256_of(os.path.join(root, name)) != digest:
            raise Failure("校验和不符：{}".format(name))
    release = read_json(os.path.join(root, "release.json"))
    if not isinstance(release, dict) or release.get("format") != 1:
        raise Failure("release.json 的格式不对。")
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(release.get("version", ""))):
        raise Failure("release.json 里没有有效的版本号。")
    expected = config["CERTIFICATE_SHA256"].lower()
    if expected and str(release.get("certificate_sha256", "")).lower() != expected:
        raise Failure(
            "安装包的签名证书指纹 {} 与配置的 {} 不同，不是你信任的发布。".format(
                release.get("certificate_sha256"), expected))
    for kind, update in UPDATES.items():
        component = (release.get("components") or {}).get(kind)
        if not component:
            continue
        manifest = read_json(os.path.join(root, update["folder"], update["manifest"])) or {}
        if (manifest.get("versionCode") != component.get("build")
                or manifest.get("asset") != os.path.basename(component.get("file", ""))
                or manifest.get("sha256") != component.get("sha256")
                or manifest.get("tag") != release.get("tag")):
            raise Failure("{} 与 release.json 不一致。".format(update["manifest"]))
    return release


# ---------------------------------------------------------------- what is on the server now


def installed_server_version(config):
    try:
        with open(os.path.join(config["SERVER_DIR"], "app.py"), encoding="utf-8") as source:
            match = re.search(r'^SERVER_VERSION = "([^"]+)"', source.read(), re.M)
            return match.group(1) if match else "（旧版，未记录版本）"
    except OSError:
        return "（没有安装）"


def installed_site_version(config):
    data = read_json(os.path.join(config["SITE_DIR"], "queue-client-version.json")) or {}
    return data.get("version") or "（未知）"


def updates_dir(config, kind):
    configured = config[UPDATES[kind]["directory"]]
    if configured:
        return configured
    return os.path.join(os.path.dirname(config["UPDATES_DIR"].rstrip("/")), "mobile-updates")


def live_manifest_path(config, kind):
    return os.path.join(updates_dir(config, kind), UPDATES[kind]["manifest"])


def live_manifest(config, kind):
    return read_json(live_manifest_path(config, kind))


def describe_update(manifest):
    if not manifest:
        return "（没有提供更新）"
    return "{}（构建 {}）".format(manifest.get("versionName"), manifest.get("versionCode"))


def current_state(config):
    return {
        "server": installed_server_version(config),
        "site": installed_site_version(config),
        "terminal": describe_update(live_manifest(config, "terminal")),
        "mobile": describe_update(live_manifest(config, "mobile")),
    }


# ---------------------------------------------------------------- backups


def backup_root(config):
    root = config["BACKUP_DIR"]
    os.makedirs(root, mode=0o700, exist_ok=True)
    return root


def backup_database(config, target):
    path = config["DATABASE_PATH"]
    if not os.path.isfile(path):
        return False
    before = {suffix: owner_of(path + suffix) for suffix in ("", "-wal", "-shm")
              if os.path.exists(path + suffix)}
    source = sqlite3.connect("file:{}?mode=ro".format(path), uri=True, timeout=30)
    try:
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
            result = destination.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            destination.close()
    finally:
        source.close()
    os.chmod(target, 0o600)
    # Opening the database as root must not leave files the service can no longer write.
    owner = before.get("")
    for suffix in ("-wal", "-shm"):
        if os.path.exists(path + suffix) and owner is not None:
            chown_like(path + suffix, owner)
    if result != "ok":
        raise Failure("数据库备份的完整性检查未通过：{}".format(result))
    return True


def make_backup(config, version, parts, state):
    name = "{}-{}".format(timestamp(), version)
    directory = os.path.join(backup_root(config), name)
    os.makedirs(directory, mode=0o700)
    with open(os.path.join(directory, BACKUP_MARKER), "w") as marker:
        marker.write("maimai Q deploy backup\n")
    record = {"name": name, "version": version, "parts": list(parts), "before": state,
              "files": {}}
    if backup_database(config, os.path.join(directory, "queue.db")):
        record["files"]["database"] = "queue.db"
    server_files = []
    for name_ in SERVER_FILES:
        source = os.path.join(config["SERVER_DIR"], name_)
        if os.path.isfile(source):
            os.makedirs(os.path.join(directory, "server"), exist_ok=True)
            shutil.copy2(source, os.path.join(directory, "server", name_))
            server_files.append(name_)
    record["files"]["server"] = server_files
    if os.path.isdir(config["SITE_DIR"]):
        shutil.copytree(config["SITE_DIR"], os.path.join(directory, "site"), symlinks=True)
        record["files"]["site"] = "site"
    for kind, update in UPDATES.items():
        manifest = live_manifest_path(config, kind)
        record["files"][update["record"]] = None
        if os.path.isfile(manifest):
            shutil.copy2(manifest, os.path.join(directory, update["manifest"]))
            record["files"][update["record"]] = update["manifest"]
    with open(os.path.join(directory, "backup.json"), "w", encoding="utf-8") as output:
        json.dump(record, output, ensure_ascii=False, indent=2)
    prune_backups(config)
    return directory


def our_backups(config):
    root = config["BACKUP_DIR"]
    if not os.path.isdir(root):
        return []
    names = [name for name in os.listdir(root)
             if os.path.isfile(os.path.join(root, name, BACKUP_MARKER))]
    return sorted(names)


def prune_backups(config):
    keep = max(1, int(config["KEEP_BACKUPS"]))
    for name in our_backups(config)[:-keep]:
        shutil.rmtree(os.path.join(config["BACKUP_DIR"], name))
        say("  已清理旧备份 {}".format(name))


# ---------------------------------------------------------------- the service


def restart_service(config):
    command = config["RESTART_COMMAND"] or "systemctl restart {}".format(config["SERVICE_NAME"])
    result = subprocess.run(command, shell=True)
    if result.returncode != 0:
        raise Failure("重启服务失败：{}".format(command))


def wait_until_healthy(config, expected_version=None):
    deadline = time.time() + int(config["HEALTH_TIMEOUT_SECONDS"])
    base = "http://127.0.0.1:{}".format(config["SERVER_PORT"])
    last = "没有响应"
    while time.time() < deadline:
        try:
            status, _ = http_get(base + "/healthz", timeout=3)
            if status == 200:
                if expected_version is None:
                    return
                status, body = http_get(base + "/api/versions", timeout=10)
                if status == 200:
                    data = json.loads(body.decode("utf-8"))
                    server = next((item for item in data.get("components", [])
                                   if item.get("key") == "server"), {})
                    running = (server.get("current") or {}).get("version")
                    if running == expected_version:
                        return
                    last = "运行中的服务端版本是 {}".format(running)
                else:
                    last = "/api/versions 返回 {}".format(status)
            else:
                last = "健康检查返回 {}".format(status)
        except (OSError, ValueError) as error:
            last = str(error)
        time.sleep(1)
    raise Failure("服务端没有正常启动（{}）。".format(last))


# ---------------------------------------------------------------- the parts


# The server's files in a release package and in SERVER_DIR: webpush.py (1.2.0) is imported by
# app.py, generate_vapid_key.py makes the key for web push.
SERVER_FILES = ("app.py", "webpush.py", "generate_vapid_key.py", "requirements.txt")


def deploy_server(config, root, release, backup_dir, undo):
    target_dir = config["SERVER_DIR"]
    if not os.path.isdir(target_dir):
        raise Failure("服务端目录 {} 不存在。首次部署请先按 docs/deploy.md 建好服务。".format(target_dir))
    old_requirements = os.path.join(target_dir, "requirements.txt")
    new_requirements = os.path.join(root, "server", "requirements.txt")
    requirements_changed = (not os.path.isfile(old_requirements)
                            or sha256_of(old_requirements) != sha256_of(new_requirements))

    def put_back():
        for name in SERVER_FILES:
            saved = os.path.join(backup_dir, "server", name)
            if os.path.isfile(saved):
                target = os.path.join(target_dir, name)
                install_file(saved, target, owner=owner_of(target) if os.path.exists(target) else None)
        restart_service(config)
        wait_until_healthy(config)

    undo.append(("服务端", put_back))
    for name in SERVER_FILES:
        # Release packages before 1.2.0 carry app.py and requirements.txt only.
        if not os.path.isfile(os.path.join(root, "server", name)):
            continue
        target = os.path.join(target_dir, name)
        owner = owner_of(target) if os.path.exists(target) else owner_of(target_dir)
        install_file(os.path.join(root, "server", name), target, owner=owner)
    pip_mode = config["PIP_INSTALL"].lower()
    if pip_mode == "yes" or (pip_mode == "auto" and requirements_changed):
        pip = os.path.join(config["SERVER_VENV"], "bin", "pip")
        say("  安装依赖（{}）".format(pip))
        if subprocess.run([pip, "install", "-q", "-r", os.path.join(target_dir, "requirements.txt")]).returncode != 0:
            raise Failure("安装服务端依赖失败。")
    restart_service(config)
    version = (release["components"].get("server") or {}).get("version")
    wait_until_healthy(config, expected_version=version)
    say("  服务端已更新为 {}，健康检查通过。".format(version))


def assets_referenced(site_dir):
    """Hashed files the current pages load, kept so that a page cached by a CDN still works."""
    found = set()
    for directory, _, files in os.walk(site_dir):
        for name in files:
            if name.endswith(".html"):
                with open(os.path.join(directory, name), encoding="utf-8", errors="replace") as page:
                    found.update(re.findall(r'["\'(/]assets/([A-Za-z0-9._-]+)', page.read()))
    return found


def deploy_site(config, root, release, backup_dir, undo):
    site_dir = config["SITE_DIR"].rstrip("/")
    parent, base = os.path.dirname(site_dir), os.path.basename(site_dir)
    stamp = timestamp()
    staged = os.path.join(parent, ".{}-new-{}".format(base, stamp))
    shutil.copytree(os.path.join(root, "site"), staged)
    owner = owner_of(site_dir) if os.path.isdir(site_dir) else None
    carried = 0
    if os.path.isdir(site_dir):
        old_assets = os.path.join(site_dir, "assets")
        new_assets = os.path.join(staged, "assets")
        os.makedirs(new_assets, exist_ok=True)
        for name in assets_referenced(site_dir):
            source = os.path.join(old_assets, name)
            if os.path.isfile(source) and not os.path.exists(os.path.join(new_assets, name)):
                shutil.copy2(source, os.path.join(new_assets, name))
                carried += 1
    set_tree_modes(staged, owner)
    previous = None
    if os.path.isdir(site_dir):
        previous = os.path.join(parent, "{}-previous-{}-{}".format(
            base, installed_site_version(config), stamp))
        os.rename(site_dir, previous)
        with open(os.path.join(previous, PREVIOUS_SITE_MARKER), "w") as marker:
            marker.write("moved aside by maimai Q deploy\n")

    def put_back():
        if os.path.isdir(site_dir):
            shutil.rmtree(site_dir)
        if previous and os.path.isdir(previous):
            os.remove(os.path.join(previous, PREVIOUS_SITE_MARKER))
            os.rename(previous, site_dir)

    undo.append(("网页端", put_back))
    os.rename(staged, site_dir)
    version = installed_site_version(config)
    expected = (release["components"].get("website") or {}).get("version")
    if version != expected:
        raise Failure("换上的网页端版本文件写的是 {}，应为 {}。".format(version, expected))
    prune_previous_sites(config)
    say("  网页端已更新为 {}（保留了旧页面引用的 {} 个文件）。".format(version, carried))


def prune_previous_sites(config):
    site_dir = config["SITE_DIR"].rstrip("/")
    parent, base = os.path.dirname(site_dir), os.path.basename(site_dir)
    ours = sorted(name for name in os.listdir(parent)
                  if name.startswith(base + "-previous-")
                  and os.path.isfile(os.path.join(parent, name, PREVIOUS_SITE_MARKER)))
    keep = max(1, int(config["KEEP_PREVIOUS_SITES"]))
    for name in sorted(ours, key=lambda n: n[-14:])[:-keep]:
        shutil.rmtree(os.path.join(parent, name))


def already_live(config, kind, manifest):
    live = live_manifest(config, kind) or {}
    return (live.get("versionCode") == manifest.get("versionCode")
            and live.get("sha256") == manifest.get("sha256"))


def check_build(config, kind, manifest, force):
    live = live_manifest(config, kind)
    if live and not force and int(manifest["versionCode"]) <= int(live.get("versionCode", 0)):
        raise Failure(
            "{}的构建号 {} 不大于线上清单的 {}，不会更新。确实要换回旧版本时加 --force。".format(
                "现场终端" if kind == "terminal" else "移动端",
                manifest["versionCode"], live.get("versionCode")))


def publish_manifest(config, kind, manifest):
    target = live_manifest_path(config, kind)
    owner = owner_of(target) if os.path.exists(target) else owner_of(updates_dir(config, kind))
    write_json_file(target, manifest, owner)


def deploy_update(config, kind, root, release, backup_dir, undo, hold, force):
    """The signed package and its manifest: the terminal's online update, or the player app's."""
    update = UPDATES[kind]
    component = release["components"][kind]
    manifest = read_json(os.path.join(root, update["folder"], update["manifest"]))
    check_build(config, kind, manifest, force)
    updates = updates_dir(config, kind)
    created_updates = False
    if not os.path.isdir(updates):
        if kind == "terminal":
            raise Failure("终端更新目录 {} 不存在。".format(updates))
        # First time the venue offers the player app: beside the terminal's folder, as it is.
        os.makedirs(updates)
        os.chmod(updates, 0o755)
        chown_like(updates, owner_of(os.path.dirname(updates)))
        created_updates = True
    owner = owner_of(updates)
    tag_dir = os.path.join(updates, release["tag"])
    created_dir = not os.path.isdir(tag_dir)
    os.makedirs(tag_dir, exist_ok=True)
    os.chmod(tag_dir, 0o755)
    chown_like(tag_dir, owner)
    apk_name = os.path.basename(component["file"])
    target = os.path.join(tag_dir, apk_name)
    created_apk = False
    if os.path.exists(target):
        if sha256_of(target) != component["sha256"]:
            raise Failure("{} 已存在且内容不同。各版本的安装包保留原地址，不覆盖。".format(target))
    else:
        install_file(os.path.join(root, component["file"]), target, owner=owner)
        created_apk = True
    if sha256_of(target) != component["sha256"]:
        raise Failure("放到服务器上的安装包校验和不符。")
    write_json_file(os.path.join(tag_dir, update["manifest"]), manifest, owner)

    def put_back():
        saved = os.path.join(backup_dir, update["manifest"])
        live = live_manifest_path(config, kind)
        if os.path.isfile(saved):
            install_file(saved, live, owner=owner)
        elif os.path.exists(live):
            os.remove(live)
        if created_apk:
            os.remove(target)
            os.remove(os.path.join(tag_dir, update["manifest"]))
            if created_dir:
                os.rmdir(tag_dir)
            if created_updates:
                os.rmdir(updates)

    undo.append((LABELS[kind], put_back))
    if hold:
        say("  {}安装包已放好，更新清单未换（--hold-{}）。".format(update["who"], kind))
        say("  验收用下载地址：<站点>/{}/{}/{}".format(os.path.basename(updates), release["tag"], apk_name))
        return
    publish_manifest(config, kind, manifest)
    say("  {}已开放：{}（构建 {}）。".format(LABELS[kind], manifest["versionName"], manifest["versionCode"]))


# ---------------------------------------------------------------- commands


def command_apply(config, args):
    parts = PARTS if not args.only else tuple(p.strip() for p in args.only.split(","))
    for part in parts:
        if part not in PARTS:
            raise Failure("--only 只能是 server、site、terminal、mobile（可用逗号连接多项）。")
    staging = tempfile.mkdtemp(prefix="maimai-q-stage-")
    try:
        root = extract_package(args.package, staging)
        release = verify_package(root, config)
        components = release.get("components") or {}
        wanted = [part for part in PARTS if part in parts]
        need = {"server": "server", "site": "website", "terminal": "terminal", "mobile": "mobile"}
        # Packages before 1.1.0 have no player app; only an explicit --only mobile misses it.
        if not args.only and not components.get("mobile"):
            wanted.remove("mobile")
        for part in wanted:
            if not components.get(need[part]):
                raise Failure("发布包里没有 {}。".format(part))
        say("发布包 {} 校验通过（提交 {}）。".format(release["version"], str(release.get("commit", ""))[:12]))
        before = current_state(config)
        for kind, update in UPDATES.items():
            if kind not in wanted:
                continue
            manifest = read_json(os.path.join(root, update["folder"], update["manifest"]))
            if already_live(config, kind, manifest) and not (kind == "terminal" and args.hold_terminal):
                wanted.remove(kind)
                say("{}已经是构建 {}，这次跳过。".format(LABELS[kind], manifest["versionCode"]))
            else:
                check_build(config, kind, manifest, args.force)
        if not wanted:
            say("没有需要部署的部分。")
            return
        backup_dir = make_backup(config, release["version"], wanted, before)
        say("已备份到 {}".format(backup_dir))
        undo = []
        try:
            if "server" in wanted:
                deploy_server(config, root, release, backup_dir, undo)
            if "site" in wanted:
                deploy_site(config, root, release, backup_dir, undo)
            if "terminal" in wanted:
                deploy_update(config, "terminal", root, release, backup_dir, undo, args.hold_terminal, args.force)
            if "mobile" in wanted:
                deploy_update(config, "mobile", root, release, backup_dir, undo, False, args.force)
        except BaseException as error:
            say("出错：{}".format(error))
            for label, put_back in reversed(undo):
                try:
                    put_back()
                    say("  已退回{}。".format(label))
                except BaseException as undo_error:  # keep undoing the rest
                    say("  退回{}失败：{}。备份在 {}".format(label, undo_error, backup_dir))
            raise Failure("部署未完成，已改的部分已退回。")
        after = current_state(config)
        say("")
        say("完成。各部分前后对照：")
        for key in PARTS:
            say("  {}：{} → {}".format(LABELS[key], before[key], after[key]))
        say("备份：{}".format(os.path.basename(backup_dir)))
        say("整体退回：deploy.sh --config <机厅配置> --rollback {}".format(os.path.basename(backup_dir)))
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def command_open_terminal(config, args):
    tag = "v" + args.version.lstrip("v")
    held = read_json(os.path.join(config["UPDATES_DIR"], tag, "terminal-update.json"))
    if not held:
        raise Failure("{} 下没有待开放的更新清单。".format(tag))
    apk = os.path.join(config["UPDATES_DIR"], tag, held["asset"])
    if not os.path.isfile(apk) or sha256_of(apk) != held["sha256"]:
        raise Failure("{} 的安装包不存在或校验和不符。".format(tag))
    check_build(config, "terminal", held, args.force)
    before = describe_update(live_manifest(config, "terminal"))
    backup_dir = os.path.join(backup_root(config), "{}-open-{}".format(timestamp(), tag))
    os.makedirs(backup_dir, mode=0o700)
    with open(os.path.join(backup_dir, BACKUP_MARKER), "w") as marker:
        marker.write("maimai Q deploy backup\n")
    live = os.path.join(config["UPDATES_DIR"], "terminal-update.json")
    record = {"name": os.path.basename(backup_dir), "version": args.version, "parts": ["terminal"],
              "before": {"terminal": before}, "files": {"server": [], "manifest": None}}
    if os.path.isfile(live):
        shutil.copy2(live, os.path.join(backup_dir, "terminal-update.json"))
        record["files"]["manifest"] = "terminal-update.json"
    with open(os.path.join(backup_dir, "backup.json"), "w", encoding="utf-8") as output:
        json.dump(record, output, ensure_ascii=False, indent=2)
    publish_manifest(config, "terminal", held)
    prune_backups(config)
    say("现场终端更新：{} → {}".format(before, describe_update(held)))
    say("退回：deploy.sh --config <机厅配置> --rollback {}".format(os.path.basename(backup_dir)))


def command_rollback(config, args):
    directory = os.path.join(config["BACKUP_DIR"], args.name)
    record = read_json(os.path.join(directory, "backup.json"))
    if not record or not os.path.isfile(os.path.join(directory, BACKUP_MARKER)):
        raise Failure("没有名为 {} 的部署备份。可用 --list-backups 查看。".format(args.name))
    parts = record.get("parts") or []
    files = record.get("files") or {}
    if args.with_database and files.get("database"):
        say("停止服务并换回数据库（备份之后写入的数据会丢失）")
        stop = config["STOP_COMMAND"] or "systemctl stop {}".format(config["SERVICE_NAME"])
        subprocess.run(stop, shell=True, check=False)
        path = config["DATABASE_PATH"]
        owner = owner_of(path) if os.path.exists(path) else None
        for suffix in ("-wal", "-shm"):
            if os.path.exists(path + suffix):
                os.remove(path + suffix)
        install_file(os.path.join(directory, files["database"]), path, mode=0o600, owner=owner)
    if "server" in parts and files.get("server"):
        for name in files["server"]:
            target = os.path.join(config["SERVER_DIR"], name)
            install_file(os.path.join(directory, "server", name), target,
                         owner=owner_of(target) if os.path.exists(target) else None)
        restart_service(config)
        wait_until_healthy(config)
        say("服务端已退回。")
    elif args.with_database:
        restart_service(config)
        wait_until_healthy(config)
    if "site" in parts and files.get("site"):
        site_dir = config["SITE_DIR"].rstrip("/")
        parent, base = os.path.dirname(site_dir), os.path.basename(site_dir)
        staged = os.path.join(parent, ".{}-rollback-{}".format(base, timestamp()))
        shutil.copytree(os.path.join(directory, files["site"]), staged, symlinks=True)
        owner = owner_of(site_dir) if os.path.isdir(site_dir) else None
        set_tree_modes(staged, owner)
        if os.path.isdir(site_dir):
            aside = os.path.join(parent, "{}-previous-{}-{}".format(
                base, installed_site_version(config), timestamp()))
            os.rename(site_dir, aside)
            with open(os.path.join(aside, PREVIOUS_SITE_MARKER), "w") as marker:
                marker.write("moved aside by maimai Q rollback\n")
        os.rename(staged, site_dir)
        say("网页端已退回。")
    for kind, update in UPDATES.items():
        if kind not in parts:
            continue
        live = live_manifest_path(config, kind)
        if files.get(update["record"]):
            install_file(os.path.join(directory, files[update["record"]]), live,
                         owner=owner_of(updates_dir(config, kind)))
        elif os.path.exists(live):
            os.remove(live)
        say("{}清单已退回。".format(LABELS[kind]))
    state = current_state(config)
    say("现在：" + "，".join("{} {}".format(LABELS[key], state[key]) for key in PARTS))


def command_list_backups(config, args):
    names = our_backups(config)
    if not names:
        say("还没有部署备份。")
    for name in names:
        record = read_json(os.path.join(config["BACKUP_DIR"], name, "backup.json")) or {}
        say("{}  部署前：{}".format(name, record.get("before")))


def command_status(config, args):
    for key, value in current_state(config).items():
        say("{}: {}".format(key, value))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--config", required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    apply = commands.add_parser("apply")
    apply.add_argument("package")
    apply.add_argument("--only")
    apply.add_argument("--hold-terminal", action="store_true")
    apply.add_argument("--force", action="store_true")
    opening = commands.add_parser("open-terminal")
    opening.add_argument("version")
    opening.add_argument("--force", action="store_true")
    rollback = commands.add_parser("rollback")
    rollback.add_argument("name")
    rollback.add_argument("--with-database", action="store_true")
    commands.add_parser("list-backups")
    commands.add_parser("status")
    args = parser.parse_args(argv)
    try:
        config = read_config(args.config)
        handler = {"apply": command_apply, "open-terminal": command_open_terminal,
                   "rollback": command_rollback, "list-backups": command_list_backups,
                   "status": command_status}[args.command]
        handler(config, args)
    except Failure as failure:
        print("停止：{}".format(failure), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
