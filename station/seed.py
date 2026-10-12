"""Fake demo data for testing. Never load real part data from this file."""

TRAYS = [
    (1, "Power tools"),
    (2, "Hand tools"),
    (3, "Soldering and electronics"),
    (4, "Shop consumables"),
    (5, "PPE"),
]

ITEMS = [
    # name, kind, tray, category, keywords, qty, min
    ("Drill, cordless 20V", "returnable", 1, "Power tools", "dewalt", 3, 0),
    ("Impact driver, cordless", "returnable", 1, "Power tools", "", 2, 0),
    ("Heat gun", "returnable", 1, "Power tools", "", 2, 0),
    ("Ionizing fan", "returnable", 1, "ESD", "ionizer blower", 2, 0),
    ("Torque wrench, 3/8 in", "returnable", 2, "Hand tools", "", 4, 0),
    ("Calipers, digital 6 in", "returnable", 2, "Measuring", "", 5, 0),
    ("Multimeter", "returnable", 3, "Electronics", "dmm fluke", 4, 0),
    ("Soldering station", "returnable", 3, "Electronics", "iron", 3, 0),
    ("Solder, 63/37 rosin core", "consumable", 3, "Electronics", "", 12, 4),
    ("Flux pen", "consumable", 3, "Electronics", "", 20, 6),
    ("Isopropyl wipes", "consumable", 4, "Shop consumables", "ipa alcohol", 40, 10),
    ("Kapton tape, 1 in", "consumable", 4, "Shop consumables", "polyimide", 15, 5),
    ("Zip ties, 8 in (bag)", "consumable", 4, "Shop consumables", "cable ties", 25, 8),
    ("Nitrile gloves, size L (box)", "consumable", 5, "PPE", "", 10, 3),
    ("Safety glasses", "consumable", 5, "PPE", "eye protection", 30, 10),
]

USERS = [
    # badge, name, email, role
    ("1001", "Test Admin", "", "admin"),
    ("1002", "Test Operator", "", "operator"),
]


def load(conn):
    """Insert demo data into an empty database. Returns False if any items
    or users exist, so demo badges never land in a real database."""
    if (conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
            or conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]):
        return False
    conn.execute("BEGIN")
    conn.executemany("INSERT OR IGNORE INTO trays VALUES (?, ?)", TRAYS)
    conn.executemany(
        "INSERT INTO items (name, kind, tray_number, category, keywords, current_qty, min_qty)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        ITEMS,
    )
    conn.executemany(
        "INSERT OR IGNORE INTO users (badge_id, name, email, role) VALUES (?, ?, ?, ?)", USERS
    )
    conn.execute("COMMIT")
    return True
