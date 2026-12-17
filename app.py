
import os
import io
import csv
import sqlite3
import shutil
import tempfile
import zipfile
import uuid
from pathlib import Path
from contextlib import contextmanager
from datetime import date, datetime

import pandas as pd
import streamlit as st


# ============================================================
# MEDIFACT CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="MediFact | Healthcare Management",
    page_icon="✚",
    layout="wide",
    initial_sidebar_state="expanded",
)

APP_NAME = "MediFact"
APP_VERSION = "4.0"

APP_DIR = Path(__file__).resolve().parent
DB_PATH = Path(
    os.getenv("MEDIFACT_DB_PATH", str(APP_DIR / "medifact.db"))
)

# Create the database directory if it does not already exist.
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

NOW = lambda: datetime.now().isoformat(timespec="seconds")
NEW_ID = lambda prefix: f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


# ============================================================
# THEME
# ============================================================

if "theme" not in st.session_state:
    st.session_state.theme = "Dark"

theme = st.session_state.theme

if theme == "Dark":
    BG = "#0E1117"
    PANEL = "#171B24"
    CARD = "#1C2330"
    TEXT = "#F0F2F6"
    MUTED = "#AAB3C2"
    BORDER = "#303846"
    ACCENT = "#55A6FF"
else:
    BG = "#F4F7FB"
    PANEL = "#FFFFFF"
    CARD = "#FFFFFF"
    TEXT = "#172033"
    MUTED = "#64748B"
    BORDER = "#DCE3ED"
    ACCENT = "#1769AA"

st.markdown(
    f"""
    <style>
    .stApp {{
        background: {BG};
        color: {TEXT};
    }}

    [data-testid="stSidebar"] {{
        background: {PANEL};
        border-right: 1px solid {BORDER};
    }}

    [data-testid="stHeader"] {{
        background: {BG};
    }}

    h1, h2, h3, h4, p, label {{
        color: {TEXT};
    }}

    .muted {{
        color: {MUTED};
        font-size: 0.88rem;
    }}

    .metric-card {{
        background: {CARD};
        border: 1px solid {BORDER};
        border-radius: 13px;
        padding: 18px;
        min-height: 112px;
    }}

    .metric-label {{
        color: {MUTED};
        font-size: 0.88rem;
    }}

    .metric-value {{
        color: {TEXT};
        font-size: 1.8rem;
        font-weight: 700;
        margin-top: 7px;
    }}

    .section-card {{
        background: {CARD};
        border: 1px solid {BORDER};
        border-radius: 12px;
        padding: 16px;
        margin-bottom: 12px;
    }}

    .app-footer {{
        border-top: 1px solid {BORDER};
        margin-top: 35px;
        padding-top: 15px;
        color: {MUTED};
        font-size: 0.8rem;
    }}

    div[data-testid="stMetric"] {{
        background: {CARD};
        border: 1px solid {BORDER};
        border-radius: 12px;
        padding: 15px;
    }}

    .stButton > button {{
        border-radius: 8px;
        font-weight: 600;
    }}

    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# DATABASE CONNECTION
# ============================================================

@contextmanager
def get_connection():
    """
    Open a SQLite connection, enable foreign keys,
    commit on success and roll back on failure.
    """
    conn = sqlite3.connect(
        str(DB_PATH),
        timeout=30,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def table_exists(conn, table_name):
    result = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table' AND name = ?
        """,
        (table_name,),
    ).fetchone()

    return result is not None


# ============================================================
# DATABASE INITIALIZATION
# ============================================================

def initialize_database():
    """
    Creates medifact.db automatically if it does not exist.
    Creates all MediFact tables and indexes.
    No existing database or manual migration is required.
    """

    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS patients (
                patient_id TEXT PRIMARY KEY,
                full_name TEXT NOT NULL,
                date_of_birth TEXT,
                gender TEXT,
                blood_group TEXT,
                phone TEXT,
                email TEXT,
                allergies TEXT,
                medical_conditions TEXT,
                notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS prescriptions (
                prescription_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                prescription_date TEXT,
                prescriber TEXT,
                source TEXT,
                original_text TEXT,
                attachment_reference TEXT,
                status TEXT NOT NULL DEFAULT 'recorded',
                notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
                    ON DELETE RESTRICT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS medications (
                medication_id TEXT PRIMARY KEY,
                prescription_id TEXT NOT NULL,
                medicine_name TEXT NOT NULL,
                strength_text TEXT,
                dose_text TEXT,
                route TEXT,
                frequency TEXT,
                duration_text TEXT,
                start_date TEXT,
                end_date TEXT,
                instructions TEXT,
                verification_status TEXT NOT NULL DEFAULT 'unverified',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,

                FOREIGN KEY (prescription_id)
                    REFERENCES prescriptions(prescription_id)
                    ON DELETE RESTRICT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS dose_events (
                dose_event_id TEXT PRIMARY KEY,
                medication_id TEXT NOT NULL,
                scheduled_at TEXT,
                recorded_at TEXT NOT NULL,
                status TEXT NOT NULL
                    CHECK (
                        status IN (
                            'taken',
                            'skipped',
                            'missed',
                            'not recorded'
                        )
                    ),
                notes TEXT,

                FOREIGN KEY (medication_id)
                    REFERENCES medications(medication_id)
                    ON DELETE RESTRICT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS history_events (
                event_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                event_date TEXT NOT NULL,
                event_type TEXT NOT NULL,
                description TEXT NOT NULL,
                source TEXT,
                created_at TEXT NOT NULL,

                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
                    ON DELETE RESTRICT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS safety_flags (
                flag_id TEXT PRIMARY KEY,
                patient_id TEXT NOT NULL,
                prescription_id TEXT,
                medication_id TEXT,
                rule_id TEXT NOT NULL,
                severity TEXT NOT NULL,
                explanation TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'review required',
                created_at TEXT NOT NULL,
                reviewed_by TEXT,
                reviewed_at TEXT,

                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (prescription_id)
                    REFERENCES prescriptions(prescription_id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (medication_id)
                    REFERENCES medications(medication_id)
                    ON DELETE RESTRICT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT,
                details TEXT,
                created_at TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS app_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        # Indexes for common searches and relationships.
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_patients_name
            ON patients(full_name)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_prescriptions_patient
            ON prescriptions(patient_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_medications_prescription
            ON medications(prescription_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_dose_events_medication
            ON dose_events(medication_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_history_patient_date
            ON history_events(patient_id, event_date)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_safety_patient
            ON safety_flags(patient_id)
        """)

        conn.execute("""
            INSERT INTO app_metadata (key, value)
            VALUES ('schema_version', '1')
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """)

        conn.execute("""
            INSERT INTO app_metadata (key, value)
            VALUES ('app_version', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """, (APP_VERSION,))


# IMPORTANT:
# This call creates the database file and tables before the UI loads.
try:
    initialize_database()
except Exception as exc:
    st.error("MediFact could not initialize its database.")
    st.exception(exc)
    st.stop()


# ============================================================
# DATABASE HELPERS
# ============================================================

def execute(sql, params=()):
    with get_connection() as conn:
        cursor = conn.execute(sql, params)
        return cursor.lastrowid


def fetch_one(sql, params=()):
    with get_connection() as conn:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None


def fetch_all(sql, params=()):
    with get_connection() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def dataframe(sql, params=()):
    with get_connection() as conn:
        return pd.read_sql_query(sql, conn, params=params)


def log_action(action, entity_type, entity_id=None, details=None):
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO audit_log (
                action, entity_type, entity_id, details, created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                action,
                entity_type,
                entity_id,
                details,
                NOW(),
            ),
        )


def clear_data_state():
    st.cache_data.clear()


def patient_options():
    patients = fetch_all("""
        SELECT patient_id, full_name
        FROM patients
        ORDER BY full_name
    """)

    return {
        f"{p['full_name']} ({p['patient_id']})": p["patient_id"]
        for p in patients
    }


def prescription_options():
    rows = fetch_all("""
        SELECT
            pr.prescription_id,
            pr.prescription_date,
            p.full_name,
            pr.prescriber
        FROM prescriptions pr
        JOIN patients p ON p.patient_id = pr.patient_id
        ORDER BY pr.created_at DESC
    """)

    return {
        (
            f"{r['full_name']} | "
            f"{r['prescription_date'] or 'Undated'} | "
            f"{r['prescriber'] or 'Prescriber not recorded'} | "
            f"{r['prescription_id']}"
        ): r["prescription_id"]
        for r in rows
    }


def medication_options():
    rows = fetch_all("""
        SELECT
            m.medication_id,
            m.medicine_name,
            p.full_name,
            pr.prescription_id
        FROM medications m
        JOIN prescriptions pr
            ON pr.prescription_id = m.prescription_id
        JOIN patients p
            ON p.patient_id = pr.patient_id
        ORDER BY m.created_at DESC
    """)

    return {
        (
            f"{r['full_name']} | {r['medicine_name']} | "
            f"{r['medication_id']}"
        ): r["medication_id"]
        for r in rows
    }


def calculate_age(dob):
    if not dob:
        return "Not recorded"

    try:
        birth = date.fromisoformat(dob)
        today = date.today()
        age = today.year - birth.year

        if (today.month, today.day) < (birth.month, birth.day):
            age -= 1

        return age
    except (ValueError, TypeError):
        return "Unknown"


def format_date(value):
    if not value:
        return "Not recorded"

    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(value)


def show_metric(label, value, caption=""):
    st.markdown(
        f"""
        <div class="metric-card">
            <div class="metric-label">{label}</div>
            <div class="metric-value">{value}</div>
            <div class="muted">{caption}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def patient_name(patient_id):
    result = fetch_one(
        "SELECT full_name FROM patients WHERE patient_id = ?",
        (patient_id,),
    )
    return result["full_name"] if result else "Unknown patient"


# ============================================================
# SIDEBAR / NAVIGATION
# ============================================================

with st.sidebar:
    st.markdown("# ✚ MediFact")
    st.caption("Healthcare Information Management")

    st.divider()

    st.markdown("### Appearance")

    theme_choice = st.selectbox(
        "Interface theme",
        ["Dark", "Light"],
        index=0 if st.session_state.theme == "Dark" else 1,
        label_visibility="collapsed",
    )

    if theme_choice != st.session_state.theme:
        st.session_state.theme = theme_choice
        st.rerun()

    st.divider()

    page = st.radio(
        "Navigation",
        [
            "Dashboard",
            "Patient Directory",
            "Register Patient",
            "Prescriptions",
            "Medication Tracking",
            "Medical History",
            "Safety Review",
            "Data Management",
        ],
        label_visibility="collapsed",
    )

    st.divider()

    st.caption(f"Version {APP_VERSION}")
    st.caption("Prototype environment")


# ============================================================
# DASHBOARD
# ============================================================

def render_dashboard():

    st.title("Dashboard")
    st.caption("Overview of the MediFact information system.")

    patients_count = fetch_one(
        "SELECT COUNT(*) AS total FROM patients"
    )["total"]

    prescriptions_count = fetch_one(
        "SELECT COUNT(*) AS total FROM prescriptions"
    )["total"]

    medications_count = fetch_one(
        "SELECT COUNT(*) AS total FROM medications"
    )["total"]

    flags_count = fetch_one("""
        SELECT COUNT(*) AS total
        FROM safety_flags
        WHERE status = 'review required'
    """)["total"]

    c1, c2, c3, c4 = st.columns(4)

    with c1:
        show_metric("Patients", patients_count, "Registered profiles")

    with c2:
        show_metric(
            "Prescriptions",
            prescriptions_count,
            "Recorded prescriptions",
        )

    with c3:
        show_metric(
            "Medicines",
            medications_count,
            "Recorded medication entries",
        )

    with c4:
        show_metric(
            "Review flags",
            flags_count,
            "Require review",
        )

    st.divider()

    left, right = st.columns([1.4, 1])

    with left:
        st.subheader("Recently registered patients")

        recent = dataframe("""
            SELECT
                patient_id AS 'Patient ID',
                full_name AS 'Patient Name',
                date_of_birth AS 'Date of Birth',
                phone AS 'Phone',
                created_at AS 'Registered'
            FROM patients
            ORDER BY created_at DESC
            LIMIT 8
        """)

        if recent.empty:
            st.info("No patients have been registered yet.")
        else:
            st.dataframe(
                recent,
                use_container_width=True,
                hide_index=True,
            )

    with right:
        st.subheader("Recent activity")

        activity = dataframe("""
            SELECT
                action AS Action,
                entity_type AS Type,
                details AS Details,
                created_at AS Time
            FROM audit_log
            ORDER BY log_id DESC
            LIMIT 8
        """)

        if activity.empty:
            st.info("No activity recorded yet.")
        else:
            st.dataframe(
                activity,
                use_container_width=True,
                hide_index=True,
            )

    st.divider()

    st.subheader("Database status")

    st.success(
        f"Database initialized successfully: `{DB_PATH.name}`"
    )

    st.caption(f"Database location: {DB_PATH}")


# ============================================================
# PATIENT DIRECTORY
# ============================================================

def render_patient_directory():

    st.title("Patient Directory")
    st.caption("Search, review and update patient profiles.")

    search = st.text_input(
        "Search by patient name, ID or phone number",
        placeholder="Enter a name, patient ID or phone number",
    )

    if search.strip():
        term = f"%{search.strip()}%"

        patients = dataframe("""
            SELECT
                patient_id AS 'Patient ID',
                full_name AS 'Full Name',
                date_of_birth AS 'Date of Birth',
                gender AS 'Gender',
                phone AS 'Phone',
                blood_group AS 'Blood Group'
            FROM patients
            WHERE full_name LIKE ?
               OR patient_id LIKE ?
               OR phone LIKE ?
            ORDER BY full_name
        """, (term, term, term))
    else:
        patients = dataframe("""
            SELECT
                patient_id AS 'Patient ID',
                full_name AS 'Full Name',
                date_of_birth AS 'Date of Birth',
                gender AS 'Gender',
                phone AS 'Phone',
                blood_group AS 'Blood Group'
            FROM patients
            ORDER BY full_name
        """)

    st.dataframe(
        patients,
        use_container_width=True,
        hide_index=True,
    )

    if patients.empty:
        st.info("No matching patient records found.")
        return

    st.divider()
    st.subheader("Patient profile")

    options = patient_options()

    selected_label = st.selectbox(
        "Select a patient",
        list(options.keys()),
    )

    selected_id = options[selected_label]

    p = fetch_one(
        "SELECT * FROM patients WHERE patient_id = ?",
        (selected_id,),
    )

    if not p:
        st.error("Patient record not found.")
        return

    a, b, c = st.columns(3)

    a.metric("Patient ID", p["patient_id"])
    b.metric("Age", calculate_age(p["date_of_birth"]))
    c.metric("Blood group", p["blood_group"] or "Not recorded")

    st.markdown(f"### {p['full_name']}")

    details_left, details_right = st.columns(2)

    with details_left:
        st.write("**Date of birth:**", p["date_of_birth"] or "Not recorded")
        st.write("**Gender:**", p["gender"] or "Not recorded")
        st.write("**Phone:**", p["phone"] or "Not recorded")
        st.write("**Email:**", p["email"] or "Not recorded")

    with details_right:
        st.write("**Blood group:**", p["blood_group"] or "Not recorded")
        st.write("**Allergies:**", p["allergies"] or "Not recorded")
        st.write(
            "**Medical conditions:**",
            p["medical_conditions"] or "Not recorded",
        )
        st.write("**Notes:**", p["notes"] or "None recorded")

    st.divider()

    with st.expander("Edit patient information"):
        with st.form("edit_patient_form"):

            name = st.text_input(
                "Full name",
                value=p["full_name"],
            )

            dob = st.date_input(
                "Date of birth",
                value=(
                    date.fromisoformat(p["date_of_birth"])
                    if p["date_of_birth"]
                    else date(2000, 1, 1)
                ),
            )

            gender_options = [
                "Not specified",
                "Male",
                "Female",
                "Other",
            ]

            gender_index = (
                gender_options.index(p["gender"])
                if p["gender"] in gender_options
                else 0
            )

            gender = st.selectbox(
                "Gender",
                gender_options,
                index=gender_index,
            )

            blood_options = [
                "Not recorded",
                "A+",
                "A-",
                "B+",
                "B-",
                "AB+",
                "AB-",
                "O+",
                "O-",
            ]

            blood_index = (
                blood_options.index(p["blood_group"])
                if p["blood_group"] in blood_options
                else 0
            )

            blood = st.selectbox(
                "Blood group",
                blood_options,
                index=blood_index,
            )

            phone = st.text_input("Phone", value=p["phone"] or "")
            email = st.text_input("Email", value=p["email"] or "")

            allergies = st.text_area(
                "Allergies",
                value=p["allergies"] or "",
                help="Enter documented information. Use 'None documented' only when confirmed.",
            )

            conditions = st.text_area(
                "Medical conditions",
                value=p["medical_conditions"] or "",
            )

            notes = st.text_area(
                "Additional notes",
                value=p["notes"] or "",
            )

            submitted = st.form_submit_button(
                "Save changes",
                type="primary",
            )

            if submitted:
                if not name.strip():
                    st.error("Patient name is required.")
                else:
                    with get_connection() as conn:
                        conn.execute("""
                            UPDATE patients
                            SET
                                full_name = ?,
                                date_of_birth = ?,
                                gender = ?,
                                blood_group = ?,
                                phone = ?,
                                email = ?,
                                allergies = ?,
                                medical_conditions = ?,
                                notes = ?,
                                updated_at = ?
                            WHERE patient_id = ?
                        """, (
                            name.strip(),
                            dob.isoformat(),
                            None if gender == "Not specified" else gender,
                            None if blood == "Not recorded" else blood,
                            phone.strip() or None,
                            email.strip() or None,
                            allergies.strip() or None,
                            conditions.strip() or None,
                            notes.strip() or None,
                            NOW(),
                            selected_id,
                        ))

                        conn.execute("""
                            INSERT INTO audit_log (
                                action, entity_type, entity_id,
                                details, created_at
                            )
                            VALUES (?, ?, ?, ?, ?)
                        """, (
                            "Updated",
                            "Patient",
                            selected_id,
                            "Patient profile updated",
                            NOW(),
                        ))

                    clear_data_state()
                    st.success("Patient profile updated.")
                    st.rerun()

    st.divider()

    st.subheader("Related records")

    rx_count = fetch_one("""
        SELECT COUNT(*) AS total
        FROM prescriptions
        WHERE patient_id = ?
    """, (selected_id,))["total"]

    history_count = fetch_one("""
        SELECT COUNT(*) AS total
        FROM history_events
        WHERE patient_id = ?
    """, (selected_id,))["total"]

    st.write(f"Prescriptions: **{rx_count}**")
    st.write(f"Medical history events: **{history_count}**")


# ============================================================
# REGISTER PATIENT
# ============================================================

def render_register_patient():

    st.title("Register Patient")
    st.caption("Create a new patient profile.")

    with st.form("register_patient_form"):

        full_name = st.text_input("Full name *")

        dob = st.date_input(
            "Date of birth",
            value=None,
            min_value=date(1900, 1, 1),
            max_value=date.today(),
        )

        gender = st.selectbox(
            "Gender",
            [
                "Not specified",
                "Male",
                "Female",
                "Other",
            ],
        )

        blood_group = st.selectbox(
            "Blood group",
            [
                "Not recorded",
                "A+",
                "A-",
                "B+",
                "B-",
                "AB+",
                "AB-",
                "O+",
                "O-",
            ],
        )

        phone = st.text_input("Phone number")
        email = st.text_input("Email address")

        allergies = st.text_area(
            "Documented allergies",
            help="Leave blank if information is unknown or not recorded.",
        )

        conditions = st.text_area("Medical conditions")
        notes = st.text_area("Additional notes")

        submitted = st.form_submit_button(
            "Register patient",
            type="primary",
        )

        if submitted:

            if not full_name.strip():
                st.error("Full name is required.")

            else:
                patient_id = NEW_ID("PAT")
                timestamp = NOW()

                with get_connection() as conn:

                    conn.execute("""
                        INSERT INTO patients (
                            patient_id,
                            full_name,
                            date_of_birth,
                            gender,
                            blood_group,
                            phone,
                            email,
                            allergies,
                            medical_conditions,
                            notes,
                            created_at,
                            updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        patient_id,
                        full_name.strip(),
                        dob.isoformat() if dob else None,
                        None if gender == "Not specified" else gender,
                        None if blood_group == "Not recorded" else blood_group,
                        phone.strip() or None,
                        email.strip() or None,
                        allergies.strip() or None,
                        conditions.strip() or None,
                        notes.strip() or None,
                        timestamp,
                        timestamp,
                    ))

                    conn.execute("""
                        INSERT INTO history_events (
                            event_id,
                            patient_id,
                            event_date,
                            event_type,
                            description,
                            source,
                            created_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        NEW_ID("HIS"),
                        patient_id,
                        date.today().isoformat(),
                        "Registration",
                        "Patient profile created.",
                        "MediFact",
                        timestamp,
                    ))

                    conn.execute("""
                        INSERT INTO audit_log (
                            action, entity_type, entity_id,
                            details, created_at
                        )
                        VALUES (?, ?, ?, ?, ?)
                    """, (
                        "Created",
                        "Patient",
                        patient_id,
                        "New patient registered",
                        timestamp,
                    ))

                clear_data_state()

                st.success(
                    f"Patient registered successfully. Patient ID: {patient_id}"
                )


# ============================================================
# PRESCRIPTIONS
# ============================================================

def render_prescriptions():

    st.title("Prescriptions")
    st.caption(
        "Record prescription information and the medicines written on it."
    )

    tab1, tab2, tab3 = st.tabs([
        "Add prescription",
        "Add medicine",
        "Prescription records",
    ])

    with tab1:

        patients = patient_options()

        if not patients:
            st.info("Register a patient before adding a prescription.")

        else:
            with st.form("add_prescription_form"):

                patient_label_value = st.selectbox(
                    "Patient",
                    list(patients.keys()),
                )

                prescription_date = st.date_input(
                    "Prescription date",
                    value=date.today(),
                )

                prescriber = st.text_input("Prescriber / doctor")
                source = st.text_input(
                    "Source",
                    placeholder="e.g. Hospital, clinic, paper prescription",
                )

                original_text = st.text_area(
                    "Original prescription wording",
                    help="Preserve the wording as supplied. Do not infer missing details.",
                )

                notes = st.text_area("Additional notes")

                submitted = st.form_submit_button(
                    "Save prescription",
                    type="primary",
                )

                if submitted:

                    prescription_id = NEW_ID("RX")
                    patient_id = patients[patient_label_value]
                    timestamp = NOW()

                    with get_connection() as conn:

                        conn.execute("""
                            INSERT INTO prescriptions (
                                prescription_id,
                                patient_id,
                                prescription_date,
                                prescriber,
                                source,
                                original_text,
                                attachment_reference,
                                status,
                                notes,
                                created_at,
                                updated_at
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            prescription_id,
                            patient_id,
                            prescription_date.isoformat(),
                            prescriber.strip() or None,
                            source.strip() or None,
                            original_text.strip() or None,
                            None,
                            "recorded",
                            notes.strip() or None,
                            timestamp,
                            timestamp,
                        ))

                        conn.execute("""
                            INSERT INTO audit_log (
                                action, entity_type, entity_id,
                                details, created_at
                            )
                            VALUES (?, ?, ?, ?, ?)
                        """, (
                            "Created",
                            "Prescription",
                            prescription_id,
                            "Prescription recorded",
                            timestamp,
                        ))

                    clear_data_state()

                    st.success(
                        f"Prescription saved. ID: {prescription_id}"
                    )

    with tab2:

        prescriptions = prescription_options()

        if not prescriptions:
            st.info("Add a prescription before adding medicines.")

        else:
            with st.form("add_medication_form"):

                rx_label = st.selectbox(
                    "Prescription",
                    list(prescriptions.keys()),
                )

                medicine_name = st.text_input("Medicine name *")
                strength = st.text_input(
                    "Strength as written",
                    placeholder="Enter exactly as documented",
                )

                dose = st.text_input(
                    "Dose as written",
                    placeholder="Do not calculate or modify the dose",
                )

                route = st.text_input("Route as written")
                frequency = st.text_input("Frequency as written")
                duration = st.text_input("Duration as written")

                start_date = st.date_input(
                    "Start date",
                    value=None,
                    help="Leave blank if it is not documented.",
                )

                end_date = st.date_input(
                    "End date",
                    value=None,
                    help="Leave blank if it is not documented.",
                )

                instructions = st.text_area("Additional instructions")

                verification = st.selectbox(
                    "Verification status",
                    ["unverified", "verified"],
                    help=(
                        "Use verified only after the source information "
                        "has been checked by an authorized person."
                    ),
                )

                submitted = st.form_submit_button(
                    "Add medicine",
                    type="primary",
                )

                if submitted:

                    if not medicine_name.strip():
                        st.error("Medicine name is required.")

                    elif (
                        start_date is not None
                        and end_date is not None
                        and end_date < start_date
                    ):
                        st.error("End date cannot be earlier than start date.")

                    else:
                        medication_id = NEW_ID("MED")
                        timestamp = NOW()
                        prescription_id = prescriptions[rx_label]

                        with get_connection() as conn:

                            conn.execute("""
                                INSERT INTO medications (
                                    medication_id,
                                    prescription_id,
                                    medicine_name,
                                    strength_text,
                                    dose_text,
                                    route,
                                    frequency,
                                    duration_text,
                                    start_date,
                                    end_date,
                                    instructions,
                                    verification_status,
                                    created_at,
                                    updated_at
                                )
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """, (
                                medication_id,
                                prescription_id,
                                medicine_name.strip(),
                                strength.strip() or None,
                                dose.strip() or None,
                                route.strip() or None,
                                frequency.strip() or None,
                                duration.strip() or None,
                                start_date.isoformat() if start_date else None,
                                end_date.isoformat() if end_date else None,
                                instructions.strip() or None,
                                verification,
                                timestamp,
                                timestamp,
                            ))

                            conn.execute("""
                                INSERT INTO audit_log (
                                    action, entity_type, entity_id,
                                    details, created_at
                                )
                                VALUES (?, ?, ?, ?, ?)
                            """, (
                                "Created",
                                "Medication",
                                medication_id,
                                f"Recorded medicine: {medicine_name.strip()}",
                                timestamp,
                            ))

                        clear_data_state()

                        st.success(
                            f"Medicine added. Medication ID: {medication_id}"
                        )

    with tab3:

        records = dataframe("""
            SELECT
                pr.prescription_id AS 'Prescription ID',
                p.full_name AS 'Patient',
                pr.prescription_date AS 'Date',
                pr.prescriber AS 'Prescriber',
                pr.source AS 'Source',
                pr.status AS 'Status'
            FROM prescriptions pr
            JOIN patients p ON p.patient_id = pr.patient_id
            ORDER BY pr.created_at DESC
        """)

        if records.empty:
            st.info("No prescriptions recorded.")
        else:
            st.dataframe(
                records,
                use_container_width=True,
                hide_index=True,
            )

        st.divider()
        st.subheader("Recorded medicines")

        medicines = dataframe("""
            SELECT
                m.medication_id AS 'Medication ID',
                p.full_name AS 'Patient',
                m.medicine_name AS 'Medicine',
                m.strength_text AS 'Strength',
                m.dose_text AS 'Dose',
                m.route AS 'Route',
                m.frequency AS 'Frequency',
                m.duration_text AS 'Duration',
                m.verification_status AS 'Verification'
            FROM medications m
            JOIN prescriptions pr
                ON pr.prescription_id = m.prescription_id
            JOIN patients p
                ON p.patient_id = pr.patient_id
            ORDER BY m.created_at DESC
        """)

        if medicines.empty:
            st.info("No medicines recorded.")
        else:
            st.dataframe(
                medicines,
                use_container_width=True,
                hide_index=True,
            )


# ============================================================
# MEDICATION TRACKING
# ============================================================

def render_medication_tracking():

    st.title("Medication Tracking")
    st.caption(
        "Record medication events against an existing medication entry."
    )

    options = medication_options()

    if not options:
        st.info("Add a prescription and medicine before tracking medication.")
        return

    tab1, tab2 = st.tabs([
        "Record status",
        "Tracking history",
    ])

    with tab1:

        with st.form("dose_event_form"):

            selected = st.selectbox(
                "Medication",
                list(options.keys()),
            )

            status = st.selectbox(
                "Recorded status",
                [
                    "taken",
                    "skipped",
                    "missed",
                    "not recorded",
                ],
            )

            scheduled_date = st.date_input(
                "Scheduled date (if known)",
                value=None,
            )

            scheduled_time = st.time_input(
                "Scheduled time (if known)",
                value=None,
            )

            notes = st.text_area("Notes")

            submitted = st.form_submit_button(
                "Save medication event",
                type="primary",
            )

            if submitted:

                medication_id = options[selected]
                event_id = NEW_ID("DOSE")

                scheduled_at = None

                if scheduled_date is not None and scheduled_time is not None:
                    scheduled_at = datetime.combine(
                        scheduled_date,
                        scheduled_time,
                    ).isoformat(timespec="minutes")

                with get_connection() as conn:

                    conn.execute("""
                        INSERT INTO dose_events (
                            dose_event_id,
                            medication_id,
                            scheduled_at,
                            recorded_at,
                            status,
                            notes
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        event_id,
                        medication_id,
                        scheduled_at,
                        NOW(),
                        status,
                        notes.strip() or None,
                    ))

                    conn.execute("""
                        INSERT INTO audit_log (
                            action, entity_type, entity_id,
                            details, created_at
                        )
                        VALUES (?, ?, ?, ?, ?)
                    """, (
                        "Recorded",
                        "Dose event",
                        event_id,
                        f"Medication status recorded as {status}",
                        NOW(),
                    ))

                clear_data_state()
                st.success("Medication event recorded.")

    with tab2:

        events = dataframe("""
            SELECT
                p.full_name AS 'Patient',
                m.medicine_name AS 'Medicine',
                d.scheduled_at AS 'Scheduled At',
                d.recorded_at AS 'Recorded At',
                d.status AS 'Status',
                d.notes AS 'Notes'
            FROM dose_events d
            JOIN medications m
                ON m.medication_id = d.medication_id
            JOIN prescriptions pr
                ON pr.prescription_id = m.prescription_id
            JOIN patients p
                ON p.patient_id = pr.patient_id
            ORDER BY d.recorded_at DESC
        """)

        if events.empty:
            st.info("No medication events have been recorded.")
        else:
            st.dataframe(
                events,
                use_container_width=True,
                hide_index=True,
            )


# ============================================================
# MEDICAL HISTORY
# ============================================================

def render_medical_history():

    st.title("Medical History")
    st.caption("Maintain a chronological record of documented events.")

    tab1, tab2 = st.tabs([
        "Add history event",
        "History timeline",
    ])

    with tab1:

        patients = patient_options()

        if not patients:
            st.info("Register a patient first.")

        else:
            with st.form("history_form"):

                selected = st.selectbox(
                    "Patient",
                    list(patients.keys()),
                )

                event_date = st.date_input(
                    "Event date",
                    value=date.today(),
                )

                event_type = st.selectbox(
                    "Event type",
                    [
                        "Visit",
                        "Documented diagnosis",
                        "Allergy update",
                        "Procedure",
                        "Prescription change",
                        "Hospitalization",
                        "Other",
                    ],
                )

                description = st.text_area("Description *")
                source = st.text_input(
                    "Source",
                    placeholder="e.g. Hospital record, clinician note",
                )

                submitted = st.form_submit_button(
                    "Save history event",
                    type="primary",
                )

                if submitted:

                    if not description.strip():
                        st.error("Description is required.")

                    else:
                        event_id = NEW_ID("HIS")
                        patient_id = patients[selected]

                        with get_connection() as conn:

                            conn.execute("""
                                INSERT INTO history_events (
                                    event_id,
                                    patient_id,
                                    event_date,
                                    event_type,
                                    description,
                                    source,
                                    created_at
                                )
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                            """, (
                                event_id,
                                patient_id,
                                event_date.isoformat(),
                                event_type,
                                description.strip(),
                                source.strip() or None,
                                NOW(),
                            ))

                            conn.execute("""
                                INSERT INTO audit_log (
                                    action, entity_type, entity_id,
                                    details, created_at
                                )
                                VALUES (?, ?, ?, ?, ?)
                            """, (
                                "Created",
                                "History event",
                                event_id,
                                f"Added {event_type} event",
                                NOW(),
                            ))

                        clear_data_state()
                        st.success("History event saved.")

    with tab2:

        patients = patient_options()

        if not patients:
            st.info("No patients are registered.")
        else:

            selected = st.selectbox(
                "Filter by patient",
                ["All patients"] + list(patients.keys()),
                key="history_patient_filter",
            )

            if selected == "All patients":

                history = dataframe("""
                    SELECT
                        h.event_date AS 'Date',
                        p.full_name AS 'Patient',
                        h.event_type AS 'Event',
                        h.description AS 'Description',
                        h.source AS 'Source'
                    FROM history_events h
                    JOIN patients p
                        ON p.patient_id = h.patient_id
                    ORDER BY h.event_date DESC, h.created_at DESC
                """)

            else:

                patient_id = patients[selected]

                history = dataframe("""
                    SELECT
                        event_date AS 'Date',
                        event_type AS 'Event',
                        description AS 'Description',
                        source AS 'Source'
                    FROM history_events
                    WHERE patient_id = ?
                    ORDER BY event_date DESC, created_at DESC
                """, (patient_id,))

            if history.empty:
                st.info("No history events found.")
            else:
                st.dataframe(
                    history,
                    use_container_width=True,
                    hide_index=True,
                )


# ============================================================
# SAFETY AND DATA-QUALITY REVIEW
# ============================================================

def generate_safety_flags():

    """
    Generates limited, explainable data-quality flags.

    These checks do not diagnose, prescribe, or determine
    whether a medication is clinically safe.
    """

    with get_connection() as conn:

        # Replace only flags generated by this review engine.
        conn.execute("""
            DELETE FROM safety_flags
            WHERE rule_id LIKE 'DATA_%'
        """)

        patients = conn.execute("""
            SELECT *
            FROM patients
        """).fetchall()

        for p in patients:

            if not p["date_of_birth"]:
                conn.execute("""
                    INSERT INTO safety_flags (
                        flag_id, patient_id, rule_id,
                        severity, explanation, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    NEW_ID("FLAG"),
                    p["patient_id"],
                    "DATA_MISSING_DOB",
                    "Information",
                    "Date of birth has not been recorded.",
                    "review required",
                    NOW(),
                ))

            if not p["allergies"]:
                conn.execute("""
                    INSERT INTO safety_flags (
                        flag_id, patient_id, rule_id,
                        severity, explanation, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    NEW_ID("FLAG"),
                    p["patient_id"],
                    "DATA_ALLERGY_NOT_RECORDED",
                    "Review",
                    (
                        "Allergy information is blank or unknown. "
                        "This does not mean the patient has no allergies."
                    ),
                    "review required",
                    NOW(),
                ))

            prescriptions = conn.execute("""
                SELECT *
                FROM prescriptions
                WHERE patient_id = ?
            """, (p["patient_id"],)).fetchall()

            for rx in prescriptions:

                if not rx["prescriber"]:
                    conn.execute("""
                        INSERT INTO safety_flags (
                            flag_id, patient_id, prescription_id,
                            rule_id, severity, explanation,
                            status, created_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        NEW_ID("FLAG"),
                        p["patient_id"],
                        rx["prescription_id"],
                        "DATA_MISSING_PRESCRIBER",
                        "Review",
                        "Prescriber information is not recorded.",
                        "review required",
                        NOW(),
                    ))

                if not rx["original_text"]:
                    conn.execute("""
                        INSERT INTO safety_flags (
                            flag_id, patient_id, prescription_id,
                            rule_id, severity, explanation,
                            status, created_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        NEW_ID("FLAG"),
                        p["patient_id"],
                        rx["prescription_id"],
                        "DATA_MISSING_ORIGINAL_TEXT",
                        "Review",
                        "Original prescription wording is not recorded.",
                        "review required",
                        NOW(),
                    ))

                meds = conn.execute("""
                    SELECT *
                    FROM medications
                    WHERE prescription_id = ?
                """, (rx["prescription_id"],)).fetchall()

                for med in meds:

                    if med["verification_status"] != "verified":
                        conn.execute("""
                            INSERT INTO safety_flags (
                                flag_id, patient_id, prescription_id,
                                medication_id, rule_id, severity,
                                explanation, status, created_at
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            NEW_ID("FLAG"),
                            p["patient_id"],
                            rx["prescription_id"],
                            med["medication_id"],
                            "DATA_MEDICATION_UNVERIFIED",
                            "Review",
                            (
                                f"{med['medicine_name']} is marked "
                                "as unverified."
                            ),
                            "review required",
                            NOW(),
                        ))

                    if (
                        med["start_date"]
                        and med["end_date"]
                        and med["end_date"] < med["start_date"]
                    ):
                        conn.execute("""
                            INSERT INTO safety_flags (
                                flag_id, patient_id, prescription_id,
                                medication_id, rule_id, severity,
                                explanation, status, created_at
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            NEW_ID("FLAG"),
                            p["patient_id"],
                            rx["prescription_id"],
                            med["medication_id"],
                            "DATA_INCONSISTENT_DATES",
                            "Review",
                            (
                                f"{med['medicine_name']} has an end date "
                                "earlier than its start date."
                            ),
                            "review required",
                            NOW(),
                        ))


def render_safety_review():

    st.title("Safety & Data-Quality Review")

    st.warning(
        """
        This page performs limited administrative data-quality checks.
        It is not a drug-interaction checker, diagnostic tool or clinical
        safety assessment. A missing flag does not mean a medicine or
        treatment is safe.
        """
    )

    if st.button(
        "Run data-quality review",
        type="primary",
    ):
        generate_safety_flags()
        st.success("Review completed.")
        st.rerun()

    flags = dataframe("""
        SELECT
            f.flag_id AS 'Flag ID',
            p.full_name AS 'Patient',
            f.severity AS 'Severity',
            f.rule_id AS 'Rule',
            f.explanation AS 'Explanation',
            f.status AS 'Status',
            f.created_at AS 'Created'
        FROM safety_flags f
        JOIN patients p
            ON p.patient_id = f.patient_id
        ORDER BY
            CASE f.status
                WHEN 'review required' THEN 0
                ELSE 1
            END,
            f.created_at DESC
    """)

    if flags.empty:
        st.info("No review flags currently exist. Run a review to generate them.")
        return

    st.subheader("Review flags")

    st.dataframe(
        flags,
        use_container_width=True,
        hide_index=True,
    )

    st.divider()
    st.subheader("Mark a flag as reviewed")

    flag_options = fetch_all("""
        SELECT
            flag_id,
            explanation,
            status
        FROM safety_flags
        WHERE status = 'review required'
        ORDER BY created_at DESC
    """)

    if not flag_options:
        st.success("There are no outstanding review flags.")
    else:

        labels = {
            f"{f['flag_id']} — {f['explanation']}": f["flag_id"]
            for f in flag_options
        }

        with st.form("review_flag_form"):

            selected = st.selectbox(
                "Select flag",
                list(labels.keys()),
            )

            reviewer = st.text_input("Reviewer identifier (optional)")

            submitted = st.form_submit_button(
                "Mark as reviewed",
                type="primary",
            )

            if submitted:

                flag_id = labels[selected]

                with get_connection() as conn:

                    conn.execute("""
                        UPDATE safety_flags
                        SET
                            status = 'reviewed',
                            reviewed_by = ?,
                            reviewed_at = ?
                        WHERE flag_id = ?
                    """, (
                        reviewer.strip() or None,
                        NOW(),
                        flag_id,
                    ))

                    conn.execute("""
                        INSERT INTO audit_log (
                            action, entity_type, entity_id,
                            details, created_at
                        )
                        VALUES (?, ?, ?, ?, ?)
                    """, (
                        "Reviewed",
                        "Safety flag",
                        flag_id,
                        "Flag marked as reviewed",
                        NOW(),
                    ))

                st.success("Flag marked as reviewed.")
                st.rerun()


# ============================================================
# DATA MANAGEMENT
# ============================================================

def create_database_backup():

    """
    Uses SQLite's backup API to create a consistent database copy.
    """

    temp_file = tempfile.NamedTemporaryFile(
        suffix=".db",
        delete=False,
    )

    temp_path = Path(temp_file.name)
    temp_file.close()

    try:
        with get_connection() as source:
            destination = sqlite3.connect(str(temp_path))
            try:
                source.backup(destination)
                destination.commit()
            finally:
                destination.close()

        return temp_path.read_bytes()

    finally:
        temp_path.unlink(missing_ok=True)


def create_csv_export():

    tables = [
        "patients",
        "prescriptions",
        "medications",
        "dose_events",
        "history_events",
        "safety_flags",
        "audit_log",
    ]

    output = io.BytesIO()

    with zipfile.ZipFile(
        output,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as archive:

        for table in tables:

            df = dataframe(f"SELECT * FROM {table}")

            csv_content = df.to_csv(index=False).encode("utf-8-sig")

            archive.writestr(
                f"{table}.csv",
                csv_content,
            )

    output.seek(0)
    return output.getvalue()


def validate_uploaded_database(file_bytes):

    temp = tempfile.NamedTemporaryFile(
        suffix=".db",
        delete=False,
    )

    temp_path = Path(temp.name)
    temp.close()

    try:
        temp_path.write_bytes(file_bytes)

        conn = sqlite3.connect(str(temp_path))

        try:
            integrity = conn.execute(
                "PRAGMA integrity_check"
            ).fetchone()[0]

            if integrity != "ok":
                return False, "Database integrity check failed."

            required_tables = {
                "patients",
                "prescriptions",
                "medications",
                "dose_events",
                "history_events",
                "safety_flags",
                "audit_log",
                "app_metadata",
            }

            existing = {
                row[0]
                for row in conn.execute("""
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                """).fetchall()
            }

            missing = required_tables - existing

            if missing:
                return (
                    False,
                    "The uploaded database is missing required tables: "
                    + ", ".join(sorted(missing)),
                )

            foreign_key_errors = conn.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            if foreign_key_errors:
                return False, "Foreign-key validation failed."

            return True, "Database validation passed."

        finally:
            conn.close()

    except sqlite3.Error as exc:
        return False, f"Invalid SQLite database: {exc}"

    finally:
        temp_path.unlink(missing_ok=True)


def restore_database(file_bytes):

    """
    Restore a validated database using SQLite backup API.
    First create a backup of the current database.
    """

    valid, message = validate_uploaded_database(file_bytes)

    if not valid:
        raise ValueError(message)

    with tempfile.NamedTemporaryFile(
        suffix=".db",
        delete=False,
    ) as temp:

        temp_path = Path(temp.name)
        temp.write(file_bytes)

    safety_copy = DB_PATH.with_name(
        DB_PATH.stem + "_before_restore" + DB_PATH.suffix
    )

    try:
        # Preserve the current database before replacement.
        if DB_PATH.exists():
            shutil.copy2(DB_PATH, safety_copy)

        source = sqlite3.connect(str(temp_path))
        destination = sqlite3.connect(str(DB_PATH))

        try:
            source.backup(destination)
            destination.commit()
        finally:
            source.close()
            destination.close()

    except Exception:
        if safety_copy.exists():
            shutil.copy2(safety_copy, DB_PATH)
        raise

    finally:
        temp_path.unlink(missing_ok=True)


def render_data_management():

    st.title("Data Management")
    st.caption("Database information, backups, exports and restoration.")

    st.subheader("Database status")

    if DB_PATH.exists():
        st.success("medifact.db exists.")
        st.write(f"**Database path:** `{DB_PATH}`")
        st.write(
            f"**Database size:** {DB_PATH.stat().st_size / 1024:.2f} KB"
        )
    else:
        st.error("Database file was not found.")

    st.info(
        "The database file is created automatically by MediFact when "
        "the application starts. You do not need to create it manually."
    )

    st.divider()

    st.subheader("Database backup")

    st.write(
        "Download a consistent SQLite backup of the current database."
    )

    if st.button("Prepare database backup"):

        backup_bytes = create_database_backup()

        st.download_button(
            "Download medifact_backup.db",
            data=backup_bytes,
            file_name=(
                f"medifact_backup_{date.today().isoformat()}.db"
            ),
            mime="application/x-sqlite3",
        )

    st.divider()

    st.subheader("Export records")

    st.write(
        "Export the current tables as CSV files inside one ZIP archive."
    )

    csv_zip = create_csv_export()

    st.download_button(
        "Download CSV export",
        data=csv_zip,
        file_name=f"medifact_export_{date.today().isoformat()}.zip",
        mime="application/zip",
    )

    st.divider()

    st.subheader("Restore database")

    st.warning(
        "Restoring a database replaces the current database contents. "
        "Only restore a trusted MediFact backup. A copy of the current "
        "database is saved before restoration."
    )

    uploaded = st.file_uploader(
        "Upload a MediFact SQLite backup",
        type=["db", "sqlite", "sqlite3"],
    )

    if uploaded:

        file_bytes = uploaded.getvalue()

        valid, message = validate_uploaded_database(file_bytes)

        if valid:
            st.success(message)

            confirm = st.checkbox(
                "I understand that restoring will replace the current database."
            )

            if st.button(
                "Restore uploaded database",
                disabled=not confirm,
                type="primary",
            ):

                try:
                    restore_database(file_bytes)
                    st.success(
                        "Database restored. Reloading MediFact..."
                    )
                    st.rerun()

                except Exception as exc:
                    st.error(f"Restore failed: {exc}")

        else:
            st.error(message)

    st.divider()

    st.subheader("Database table overview")

    table_names = [
        "patients",
        "prescriptions",
        "medications",
        "dose_events",
        "history_events",
        "safety_flags",
        "audit_log",
        "app_metadata",
    ]

    overview = []

    for table in table_names:

        result = fetch_one(
            f"SELECT COUNT(*) AS total FROM {table}"
        )

        overview.append({
            "Table": table,
            "Records": result["total"],
        })

    st.dataframe(
        pd.DataFrame(overview),
        use_container_width=True,
        hide_index=True,
    )

    st.divider()

    st.subheader("Audit log")

    audit = dataframe("""
        SELECT
            log_id AS 'Log ID',
            action AS 'Action',
            entity_type AS 'Entity',
            entity_id AS 'Record ID',
            details AS 'Details',
            created_at AS 'Time'
        FROM audit_log
        ORDER BY log_id DESC
        LIMIT 200
    """)

    if audit.empty:
        st.info("No audit records.")
    else:
        st.dataframe(
            audit,
            use_container_width=True,
            hide_index=True,
        )


# ============================================================
# PAGE ROUTER
# ============================================================

if page == "Dashboard":
    render_dashboard()

elif page == "Patient Directory":
    render_patient_directory()

elif page == "Register Patient":
    render_register_patient()

elif page == "Prescriptions":
    render_prescriptions()

elif page == "Medication Tracking":
    render_medication_tracking()

elif page == "Medical History":
    render_medical_history()

elif page == "Safety Review":
    render_safety_review()

elif page == "Data Management":
    render_data_management()


# ============================================================
# FOOTER
# ============================================================

st.markdown(
    """
    <div class="app-footer">
        <strong>MediFact</strong> · Healthcare Information Management Prototype
        <br><br>
        MediFact is an information-management prototype, not a diagnostic
        or prescribing system. It does not determine whether a medication
        is appropriate or safe, and it must not replace professional
        clinical judgment.
        <br><br>
        Use fictional demonstration data only. Do not enter real,
        identifiable patient information into this prototype.
    </div>
    """,
    unsafe_allow_html=True,
)
