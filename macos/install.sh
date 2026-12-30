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
say "Building and starting the clinic system (the first time takes several minutes)…"
[ "$BUILD" = 1 ] && compose build
compose up -d --wait
info "Running."

# ---- 6. The first admin (and demo data if wanted)
if [ "$FIRST" = 1 ]; then
  say "The admin account"
  if [ -z "$ADMIN_PASSWORD" ] && [ "$YES" = 1 ]; then ADMIN_PASSWORD="Clinic-$(rand 4)"; fi
  # Ask until the server accepts it: an empty or short password used to end the install here.
  until [ ${#ADMIN_PASSWORD} -ge 10 ] && compose exec -T api python -m app.cli create-admin \
      --username "$ADMIN_USER" --name-ar "$ADMIN_NAME" --name-en "Administrator" --password "$ADMIN_PASSWORD"; do
    [ "$YES" = 1 ] && { echo "The admin password was not accepted." >&2; exit 1; }
    [ -n "$ADMIN_PASSWORD" ] && info "Not accepted. Use at least 10 characters, letters and numbers."
    read -r -s -p "  Password for '$ADMIN_USER' (at least 10 characters): " ADMIN_PASSWORD </dev/tty; echo
  done
  [ "$YES" = 1 ] && [ -z "${CLINIC_ADMIN_PASSWORD:-}" ] && info "Admin password: $ADMIN_PASSWORD (change it after signing in)"
  if [ -z "$DEMO" ]; then yesno "Add fake demo patients and activity to try the system (not for real use)?" "n" && DEMO=1 || DEMO=0; fi
  if [ "$DEMO" = 1 ]; then
    compose exec -T api python -m app.cli seed-demo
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
  info "macOS asks for your password to stop the Mac sleeping and to restart it after a power cut:"
  if sudo pmset -a sleep 0 disksleep 0 womp 1 autorestart 1; then
    info "Sleep off; restart after power failure on."
  else
    info "Skipped: set System Settings → Energy → 'Prevent automatic sleeping' yourself."
  fi
  if pmset -g batt 2>/dev/null | grep -q InternalBattery; then
    info "This is a laptop: keep it plugged in and open. A closed lid makes it sleep."
  fi
fi

# ---- 8. Done
ip="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
say "Done. The clinic system is at https://${SERVER_NAME}"
[ -n "$ip" ] && info "This Mac's address on the network: $ip (give it a fixed address in the router)."
info "On each clinic PC or Mac: install the desktop app and enter: ${SERVER_NAME}"
info "Settings: $ENV_FILE   Backup key: $KEY_FILE   Log: $LOG"
info "Status, stop, start, logs, reset a password: $HOME_DIR/clinic  (see docs/macos-server.md)"
