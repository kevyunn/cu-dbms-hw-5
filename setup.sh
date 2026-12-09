#!/bin/sh
set -eu

mc5() { docker compose exec -T worker mc "$@"; }
mc5 alias set local http://minio:9000 minioadmin minioadmin
mc5 ready local
mc5 alias set archive http://cold:9000 minioadmin minioadmin
mc5 ready archive
mc5 mb --ignore-existing archive/docvault-cold

if ! mc5 ilm tier ls local | grep -qw COLD; then
    mc5 ilm tier add minio local COLD --endpoint http://cold:9000 \
        --access-key minioadmin --secret-key minioadmin --bucket docvault-cold
fi

docker compose exec -T api python lab.py prepare
mc5 ilm tier ls local
mc5 event list local/docvault
