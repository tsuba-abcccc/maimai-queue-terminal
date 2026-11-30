"""Generate terminal-update.json (or the player app's mobile-update.json, of the same format) from
the final signed Release attachment."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("apk", type=Path)
parser.add_argument("tag")
parser.add_argument("--aapt", default="aapt", help="Android SDK build-tools aapt")
parser.add_argument("--apksigner", default="apksigner", help="Android SDK build-tools apksigner")
parser.add_argument("--certificate", default="daa2e919d2f8d956c0a93417aae601e6ec658edc5ae7c9673830c53f649ec925",
                    help="SHA-256 of the signing certificate (default: the project's long-term one)")
parser.add_argument("--package", default="com.abcccc.maimaiqueue",
                    help="application id the APK must have (default: the terminal)")
args = parser.parse_args()
certs = subprocess.check_output(
    [args.apksigner, "verify", "--print-certs", str(args.apk)], text=True
)
expected = args.certificate.lower()
if re.findall(r"^Signer #\d+ certificate SHA-256 digest: (\w+)$", certs, re.M) != [expected]:
    parser.error("APK must use the project's long-term release certificate")
if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*", args.tag):
    parser.error("unsupported release tag")
if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\.apk", args.apk.name):
    parser.error("unsupported APK filename")
badging = subprocess.check_output(
    [args.aapt, "dump", "badging", str(args.apk)], text=True
)
package = next(line for line in badging.splitlines() if line.startswith("package:"))
fields = dict(re.findall(r"(\w+)='([^']*)'", package))
if fields["name"] != args.package:
    parser.error("expected the APK of " + args.package)
digest = hashlib.sha256()
with args.apk.open("rb") as source:
    for chunk in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(chunk)
print(json.dumps(dict(versionCode=int(fields["versionCode"]),
                      versionName=fields["versionName"], tag=args.tag,
                      asset=args.apk.name, sha256=digest.hexdigest()), indent=2))
