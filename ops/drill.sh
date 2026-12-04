#!/bin/sh
# Restore drill (R-18): back up, restore into a scratch database, prove the copy matches, prove
# the archive cannot be read or altered without the passphrase, then drop the scratch copy.
#
#   docker compose --profile ops run --rm drill             # dev: against the live database
#   (CI runs the same script in compose.test.yml after the test suite has filled the DB.)
#
# Run it when the app is quiet: rows written mid-drill make the counts differ.
set -eu

here=$(dirname "$0")
: "${PGDATABASE:?}"
PHOTO_DIR="${PHOTO_DIR:-/data/photos}"
export BACKUP_DIR="${BACKUP_DIR:-/backups}"
scratch=geovault_drill
restored=""

cleanup() { psql -d postgres -qc "DROP DATABASE IF EXISTS $scratch" >/dev/null 2>&1 || true; [ -z "$restored" ] || rm -rf "$restored"; }
trap cleanup EXIT
cleanup  # a scratch database left by an interrupted drill
restored=$(mktemp -d)

users=$(psql -Atc "SELECT count(*) FROM users")
places=$(psql -Atc "SELECT count(*) FROM places")
if [ "$users" = 0 ] || [ "$places" = 0 ]; then
    echo "drill: source has $users users and $places places; nothing meaningful to test" >&2
    exit 2
fi

if [ "${SEED_PHOTOS:-0}" = 1 ]; then  # CI: the test suite's photos live in another container
    head -c 4096 /dev/urandom > "$PHOTO_DIR/drill-a.jpg"
    head -c 1024 /dev/urandom > "$PHOTO_DIR/drill-b.webp"
    # An archive older than the retention window must be deleted by the next backup.
    touch -d '40 days ago' "$BACKUP_DIR/geovault-19990101T000000Z.tar.gpg"
fi

sh "$here/backup.sh"
latest=$(ls -1t "$BACKUP_DIR"/geovault-*.tar.gpg | head -1)

if [ "${SEED_PHOTOS:-0}" = 1 ] && [ -e "$BACKUP_DIR/geovault-19990101T000000Z.tar.gpg" ]; then
    echo "drill: FAIL expired archive was not deleted" >&2; exit 1
fi

# Negative checks: wrong passphrase, and a single flipped byte, must both be refused.
if GEOVAULT_BACKUP_PASSPHRASE="wrong-passphrase-wrong-passphrase" PHOTO_TARGET="$restored" \
        TARGET_DB=$scratch sh "$here/restore.sh" "$latest" >/dev/null 2>&1; then
    echo "drill: FAIL wrong passphrase was accepted" >&2; exit 1
fi
tampered="$restored.tampered"
cp "$latest" "$tampered"
size=$(wc -c < "$tampered")
printf 'X' | dd of="$tampered" bs=1 seek=$((size / 2)) conv=notrunc 2>/dev/null
if PHOTO_TARGET="$restored" TARGET_DB=$scratch sh "$here/restore.sh" "$tampered" >/dev/null 2>&1; then
    rm -f "$tampered"; echo "drill: FAIL tampered archive was accepted" >&2; exit 1
fi
rm -f "$tampered"
echo "drill: wrong passphrase and tampered archive refused"

TARGET_DB=$scratch PHOTO_TARGET="$restored" sh "$here/restore.sh" "$latest"
SOURCE_DB="$PGDATABASE" TARGET_DB=$scratch PHOTO_DIR="$PHOTO_DIR" PHOTO_TARGET="$restored" \
    sh "$here/check_restore.sh"

# A second restore into the now non-empty database must be refused by the guard (exit 3),
# before pg_restore touches anything.
rc=0
TARGET_DB=$scratch PHOTO_TARGET="$(mktemp -d)" sh "$here/restore.sh" "$latest" >/dev/null 2>&1 || rc=$?
if [ "$rc" != 3 ]; then
    echo "drill: FAIL restore over a non-empty database was not refused by the guard (exit $rc)" >&2; exit 1
fi
echo "drill: restore over a non-empty database refused"
echo "drill: PASS ($(basename "$latest"))"
