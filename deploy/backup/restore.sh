#!/bin/bash
# Puts a backup back. See frontend/docs/getting-started/install-docker.md
#
#   docker compose stop frontend backend
#   docker compose run --rm restore NAME        the database, and the keys that belong to it
#   docker compose up -d
#
#   docker compose run --rm --no-deps restore --secrets NAME
#                                               only passwords and keys that are missing, for a database that still exists
set -euo pipefail
umask 077
BACKUPS=${BACKUPS:-/backups}
SECRETS=${SECRETS:-/secrets}

fail() {
    echo "$*" >&2
    exit 1
}

only_secrets=
if [ "${1:-}" = --secrets ]; then
    only_secrets=1
    shift
fi
name=${1:-}
if [ $# -ne 1 ] || ! [[ $name =~ ^[0-9A-Za-z][0-9A-Za-z_-]*$ ]] || [ ! -d "$BACKUPS/$name" ]; then
    echo 'Give the name of a backup:' >&2
    ls "$BACKUPS" >&2
    exit 1
fi
from=$BACKUPS/$name
(cd "$from" && sha256sum --quiet -c SHA256SUMS) || fail "The files of $name are damaged. Nothing was changed"

work=$(mktemp -d)
login=$work/login
trap 'rm -rf "$work"' EXIT
tar -C "$work" --numeric-owner -xpf "$from/secrets.tar"

put() {  # copy a key into its volume: complete or not at all
    cp -p "$work/$1" "$SECRETS/$1.new"
    mv -f "$SECRETS/$1.new" "$SECRETS/$1"
}

if [ -n "$only_secrets" ]; then
    for folder in app db; do
        for file in "$work/$folder"/*; do
            key=$folder/$(basename "$file")
            if [ ! -e "$SECRETS/$key" ]; then
                put "$key"
                echo "Restored $key"
            fi
        done
        chown --reference="$work/$folder" "$SECRETS/$folder"
        chmod --reference="$work/$folder" "$SECRETS/$folder"
    done
    echo 'Done. Start the app with: docker compose up -d'
    exit 0
fi

# The password of this installation. After a move to another computer it differs from the one in the backup, and stays
printf '[client]\nhost="%s"\nport="%s"\nuser="%s"\npassword="%s"\n' \
    "$DB_HOST" "${DB_PORT:-3306}" "$DB_USER" "$(cat "$SECRETS/app/db_password")" > "$login"
sql() {
    mariadb --defaults-extra-file="$login" --default-character-set=utf8mb4 --max-allowed-packet=64M "$@"
}

others=$(sql -N -e 'SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE ID <> CONNECTION_ID()')
if getent hosts "${APP_HOST:-backend}" > /dev/null || [ "$others" -ne 0 ]; then
    fail 'The app is running. Stop it first: docker compose stop frontend backend'
fi
gzip -dc "$from/database.sql.gz" | tail -n 1 | grep '^-- Dump completed' > /dev/null || fail "$name is not complete. Nothing was changed"

tables=$(sql -N -e "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = '$DB_NAME'")
if [ "$tables" -ne 0 ]; then
    echo 'Saving the present state first'
    bash "$(dirname "$0")/backup.sh"
fi

echo "Restoring $name"
if ! { sql -e "DROP DATABASE IF EXISTS \`$DB_NAME\`" && gzip -dc "$from/database.sql.gz" | sql; }; then
    fail 'This failed, and the database is not complete. Do not start the app. Run the same command again, or restore the state saved above'
fi
# Logins and saved Gemini keys belong to these. The database passwords belong to this installation
for key in secret_key genai_master_key genai_salt; do
    put "app/$key"
done
echo 'Done. Start the app with: docker compose up -d'
