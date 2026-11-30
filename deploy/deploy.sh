#!/bin/bash
# Deploys a maimai Q release package to one venue's server over SSH, then checks the result from
# outside. See docs/deploy.md.
#
#   bash deploy/deploy.sh --config my-venue.env maimai-q-1.0.2.tar.gz
#        [--only server,site,terminal,mobile] [--hold-terminal] [--force]
#   bash deploy/deploy.sh --config my-venue.env --open-terminal 1.0.2 [--force]
#   bash deploy/deploy.sh --config my-venue.env --rollback <backup name> [--with-database]
#   bash deploy/deploy.sh --config my-venue.env --list-backups | --status
#   bash deploy/deploy.sh --config my-venue.env --verify maimai-q-1.0.2.tar.gz   (outside checks only)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

config="" package="" action="apply" target="" only="" hold="" force="" with_db=""
while [ $# -gt 0 ]; do
  case "$1" in
    --config) config="$2"; shift 2 ;;
    --only) only="$2"; shift 2 ;;
    --hold-terminal) hold=1; shift ;;
    --force) force=1; shift ;;
    --with-database) with_db=1; shift ;;
    --open-terminal) action="open-terminal"; target="$2"; shift 2 ;;
    --rollback) action="rollback"; target="$2"; shift 2 ;;
    --list-backups) action="list-backups"; shift ;;
    --status) action="status"; shift ;;
    --verify) action="verify"; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    -*) echo "不认识的选项：$1" >&2; exit 2 ;;
    *) package="$1"; shift ;;
  esac
done
[ -n "$config" ] && [ -f "$config" ] || { echo "需要 --config <机厅配置文件>（示例：deploy/venue.env.example）。" >&2; exit 2; }
# shellcheck disable=SC1090
set -a; . "$config"; set +a
: "${SSH_TARGET:?配置里缺少 SSH_TARGET}"
: "${SITE_URL:?配置里缺少 SITE_URL}"
SITE_URL="${SITE_URL%/}"
read -r -a ssh_options <<< "${SSH_OPTIONS:-}"
SUDO="${SUDO:-}"

remote() { ssh ${ssh_options[@]+"${ssh_options[@]}"} "$SSH_TARGET" "$@"; }
upload() { scp -q ${ssh_options[@]+"${ssh_options[@]}"} "$@"; }
sha256() { if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }

local_dir="$(mktemp -d "${TMPDIR:-/tmp}/maimai-q-deploy.XXXXXX")"
remote_dir=""
cleanup() {
  rm -rf "$local_dir"
  if [ -n "$remote_dir" ]; then remote "rm -rf '$remote_dir'" || true; fi
}
trap cleanup EXIT

tool="$here/server_apply.py"
version="" tag="" build="" asset="" apk_sha="" site_version="" mobile_build="-" mobile_asset="-"
if [ "$action" = "apply" ] || [ "$action" = "verify" ]; then
  [ -n "$package" ] && [ -f "$package" ] || { echo "缺少发布包文件。" >&2; exit 2; }
  echo "== 在本机校验发布包"
  tar -xzf "$package" -C "$local_dir"
  root="$(find "$local_dir" -mindepth 1 -maxdepth 1 -type d | head -1)"
  ( cd "$root" && while read -r digest name; do
      [ "$(sha256 "$name")" = "$digest" ] || { echo "校验和不符：$name" >&2; exit 1; }
    done < SHA256SUMS )
  read -r version tag build asset apk_sha site_version mobile_build mobile_asset < <(python3 - "$root/release.json" <<'PY'
import json, os, sys
r = json.load(open(sys.argv[1], encoding="utf-8"))
t = r["components"].get("terminal") or {}
m = r["components"].get("mobile") or {}
print(r["version"], r["tag"], t.get("build", "-"), os.path.basename(t.get("file", "-")),
      t.get("sha256", "-"), (r["components"].get("website") or {}).get("version", "-"),
      m.get("build", "-"), os.path.basename(m.get("file", "-")))
PY
)
  expected="${CERTIFICATE_SHA256:-daa2e919d2f8d956c0a93417aae601e6ec658edc5ae7c9673830c53f649ec925}"
  apksigner="$(ls -d "${ANDROID_HOME:-/nonexistent}"/build-tools/*/apksigner 2>/dev/null | sort -V | tail -1 || true)"
  if [ -n "$apksigner" ] && [ "$asset" != "-" ]; then
    digest="$("$apksigner" verify --print-certs "$root/terminal/$asset" | awk '/Signer #1 certificate SHA-256 digest/ {print $NF}')"
    [ "$digest" = "$expected" ] || { echo "终端安装包的证书指纹 $digest 与配置的不同。" >&2; exit 1; }
    if [ "$mobile_asset" != "-" ]; then
      digest="$("$apksigner" verify --print-certs "$root/mobile/$mobile_asset" | awk '/Signer #1 certificate SHA-256 digest/ {print $NF}')"
      [ "$digest" = "$expected" ] || { echo "移动端安装包的证书指纹 $digest 与配置的不同。" >&2; exit 1; }
    fi
    echo "签名证书指纹一致。"
  else
    echo "（本机没有 apksigner，证书指纹由服务器按 release.json 核对。）"
  fi
  tool="$root/deploy/server_apply.py"
  echo "发布包 $version 校验通过。"
fi

if [ "$action" != "verify" ]; then
echo "== 上传到 $SSH_TARGET"
remote_dir="$(remote "mktemp -d /tmp/maimai-q-deploy.XXXXXX")"
upload "$tool" "$config" "$SSH_TARGET:$remote_dir/"
cfg="$remote_dir/$(basename "$config")"
args=()
case "$action" in
  apply)
    upload "$package" "$SSH_TARGET:$remote_dir/package.tar.gz"
    args=(apply "$remote_dir/package.tar.gz")
    [ -n "$only" ] && args+=(--only "$only")
    [ -n "$hold" ] && args+=(--hold-terminal)
    [ -n "$force" ] && args+=(--force) ;;
  open-terminal) args=(open-terminal "$target"); [ -n "$force" ] && args+=(--force) ;;
  rollback) args=(rollback "$target"); [ -n "$with_db" ] && args+=(--with-database) ;;
  *) args=("$action") ;;
esac
quoted="$(printf "'%s' " "${args[@]}")"
echo "== 在服务器上执行"
remote "$SUDO python3 '$remote_dir/server_apply.py' --config '$cfg' $quoted"
fi

[ "$action" = "apply" ] || [ "$action" = "open-terminal" ] || [ "$action" = "verify" ] || exit 0
[ "$action" = "verify" ] && action="apply"  # same checks as after a deploy

echo "== 从外部核对 $SITE_URL"
updates_path="$(basename "${UPDATES_DIR:-/var/www/queue-site/terminal-updates}")"
fetch() { curl -fsS --max-time 30 -H 'Cache-Control: no-cache' "$1?deploy=$(date +%s)"; }
problems=0
parts="${only:-server,site,terminal,mobile}"
if [ "$action" = "apply" ] && [[ "$parts" == *server* ]]; then
  if fetch "$SITE_URL/queue-api-healthz" >/dev/null; then echo "健康检查：正常"; else echo "健康检查：失败"; problems=1; fi
  body="$(fetch "$SITE_URL/api/versions" 2>/dev/null || true)"
  # Without the Nginx route a site often answers with its own page (HTML), not an error.
  running="$(printf '%s' "$body" | python3 -c 'import json,sys
try:
    d = json.load(sys.stdin)
    print(next(((c.get("current") or {}).get("version", "?") for c in d["components"] if c["key"] == "server"), "?"))
except Exception:
    print("")' 2>/dev/null)"
  if [ -n "$running" ]; then
    echo "版本信息接口：服务端 ${running}"
    [ "$running" = "$version" ] || problems=1
  else
    echo "版本信息接口：站点上访问不到 /api/versions。"
    echo "  请把发布包 nginx/server-locations.conf.example 里的 location = /api/versions 加进站点的 Nginx 配置，"
    echo "  然后 nginx -t 并重载。在此之前网页端会退回旧的版本接口，其余功能不受影响。"
    problems=1
  fi
fi
if [ "$action" = "apply" ] && [[ "$parts" == *site* ]]; then
  seen="$(fetch "$SITE_URL/queue-client-version.json" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("version"))' || echo '?')"
  echo "网页端版本文件：$seen"
  if [ "$seen" != "$site_version" ]; then
    echo "  与发布包（${site_version}）不同：站点前面若有 CDN，可能还在用缓存，几分钟后再看，或在 CDN 控制台清除缓存。"
    problems=1
  fi
fi
if { [ "$action" = "apply" ] && [[ "$parts" == *terminal* ]] && [ -z "$hold" ]; } || [ "$action" = "open-terminal" ]; then
  manifest="$(fetch "$SITE_URL/$updates_path/terminal-update.json")" || manifest=""
  read -r live_build live_tag live_asset live_sha < <(printf '%s' "$manifest" | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin); print(d["versionCode"], d["tag"], d["asset"], d["sha256"])
except Exception:
    print("? ? ? ?")')
  echo "终端更新清单：构建 $live_build"
  if [ "$action" = "apply" ] && [ "$live_build" != "$build" ]; then problems=1; fi
  if [ "$live_asset" != "?" ]; then
    curl -fsS --max-time 600 -o "$local_dir/check.apk" "$SITE_URL/$updates_path/$live_tag/$live_asset"
    if [ "$(sha256 "$local_dir/check.apk")" = "$live_sha" ]; then echo "下载终端安装包核对摘要：一致"; else echo "下载终端安装包核对摘要：不一致"; problems=1; fi
  else
    problems=1
  fi
fi
if [ "$action" = "apply" ] && [[ "$parts" == *mobile* ]] && [ "$mobile_build" != "-" ]; then
  mobile_path="$(basename "${MOBILE_UPDATES_DIR:-mobile-updates}")"
  read -r seen_build seen_tag seen_asset seen_sha < <(fetch "$SITE_URL/$mobile_path/mobile-update.json" 2>/dev/null | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin); print(d["versionCode"], d["tag"], d["asset"], d["sha256"])
except Exception:
    print("? ? ? ?")' || echo "? ? ? ?")
  echo "移动端更新清单：构建 $seen_build"
  if [ "$seen_build" = "?" ]; then
    echo "  站点上访问不到 /$mobile_path/。请把发布包 nginx/server-locations.conf.example 里的 location ^~ /mobile-updates/"
    echo "  加进站点的 Nginx 配置，然后 nginx -t 并重载。在此之前移动端不能检查更新，其余功能不受影响。"
    problems=1
  else
    [ "$seen_build" = "$mobile_build" ] || problems=1
    curl -fsS --max-time 600 -o "$local_dir/check-mobile.apk" "$SITE_URL/$mobile_path/$seen_tag/$seen_asset"
    if [ "$(sha256 "$local_dir/check-mobile.apk")" = "$seen_sha" ]; then echo "下载移动端安装包核对摘要：一致"; else echo "下载移动端安装包核对摘要：不一致"; problems=1; fi
  fi
fi
if [ "$problems" = 0 ]; then echo "外部核对全部通过。"; else echo "外部核对有未通过的项，见上。部署本身已完成；需要时按上面的退回命令退回。"; exit 3; fi
