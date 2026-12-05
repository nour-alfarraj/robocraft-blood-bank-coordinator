-- Smart Blood Bank Coordinator - synthetic schema
-- All data in this database is synthetic. No real personal data.

CREATE TABLE IF NOT EXISTS hospitals (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    min_stock_threshold INTEGER NOT NULL DEFAULT 10
);

CREATE TABLE IF NOT EXISTS blood_units (
    id INTEGER PRIMARY KEY,
    hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
    blood_type TEXT NOT NULL,
    expiry_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'available' -- available | reserved | used | expired
);

CREATE TABLE IF NOT EXISTS usage_log (
    id INTEGER PRIMARY KEY,
    hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
    blood_type TEXT NOT NULL,
    log_date TEXT NOT NULL,
    units_used INTEGER NOT NULL
);

-- Donors are fully synthetic: numeric id + blood type + region + last donation date only.
-- No name, no phone, no real identity, per the competition's data policy.
CREATE TABLE IF NOT EXISTS donors (
    id INTEGER PRIMARY KEY,
    blood_type TEXT NOT NULL,
    region TEXT NOT NULL,
    last_donation_date TEXT NOT NULL
);

-- Full donation history per donor (still just donor_id + date, no identity fields).
-- This is what lets the system tell a regular/periodic donor apart from a one-time
-- donor, instead of only knowing each donor's single most recent donation date.
CREATE TABLE IF NOT EXISTS donor_donations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    donor_id INTEGER NOT NULL REFERENCES donors(id),
    donation_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
    blood_type TEXT NOT NULL,
    units_needed INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_approval', -- pending_approval | approved | rejected | modified | executed
    plan_json TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    decided_by TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER REFERENCES requests(id),
    event TEXT NOT NULL,
    payload_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER REFERENCES requests(id),
    channel TEXT NOT NULL,
    recipient TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);
