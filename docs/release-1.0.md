# Vertica 1.0 (فيرتيكا ١٫٠)

The first official release. Everything from the earlier test versions is included; this page lists
what changed in the 1.0 round of checks.

## Signing in

- Mistakes are forgotten after the lockout period (15 minutes by default). Two typos a day no
  longer add up over the week until the account locks.
- The last two tries before a lock say how many are left. A locked account says until when, and that
  the admin can unlock it now in Settings → Users.
- A switched-off account says so, instead of "wrong password".
- Five wrong PINs at the lock screen switch off only the PIN for a while. The screen moves to the
  password, which still works.
- Warnings when Caps Lock is on or the keyboard is in Arabic while typing a password or username.
- Arabic digits (١٢٣) are accepted in PINs, ID numbers, the VAT number and the CR number.
- "Forgot your password?" on the sign-in page explains how the admin resets it on the server
  (Windows: Start menu → Reset a password; Mac: `~/ClinicServer/clinic reset-password <username>`).

## First day

- The admin's home page shows **Before you start** until the clinic's name and phone, the VAT
  number, the doctors, priced services, staff accounts and the first backup are in place.
- The clinic details check the VAT number (15 digits, starting and ending with 3) and the CR number
  (10 digits) while typing.

## Money

- A payment, money on account, a refund or a credit note sent twice (a second click after the
  network dropped) is recorded once.
- After three months of activity the books, VAT and patient balances match the invoices to the
  halala (checked by an automatic test).
- Invoice numbers start again at 000001 on 1 January.

## Backups and the server

- An unplugged backup drive is reported on the admin's warning banner ("The backup drive is not
  connected") instead of filling the server's own disk, and clears itself when the drive is back.
- Mac: installing again after the ClinicServer folder was deleted keeps the old data in an
  `old-<date>` folder instead of failing.
- No false "standby server disconnected" alarm on a clinic with one server.

## Everywhere

- Wrong or mistyped input (a date in the year 9999, a negative number, an empty form) gets a clear
  message, never "something went wrong". An automatic test sends bad input to every part of the
  server.
- Every role (admin, manager, reception, doctor, accountant) opens every page and tab in its menu
  without an error (automatic test).
- The manager's audit log can filter by person.
- WhatsApp reminders are for the next clinic day (skipping Friday and other closed days).
- The keyboard shortcuts show ⌘ on a Mac.

## Updating

- **Windows server:** run the new installer over the old one; the data is kept.
- **Mac server:** run `Install Clinic Server.command` from the new download; the data is kept.
- **Desktop app:** install the new version on each PC over the old one; the server address and
  printers are kept. (Automatic updates from the server need signed update files, see
  `docs/desktop.md`; they are not set up yet.)
