#!/bin/bash
# Clinic server on a Mac (owner, 2026-12-29): the same Docker setup as on Linux, run by Docker Desktop.
#
#   ./install.sh                     first install, or update to this version (keeps the data)
#   ./install.sh --new-database      update and start with an empty database (old data kept aside)
#
# Everything lives in ~/ClinicServer: settings (.env), the backup key, this version of the system (app/)
# and old data set aside. Run it again from a newer download to update. See docs/macos-server.md.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$(cd "$HERE/.." && pwd)"                 # the unzipped download
HOME_DIR="${CLINIC_HOME:-$HOME/ClinicServer}"
APP="$HOME_DIR/app"
ENV_FILE="$HOME_DIR/.env"
KEY_FILE="$HOME_DIR/backup.key"
LOG="$HOME_DIR/install.log"

NEW_DB=0; YES=0; DEMO=""; SKIP_MAC=0; BUILD=1
SERVER_NAME_ARG=""; ADMIN_USER="admin"; ADMIN_NAME="مدير النظام"; ADMIN_PASSWORD="${CLINIC_ADMIN_PASSWORD:-}"
BACKUP_DIR_ARG=""
while [ $# -gt 0 ]; do
  case "$1" in
    --new-database) NEW_DB=1 ;;
    --yes) YES=1 ;;                                  # no questions: defaults and flags only
    --demo) DEMO=1 ;;
    --no-demo) DEMO=0 ;;
    --server-name) SERVER_NAME_ARG="$2"; shift ;;
    --backup-dir) BACKUP_DIR_ARG="$2"; shift ;;
    --admin-user) ADMIN_USER="$2"; shift ;;
    --skip-mac-steps) SKIP_MAC=1 ;;                  # CI on Linux: no Docker Desktop, pmset or launchd
    --no-build) BUILD=0 ;;                           # tests: the clinic-api and clinic-web images exist
    -h|--help) sed -n 2,9p "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

say()  { printf '\n\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }
warn() { printf '  \033[33m%s\033[0m\n' "$*"; }
die()  { printf '\n\033[31mStopped: %s\033[0m\n' "$*" >&2; exit 1; }
ask() {  # ask "question" default -> answer (default when --yes)
  local a=""
  if [ "$YES" = 1 ]; then echo "$2"; return; fi
  read -r -p "  $1 [$2]: " a </dev/tty || true
  echo "${a:-$2}"
}
yesno() { [ "$(ask "$1 (y/n)" "$2")" = "y" ]; }
rand() { openssl rand -hex "$1"; }
compose() { docker compose --project-directory "$APP" --env-file "$ENV_FILE" -f "$APP/docker-compose.yml" "$@"; }
set_env() {  # set_env KEY VALUE: replace or add one line in .env
  grep -v "^$1=" "$ENV_FILE" > "$ENV_FILE.tmp" || true
  printf '%s="%s"\n' "$1" "$2" >> "$ENV_FILE.tmp"
  mv "$ENV_FILE.tmp" "$ENV_FILE"; chmod 600 "$ENV_FILE"
}
flush_tty() { [ "$YES" = 1 ] || while read -r -t 1 -n 1000 _ 2>/dev/null </dev/tty; do :; done; }  # keys pressed while waiting
primary_ip() {  # the address the PCs should use (Wi-Fi or Ethernet)
  if command -v ipconfig >/dev/null 2>&1; then
    ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true
  else
    hostname -I 2>/dev/null | awk '{print $1}'
  fi
}
local_ips() {  # this Mac's network addresses, for the certificate (PCs may type the IP instead of the name)
  if command -v ifconfig >/dev/null 2>&1; then
    ifconfig 2>/dev/null | awk '/inet /{print $2}' | grep -v -e '^127\.' -e '^169\.254\.' | sort -u | tr '\n' ' '
  else  # Linux (the CI test)
    hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9.]+$' | grep -v -e '^127\.' -e '^169\.254\.' | sort -u | tr '\n' ' '
  fi
}

mkdir -p "$HOME_DIR"
exec > >(tee -a "$LOG") 2>&1
say "Clinic server for macOS — $(date '+%Y-%m-%d %H:%M')"

# ---- 1. Docker Desktop
if [ "$SKIP_MAC" = 0 ]; then
  [ "$(uname -s)" = "Darwin" ] || die "this installer is for macOS"
  if ! [ -d /Applications/Docker.app ]; then
    die "Docker Desktop is not installed. Download it from https://www.docker.com/products/docker-desktop/ (Apple chip or Intel), open it once, accept its terms, then run this again."
  fi
  if ! docker info >/dev/null 2>&1; then
    say "Starting Docker Desktop…"
    open -a Docker
    for _ in $(seq 1 90); do docker info >/dev/null 2>&1 && break; sleep 2; done
  fi
fi
docker info >/dev/null 2>&1 || die "Docker is not running. Open Docker Desktop, wait until it says it is running, then run this again."
info "Docker $(docker version --format '{{.Server.Version}}')"

# ---- 2. This version of the system
say "Copying this version to ${APP}…"
rm -rf "$APP.new"
mkdir -p "$APP.new"
for p in docker-compose.yml api web ops proxy; do cp -R "$SRC/$p" "$APP.new/"; done
rm -rf "$APP.new/web/node_modules" "$APP.new/api/.venv"
rm -rf "$APP" && mv "$APP.new" "$APP"
cp "$HERE/clinic" "$HOME_DIR/clinic" && chmod +x "$HOME_DIR/clinic"

# ---- 3. Settings (first install only; an update keeps them)
FIRST=0
if [ ! -f "$ENV_FILE" ]; then
  FIRST=1
  # Data from an earlier install whose ClinicServer folder was deleted: Docker keeps it, and its
  # database password is gone with the folder, so the new install could not open it ("password
  # authentication failed"). Set it aside, never delete it.
  leftover=""
  for v in clinic_pg_data clinic_patient_files; do docker volume inspect "$v" >/dev/null 2>&1 && leftover="$leftover $v"; done
  if [ -n "$leftover" ]; then
    stamp="old-$(date +%Y%m%d-%H%M%S)"
    if [ "$YES" = 0 ] && ! yesno "Found data from an earlier install of the clinic system on this Mac, without its settings. Set it aside in $HOME_DIR/${stamp} and start fresh?" "y"; then
      die "cancelled: the earlier data is untouched"
    fi
    docker compose -p clinic down >/dev/null 2>&1 || true
    mkdir -p "$HOME_DIR/$stamp"
    for v in $leftover; do
      docker run --rm -v "$v":/v:ro -v "$HOME_DIR/$stamp":/o alpine tar czf "/o/$v.tgz" -C /v . \
        || die "could not save the earlier data ($v); nothing was removed"
    done
    for v in $leftover clinic_wal_staging; do docker volume rm "$v" >/dev/null 2>&1 || true; done
    info "Earlier data saved in $HOME_DIR/$stamp (${leftover# })."
  fi
  say "First install: a few questions (press Enter for the suggestion)."
  host="$(scutil --get LocalHostName 2>/dev/null || hostname -s)"
  default_name="${host}.local"
  [ "$SKIP_MAC" = 1 ] && default_name="localhost"
  name="${SERVER_NAME_ARG:-$(ask "Server name the clinic PCs will use" "$default_name")}"
  backup="${BACKUP_DIR_ARG:-$(ask "Backup folder (an external drive is best, e.g. /Volumes/Backup/clinic)" "$HOME_DIR/backups")}"
  mkdir -p "$backup" || die "cannot create the backup folder $backup"
  cat > "$ENV_FILE" <<ENV
# Clinic server settings (made by install.sh on $(date +%F)). Keep this file private.
SERVER_NAME=$name
POSTGRES_USER=clinic
POSTGRES_PASSWORD=$(rand 24)
POSTGRES_DB=clinic
JWT_SECRET=$(rand 32)
BACKUP_DIR=$backup
BACKUP_KEY_FILE=$KEY_FILE
BACKUP_TIME=0200
NODE_NAME=server-1
DB_PUBLISH_IP=127.0.0.1
# For a standby server later (docs/install.md, step 5): the same values on both servers.
REPLICATION_PASSWORD=$(rand 24)
MONITOR_PASSWORD=$(rand 24)
ENV
  chmod 600 "$ENV_FILE"
  info "Settings saved in $ENV_FILE"
fi
if [ ! -f "$KEY_FILE" ]; then
  rand 32 > "$KEY_FILE"; chmod 600 "$KEY_FILE"
  info "Backup key made: $KEY_FILE — print it and keep it in a safe. Without it backups cannot be restored."
fi
# shellcheck disable=SC1090
set -a; . "$ENV_FILE"; set +a
# Mark the backup folder, so backups stop (with a warning) rather than land on this Mac's own
# disk when the backup drive is unplugged.
if [ -d "$BACKUP_DIR" ]; then
  touch "$BACKUP_DIR/.clinic-backup" 2>/dev/null \
    || docker run --rm -v "$BACKUP_DIR":/b alpine touch /b/.clinic-backup >/dev/null
  set_env BACKUP_MARKER 1; BACKUP_MARKER=1
else
  warn "The backup folder ${BACKUP_DIR} is not there: connect the backup drive. Backups wait until it is back."
fi

# ---- 4. A new, empty database (old data set aside, never deleted)
if [ "$NEW_DB" = 1 ] && [ "$FIRST" = 0 ]; then
  if [ "$YES" = 0 ] && ! yesno "Start with a new, empty database? The current data is set aside in $HOME_DIR/old-…" "n"; then
    die "cancelled"
  fi
  stamp="old-$(date +%Y%m%d-%H%M%S)"
  old="$HOME_DIR/$stamp"; mkdir -p "$old"
  say "Setting the current data aside in ${old}…"
  compose up -d --wait db
  compose exec -T db pg_dumpall -U "$POSTGRES_USER" | gzip > "$old/database.sql.gz"
  docker run --rm -v clinic_patient_files:/f:ro -v "$old":/o alpine tar czf /o/patient-files.tgz -C /f .
  compose down
  docker volume rm clinic_pg_data clinic_patient_files clinic_wal_staging >/dev/null
  # The old backups belong to the old database: move them aside too.
  # Moved inside a container: the backup files belong to the backup service's user.
  if [ -n "${BACKUP_DIR:-}" ] && [ -d "$BACKUP_DIR" ]; then
    docker run --rm -v "$BACKUP_DIR":/b alpine sh -c \
      "mkdir -p /b/$stamp && for d in wal base files dumps; do [ -e /b/\$d ] && mv /b/\$d /b/$stamp/; done; true"
  fi
  info "Old data kept in $old (database.sql.gz, patient-files.tgz)."
  FIRST=1   # a new admin is needed
fi

# ---- 5. Build and start
# The names and addresses the PCs may use, refreshed on every run (the IP address can change).
extra="localhost $(local_ips)"; extra="${extra% }"
http_extra=""; for h in $extra; do http_extra="$http_extra http://$h"; done
set_env EXTRA_HOSTS "$extra"; set_env EXTRA_HTTP_HOSTS "${http_extra# }"
ip="$(primary_ip)"; set_env DEFAULT_SNI "${ip:-localhost}"
if [ -z "$(compose ps -q proxy 2>/dev/null)" ]; then
  for port in 80 443; do
    owner="$(lsof -nP -iTCP:$port -sTCP:LISTEN 2>/dev/null | awk 'NR==2{print $1}' || true)"
    # lsof cannot see programs running as the system (a built-in web server, another proxy):
    # also try to connect, which works whoever owns the port.
    if [ -z "$owner" ] && (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then owner="another program"; fi
    [ -z "$owner" ] || die "port $port is already used by ${owner}. The clinic system needs ports 80 and 443: stop that program (and stop it starting with the Mac), then run this again."
  done
fi
say "Building and starting the clinic system (the first time takes several minutes)…"
[ "$BUILD" = 1 ] && compose build
if ! out="$(compose up -d --wait 2>&1)"; then
  printf '%s\n' "$out" >&2
  # A program the port check above could not see (one listening only on another local address).
  case "$out" in
    *"address already in use"*|*"port is already allocated"*)
      die "another program on this Mac is using port 80 or 443, which the clinic system needs. Stop that program (and stop it starting with the Mac), then run this again." ;;
  esac
  die "the clinic system did not start (the messages above say why). Run this again; if it still fails, send a photo of this window."
fi
info "Running."

# ---- 6. The first admin (and demo data if wanted)
if [ "$FIRST" = 1 ]; then
  say "The admin account"
  if [ -z "$ADMIN_PASSWORD" ] && [ "$YES" = 1 ]; then ADMIN_PASSWORD="Clinic-$(rand 4)"; fi
  # Ask until the server accepts it: an empty or short password used to end the install here.
  flush_tty
  until [ ${#ADMIN_PASSWORD} -ge 10 ] && compose exec -T api python -m app.cli create-admin \
      --username "$ADMIN_USER" --name-ar "$ADMIN_NAME" --name-en "Administrator" --password "$ADMIN_PASSWORD"; do
    [ "$YES" = 1 ] && { echo "The admin password was not accepted." >&2; exit 1; }
    [ -n "$ADMIN_PASSWORD" ] && info "Not accepted: at least 10 characters, and not the same as the username."
    info "Typing does not show on screen; press Enter when done."
    read -r -s -p "  Password for '$ADMIN_USER' (at least 10 characters): " ADMIN_PASSWORD </dev/tty; echo
    read -r -s -p "  The same password again: " again </dev/tty; echo
    if [ "$ADMIN_PASSWORD" != "$again" ]; then info "The two passwords are different. Try again."; ADMIN_PASSWORD=""; fi
  done
  info "Admin account: $ADMIN_USER"
  [ "$YES" = 1 ] && [ -z "${CLINIC_ADMIN_PASSWORD:-}" ] && info "Admin password: $ADMIN_PASSWORD (change it after signing in)"
fi

# ---- 6b. Demo data, asked on every run like the Windows installer. The system refuses when the
# database already has real patients, so this can never mix fake data into a working clinic.
if [ -z "$DEMO" ]; then
  flush_tty
  yesno "Add fake demo patients and activity to try the system (not for real use)?" "n" && DEMO=1 || DEMO=0
fi
if [ "$DEMO" = 1 ]; then
  say "Adding demo data (a few minutes)…"
  compose exec -T api python -m app.cli seed-demo || info "Demo data was not added (see above)."
fi

# ---- 6c. The clinic certificate: its fingerprint, and trusted on this Mac (like the Windows server)
CA_FILE="$HOME_DIR/clinic-ca.crt"
for _ in $(seq 1 30); do
  compose exec -T proxy cat /data/caddy/pki/authorities/local/root.crt > "$CA_FILE.tmp" 2>/dev/null && [ -s "$CA_FILE.tmp" ] && break
  sleep 2
done
FINGERPRINT=""
if [ -s "$CA_FILE.tmp" ]; then
  mv "$CA_FILE.tmp" "$CA_FILE"
  FINGERPRINT="$(openssl x509 -in "$CA_FILE" -noout -fingerprint -sha256 | cut -d= -f2)"
else
  rm -f "$CA_FILE.tmp"; info "The clinic certificate is not ready yet: see it later with $HOME_DIR/clinic ca"
fi
if [ "$SKIP_MAC" = 0 ] && [ -n "$FINGERPRINT" ]; then
  if security find-certificate -c "Clinic Local CA" -Z "$HOME/Library/Keychains/login.keychain-db" 2>/dev/null \
      | grep -q "$(echo "$FINGERPRINT" | tr -d :)"; then
    info "The clinic certificate is already trusted on this Mac."
  else
    info "macOS asks for your password to trust the clinic certificate on this Mac:"
    security add-trusted-cert -r trustRoot -k "$HOME/Library/Keychains/login.keychain-db" "$CA_FILE" \
      && info "Trusted: browsers on this Mac open the clinic system without a warning." \
      || info "Not trusted: browsers on this Mac will warn about the certificate. Run this installer again to retry."
  fi
fi

# ---- 7. Keep it running: start with the Mac, never sleep
if [ "$SKIP_MAC" = 0 ]; then
  say "Keeping the server running"
  agent="$HOME/Library/LaunchAgents/sa.clinic.docker.plist"
  mkdir -p "$(dirname "$agent")"
  cat > "$agent" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>sa.clinic.docker</string>
  <key>ProgramArguments</key><array><string>/usr/bin/open</string><string>-ga</string><string>Docker</string></array>
  <key>RunAtLoad</key><true/>
</dict></plist>
PLIST
  launchctl unload "$agent" 2>/dev/null || true
  launchctl load "$agent" && info "Docker Desktop (and the clinic system with it) starts when this Mac user signs in."
  if pmset -g 2>/dev/null | grep -Eq '^ *sleep +0( |$)' && pmset -g 2>/dev/null | grep -Eq '^ *autorestart +1'; then
    info "Sleep is already off and the Mac restarts after a power cut."
  else
    info "macOS asks for your password to stop the Mac sleeping and to restart it after a power cut:"
    flush_tty
    if sudo pmset -a sleep 0 disksleep 0 womp 1 autorestart 1; then
      info "Sleep off; restart after power failure on."
    else
      info "Skipped: set System Settings → Energy → 'Prevent automatic sleeping' yourself."
    fi
  fi
  if [ "$(fdesetup isactive 2>/dev/null)" = "true" ]; then
    info "FileVault is on, so this Mac cannot sign in by itself: after a restart, someone must sign in for the clinic system to start."
  else
    info "Turn on automatic sign-in so the system comes back after a restart: System Settings → Users & Groups → 'Automatically log in as'."
  fi
  if pmset -g batt 2>/dev/null | grep -q InternalBattery; then
    info "This is a laptop: keep it plugged in and open. A closed lid makes it sleep."
  fi
fi

# ---- 8. Done: the same summary as the Windows server's README.txt
cat > "$HOME_DIR/README.txt" <<README
Clinic Server (Mac)
===================
Open:              https://${SERVER_NAME}   (also https://localhost on this Mac)
Or by IP address:  https://${ip:-(no network address found)}   (give this Mac a fixed address in the router)
Administrator:     ${ADMIN_USER}
Clinic CA:         ${CA_FILE}
CA fingerprint:    ${FINGERPRINT:-run: $HOME_DIR/clinic ca}   (compare it in the desktop app's first-launch screen)
Backups:           ${BACKUP_DIR}   (encrypted; nightly at 02:00, database changes every few minutes)
Backup key:        ${KEY_FILE}
                   PRINT THIS KEY AND KEEP IT IN THE SAFE. Without it backups cannot be restored.
Settings:          ${ENV_FILE}
Log:               ${LOG}
Commands:          ${HOME_DIR}/clinic status | stop | start | logs | reset-password USER | create-admin | demo | addresses | ca
README
say "Done. The clinic system is at https://${SERVER_NAME}"
info "On each clinic PC or Mac: install the desktop app and enter: ${SERVER_NAME}"
[ -n "$ip" ] && info "If a PC cannot find that name, it can use this Mac's IP address instead: ${ip}"
[ -n "$FINGERPRINT" ] && info "Certificate fingerprint (compare it on each PC): ${FINGERPRINT}"
info "All of this is written in $HOME_DIR/README.txt"
