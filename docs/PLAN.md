# Implementation Plan: VLM Inventory Station prototype

Goal: a working prototype on fake data, plus a guide. Built from `docs/HANDOFF.md`.

Rules for every task:
- Python 3.9 compatible. Standard library only.
- Screens -> Services -> Database. Screens never write SQL.
- Write the test first, watch it fail, then make it pass.
- Fake data only. Never commit `config.ini`, `data/`, `logs/`, `backups/`.

## Task 1. Verify the handoff code
- Recreate files from the handoff. Run `python -m unittest discover tests`.
- Done when: 12/12 search tests pass.

## Task 2. Service tests (`tests/test_services.py`)
Cover what the handoff lists, plus gaps found in review:
- Check out lowers counts, check in raises them. One save = one batch.
- Transactions table rejects DELETE and any UPDATE except review linking.
- Undo writes reversing rows, restores counts, works once, only for the owner.
- Review: linking applies qty, adds keywords, removes from queue. Reversed lines cannot be linked.
- Low-stock email fires once, on the crossing only. Count can also cause a crossing.
- Busy guard rejects a second save while one runs.
- `items_out` and `who_has` follow check outs, check ins, and undo.
- Validation: bad kind, negative min, blank name, unknown fields.
- Users: duplicate badge rejected, edit user, cannot remove the last active admin.

Service gaps to fix (found reading `services.py`):
1. `update_item` does not validate kind, name, or min_qty.
2. `enroll_user` crashes if email is None.
3. `count_item` never fires a low-stock alert.
4. `resolve_review` can link a line that was already undone.
5. Email sends block the screen for up to 10 s if the relay is slow. Send on a background thread.
6. No way to edit a user or change a role. No guard against removing the last admin.
7. No history view or CSV export for supervisors.

## Task 3. Entry point and project files
- `app.py`: `--config`, `--check`, `--backup`, `--seed`, `--export DIR`, `--version`. Rotating log in `logs/`. Otherwise launch the UI.
- `config.example.ini`, `.gitignore`, `README.md`.
- Tests: `tests/test_app.py` runs each command against a temp config.

## Task 4. Screens (`station/ui/`)
- `core.py`: main window, screen switching, fonts, idle timeout through `bind_all`.
- `screens.py`: Idle (badge), Home (action choice), Cart (check out and check in), Confirm (Undo countdown).
- `admin.py`: tabs for Review, Items, Users, Low stock, History. Modal dialogs for item and user edits.
- Smoke test drives every screen with the real service on an in-memory database.

## Task 5. Hardening and guide
- `docs/GUIDE.md`: user guide, admin guide, install, Task Scheduler auto-start and restart, nightly backup, troubleshooting.
- `scripts/`: launcher and scheduled task XML templates.
- Independent code review by a subagent. Fix findings.

## Task 6. Publish
- Private GitHub repo. Push. Confirm no real data in history.
