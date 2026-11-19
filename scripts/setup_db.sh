#!/usr/bin/env bash
# Idempotent: create the DB role and the main + _test databases from .env.
# Usage: sudo -u postgres bash scripts/setup_db.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
set -a
# shellcheck disable=SC1091
source "$REPO_ROOT/.env"
set +a

: "${DB_USER:?DB_USER missing}" "${DB_PASSWORD:?DB_PASSWORD missing}" "${DB_NAME:?DB_NAME missing}"

PSQL=(psql -v ON_ERROR_STOP=1 -X -q -tA)

if [[ -z "$("${PSQL[@]}" -c "SELECT 1 FROM pg_roles WHERE rolname = '$DB_USER'")" ]]; then
    "${PSQL[@]}" -v pw="$DB_PASSWORD" <<SQL
CREATE ROLE "$DB_USER" LOGIN PASSWORD :'pw';
SQL
    echo "created role $DB_USER"
else
    echo "role $DB_USER exists"
fi

for db in "$DB_NAME" "${DB_NAME}_test"; do
    if [[ -z "$("${PSQL[@]}" -c "SELECT 1 FROM pg_database WHERE datname = '$db'")" ]]; then
        "${PSQL[@]}" -c "CREATE DATABASE \"$db\" OWNER \"$DB_USER\""
        echo "created database $db"
    else
        echo "database $db exists"
    fi
done
