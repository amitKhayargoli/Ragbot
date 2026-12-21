#!/usr/bin/env bash
# Production launcher for Ragbot.
# Usage: ./scripts/ragbot.sh {build|migrate|start [--build]|stop|restart [--build]|status|logs [service]}
#
# Existing environment variables override the root .env file. The production
# web server proxies /api/* and serves the dashboard at / and widget at /widget/.
# Put a TLS reverse proxy in front of WEB_PORT for public HTTPS.

set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_DIR="${RAGBOT_RUN_DIR:-$ROOT/.run}"
LOG_DIR="${RAGBOT_LOG_DIR:-$ROOT/.logs}"
mkdir -p "$RUN_DIR" "$LOG_DIR"

if [[ -f "$ROOT/.env" ]]; then
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    line="${line#export }"
    [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    key="${BASH_REMATCH[1]}"
    value="${BASH_REMATCH[2]}"
    value="${value#\"}"
    value="${value%\"}"
    value="${value#\'}"
    value="${value%\'}"
    [[ -n "${!key+x}" ]] || export "$key=$value"
  done < "$ROOT/.env"
fi

API_HOST="${API_HOST:-0.0.0.0}"
API_PORT="${API_PORT:-8000}"
WEB_HOST="${WEB_HOST:-0.0.0.0}"
WEB_PORT="${WEB_PORT:-8080}"
OLLAMA_BASE_URL="${OLLAMA_BASE_URL:-http://127.0.0.1:11434}"
LLM_MODEL="${LLM_MODEL:-qwen3.5:4b-q4_K_M}"
OLLAMA_EMBEDDING_MODEL="${OLLAMA_EMBEDDING_MODEL:-qwen3-embedding:4b}"
DATABASE_URL="${DATABASE_URL:-mysql+asyncmy://ragbot_app:ragbot_app@127.0.0.1:13306/ragbot}"
TLS_DOMAIN="${TLS_DOMAIN:-}"
TLS_EMAIL="${TLS_EMAIL:-}"
TLS_MODE="${TLS_MODE:-acme}"
TLS_HTTP_PORT="${TLS_HTTP_PORT:-80}"
TLS_HTTPS_PORT="${TLS_HTTPS_PORT:-443}"

LOCAL_HOST="$API_HOST"
[[ "$LOCAL_HOST" == "0.0.0.0" || "$LOCAL_HOST" == "::" ]] && LOCAL_HOST="127.0.0.1"
API_URL="http://${LOCAL_HOST}:${API_PORT}"
WEB_URL="http://127.0.0.1:${WEB_PORT}"
export API_UPSTREAM="$API_URL"

need() {
  command -v "$1" >/dev/null 2>&1 || { echo "Missing required command: $1" >&2; exit 1; }
}
pid_file() { echo "$RUN_DIR/$1.pid"; }
log_file() { echo "$LOG_DIR/$1.log"; }
running() {
  [[ -f "$(pid_file "$1")" ]] && kill -0 "$(cat "$(pid_file "$1")")" 2>/dev/null
}

start_one() {
  local name="$1"
  shift
  if running "$name"; then
    echo "$name is already running"
    return
  fi
  rm -f "$(pid_file "$name")"
  echo "Starting $name..."
  nohup "$@" >>"$(log_file "$name")" 2>&1 &
  echo "$!" >"$(pid_file "$name")"
}

stop_one() {
  local name="$1" file pid
  file="$(pid_file "$name")"
  [[ -f "$file" ]] || return 0
  pid="$(cat "$file")"
  if kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    for _ in {1..20}; do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
    if kill -0 "$pid" 2>/dev/null; then kill -9 "$pid" 2>/dev/null || true; fi
  fi
  rm -f "$file"
  echo "Stopped $name"
}

stop_caddy() {
  local file="$RUN_DIR/caddy.container" name
  [[ -f "$file" ]] || return 0
  name="$(cat "$file")"
  docker stop "$name" >/dev/null 2>&1 || true
  docker rm "$name" >/dev/null 2>&1 || true
  rm -f "$file"
  echo "Stopped caddy"
}

stop_all() {
  stop_caddy
  stop_one web
  stop_one worker
  stop_one api
  stop_one ollama
}

build_all() {
  need npm
  need node
  need uv
  cd "$ROOT"
  echo "Installing frontend dependencies..."
  if [[ -f package-lock.json ]]; then
    npm ci --no-audit --no-fund
  else
    npm install --no-audit --no-fund
  fi
  echo "Building frontend..."
  npm run build
  if [[ ! -f apps/dashboard/dist/index.html || ! -f apps/chat-widget/dist/embed.js ]]; then
    echo "Frontend build output is missing." >&2
    exit 1
  fi
  echo "Syncing backend dependencies..."
  (cd backend && uv sync --frozen)
  echo "Build complete."
}

migrate_db() {
  need uv
  echo "Applying database migrations..."
  (cd "$ROOT/backend" && uv run alembic upgrade head)
}

ollama_up() {
  curl -fsS --max-time 2 "${OLLAMA_BASE_URL}/api/tags" >/dev/null 2>&1
}

ensure_ollama() {
  if ! command -v ollama >/dev/null 2>&1; then
    echo "Installing Ollama..."
    need curl
    local installer
    installer="$(mktemp)"
    if ! curl -fsSL https://ollama.com/install.sh -o "$installer"; then
      rm -f "$installer"
      echo "Failed to download the Ollama installer." >&2
      exit 1
    fi
    if [[ "$(id -u)" -eq 0 ]]; then
      sh "$installer"
    elif command -v sudo >/dev/null 2>&1; then
      sudo sh "$installer"
    else
      rm -f "$installer"
      echo "Ollama is not installed and sudo is unavailable." >&2
      exit 1
    fi
    rm -f "$installer"
    hash -r
  fi
  if ! ollama_up; then
    echo "Starting Ollama..."
    systemctl start ollama >/dev/null 2>&1 || true
    if ! ollama_up; then
      nohup ollama serve >>"$(log_file ollama)" 2>&1 &
      echo "$!" >"$(pid_file ollama)"
    fi
    for _ in {1..60}; do ollama_up && break; sleep 1; done
  fi
  if ! ollama_up; then
    echo "Ollama did not become ready at ${OLLAMA_BASE_URL}." >&2
    exit 1
  fi
  echo "Ollama ready at ${OLLAMA_BASE_URL}"
  local tags model
  tags="$(curl -fsS --max-time 5 "${OLLAMA_BASE_URL}/api/tags" || true)"
  for model in "$OLLAMA_EMBEDDING_MODEL" "$LLM_MODEL"; do
    printf '%s' "$tags" | grep -Fq "\"name\":\"$model\"" && continue
    echo "Pulling model $model..."
    OLLAMA_HOST="$OLLAMA_BASE_URL" ollama pull "$model"
  done
}

db_ready() {
  (cd "$ROOT/backend" && uv run python - <<'PY'
import asyncio
from sqlalchemy import text
from ragbot.database import create_engine
from ragbot.settings import get_settings

async def main() -> None:
    engine = create_engine(get_settings())
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    finally:
        await engine.dispose()

asyncio.run(main())
PY
  ) >/dev/null 2>&1
}

parse_database_url() {
  local parsed
  parsed="$(python3 - "$DATABASE_URL" <<'PY'
import sys, urllib.parse as u
p = u.urlparse(sys.argv[1].replace("mysql+asyncmy://", "mysql://", 1))
print("\t".join([
    p.hostname or "",
    str(p.port or 3306),
    u.unquote(p.username or ""),
    u.unquote(p.password or ""),
    p.path.lstrip("/"),
]))
PY
)"
  IFS=$'\t' read -r DB_HOST DB_PORT DB_USER DB_PASSWORD DB_NAME <<< "$parsed"
}

provision_mysql() {
  if ! command -v python3 >/dev/null 2>&1; then
    echo "MySQL is unreachable and python3 is needed to parse DATABASE_URL." >&2
    exit 1
  fi
  parse_database_url
  if [[ "$DB_HOST" != "127.0.0.1" && "$DB_HOST" != "localhost" && "$DB_HOST" != "::1" ]]; then
    echo "MySQL at ${DB_HOST}:${DB_PORT} is unreachable. Check DATABASE_URL." >&2
    exit 1
  fi
  if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
    echo "MySQL is unreachable and Docker is unavailable." >&2
    echo "Install/start Docker, or provide a reachable MySQL 9 DATABASE_URL." >&2
    exit 1
  fi
  local container="${RAGBOT_MYSQL_CONTAINER:-ragbot-mysql9}" root_pw="${RAGBOT_MYSQL_ROOT_PASSWORD:-ragbot_root}"
  if docker ps -a --format '{{.Names}}' | grep -qx "$container"; then
    echo "Starting MySQL container $container..."
    docker start "$container" >/dev/null
    return
  fi
  echo "Creating MySQL 9 container $container on port ${DB_PORT}..."
  docker run -d --name "$container" --restart unless-stopped \
    -p "127.0.0.1:${DB_PORT}:3306" \
    -e MYSQL_ROOT_PASSWORD="$root_pw" \
    -e MYSQL_DATABASE="$DB_NAME" \
    -e MYSQL_USER="$DB_USER" \
    -e MYSQL_PASSWORD="$DB_PASSWORD" \
    -v "${container}-data:/var/lib/mysql" \
    mysql:9 >/dev/null
  for _ in {1..120}; do
    if docker exec "$container" mysqladmin ping -h 127.0.0.1 -uroot -p"$root_pw" --silent >/dev/null 2>&1; then
      docker exec "$container" mysql -uroot -p"$root_pw" -e \
        "ALTER DATABASE \`$DB_NAME\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci; GRANT ALL PRIVILEGES ON \`$DB_NAME\`.* TO '$DB_USER'@'%'; FLUSH PRIVILEGES;" >/dev/null
      return
    fi
    sleep 1
  done
  echo "MySQL container $container did not initialize." >&2
  exit 1
}

wait_db() {
  if ! db_ready; then provision_mysql; fi
  echo "Waiting for MySQL..."
  for _ in {1..120}; do
    if db_ready; then
      echo "MySQL ready."
      return
    fi
    sleep 1
  done
  echo "MySQL is unreachable. Check DATABASE_URL in .env." >&2
  exit 1
}

start_caddy() {
  [[ -n "$TLS_DOMAIN" ]] || return 0
  need docker
  local container="${RAGBOT_CADDY_CONTAINER:-ragbot-caddy}" caddyfile="$RUN_DIR/Caddyfile"
  {
    if [[ -n "$TLS_EMAIL" ]]; then
      echo "{"
      echo "    email $TLS_EMAIL"
      echo "}"
    fi
    echo "https://${TLS_DOMAIN}:${TLS_HTTPS_PORT} {"
    [[ "$TLS_MODE" == "internal" ]] && echo "    tls internal"
    echo "    reverse_proxy 127.0.0.1:${WEB_PORT}"
    echo "}"
    echo "http://${TLS_DOMAIN}:${TLS_HTTP_PORT} {"
    echo "    redir https://${TLS_DOMAIN}:${TLS_HTTPS_PORT}{uri}"
    echo "}"
  } > "$caddyfile"
  docker rm -f "$container" >/dev/null 2>&1 || true
  echo "Starting Caddy TLS proxy for ${TLS_DOMAIN}..."
  docker run -d --name "$container" --restart unless-stopped --network host \
    -v "$caddyfile:/etc/caddy/Caddyfile:ro" \
    -v "${container}-data:/data" -v "${container}-config:/config" \
    caddy:2 >/dev/null
  echo "$container" >"$RUN_DIR/caddy.container"
  sleep 2
  if [[ "$(docker inspect -f '{{.State.Running}}' "$container" 2>/dev/null || true)" != "true" ]]; then
    docker logs "$container" >&2 2>&1 || true
    echo "Caddy failed to start." >&2
    exit 1
  fi
}

wait_http() {
  local name="$1" url="$2"
  for _ in {1..120}; do
    curl -fsS --max-time 2 "$url" >/dev/null 2>&1 && return
    if ! running "$name"; then
      echo "$name exited before becoming ready. Last log lines:" >&2
      tail -n 25 "$(log_file "$name")" >&2 || true
      exit 1
    fi
    sleep 0.5
  done
  echo "$name did not become ready at $url. Last log lines:" >&2
  tail -n 25 "$(log_file "$name")" >&2 || true
  exit 1
}

start_all() {
  local rebuild="$1"
  need node
  need uv
  need curl
  if [[ "$rebuild" == "1" || ! -f "$ROOT/apps/dashboard/dist/index.html" \
    || ! -f "$ROOT/apps/chat-widget/dist/embed.js" ]]; then
    build_all
  fi
  ensure_ollama
  wait_db
  if [[ "${RAGBOT_SKIP_MIGRATIONS:-0}" != "1" ]]; then migrate_db; fi

  start_one api env APP_ENV="${APP_ENV:-production}" \
    bash -c 'cd "$1/backend" && exec uv run uvicorn ragbot.main:app --host "$2" --port "$3"' \
    _ "$ROOT" "$API_HOST" "$API_PORT"
  start_one worker env APP_ENV="${APP_ENV:-production}" \
    bash -c 'cd "$1/backend" && exec uv run python -m ragbot.worker' _ "$ROOT"
  start_one web env WEB_HOST="$WEB_HOST" WEB_PORT="$WEB_PORT" API_UPSTREAM="$API_UPSTREAM" \
    node "$ROOT/scripts/ragbot-web-server.mjs"

  wait_http api "${API_URL}/api/v1/health/live"
  wait_http web "${WEB_URL}/api/v1/health/live"
  start_caddy
  sleep 2
  if ! running worker; then
    echo "Worker exited during startup. Last log lines:" >&2
    tail -n 25 "$(log_file worker)" >&2 || true
    stop_all
    exit 1
  fi
  echo
  echo "Ragbot is running:"
  if [[ -n "$TLS_DOMAIN" ]]; then
    echo "  Public URL:    https://${TLS_DOMAIN}/"
    echo "  Widget:        https://${TLS_DOMAIN}/widget/"
  else
    echo "  Web/dashboard: ${WEB_URL}/"
    echo "  Widget:        ${WEB_URL}/widget/"
    echo "  API:           ${API_URL}/api/v1/health/live"
  fi
  echo "  Logs:          ${LOG_DIR}"
}

show_status() {
  local name
  for name in ollama api worker web; do
    if running "$name"; then
      echo "$name: running (pid $(cat "$(pid_file "$name")"))"
    elif [[ "$name" == "ollama" ]] && ollama_up; then
      echo "ollama: running externally (${OLLAMA_BASE_URL})"
    else
      echo "$name: stopped"
    fi
  done
  if [[ -n "$TLS_DOMAIN" ]]; then
    if [[ -f "$RUN_DIR/caddy.container" ]] && [[ "$(docker inspect -f '{{.State.Running}}' "$(cat "$RUN_DIR/caddy.container")" 2>/dev/null || true)" == "true" ]]; then
      echo "caddy: running for https://${TLS_DOMAIN}/"
    else
      echo "caddy: stopped"
    fi
  fi
  echo "web: ${WEB_URL}/"
  echo "api: ${API_URL}/api/v1/health/live"
}

show_logs() {
  if [[ -n "${1:-}" ]]; then
    tail -n 80 -f "$(log_file "$1")"
    return
  fi
  local files=("$LOG_DIR"/*.log)
  if [[ ! -e "${files[0]}" ]]; then
    echo "No logs yet."
    return
  fi
  tail -n 40 "${files[@]}"
}

command="${1:-start}"
shift || true
case "$command" in
  build) build_all ;;
  migrate) migrate_db ;;
  start|up)
    rebuild=0
    [[ "${1:-}" == "--build" ]] && rebuild=1
    start_all "$rebuild"
    ;;
  stop|down) stop_all ;;
  restart)
    stop_all
    rebuild=0
    [[ "${1:-}" == "--build" ]] && rebuild=1
    start_all "$rebuild"
    ;;
  status) show_status ;;
  logs) show_logs "${1:-}" ;;
  *) echo "Usage: $0 {build|migrate|start|stop|restart|status|logs [service]}" >&2; exit 1 ;;
esac
