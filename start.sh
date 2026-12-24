#!/bin/bash
set -euo pipefail
: "${WW_BOT_TOKEN:?Set your bot token in Railway Variables}"
: "${WW_TCP_SECRET:?Set a private random string}"
: "${WW_SQL_CONNECTION:?Set the SQL Server connection string}"
if (( ${#WW_TCP_SECRET} < 32 )); then echo "WW_TCP_SECRET must have 32 characters or more"; exit 1; fi
if [[ -n "${WW_MEDIA_JSON:-}" ]]; then
    umask 077
    printf '%s' "$WW_MEDIA_JSON" > /tmp/ww-media.json
    export WW_MEDIA_CONFIG=/tmp/ww-media.json
fi
mono /app/dbinit/DbInit.exe
export MONO_ENV_OPTIONS="--debug"
mono "/app/control/Werewolf Control.exe" &
control=$!
mono "/app/node/Werewolf Node.exe" &
node=$!
trap 'kill "$control" "$node" 2>/dev/null || true; wait || true; exit 0' TERM INT
set +e
wait -n "$control" "$node"
echo "One bot process exited; stopping both for supervised restart"
kill "$control" "$node" 2>/dev/null
wait
exit 1
