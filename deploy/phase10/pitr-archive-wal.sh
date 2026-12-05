#!/bin/sh
# Atomic, idempotent local WAL archive command for the isolated Phase 10 PITR profile.
set -eu

source_path=${1:?source WAL path is required}
file_name=${2:?WAL file name is required}
archive_dir=${PHASE10_WAL_ARCHIVE_DIR:-/wal-archive}

case "$file_name" in
  ''|*[!A-Za-z0-9._-]*)
    echo "refusing unexpected WAL archive file name" >&2
    exit 64
    ;;
esac

if [ ! -f "$source_path" ]; then
  echo "WAL source file does not exist" >&2
  exit 66
fi

mkdir -p "$archive_dir"
destination="$archive_dir/$file_name"

# PostgreSQL may retry an already archived segment after an interrupted response.
# Return success only if the existing archive object is byte-identical.
if [ -f "$destination" ]; then
  cmp -s "$source_path" "$destination"
  exit $?
fi

temporary="$destination.tmp.$$"
trap 'rm -f "$temporary"' EXIT HUP INT TERM
cp "$source_path" "$temporary"
chmod 0600 "$temporary"
mv "$temporary" "$destination"
