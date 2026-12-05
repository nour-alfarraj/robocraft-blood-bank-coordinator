"""
Generates a fully synthetic SQLite database for the Smart Blood Bank Coordinator demo.

Fixed random seed -> reproducible on any machine (satisfies the judging requirement
that the system must run from instructions alone, not just on one team member's PC).

Run:
    python data/generate_data.py [--out data/bloodbank.db] [--scenario normal]

Scenarios:
    normal          - some hospitals low on some types, surplus exists elsewhere
    acute_shortage  - O- critically low everywhere, no surplus, donors needed
    missing_data    - a hospital has no usage_log rows (tests graceful failure)
"""
import argparse
import os
import random
import sqlite3
from datetime import date, timedelta

BLOOD_TYPES = ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"]

# Multiple hospitals per major city (roughly population-weighted: Amman > Zarqa/Irbid > Aqaba),
# with real nearby coordinates -- so "surplus transfer" realistically favors a hospital a few
# kilometres away in the same city over one in a different governorate entirely.
HOSPITALS = [
    ("Amman North Hospital", "Amman", 31.9800, 35.8950),
    ("Amman East Hospital", "Amman", 31.9450, 35.9450),
    ("Amman General Hospital", "Amman", 31.9539, 35.9106),
    ("Zarqa General Hospital", "Zarqa", 32.0728, 36.0876),
    ("Zarqa East Hospital", "Zarqa", 32.0900, 36.1050),
    ("Irbid General Hospital", "Irbid", 32.5556, 35.8500),
    ("Irbid North Hospital", "Irbid", 32.5750, 35.8450),
    ("Aqaba General Hospital", "Aqaba", 29.5267, 35.0078),
]
REGIONS = sorted(set(city for _, city, _, _ in HOSPITALS))


def build_schema(conn):
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(schema_path, "r", encoding="utf-8") as f:
        conn.executescript(f.read())


def seed_hospitals(conn):
    rows = []
    for i, (name, city, lat, lon) in enumerate(HOSPITALS, start=1):
        rows.append((i, name, city, lat, lon, random.randint(8, 15)))
    conn.executemany(
        "INSERT INTO hospitals (id, name, city, lat, lon, min_stock_threshold) VALUES (?,?,?,?,?,?)",
        rows,
    )


def seed_units(conn, scenario, hospital_ids):
    today = date.today()
    unit_id = 1
    rows = []
    for hid in hospital_ids:
        for bt in BLOOD_TYPES:
            if scenario == "acute_shortage" and bt == "O-":
                count = random.randint(0, 2)
            elif scenario == "missing_data" and hid == hospital_ids[-1]:
                count = random.randint(0, 2)  # low stock + (below) no usage history at all
            else:
                count = random.randint(5, 40)
            for _ in range(count):
                shelf_days = random.randint(1, 42)
                expiry = today + timedelta(days=shelf_days)
                rows.append((unit_id, hid, bt, expiry.isoformat(), "available"))
                unit_id += 1
    conn.executemany(
        "INSERT INTO blood_units (id, hospital_id, blood_type, expiry_date, status) VALUES (?,?,?,?,?)",
        rows,
    )


def seed_usage(conn, scenario, hospital_ids):
    today = date.today()
    rows = []
    row_id = 1
    for hid in hospital_ids:
        if scenario == "missing_data" and hid == hospital_ids[-1]:
            continue  # this hospital has no usage history at all
        for d in range(90):
            log_date = today - timedelta(days=d)
            for bt in BLOOD_TYPES:
                base = 3 if bt in ("O+", "A+") else 1
                used = max(0, int(random.gauss(base, 1.2)))
                if used:
                    rows.append((row_id, hid, bt, log_date.isoformat(), used))
                    row_id += 1
    conn.executemany(
        "INSERT INTO usage_log (id, hospital_id, blood_type, log_date, units_used) VALUES (?,?,?,?,?)",
        rows,
    )


# Jordan's minimum legal gap between whole-blood donations is ~90 days. A donor who
# has donated at roughly that cadence several times in a row is a real "periodic
# donor" -- a meaningfully more reliable source than someone who gave blood once two
# years ago. ~40% of the synthetic pool is modeled this way; the rest donate once or
# twice at irregular, unpredictable intervals (far more realistic than every donor
# looking equally reliable).
REGULAR_DONOR_FRACTION = 0.4
REGULAR_DONATION_INTERVAL_DAYS = (85, 110)
REGULAR_DONOR_MIN_HISTORY = 3


def seed_donors(conn, count=300):
    today = date.today()
    donor_rows = []
    donation_rows = []
    donation_id = 1

    for i in range(1, count + 1):
        bt = random.choice(BLOOD_TYPES)
        region = random.choice(REGIONS)

        if random.random() < REGULAR_DONOR_FRACTION:
            # Regular donor: build a history of evenly-spaced donations, most recent
            # one 10-400 days ago, walking backwards at the real ~90-day legal cadence.
            last_donation = today - timedelta(days=random.randint(10, 400))
            history = [last_donation]
            for _ in range(random.randint(REGULAR_DONOR_MIN_HISTORY - 1, 5)):
                gap = random.randint(*REGULAR_DONATION_INTERVAL_DAYS)
                history.append(history[-1] - timedelta(days=gap))
        else:
            # Occasional donor: one or two donations, no consistent cadence at all.
            last_donation = today - timedelta(days=random.randint(10, 400))
            history = [last_donation]
            if random.random() < 0.3:
                history.append(last_donation - timedelta(days=random.randint(120, 600)))

        donor_rows.append((i, bt, region, last_donation.isoformat()))
        for d in history:
            donation_rows.append((donation_id, i, d.isoformat()))
            donation_id += 1

    conn.executemany(
        "INSERT INTO donors (id, blood_type, region, last_donation_date) VALUES (?,?,?,?)",
        donor_rows,
    )
    conn.executemany(
        "INSERT INTO donor_donations (id, donor_id, donation_date) VALUES (?,?,?)",
        donation_rows,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "bloodbank.db"))
    parser.add_argument(
        "--scenario", default="normal", choices=["normal", "acute_shortage", "missing_data"]
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    random.seed(args.seed)

    if os.path.exists(args.out):
        os.remove(args.out)

    conn = sqlite3.connect(args.out)
    build_schema(conn)
    seed_hospitals(conn)
    hospital_ids = list(range(1, len(HOSPITALS) + 1))
    seed_units(conn, args.scenario, hospital_ids)
    seed_usage(conn, args.scenario, hospital_ids)
    seed_donors(conn)
    conn.commit()
    conn.close()
    print(f"Generated {args.out} with scenario='{args.scenario}', seed={args.seed}")


if __name__ == "__main__":
    main()
