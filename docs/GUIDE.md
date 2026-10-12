# VLM Inventory Station Guide

Contents

1. [Try it in 5 minutes](#1-try-it-in-5-minutes)
2. [Using the station (everyone)](#2-using-the-station-everyone)
3. [Admin guide](#3-admin-guide)
4. [Settings (config.ini)](#4-settings-configini)
5. [Install on the station PC](#5-install-on-the-station-pc)
6. [Backups, exports, and logs](#6-backups-exports-and-logs)
7. [Troubleshooting](#7-troubleshooting)
8. [How the code works](#8-how-the-code-works)
9. [Building the catalog](#9-building-the-catalog)
10. [Before go-live](#10-before-go-live)

---

## 1. Try it in 5 minutes

You need Python 3.9 or newer with tkinter. The normal Windows installer from
python.org includes tkinter. Nothing else to install.

```
cd vlm-inventory-station
python app.py --seed
python app.py
```

`--seed` fills an empty database with 15 fake items and 2 fake users. Then:

1. Type `1002` and press Enter. You are "Test Operator".
2. Press **Check Out**. Type `drll` (on purpose). The drill shows up anyway. Press Enter to add it.
3. Type `gloves`, press Enter, then press **+ More** once. You now take 2 boxes.
4. Press **Not in the list? Add "Other"**, type `blue painter's tape`, and press **Add to cart**.
5. Press **Save check out**. Watch the Undo countdown. Let it run out. You are logged out.
6. Type `1001` (Test Admin). Press **Admin**. The Review tab shows the painter's tape line.

To start over, close the app and delete the `data` folder, then run `--seed` again.

Run the tests any time:

```
python -m unittest discover tests
```

---

## 2. Using the station (everyone)

### Log in

![Badge screen](screenshots/01-badge.png)

Tap your badge on the reader. The reader types your badge number and presses
Enter for you. No reader? Type the number and press Enter.

If you see **Badge not recognized**, ask an admin to enroll you.

### Choose what to do

![Home screen](screenshots/03-home.png)

- **Check Out**: you are taking items.
- **Check In**: you are returning items, or putting something new into the VLM.
- **Log out**: leave without doing anything.

The list under the buttons shows tools you still have out.

### Check out

![Check out](screenshots/04-check-out-cart.png)

1. Type part of the name. Results update as you type.
   - Typos are fine: `solderign` finds "Soldering station".
   - Every word must match: `drill cordless` narrows the list.
   - `tray:3` shows only tray 3. `cat:ppe` shows only that category.
2. Press **Enter** to add the top match, or tap a row and press **Add selected**.
3. Use **+ More** and **- Less** to change how many. **Remove** drops a line.
4. Press **Save check out**.

**My usual.** Once you have used the station for a while, a row of up to 6
buttons appears above the search box. They are the items you took most in the
last 30 days. One tap adds one to your cart.

![My usual](screenshots/18-my-usual.png)

A yellow row means the records show none left. You can still take it. If you
take more than the records show, the station asks you to confirm and an admin
recounts later.

### Item not in the list

![Other dialog](screenshots/05-other-dialog.png)

Press **Not in the list? Add "Other"**. Describe it in your own words and say
how many. Pressing Enter on a search with no results opens this box too.

**Did you mean?** While you type, the box shows catalog items that may be
what you mean. Tap one to add that item instead. That saves an admin from
matching it later. If none fit, press **Add to cart** as usual.

![Did you mean](screenshots/19-did-you-mean.png)

**Which tray?** is optional. If you know it (the VLM screen shows the tray
number), fill it in. It saves the admin a trip to find where the item went.

An admin matches it to the catalog later. Your words become search words, so
the next person who types them finds the item.

### Putting a new item into the VLM

Example: you put 6 water bottles in tray 4, and water bottles are not in the
catalog yet.

1. Tap **Check In**.
2. Search `water bottles`. Nothing is found, so press Enter.
3. Type `water bottles`, how many `6`, which tray `4`. Press **Add to cart**, then **Save**.

That is all. At the weekly review, an admin turns the line into a catalog item
(Water bottles, tray 4, 6 on hand). After that, everyone finds it by search.

### Check in

![Check in](screenshots/07-check-in.png)

Tools you have out are listed at the top. Tick what you are returning. To
return something else (for example unused gloves), search for it like a check
out.

Returning a tool for a coworker? Search for it and check it in. It comes off
your own name first, then off whoever has had it longest, so their name clears.

### Undo

![Confirmation](screenshots/20-confirm-done-first.png)

After you save, the station shows what it recorded. **Done** is the big
button. If something is wrong, press the small **Undo and fix** button within
10 seconds. Your cart comes back exactly as it was. Fix it and save again.
Press **Done** or wait, and you are logged out.

Undo never erases anything. It adds a record that reverses your save.

### Walking away

After 60 seconds with no tap or key press, the station logs you out. While
your cart has items, you get 2 minutes instead, so there is time to walk to the
VLM and back. 15 seconds before logout, a **Still there?** box counts down. Tap
**I'm still here** (or anywhere) to keep going. If you are logged out with
items in the cart, the badge screen says the cart was not saved.

![Still there](screenshots/22-idle-warning.png)

If the last person walked away without logging out, just tap your badge. The
station logs them out and logs you in. Their unsaved cart is dropped.

### Keyboard shortcut

In popups with a text box, Enter presses the main button (for example **Add
to cart**). Yes/No questions ignore Enter and need a tap. That is on purpose:
a badge reader presses Enter after the number, and a badge tap must never
answer someone else's question.

### Text too small?

Press **A+** in the top bar. **A-** makes it smaller.

---

## 3. Admin guide

Admins see an **Admin** button on the home screen. The number on it is how many
"Other" lines wait for review.

### Review tab (weekly)

![Review](screenshots/09-admin-review.png)

Each row is something a person typed under "Other". The Tray column shows the
tray they gave, if any.

The bold line at the top counts Other lines this week and last week. In the
first weeks it will be high. That is the catalog growing. When it stays at a
few lines a week, the catalog covers what people use, and there is no need to
catalog the rest of the shelves.

1. Tap a row. Its words fill the search box, and matching catalog items show below.
2. Pick the right item and press **Link to selected item**.
   - The line's quantity now counts against that item.
   - With **Add the typed words as search words** ticked, the person's words are added to the item. Next time, search finds it.
3. No matching item? Press **New item from this line**. The name and tray (if the person gave one) are filled in. Set the type and press **Create and link**.
   - There is no "On hand now" box here on purpose. The item starts with the quantity on the line (6 water bottles in, 6 on hand). A separate box would let the same 6 be counted twice.
   - For consumables that matter, do one Items > Count later to confirm the real number.
   - A line that **took** items (a check out) starts the new item below 0, for example -3. Do an Items > Count right away to enter what is in the tray.
4. Not inventory at all (a typo, a personal item)? Press **Dismiss**. It stays in History but changes no count.

### Items tab

![Items](screenshots/10-admin-items.png)

- **New item**: name, type, tray, category, search words, reorder level, and how many are on hand now.
  - **Returnable**: tools that come back (drill, multimeter). Tracked by who has them.
  - **Consumable**: things that get used up (gloves, solder). Tracked by count, with a low-stock email.
- **Edit**: change anything except the count.
- **Count**: enter what is physically in the tray. Use this for stocktakes and to fix wrong counts. Each count is recorded with what the records expected.
- **Who has it?**: people holding this item now.
- **Activate / Deactivate**: hide an item from search without losing its history.

Yellow rows are below their reorder level.

Why can't Edit change the count? So that every count change leaves a record.
Counts change only through check out, check in, undo, review, or Count.

### Who has what tab

Every returnable tool out right now, who has it, and when they last touched it.

### Users tab

![Users](screenshots/12-admin-users.png)

- **Enroll new user**: name, optional email, role, then click the Badge box and tap their badge.
- **Edit**: change name, email, role, or badge. Leave New badge blank to keep the old one.
- **Activate / Deactivate**: a deactivated badge stops working. History is kept.

The station refuses to remove or demote the last active admin, so nobody gets locked out.

Badge numbers are never shown in full. Only the last 2 digits appear.

### Low stock tab

Consumables below their reorder level. **Email this list now** resends the alert.

The automatic email goes out only when an item **crosses** below its level.
It does not repeat on every later check out. Restock it (Check In or Count) and
it can alert again next time.

### History tab

The last 300 records, newest first. Undo rows say "undo". Linked "Other" lines
show what was typed.

### System tab

Shows where the database, backups, and logs live. Buttons:

- **Run self-check**: same as `python app.py --check`.
- **Back up now**: copies the database right away.
- **Export CSV**: writes items and transactions to the exports folder for Excel.
- **Toggle full screen**.
- **Exit app**: the only way to close the station in full screen mode.

---

## 4. Settings (config.ini)

Copy `config.example.ini` to `config.ini` next to `app.py` and edit the copy.
Without a `config.ini`, defaults are used. `config.ini` is ignored by Git, so
real server names and addresses never get committed.

| Section | Key | Default | Meaning |
| --- | --- | --- | --- |
| `[paths]` | `database` | `data/station.db` | The one SQLite file |
| | `logs` | `logs` | Log folder |
| | `backups` | `backups` | Backup folder. Use a network share when IT provides one |
| | `backup_keep` | `14` | Backup copies to keep |
| | `exports` | `exports` | CSV export folder |
| `[email]` | `smtp_host` | blank | Internal SMTP relay. Blank turns email off (alerts go to the log) |
| | `smtp_port` | `25` | Relay port |
| | `from_addr` | blank | Sender address |
| | `to_addrs` | blank | Recipients, separated by `;` |
| `[station]` | `idle_timeout_seconds` | `60` | Auto logout (minimum 15) |
| | `idle_timeout_cart_seconds` | `120` | Auto logout while the cart has items (never less than the above) |
| | `idle_warning_seconds` | `15` | "Still there?" countdown before logout. 0 turns it off |
| | `undo_seconds` | `10` | Undo window (minimum 3) |
| | `fullscreen` | `no` | `yes` on the kiosk PC |
| | `font_size` | `14` | Starting text size (10 to 24) |

Relative paths are relative to the folder that holds `app.py`.

---

## 5. Install on the station PC

These steps need IT. See [Before go-live](#10-before-go-live) for the
approvals.

### 5.1 What IT installs

- **Python 3.12 or newer, for all users**, to `C:\Program Files\Python312`, with "Add to PATH" and the `py` launcher. (The Software Catalog's Python 3.9 package installs to the SYSTEM profile and is broken. 3.9 is also end of life.)
- A **station account** that signs in automatically.
- **Power settings**: never sleep, never turn off the disk.

### 5.2 Copy the program

1. Copy the project folder to `C:\VLM\vlm-inventory-station` (any local folder works).
2. Copy `config.example.ini` to `config.ini`. Set `fullscreen = yes`. Fill in `[email]` and `backups` once IT gives you the relay and share.
3. Open a Command Prompt in that folder and run:

   ```
   python app.py --check
   ```

   All lines should say `OK`. Email says `WARN` until it is set up. That is fine.

4. Do **not** run `--seed` on the real PC. Start with an empty database and enroll the first admin from the command line:

   ```
   python app.py --add-admin "Your Name"
   ```

   Tap your badge when asked (the number stays hidden) and press Enter. Then run `python app.py`, log in, and enroll everyone else from Admin > Users. (`--seed` refuses to run on a database that already has items or users, so demo badges never land in real data.)

### 5.3 Start at logon, restart on crash, back up nightly

`scripts/install_tasks.bat` creates two scheduled tasks. Run it once, as an
administrator, while signed in as the station account:

| Task | When | What |
| --- | --- | --- |
| VLM Station | At logon | Runs `scripts/station_loop.bat`, which starts the station and restarts it 5 seconds after a crash |
| VLM Station Backup | Daily, 2:00 AM | Runs `scripts/backup.bat` (`app.py --backup`) |

How the auto-restart works: `station_loop.bat` runs the app and checks its exit code.

- `0`: an admin pressed Exit app. The loop stops.
- `3`: the station is already running. The loop stops. (The app holds a lock file, `logs/station.lock`, so two copies can never run.)
- Anything else is a crash. The loop logs it to `logs/watchdog.log`, waits 5 seconds, and starts the app again.

If `pythonw` is not on PATH, edit the `set PYTHON=` line in
`station_loop.bat` and `backup.bat` to the full path.

### 5.4 Kiosk mode (optional, IT)

Windows **Assigned Access** can lock the station account to one app. That
setting belongs to IT. Until then, `fullscreen = yes` hides the taskbar, and
closing the window does nothing; only Admin > System > Exit app closes it.

### 5.5 Badge reader

Most USB badge readers act like a keyboard: they type the number and press
Enter. Plug it in and tap a badge into Notepad. If you see digits and the cursor
jumps a line, the station will work with no setup. If the reader adds a prefix
or no Enter, set it in the reader's own config tool.

Badge numbers are stored in the database (they must be, to log people in). They
are never written to the log file and never shown in full on screen. Check with
Security how badge numbers must be stored before go-live.

---

## 6. Backups, exports, and logs

- **Backups**: `backups/station-YYYYMMDD-HHMMSS.db`. Each one is a full, working copy of the database. The newest 14 are kept. To restore, close the station, copy a backup over `data/station.db`, and start the station.
- **Exports**: CSV files for Excel, from Admin > System > Export CSV or `python app.py --export exports`.
- **Logs**: `logs/station.log`. The file rolls over at 1 MB and keeps 5 old files. Logins, saves, undos, reviews, item and user changes, and errors all go here. Commands such as `--backup` write to `logs/commands.log` instead, so the nightly backup never fights the station over one file. `logs/watchdog.log` lists crashes and restarts. `logs/backup.log` holds the backup command's printed output.

Low-stock emails go out on a background thread, so a slow mail server never
freezes the screen. If the email fails, the save still counts and the error goes
to the log.

---

## 7. Troubleshooting

| Problem | Likely cause and fix |
| --- | --- |
| `python` is not recognized | Python is not on PATH. See 5.1. On the work laptop this needs the IT ticket. |
| `No module named tkinter` | Python was installed without Tcl/Tk. Reinstall with the "tcl/tk and IDLE" option ticked. |
| "The station is already running" | Another copy is open, maybe hidden. Close it, or sign out and back in. |
| Badge tap does nothing | Click the badge box once and tap again. Test the reader in Notepad (5.5). |
| Badge not recognized | The user is not enrolled, or was deactivated. Admin > Users. |
| Count looks wrong | Someone took items without saving, or typed them under Other and review is pending. Use Admin > Items > Count to fix it. The old value is kept in the record. |
| Nobody can log in as admin | Run `python app.py --add-admin "Name"` and tap a badge. |
| No low-stock email | Run `python app.py --check`. Check `[email]` in config.ini and `logs/station.log`. The relay may need IT to allow the PC. |
| "Something went wrong and was logged" | A bug. The station went back to the badge screen. Send the end of `logs/station.log` to whoever maintains the app. |
| "Still saving the last action" | A save was already running. Tap Save again. |
| "database is locked" in the log | Something else has the database open (for example a DB browser). Close it. |

---

## 8. How the code works

This section is for whoever maintains the app after December 2026.

### Three layers

```
Screens  (station/ui/)       what people see and tap
   |
Services (station/services.py)  the rules: what is allowed, what changes
   |
Database (station/db.py)     one SQLite file, schema, triggers
```

Each layer talks only to the one below. Screens never write SQL.

Why: the rules live in one place, so they are easy to test (204 tests run in
seconds with no window and no real database). A new front end, such as a web
page for supervisors, could reuse the services without touching the rules.

### The database protects itself

`db.py` creates four tables: `users`, `items`, `transactions`, `trays`.

- `transactions` is the full history. **Triggers** in the database refuse any DELETE, any INSERT that would overwrite an existing row, and any UPDATE except one: the review step taking a queued free-text line out of the queue (and linking it to an item). So even a bug in the app cannot rewrite history. Triggers are recreated on every start, so older databases get the current rules.
- An Other line can carry a `tray_number`. Catalog lines leave it empty, since the item already knows its tray. Databases from older versions get the column added on start (`_migrate()` in `db.py`).
- A badge number can never be saved as free text. If a badge is tapped into the wrong box, the station switches users instead (or refuses the line).
- Badge numbers are `UNIQUE`, so two people can never share one.
- Counts on `items` are a running total. History is the source of truth; Count fixes the total when reality and records differ.

### One save, one transaction

`services.py` runs every save inside `BEGIN IMMEDIATE ... COMMIT`.

- `BEGIN IMMEDIATE` takes the write lock **before** reading anything. The old Power App read a count, subtracted, and wrote it back. Two people saving at once could overwrite each other. Here counts change with `current_qty = current_qty + ?` inside the lock, so that cannot happen.
- If any line fails, the whole save rolls back. No half-saved carts.
- A second save that starts while one runs is **rejected** (`BusyError`), not queued. A queued save that fires late is worse than asking the person to tap again. The screen also disables Save the moment you press it.

### Undo writes, never deletes

`undo()` writes an opposite record for each line, linked with `reverses_id`.
The original stays. That is what makes the history trustworthy.

### Who has a tool

"Who has what" is worked out by replaying the history in order. A check in
comes off the returner's own hold first, then off whoever has held the item
longest. An undone save and its undo cancel out.

### Low stock fires on the crossing

`_apply()` changes a count and checks whether a consumable went from "at or
above its minimum" to "below it" in this one change. Only then does it report
low stock. So 12 people taking gloves below the line send 1 email, not 12.

### Search

`search.py` keeps the whole catalog in memory and searches on every keystroke.
A few hundred items take well under a millisecond.

- Every typed word must match.
- Short words (under 4 letters) must match exactly. Words of 4 to 7 letters may have 1 typo. 8 or more letters may have 2. A typo is one wrong, missing, extra, or swapped letter (an "edit distance").
- A typed word can match the start of a longer word: `solder` finds `soldering`.
- Exact matches rank above typo matches.

`search_any()` is a looser version for the review queue: it ranks items by how
many of the typed words they match.

### Screens

- `ui/core.py`: the window, fonts, idle timer, and popups. Any key or tap restarts the idle timer (`bind_all`). Popups are drawn by the app, not Windows message boxes, so the idle logout can close them. A Windows box would stay open for the next person.
- `ui/screens.py`: badge, home, cart (shared by check out and check in), confirmation.
- `ui/admin.py`: the admin tabs.
- `ui/widgets.py`: table, search box, and the form popup.

If a screen hits an unexpected error, `core.py` logs it and returns to the badge
screen, so the station stays usable.

### Tests

| File | Covers |
| --- | --- |
| `tests/test_search.py` | typo rules, filters, ranking |
| `tests/test_services.py` | counts, triggers, undo, review, low stock, busy guard, users, backup, export |
| `tests/test_notify.py` | email text, SMTP failure, background thread |
| `tests/test_app.py` | every command, config parsing, single-instance lock |
| `tests/test_ui.py` | drives the real screens: login, check out, Other, undo, check in, admin review and count, idle logout |

`scripts/capture_screenshots.py` regenerates the pictures in this guide. It
needs Pillow, which the station itself does not use.

### Python 3.9 compatibility

The work laptop may only have 3.9 until IT delivers 3.12. The code avoids
3.10+ features: no `X | None` types, no `match`, `Optional[...]` from `typing`
instead.

---

## 9. Building the catalog

Do not catalog every shelf before go-live. That is the barcode project again.

1. Seed the 30 to 50 most-used items with their trays. Ask a few heavy users what they grab most, and check whether the old SharePoint Items list is usable. About 2 hours.
2. Count the seeded consumables once.
3. Go live. Expect many Other lines in weeks 1 and 2. That is how the rest of the catalog gets built, with the names people actually use.
4. Review weekly (10 to 15 minutes). Give every new item a tray.
5. Optional: when a tray is up anyway and you have a few minutes, add what is on it.
6. Watch the "Other lines" number on the Review tab. When it stays low, you are done.

## 10. Before go-live

This prototype runs on fake data. Do not load real part data, real badge
numbers, or put it on a floor PC until these are done:

| Item | Owner |
| --- | --- |
| Software approval for an internal tool on a floor PC | IT, Cybersecurity |
| Confirm GitHub use is allowed (repo is private; no real data in it) | Manager |
| Python 3.12+ for all users | IT ticket |
| Badge reader model and how badge numbers may be stored | Security, Facilities |
| Station PC, auto-login account, no sleep | IT |
| SMTP relay host and port; who gets low-stock email | IT, supervisors |
| Network share for backups | IT |
| Assigned Access kiosk mode | IT |
| Owner after December 2026 | Manager |

Then:

1. Pilot on the station PC with fake data for a week. Watch `logs/station.log`.
2. Build the real seed catalog: the 30 to 50 most-used items. (Check whether the old SharePoint Items list is usable.)
3. Start with an empty database, add the real items, enroll real users.
4. Do the first weekly review. Expect many "Other" lines in week one. That is how the catalog grows.
