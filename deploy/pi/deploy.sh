#!/usr/bin/env bash
# Tự động deploy commit mới của nhánh vn-market trên Raspberry Pi (chạy bởi systemd timer).
set -euo pipefail

TA_DIR="${TA_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
TA_STATE_DIR="${TA_STATE_DIR:-$HOME/.tradingagents/run}"
TA_REMOTE="${TA_REMOTE:-origin}"
TA_BRANCH="${TA_BRANCH:-vn-market}"
TA_SETTLE_SECONDS="${TA_SETTLE_SECONDS:-10}"

mkdir -p "$TA_STATE_DIR"
LOG="$TA_STATE_DIR/deploy.log"
BAD="$TA_STATE_DIR/deploy.bad"
UNITS=(tradingagents-telegram.service tradingagents-ui.service)
ROUTINES=(tradingagents-morning.service tradingagents-evening.service tradingagents-rank-watch.service)

logpipe() { local l; while IFS= read -r l || [ -n "$l" ]; do log "  $l"; done; }
log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }

# Khóa: tiến trình khác đang deploy thì thoát ngay.
exec 9> "$TA_STATE_DIR/deploy.lock"
if ! flock -n 9; then
  exit 0
fi

cd "$TA_DIR"

# Đọc một biến từ môi trường, nếu không có thì từ $TA_DIR/.env (không source cả file).
env_value() {
  local name="$1" val="${!1:-}" line
  if [ -z "$val" ] && [ -f "$TA_DIR/.env" ]; then
    line="$(grep -E "^[[:space:]]*(export[[:space:]]+)?${name}=" "$TA_DIR/.env" | tail -n 1 || true)"
    val="${line#*=}"
    val="${val%$'\r'}"
    if [[ "$val" =~ ^\"(.*)\"$ ]] || [[ "$val" =~ ^\'(.*)\'$ ]]; then
      val="${BASH_REMATCH[1]}"
    fi
  fi
  printf '%s' "$val"
}

# Gửi tin Telegram cho từng người dùng; lỗi curl không bao giờ làm hỏng deploy.
notify() {
  local text="$1" token users id
  token="$(env_value TELEGRAM_BOT_TOKEN)"
  users="$(env_value TELEGRAM_ALLOWED_USERS)"
  if [ -z "$token" ] || [ -z "$users" ]; then
    log "Không gửi được tin Telegram: thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_ALLOWED_USERS"
    return 0
  fi
  local ids
  IFS=',' read -r -a ids <<< "$users"
  for id in "${ids[@]}"; do
    id="${id//[[:space:]]/}"
    [ -n "$id" ] || continue
    if ! curl -sS --max-time 20 -X POST "https://api.telegram.org/bot${token}/sendMessage" \
        --data-urlencode "chat_id=${id}" --data-urlencode "text=${text}" >/dev/null 2>&1; then
      log "Gửi tin Telegram tới ${id} thất bại"
    fi
  done
  return 0
}

# Routine đang chạy thì để lượt sau.
for unit in "${ROUTINES[@]}"; do
  if [ "$(systemctl --user is-active "$unit" 2>/dev/null || true)" = "active" ]; then
    log "Routine $unit đang chạy, bỏ qua lượt deploy này"
    exit 0
  fi
done

git fetch "$TA_REMOTE" "$TA_BRANCH" >/dev/null 2>&1 || { log "git fetch thất bại"; exit 0; }
TARGET="$(git rev-parse "$TA_REMOTE/$TA_BRANCH")"
OLD="$(git rev-parse HEAD)"

[ "$TARGET" != "$OLD" ] || exit 0
if [ -f "$BAD" ] && grep -qxF "$TARGET" "$BAD"; then
  exit 0
fi

build_ui() { (cd ui && npm ci && npm run build); }

STEP=""
step() { STEP="$1"; log "Bước: $1"; }

rollback() {
  local failed="$1" rc=0
  log "Bước '$failed' hỏng với commit $TARGET, quay về $OLD"
  echo "$TARGET" >> "$BAD"
  {
    git checkout --detach "$OLD" \
      && .venv/bin/pip install -e . \
      && { [ -z "$(git diff --name-only "$TARGET" "$OLD" -- ui/)" ] || build_ui; } \
      && systemctl --user restart "${UNITS[@]}"
  } 2>&1 | logpipe || rc=1
  notify "⚠️ Deploy commit ${TARGET:0:7} thất bại ở bước: ${failed}. Đã quay về ${OLD:0:7}."
  if [ "$rc" -ne 0 ]; then
    log "Quay về cũng thất bại"
    exit 1
  fi
  exit 0
}

# Chạy một bước; lỗi thì rollback.
run_step() {
  local name="$1"
  shift
  step "$name"
  if ! "$@" 2>&1 | logpipe; then
    rollback "$name"
  fi
}

check_units() {
  local u
  for u in "${UNITS[@]}"; do
    [ "$(systemctl --user is-active "$u")" = "active" ] || { echo "$u không active"; return 1; }
  done
}

log "Deploy ${OLD:0:7} -> ${TARGET:0:7}"
run_step "git checkout" git checkout --detach "$TARGET"
run_step "pip install" .venv/bin/pip install -e .
if [ -n "$(git diff --name-only "$OLD" "$TARGET" -- ui/)" ]; then
  run_step "npm build" build_ui
fi
run_step "kiểm import" .venv/bin/python -c "import tradingagents, cli.main"
run_step "tradingagents --help" .venv/bin/tradingagents --help
run_step "restart" systemctl --user restart "${UNITS[@]}"
step "chờ ổn định"
sleep "$TA_SETTLE_SECONDS"
run_step "kiểm is-active" check_units

log "Deploy thành công: ${TARGET:0:7}"
notify "✅ Đã deploy commit ${TARGET:0:7} (${TA_BRANCH}) lên Raspberry Pi."
exit 0
