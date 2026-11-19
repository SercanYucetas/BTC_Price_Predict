#!/usr/bin/env bash
# Idempotent: create the DB role and the main + _test databases from .env.
# Usage (as yourself, not postgres): bash scripts/setup_db.sh
# .env is read as the invoking user; only psql runs via `sudo -u postgres`.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$REPO_ROOT/.venv/bin/python"
if [[ ! -x "$PY" ]]; then
    echo "error: $PY not found; create the venv first:" >&2
    echo "  python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'" >&2
    exit 1
fi

# Parse .env with python-dotenv (same parser as the app); never execute it.
# Values are NUL-separated so any character is safe.
vars=(DB_HOST DB_PORT DB_NAME DB_USER DB_PASSWORD)
mapfile -d '' -t vals < <("$PY" -c '
import sys
from dotenv import dotenv_values
v = dotenv_values(sys.argv[1])
for k in sys.argv[2:]:
    sys.stdout.write((v.get(k) or "") + "\0")
' "$REPO_ROOT/.env" "${vars[@]}")
for i in "${!vars[@]}"; do
    printf -v "${vars[$i]}" '%s' "${vals[$i]:-}"
done

: "${DB_USER:?DB_USER missing}" "${DB_PASSWORD:?DB_PASSWORD missing}" "${DB_NAME:?DB_NAME missing}"

# SQL goes via stdin so psql variable interpolation (:'x' / :"x") applies.
pg() { sudo -u postgres psql -v ON_ERROR_STOP=1 -X -q -tA "$@"; }

exists=$(pg -v u="$DB_USER" <<<"SELECT 1 FROM pg_roles WHERE rolname = :'u'")
if [[ -z "$exists" ]]; then
    pg -v u="$DB_USER" -v pw="$DB_PASSWORD" <<<"CREATE ROLE :\"u\" LOGIN PASSWORD :'pw'"
    echo "created role $DB_USER"
else
    echo "role $DB_USER exists, skipping"
fi

for db in "$DB_NAME" "${DB_NAME}_test"; do
    exists=$(pg -v d="$db" <<<"SELECT 1 FROM pg_database WHERE datname = :'d'")
    if [[ -z "$exists" ]]; then
        pg -v d="$db" -v u="$DB_USER" <<<"CREATE DATABASE :\"d\" OWNER :\"u\""
        echo "created database $db"
    else
        echo "database $db exists, skipping"
    fi
done
