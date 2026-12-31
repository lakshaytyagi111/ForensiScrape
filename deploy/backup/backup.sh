#!/bin/bash
# Saves the database and the keys while the app keeps running:  docker compose run --rm backup
# The result is a folder in backups/. It appears only when it is complete.
set -euo pipefail
umask 077
BACKUPS=${BACKUPS:-/backups}
SECRETS=${SECRETS:-/secrets}

login=$(mktemp)
work=$(mktemp -d "$BACKUPS/.unfinished-XXXXXX")
trap 'rm -rf "$work" "$login"' EXIT
# In a file: other programs could read a password on the command line
printf '[client]\nhost="%s"\nport="%s"\nuser="%s"\npassword="%s"\n' \
    "$DB_HOST" "${DB_PORT:-3306}" "$DB_USER" "$(cat "$SECRETS/app/db_password")" > "$login"

# One consistent state, without stopping anybody. Fails if the tables are changed by an update meanwhile
mariadb-dump --defaults-extra-file="$login" --single-transaction --quick --routines --triggers --hex-blob \
    --default-character-set=utf8mb4 --max-allowed-packet=64M --databases "$DB_NAME" | gzip > "$work/database.sql.gz"
if ! gzip -dc "$work/database.sql.gz" | tail -n 1 | grep '^-- Dump completed' > /dev/null; then
    echo 'The backup is not complete' >&2
    exit 1
fi
tar -C "$SECRETS" --numeric-owner -cf "$work/secrets.tar" app db
(cd "$work" && sha256sum database.sql.gz secrets.tar > SHA256SUMS)

name=$(date -u +%Y-%m-%dT%H%M%SZ)
if [ -e "$BACKUPS/$name" ]; then
    echo "$name exists already" >&2
    exit 1
fi
# To whoever owns the folder, else only root could copy it away
chown -R --reference="$BACKUPS" "$work" || echo 'The files belong to root' >&2
mv "$work" "$BACKUPS/$name"
echo "Saved as $name. It holds all data and passwords: keep a copy on another computer, encrypted"
