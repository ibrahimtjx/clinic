# Clinic server on a Mac

The clinic server can run on a Mac instead of the Windows laptop. It is the same system as on Windows
and Linux, run by **Docker Desktop**. Clinic PCs and Macs use it exactly the same way.

## What you need

- A Mac with Apple silicon (M1 or later) or Intel, on one of the three newest macOS versions (what
  Docker Desktop supports). At least 8 GB of memory and
  30 GB of free disk space.
- An internet connection during installation and updates.
- An external drive for backups (recommended).
- A **Mac mini or iMac** is best. A MacBook works, but it must stay plugged in with the lid open,
  because closing the lid puts it to sleep and the clinic system stops.

## 1. Install Docker Desktop

1. Download Docker Desktop for Mac from <https://www.docker.com/products/docker-desktop/>. Pick
   "Apple chip" or "Intel chip" to match the Mac (Apple menu → About This Mac).
2. Open the downloaded file and drag Docker to Applications.
3. Open Docker once, accept its terms, and skip signing in.

Docker Desktop is free for businesses with fewer than 250 employees and under USD 10 million a year.

## 2. Install the clinic server

1. Download `clinic-server-macos` from the latest **macOS server** run on GitHub (Actions → macOS server →
   Artifacts). Unzip it until you have the folder `ClinicServer-macOS`.
2. Double-click **Install Clinic Server.command**. The first time, macOS may say it cannot check the file.
   If so, right-click it, choose **Open**, then **Open** again. You can also run
   `bash ClinicServer-macOS/macos/install.sh` in Terminal.
3. Answer the questions. Press Enter to accept each suggestion.
   - **Server name**: the name the clinic PCs type to reach the server. The suggestion is the Mac's own
     network name, for example `Clinic-Mac.local`, which works with no router changes. If you have set
     a name in the router (for example `clinic-server`), type that instead.
   - **Backup folder**: choose a folder on the external drive, for example
     `/Volumes/Backup/clinic`.
   - **Admin password**: at least 10 characters.
   - **Demo data**: answer `n` for the real clinic. Answer `y` only on a Mac you use to try the system.
4. macOS asks for the Mac's password once. This turns off sleep and makes the Mac start again after a
   power cut.

The first install takes 5 to 15 minutes. When it finishes, it shows the address, for example
`https://Clinic-Mac.local`.

## 3. Keep it running

- The installer makes Docker Desktop, and the clinic system with it, start when this Mac user signs in.
  Turn on automatic sign-in so the system also comes back on its own after a restart: System Settings →
  Users & Groups → "Automatically log in as". This option is not available while FileVault is on; in
  that case, someone has to sign in to the Mac after each restart.
- Give the Mac a fixed address in the router (a DHCP reservation). The installer shows the current
  address.
- Put the Mac on a UPS if possible.

## 4. Clinic PCs and Macs

Install the desktop app on each computer ([desktop.md](desktop.md)) and enter the server name. When the
app asks to trust the clinic certificate, compare its fingerprint with the one shown on the server Mac.
To see the server's fingerprint, run this in Terminal on the server Mac:

```bash
~/ClinicServer/clinic ca
```

## Everyday commands

Run these in Terminal on the server Mac:

| Command | What it does |
|---|---|
| `~/ClinicServer/clinic status` | Shows whether each part is running |
| `~/ClinicServer/clinic stop` / `start` | Stops or starts the clinic system |
| `~/ClinicServer/clinic logs api` | Shows recent messages (api, web, db, proxy, ops) |
| `~/ClinicServer/clinic reset-password USER` | Gives a user who forgot their password a temporary one |
| `~/ClinicServer/clinic ca` | Shows the certificate fingerprint |

## Updating

Download the newer `clinic-server-macos`, unzip it, and double-click **Install Clinic Server.command**
again. Your data, settings and backups are kept.

To start with a new, empty database, for example to clear the demo data, run this instead:

```bash
bash ClinicServer-macOS/macos/install.sh --new-database
```

Before the database is replaced, the old one and its patient files are saved in
`~/ClinicServer/old-<date>`, and the old backups are moved into `old-<date>` in the backup folder.
Nothing is deleted. You then choose a new admin password.

## Where things are

Everything is in `~/ClinicServer` (your home folder → ClinicServer):

- `.env`: settings and passwords. It is a hidden file, so press Cmd+Shift+. in Finder to see it.
  Keep it private.
- `backup.key`: encrypts every backup. **Print it and keep it in a safe.** Without it, the backups
  cannot be restored.
- `app/`: the installed version of the system.
- `install.log`: what each install or update did.

The database and patient files are stored inside Docker Desktop. Back them up with the backup drive
(automatic: every night at 02:00, plus continuous database changes), not by copying Docker's files.
