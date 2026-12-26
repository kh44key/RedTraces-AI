#!/bin/sh
set -eu

backup_interval="${BACKUP_INTERVAL_SECONDS:-86400}"
retention_days="${BACKUP_RETENTION_DAYS:-14}"

while :; do
  # Docker can start this worker before the DB is ready after a host restart.
  if ! pg_isready -q -t 5; then
    echo "PostgreSQL is starting or unavailable. Retrying in 15 seconds." >&2
    sleep 15
    continue
  fi
  timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
  destination="/backups/redtracesai-${timestamp}.dump"
  temporary="${destination}.partial"
  if pg_dump --format=custom --no-owner --no-acl --file="${temporary}"; then
    mv "${temporary}" "${destination}"
    find /backups -maxdepth 1 -type f -name 'redtracesai-*.dump' -mtime "+${retention_days}" -delete
    echo "Database backup completed: ${destination}"
  else
    rm -f "${temporary}"
    echo "Database backup failed. Retrying in five minutes." >&2
    sleep 300
    continue
  fi
  sleep "${backup_interval}"
done
