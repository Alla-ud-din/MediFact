
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st
from contextlib import contextmanager


# =====================================================
# MEDIFACT CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="MediFact | Healthcare Management",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded"
)

DB_PATH = Path(__file__).parent / "medifact.db"


# =====================================================
# DATABASE
# =====================================================

@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")

    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database():
    with get_connection() as conn:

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
            created_at TEXT NOT NULL
        )
        """)

        conn.execute("""
        CREATE TABLE IF NOT EXISTS prescriptions (
            prescription_id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            clinician_name TEXT,
            prescription_date TEXT NOT NULL,
            medicine_name TEXT NOT NULL,
            prescribed_dose TEXT,
            frequency TEXT,
            duration TEXT,
            instructions TEXT,
            original_text TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(patient_id)
                REFERENCES patients(patient_id)
        )
        """)

        conn.execute("""
        CREATE TABLE IF NOT EXISTS dose_events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            prescription_id INTEGER NOT NULL,
            patient_id INTEGER NOT NULL,
            event_date TEXT NOT NULL,
            event_time TEXT NOT NULL,
            status TEXT NOT NULL,
            notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(prescription_id)
                REFERENCES prescriptions(prescription_id),
            FOREIGN KEY(patient_id)
                REFERENCES patients(patient_id)
        )
        """)

        conn.execute("""
        CREATE TABLE IF NOT EXISTS history (
            history_id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL,
            event_date TEXT NOT NULL,
            category TEXT NOT NULL,
            description TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(patient_id)
                REFERENCES patients(patient_id)
        )
        """)

        conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_patient_name
        ON patients(full_name)
        """)

        conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_prescription_patient
        ON prescriptions(patient_id)
        """)

        conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_history_patient
        ON history(patient_id)
        """)


initialize_database()


# =====================================================
# DATABASE HELPERS
# =====================================================

def query_df(query, params=()):
    with get_connection() as conn:
        return pd.read_sql_query(query, conn, params=params)


def execute_query(query, params=()):
    with get_connection() as conn:
        cursor = conn.execute(query, params)
        return cursor.lastrowid


def get_patients():
    return query_df("""
        SELECT patient_id, full_name
        FROM patients
        ORDER BY full_name
    """)


def patient_label(patient_id):
    patients = get_patients()
    match = patients[patients["patient_id"] == patient_id]

    if match.empty:
        return f"Patient {patient_id}"

    return f'{match.iloc[0]["full_name"]} (ID: {patient_id})'


def log_history(patient_id, category, description):
    execute_query("""
        INSERT INTO history (
            patient_id, event_date, category,
            description, created_at
        )
        VALUES (?, ?, ?, ?, ?)
    """, (
        patient_id,
        date.today().isoformat(),
        category,
        description,
        datetime.now().isoformat(timespec="seconds")
    ))





# =====================================================
# MEDIFACT THEME ENGINE
# =====================================================

if "theme" not in st.session_state:
    st.session_state.theme = "Light"

# Theme selection
with st.sidebar:
    st.divider()
    st.markdown("### Appearance")

    theme_choice = st.segmented_control(
        "Select theme",
        options=["Light", "Dark"],
        default=st.session_state.theme,
        key="theme_selector"
    )

    if theme_choice:
        st.session_state.theme = theme_choice

dark_mode = st.session_state.theme == "Dark"

if dark_mode:
    COLORS = {
        "background": "#0B1220",
        "sidebar": "#101C2D",
        "surface": "#162438",
        "surface2": "#1D3047",
        "text": "#E7EEF8",
        "muted": "#9AADC2",
        "primary": "#20C6B7",
        "border": "#2A3B50",
        "input": "#162438"
    }
else:
    COLORS = {
        "background": "#F3F7FB",
        "sidebar": "#102A43",
        "surface": "#FFFFFF",
        "surface2": "#EAF2F8",
        "text": "#18344D",
        "muted": "#627D98",
        "primary": "#078B83",
        "border": "#DCE6EF",
        "input": "#FFFFFF"
    }

st.markdown(f"""
<style>

@import url(
'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap'
);

:root {{
    color-scheme: {"dark" if dark_mode else "light"};
}}

html, body, [class*="css"] {{
    font-family: 'Inter', sans-serif;
}}

.stApp {{
    background: {COLORS["background"]};
    color: {COLORS["text"]};
}}

[data-testid="stHeader"] {{
    background: {COLORS["background"]};
}}

[data-testid="stSidebar"] {{
    background: {COLORS["sidebar"]};
    border-right: 1px solid {COLORS["border"]};
}}

[data-testid="stSidebar"] * {{
    color: #FFFFFF;
}}

[data-testid="stSidebar"] [data-baseweb="tab-list"] {{
    background: transparent;
}}

.main .block-container {{
    padding-top: 2.5rem;
    padding-bottom: 3rem;
    max-width: 1450px;
}}

h1, h2, h3, h4, p, label {{
    color: {COLORS["text"]};
}}

h1 {{
    font-weight: 800 !important;
    letter-spacing: -1.2px;
}}

h2, h3 {{
    font-weight: 700 !important;
    letter-spacing: -0.5px;
}}

.brand {{
    font-size: 38px;
    font-weight: 800;
    letter-spacing: -1.5px;
    color: {COLORS["primary"]};
}}

.subtitle {{
    color: {COLORS["muted"]};
    font-size: 15px;
    margin-bottom: 25px;
}}

[data-testid="stMetric"] {{
    background: {COLORS["surface"]};
    padding: 22px;
    border-radius: 16px;
    border: 1px solid {COLORS["border"]};
    box-shadow: 0 3px 12px rgba(0,0,0,0.04);
}}

[data-testid="stMetricLabel"] {{
    color: {COLORS["muted"]};
    font-weight: 600;
}}

[data-testid="stMetricValue"] {{
    color: {COLORS["text"]};
    font-weight: 800;
}}

div[data-testid="stForm"],
div[data-testid="stVerticalBlockBorderWrapper"] {{
    background: {COLORS["surface"]};
    border: 1px solid {COLORS["border"]};
    border-radius: 16px;
    padding: 14px;
}}

div[data-baseweb="input"] > div,
div[data-baseweb="select"] > div,
div[data-baseweb="textarea"] > div {{
    background: {COLORS["input"]};
    border-color: {COLORS["border"]};
    border-radius: 10px;
}}

input, textarea {{
    color: {COLORS["text"]} !important;
}}

.stButton > button,
.stFormSubmitButton > button {{
    background: {COLORS["primary"]};
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 0.6rem 1rem;
    font-weight: 700;
    transition: all 0.2s ease;
}}

.stButton > button:hover,
.stFormSubmitButton > button:hover {{
    filter: brightness(1.1);
    color: #FFFFFF;
    border: none;
}}

[data-testid="stDataFrame"] {{
    border: 1px solid {COLORS["border"]};
    border-radius: 12px;
    overflow: hidden;
}}

hr {{
    border-color: {COLORS["border"]};
}}

[data-testid="stAlert"] {{
    border-radius: 12px;
}}

</style>
""", unsafe_allow_html=True)




# =====================================================
# SIDEBAR NAVIGATION
# =====================================================

st.sidebar.markdown("## 🏥 MediFact")
st.sidebar.caption("Healthcare Information Workspace")

st.sidebar.divider()

pages = [
    "Dashboard",
    "Patient Directory",
    "Register Patient",
    "Prescriptions",
    "Medication Tracking",
    "Medical History",
    "Safety Review",
    "Data Management"
]

page = st.sidebar.radio("MAIN MENU", pages)

st.sidebar.divider()
st.sidebar.caption("MediFact Prototype v1.0")



# =====================================================
# DASHBOARD
# =====================================================

if page == "Dashboard":

    st.markdown(
        '<div class="brand">MediFact</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="subtitle">'
        'An organized workspace for patient information and medication records.'
        '</div>',
        unsafe_allow_html=True
    )

    total_patients = query_df(
        "SELECT COUNT(*) AS n FROM patients"
    ).iloc[0]["n"]

    total_prescriptions = query_df(
        "SELECT COUNT(*) AS n FROM prescriptions"
    ).iloc[0]["n"]

    total_events = query_df(
        "SELECT COUNT(*) AS n FROM dose_events"
    ).iloc[0]["n"]

    total_history = query_df(
        "SELECT COUNT(*) AS n FROM history"
    ).iloc[0]["n"]

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Total Patients", int(total_patients))
    c2.metric("Prescriptions", int(total_prescriptions))
    c3.metric("Medication Logs", int(total_events))
    c4.metric("History Events", int(total_history))

    st.divider()

    left, right = st.columns([1.5, 1])

    with left:
        st.subheader("Recently Registered Patients")

        recent = query_df("""
            SELECT patient_id, full_name, gender, blood_group
            FROM patients
            ORDER BY patient_id DESC
            LIMIT 5
        """)

        if recent.empty:
            st.info("No patients registered yet.")
        else:
            st.dataframe(
                recent,
                use_container_width=True,
                hide_index=True
            )

    with right:
        st.subheader("Quick Overview")

        st.write("**Patient records:**", int(total_patients))
        st.write("**Prescription records:**", int(total_prescriptions))
        st.write("**Dose tracking entries:**", int(total_events))

        st.info(
            "Use the sidebar to register patients, "
            "save prescriptions and maintain medical history."
        )

    st.markdown("""
    <div class="notice">
    Prototype notice: Use fictional patient information only.
    MediFact is not a diagnostic or prescribing system.
    </div>
    """, unsafe_allow_html=True)


# =====================================================
# REGISTER PATIENT
# =====================================================

elif page == "Register Patient":

    st.title("Register New Patient")
    st.caption("Create a patient profile.")

    with st.form("register_patient"):

        name = st.text_input("Full Name *")

        col1, col2 = st.columns(2)

        with col1:
            dob = st.date_input(
                "Date of Birth",
                value=None,
                min_value=date(1900, 1, 1),
                max_value=date.today()
            )

            gender = st.selectbox(
                "Gender",
                ["Not specified", "Male", "Female", "Other"]
            )

            blood = st.selectbox(
                "Blood Group",
                [
                    "Not specified", "A+", "A-", "B+", "B-",
                    "AB+", "AB-", "O+", "O-"
                ]
            )

        with col2:
            phone = st.text_input("Phone Number")
            email = st.text_input("Email Address")

        allergies = st.text_area("Known Allergies")
        conditions = st.text_area("Existing Medical Conditions")

        submitted = st.form_submit_button(
            "Save Patient",
            use_container_width=True
        )

        if submitted:

            if not name.strip():
                st.error("Patient name is required.")

            elif dob and dob > date.today():
                st.error("Date of birth cannot be in the future.")

            else:
                now = datetime.now().isoformat(timespec="seconds")

                patient_id = execute_query("""
                    INSERT INTO patients (
                        full_name, date_of_birth, gender,
                        blood_group, phone, email,
                        allergies, medical_conditions, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    name.strip(),
                    dob.isoformat() if dob else None,
                    gender,
                    blood,
                    phone.strip(),
                    email.strip(),
                    allergies.strip(),
                    conditions.strip(),
                    now
                ))

                log_history(
                    patient_id,
                    "Registration",
                    "Patient profile created."
                )

                st.success(
                    f"Patient registered successfully. ID: {patient_id}"
                )


# =====================================================
# PATIENT DIRECTORY
# =====================================================

elif page == "Patient Directory":

    st.title("Patient Directory")

    search = st.text_input(
        "Search by patient name, phone or patient ID"
    )

    patients = query_df("""
        SELECT patient_id, full_name, date_of_birth,
               gender, blood_group, phone, email
        FROM patients
        WHERE full_name LIKE ?
           OR phone LIKE ?
           OR CAST(patient_id AS TEXT) LIKE ?
        ORDER BY patient_id DESC
    """, (
        f"%{search}%",
        f"%{search}%",
        f"%{search}%"
    ))

    if patients.empty:
        st.info("No matching patient records found.")

    else:
        st.dataframe(
            patients,
            use_container_width=True,
            hide_index=True
        )

        selected_id = st.selectbox(
            "Select patient to view",
            patients["patient_id"].tolist(),
            format_func=patient_label
        )

        profile = query_df(
            "SELECT * FROM patients WHERE patient_id = ?",
            (selected_id,)
        ).iloc[0]

        st.divider()
        st.subheader("Patient Profile")

        st.write("**Patient ID:**", profile["patient_id"])
        st.write("**Name:**", profile["full_name"])
        st.write("**Date of birth:**", profile["date_of_birth"] or "Not recorded")
        st.write("**Gender:**", profile["gender"])
        st.write("**Blood group:**", profile["blood_group"])
        st.write("**Phone:**", profile["phone"])
        st.write("**Email:**", profile["email"])
        st.write("**Allergies:**", profile["allergies"] or "Not recorded")
        st.write("**Medical conditions:**",
                 profile["medical_conditions"] or "Not recorded")

        st.divider()
        st.subheader("Edit Patient Information")

        with st.form(f"edit_patient_{selected_id}"):

            new_name = st.text_input(
                "Full Name",
                value=profile["full_name"]
            )

            new_gender = st.selectbox(
                "Gender",
                ["Not specified", "Male", "Female", "Other"],
                index=(
                    ["Not specified", "Male", "Female", "Other"].index(
                        profile["gender"]
                    )
                    if profile["gender"] in
                    ["Not specified", "Male", "Female", "Other"]
                    else 0
                )
            )

            new_blood = st.selectbox(
                "Blood Group",
                [
                    "Not specified", "A+", "A-", "B+", "B-",
                    "AB+", "AB-", "O+", "O-"
                ],
                index=(
                    ["Not specified", "A+", "A-", "B+", "B-",
                     "AB+", "AB-", "O+", "O-"].index(profile["blood_group"])
                    if profile["blood_group"] in
                    ["Not specified", "A+", "A-", "B+", "B-",
                     "AB+", "AB-", "O+", "O-"]
                    else 0
                )
            )

            new_phone = st.text_input("Phone", value=profile["phone"] or "")
            new_email = st.text_input("Email", value=profile["email"] or "")
            new_allergies = st.text_area(
                "Allergies", value=profile["allergies"] or ""
            )
            new_conditions = st.text_area(
                "Medical Conditions",
                value=profile["medical_conditions"] or ""
            )

            save_changes = st.form_submit_button("Save Changes")

            if save_changes:

                if not new_name.strip():
                    st.error("Patient name is required.")

                else:
                    execute_query("""
                        UPDATE patients
                        SET full_name = ?, gender = ?,
                            blood_group = ?, phone = ?,
                            email = ?, allergies = ?,
                            medical_conditions = ?
                        WHERE patient_id = ?
                    """, (
                        new_name.strip(),
                        new_gender,
                        new_blood,
                        new_phone.strip(),
                        new_email.strip(),
                        new_allergies.strip(),
                        new_conditions.strip(),
                        selected_id
                    ))

                    log_history(
                        selected_id,
                        "Profile Update",
                        "Patient profile information updated."
                    )

                    st.success("Patient information updated.")
                    st.rerun()


# =====================================================
# PRESCRIPTION MANAGEMENT
# =====================================================

elif page == "Prescriptions":

    st.title("Prescription Management")
    st.caption("Record information from an existing clinician-issued prescription.")

    patients = get_patients()

    if patients.empty:
        st.warning("Register a patient before adding prescriptions.")

    else:

        patient_ids = patients["patient_id"].tolist()

        with st.form("prescription_form"):

            patient_id = st.selectbox(
                "Select Patient",
                patient_ids,
                format_func=patient_label
            )

            clinician = st.text_input("Prescribing Clinician")
            prescription_date = st.date_input(
                "Prescription Date",
                value=date.today()
            )

            medicine = st.text_input("Medicine Name *")
            dose = st.text_input(
                "Prescribed Dose",
                placeholder="Enter exactly as written by clinician"
            )

            col1, col2 = st.columns(2)

            with col1:
                frequency = st.text_input(
                    "Frequency",
                    placeholder="As written on prescription"
                )

            with col2:
                duration = st.text_input(
                    "Duration",
                    placeholder="As written on prescription"
                )

            instructions = st.text_area("Additional Instructions")
            original_text = st.text_area(
                "Original Prescription Text",
                help="Preserve the original wording for reference."
            )

            save_prescription = st.form_submit_button(
                "Save Prescription",
                use_container_width=True
            )

            if save_prescription:

                if not medicine.strip():
                    st.error("Medicine name is required.")

                elif prescription_date > date.today():
                    st.error("Prescription date cannot be in the future.")

                else:
                    prescription_id = execute_query("""
                        INSERT INTO prescriptions (
                            patient_id, clinician_name,
                            prescription_date, medicine_name,
                            prescribed_dose, frequency,
                            duration, instructions,
                            original_text, created_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        patient_id,
                        clinician.strip(),
                        prescription_date.isoformat(),
                        medicine.strip(),
                        dose.strip(),
                        frequency.strip(),
                        duration.strip(),
                        instructions.strip(),
                        original_text.strip(),
                        datetime.now().isoformat(timespec="seconds")
                    ))

                    log_history(
                        patient_id,
                        "Prescription",
                        f"Prescription recorded: {medicine.strip()}"
                    )

                    st.success(
                        f"Prescription saved. Record ID: {prescription_id}"
                    )

        st.divider()
        st.subheader("Existing Prescriptions")

        records = query_df("""
            SELECT p.prescription_id, p.patient_id,
                   pt.full_name, p.prescription_date,
                   p.medicine_name, p.prescribed_dose,
                   p.frequency, p.duration, p.clinician_name
            FROM prescriptions p
            JOIN patients pt
              ON p.patient_id = pt.patient_id
            ORDER BY p.prescription_id DESC
        """)

        if records.empty:
            st.info("No prescriptions recorded yet.")
        else:
            st.dataframe(
                records,
                use_container_width=True,
                hide_index=True
            )


# =====================================================
# MEDICATION TRACKING
# =====================================================

elif page == "Medication Tracking":

    st.title("Medication Tracking")

    st.info(
        "Only record medication instructions and schedules "
        "provided by an authorized clinician. MediFact does not "
        "calculate or recommend doses."
    )

    records = query_df("""
        SELECT prescription_id, patient_id, medicine_name,
               prescribed_dose, frequency, duration
        FROM prescriptions
        ORDER BY prescription_id DESC
    """)

    if records.empty:
        st.warning("Add a prescription before tracking medication.")

    else:

        prescription_ids = records["prescription_id"].tolist()

        selected_prescription = st.selectbox(
            "Select Prescription",
            prescription_ids,
            format_func=lambda x: (
                f'{records.loc[records.prescription_id == x, "medicine_name"].iloc[0]} '
                f'(Prescription #{x})'
            )
        )

        selected = records[
            records["prescription_id"] == selected_prescription
        ].iloc[0]

        st.write("**Patient:**", patient_label(selected["patient_id"]))
        st.write("**Medicine:**", selected["medicine_name"])
        st.write("**Prescribed dose:**",
                 selected["prescribed_dose"] or "Not recorded")
        st.write("**Frequency:**",
                 selected["frequency"] or "Not recorded")

        st.divider()

        with st.form("dose_event_form"):

            event_date = st.date_input(
                "Record Date",
                value=date.today()
            )

            event_time = st.time_input(
                "Record Time"
            )

            status = st.selectbox(
                "Medication Status",
                ["Taken", "Skipped", "Missed", "Not recorded"]
            )

            notes = st.text_area("Notes")

            save_event = st.form_submit_button("Save Tracking Entry")

            if save_event:

                execute_query("""
                    INSERT INTO dose_events (
                        prescription_id, patient_id,
                        event_date, event_time, status,
                        notes, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    int(selected["prescription_id"]),
                    int(selected["patient_id"]),
                    event_date.isoformat(),
                    event_time.strftime("%H:%M"),
                    status,
                    notes.strip(),
                    datetime.now().isoformat(timespec="seconds")
                ))

                log_history(
                    int(selected["patient_id"]),
                    "Medication Tracking",
                    f'{selected["medicine_name"]}: {status}'
                )

                st.success("Medication tracking entry saved.")

        st.divider()
        st.subheader("Tracking History")

        tracking = query_df("""
            SELECT event_date, event_time,
                   medicine_name, status, notes
            FROM dose_events d
            JOIN prescriptions p
              ON d.prescription_id = p.prescription_id
            ORDER BY event_id DESC
        """)

        if tracking.empty:
            st.info("No medication tracking entries.")
        else:
            st.dataframe(
                tracking,
                use_container_width=True,
                hide_index=True
            )


# =====================================================
# MEDICAL HISTORY
# =====================================================

elif page == "Medical History":

    st.title("Medical History")
    st.caption("Maintain a chronological record of patient events.")

    patients = get_patients()

    if patients.empty:
        st.warning("Register a patient first.")

    else:

        patient_ids = patients["patient_id"].tolist()

        selected_id = st.selectbox(
            "Select Patient",
            patient_ids,
            format_func=patient_label
        )

        with st.form("history_form"):

            event_date = st.date_input(
                "Event Date",
                value=date.today()
            )

            category = st.selectbox(
                "Event Category",
                [
                    "Consultation",
                    "Diagnosis recorded by clinician",
                    "Procedure",
                    "Hospitalization",
                    "Allergy",
                    "Vaccination",
                    "Other"
                ]
            )

            description = st.text_area("Event Description")

            add_event = st.form_submit_button("Add History Event")

            if add_event:

                if not description.strip():
                    st.error("Please enter an event description.")

                else:
                    execute_query("""
                        INSERT INTO history (
                            patient_id, event_date,
                            category, description, created_at
                        )
                        VALUES (?, ?, ?, ?, ?)
                    """, (
                        selected_id,
                        event_date.isoformat(),
                        category,
                        description.strip(),
                        datetime.now().isoformat(timespec="seconds")
                    ))

                    st.success("Medical history event saved.")

        st.divider()
        st.subheader("Patient Timeline")

        timeline = query_df("""
            SELECT event_date, category, description
            FROM history
            WHERE patient_id = ?
            ORDER BY event_date DESC, history_id DESC
        """, (selected_id,))

        if timeline.empty:
            st.info("No medical history events found.")

        else:
            for _, event in timeline.iterrows():
                with st.container(border=True):
                    st.markdown(
                        f"**{event['category']}**"
                    )
                    st.caption(event["event_date"])
                    st.write(event["description"])


# =====================================================
# BASIC SAFETY AND DATA QUALITY REVIEW
# =====================================================

elif page == "Safety Review":

    st.title("Safety & Data Quality Review")

    st.warning(
        "This is a limited rule-based review. It is not a "
        "drug-interaction checker, allergy clearance system, "
        "or clinical safety assessment."
    )

    patients = query_df("""
        SELECT patient_id, full_name, allergies
        FROM patients
        ORDER BY full_name
    """)

    prescriptions = query_df("""
        SELECT prescription_id, patient_id,
               medicine_name, prescribed_dose,
               prescription_date, frequency
        FROM prescriptions
    """)

    if patients.empty:
        st.info("No patient records available.")

    else:

        flags = []

        for _, patient in patients.iterrows():

            patient_id = patient["patient_id"]
            allergy_text = str(patient["allergies"] or "").strip()

            patient_meds = prescriptions[
                prescriptions["patient_id"] == patient_id
            ]

            if not allergy_text:
                flags.append({
                    "Patient": patient["full_name"],
                    "Review item": "Allergy information not recorded",
                    "Details": "Confirm allergy history with the patient or clinician."
                })

            for _, prescription in patient_meds.iterrows():

                medicine = str(prescription["medicine_name"]).strip()

                if not str(prescription["prescribed_dose"] or "").strip():
                    flags.append({
                        "Patient": patient["full_name"],
                        "Review item": "Dose information missing",
                        "Details": f"Prescription for {medicine} needs review."
                    })

                if not str(prescription["frequency"] or "").strip():
                    flags.append({
                        "Patient": patient["full_name"],
                        "Review item": "Frequency information missing",
                        "Details": f"Prescription for {medicine} needs review."
                    })

                # Conservative text matching only.
                # This does not establish a clinical allergy.
                if allergy_text and medicine:
                    if medicine.casefold() in allergy_text.casefold():
                        flags.append({
                            "Patient": patient["full_name"],
                            "Review item": "Possible allergy text match",
                            "Details": (
                                f"Medicine '{medicine}' appears in the "
                                "patient's allergy text. Verify urgently "
                                "with a qualified clinician."
                            )
                        })

        if flags:

            st.metric("Items requiring review", len(flags))

            st.dataframe(
                pd.DataFrame(flags),
                use_container_width=True,
                hide_index=True
            )

        else:
            st.info(
                "No items were flagged by these limited rules. "
                "This does NOT mean the prescriptions or medicines "
                "are clinically safe."
            )


# =====================================================
# DATA MANAGEMENT
# =====================================================

elif page == "Data Management":

    st.title("Data Management & Backup")

    st.warning(
        "This prototype stores data in a local SQLite database. "
        "On temporary cloud hosting, data may be lost when the "
        "hosting environment is replaced or reset."
    )

    if DB_PATH.exists():

        st.write("Database file:", DB_PATH.name)
        st.write(
            "Database size:",
            f"{DB_PATH.stat().st_size / 1024:.2f} KB"
        )

        with open(DB_PATH, "rb") as file:
            database_bytes = file.read()

        st.download_button(
            "Download Database Backup",
            data=database_bytes,
            file_name="medifact_backup.db",
            mime="application/octet-stream",
            use_container_width=True
        )

    st.divider()
    st.subheader("Export Patient Directory")

    patient_export = query_df(
        "SELECT * FROM patients ORDER BY patient_id"
    )

    if not patient_export.empty:

        csv_data = patient_export.to_csv(index=False).encode("utf-8")

        st.download_button(
            "Download Patient Records (CSV)",
            data=csv_data,
            file_name="medifact_patients.csv",
            mime="text/csv",
            use_container_width=True
        )

    else:
        st.info("No patient records available for export.")


# =====================================================
# GLOBAL FOOTER
# =====================================================

st.sidebar.divider()
st.sidebar.caption("MediFact © 2026")
st.sidebar.caption("Healthcare information management prototype")
