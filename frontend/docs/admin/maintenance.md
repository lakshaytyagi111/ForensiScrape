# Backup, updates and servers

## Backup (Windows setup)

1. Stop the app with Ctrl+C or `stop.cmd`.
2. In the `backend` folder, copy `.local\data`, `.local\db-root-password.txt` and `.env` to a safe place.

To restore, stop the app and put all three back. Keep them together: the data cannot be opened without the passwords.
The copy holds everything, including private chats, so protect it.

## Update

1. Stop the app and make a backup.
2. Get the new code: run `git pull` in the project folder. If you downloaded a ZIP file, unpack the new one into the same folder and
   replace the files. Your data, `.local` and `.env`, is not part of the ZIP file.
3. Run `start.cmd`. It installs new packages and updates the database by itself.

The setup replaces its Tor when the project names a newer one. It never replaces the database program.

## Move an older installation

Older versions had two folders, `DRK-WB-ANLYSR` and `DRK-WB-ANLYSR-FRNT-ND`. These steps copy your data into the new project folder. The
old folder stays as it is, so you can go back. Never run both at the same time.

1. **Stop the old app.** Press Ctrl+C in its window. If the window is gone, the app still runs without it. Stop its database properly first:
   open PowerShell in the folder `DRK-WB-ANLYSR` and run

   ```powershell
   .local\mariadb\bin\mariadb-admin.exe --no-defaults -h 127.0.0.1 -P 3307 -u root -p shutdown
   ```

   It asks for the password in `.local\db-root-password.txt`. Then restart Windows, which ends the other parts.
2. **Check that it stopped.** This must print nothing. Do not go on while it does, because copying a running database damages the copy:

   ```powershell
   Get-NetTCPConnection -State Listen -LocalPort 3307, 5000, 5173, 9050 -ErrorAction SilentlyContinue
   ```

3. **Make a backup** of `.local\data`, `.local\db-root-password.txt` and `.env` from `DRK-WB-ANLYSR`, best on another drive.
4. **Get the new project**, but do not start it yet. Its `backend` folder must have no `.env` and no `.local\data`. If you started it
   already, run `stop.cmd` and move these two and `.local\db-root-password.txt` away.
5. **Copy the data and the database program.** Change the first two lines to your folders:

   ```powershell
   $old = 'C:\Projects\DRK-WB-ANLYSR'
   $new = 'C:\ForensiScrape\backend'
   robocopy "$old\.local\data" "$new\.local\data" /E
   robocopy "$old\.local\mariadb" "$new\.local\mariadb" /E
   Copy-Item "$old\.local\db-root-password.txt" "$new\.local\"
   Copy-Item "$old\.env" "$new\.env"
   ```

   `FAILED` must be 0 in both tables that robocopy prints. The program is copied too, because an older one may not open the data
   of a newer one. If you had your own Tor settings, also copy `.local\tor\torrc`.
6. **Run `start.cmd`** in the new folder. It installs what is missing and keeps your data and passwords. Log in and check your cases and scrapes.

**To go back**, run `stop.cmd` in the new folder and start the old app as before. It has everything up to step 1, but nothing you added in the new
one. Keep the old folder until you are sure. It holds private data, so delete it and unneeded backups afterwards.

## Remove data

Chats, cases and watches can be deleted in the app. **Saved pages, accounts and the request log cannot**: there is no function
for it, and nothing is deleted after a certain time. Someone with access to the database has to do it.

To start again with nothing, stop the app, make a backup if you need one, and delete `.local\data`,
`.local\db-root-password.txt` and `.env` in the `backend` folder, always all three. Then run `start.cmd` again. **This removes all accounts and saved pages.**

## Run it on a server

The files for this are in both folders (`Dockerfile`), but this way of running it **has not been tested yet**. Check at least that:

- the site is served over HTTPS and `FLASK_ENV` is `production`
- `TRUSTED_PROXIES` is the number of web servers in front of the backend
- the ports of the database, Tor, Ollama and the backend cannot be reached from the internet
- you decided who may register: **anyone who can open the site can create an account**
- your name and contact are on the policy pages, see [Settings](settings.md)

Do not use `npm run dev` for a public site.
