#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
set -eu
# Explicit CLI confirmation happens before this script. Never target another DB.
for database in cxtra saleor; do
  psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $database WITH (FORCE)"
  psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $database"
done
# Discard only task queues for this project after deleting their referenced records.
