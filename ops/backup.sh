#!/bin/sh
# Encrypted backup of the database and the photo store (risk R-18).
#
#   docker compose --profile ops run --rm backup
#
# Writes backups/geovault-<UTC time>.tar.gpg on the host: a custom-format pg_dump, a tar of
# the photos and a SHA-256 manifest, encrypted with GnuPG (AES-256, symmetric, integrity
# protected) under GEOVAULT_BACKUP_PASSPHRASE. Nothing unencrypted touches the backup folder.
# Archives older than GEOVAULT_BACKUP_KEEP_DAYS (default 30) are deleted, so data erased in
# the app (account deletion, retention purge) is gone from backups within that window.
set -eu

: "${PGHOST:?}" "${PGUSER:?}" "${PGPASSWORD:?}" "${PGDATABASE:?}"
: "${GEOVAULT_BACKUP_PASSPHRASE:?set GEOVAULT_BACKUP_PASSPHRASE in .env}"
PHOTO_DIR="${PHOTO_DIR:-/data/photos}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"
KEEP_DAYS="${GEOVAULT_BACKUP_KEEP_DAYS:-30}"

if [ "${#GEOVAULT_BACKUP_PASSPHRASE}" -lt 20 ]; then
    echo "backup: GEOVAULT_BACKUP_PASSPHRASE must be at least 20 characters" >&2
    exit 2
fi

umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export GNUPGHOME="$work/gnupg"
mkdir -m 700 "$GNUPGHOME"
printf '%s' "$GEOVAULT_BACKUP_PASSPHRASE" > "$work/pass"

stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="$BACKUP_DIR/geovault-$stamp.tar.gpg"

pg_dump --format=custom --file="$work/db.dump"
tar -C "$PHOTO_DIR" -cf "$work/photos.tar" .
(cd "$work" && sha256sum db.dump photos.tar > SHA256SUMS)

# Write to a temporary name, then rename: a crash never leaves a half-written "backup".
tar -C "$work" -cf - db.dump photos.tar SHA256SUMS |
    gpg --batch --quiet --yes --pinentry-mode loopback --passphrase-file "$work/pass" \
        --symmetric --cipher-algo AES256 --output "$out.part"
mv "$out.part" "$out"

find "$BACKUP_DIR" -maxdepth 1 -name 'geovault-*.tar.gpg' -mtime +"$KEEP_DAYS" -print -delete |
    sed 's/^/backup: expired /'
echo "backup: wrote $(basename "$out") ($(wc -c < "$out") bytes)"
