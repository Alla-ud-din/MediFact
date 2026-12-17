
import sqlite3
import io
import zipfile
import tempfile
import os
import html
from pathlib import Path
from contextlib import contextmanager
from datetime import date, datetime

import pandas as pd
import streamlit as st


# ============================================================
# 1. APPLICATION CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="MediFact | Healthcare Management",
    page_icon="✚",
    layout="wide",
    initial_sidebar_state="expanded",
)

APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "medifact.db"
APP_VERSION = "3.0"


# ============================================================
# 2. DATABASE CONNECTION
# ============================================================

@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=30)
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


def table_columns(conn, table):
    rows = conn.execute(
        f'PRAGMA table_info("{table}")'
    ).fetchall()

    return {row["name"].lower(): row["name"] for row in rows}


def ensure_columns(conn, table, definitions):
    """
    Add missing columns without deleting existing records.
    New columns are nullable to remain compatible with old rows.
    """

    existing = table_columns(conn, table)

    for column, definition in definitions.items():
        if column.lower() not in existing:
            conn.execute(
                f'ALTER TABLE "{table}" '
                f'ADD COLUMN "{column}" {definition}'
            )


def initialize_database():
    """
    Create the MediFact database and migrate older schemas.

    Existing records are preserved.
    No existing application tables are dropped.
    """

    with get_connection() as conn:

        # ----------------------------------------------------
        # PATIENTS
        # ----------------------------------------------------

        conn.execute("""
            CREATE TABLE IF NOT EXISTS patients (
                patient_id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                date_of_birth TEXT,
                gender TEXT,
                blood_group TEXT,
                phone TEXT,
                email TEXT,
                allergies TEXT,
                medical_conditions TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        ensure_columns(conn, "patients", {
            "full_name": "TEXT",
            "date_of_birth": "TEXT",
            "gender": "TEXT",
            "blood_group": "TEXT",
            "phone": "TEXT",
            "email": "TEXT",
            "allergies": "TEXT",
            "medical_conditions": "TEXT",
            "created_at": "TEXT",
        })

        patient_cols = table_columns(conn, "patients")

        # Migrate old name column if it exists.
        if "name" in patient_cols:
            conn.execute("""
                UPDATE patients
                SET full_name = name
                WHERE full_name IS NULL OR full_name = ''
            """)

        # ----------------------------------------------------
        # PRESCRIPTIONS
        # ----------------------------------------------------

        conn.execute("""
            CREATE TABLE IF NOT EXISTS prescriptions (
                prescription_id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id INTEGER NOT NULL,
                Doctor_name TEXT,
                prescription_date TEXT,
                medicine_name TEXT NOT NULL,
                prescribed_dose TEXT,
                frequency TEXT,
                duration TEXT,
                instructions TEXT,
                original_text TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
            )
        """)

        ensure_columns(conn, "prescriptions", {
            "patient_id": "INTEGER",
            "Doctor_name": "TEXT",
            "prescription_date": "TEXT",
            "medicine_name": "TEXT",
            "prescribed_dose": "TEXT",
            "frequency": "TEXT",
            "duration": "TEXT",
            "instructions": "TEXT",
            "original_text": "TEXT",
            "created_at": "TEXT",
        })

        rx_cols = table_columns(conn, "prescriptions")

        # Support older clinician_name schema.
        if "clinician_name" in rx_cols:
            conn.execute("""
                UPDATE prescriptions
                SET Doctor_name = clinician_name
                WHERE Doctor_name IS NULL OR Doctor_name = ''
            """)

        # ----------------------------------------------------
        # MEDICATION TRACKING
        # ----------------------------------------------------

        conn.execute("""
            CREATE TABLE IF NOT EXISTS dose_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                prescription_id INTEGER NOT NULL,
                patient_id INTEGER NOT NULL,
                event_date TEXT,
                event_time TEXT,
                status TEXT,
                notes TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (prescription_id)
                    REFERENCES prescriptions(prescription_id),
                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
            )
        """)

        ensure_columns(conn, "dose_events", {
            "prescription_id": "INTEGER",
            "patient_id": "INTEGER",
            "event_date": "TEXT",
            "event_time": "TEXT",
            "status": "TEXT",
            "notes": "TEXT",
            "created_at": "TEXT",
        })

        # ----------------------------------------------------
        # MEDICAL HISTORY
        # ----------------------------------------------------

        conn.execute("""
            CREATE TABLE IF NOT EXISTS history (
                history_id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id INTEGER NOT NULL,
                event_date TEXT,
                category TEXT,
                description TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (patient_id)
                    REFERENCES patients(patient_id)
            )
        """)

        ensure_columns(conn, "history", {
            "patient_id": "INTEGER",
            "event_date": "TEXT",
            "category": "TEXT",
            "description": "TEXT",
            "created_at": "TEXT",
        })

        # ----------------------------------------------------
        # AUDIT LOG
        # ----------------------------------------------------

        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                details TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        ensure_columns(conn, "audit_log", {
            "action": "TEXT",
            "details": "TEXT",
            "created_at": "TEXT",
        })

        # ----------------------------------------------------
        # APPLICATION METADATA
        # ----------------------------------------------------

        conn.execute("""
            CREATE TABLE IF NOT EXISTS app_metadata (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        conn.execute("""
            INSERT OR IGNORE INTO app_metadata (key, value)
            VALUES ('app_version', ?)
        """, (APP_VERSION,))

        # ----------------------------------------------------
        # REPAIR NULL TIMESTAMPS
        # ----------------------------------------------------

        for table in [
            "patients",
            "prescriptions",
            "dose_events",
            "history",
            "audit_log",
        ]:
            conn.execute(f"""
                UPDATE "{table}"
                SET created_at = CURRENT_TIMESTAMP
                WHERE created_at IS NULL OR created_at = ''
            """)

        # ----------------------------------------------------
        # INDEXES
        # ----------------------------------------------------

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_patient_name
            ON patients(full_name)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_prescription_patient
            ON prescriptions(patient_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_dose_patient
            ON dose_events(patient_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_history_patient
            ON history(patient_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_prescription_date
            ON prescriptions(prescription_date)
        """)


# ============================================================
# 3. DATABASE INITIALIZATION
# ============================================================

try:
    initialize_database()
except Exception as e:
    st.error("MediFact could not initialize its database.")
    st.exception(e)
    st.stop()


# ============================================================
# 4. DATABASE HELPERS
# ============================================================

def insert_record(table, values):
    """
    Insert a record using only columns that exist in the
    current database. Supports older column aliases.
    """

    allowed_tables = {
        "patients",
        "prescriptions",
        "dose_events",
        "history",
        "audit_log",
    }

    if table not in allowed_tables:
        raise ValueError("Invalid table.")

    values = dict(values)

    values.setdefault(
        "created_at",
        datetime.now().isoformat(timespec="seconds")
    )

    with get_connection() as conn:

        columns = table_columns(conn, table)

        # Support older patient name column.
        if table == "patients":
            if "name" in columns and "full_name" in values:
                values["name"] = values["full_name"]

        # Support both clinician naming conventions.
        if table == "prescriptions":
            if "clinician_name" in columns:
                values["clinician_name"] = values.get(
                    "Doctor_name", ""
                )

        selected = {
            columns[key.lower()]: value
            for key, value in values.items()
            if key.lower() in columns
        }

        if not selected:
            raise ValueError(
                f"No compatible columns found for {table}."
            )

        names = list(selected.keys())
        placeholders = ", ".join(["?"] * len(names))

        sql = (
            f'INSERT INTO "{table}" '
            f'({", ".join(chr(34) + name + chr(34) for name in names)}) '
            f'VALUES ({placeholders})'
        )

        cursor = conn.execute(sql, list(selected.values()))

        return cursor.lastrowid


def execute_query(query, params=()):
    with get_connection() as conn:
        cursor = conn.execute(query, params)
        return cursor.lastrowid


def query_df(query, params=()):
    with get_connection() as conn:
        return pd.read_sql_query(query, conn, params=params)


def log_action(action, details=""):
    insert_record(
        "audit_log",
        {
            "action": action,
            "details": details,
        }
    )


def get_patients():
    return query_df("""
        SELECT *
        FROM patients
        ORDER BY full_name COLLATE NOCASE
    """)


def get_patient(patient_id):
    result = query_df(
        "SELECT * FROM patients WHERE patient_id = ?",
        (patient_id,)
    )

    return None if result.empty else result.iloc[0]


def get_prescriptions(patient_id):
    return query_df("""
        SELECT *
        FROM prescriptions
        WHERE patient_id = ?
        ORDER BY prescription_date DESC, prescription_id DESC
    """, (patient_id,))


def get_dose_events(patient_id):
    return query_df("""
        SELECT
            d.*,
            p.medicine_name,
            p.prescribed_dose
        FROM dose_events d
        LEFT JOIN prescriptions p
            ON d.prescription_id = p.prescription_id
        WHERE d.patient_id = ?
        ORDER BY d.event_date DESC, d.event_time DESC, d.event_id DESC
    """, (patient_id,))


def get_history(patient_id):
    return query_df("""
        SELECT *
        FROM history
        WHERE patient_id = ?
        ORDER BY event_date DESC, history_id DESC
    """, (patient_id,))


def patient_label(patient_id):
    patient = get_patient(patient_id)

    if patient is None:
        return f"Patient ID: {patient_id}"

    return f"{patient['full_name']} (ID: {patient_id})"


def calculate_age(dob):
    if not dob:
        return "Not recorded"

    try:
        birth_date = date.fromisoformat(str(dob))
        today = date.today()

        age = today.year - birth_date.year

        if (today.month, today.day) < (
            birth_date.month,
            birth_date.day
        ):
            age -= 1

        return f"{age} years"

    except (ValueError, TypeError):
        return "Not recorded"


def show_empty_message(message):
    st.info(message)


def render_timeline(history_df):
    for _, item in history_df.iterrows():

        category = html.escape(
            str(item.get("category") or "Event")
        )

        event_date = html.escape(
            str(item.get("event_date") or "Date not recorded")
        )

        description = html.escape(
            str(item.get("description") or "")
        )

        st.markdown(
            f"""
            <div class="mf-card">
                <strong>{category}</strong>
                <div class="mf-muted">{event_date}</div>
                <p>{description}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )


# ============================================================
# 5. THEME
# ============================================================

if "theme" not in st.session_state:
    st.session_state.theme = "Dark"

theme = st.session_state.theme

if theme == "Dark":
    BG = "#0B1120"
    PANEL = "#111C2E"
    INPUT = "#17243A"
    TEXT = "#E8EEF8"
    MUTED = "#9BAAC0"
    BORDER = "#26364F"
    ACCENT = "#38BDF8"
else:
    BG = "#F4F7FB"
    PANEL = "#FFFFFF"
    INPUT = "#F0F4F9"
    TEXT = "#172033"
    MUTED = "#637083"
    BORDER = "#DCE4EE"
    ACCENT = "#087EA4"


st.markdown(f"""
<style>
    .stApp {{
        background-color: {BG};
        color: {TEXT};
    }}

    [data-testid="stSidebar"] {{
        background-color: {PANEL};
        border-right: 1px solid {BORDER};
    }}

    [data-testid="stHeader"] {{
        background-color: {BG};
    }}

    h1, h2, h3, h4, p, label, span {{
        color: {TEXT};
    }}

    [data-testid="stMetric"] {{
        background-color: {PANEL};
        border: 1px solid {BORDER};
        padding: 18px;
        border-radius: 12px;
    }}

    [data-testid="stMetricValue"] {{
        color: {ACCENT};
    }}

    [data-testid="stMetricLabel"] {{
        color: {MUTED};
    }}

    .stTextInput input,
    .stTextArea textarea,
    .stNumberInput input,
    .stDateInput input,
    .stSelectbox div[data-baseweb="select"],
    .stTimeInput input {{
        background-color: {INPUT};
        color: {TEXT};
        border-radius: 8px;
    }}

    .stButton button {{
        border-radius: 8px;
        font-weight: 600;
    }}

    div[data-testid="stForm"] {{
        background-color: {PANEL};
        border: 1px solid {BORDER};
        border-radius: 12px;
        padding: 18px;
    }}

    .mf-card {{
        background-color: {PANEL};
        border: 1px solid {BORDER};
        padding: 18px;
        border-radius: 12px;
        margin-bottom: 12px;
    }}

    .mf-muted {{
        color: {MUTED};
        font-size: 0.88rem;
    }}

    hr {{
        border-color: {BORDER};
    }}

    [data-testid="stDataFrame"] {{
        border: 1px solid {BORDER};
        border-radius: 10px;
    }}
</style>
""", unsafe_allow_html=True)


# ============================================================
# 6. SIDEBAR NAVIGATION
# ============================================================

with st.sidebar:

    st.markdown("# ✚ MediFact")
    st.caption("Healthcare Information Management")
    st.divider()

    selected_theme = st.radio(
        "Appearance",
        ["Dark", "Light"],
        index=["Dark", "Light"].index(theme),
        horizontal=True,
        key="appearance_choice",
    )

    if selected_theme != theme:
        st.session_state.theme = selected_theme
        st.rerun()

    st.divider()

    page = st.radio(
        "MAIN MENU",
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
    )

    st.divider()

    st.caption(f"Version {APP_VERSION}")
    st.caption("Prototype — Synthetic data only")


# ============================================================
# 7. COMMON PAGE HEADER
# ============================================================

def page_header(title, subtitle=None):
    st.title(title)

    if subtitle:
        st.caption(subtitle)

    st.divider()


# ============================================================
# 8. DASHBOARD
# ============================================================

if page == "Dashboard":

    page_header(
        "Dashboard",
        "Overview of the MediFact healthcare information system."
    )

    patients = get_patients()

    prescriptions = query_df(
        "SELECT * FROM prescriptions"
    )

    dose_events = query_df(
        "SELECT * FROM dose_events"
    )

    history = query_df(
        "SELECT * FROM history"
    )

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total Patients", len(patients))
    c2.metric("Prescription Records", len(prescriptions))
    c3.metric("Medication Events", len(dose_events))
    c4.metric("History Entries", len(history))

    st.subheader("Recently Registered Patients")

    if not patients.empty:

        recent = patients.sort_values(
            "created_at",
            ascending=False,
            na_position="last"
        ).head(5)

        display_columns = [
            "patient_id",
            "full_name",
            "date_of_birth",
            "gender",
            "phone",
            "created_at",
        ]

        st.dataframe(
            recent[display_columns],
            use_container_width=True,
            hide_index=True,
        )

    else:
        show_empty_message("No patients have been registered yet.")

    st.subheader("Recent Prescription Records")

    if not prescriptions.empty:

        recent_rx = prescriptions.merge(
            patients[["patient_id", "full_name"]],
            on="patient_id",
            how="left",
        )

        recent_rx = recent_rx.sort_values(
            "created_at",
            ascending=False,
            na_position="last"
        ).head(5)

        st.dataframe(
            recent_rx[
                [
                    "full_name",
                    "medicine_name",
                    "prescribed_dose",
                    "frequency",
                    "prescription_date",
                ]
            ],
            use_container_width=True,
            hide_index=True,
        )

    else:
        show_empty_message("No prescription records available.")

    st.info(
        "MediFact organizes healthcare information. "
        "It does not diagnose conditions or prescribe medicines."
    )


# ============================================================
# 9. REGISTER PATIENT
# ============================================================

elif page == "Register Patient":

    page_header(
        "Register New Patient",
        "Create a patient profile."
    )

    with st.form("register_patient_form"):

        st.subheader("Personal Information")

        col1, col2 = st.columns(2)

        with col1:

            full_name = st.text_input("Full Name *")

            gender = st.selectbox(
                "Gender",
                ["Not specified", "Male", "Female", "Other"]
            )

            blood_group = st.selectbox(
                "Blood Group",
                [
                    "Not specified",
                    "A+", "A-", "B+", "B-",
                    "AB+", "AB-", "O+", "O-",
                ],
            )

        with col2:

            dob_known = st.checkbox(
                "Date of birth is known"
            )

            dob = None

            if dob_known:
                dob = st.date_input(
                    "Date of Birth",
                    value=date(2000, 1, 1),
                    min_value=date(1900, 1, 1),
                    max_value=date.today(),
                )

            phone = st.text_input("Phone Number")
            email = st.text_input("Email Address")

        st.divider()
        st.subheader("Medical Information")

        allergies = st.text_area(
            "Known Allergies",
            placeholder="Enter documented allergy information."
        )

        conditions = st.text_area(
            "Existing Medical Conditions",
            placeholder="Enter documented conditions."
        )

        submitted = st.form_submit_button(
            "Register Patient",
            type="primary",
            use_container_width=True,
        )

    if submitted:

        if not full_name.strip():
            st.error("Patient name is required.")

        else:

            try:

                patient_id = insert_record(
                    "patients",
                    {
                        "full_name": full_name.strip(),
                        "date_of_birth": (
                            dob.isoformat() if dob else None
                        ),
                        "gender": gender,
                        "blood_group": blood_group,
                        "phone": phone.strip(),
                        "email": email.strip(),
                        "allergies": allergies.strip(),
                        "medical_conditions": conditions.strip(),
                    }
                )

                insert_record(
                    "history",
                    {
                        "patient_id": patient_id,
                        "event_date": date.today().isoformat(),
                        "category": "Registration",
                        "description": (
                            "Patient registered in MediFact."
                        ),
                    }
                )

                log_action(
                    "Patient registered",
                    f"Patient ID: {patient_id}"
                )

                st.success(
                    f"Patient registered successfully. "
                    f"Patient ID: {patient_id}"
                )

            except Exception as e:
                st.error("Patient registration failed.")
                st.exception(e)


# ============================================================
# 10. PATIENT DIRECTORY
# ============================================================

elif page == "Patient Directory":

    page_header(
        "Patient Directory",
        "Search patients and access their complete information workspace."
    )

    patients = get_patients()

    if patients.empty:

        show_empty_message(
            "No patient records found. Register a patient first."
        )

    else:

        search = st.text_input(
            "Search by name, patient ID, or phone number",
            placeholder="Enter search term..."
        )

        filtered = patients.copy()

        if search.strip():

            term = search.strip().lower()

            filtered = filtered[
                filtered["full_name"].fillna("").str.lower().str.contains(
                    term, na=False
                )
                |
                filtered["patient_id"].astype(str).str.contains(
                    term, na=False
                )
                |
                filtered["phone"].fillna("").str.lower().str.contains(
                    term, na=False
                )
            ]

        st.caption(f"{len(filtered)} patient(s) found.")

        if filtered.empty:

            show_empty_message("No matching patients found.")

        else:

            selected_id = st.selectbox(
                "Select a patient",
                filtered["patient_id"].tolist(),
                format_func=patient_label,
            )

            patient = get_patient(selected_id)

            st.divider()

            st.subheader(patient["full_name"])

            a, b, c, d = st.columns(4)

            a.metric("Patient ID", patient["patient_id"])
            b.metric(
                "Age",
                calculate_age(patient["date_of_birth"])
            )
            c.metric(
                "Gender",
                patient["gender"] or "Not recorded"
            )
            d.metric(
                "Blood Group",
                patient["blood_group"] or "Not recorded"
            )

            tabs = st.tabs([
                "Overview",
                "Prescriptions",
                "Medication Tracking",
                "Medical History",
                "Edit Profile",
            ])

            # OVERVIEW

            with tabs[0]:

                st.subheader("Contact Information")

                col1, col2 = st.columns(2)

                col1.write(
                    f"**Phone:** {patient['phone'] or 'Not recorded'}"
                )

                col2.write(
                    f"**Email:** {patient['email'] or 'Not recorded'}"
                )

                st.divider()

                st.subheader("Allergies")

                st.write(
                    patient["allergies"]
                    if patient["allergies"]
                    else "Not recorded."
                )

                st.subheader("Medical Conditions")

                st.write(
                    patient["medical_conditions"]
                    if patient["medical_conditions"]
                    else "Not recorded."
                )

                st.divider()

                rx = get_prescriptions(selected_id)
                events = get_dose_events(selected_id)
                history_df = get_history(selected_id)

                x1, x2, x3 = st.columns(3)

                x1.metric("Prescriptions", len(rx))
                x2.metric("Medication Events", len(events))
                x3.metric("History Entries", len(history_df))

                st.caption(
                    "A missing record does not establish that a "
                    "patient has no relevant medical history."
                )

            # PRESCRIPTIONS

            with tabs[1]:

                st.subheader("Prescription Records")

                rx = get_prescriptions(selected_id)

                if rx.empty:

                    show_empty_message(
                        "No prescriptions recorded for this patient."
                    )

                else:

                    st.dataframe(
                        rx[
                            [
                                "prescription_id",
                                "prescription_date",
                                "Doctor_name",
                                "medicine_name",
                                "prescribed_dose",
                                "frequency",
                                "duration",
                                "instructions",
                            ]
                        ],
                        use_container_width=True,
                        hide_index=True,
                    )

            # MEDICATION TRACKING

            with tabs[2]:

                st.subheader("Medication Tracking Records")

                events = get_dose_events(selected_id)

                if events.empty:

                    show_empty_message(
                        "No medication tracking records found."
                    )

                else:

                    st.dataframe(
                        events[
                            [
                                "event_date",
                                "event_time",
                                "medicine_name",
                                "prescribed_dose",
                                "status",
                                "notes",
                            ]
                        ],
                        use_container_width=True,
                        hide_index=True,
                    )

            # MEDICAL HISTORY

            with tabs[3]:

                st.subheader("Medical History Timeline")

                history_df = get_history(selected_id)

                if history_df.empty:

                    show_empty_message(
                        "No medical history entries found."
                    )

                else:
                    render_timeline(history_df)

            # EDIT PROFILE

            with tabs[4]:

                st.subheader("Update Patient Information")

                with st.form(f"edit_patient_{selected_id}"):

                    edit_name = st.text_input(
                        "Full Name",
                        value=patient["full_name"] or "",
                    )

                    edit_dob_known = st.checkbox(
                        "Date of birth is recorded",
                        value=bool(patient["date_of_birth"]),
                    )

                    edit_dob = None

                    if edit_dob_known:

                        try:
                            existing_dob = date.fromisoformat(
                                str(patient["date_of_birth"])
                            )
                        except (ValueError, TypeError):
                            existing_dob = date(2000, 1, 1)

                        edit_dob = st.date_input(
                            "Date of Birth",
                            value=existing_dob,
                            min_value=date(1900, 1, 1),
                            max_value=date.today(),
                        )

                    gender_options = [
                        "Not specified",
                        "Male",
                        "Female",
                        "Other",
                    ]

                    current_gender = (
                        patient["gender"]
                        if patient["gender"] in gender_options
                        else "Not specified"
                    )

                    edit_gender = st.selectbox(
                        "Gender",
                        gender_options,
                        index=gender_options.index(current_gender),
                    )

                    blood_options = [
                        "Not specified",
                        "A+", "A-", "B+", "B-",
                        "AB+", "AB-", "O+", "O-",
                    ]

                    current_blood = (
                        patient["blood_group"]
                        if patient["blood_group"] in blood_options
                        else "Not specified"
                    )

                    edit_blood = st.selectbox(
                        "Blood Group",
                        blood_options,
                        index=blood_options.index(current_blood),
                    )

                    edit_phone = st.text_input(
                        "Phone",
                        value=patient["phone"] or "",
                    )

                    edit_email = st.text_input(
                        "Email",
                        value=patient["email"] or "",
                    )

                    edit_allergies = st.text_area(
                        "Allergies",
                        value=patient["allergies"] or "",
                    )

                    edit_conditions = st.text_area(
                        "Medical Conditions",
                        value=patient["medical_conditions"] or "",
                    )

                    save_profile = st.form_submit_button(
                        "Save Changes",
                        type="primary",
                        use_container_width=True,
                    )

                if save_profile:

                    if not edit_name.strip():

                        st.error("Patient name cannot be empty.")

                    else:

                        try:

                            with get_connection() as conn:

                                patient_columns = table_columns(
                                    conn, "patients"
                                )

                                updates = {
                                    "full_name": edit_name.strip(),
                                    "date_of_birth": (
                                        edit_dob.isoformat()
                                        if edit_dob else None
                                    ),
                                    "gender": edit_gender,
                                    "blood_group": edit_blood,
                                    "phone": edit_phone.strip(),
                                    "email": edit_email.strip(),
                                    "allergies": edit_allergies.strip(),
                                    "medical_conditions": (
                                        edit_conditions.strip()
                                    ),
                                }

                                if "name" in patient_columns:
                                    updates["name"] = edit_name.strip()

                                updates = {
                                    patient_columns[k.lower()]: v
                                    for k, v in updates.items()
                                    if k.lower() in patient_columns
                                }

                                assignments = ", ".join(
                                    f'"{k}" = ?'
                                    for k in updates
                                )

                                conn.execute(
                                    f"""
                                    UPDATE patients
                                    SET {assignments}
                                    WHERE patient_id = ?
                                    """,
                                    list(updates.values()) + [selected_id],
                                )

                            log_action(
                                "Patient profile updated",
                                f"Patient ID: {selected_id}"
                            )

                            st.success("Patient profile updated.")
                            st.rerun()

                        except Exception as e:
                            st.error("Could not update patient profile.")
                            st.exception(e)


# ============================================================
# 11. PRESCRIPTIONS
# ============================================================

elif page == "Prescriptions":

    page_header(
        "Prescriptions",
        "Record Doctor-issued prescription information."
    )

    patients = get_patients()

    if patients.empty:

        show_empty_message(
            "Register a patient before adding prescriptions."
        )

    else:

        patient_id = st.selectbox(
            "Select Patient",
            patients["patient_id"].tolist(),
            format_func=patient_label,
        )

        st.subheader("Add Prescription Record")

        with st.form("prescription_form"):

            col1, col2 = st.columns(2)

            with col1:

                doctor = st.text_input("Doctor Name")

                prescription_date = st.date_input(
                    "Prescription Date",
                    value=date.today(),
                )

                medicine_name = st.text_input("Medicine Name *")

                prescribed_dose = st.text_input(
                    "Prescribed Dose",
                    placeholder="Enter exactly as written by Doctor",
                )

            with col2:

                frequency = st.text_input(
                    "Frequency",
                    placeholder="Enter Doctor's instructions",
                )

                duration = st.text_input(
                    "Duration",
                    placeholder="Enter prescribed duration",
                )

                instructions = st.text_area(
                    "Additional Instructions"
                )

            original_text = st.text_area(
                "Original Prescription Text",
                placeholder="Optional: record the original wording."
            )

            save_rx = st.form_submit_button(
                "Save Prescription",
                type="primary",
                use_container_width=True,
            )

        if save_rx:

            if not medicine_name.strip():

                st.error("Medicine name is required.")

            else:

                try:

                    rx_id = insert_record(
                        "prescriptions",
                        {
                            "patient_id": patient_id,
                            "Doctor_name": doctor.strip(),
                            "prescription_date": (
                                prescription_date.isoformat()
                            ),
                            "medicine_name": medicine_name.strip(),
                            "prescribed_dose": prescribed_dose.strip(),
                            "frequency": frequency.strip(),
                            "duration": duration.strip(),
                            "instructions": instructions.strip(),
                            "original_text": original_text.strip(),
                        }
                    )

                    insert_record(
                        "history",
                        {
                            "patient_id": patient_id,
                            "event_date": (
                                prescription_date.isoformat()
                            ),
                            "category": "Prescription",
                            "description": (
                                "Prescription record added: "
                                f"{medicine_name.strip()}"
                            ),
                        }
                    )

                    log_action(
                        "Prescription added",
                        f"Prescription ID: {rx_id}; "
                        f"Patient ID: {patient_id}"
                    )

                    st.success("Prescription record saved.")

                except Exception as e:
                    st.error("Could not save prescription.")
                    st.exception(e)

        st.divider()
        st.subheader("Existing Prescriptions")

        rx_df = query_df("""
            SELECT
                p.prescription_id,
                pt.full_name,
                p.prescription_date,
                p.Doctor_name,
                p.medicine_name,
                p.prescribed_dose,
                p.frequency,
                p.duration,
                p.instructions
            FROM prescriptions p
            LEFT JOIN patients pt
                ON p.patient_id = pt.patient_id
            ORDER BY p.prescription_date DESC
        """)

        if rx_df.empty:

            show_empty_message("No prescription records found.")

        else:

            st.dataframe(
                rx_df,
                use_container_width=True,
                hide_index=True,
            )


# ============================================================
# 12. MEDICATION TRACKING
# ============================================================

elif page == "Medication Tracking":

    page_header(
        "Medication Tracking",
        "Record medication events against existing prescription instructions."
    )

    patients = get_patients()

    if patients.empty:

        show_empty_message("No patients available.")

    else:

        patient_id = st.selectbox(
            "Select Patient",
            patients["patient_id"].tolist(),
            format_func=patient_label,
        )

        prescriptions = get_prescriptions(patient_id)

        if prescriptions.empty:

            show_empty_message(
                "This patient has no prescription records. "
                "Add a prescription before recording medication events."
            )

        else:

            st.subheader("Record Medication Event")

            prescription_ids = prescriptions[
                "prescription_id"
            ].tolist()

            def prescription_label(rx_id):

                row = prescriptions[
                    prescriptions["prescription_id"] == rx_id
                ].iloc[0]

                return (
                    f"{row['medicine_name']} — "
                    f"{row['prescribed_dose'] or 'Dose not recorded'}"
                )

            with st.form("medication_tracking_form"):

                prescription_id = st.selectbox(
                    "Prescription",
                    prescription_ids,
                    format_func=prescription_label,
                )

                col1, col2 = st.columns(2)

                with col1:

                    event_date = st.date_input(
                        "Event Date",
                        value=date.today(),
                    )

                    event_time = st.time_input("Event Time")

                with col2:

                    status = st.selectbox(
                        "Medication Status",
                        [
                            "Taken",
                            "Skipped",
                            "Missed",
                            "Not recorded",
                        ],
                    )

                notes = st.text_area(
                    "Notes",
                    placeholder="Optional notes about this event."
                )

                save_event = st.form_submit_button(
                    "Save Tracking Record",
                    type="primary",
                    use_container_width=True,
                )

            if save_event:

                matching_rx = prescriptions[
                    prescriptions["prescription_id"] == prescription_id
                ]

                if matching_rx.empty:

                    st.error("Invalid prescription selection.")

                else:

                    try:

                        insert_record(
                            "dose_events",
                            {
                                "prescription_id": prescription_id,
                                "patient_id": patient_id,
                                "event_date": event_date.isoformat(),
                                "event_time": event_time.strftime("%H:%M"),
                                "status": status,
                                "notes": notes.strip(),
                            }
                        )

                        log_action(
                            "Medication event recorded",
                            f"Patient ID: {patient_id}; "
                            f"Prescription ID: {prescription_id}"
                        )

                        st.success("Medication event saved.")

                    except Exception as e:
                        st.error("Could not save tracking record.")
                        st.exception(e)

            st.divider()
            st.subheader("Tracking History")

            events = get_dose_events(patient_id)

            if events.empty:

                show_empty_message("No tracking events recorded.")

            else:

                st.dataframe(
                    events[
                        [
                            "event_date",
                            "event_time",
                            "medicine_name",
                            "prescribed_dose",
                            "status",
                            "notes",
                        ]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )


# ============================================================
# 13. MEDICAL HISTORY
# ============================================================

elif page == "Medical History":

    page_header(
        "Medical History",
        "Maintain a dated record of documented patient events."
    )

    patients = get_patients()

    if patients.empty:

        show_empty_message("Register a patient first.")

    else:

        patient_id = st.selectbox(
            "Select Patient",
            patients["patient_id"].tolist(),
            format_func=patient_label,
        )

        st.subheader("Add History Entry")

        with st.form("history_form"):

            event_date = st.date_input(
                "Event Date",
                value=date.today(),
            )

            category = st.selectbox(
                "Category",
                [
                    "Consultation",
                    "Diagnosis recorded",
                    "Hospitalization",
                    "Procedure",
                    "Lab Report",
                    "Vaccination",
                    "Prescription",
                    "Registration",
                    "Other",
                ],
            )

            description = st.text_area(
                "Description *",
                placeholder="Enter documented information."
            )

            save_history = st.form_submit_button(
                "Add History Entry",
                type="primary",
                use_container_width=True,
            )

        if save_history:

            if not description.strip():

                st.error("Description is required.")

            else:

                try:

                    insert_record(
                        "history",
                        {
                            "patient_id": patient_id,
                            "event_date": event_date.isoformat(),
                            "category": category,
                            "description": description.strip(),
                        }
                    )

                    log_action(
                        "Medical history entry added",
                        f"Patient ID: {patient_id}"
                    )

                    st.success("History entry added.")

                except Exception as e:
                    st.error("Could not add history entry.")
                    st.exception(e)

        st.divider()
        st.subheader("Patient Timeline")

        history_df = get_history(patient_id)

        if history_df.empty:

            show_empty_message("No history entries available.")

        else:

            render_timeline(history_df)


# ============================================================
# 14. SAFETY REVIEW
# ============================================================

elif page == "Safety Review":

    page_header(
        "Safety & Data Quality Review",
        "Identify incomplete records that may need manual review."
    )

    st.warning(
        "This section checks data completeness only. "
        "It does not assess drug interactions, allergy compatibility, "
        "contraindications, dosage appropriateness, or clinical safety. "
        "A record with no flags is not necessarily safe."
    )

    patients = get_patients()
    prescriptions = query_df("SELECT * FROM prescriptions")

    issues = []

    for _, patient in patients.iterrows():

        pid = patient["patient_id"]
        name = patient["full_name"]

        if not str(patient["allergies"] or "").strip():

            issues.append({
                "Patient": name,
                "Patient ID": pid,
                "Record": "Allergy information",
                "Issue": "No allergy information recorded",
                "Review": (
                    "Confirm whether information is unknown "
                    "or not documented."
                ),
            })

        if not str(patient["medical_conditions"] or "").strip():

            issues.append({
                "Patient": name,
                "Patient ID": pid,
                "Record": "Medical conditions",
                "Issue": "No medical conditions recorded",
                "Review": "Check whether medical history has been reviewed.",
            })

    for _, rx in prescriptions.iterrows():

        patient = get_patient(rx["patient_id"])
        name = patient["full_name"] if patient is not None else "Unknown"

        if not str(rx["prescribed_dose"] or "").strip():

            issues.append({
                "Patient": name,
                "Patient ID": rx["patient_id"],
                "Record": f"Prescription #{rx['prescription_id']}",
                "Issue": "Dose information is missing",
                "Review": (
                    "Refer to the original Doctor-issued prescription."
                ),
            })

        if not str(rx["frequency"] or "").strip():

            issues.append({
                "Patient": name,
                "Patient ID": rx["patient_id"],
                "Record": f"Prescription #{rx['prescription_id']}",
                "Issue": "Frequency information is missing",
                "Review": (
                    "Refer to the original Doctor-issued prescription."
                ),
            })

        if not str(rx["Doctor_name"] or "").strip():

            issues.append({
                "Patient": name,
                "Patient ID": rx["patient_id"],
                "Record": f"Prescription #{rx['prescription_id']}",
                "Issue": "Doctor name is missing",
                "Review": "Check the source prescription.",
            })

    if issues:

        st.metric("Items Requiring Review", len(issues))

        st.dataframe(
            pd.DataFrame(issues),
            use_container_width=True,
            hide_index=True,
        )

    else:

        st.success(
            "No missing-field issues were identified by these limited checks."
        )

    st.caption(
        "These checks are not a clinical safety assessment. "
        "Always verify medication and allergy information against "
        "authoritative clinical records."
    )


# ============================================================
# 15. DATA MANAGEMENT
# ============================================================

elif page == "Data Management":

    page_header(
        "Data Management",
        "Database information, complete backups, exports, and restoration."
    )

    st.warning(
        "Use synthetic data only. This prototype has no authentication "
        "or production-grade access controls."
    )

    # DATABASE INFORMATION

    st.subheader("Database Information")

    if DB_PATH.exists():

        db_size = DB_PATH.stat().st_size
        size_kb = db_size / 1024

        col1, col2 = st.columns(2)

        col1.metric("Database File", DB_PATH.name)
        col2.metric("Database Size", f"{size_kb:.2f} KB")

        st.code(str(DB_PATH), language="text")

    else:

        st.error("Database file was not found.")

    st.caption(
        "The database is created when the application runs. "
        "It is not automatically stored in your GitHub repository. "
        "On hosting platforms with ephemeral storage, download backups "
        "regularly."
    )

    st.divider()

    # FULL DATABASE BACKUP

    st.subheader("Full Database Backup")

    st.write(
        "Download a complete SQLite backup containing all database tables."
    )

    if st.button("Prepare Database Backup", type="primary"):

        try:

            backup_buffer = io.BytesIO()

            with tempfile.NamedTemporaryFile(
                suffix=".db",
                delete=False
            ) as temp_file:

                backup_path = Path(temp_file.name)

            try:

                with get_connection() as source_conn:

                    backup_conn = sqlite3.connect(backup_path)

                    try:
                        source_conn.backup(backup_conn)
                    finally:
                        backup_conn.close()

                backup_bytes = backup_path.read_bytes()

                st.download_button(
                    "Download Complete Database Backup",
                    data=backup_bytes,
                    file_name=(
                        f"medifact_backup_"
                        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
                    ),
                    mime="application/octet-stream",
                    use_container_width=True,
                )

                st.success("Backup prepared successfully.")

            finally:

                if backup_path.exists():
                    backup_path.unlink()

        except Exception as e:

            st.error("Could not create the database backup.")
            st.exception(e)

    st.divider()

    # EXPORT ALL TABLES AS CSV ZIP

    st.subheader("Export All Database Records")

    st.write(
        "Export patient records, prescriptions, medication events, "
        "medical history, and audit logs as separate CSV files."
    )

    if st.button("Prepare Complete CSV Export"):

        try:

            tables = [
                "patients",
                "prescriptions",
                "dose_events",
                "history",
                "audit_log",
                "app_metadata",
            ]

            zip_buffer = io.BytesIO()

            with zipfile.ZipFile(
                zip_buffer,
                mode="w",
                compression=zipfile.ZIP_DEFLATED,
            ) as archive:

                for table in tables:

                    df = query_df(f'SELECT * FROM "{table}"')

                    archive.writestr(
                        f"{table}.csv",
                        df.to_csv(index=False),
                    )

            st.download_button(
                "Download Complete CSV Export",
                data=zip_buffer.getvalue(),
                file_name=(
                    f"medifact_export_"
                    f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
                ),
                mime="application/zip",
                use_container_width=True,
            )

            st.success("Complete CSV export prepared.")

        except Exception as e:

            st.error("Could not prepare the CSV export.")
            st.exception(e)

    st.divider()

    # RESTORE DATABASE

    st.subheader("Restore Database from Backup")

    st.warning(
        "Restoring a backup replaces the current database and its records. "
        "Download a backup of the current database before proceeding."
    )

    uploaded_backup = st.file_uploader(
        "Upload a MediFact SQLite backup",
        type=["db", "sqlite", "sqlite3"],
    )

    if uploaded_backup is not None:

        st.write(f"Selected file: {uploaded_backup.name}")

        confirm_restore = st.checkbox(
            "I understand that restoring this backup will replace "
            "the current database."
        )

        if st.button(
            "Restore Uploaded Database",
            disabled=not confirm_restore,
            type="primary",
        ):

            temp_restore = None
            temp_current = None

            try:

                # Save uploaded database.
                with tempfile.NamedTemporaryFile(
                    suffix=".db",
                    delete=False
                ) as temp_file:

                    temp_file.write(uploaded_backup.getvalue())
                    temp_restore = Path(temp_file.name)

                # Validate SQLite integrity and required tables.
                validation_conn = sqlite3.connect(temp_restore)

                try:

                    integrity = validation_conn.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0]

                    if integrity != "ok":
                        raise ValueError(
                            "The uploaded database failed its integrity check."
                        )

                    existing_tables = {
                        row[0]
                        for row in validation_conn.execute("""
                            SELECT name
                            FROM sqlite_master
                            WHERE type = 'table'
                        """).fetchall()
                    }

                    required_tables = {
                        "patients",
                        "prescriptions",
                        "dose_events",
                        "history",
                    }

                    missing_tables = required_tables - existing_tables

                    if missing_tables:
                        raise ValueError(
                            "The uploaded database is missing required tables: "
                            + ", ".join(sorted(missing_tables))
                        )

                finally:
                    validation_conn.close()

                # Back up current database before replacing it.
                if DB_PATH.exists():

                    with tempfile.NamedTemporaryFile(
                        suffix=".db",
                        delete=False
                    ) as temp_file:

                        temp_current = Path(temp_file.name)

                    with get_connection() as current_conn:

                        backup_conn = sqlite3.connect(temp_current)

                        try:
                            current_conn.backup(backup_conn)
                        finally:
                            backup_conn.close()

                # Replace current database.
                os.replace(temp_restore, DB_PATH)
                temp_restore = None

                try:

                    initialize_database()

                    log_action(
                        "Database restored",
                        f"Restored from: {uploaded_backup.name}"
                    )

                except Exception:

                    # Roll back to the previous database if migration fails.
                    if temp_current and temp_current.exists():
                        os.replace(temp_current, DB_PATH)
                        temp_current = None

                    raise

                st.success("Database restored successfully.")
                st.rerun()

            except Exception as e:

                st.error("Database restoration failed.")
                st.exception(e)

            finally:

                for temporary_path in [
                    temp_restore,
                    temp_current,
                ]:

                    if temporary_path and temporary_path.exists():
                        temporary_path.unlink()

    st.divider()

    # DATABASE TABLE OVERVIEW

    st.subheader("Database Table Overview")

    table_names = [
        "patients",
        "prescriptions",
        "dose_events",
        "history",
        "audit_log",
        "app_metadata",
    ]

    table_info = []

    for table in table_names:

        count = query_df(
            f'SELECT COUNT(*) AS total FROM "{table}"'
        ).iloc[0]["total"]

        table_info.append({
            "Table": table,
            "Records": int(count),
        })

    st.dataframe(
        pd.DataFrame(table_info),
        use_container_width=True,
        hide_index=True,
    )

    st.divider()

    st.subheader("Recent Audit Log")

    audit = query_df("""
        SELECT *
        FROM audit_log
        ORDER BY log_id DESC
        LIMIT 50
    """)

    if audit.empty:

        show_empty_message("No audit records available.")

    else:

        st.dataframe(
            audit,
            use_container_width=True,
            hide_index=True,
        )


# ============================================================
# 16. APPLICATION FOOTER
# ============================================================

st.divider()

st.caption(
    "MediFact is an information-management prototype, not a medical "
    "diagnostic or prescribing system. It does not verify medication "
    "safety or replace professional clinical judgment."
)
