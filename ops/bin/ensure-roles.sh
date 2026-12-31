#!/bin/bash
# Roles the second server uses: replicator (streaming replication) and clinic_monitor (heartbeat).
source /ops/lib.sh
[ -n "${REPLICATION_PASSWORD:-}" ] || { log "REPLICATION_PASSWORD not set; standby roles skipped"; exit 0; }
local_psql <<SQL
do \$\$ begin
  if not exists (select 1 from pg_roles where rolname = 'replicator') then
    create role replicator with replication login;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'clinic_monitor') then
    create role clinic_monitor with login;
  end if;
end \$\$;
alter role replicator password '${REPLICATION_PASSWORD//\'/\'\'}';
alter role clinic_monitor password '${MONITOR_PASSWORD//\'/\'\'}';
grant select, insert, update on system_status to clinic_monitor;
SQL
# The standby's slot only when a second server is set up (PEER_IP): a slot nothing uses made the
# health page say "the standby server is not connected" on every single-server install. A slot
# that was never used is removed again; one a standby has used is kept.
if [ -n "${PEER_IP:-}" ]; then
  local_psql -c "select pg_create_physical_replication_slot('standby')
    where not exists (select 1 from pg_replication_slots where slot_name = 'standby')"
else
  local_psql -c "select pg_drop_replication_slot('standby') from pg_replication_slots
    where slot_name = 'standby' and not active and restart_lsn is null"
fi
