#!/bin/sh
# Compare a restored copy with its source: row count of every table, every photo's SHA-256,
# and the audit-log protection (R-15). Exits non-zero on any difference.
#
#   SOURCE_DB=geovault TARGET_DB=geovault_restore PHOTO_DIR=... PHOTO_TARGET=... check_restore.sh
set -eu

: "${SOURCE_DB:?}" "${TARGET_DB:?}" "${PHOTO_DIR:?}" "${PHOTO_TARGET:?}"
fail=0

for t in $(psql -d "$SOURCE_DB" -Atc \
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1"); do
    a=$(psql -d "$SOURCE_DB" -Atc "SELECT count(*) FROM public.\"$t\"")
    b=$(psql -d "$TARGET_DB" -Atc "SELECT count(*) FROM public.\"$t\"" 2>/dev/null || echo missing)
    if [ "$a" = "$b" ]; then echo "check: table $t: $a rows"; else echo "check: table $t: $a != $b" >&2; fail=1; fi
done

src=$(cd "$PHOTO_DIR" && find . -type f -exec sha256sum {} + | sort)
dst=$(cd "$PHOTO_TARGET" && find . -type f -exec sha256sum {} + | sort)
if [ "$src" = "$dst" ]; then
    echo "check: photos: $(printf '%s' "$src" | grep -c . || true) files identical"
else
    echo "check: photos differ" >&2; fail=1
fi

grants=$(psql -d "$TARGET_DB" -Atc "SELECT has_table_privilege('geovault_api', 'audit_log', 'INSERT'),
    has_table_privilege('geovault_api', 'audit_log', 'DELETE')")
if [ "$grants" = "t|f" ]; then echo "check: audit log still append-only for the API role"; else
    echo "check: audit log grants not restored ($grants)" >&2; fail=1; fi

[ "$fail" = 0 ] && echo "check: restore matches source"
exit "$fail"
