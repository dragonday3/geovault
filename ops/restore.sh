#!/bin/sh
# Restore a backup made by ops/backup.sh into an EMPTY database and an EMPTY photo folder.
#
#   docker compose --profile ops run --rm restore /backups/geovault-<time>.tar.gpg
#
# TARGET_DB (default geovault_restore) is created if missing. The script refuses a target that
# already holds tables, so it cannot overwrite a live database by mistake. To replace the live
# database after a loss, recreate it empty first (deliberately, by hand) and set TARGET_DB.
set -eu

file="${1:?usage: restore.sh /backups/geovault-<time>.tar.gpg}"
: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}"
: "${GEOVAULT_BACKUP_PASSPHRASE:?set GEOVAULT_BACKUP_PASSPHRASE in .env}"
TARGET_DB="${TARGET_DB:-geovault_restore}"
PHOTO_TARGET="${PHOTO_TARGET:?set PHOTO_TARGET (an empty folder for the restored photos)}"

case "$TARGET_DB" in *[!a-z0-9_]*|"") echo "restore: bad TARGET_DB name" >&2; exit 2 ;; esac

umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export GNUPGHOME="$work/gnupg"
mkdir -m 700 "$GNUPGHOME"
printf '%s' "$GEOVAULT_BACKUP_PASSPHRASE" > "$work/pass"

# Decrypt (fails on a wrong passphrase or any modification), then check every file.
gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$work/pass" --decrypt "$file" |
    tar -C "$work" -xf -
(cd "$work" && sha256sum --quiet -c SHA256SUMS)

if [ -n "$(ls -A "$PHOTO_TARGET" 2>/dev/null)" ]; then
    echo "restore: $PHOTO_TARGET is not empty; refusing to overwrite photos" >&2
    exit 3
fi

exists=$(psql -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = '$TARGET_DB'")
if [ -z "$exists" ]; then
    psql -d postgres -qc "CREATE DATABASE $TARGET_DB OWNER geovault_app"
fi
tables=$(psql -d "$TARGET_DB" -Atc \
    "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'spatial_ref_sys'")
if [ "$tables" != "0" ]; then
    echo "restore: database $TARGET_DB already has $tables tables; refusing to overwrite" >&2
    exit 3
fi

# Ownership and grants (geovault_app owns, geovault_api appends to the audit log, geoserver_ro
# reads one view) are restored as dumped; the roles themselves come from db/init.
# Skip extensions this server cannot install (e.g. postgis_tiger_geocoder, which older PostGIS
# images added automatically and 16-3.7 no longer ships). The app uses none of them; anything
# it does need fails loudly below when its objects are created.
available=$(psql -d "$TARGET_DB" -Atc "SELECT name FROM pg_available_extensions")
pg_restore --list "$work/db.dump" > "$work/toc"
for ext in $(sed -n 's/.* EXTENSION - \([a-z0-9_]*\) .*/\1/p' "$work/toc"); do
    if ! printf '%s\n' "$available" | grep -qx "$ext"; then
        echo "restore: skipping extension $ext (not installed on this server)" >&2
        # Its configuration tables' rows (pg_extension_config_dump) go too: no table to hold them.
        grep " EXTENSION - $ext " "$work/toc" > "$work/one"
        schema=$(pg_restore --use-list="$work/one" --file=- "$work/db.dump" |
            sed -n 's/.*CREATE EXTENSION.* WITH SCHEMA \([a-z0-9_]*\);/\1/p')
        grep -v "EXTENSION.* $ext " "$work/toc" |
            grep -Ev "(TABLE DATA|SEQUENCE SET) ${schema:-none} " > "$work/toc.new" || true
        mv "$work/toc.new" "$work/toc"
    fi
done
pg_restore --exit-on-error --use-list="$work/toc" --dbname="$TARGET_DB" "$work/db.dump"
tar -C "$PHOTO_TARGET" -xf "$work/photos.tar"
echo "restore: $(basename "$file") -> database $TARGET_DB, photos $PHOTO_TARGET"
