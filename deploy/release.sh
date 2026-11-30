#!/bin/bash
# Makes a maimai Q release on the maintainer's computer (the only place with the signing key).
# See docs/deploy.md.
#
#   bash deploy/release.sh bump 1.0.2      Set every version to 1.0.2 and raise the build numbers.
#   bash deploy/release.sh build 1.0.2 --keystore <path> [--alias <alias>]
#                          [--previous-manifest <url>] [--skip-tests]
#        Checks, tests, builds, signs (apksigner asks for the keystore password once per APK;
#        nothing is read or stored by this script), and writes output/release-1.0.2/.
#   bash deploy/release.sh publish 1.0.2   Tag, push and create the GitHub Release (asks first).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
tool="python3 $root/deploy/release_tool.py"
EXPECTED_CERTIFICATE="${MAIMAI_Q_CERTIFICATE_SHA256:-daa2e919d2f8d956c0a93417aae601e6ec658edc5ae7c9673830c53f649ec925}"

command="${1:-}"; version="${2:-}"
[ -n "$command" ] && [ -n "$version" ] || { sed -n '2,13p' "$0"; exit 2; }
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "版本号要写成 X.Y.Z。" >&2; exit 2; }
shift 2
out="$root/output/release-$version"

require_clean() {
  if [ -n "$(git status --porcelain)" ]; then
    echo "停止：工作区有未提交的改动。发布只用已提交的代码，这样发布包能对应到一个提交。" >&2
    git status --short | head -20 >&2
    exit 1
  fi
}

case "$command" in
bump)
  $tool bump "$version"
  ;;

build)
  keystore="" alias="" previous="" skip_tests=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --keystore) keystore="$2"; shift 2 ;;
      --alias) alias="$2"; shift 2 ;;
      --previous-manifest) previous="$2"; shift 2 ;;
      --skip-tests) skip_tests=1; shift ;;
      *) echo "不认识的选项：$1" >&2; exit 2 ;;
    esac
  done
  [ -n "$keystore" ] && [ -f "$keystore" ] || { echo "需要 --keystore <密钥库文件>。" >&2; exit 2; }
  export ANDROID_HOME="${ANDROID_HOME:-/opt/homebrew/share/android-commandlinetools}"
  if [ -z "${JAVA_HOME:-}" ] && [ -d /opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home ]; then
    export JAVA_HOME=/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home
  fi
  bt="$(ls -d "$ANDROID_HOME"/build-tools/* 2>/dev/null | sort -V | tail -1)"
  [ -x "$bt/apksigner" ] || { echo "找不到 Android build-tools（ANDROID_HOME=${ANDROID_HOME}）。" >&2; exit 1; }
  unset TZ  # some tests use the system time zone

  echo "== 1/6 检查"
  require_clean
  if [ -e "$out/maimai-q-$version.tar.gz" ]; then
    echo "停止：$out 里已经有 $version 的发布包。要重做请先把这个目录移走。" >&2; exit 1
  fi
  if [ -n "$previous" ]; then $tool check "$version" --previous-manifest "$previous"; else $tool check "$version"; fi
  read -r build_local build_terminal build_management build_player < <($tool builds)
  commit="$(git rev-parse HEAD)"
  gradle_flags=(-q -PENABLE_TERMINAL_BUILD=true -PEMBED_TERMINAL_SYNC_CONFIG=false
    -PQUEUE_SYNC_URL= -PQUEUE_SYNC_TOKEN= -PQUEUE_MANAGEMENT_URL= -PQUEUE_MANAGEMENT_TOKEN=
    -Pkotlin.daemon.jvmargs=-Xmx4g -Dorg.gradle.jvmargs=-Xmx3g)

  echo "== 2/6 测试"
  if [ -z "$skip_tests" ]; then
    (cd android && sh ./gradlew "${gradle_flags[@]}" :queue-core:test :ui-common:testDebugUnitTest \
      :app:testLocalDebugUnitTest :app:testTerminalDebugUnitTest :app:testManagementDebugUnitTest \
      :player-client:test :player-app:testDebugUnitTest)
    server_python="python3"; [ -x cloud-server/.venv/bin/python ] && server_python="$root/cloud-server/.venv/bin/python"
    (cd cloud-server && "$server_python" -m unittest -q 2>&1 | tail -3)
    echo "测试通过。"
  else
    echo "（按要求跳过测试）"
  fi

  echo "== 3/6 构建"
  mkdir -p "$out/unsigned"
  for flavor in local terminal management; do
    task="assemble$(tr '[:lower:]' '[:upper:]' <<< "${flavor:0:1}")${flavor:1}Release"
    (cd android && sh ./gradlew "${gradle_flags[@]}" ":app:$task")   # one variant per run: all at once runs out of memory
    build_var="build_$flavor"
    cp "android/app/build/outputs/apk/$flavor/release/app-$flavor-release-unsigned.apk" \
      "$out/unsigned/maimai-Q-$version-${!build_var}-$flavor-unsigned.apk"
  done
  (cd android && sh ./gradlew "${gradle_flags[@]}" :player-app:assembleRelease)
  cp android/player-app/build/outputs/apk/release/player-app-release-unsigned.apk \
    "$out/unsigned/maimai-Q-$version-$build_player-player-unsigned.apk"
  for flavor in local terminal management player; do
    build_var="build_$flavor"
    $tool check-apk "$out/unsigned/maimai-Q-$version-${!build_var}-$flavor-unsigned.apk" "$flavor" "$version" "${!build_var}" --aapt "$bt/aapt2"
  done
  if ! (cd public-site && pnpm build > "$out/site-build.log" 2>&1); then
    tail -20 "$out/site-build.log" >&2; echo "停止：网页端构建失败。" >&2; exit 1
  fi
  rm -f "$out/site-build.log"
  echo "网页端已构建。"

  echo "== 4/6 签名（每个安装包输入一次密钥库密码）"
  for flavor in local terminal management player; do
    build_var="build_$flavor"
    base="maimai-Q-$version-${!build_var}-$flavor"
    echo "-- ${flavor}（构建 ${!build_var}）"
    "$bt/zipalign" -P 16 -f 4 "$out/unsigned/$base-unsigned.apk" "$out/$base-aligned.apk"
    if [ -n "$alias" ]; then
      "$bt/apksigner" sign --ks "$keystore" --ks-key-alias "$alias" --out "$out/$base.apk" "$out/$base-aligned.apk"
    else
      "$bt/apksigner" sign --ks "$keystore" --out "$out/$base.apk" "$out/$base-aligned.apk"
    fi
    rm -f "$out/$base-aligned.apk" "$out/$base.apk.idsig"
    "$bt/zipalign" -c -P 16 4 "$out/$base.apk"
    digest="$("$bt/apksigner" verify --print-certs "$out/$base.apk" | awk '/Signer #1 certificate SHA-256 digest/ {print $NF}')"
    if [ "$digest" != "$EXPECTED_CERTIFICATE" ]; then
      rm -f "$out/$base.apk"
      echo "停止：证书指纹 $digest 不是长期发布证书。" >&2; exit 1
    fi
  done
  echo "签名、对齐和证书指纹都已核对。"

  echo "== 5/6 更新清单和发布包"
  python3 deploy/terminal_update_manifest.py "$out/maimai-Q-$version-$build_terminal-terminal.apk" "v$version" \
    --aapt "$bt/aapt" --apksigner "$bt/apksigner" --certificate "$EXPECTED_CERTIFICATE" > "$out/terminal-update.json"
  python3 deploy/terminal_update_manifest.py "$out/maimai-Q-$version-$build_player-player.apk" "v$version" \
    --package com.abcccc.maimaiqueue.player \
    --aapt "$bt/aapt" --apksigner "$bt/apksigner" --certificate "$EXPECTED_CERTIFICATE" > "$out/mobile-update.json"
  $tool package "$version" --out "$out" --commit "$commit" --certificate "$EXPECTED_CERTIFICATE"
  rm -rf "$out/unsigned"

  echo "== 6/6 完成"
  echo "目录：$out"
  ls -1 "$out"
  echo
  echo "部署到机厅：bash deploy/deploy.sh --config <机厅配置> $out/maimai-q-$version.tar.gz"
  echo "发布到 GitHub：bash deploy/release.sh publish $version"
  ;;

publish)
  [ -f "$out/release.json" ] || { echo "停止：$out 里没有发布结果，请先运行 build。" >&2; exit 1; }
  require_clean
  commit="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["commit"])' "$out/release.json")"
  [ "$(git rev-parse HEAD)" = "$commit" ] || { echo "停止：当前提交不是发布包对应的 ${commit}。" >&2; exit 1; }
  if git rev-parse -q --verify "refs/tags/v$version" >/dev/null; then
    echo "停止：标签 v$version 已存在。" >&2; exit 1
  fi
  command -v gh >/dev/null || { echo "需要 GitHub CLI（gh）并已登录。" >&2; exit 1; }
  branch="$(git rev-parse --abbrev-ref HEAD)"
  notes="$(mktemp)"; trap 'rm -f "$notes"' EXIT
  $tool notes "$version" > "$notes"
  assets=("$out"/maimai-Q-"$version"-*.apk "$out/release.json" "$out/maimai-q-$version.tar.gz" "$out/SHA256SUMS-$version.txt")
  echo "将要做的（对外公开，做了之后别人就能看到和下载）："
  echo "  1. 在提交 ${commit:0:12} 上打标签 v$version"
  echo "  2. 推送分支 $branch 和标签 v$version 到 origin"
  echo "  3. 创建 GitHub Release “maimai Q ${version}”，附件："
  for asset in "${assets[@]}"; do echo "       $(basename "$asset")"; done
  echo "     说明取自 docs/update.md 的 $version 一节。"
  read -r -p "确认请输入 yes：" answer
  [ "$answer" = "yes" ] || { echo "未发布。"; exit 1; }
  git tag -a "v$version" -m "maimai Q $version"
  git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push origin "$branch" "v$version"
  gh release create "v$version" "${assets[@]}" --title "maimai Q $version" --notes-file "$notes" --verify-tag
  echo "已发布。各机厅的服务端会在下一次查询（默认 6 小时内）看到这个版本。"
  ;;

*)
  sed -n '2,13p' "$0"; exit 2 ;;
esac
