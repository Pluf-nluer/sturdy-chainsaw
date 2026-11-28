#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
# Validate the same TCP credentials used by both migration services.
set -eu
for database in cxtra saleor; do
  if ! psql -X -w -v ON_ERROR_STOP=1 -d "$database" -c 'SELECT 1' >/dev/null 2>&1; then
    echo "ERROR DB_CONNECTION_REJECTED: Cannot authenticate or access database $database using the configured PostgreSQL credentials." >&2
    echo 'An existing volume retains its original password; changing .env does not change that password.' >&2
    echo 'Preserve data: restore matching credentials or change the database role password. See documents/DATABASE_GUIDE.md.' >&2
    echo 'Disposable environment only: run devctl destroy --yes, then devctl bootstrap. This permanently removes project data.' >&2
    exit 1
  fi
done
echo 'Database credentials and both databases verified over TCP.'
