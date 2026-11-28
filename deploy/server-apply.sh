#!/bin/bash
# Installs a maimai Q release package on this server (for deployers without SSH from a computer).
# Unpack the deploy folder first, then run as root:
#
#   tar xzf maimai-q-1.0.2.tar.gz maimai-q-1.0.2/deploy
#   sudo bash maimai-q-1.0.2/deploy/server-apply.sh --config venue.env maimai-q-1.0.2.tar.gz
#
# Other uses (same options as deploy.sh): --only server,site,terminal  --hold-terminal  --force
#   --open-terminal 1.0.2   --rollback <backup name> [--with-database]   --list-backups   --status
# See docs/deploy.md.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
config=""
args=()
action="apply"
target=""
while [ $# -gt 0 ]; do
  case "$1" in
    --config) config="$2"; shift 2 ;;
    --open-terminal) action="open-terminal"; target="$2"; shift 2 ;;
    --rollback) action="rollback"; target="$2"; shift 2 ;;
    --list-backups) action="list-backups"; shift ;;
    --status) action="status"; shift ;;
    --only) args+=(--only "$2"); shift 2 ;;
    --hold-terminal|--force|--with-database) args+=("$1"); shift ;;
    -*) echo "不认识的选项：$1" >&2; exit 2 ;;
    *) target="$1"; shift ;;
  esac
done
[ -n "$config" ] || { echo "需要 --config <机厅配置>" >&2; exit 2; }
command -v python3 >/dev/null || { echo "服务器上需要 python3（3.8 或更新）。" >&2; exit 1; }
case "$action" in
  apply|open-terminal|rollback) [ -n "$target" ] || { echo "缺少发布包、版本或备份名。" >&2; exit 2; } ;;
esac
if [ -n "$target" ]; then
  exec python3 "$here/server_apply.py" --config "$config" "$action" "$target" ${args[@]+"${args[@]}"}
else
  exec python3 "$here/server_apply.py" --config "$config" "$action" ${args[@]+"${args[@]}"}
fi
