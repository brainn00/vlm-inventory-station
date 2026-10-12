import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path

from station import db, seed
from station.services import BusyError, CartLine, InventoryService, ValidationError


class FakeNotifier:
    def __init__(self):
        self.batches = []

    def send_low_stock(self, items):
        self.batches.append([i["name"] for i in items])
        return True


class ServiceTestCase(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        seed.load(self.conn)
        self.notifier = FakeNotifier()
        self.svc = InventoryService(self.conn, self.notifier)
        self.admin = self.svc.user_by_badge("1001")["id"]
        self.op = self.svc.user_by_badge("1002")["id"]

    def item(self, name):
        return self.conn.execute("SELECT * FROM items WHERE name = ?", (name,)).fetchone()

    def qty(self, name):
        return self.item(name)["current_qty"]


class CheckOutInTest(ServiceTestCase):
    def test_check_out_lowers_count(self):
        drill = self.item("Drill, cordless 20V")
        self.svc.check_out(self.op, [CartLine(qty=2, item_id=drill["id"])])
        self.assertEqual(self.qty("Drill, cordless 20V"), 1)

    def test_check_in_raises_count(self):
        wipes = self.item("Isopropyl wipes")
        self.svc.check_in(self.op, [CartLine(qty=5, item_id=wipes["id"])])
        self.assertEqual(self.qty("Isopropyl wipes"), 45)

    def test_one_save_is_one_batch(self):
        a, b = self.item("Heat gun"), self.item("Flux pen")
        r = self.svc.check_out(self.op, [CartLine(1, a["id"]), CartLine(2, b["id"])])
        batches = {row[0] for row in self.conn.execute(
            "SELECT batch_id FROM transactions WHERE id IN (?, ?)", r.transaction_ids)}
        self.assertEqual(batches, {r.batch_id})

    def test_empty_cart_rejected(self):
        with self.assertRaises(ValidationError):
            self.svc.check_out(self.op, [])
        with self.assertRaises(ValidationError):
            self.svc.check_out(self.op, [CartLine(qty=0, item_id=1)])

    def test_negative_qty_rejected(self):
        with self.assertRaises(ValidationError):
            self.svc.check_out(self.op, [CartLine(qty=-1, item_id=1)])

    def test_free_text_line_needs_review_and_leaves_counts(self):
        before = [r["current_qty"] for r in self.svc.list_items()]
        self.svc.check_out(self.op, [CartLine(qty=1, free_text="green tape")])
        after = [r["current_qty"] for r in self.svc.list_items()]
        self.assertEqual(before, after)
        queue = self.svc.review_queue()
        self.assertEqual([q["free_text"] for q in queue], ["green tape"])
        self.assertEqual(queue[0]["user_name"], "Test Operator")

    def test_blank_free_text_rejected(self):
        with self.assertRaises(ValidationError):
            self.svc.check_out(self.op, [CartLine(qty=1, free_text="   ")])

    def test_unknown_item_rolls_back_whole_batch(self):
        heat = self.item("Heat gun")
        with self.assertRaises(ValidationError):
            self.svc.check_out(self.op, [CartLine(1, heat["id"]), CartLine(1, 9999)])
        self.assertEqual(self.qty("Heat gun"), 2)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], 0)

    def test_catalog_refreshes_after_save(self):
        heat = self.item("Heat gun")
        self.svc.search("heat")
        self.svc.check_out(self.op, [CartLine(1, heat["id"])])
        self.assertEqual(self.svc.search("heat")[0]["current_qty"], 1)


class AppendOnlyTest(ServiceTestCase):
    def setUp(self):
        super().setUp()
        heat = self.item("Heat gun")
        self.receipt = self.svc.check_out(self.op, [CartLine(1, heat["id"])])
        self.tid = self.receipt.transaction_ids[0]

    def test_delete_blocked(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("DELETE FROM transactions WHERE id = ?", (self.tid,))

    def test_update_of_linked_row_blocked(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE transactions SET qty = 99 WHERE id = ?", (self.tid,))

    def test_update_of_free_text_row_other_fields_blocked(self):
        r = self.svc.check_out(self.op, [CartLine(qty=1, free_text="mystery")])
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE transactions SET qty = 5 WHERE id = ?", (r.transaction_ids[0],))


class UndoTest(ServiceTestCase):
    def test_undo_restores_counts_and_keeps_rows(self):
        heat, flux = self.item("Heat gun"), self.item("Flux pen")
        r = self.svc.check_out(self.op, [CartLine(1, heat["id"]), CartLine(3, flux["id"])])
        self.svc.undo(r.batch_id, self.op)
        self.assertEqual(self.qty("Heat gun"), 2)
        self.assertEqual(self.qty("Flux pen"), 20)
        rows = self.conn.execute("SELECT * FROM transactions ORDER BY id").fetchall()
        self.assertEqual(len(rows), 4)
        self.assertEqual([r_["action"] for r_ in rows[2:]], ["check_in", "check_in"])
        self.assertEqual({r_["reverses_id"] for r_ in rows[2:]}, set(r.transaction_ids))

    def test_undo_twice_rejected(self):
        heat = self.item("Heat gun")
        r = self.svc.check_out(self.op, [CartLine(1, heat["id"])])
        self.svc.undo(r.batch_id, self.op)
        with self.assertRaises(ValidationError):
            self.svc.undo(r.batch_id, self.op)

    def test_only_owner_can_undo(self):
        heat = self.item("Heat gun")
        r = self.svc.check_out(self.op, [CartLine(1, heat["id"])])
        with self.assertRaises(ValidationError):
            self.svc.undo(r.batch_id, self.admin)
        self.assertEqual(self.qty("Heat gun"), 1)

    def test_undone_free_text_leaves_review_queue(self):
        r = self.svc.check_out(self.op, [CartLine(qty=1, free_text="mystery")])
        self.svc.undo(r.batch_id, self.op)
        self.assertEqual(self.svc.review_queue(), [])

    def test_undo_check_in(self):
        wipes = self.item("Isopropyl wipes")
        r = self.svc.check_in(self.op, [CartLine(4, wipes["id"])])
        self.svc.undo(r.batch_id, self.op)
        self.assertEqual(self.qty("Isopropyl wipes"), 40)


class ReviewTest(ServiceTestCase):
    def test_link_applies_qty_and_keywords(self):
        tape = self.item("Kapton tape, 1 in")
        r = self.svc.check_out(self.op, [CartLine(qty=2, free_text="Orange high temp tape")])
        self.svc.resolve_review(r.transaction_ids[0], tape["id"])
        self.assertEqual(self.qty("Kapton tape, 1 in"), 13)
        self.assertEqual(self.item("Kapton tape, 1 in")["keywords"], "polyimide orange high temp")
        self.assertEqual(self.svc.review_queue(), [])
        self.assertEqual([i["id"] for i in self.svc.search("orange")], [tape["id"]])

    def test_link_without_keywords(self):
        tape = self.item("Kapton tape, 1 in")
        r = self.svc.check_out(self.op, [CartLine(qty=1, free_text="orange tape")])
        self.svc.resolve_review(r.transaction_ids[0], tape["id"], add_keywords=False)
        self.assertEqual(self.item("Kapton tape, 1 in")["keywords"], "polyimide")

    def test_link_twice_rejected(self):
        tape = self.item("Kapton tape, 1 in")
        r = self.svc.check_out(self.op, [CartLine(qty=1, free_text="orange tape")])
        self.svc.resolve_review(r.transaction_ids[0], tape["id"])
        with self.assertRaises(ValidationError):
            self.svc.resolve_review(r.transaction_ids[0], tape["id"])

    def test_cannot_link_undone_line(self):
        tape = self.item("Kapton tape, 1 in")
        r = self.svc.check_out(self.op, [CartLine(qty=1, free_text="orange tape")])
        self.svc.undo(r.batch_id, self.op)
        with self.assertRaises(ValidationError):
            self.svc.resolve_review(r.transaction_ids[0], tape["id"])
        self.assertEqual(self.qty("Kapton tape, 1 in"), 15)

    def test_link_check_in_line_adds(self):
        tape = self.item("Kapton tape, 1 in")
        r = self.svc.check_in(self.op, [CartLine(qty=3, free_text="orange tape")])
        self.svc.resolve_review(r.transaction_ids[0], tape["id"])
        self.assertEqual(self.qty("Kapton tape, 1 in"), 18)

    def test_dismiss_review(self):
        r = self.svc.check_out(self.op, [CartLine(qty=1, free_text="a coffee")])
        self.svc.dismiss_review(r.transaction_ids[0])
        self.assertEqual(self.svc.review_queue(), [])


class LowStockTest(ServiceTestCase):
    def test_fires_once_on_crossing(self):
        solder = self.item("Solder, 63/37 rosin core")   # 12 on hand, min 4
        self.svc.check_out(self.op, [CartLine(8, solder["id"])])    # 4 left, not below
        self.assertEqual(self.notifier.batches, [])
        self.svc.check_out(self.op, [CartLine(1, solder["id"])])    # 3: crossed
        self.assertEqual(self.notifier.batches, [["Solder, 63/37 rosin core"]])
        self.svc.check_out(self.op, [CartLine(1, solder["id"])])    # 2: already below
        self.assertEqual(len(self.notifier.batches), 1)

    def test_refills_then_fires_again(self):
        solder = self.item("Solder, 63/37 rosin core")
        self.svc.check_out(self.op, [CartLine(9, solder["id"])])
        self.svc.check_in(self.op, [CartLine(10, solder["id"])])
        self.svc.check_out(self.op, [CartLine(10, solder["id"])])
        self.assertEqual(len(self.notifier.batches), 2)

    def test_returnables_never_fire(self):
        drill = self.item("Drill, cordless 20V")
        self.svc.check_out(self.op, [CartLine(3, drill["id"])])
        self.assertEqual(self.notifier.batches, [])

    def test_one_email_per_save(self):
        solder, flux = self.item("Solder, 63/37 rosin core"), self.item("Flux pen")
        self.svc.check_out(self.op, [CartLine(9, solder["id"]), CartLine(15, flux["id"])])
        self.assertEqual(self.notifier.batches, [["Solder, 63/37 rosin core", "Flux pen"]])

    def test_low_stock_list(self):
        solder = self.item("Solder, 63/37 rosin core")
        self.svc.check_out(self.op, [CartLine(9, solder["id"])])
        self.assertEqual([i["name"] for i in self.svc.low_stock()], ["Solder, 63/37 rosin core"])

    def test_count_can_cross(self):
        solder = self.item("Solder, 63/37 rosin core")
        self.svc.count_item(solder["id"], 1, self.admin)
        self.assertEqual(self.qty("Solder, 63/37 rosin core"), 1)
        self.assertEqual(self.notifier.batches, [["Solder, 63/37 rosin core"]])
        row = self.conn.execute("SELECT * FROM transactions WHERE action = 'count'").fetchone()
        self.assertEqual((row["qty"], row["note"]), (1, "expected 12"))

    def test_notifier_failure_does_not_break_save(self):
        class Broken:
            def send_low_stock(self, items):
                raise RuntimeError("relay down")
        svc = InventoryService(self.conn, Broken())
        solder = self.item("Solder, 63/37 rosin core")
        with self.assertLogs("station.services", "ERROR"):
            svc.check_out(self.op, [CartLine(9, solder["id"])])
        self.assertEqual(self.qty("Solder, 63/37 rosin core"), 3)


class BusyGuardTest(ServiceTestCase):
    def test_second_save_rejected_while_first_runs(self):
        heat = self.item("Heat gun")
        # Hold the save lock, as a save in progress would.
        self.svc._lock.acquire()
        try:
            with self.assertRaises(BusyError):
                self.svc.check_out(self.op, [CartLine(1, heat["id"])])
        finally:
            self.svc._lock.release()
        self.assertEqual(self.qty("Heat gun"), 2)
        self.svc.check_out(self.op, [CartLine(1, heat["id"])])   # free again
        self.assertEqual(self.qty("Heat gun"), 1)


class ItemsOutTest(ServiceTestCase):
    def test_items_out_and_who_has(self):
        drill, gloves = self.item("Drill, cordless 20V"), self.item("Nitrile gloves, size L (box)")
        self.svc.check_out(self.op, [CartLine(2, drill["id"]), CartLine(1, gloves["id"])])
        out = self.svc.items_out(self.op)
        self.assertEqual([(i["name"], i["out_qty"]) for i in out], [("Drill, cordless 20V", 2)])
        self.assertEqual([(w["name"], w["out_qty"]) for w in self.svc.who_has(drill["id"])],
                         [("Test Operator", 2)])
        self.svc.check_in(self.op, [CartLine(1, drill["id"])])
        self.assertEqual(self.svc.items_out(self.op)[0]["out_qty"], 1)
        self.svc.check_in(self.op, [CartLine(1, drill["id"])])
        self.assertEqual(self.svc.items_out(self.op), [])
        self.assertEqual(self.svc.who_has(drill["id"]), [])

    def test_undo_clears_items_out(self):
        drill = self.item("Drill, cordless 20V")
        r = self.svc.check_out(self.op, [CartLine(1, drill["id"])])
        self.svc.undo(r.batch_id, self.op)
        self.assertEqual(self.svc.items_out(self.op), [])

    def test_all_items_out(self):
        drill = self.item("Drill, cordless 20V")
        self.svc.check_out(self.op, [CartLine(1, drill["id"])])
        self.svc.check_out(self.admin, [CartLine(1, drill["id"])])
        rows = self.svc.all_items_out()
        self.assertEqual({(r["user_name"], r["item_name"], r["out_qty"]) for r in rows},
                         {("Test Operator", "Drill, cordless 20V", 1),
                          ("Test Admin", "Drill, cordless 20V", 1)})


class ItemTest(ServiceTestCase):
    def test_create_and_search(self):
        new_id = self.svc.create_item("Hex key set", "returnable", tray_number=2, keywords="allen")
        self.assertEqual([i["id"] for i in self.svc.search("allen")], [new_id])

    def test_create_validation(self):
        with self.assertRaises(ValidationError):
            self.svc.create_item("", "returnable")
        with self.assertRaises(ValidationError):
            self.svc.create_item("X", "gadget")
        with self.assertRaises(ValidationError):
            self.svc.create_item("X", "consumable", min_qty=-1)

    def test_update_validation(self):
        heat = self.item("Heat gun")
        with self.assertRaises(ValidationError):
            self.svc.update_item(heat["id"], current_qty=50)
        with self.assertRaises(ValidationError):
            self.svc.update_item(heat["id"], kind="gadget")
        with self.assertRaises(ValidationError):
            self.svc.update_item(heat["id"], name="  ")
        with self.assertRaises(ValidationError):
            self.svc.update_item(heat["id"], min_qty=-2)

    def test_update_and_deactivate(self):
        heat = self.item("Heat gun")
        self.svc.update_item(heat["id"], name="Heat gun, 1500 W", tray_number=3)
        self.assertEqual(self.svc.search("1500")[0]["tray_number"], 3)
        self.svc.update_item(heat["id"], active=0)
        self.assertEqual(self.svc.search("heat gun"), [])
        self.assertEqual(len(self.svc.list_items(include_inactive=True)), len(seed.ITEMS))

    def test_count_negative_rejected(self):
        with self.assertRaises(ValidationError):
            self.svc.count_item(self.item("Heat gun")["id"], -1, self.admin)


class UserTest(ServiceTestCase):
    def test_enroll_and_lookup(self):
        uid = self.svc.enroll_user(" 2001 ", "New Person", None)
        self.assertEqual(self.svc.user_by_badge("2001")["id"], uid)

    def test_duplicate_badge_rejected(self):
        with self.assertRaises(ValidationError):
            self.svc.enroll_user("1001", "Someone")

    def test_inactive_user_cannot_log_in(self):
        self.svc.set_user_active(self.op, False)
        self.assertIsNone(self.svc.user_by_badge("1002"))

    def test_update_user(self):
        self.svc.update_user(self.op, name="Op Two", email="op@example.com", role="admin")
        row = self.svc.user_by_badge("1002")
        self.assertEqual((row["name"], row["email"], row["role"]), ("Op Two", "op@example.com", "admin"))

    def test_cannot_remove_last_admin(self):
        with self.assertRaises(ValidationError):
            self.svc.set_user_active(self.admin, False)
        with self.assertRaises(ValidationError):
            self.svc.update_user(self.admin, role="operator")
        self.svc.update_user(self.op, role="admin")
        self.svc.set_user_active(self.admin, False)   # now allowed

    def test_change_badge(self):
        self.svc.update_user(self.op, badge_id="3003")
        self.assertIsNone(self.svc.user_by_badge("1002"))
        self.assertEqual(self.svc.user_by_badge("3003")["id"], self.op)
        with self.assertRaises(ValidationError):
            self.svc.update_user(self.op, badge_id="1001")


class OperationsTest(ServiceTestCase):
    def test_history_newest_first(self):
        heat = self.item("Heat gun")
        self.svc.check_out(self.op, [CartLine(1, heat["id"])])
        self.svc.check_out(self.op, [CartLine(qty=1, free_text="mystery")])
        hist = self.svc.history(limit=10)
        self.assertEqual([h["item_label"] for h in hist], ["mystery", "Heat gun"])
        self.assertEqual(hist[0]["user_name"], "Test Operator")

    def test_backup_and_prune(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("station-20200101-000000.db", "station-20200102-000000.db"):
                (Path(d) / name).write_text("old")
            target = self.svc.backup(d, keep=2)
            files = sorted(p.name for p in Path(d).glob("station-*.db"))
            self.assertEqual(len(files), 2)
            self.assertIn(target.name, files)
            check = sqlite3.connect(str(target))
            self.assertEqual(check.execute("SELECT COUNT(*) FROM items").fetchone()[0], len(seed.ITEMS))
            check.close()

    def test_export_csv(self):
        heat = self.item("Heat gun")
        self.svc.check_out(self.op, [CartLine(1, heat["id"])])
        with tempfile.TemporaryDirectory() as d:
            paths = self.svc.export_csv(d)
            with open(paths["items"], newline="", encoding="utf-8") as f:
                items = list(csv.DictReader(f))
            with open(paths["transactions"], newline="", encoding="utf-8") as f:
                txns = list(csv.DictReader(f))
        self.assertEqual(len(items), len(seed.ITEMS))
        self.assertEqual(txns[0]["item"], "Heat gun")
        self.assertEqual(txns[0]["user"], "Test Operator")

    def test_seed_is_idempotent(self):
        self.assertFalse(seed.load(self.conn))


if __name__ == "__main__":
    unittest.main()


class ReviewFindingsTest(ServiceTestCase):
    """Regression tests for the independent code review."""

    def drill(self):
        return self.item("Drill, cordless 20V")["id"]

    def test_returning_someone_elses_tool_clears_their_hold(self):
        self.svc.check_out(self.op, [CartLine(1, self.drill())])
        self.svc.check_in(self.admin, [CartLine(1, self.drill())])
        self.assertEqual(self.svc.items_out(self.op), [])
        self.assertEqual(self.svc.items_out(self.admin), [])
        self.assertEqual(self.svc.who_has(self.drill()), [])
        self.assertEqual(self.svc.all_items_out(), [])

    def test_undo_of_return_for_someone_else_restores_hold(self):
        self.svc.check_out(self.op, [CartLine(1, self.drill())])
        r = self.svc.check_in(self.admin, [CartLine(1, self.drill())])
        self.svc.undo(r.batch_id, self.admin)
        self.assertEqual([(w["name"], w["out_qty"]) for w in self.svc.who_has(self.drill())],
                         [("Test Operator", 1)])

    def test_own_return_comes_off_own_hold_first(self):
        self.svc.check_out(self.op, [CartLine(1, self.drill())])
        self.svc.check_out(self.admin, [CartLine(1, self.drill())])
        self.svc.check_in(self.admin, [CartLine(1, self.drill())])
        self.assertEqual([w["name"] for w in self.svc.who_has(self.drill())], ["Test Operator"])

    def test_who_has_ignores_consumables(self):
        gloves = self.item("Nitrile gloves, size L (box)")["id"]
        self.svc.check_out(self.op, [CartLine(1, gloves)])
        self.assertEqual(self.svc.who_has(gloves), [])

    def test_badge_number_rejected_as_free_text(self):
        with self.assertRaises(ValidationError):
            self.svc.check_out(self.op, [CartLine(1, free_text=" 1001 ")])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0], 0)

    def test_locked_database_becomes_busy_error(self):
        import sqlite3 as s3
        import tempfile
        from pathlib import Path
        d = tempfile.mkdtemp()
        path = Path(d) / "t.db"
        a = db.connect(path)
        seed.load(a)
        b = s3.connect(str(path), isolation_level=None)
        a.execute("PRAGMA busy_timeout = 50")
        svc = InventoryService(a)
        b.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaises(BusyError):
                svc.check_out(1, [CartLine(1, 1)])
        finally:
            b.execute("ROLLBACK")
            b.close()
        svc.check_out(1, [CartLine(1, 1)])     # works again, no stuck transaction
        a.close()

    def test_failed_commit_leaves_no_open_transaction(self):
        class Boom(Exception):
            pass
        heat = self.item("Heat gun")["id"]

        original = self.svc._apply

        def broken(item_id, delta):
            original(item_id, delta)
            self.conn.execute("ROLLBACK")      # SQLite rolled back on its own
            raise Boom()

        self.svc._apply = broken
        with self.assertRaises(Boom):
            self.svc.check_out(self.op, [CartLine(1, heat)])
        self.svc._apply = original
        self.assertFalse(self.conn.in_transaction)
        self.svc.check_out(self.op, [CartLine(1, heat)])
        self.assertEqual(self.qty("Heat gun"), 1)


class TriggerHolesTest(ServiceTestCase):
    def setUp(self):
        super().setUp()
        r = self.svc.check_out(self.op, [CartLine(qty=1, free_text="mystery")])
        self.tid = r.transaction_ids[0]

    def test_insert_or_replace_blocked(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT OR REPLACE INTO transactions (id, batch_id, user_id, free_text, action, qty)"
                " VALUES (?, 'x', ?, 'forged', 'check_in', 99)", (self.tid, self.op))

    def test_renumber_blocked(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE transactions SET id = 999 WHERE id = ?", (self.tid,))

    def test_requeue_blocked(self):
        self.svc.dismiss_review(self.tid)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE transactions SET needs_review = 1 WHERE id = ?", (self.tid,))

    def test_undo_row_cannot_be_linked(self):
        r = self.svc.check_out(self.op, [CartLine(qty=1, free_text="other")])
        self.svc.undo(r.batch_id, self.op)
        undo_id = self.conn.execute("SELECT id FROM transactions WHERE reverses_id = ?",
                                    (r.transaction_ids[0],)).fetchone()[0]
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE transactions SET item_id = 1 WHERE id = ?", (undo_id,))

    def test_review_paths_still_work(self):
        self.svc.resolve_review(self.tid, self.item("Flux pen")["id"])
        self.assertEqual(self.svc.review_queue(), [])

    def test_old_database_gets_new_triggers(self):
        import tempfile
        from pathlib import Path
        path = Path(tempfile.mkdtemp()) / "old.db"
        c = db.connect(path)
        c.execute("DROP TRIGGER txn_no_replace")
        c.close()
        c = db.connect(path)
        names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
        c.close()
        self.assertIn("txn_no_replace", names)


class TrayOnOtherLinesTest(ServiceTestCase):
    """Other lines can say which tray, so review knows where the item went."""

    def test_tray_saved_on_free_text_line(self):
        r = self.svc.check_in(self.op, [CartLine(6, free_text="water bottles", tray_number=4)])
        q = self.svc.review_queue()
        self.assertEqual((q[0]["free_text"], q[0]["tray_number"]), ("water bottles", 4))
        self.assertEqual(q[0]["id"], r.transaction_ids[0])

    def test_tray_optional(self):
        self.svc.check_in(self.op, [CartLine(1, free_text="mystery")])
        self.assertIsNone(self.svc.review_queue()[0]["tray_number"])

    def test_bad_tray_rejected(self):
        for bad in (0, -3):
            with self.assertRaises(ValidationError):
                self.svc.check_in(self.op, [CartLine(1, free_text="x", tray_number=bad)])

    def test_tray_ignored_on_catalog_lines(self):
        heat = self.item("Heat gun")["id"]
        r = self.svc.check_out(self.op, [CartLine(1, heat, tray_number=9)])
        row = self.conn.execute("SELECT tray_number FROM transactions WHERE id = ?",
                                (r.transaction_ids[0],)).fetchone()
        self.assertIsNone(row["tray_number"])

    def test_create_from_review_line_starts_at_line_qty(self):
        r = self.svc.check_in(self.op, [CartLine(6, free_text="water bottles", tray_number=4)])
        new_id = self.svc.create_item_from_review(
            r.transaction_ids[0], name="Water bottles", kind="consumable", tray_number=4)
        item = self.conn.execute("SELECT * FROM items WHERE id = ?", (new_id,)).fetchone()
        self.assertEqual((item["current_qty"], item["tray_number"]), (6, 4))
        self.assertEqual(self.svc.review_queue(), [])
        self.assertEqual([i["id"] for i in self.svc.search("water")], [new_id])

    def test_create_from_review_is_all_or_nothing(self):
        r = self.svc.check_in(self.op, [CartLine(6, free_text="water bottles")])
        n = len(self.svc.list_items(include_inactive=True))
        with self.assertRaises(ValidationError):
            self.svc.create_item_from_review(r.transaction_ids[0], name="", kind="consumable")
        self.assertEqual(len(self.svc.list_items(include_inactive=True)), n)
        self.svc.dismiss_review(r.transaction_ids[0])
        with self.assertRaises(ValidationError):
            self.svc.create_item_from_review(r.transaction_ids[0], name="X", kind="consumable")
        self.assertEqual(len(self.svc.list_items(include_inactive=True)), n)

    def test_tray_column_is_append_only(self):
        r = self.svc.check_in(self.op, [CartLine(1, free_text="x", tray_number=4)])
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE transactions SET tray_number = 5 WHERE id = ?",
                              (r.transaction_ids[0],))

    def test_old_database_gets_tray_column(self):
        import tempfile
        from pathlib import Path
        path = Path(tempfile.mkdtemp()) / "old.db"
        c = sqlite3.connect(str(path))
        c.executescript(db.SCHEMA.replace("    tray_number  INTEGER,\n", ""))
        c.close()
        c = db.connect(path)
        cols = [r[1] for r in c.execute("PRAGMA table_info(transactions)")]
        c.close()
        self.assertIn("tray_number", cols)

    def test_create_from_review_rejects_bad_tray(self):
        r = self.svc.check_in(self.op, [CartLine(6, free_text="water bottles")])
        n = len(self.svc.list_items(include_inactive=True))
        for bad in (0, -2, "four"):
            with self.assertRaises(ValidationError):
                self.svc.create_item_from_review(
                    r.transaction_ids[0], name="Water bottles", kind="consumable", tray_number=bad)
        self.assertEqual(len(self.svc.list_items(include_inactive=True)), n)
        self.assertEqual(len(self.svc.review_queue()), 1)

    def test_items_reject_bad_tray(self):
        heat = self.item("Heat gun")["id"]
        with self.assertRaises(ValidationError):
            self.svc.create_item("Hex key set", "returnable", tray_number=0)
        with self.assertRaises(ValidationError):
            self.svc.update_item(heat, tray_number=-1)
        self.svc.update_item(heat, tray_number=None)
        self.assertIsNone(self.item("Heat gun")["tray_number"])

    def test_undo_row_keeps_tray(self):
        r = self.svc.check_in(self.op, [CartLine(6, free_text="water bottles", tray_number=4)])
        self.svc.undo(r.batch_id, self.op)
        row = self.conn.execute("SELECT tray_number FROM transactions WHERE reverses_id = ?",
                                (r.transaction_ids[0],)).fetchone()
        self.assertEqual(row["tray_number"], 4)

    def test_export_csv_includes_line_tray(self):
        self.svc.check_in(self.op, [CartLine(6, free_text="water bottles", tray_number=4)])
        with tempfile.TemporaryDirectory() as d:
            paths = self.svc.export_csv(d)
            with open(paths["transactions"], newline="", encoding="utf-8") as f:
                txns = list(csv.DictReader(f))
        self.assertEqual(txns[-1]["tray"], "4")


class OtherLineTrendTest(ServiceTestCase):
    def test_counts_this_week_and_last_week(self):
        heat = self.item("Heat gun")["id"]
        rows = [
            (0, None), (1, "a"), (2, "b"),        # this week: 3 lines, 2 Other
            (8, "c"), (9, None), (10, None),      # last week: 3 lines, 1 Other
            (20, "old"),                          # older: ignored
        ]
        for days, text in rows:
            self.conn.execute(
                "INSERT INTO transactions (created_at, batch_id, user_id, item_id, free_text,"
                " action, qty, needs_review) VALUES (datetime('now', 'localtime', ?), 'b', ?, ?, ?,"
                " 'check_in', 1, ?)",
                (f"-{days} days", self.op, None if text else heat, text, 1 if text else 0))
        t = self.svc.other_line_trend()
        self.assertEqual((t["this_week_other"], t["this_week_total"]), (2, 3))
        self.assertEqual((t["last_week_other"], t["last_week_total"]), (1, 3))

    def test_linked_other_line_still_counts_as_other(self):
        r = self.svc.check_in(self.op, [CartLine(2, free_text="orange tape")])
        self.svc.resolve_review(r.transaction_ids[0], self.item("Kapton tape, 1 in")["id"])
        t = self.svc.other_line_trend()
        self.assertEqual((t["this_week_other"], t["this_week_total"]), (1, 1))

    def test_undo_and_counts_excluded(self):
        r = self.svc.check_out(self.op, [CartLine(1, free_text="oops")])
        self.svc.undo(r.batch_id, self.op)
        self.svc.count_item(self.item("Heat gun")["id"], 2, self.admin)
        t = self.svc.other_line_trend()
        self.assertEqual((t["this_week_other"], t["this_week_total"]), (0, 0))
