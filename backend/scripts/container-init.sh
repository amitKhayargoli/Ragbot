#!/bin/sh
set -eu
cd /app/backend
alembic upgrade head
if [ -n "${POSTGRES_URL:-}" ]; then
  python scripts/migrate_postgres_to_mysql.py --source "$POSTGRES_URL" --target "$DATABASE_URL" --skip-existing
fi
python scripts/container_bootstrap.py
echo "Ragbot MySQL database: ragbot"
echo "Ragbot MySQL user: ${RAGBOT_MYSQL_USER:-ragbot_app}"
echo "Ragbot MySQL password: ${RAGBOT_MYSQL_PASSWORD:-set-in-env}"
