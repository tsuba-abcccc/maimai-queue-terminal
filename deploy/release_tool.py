#!/usr/bin/env python3
"""Helpers for deploy/release.sh: versions, APK checks, release.json and the release package.

    release_tool.py bump 1.0.2
    release_tool.py check 1.0.2 [--previous-manifest URL]
    release_tool.py builds                       # prints: local terminal management player build numbers
    release_tool.py check-apk APK FLAVOR 1.0.2 BUILD --aapt AAPT2
    release_tool.py package 1.0.2 --out DIR --commit SHA --certificate SHA256
    release_tool.py notes 1.0.2                  # the version's section of docs/update.md
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GRADLE = ROOT / "android" / "app" / "build.gradle.kts"
PLAYER_GRADLE = ROOT / "android" / "player-app" / "build.gradle.kts"
SERVER = ROOT / "cloud-server" / "app.py"
SITE_PACKAGE = ROOT / "public-site" / "package.json"
SITE_VERSION = ROOT / "public-site" / "public" / "queue-client-version.json"
CHANGELOG = ROOT / "docs" / "update.md"
# The player app (移动端) is a module of its own; its values are named playerAppVersion… there.
FLAVORS = ("local", "terminal", "management", "player")
PACKAGES = {"local": "com.abcccc.maimaiqueue.local", "terminal": "com.abcccc.maimaiqueue",
            "management": "com.abcccc.maimaiqueue.management", "player": "com.abcccc.maimaiqueue.player"}
NAMES = {"local": "本地版", "terminal": "现场终端", "management": "管理端", "player": "移动端"}
VERSION = re.compile(r"\d+\.\d+\.\d+")


class Stop(Exception):
    pass


def gradle_file(flavor):
    return PLAYER_GRADLE if flavor == "player" else GRADLE


def gradle_value_names(flavor):
    """The names of a flavor's version and build number in its Gradle file."""
    if flavor == "player":
        return "playerAppVersionName", "playerAppVersionCode"
    return flavor + "AppVersionName", flavor + "VersionCode"


def gradle_values():
    names, codes = {}, {}
    for flavor in FLAVORS:
        text = gradle_file(flavor).read_text(encoding="utf-8")
        name, code = gradle_value_names(flavor)
        names[flavor] = re.search(r'^val {} = "([^"]*)"'.format(name), text, re.M)
        codes[flavor] = re.search(r"^val {} = (\d+)".format(code), text, re.M)
        if not names[flavor] or not codes[flavor]:
            raise Stop("在 {} 里找不到{}版本号的写法。".format(
                gradle_file(flavor).relative_to(ROOT), NAMES[flavor]))
    return ({f: m.group(1) for f, m in names.items()}, {f: int(m.group(1)) for f, m in codes.items()})


def server_version():
    match = re.search(r'^SERVER_VERSION = "([^"]*)"', SERVER.read_text(encoding="utf-8"), re.M)
    if not match:
        raise Stop("cloud-server/app.py 里没有 SERVER_VERSION。")
    return match.group(1)


def site_versions():
    return (json.loads(SITE_PACKAGE.read_text(encoding="utf-8"))["version"],
            json.loads(SITE_VERSION.read_text(encoding="utf-8"))["version"])


def all_versions():
    names, _ = gradle_values()
    package_version, file_version = site_versions()
    return {
        "本地版（android/app/build.gradle.kts）": names["local"],
        "现场终端（android/app/build.gradle.kts）": names["terminal"],
        "管理端（android/app/build.gradle.kts）": names["management"],
        "移动端（android/player-app/build.gradle.kts）": names["player"],
        "服务端（cloud-server/app.py 的 SERVER_VERSION）": server_version(),
        "网页端（public-site/package.json）": package_version,
        "网页端（public-site/public/queue-client-version.json）": file_version,
    }


def command_bump(args):
    version = args.version
    if not VERSION.fullmatch(version):
        raise Stop("版本号要写成 X.Y.Z。")
    names, codes = gradle_values()
    for flavor in FLAVORS:
        path = gradle_file(flavor)
        name, code = gradle_value_names(flavor)
        text = path.read_text(encoding="utf-8")
        text = re.sub(r'^(val {} = )"[^"]*"'.format(name), r'\g<1>"{}"'.format(version), text, flags=re.M)
        text = re.sub(r"^(val {} = )\d+".format(code), r"\g<1>{}".format(codes[flavor] + 1), text, flags=re.M)
        path.write_text(text, encoding="utf-8")
    server = SERVER.read_text(encoding="utf-8")
    SERVER.write_text(re.sub(r'^SERVER_VERSION = "[^"]*"', 'SERVER_VERSION = "{}"'.format(version),
                             server, flags=re.M), encoding="utf-8")
    package = SITE_PACKAGE.read_text(encoding="utf-8")
    SITE_PACKAGE.write_text(re.sub(r'("version":\s*)"[^"]*"', r'\g<1>"{}"'.format(version), package, count=1),
                            encoding="utf-8")
    SITE_VERSION.write_text(json.dumps({"version": version}, indent=2) + "\n", encoding="utf-8")
    print("各处版本号已改为 {}；构建号：".format(version))
    for flavor in FLAVORS:
        print("  {}：{} → {}".format(NAMES[flavor], codes[flavor], codes[flavor] + 1))
    print("请检查 git diff，并在 docs/update.md 写好 {} 一节后提交。".format(version))


def published_builds(manifest_name, previous_url=None):
    found = []
    for path in (ROOT / "output").glob("release-*/**/" + manifest_name):
        try:
            found.append((int(json.loads(path.read_text(encoding="utf-8"))["versionCode"]), str(path)))
        except (OSError, ValueError, KeyError):
            pass
    if previous_url:
        with urllib.request.urlopen(previous_url, timeout=20) as response:
            found.append((int(json.loads(response.read().decode("utf-8"))["versionCode"]), previous_url))
    return found


def command_check(args):
    version = args.version
    problems = []
    for where, value in all_versions().items():
        if value != version:
            problems.append("{} 是 {}".format(where, value))
    if problems:
        raise Stop("版本号不一致（应都为 {}）：\n  ".format(version) + "\n  ".join(problems)
                   + "\n可以运行 bash deploy/release.sh bump {} 一次改好。".format(version))
    heading = re.search(r"^## {} ·[^\n]*$".format(re.escape(version)),
                        CHANGELOG.read_text(encoding="utf-8"), re.M)
    if not heading:
        raise Stop("docs/update.md 里没有 “## {} · …” 一节。".format(version))
    if "开发中" in heading.group(0) or "待发布" in heading.group(0):
        raise Stop("docs/update.md 的 {} 一节标题还写着开发中或待发布：{}".format(version, heading.group(0)))
    _, codes = gradle_values()
    for flavor, manifest, previous in (("terminal", "terminal-update.json", args.previous_manifest),
                                       ("player", "mobile-update.json", None)):
        earlier = [item for item in published_builds(manifest, previous) if item[0] >= codes[flavor]]
        if earlier:
            build, where = max(earlier)
            raise Stop("{}构建号 {} 不大于已发布的 {}（{}），检查更新时不会更新。".format(
                NAMES[flavor], codes[flavor], build, where))
    print("版本号一致（{}），更新日志已写好，终端构建号 {} 大于已发布的构建。".format(version, codes["terminal"]))


def command_builds(args):
    _, codes = gradle_values()
    print(" ".join(str(codes[f]) for f in FLAVORS))


def command_check_apk(args):
    badging = subprocess.check_output([args.aapt, "dump", "badging", args.apk], text=True)
    package = re.search(r"^package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", badging, re.M)
    problems = []
    if not package:
        raise Stop("读不出 {} 的包信息。".format(args.apk))
    name, code, version_name = package.groups()
    if name != PACKAGES[args.flavor]:
        problems.append("包名是 {}，应为 {}".format(name, PACKAGES[args.flavor]))
    if int(code) != int(args.build):
        problems.append("构建号是 {}，应为 {}".format(code, args.build))
    if version_name != args.version:
        problems.append("版本是 {}，应为 {}".format(version_name, args.version))
    if "application-debuggable" in badging:
        problems.append("是调试包")
    internet = "uses-permission: name='android.permission.INTERNET'" in badging
    if args.flavor == "local" and internet:
        problems.append("本地版不应有联网权限")
    if args.flavor != "local" and not internet:
        problems.append("缺少联网权限")
    if problems:
        raise Stop("{}：{}".format(os.path.basename(args.apk), "；".join(problems)))
    print("  {}：{} {}（构建 {}），不是调试包，联网权限{}。".format(
        args.flavor, name, version_name, code, "无" if args.flavor == "local" else "有"))


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def command_package(args):
    version = args.version
    out = Path(args.out).resolve()
    _, codes = gradle_values()
    name = "maimai-q-{}".format(version)
    stage = out / name
    if stage.exists():
        shutil.rmtree(stage)
    folders = {"terminal": "terminal", "player": "mobile", "local": "apps", "management": "apps"}
    apks = {f: out / "maimai-Q-{}-{}-{}.apk".format(version, codes[f], f) for f in FLAVORS}
    for flavor, apk in apks.items():
        if not apk.is_file():
            raise Stop("缺少签好名的 {}".format(apk.name))
    for flavor, apk in apks.items():
        copy(apk, stage / folders[flavor] / apk.name)
    copy(out / "terminal-update.json", stage / "terminal" / "terminal-update.json")
    copy(out / "mobile-update.json", stage / "mobile" / "mobile-update.json")
    # webpush.py (1.2.0) is imported by app.py; generate_vapid_key.py makes the push key.
    for file_name in ("app.py", "webpush.py", "generate_vapid_key.py", "requirements.txt",
                      "maimai-queue-status.service"):
        copy(ROOT / "cloud-server" / file_name, stage / "server" / file_name)
    copy(ROOT / "cloud-server" / "nginx-location.conf.example", stage / "nginx" / "server-locations.conf.example")
    copy(ROOT / "public-site" / "nginx-location.conf.example", stage / "nginx" / "site-locations.conf.example")
    site = ROOT / "public-site" / "dist"
    built = json.loads((site / "queue-client-version.json").read_text(encoding="utf-8"))["version"]
    if built != version:
        raise Stop("public-site/dist 里的网页端版本是 {}，不是这次的 {}；请重新构建网页端。".format(built, version))
    shutil.copytree(site, stage / "site")
    for file_name in ("deploy.sh", "server-apply.sh", "server_apply.py", "venue.env.example"):
        copy(ROOT / "deploy" / file_name, stage / "deploy" / file_name)
    for path in stage.rglob("._*"):
        path.unlink()
    components = {}
    for flavor in FLAVORS:
        # The venues' servers and the player app know it as "mobile" (/api/versions).
        components["mobile" if flavor == "player" else flavor] = {
                              "version": version, "build": codes[flavor],
                              "file": "{}/{}".format(folders[flavor], apks[flavor].name),
                              "sha256": sha256_of(apks[flavor])}
    components["server"] = {"version": server_version()}
    components["website"] = {"version": built}
    release = {
        "format": 1,
        "version": version,
        "tag": "v" + version,
        "commit": args.commit,
        "created_at": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        "certificate_sha256": args.certificate,
        "components": components,
    }
    (stage / "release.json").write_text(json.dumps(release, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sums = []
    for path in sorted(p for p in stage.rglob("*") if p.is_file()):
        sums.append("{}  {}".format(sha256_of(path), path.relative_to(stage).as_posix()))
    (stage / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    tarball = out / "{}.tar.gz".format(name)

    def normalise(info):
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        info.mode = 0o755 if info.isdir() else 0o644
        if "/deploy/" in info.name and info.name.endswith((".sh", ".py")):
            info.mode = 0o755
        return info

    with tarfile.open(tarball, "w:gz", format=tarfile.PAX_FORMAT) as archive:
        archive.add(stage, arcname=name, filter=normalise)
    shutil.copyfile(stage / "release.json", out / "release.json")
    assets = [apks[f] for f in FLAVORS] + [out / "release.json", tarball]
    lines = ["{}  {}".format(sha256_of(path), path.name) for path in assets]
    (out / "SHA256SUMS-{}.txt".format(version)).write_text("\n".join(lines) + "\n", encoding="utf-8")
    shutil.rmtree(stage)
    print("发布包：{}（{:.1f} MB）".format(tarball, tarball.stat().st_size / 1e6))


def command_notes(args):
    text = CHANGELOG.read_text(encoding="utf-8")
    match = re.search(r"^## {} ·.*?$(.*?)(?=^## )".format(re.escape(args.version)), text, re.M | re.S)
    if not match:
        raise Stop("docs/update.md 里没有 {} 一节。".format(args.version))
    print(match.group(1).strip())


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    bump = commands.add_parser("bump")
    bump.add_argument("version")
    check = commands.add_parser("check")
    check.add_argument("version")
    check.add_argument("--previous-manifest")
    commands.add_parser("builds")
    apk = commands.add_parser("check-apk")
    apk.add_argument("apk")
    apk.add_argument("flavor", choices=FLAVORS)
    apk.add_argument("version")
    apk.add_argument("build")
    apk.add_argument("--aapt", required=True)
    package = commands.add_parser("package")
    package.add_argument("version")
    package.add_argument("--out", required=True)
    package.add_argument("--commit", required=True)
    package.add_argument("--certificate", required=True)
    notes = commands.add_parser("notes")
    notes.add_argument("version")
    args = parser.parse_args()
    try:
        {"bump": command_bump, "check": command_check, "builds": command_builds,
         "check-apk": command_check_apk, "package": command_package, "notes": command_notes}[args.command](args)
    except Stop as stop:
        print("停止：{}".format(stop), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
