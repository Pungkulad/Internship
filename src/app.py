# ============================================================================
# app.py — ไฟล์หลักของแอป "Shift Productivity Dashboard"
# ============================================================================
# ไฟล์นี้คือหน้าตาของแอปทั้งหมด (UI) เขียนด้วย Streamlit เป็นแอปหน้าเดียวแบ่งเป็น 6 แท็บ
# รับไฟล์ export ข้อมูลการผลิตดิบ (CSV/XLSX) มาวิเคราะห์ว่าแต่ละกะ (Shift A / Shift C)
# ทำงานได้ตามแผนแค่ไหน เสียเวลาไปกับ downtime เท่าไหร่ แยกได้ทั้งตามพนักงานและตามเครื่องจักร
#
# ไฟล์นี้เรียกใช้อีก 2 ไฟล์เป็น module ธรรมดา ไม่มี state ร่วมกันนอกจาก argument ที่ส่งให้กัน:
#   - data_processing.py -> โหลด/ทำความสะอาดข้อมูล + คำนวณตัวเลข NAT/IOT/NOT ทั้งหมด (ไม่มี UI)
#   - components.py       -> รับ DataFrame ที่คำนวณเสร็จแล้ว มาแปลงเป็นกราฟ Plotly (ไม่มี UI, ไม่แตะข้อมูลดิบ)
#
# โครงสร้างไฟล์นี้ (อ่านจากบนลงล่างตามนี้ได้เลย):
#   1) ตั้งค่าเริ่มต้น + session_state ของแผนกต่าง ๆ (Operator/Technician/Supervisor/SUB/MJT/Excluded)
#   2) ฟังก์ชันช่วยจัดการรหัสพนักงาน + sync ระหว่างแผนก (ใช้ทั้ง Sidebar และ Tab 6)
#   3) ส่วนอัปโหลดไฟล์ + ตัวกรองใน Sidebar (ช่วงวันที่, กะ, ชั่วโมงทำงานฐาน)
#   4) ทั้ง 6 แท็บ: Technician Overview / by Employee / Machine Overview / by Machine / Report / Settings
#
# ตัวเลขหลักที่ใช้ทั่วทั้งไฟล์ (คำนวณจริงอยู่ใน data_processing.py):
#   NAT = เวลาที่ควรทำงาน, IOT = เวลาตามแผน, NOT = เวลาที่ทำงานจริง,
#   Disaster Downtime = downtime ที่ไม่ได้วางแผน + เวลา setup,
#   Loss Time / Overtime = ส่วนต่างระหว่าง Actual Down Time กับ Disaster Downtime (มีได้แค่อย่างเดียวต่อแถว)
# ============================================================================
import streamlit as st
import pandas as pd
import data_processing
import components
import plotly.graph_objects as go
import os
import json

st.set_page_config(page_title="Shift Productivity Dashboard", layout="wide")

st.title("Enterprise Productivity & Time Analysis Dashboard")
st.markdown("Multi-Dimensional Workforce and Equipment Time Efficiency Analysis System")

# session state: ตั้งค่าแผนกต่าง ๆ
# ค่า default เลข 4 หลักท้าย แยกตามกะ (Operator กับ Technician)
_DEFAULT_OPERATOR_SHIFT_A  = ['0431','2130','0053','2309','2312','2453','2607','2807']
_DEFAULT_OPERATOR_SHIFT_C  = ['0515','0550','1040','2190','2323','2456','2647','2808']
_DEFAULT_TECH_SHIFT_A      = ['0093','1343','1530','2182','2310','2381','2382','2543','2829']
_DEFAULT_TECH_SHIFT_C      = ['0254','1187','1462','2185','2325','2383','2458','2691','2830']
_DEFAULT_SUPERVISOR_CODES  = ['CM0374', 'BM0515']

# ชื่อช่างเทคนิค แมปจากเลข 4 หลักท้าย — เก็บ ID ไว้เผื่อใช้ทีหลัง
TECHNICIAN_NAME_MAP = {
    '0093': 'สมคิด สุนทร', '1343': 'สมคิด พิมพา',  '1530': 'สายันต์',
    '2182': 'ปวีณา',        '2310': 'มัสยา',        '2381': 'บุญช่วย',
    '2382': 'มุกดา',        '2543': 'ศุทธินี',      '2829': 'สิทธิชัย',
    '0254': 'พิเชษฐ์',     '1187': 'สมยศ',          '1462': 'ราชัน',
    '2185': 'สุภาพร',       '2325': 'พิสิทธิ์',     '2383': 'เฉลิมพล',
    '2458': 'สุวารินทร์',  '2691': 'ชลธิดา',       '2830': 'ดปัสวิน',
}

def _tech_display_name(emp_code):
    """แปลงรหัสพนักงาน → ชื่อช่างเทคนิค โดยเทียบจากเลข 4 หลักท้าย"""
    s = str(emp_code).strip()
    suffix = s[-4:] if len(s) >= 4 else s
    return TECHNICIAN_NAME_MAP.get(suffix, emp_code)

# ==========================================
# persistence: เซฟรายชื่อช่างที่เพิ่มเองลงไฟล์ ไม่งั้น session จบแล้วหายหมด
# ==========================================
_TECH_ADDITIONS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tech_name_additions.json")

def _load_tech_name_additions():
    """โหลดรายชื่อช่างเทคนิคที่เคยเพิ่มไว้จากไฟล์ — คืนค่า dict: {suffix: {'name':..., 'shift':...}}"""
    try:
        with open(_TECH_ADDITIONS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def _save_tech_name_additions(data):
    """บันทึกรายชื่อช่างเทคนิคที่เพิ่มเองลงไฟล์ เพื่อใช้งานในครั้งถัดไป"""
    try:
        with open(_TECH_ADDITIONS_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


if 'dept_operator_shift_a' not in st.session_state:
    st.session_state['dept_operator_shift_a'] = list(_DEFAULT_OPERATOR_SHIFT_A)
if 'dept_operator_shift_c' not in st.session_state:
    st.session_state['dept_operator_shift_c'] = list(_DEFAULT_OPERATOR_SHIFT_C)
if 'dept_tech_shift_a' not in st.session_state:
    st.session_state['dept_tech_shift_a'] = list(_DEFAULT_TECH_SHIFT_A)
if 'dept_tech_shift_c' not in st.session_state:
    st.session_state['dept_tech_shift_c'] = list(_DEFAULT_TECH_SHIFT_C)
if 'dept_supervisor_codes' not in st.session_state:
    st.session_state['dept_supervisor_codes'] = list(_DEFAULT_SUPERVISOR_CODES)
if 'dept_excluded_codes' not in st.session_state:
    st.session_state['dept_excluded_codes'] = []
# ตัวนับเวอร์ชันของ multiselect widget — เอาไปต่อท้าย key
# พอ +1 (ตอน reset หรือย้ายรหัส) Streamlit จะสร้าง widget ใหม่ทั้งหมดจาก default ที่ตั้งไว้
# ไม่งั้นมันจะจำค่าเก่าที่ widget เคยเซ็ตไว้เอง ไม่ยอมอัปเดต
if '_dept_widget_version' not in st.session_state:
    st.session_state['_dept_widget_version'] = 0
# SUB กับ MJT: เดิมเช็คจากรูปแบบรหัสอัตโนมัติล้วน ๆ แก้ไม่ได้
# ตอนนี้เพิ่มให้ user กำหนดเองได้ ส่วนรหัสที่ไม่ได้ระบุก็ fallback ไปเช็คแบบเดิม
if 'dept_sub_codes' not in st.session_state:
    st.session_state['dept_sub_codes'] = []
if 'dept_mjt_codes' not in st.session_state:
    st.session_state['dept_mjt_codes'] = []

# โหลดรายชื่อช่างที่เคยเพิ่มไว้ (ถ้ามีไฟล์) เข้า session_state ตอนแอปเริ่ม — ทำแค่ครั้งเดียวต่อ session
if '_tech_name_additions' not in st.session_state:
    _persisted_tech_additions = _load_tech_name_additions()
    st.session_state['_tech_name_additions'] = {
        _sfx: _info.get('name', '') for _sfx, _info in _persisted_tech_additions.items()
    }
    for _sfx, _info in _persisted_tech_additions.items():
        _shift = _info.get('shift')
        if _shift == 'Shift A' and _sfx not in st.session_state['dept_tech_shift_a']:
            st.session_state['dept_tech_shift_a'].append(_sfx)
        elif _shift == 'Shift C' and _sfx not in st.session_state['dept_tech_shift_c']:
            st.session_state['dept_tech_shift_c'].append(_sfx)

# party move/sync: ย้ายรหัสจากฝ่ายหนึ่งไปฝ่ายอื่น แล้วลบออกจากฝ่ายเดิมให้อัตโนมัติ กันรหัสซ้ำหลายฝ่าย
# กลุ่มที่เก็บรหัสเต็ม (full code)
FULLCODE_PARTY_KEYS = [
    'dept_supervisor_codes',
    'dept_sub_codes',
    'dept_mjt_codes',
    'dept_excluded_codes',
]
# กลุ่มที่เก็บแค่ suffix 4 หลัก — Technician / Operator
SUFFIX_PARTY_KEYS = [
    'dept_tech_shift_a',
    'dept_tech_shift_c',
    'dept_operator_shift_a',
    'dept_operator_shift_c',
]
ALL_PARTY_KEYS = FULLCODE_PARTY_KEYS + SUFFIX_PARTY_KEYS

def _suffix4(code):
    code = str(code).strip()
    return code[-4:] if len(code) >= 4 else code

def _sync_party_move(changed_key, new_codes):
    """
    บันทึก new_codes ลงใน session_state[changed_key] แล้วลบรหัสเหล่านั้นออกจาก
    ฝ่ายอื่น ๆ ทั้งหมดที่อาจมีอยู่ — ทำให้การ "ย้าย" รหัสจากฝ่าย A ไปฝ่าย B
    ลบรหัสนั้นออกจากฝ่าย A โดยอัตโนมัติ ไม่ทิ้งรายการซ้ำซ้อนไว้

    - ฝ่ายที่เก็บรหัสเต็ม (Supervisor / SUB / MJT / Excluded) เทียบกันแบบตรงตัวเป๊ะ
    - ฝ่ายที่เก็บ suffix (Technician / Operator) เทียบกันด้วยเลข 4 หลักท้าย ซึ่งตรงกับ
      วิธีที่ระบบใช้จำแนก Technician/Operator อยู่แล้วทั่วทั้งแอป ทำให้ย้ายข้าม
      ระหว่างฝ่ายรหัสเต็มกับฝ่าย suffix ได้อย่างถูกต้องด้วย
    """
    new_codes = [str(c).strip() for c in new_codes if str(c).strip()]
    st.session_state[changed_key] = new_codes
    if not new_codes:
        return

    changed_is_fullcode = changed_key in FULLCODE_PARTY_KEYS
    new_set = set(new_codes)
    new_suffixes = set(_suffix4(c) for c in new_codes)

    # ครอบครัวของกะ — ในครอบครัวเดียวกัน (เช่น tech-A กับ tech-C) ให้ suffix อยู่ 2 รายการพร้อมกันได้
    # (เผื่อพนักงานทำ 2 กะ) เลยไม่ลบข้ามกันเองในครอบครัว แต่ถ้าย้ายข้ามบทบาทจริง ๆ (Tech -> Operator/Supervisor) ต้องลบ
    _TECH_FAMILY = {'dept_tech_shift_a', 'dept_tech_shift_c'}
    _OP_FAMILY   = {'dept_operator_shift_a', 'dept_operator_shift_c'}

    def _same_family(k1, k2):
        return (k1 in _TECH_FAMILY and k2 in _TECH_FAMILY) or \
               (k1 in _OP_FAMILY   and k2 in _OP_FAMILY)

    for k in ALL_PARTY_KEYS:
        if k == changed_key:
            continue
        existing = st.session_state.get(k, [])
        k_is_fullcode = k in FULLCODE_PARTY_KEYS

        if k_is_fullcode and changed_is_fullcode:
            filtered = [c for c in existing if c not in new_set]
        elif k_is_fullcode and not changed_is_fullcode:
            filtered = [c for c in existing if _suffix4(c) not in new_set]
        elif (not k_is_fullcode) and changed_is_fullcode:
            filtered = [c for c in existing if c not in new_suffixes]
        else:
            # สอง key นี้เป็น suffix-based ทั้งคู่ — ลบแค่ข้ามบทบาท ไม่ลบกันเองในครอบครัวกะ
            if _same_family(changed_key, k):
                continue  # อยู่ 2 กะในครอบครัวเดียวกันได้ ไม่ต้องลบ
            filtered = [c for c in existing if c not in new_set]

        if len(filtered) != len(existing):
            st.session_state[k] = filtered

# key ของ multiselect ทุกตัวที่ผูกกับรายชื่อฝ่ายต่าง ๆ — ใช้ตอนต้องบังคับ widget รีเฟรชตาม session_state ล่าสุด
_PARTY_WIDGET_KEYS = [
    'technician_multiselect',
    'sup_multiselect', 'tech_a_multiselect', 'tech_c_multiselect',
    'op_a_multiselect', 'op_c_multiselect',
    'sub_multiselect', 'mjt_multiselect', 'excl_multiselect',
]

# เคลียร์ pending move ที่ค้างจากรอบก่อน (ถ้ามี) ก่อนสร้าง widget ไหนในรอบนี้เลย
# ต้องทำก่อน ไม่งั้น Streamlit error เพราะมันห้ามตั้ง session_state ของ widget ที่สร้างไปแล้วในรอบเดียวกัน
_pending_move = st.session_state.pop('_pending_party_move', None)
if _pending_move:
    _changed_key, _new_codes, _changed_label = _pending_move
    _sync_party_move(_changed_key, _new_codes)
    for _k in _PARTY_WIDGET_KEYS:
        st.session_state.pop(_k, None)
    st.session_state['_dept_widget_version'] += 1

if st.session_state.pop('_pending_dept_reset', False):
    st.session_state['dept_operator_shift_a'] = list(_DEFAULT_OPERATOR_SHIFT_A)
    st.session_state['dept_operator_shift_c'] = list(_DEFAULT_OPERATOR_SHIFT_C)
    st.session_state['dept_tech_shift_a']     = list(_DEFAULT_TECH_SHIFT_A)
    st.session_state['dept_tech_shift_c']     = list(_DEFAULT_TECH_SHIFT_C)
    st.session_state['dept_supervisor_codes'] = list(_DEFAULT_SUPERVISOR_CODES)
    st.session_state['dept_excluded_codes']   = []
    st.session_state['dept_sub_codes']        = []
    st.session_state['dept_mjt_codes']        = []
    for _k in _PARTY_WIDGET_KEYS:
        st.session_state.pop(_k, None)
    st.session_state['_dept_widget_version'] += 1
    st.session_state['_dept_reset_done'] = True

# helper: เช็คว่ารหัสนี้เป็น Technician มั้ย (เช็คจาก session_state)
def _is_tech_from_session(emp_code):
    suffix = str(emp_code).strip()[-4:] if len(str(emp_code).strip()) >= 4 else ''
    all_tech = set(st.session_state['dept_tech_shift_a'] + st.session_state['dept_tech_shift_c'])
    return suffix in all_tech

# helper: ดึงรหัส Technician ทั้งหมดจาก session_state
def _get_tech_codes_from_session(employee_series):
    all_tech_suffixes = set(st.session_state['dept_tech_shift_a'] + st.session_state['dept_tech_shift_c'])
    result = []
    for c in employee_series.dropna().unique():
        suffix = str(c).strip()[-4:] if len(str(c).strip()) >= 4 else ''
        if suffix in all_tech_suffixes:
            result.append(c)
    return sorted(result)

# helper: เช็คว่ารหัสนี้อยู่แผนกไหน -> คืน dict มี dept, shift, warning
def _classify_employee(emp_code):
    code = str(emp_code).strip()
    sup_codes = st.session_state['dept_supervisor_codes']
    excluded  = st.session_state['dept_excluded_codes']

    if code in excluded:
        return {'dept': 'Excluded', 'shift': None, 'warning': None}

    if code in sup_codes:
        return {'dept': 'Forman', 'shift': None, 'warning': None}

    # เอา suffix 4 หลักท้ายมาก่อน
    import re as _re
    digits_only = _re.sub(r'\D', '', code)  # เอาแต่ตัวเลข ตัดตัวอักษรทิ้ง

    suffix4 = code[-4:] if len(code) >= 4 else code

    # เช็ค Technician จาก session_state ก่อน
    tech_a = set(st.session_state['dept_tech_shift_a'])
    tech_c = set(st.session_state['dept_tech_shift_c'])
    op_a   = set(st.session_state['dept_operator_shift_a'])
    op_c   = set(st.session_state['dept_operator_shift_c'])

    if suffix4 in tech_a and suffix4 in tech_c:
        return {'dept': 'Technician', 'shift': 'Shift A & C', 'warning': None}
    if suffix4 in tech_a:
        return {'dept': 'Technician', 'shift': 'Shift A', 'warning': None}
    if suffix4 in tech_c:
        return {'dept': 'Technician', 'shift': 'Shift C', 'warning': None}
    if suffix4 in op_a and suffix4 in op_c:
        return {'dept': 'Operator', 'shift': 'Shift A & C', 'warning': None}
    if suffix4 in op_a:
        return {'dept': 'Operator', 'shift': 'Shift A', 'warning': None}
    if suffix4 in op_c:
        return {'dept': 'Operator', 'shift': 'Shift C', 'warning': None}

    # เช็ครายการ SUB / MJT ที่ user กำหนดเองก่อน ถ้าไม่มีค่อย fallback ไปเดาแบบอัตโนมัติ
    if code in set(st.session_state.get('dept_sub_codes', [])):
        return {'dept': 'SUB', 'shift': None, 'warning': None}
    if code in set(st.session_state.get('dept_mjt_codes', [])):
        return {'dept': 'MJT', 'shift': None, 'warning': None}

    # SUB: เดาว่าเป็นเลขล้วน 5+ หลัก หรือขึ้นต้นด้วยเลข
    if _re.match(r'^\d', code):
        if len(digits_only) >= 5:
            return {'dept': 'SUB', 'shift': None, 'warning': None}
        else:
            return {'dept': 'SUB', 'shift': None,
                    'warning': f"รหัส '{code}' ถูกจัดอยู่ในฝ่าย SUB แต่มีตัวเลขน้อยกว่า 5 หลัก ({len(digits_only)} หลัก) — กรุณาตรวจสอบ"}

    # MJT: ขึ้นต้นด้วยตัวอักษร 2 ตัว หรือมีเลข 4 ตัวที่ไม่ตรงกับ Technician/Operator
    if _re.match(r'^[A-Za-z]{2}', code):
        return {'dept': 'MJT', 'shift': None, 'warning': None}

    if len(digits_only) == 4:
        return {'dept': 'MJT', 'shift': None,
                'warning': f"รหัส '{code}' ถูกจัดอยู่ในฝ่าย MJT เนื่องจากมีตัวเลข 4 หลักแต่ไม่ตรงกับรายชื่อ Operator/Technician — กรุณาตรวจสอบ"}

    return {'dept': 'Unknown', 'shift': None, 'warning': f"ไม่สามารถจัดหมวดหมู่รหัส '{code}' ได้ — กรุณาตรวจสอบใน Tab Settings"}

DOWNTIME_PLAN_CODES = [
    'MC-PAD-5', 'MC-PAD-9', 'OT-PAD-3', 'OT-PAD-4',
    'OT-PAD-5', 'OT-PAD13', 'OT-PAD17', 'OT-PAD18']

st.sidebar.header("File Import Section")
uploaded_file = st.sidebar.file_uploader("Upload File (CSV, XLSX, XLS)", type=["csv", "xlsx", "xls"])

if uploaded_file is not None:
    raw_df = data_processing.load_file(uploaded_file)
    df = data_processing.process_data(raw_df)

    if df is not None and not df.empty:

        # เลือกพนักงานแผนก Technician
        all_employee_codes_master = sorted(df['Employee'].dropna().unique()) if 'Employee' in df.columns else []
        auto_detected_technician_codes = _get_tech_codes_from_session(df['Employee']) if 'Employee' in df.columns else []
        technician_codes_selected = [c for c in auto_detected_technician_codes if c in all_employee_codes_master]

        # เอา TECHNICIAN_NAME_MAP มารวมกับรายการที่เพิ่มเองใน session
        _tech_name_map_sidebar = dict(TECHNICIAN_NAME_MAP)
        _tech_name_map_sidebar.update(st.session_state.get('_tech_name_additions', {}))

        # sidebar: multiselect เลือกช่างแยกตามกะ — เลือกจากพนักงานทุกคนในไฟล์ได้เลย ไม่ต้องมีชื่ออยู่แล้ว
        # ผูก session_state เดียวกับ Tab 6 ผ่าน _sync_party_move ตัวเดิม เพิ่ม/ลบที่นี่ก็ sync กับ Settings ให้
        # ถ้าเลือกคนที่ยังไม่มีชื่อ ระบบจะสร้างแถวว่างไว้ให้ใน Settings เลย แล้วเตือนให้ไปกรอกชื่อ
        # (Streamlit สลับ tab ให้อัตโนมัติไม่ได้ เลยแก้ปัญหาด้วยการเตือน + เตรียมแถวไว้ก่อนแทน)
        _tech_suffix_options_sidebar = sorted(set(_suffix4(c) for c in all_employee_codes_master)
            | set(_tech_name_map_sidebar.keys())
            | set(st.session_state['dept_tech_shift_a'])
            | set(st.session_state['dept_tech_shift_c']))

        def _sb_tech_label(_sfx):
            _nm = _tech_name_map_sidebar.get(_sfx) or '(ยังไม่ระบุชื่อ)'
            return f"{_sfx} - {_nm}"

        with st.sidebar.expander("Technician Department Settings", expanded=False):
            st.caption("เลือกพนักงานคนใดก็ได้จากไฟล์ — ถ้าเลือกคนที่ยังไม่มีชื่อ กรุณาไปเพิ่มชื่อที่ Settings")
            for _sb_shift, _sb_key, _sb_widget_key in [
                ("Shift A", "dept_tech_shift_a", "tech_a_sidebar_multiselect"),
                ("Shift C", "dept_tech_shift_c", "tech_c_sidebar_multiselect"),
            ]:
                st.caption(_sb_shift)
                _sb_default = [s for s in st.session_state[_sb_key] if s in _tech_suffix_options_sidebar]
                _sb_selected = st.multiselect(
                    f"Technician {_sb_shift}",
                    options=_tech_suffix_options_sidebar,
                    default=_sb_default,
                    format_func=_sb_tech_label,
                    key=f"{_sb_widget_key}_v{st.session_state['_dept_widget_version']}",
                    label_visibility="collapsed",
                )
                if set(_sb_selected) != set(st.session_state[_sb_key]):
                    # คนที่เพิ่งเลือกใหม่แล้วยังไม่มีชื่อ — เตรียมแถวว่างไว้ใน Settings ให้เลย
                    _sb_newly_added = set(_sb_selected) - set(st.session_state[_sb_key])
                    _sb_needs_name = [s for s in _sb_newly_added
                                       if s not in TECHNICIAN_NAME_MAP and s not in st.session_state.get('_tech_name_additions', {})]
                    if _sb_needs_name:
                        _adds = dict(st.session_state.get('_tech_name_additions', {}))
                        _persisted = _load_tech_name_additions()
                        for _s in _sb_needs_name:
                            _adds[_s] = ''
                            _persisted[_s] = {'name': '', 'shift': _sb_shift}
                        st.session_state['_tech_name_additions'] = _adds
                        _save_tech_name_additions(_persisted)
                    st.session_state['_pending_party_move'] = (_sb_key, _sb_selected, f"Technician {_sb_shift} (Sidebar)")
                    st.rerun()

            # เตือนถ้ามีช่างที่ยังไม่กรอกชื่อ
            _sb_blank_names = [s for s, n in st.session_state.get('_tech_name_additions', {}).items() if not n.strip()]
            if _sb_blank_names:
                st.warning(f"มี {len(_sb_blank_names)} คนที่ยังไม่ระบุชื่อ ({', '.join(_sb_blank_names)}) — ไปที่ Tab 'Department & Employee Configuration' เพื่อกรอกชื่อในตาราง Technician Department Settings")

        st.sidebar.subheader("Select Analytical Timeframe")
        time_mode = st.sidebar.selectbox(
            "Time Interval Level:",
            ["Daily View", "Weekly View", "Monthly View", "Annual View"]
        )

        df['Year'] = df['Date'].dt.year
        df['Month'] = df['Date'].dt.month
        df['Week'] = df['Date'].dt.isocalendar().week

        filtered_df = df.copy()

        if time_mode == "Daily View":
            min_d, max_d = df['Date'].min().date(), df['Date'].max().date()
            picked_date = st.sidebar.date_input("Select Date Range:", value=(min_d, max_d), min_value=min_d, max_value=max_d)

            if isinstance(picked_date, tuple):
                if len(picked_date) == 2:
                    start_date, end_date = picked_date
                    filtered_df = filtered_df[(filtered_df['Date'].dt.date >= start_date) & (filtered_df['Date'].dt.date <= end_date)]
                elif len(picked_date) == 1:
                    start_date = picked_date[0]
                    filtered_df = filtered_df[filtered_df['Date'].dt.date == start_date]
            else:
                filtered_df = filtered_df[filtered_df['Date'].dt.date == picked_date]

        elif time_mode == "Weekly View":
            years = sorted(df['Year'].unique())
            sel_year = st.sidebar.selectbox("Select Year:", years, key="sb_year")
            weeks = sorted(df[df['Year'] == sel_year]['Week'].unique())
            sel_week = st.sidebar.selectbox("Select Week Number:", weeks)
            filtered_df = filtered_df[(filtered_df['Year'] == sel_year) & (filtered_df['Week'] == sel_week)]

        elif time_mode == "Monthly View":
            years = sorted(df['Year'].unique())
            sel_year = st.sidebar.selectbox("Select Year:", years, key="mo_year")
            months = sorted(df[df['Year'] == sel_year]['Month'].unique())
            sel_month = st.sidebar.selectbox("Select Month Number:", months)
            filtered_df = filtered_df[(filtered_df['Year'] == sel_year) & (filtered_df['Month'] == sel_month)]

        elif time_mode == "Annual View":
            years = sorted(df['Year'].unique())
            sel_year = st.sidebar.selectbox("Select Year:", years, key="yr_year")
            filtered_df = filtered_df[filtered_df['Year'] == sel_year]

        st.sidebar.subheader("Shift Filter")
        shift_choice = st.sidebar.radio(
            "Select Shift Display Option:",
            ["Display All Shifts", "Display Shift A Only", "Display Shift C Only"]
        )
        if "Shift A Only" in shift_choice:
            filtered_df = filtered_df[filtered_df['Shift_Group'] == 'Shift A']
        elif "Shift C Only" in shift_choice:
            filtered_df = filtered_df[filtered_df['Shift_Group'] == 'Shift C']
        else:
            filtered_df = filtered_df[filtered_df['Shift_Group'].isin(['Shift A', 'Shift C'])]

        # employee_filtered_df: มี SUPERVISOR_CODES รวมอยู่ด้วย ไม่งั้นกราฟจะคำนวณพลาด
        employee_filtered_df = filtered_df.copy()

        # กรอง EXCLUDE_MACHINES ออกจาก filtered_df อีกรอบ เผื่อรหัสยังไม่ normalize
        # (เช่น Excel อ่านมาเป็นเลขล้วนไม่มี zero-padding)
        if 'Machine' in filtered_df.columns:
            _excl_mach = set(data_processing.EXCLUDE_MACHINES)
            filtered_df = filtered_df[~filtered_df['Machine'].isin(_excl_mach)].copy()
            employee_filtered_df = filtered_df.copy()

        # employee_display_df: ตัด SUPERVISOR_CODES ออก ใช้แค่กับตารางใน Tab 1, Tab 3
        if 'Employee' in filtered_df.columns:
            employee_display_df = filtered_df[~filtered_df['Employee'].isin(data_processing.SUPERVISOR_CODES)].copy()
        else:
            employee_display_df = filtered_df.copy()

        st.sidebar.subheader("ปรับแต่งชั่วโมงทำงาน (ค่า x)")
        custom_hours_dict = {}

        if not filtered_df.empty:
            unique_dates_in_data = sorted(filtered_df['Date'].unique())

            with st.sidebar.expander("คลิกเพื่อระบุค่า x รายวัน", expanded=True):
                for timestamp in unique_dates_in_data:
                    dt_object = pd.to_datetime(timestamp)
                    date_str = dt_object.strftime('%Y-%m-%d')
                    day_name = dt_object.strftime('%a')

                    default_x = 8.0 if dt_object.dayofweek == 5 else 10.67

                    input_label = f"{date_str} ({day_name})"
                    user_input = st.text_input(label=input_label, value=str(default_x), key=f"x_val_{date_str}")

                    try:
                        custom_hours_dict[dt_object] = float(user_input)
                    except ValueError:
                        custom_hours_dict[dt_object] = default_x

        if not filtered_df.empty:

            def check_machine_alerts(data_scope):
                alert_cond = (
                    (data_scope['Item_Number'].astype(str).str.strip() == '9Z00000000001-PD')
                )
                alert_count = alert_cond.sum()

                if alert_count > 0:
                    st.error(f"[System Notification] Item Number code '9Z00000000001-PD' detected within Unplanned Downtime across {alert_count} records.")
                    with st.expander("Click to expand and view the validation log"):
                        st.dataframe(data_scope[alert_cond][['Date', 'Machine', 'Employee', 'Type', 'Reason', 'Actual_Runtime', 'Item_Number']], use_container_width=True)
                else:
                    st.success("Validation Status: Approved. No records for Item Number 9Z00000000001-PD were found within Unplanned Downtime.")

            # แยกพนักงานทั่วไปกับพนักงานช่างให้เด็ดขาดตามเงื่อนไขใหม่
            # ตัดรหัสที่อยู่ใน Excluded list ออกก่อนเลย
            _excl_set = set(st.session_state.get('dept_excluded_codes', []))
            if _excl_set and 'Employee' in employee_filtered_df.columns:
                employee_filtered_df = employee_filtered_df[~employee_filtered_df['Employee'].isin(_excl_set)].copy()

            # เก็บ suffix ของ Operator ทั้ง 2 กะไว้เป็น set
            _operator_suffix_set = set(
                st.session_state.get('dept_operator_shift_a', []) +
                st.session_state.get('dept_operator_shift_c', [])
            )

            # เช็คว่ารหัสนี้เป็น Operator มั้ย
            def _is_operator(emp_code):
                suffix = str(emp_code).strip()[-4:] if len(str(emp_code).strip()) >= 4 else str(emp_code).strip()
                return suffix in _operator_suffix_set

            # df_non_operator_emp: เดิมใช้ตัด Operator/Technician ออกจากกราฟหลัก Tab 1
            # ตอนนี้ไม่ได้ใช้กับกราฟหลักแล้ว (กราฟ Tab 1 ต้องรวมทุกฝ่าย ไม่ตัดใครออก)
            # เก็บตัวแปรนี้ไว้ก่อน เผื่อเอาไปใช้ที่อื่น
            if 'Employee' in employee_filtered_df.columns:
                _op_mask   = employee_filtered_df['Employee'].apply(_is_operator)
                _tech_mask = employee_filtered_df['Employee'].isin(technician_codes_selected)
                df_non_operator_emp = employee_filtered_df[~_op_mask & ~_tech_mask].copy()
            else:
                df_non_operator_emp = employee_filtered_df.copy()

            is_tech_mask = employee_filtered_df['Employee'].isin(technician_codes_selected) if 'Employee' in employee_filtered_df.columns else pd.Series([False]*len(employee_filtered_df))
            df_operators_only = employee_filtered_df[~is_tech_mask].copy()
            df_technicians_only = employee_filtered_df[is_tech_mask].copy()
            tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
                "Technician Overview",
                "by Employee",
                "Machine Overview",
                "by Machine",
                "Report",
                "Settings",
            ])

            def get_grouped_data_by_mode(df_src, mode):
                daily_df = data_processing.aggregate_by_shift_daily(df_src, custom_hours_dict=custom_hours_dict, by_mode=mode)
                if daily_df.empty:
                    return pd.DataFrame()

                # เงื่อนไขเฉพาะพนักงาน: NOT=0 และ Unplanned=0 -> NAT ต้องเป็น 0
                # ต้องทำก่อน group ไม่งั้นแถวที่ควรเป็น NAT=0 จะดันไปบวกรวมกับแถวอื่นซะก่อน
                if mode == "employee":
                    _nat_zero_mask = (
                        (daily_df['NOT'].abs() <= 0.001) &
                        (daily_df['Unplanned'].abs() <= 0.001) &
                        (daily_df['Planned_DT'].abs() <= 0.001)
                    )
                    daily_df.loc[_nat_zero_mask, 'NAT'] = 0.0

                # เครื่องที่ NOT=0, IOT=0, Disaster=0 ทุกแถวในกะนั้น
                # ตัดออกจากการคำนวณภาพรวม (NAT, IOT, NOT จะไม่ถูกนำมารวม)
                if mode == "machine" and 'Is_Zero_Runtime' in daily_df.columns:
                    daily_df = daily_df[~daily_df['Is_Zero_Runtime']].copy()

                daily_df['Year'] = daily_df['Date'].dt.year
                daily_df['Month'] = daily_df['Date'].dt.month
                daily_df['Week'] = daily_df['Date'].dt.isocalendar().week

                if time_mode == "Daily View":
                    daily_df['Display_Date'] = daily_df['Date'].dt.strftime('%d-%m-%y')
                    df_res = daily_df.copy()
                elif time_mode == "Weekly View":
                    daily_df['Display_Date'] = daily_df['Year'].astype(str) + "-W" + daily_df['Week'].astype(str)
                    df_res = daily_df.groupby(['Display_Date', 'Shift_Group']).agg({'NAT': 'sum', 'NOT': 'sum', 'IOT': 'sum', 'Unplanned': 'sum', 'Planned_DT': 'sum'}).reset_index()
                elif time_mode == "Monthly View":
                    daily_df['Display_Date'] = daily_df['Date'].dt.strftime('%Y-%m')
                    df_res = daily_df.groupby(['Display_Date', 'Shift_Group']).agg({'NAT': 'sum', 'NOT': 'sum', 'IOT': 'sum', 'Unplanned': 'sum', 'Planned_DT': 'sum'}).reset_index()
                else:
                    daily_df['Display_Date'] = daily_df['Year'].astype(str)
                    df_res = daily_df.groupby(['Display_Date', 'Shift_Group']).agg({'NAT': 'sum', 'NOT': 'sum', 'IOT': 'sum', 'Unplanned': 'sum', 'Planned_DT': 'sum'}).reset_index()

                df_res['Actual Down Time'] = (df_res['NOT'] - df_res['NAT']).apply(lambda x: x + 0.0)  # กัน -0.0 โผล่มา
                df_res['Disaster Downtime'] = -df_res['Unplanned']
                return df_res

            # ข้อมูลภาพรวมพนักงาน — เอาทุกคนเลย (Operator/Technician/Supervisor/SUB/MJT)
            # ยกเว้นคนที่อยู่ใน Excluded list (ตัดไปแล้วตอนทำ employee_filtered_df ด้านบน)
            df_grouped_emp = get_grouped_data_by_mode(employee_filtered_df, "employee")
            df_grouped_mach = get_grouped_data_by_mode(filtered_df, "machine")

            # Tab 1: ภาพรวม Technician
            with tab1:
                st.subheader("Technician Department Performance Overview Analysis")
                if not df_technicians_only.empty:
                    # คำนวณรายวันของช่างแต่ละคน
                    tech_individual_records = []
                    for tech_id in sorted(df_technicians_only['Employee'].dropna().unique()):
                        tech_sub = df_technicians_only[df_technicians_only['Employee'] == tech_id]
                        tech_daily = data_processing.aggregate_technician_by_shift_daily(tech_sub, cancel_matched_pairs=True)

                        if not tech_daily.empty:
                            # reset_index ไว้ก่อน เผื่อฟังก์ชันด้านในเอา Employee/Date ไปเป็น index
                            tech_daily = tech_daily.reset_index()

                            # เช็คแล้วไม่มีคอลัมน์ Employee ก็ใส่ tech_id กลับเข้าไปเอง
                            if 'Employee' not in tech_daily.columns:
                                tech_daily['Employee'] = tech_id

                            tech_individual_records.append(tech_daily)

                    if tech_individual_records:
                        df_tech_all_indiv = pd.concat(tech_individual_records, ignore_index=True)

                        # รวมยอดรายบุคคลแยกตาม Shift เอาไว้เทียบกับ Technician
                        df_tech_chart_data = df_tech_all_indiv.groupby(['Employee', 'Shift_Group']).agg({
                            'IOT': 'sum',
                            'NOT': 'sum'
                        }).reset_index()

                        # ช่างที่ NOT=0 ในกะไหนกะหนึ่ง ตัดออกทั้งคน ไม่ให้โผล่ในกราฟ 2 กับ 3
                        # (เมื่อก่อนเช็คผลรวม 2 กะ ทำให้บางคน NOT=0 แค่กะเดียวแต่มีค่าอีกกะ หลุดมาโชว์เป็นแท่ง 0
                        #  ตอนนี้เช็คทีละกะแยกกันแล้ว เจอ 0 กะไหนตัดทั้งคนเลย)
                        df_tech_chart_data = df_tech_chart_data[df_tech_chart_data['NOT'].abs() >= 0.001].copy()

                        # 2. หา Employee/Shift ที่เหลืออยู่ (ยังไม่ถูกตัด) เอาไปกรองข้อมูลดิบสำหรับกราฟ 3 (นับ SETUP)
                        # ทำ tuple (Employee, Shift_Group) ไว้จับคู่กรองข้อมูลดิบให้ตรงกะ
                        active_pairs = set(zip(df_tech_chart_data['Employee'], df_tech_chart_data['Shift_Group']))

                        # 3. กรอง df_technicians_active เช็คว่าคู่ Employee+Shift_Group ยังอยู่ในชาร์ตหลักมั้ย
                        df_technicians_active = df_technicians_only[
                            df_technicians_only.apply(lambda row: (row['Employee'], row['Shift_Group']) in active_pairs, axis=1)
                        ].copy()

                        # แปลงเป็น long format เอาไว้วาดกราฟ
                        df_tech_melted = df_tech_chart_data.melt(
                            id_vars=['Employee', 'Shift_Group'],
                            value_vars=['NOT', 'IOT'],
                            var_name='Metric Type',
                            value_name='Hours'
                        )

                        # กราฟ 1: ภาพรวมทุกฝ่าย — Std Setup Time / Actual Setup Time
                        st.markdown("##### Technician Overview Chart")
                        df_tech_summary_trend = data_processing.aggregate_technician_by_shift_daily(employee_filtered_df, cancel_matched_pairs=True)
                        if not df_tech_summary_trend.empty:
                            df_tech_summary_trend['Display_Date'] = df_tech_summary_trend['Date'].dt.strftime('%d-%m-%y')
                        fig_tech_overview = components.generate_shift_chart(
                            df_tech_summary_trend, time_mode, iot_first=True
                        )
                        st.plotly_chart(fig_tech_overview, use_container_width=True, key="tech_overview_summary_chart")
                        st.write("---")

                        # กราฟ 2: Technician Time Chart
                        st.markdown("##### Technician Time Chart")
                        df_tech_chart_data['Display_Employee'] = df_tech_chart_data['Employee'].apply(_tech_display_name)
                        fig_tech_compare = components.generate_technician_compare_chart(df_tech_chart_data)
                        st.plotly_chart(fig_tech_compare, use_container_width=True, key="tech_overview_compare_chart")
                        st.write("---")

                        # กราฟ 3: นับจำนวน SETUP ต่อช่าง แยกตามกะ
                        st.markdown("##### SETUP Transaction Count per Technician")
                        df_task_count = data_processing.count_setup_rows_per_technician(df_technicians_active)
                        if not df_task_count.empty:
                            df_task_count['Display_Employee'] = df_task_count['Employee'].apply(_tech_display_name)
                            fig_task_count = components.generate_technician_task_count_chart(df_task_count)
                            st.plotly_chart(fig_task_count, use_container_width=True, key="tech_task_count_chart")
                        else:
                            st.info("No SETUP transaction records available for technicians in this period.")

                        # ตารางสรุปผลงานรายบุคคลของช่าง
                        st.write("---")
                        st.markdown("##### Individual Technician Performance Summary")

                        def display_tech_breakdown_table(df_sub, type_name):
                            st.markdown(f"**Summary table of item information {type_name}**")

                            if df_sub.empty:
                                st.info(f"No type transaction history discovered under {type_name} over this sector.")
                                return

                            for col in ['Employee', 'Machine', 'Reason', 'Item_Number']:
                                if col in df_sub.columns:
                                    df_sub[col] = df_sub[col].astype(str).str.strip()

                            if type_name == "DOWNTIME":
                                df_display = df_sub.groupby(['Employee', 'Machine', 'Reason']).agg({
                                    'Actual_Runtime': 'sum'
                                }).reset_index()

                                downtime_mapping = {
                                    'MC-PAD-1': {'Description': 'Repair jig'},
                                    'MC-PAD-2': {'Description': 'Electric System-Pad'},
                                    'MC-PAD-3': {'Description': 'Mechanic Sytem-Pad'},
                                    'MC-PAD-4': {'Description': 'Adjust Position'},
                                    'MC-PAD-5': {'Description': 'Preventive MA. Plan'},
                                    'MC-PAD-6': {'Description': 'Plate Damge'},
                                    'MC-PAD-7': {'Description': 'Change Silicon+Adjust'},
                                    'MC-PAD-8': {'Description': 'Change Doctor Blade+Adju'},
                                    'MC-PAD-9': {'Description': 'Ink tray M/C Conversion'},
                                    'OT-PAD-1': {'Description': 'Cleaning and test colors (UV)'},
                                    'OT-PAD-2': {'Description': 'Waiting QC'},
                                    'OT-PAD-3': {'Description': 'Test'},
                                    'OT-PAD-4': {'Description': 'No Order'},
                                    'OT-PAD-5': {'Description': 'Formal meeting'},
                                    'OT-PAD-6': {'Description': 'Internal Overhaul'},
                                    'OT-PAD-7': {'Description': 'Cleaning'},
                                    'OT-PAD-8': {'Description': 'No Operator'},
                                    'OT-PAD-9': {'Description': 'Waiting Technician'},
                                    'OT-PAD10': {'Description': 'Waiting - Next Operation'},
                                    'OT-PAD11': {'Description': 'Wait Parts Pad-Mask'},
                                    'OT-PAD12': {'Description': '5S Activities'},
                                    'OT-PAD13': {'Description': 'Switch Break'},
                                    'OT-PAD14': {'Description': 'Adjust Viscosity'},
                                    'OT-PAD15': {'Description': 'Other'},
                                    'OT-PAD16': {'Description': 'INFIRMAL MEETING'},
                                    'OT-PAD17': {'Description': 'EXTERNAL OVERHAUL'},
                                    'OT-PAD18': {'Description': 'Wait Parts Pa - Plastic'}
                                }

                                df_display['Description'] = df_display['Reason'].map(lambda r: downtime_mapping.get(r, {}).get('Description', 'Unknown'))
                                df_display['Total NOT Loss (Hrs.)'] = df_display['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                df_display = df_display.drop(columns=['Actual_Runtime'])

                                df_total = df_sub.groupby(['Employee', 'Machine']).agg({'Actual_Runtime': 'sum'}).reset_index()
                                df_total['Total (Hrs.)'] = df_total['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                df_total = df_total.drop(columns=['Actual_Runtime'])

                                df_display = df_display.merge(df_total, on=['Employee', 'Machine'], how='left')

                                column_order = ['Employee', 'Machine', 'Reason', 'Description', 'Total NOT Loss (Hrs.)', 'Total (Hrs.)']
                                df_display = df_display[column_order]

                                mask = df_display.duplicated(subset=['Employee', 'Machine'], keep='last')
                                df_display.loc[mask, 'Total (Hrs.)'] = ""

                            elif type_name == "SETUP":
                                df_display = df_sub.groupby(['Employee', 'Machine']).agg({
                                    'Std_Setup_Time': 'sum',
                                    'Actual_Setup_Time': 'sum'
                                }).reset_index()
                                df_display = df_display.rename(columns={
                                    'Std_Setup_Time': 'Total Std Setup Time (Hrs.)',
                                    'Actual_Setup_Time': 'Total Actual Setup Time (Hrs.)'
                                })

                            elif type_name == "REWORK":
                                df_display = df_sub.groupby(['Employee', 'Machine']).agg({
                                    'Actual_Runtime': 'sum'
                                }).reset_index()
                                df_display = df_display.rename(columns={'Actual_Runtime': 'Total NOT Rework (Hrs.)'})

                            else:
                                df_display = df_sub.copy()

                            if not df_display.empty:
                                df_display.index = range(1, len(df_display) + 1)
                                st.dataframe(df_display, use_container_width=True)
                            else:
                                st.info(f"No structural record calculated for {type_name}.")

                        with st.expander("Click to view information about Shift A."):
                            tech_shift_a_df = df_technicians_only[df_technicians_only['Shift_Group'] == 'Shift A']
                            sub_tab_ta1, sub_tab_ta2, sub_tab_ta3 = st.tabs([":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                            with sub_tab_ta1:
                                display_tech_breakdown_table(tech_shift_a_df[tech_shift_a_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                            with sub_tab_ta2:
                                display_tech_breakdown_table(tech_shift_a_df[tech_shift_a_df['Type'] == 'SETUP'], "SETUP")
                            with sub_tab_ta3:
                                display_tech_breakdown_table(tech_shift_a_df[tech_shift_a_df['Type'] == 'REWORK'], "REWORK")

                        with st.expander("Click to view information about Shift C."):
                            tech_shift_c_df = df_technicians_only[df_technicians_only['Shift_Group'] == 'Shift C']
                            sub_tab_tc1, sub_tab_tc2, sub_tab_tc3 = st.tabs([":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                            with sub_tab_tc1:
                                display_tech_breakdown_table(tech_shift_c_df[tech_shift_c_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                            with sub_tab_tc2:
                                display_tech_breakdown_table(tech_shift_c_df[tech_shift_c_df['Type'] == 'SETUP'], "SETUP")
                            with sub_tab_tc3:
                                display_tech_breakdown_table(tech_shift_c_df[tech_shift_c_df['Type'] == 'REWORK'], "REWORK")

                    else:
                        st.info("No calculated logs matched technician classification profile framework criteria.")

            # ─────────────────────────────────────────────────────────────────
            # Tab 2 — "by Employee": แท็บที่ใหญ่และซับซ้อนที่สุดในแอป
            # มี 2 โหมดในตัวเลือก search_emp เดียวกัน:
            #   - "All Employees" -> สรุปภาพรวมพนักงานทั้งหมด (โครงเดียวกับ Tab 1 แต่รวมทุกฝ่าย)
            #   - เลือกพนักงานคนใดคนหนึ่ง -> แสดงผลตามบทบาทของคนนั้น แยกเป็น 3 กรณี:
            #       1) Operator / Forman(Supervisor) -> ไม่มี NAT ใช้แค่ Actual Runtime รวม
            #       2) Technician -> ใช้ตรรกะแบบเดียวกับ Tab 1 (วัดจากเวลา setup)
            #       3) พนักงานอื่น ๆ (SUB/MJT) -> คำนวณ NAT/NOT/Loss Time/Overtime แบบเต็มรูปแบบ
            # ─────────────────────────────────────────────────────────────────
            with tab2:
                st.subheader("Individual Employee Performance Inquiry and Verification")
                emp_list = sorted(employee_filtered_df['Employee'].dropna().unique()) if 'Employee' in employee_filtered_df.columns else []
                search_emp = st.selectbox("Select or Search Employee ID:", ["All Employees"] + emp_list)

                # individual_df: ใช้ employee_filtered_df (มี Supervisor รวมอยู่) ทั้งค้นรายบุคคลและ All Employees
                # ไม่งั้นค้นหา Supervisor แล้วจะว่างเปล่า เพราะ employee_display_df ตัด Supervisor ออกไปแล้ว
                individual_df = (
                    employee_filtered_df[employee_filtered_df['Employee'] == search_emp].copy()
                    if search_emp != "All Employees"
                    else employee_filtered_df.copy()
                )

                is_technician_selected = (search_emp != "All Employees") and (search_emp in technician_codes_selected)

                # --- badge เตือน: Technician / Operator / Forman ---
                if search_emp != "All Employees":
                    _sup_codes = st.session_state['dept_supervisor_codes']
                    _cls = _classify_employee(search_emp)

                    if search_emp in _sup_codes:
                        st.warning(f"**Forman** — **{search_emp}**")
                    elif is_technician_selected:
                        _shift_label = _cls.get('shift') or ''
                        st.info(f"**Technician** — **{search_emp}** {(' — ' + _shift_label) if _shift_label else ''}")
                    else:
                        # เช็ค shift ของ Operator เผื่อทำ 2 กะ
                        _op_a_suffix = set(st.session_state['dept_operator_shift_a'])
                        _op_c_suffix = set(st.session_state['dept_operator_shift_c'])
                        _code_suffix  = str(search_emp).strip()[-4:] if len(str(search_emp).strip()) >= 4 else ''
                        if _code_suffix in _op_a_suffix and _code_suffix in _op_c_suffix:
                            st.success(f"**Operator (Shift A & C)** — **{search_emp}**")
                        elif _code_suffix in _op_a_suffix:
                            st.success(f"**Operator Shift A** — **{search_emp}**")
                        elif _code_suffix in _op_c_suffix:
                            st.success(f"**Operator Shift C** — **{search_emp}**")
                        elif _cls['dept'] not in ('Unknown', 'Excluded'):
                            st.info(f"**{_cls['dept']}** — **{search_emp}**")

                if search_emp == "All Employees":
                    # ─── ALL EMPLOYEES: ทำเหมือน Tab 1 เป๊ะ ──────────────────────────────
                    if not df_grouped_emp.empty:
                        df_grouped_emp_disp = df_grouped_emp.copy()
                        df_grouped_emp_disp['Display_Date'] = df_grouped_emp_disp['Date'].dt.strftime('%d-%m-%y') if 'Date' in df_grouped_emp_disp.columns else df_grouped_emp_disp.get('Display_Date')

                        emp_all_a = df_grouped_emp[df_grouped_emp['Shift_Group'] == 'Shift A']
                        emp_all_c = df_grouped_emp[df_grouped_emp['Shift_Group'] == 'Shift C']

                        plan_all_shift_a = emp_all_a['NAT'].sum() if not emp_all_a.empty else 0.0
                        plan_all_shift_c = emp_all_c['NAT'].sum() if not emp_all_c.empty else 0.0
                        plan_all_total   = df_grouped_emp['NAT'].sum()

                        not_all_a = emp_all_a['NOT'].sum() if not emp_all_a.empty else 0.0
                        setup_all_a = individual_df[(individual_df['Shift_Group'] == 'Shift A') & (individual_df['Type'] == 'SETUP')]['Actual_Setup_Time'].sum()

                        not_all_c = emp_all_c['NOT'].sum() if not emp_all_c.empty else 0.0
                        setup_all_c = individual_df[(individual_df['Shift_Group'] == 'Shift C') & (individual_df['Type'] == 'SETUP')]['Actual_Setup_Time'].sum()

                        not_all_total = df_grouped_emp['NOT'].sum()
                        setup_all_total = individual_df[individual_df['Type'] == 'SETUP']['Actual_Setup_Time'].sum()

                        unplanned_dt_all_df = individual_df[(individual_df['Type'] == 'DOWNTIME') & (~individual_df['Reason'].isin(DOWNTIME_PLAN_CODES))]
                        unplanned_all_a = unplanned_dt_all_df[unplanned_dt_all_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                        unplanned_all_c = unplanned_dt_all_df[unplanned_dt_all_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                        unplanned_all_total = unplanned_dt_all_df['Actual_Runtime'].sum()

                        rework_all_df = individual_df[individual_df['Type'] == 'REWORK']
                        rework_all_a = rework_all_df[rework_all_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                        rework_all_c = rework_all_df[rework_all_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                        rework_all_total = rework_all_df['Actual_Runtime'].sum()

                        actual_all_shift_a = not_all_a + unplanned_all_a + setup_all_a
                        actual_all_shift_c = not_all_c + unplanned_all_c + setup_all_c
                        actual_all_total   = not_all_total + unplanned_all_total + setup_all_total

                        disaster_all_a     = unplanned_all_a + setup_all_a
                        disaster_all_c     = unplanned_all_c + setup_all_c
                        disaster_all_total = unplanned_all_total + setup_all_total

                        st.markdown("##### Total Planned Runtime for All Employees")
                        all_p_col1, all_p_col2, all_p_col3 = st.columns(3)
                        with all_p_col1:
                            st.metric(label="Shift A (NAT)", value=f"{plan_all_shift_a:,.2f} Hrs.")
                        with all_p_col2:
                            st.metric(label="Shift C (NAT)", value=f"{plan_all_shift_c:,.2f} Hrs.")
                        with all_p_col3:
                            st.metric(label="Total Planned Runtime Hours", value=f"{plan_all_total:,.2f} Hrs.")

                        st.markdown("##### Total Actual Runtime for All Employees")
                        all_a_col1, all_a_col2, all_a_col3 = st.columns(3)
                        with all_a_col1:
                            st.metric(label="Shift A", value=f"{actual_all_shift_a:,.2f} Hrs.")
                            st.markdown(
                                f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #1E90FF;">'
                                f'<b>Shift A:</b><br>'
                                f'• RUNTIME: {not_all_a:,.2f} Hrs.<br>'
                                f'• DOWNTIME: {unplanned_all_a:,.2f} Hrs.<br>'
                                f'• SETUP: {setup_all_a:,.2f} Hrs.<br>'
                                f'• REWORK: {rework_all_a:,.2f} Hrs.<br>'
                                f'</div>',
                                unsafe_allow_html=True
                            )
                        with all_a_col2:
                            st.metric(label="Shift C", value=f"{actual_all_shift_c:,.2f} Hrs.")
                            st.markdown(
                                f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #F39C12;">'
                                f'<b>Shift C:</b><br>'
                                f'• RUNTIME: {not_all_c:,.2f} Hrs.<br>'
                                f'• DOWNTIME: {unplanned_all_c:,.2f} Hrs.<br>'
                                f'• SETUP: {setup_all_c:,.2f} Hrs.<br>'
                                f'• REWORK: {rework_all_c:,.2f} Hrs.<br>'
                                f'</div>',
                                unsafe_allow_html=True
                            )
                        with all_a_col3:
                            st.metric(label="Total Actual Runtime Hours", value=f"{actual_all_total:,.2f} Hrs.")
                            st.markdown(
                                f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #2ECC71;">'
                                f'<b>Total:</b><br>'
                                f'• RUNTIME: {not_all_total:,.2f} Hrs.<br>'
                                f'• DOWNTIME: {unplanned_all_total:,.2f} Hrs.<br>'
                                f'• SETUP: {setup_all_total:,.2f} Hrs.<br>'
                                f'• REWORK: {rework_all_total:,.2f} Hrs.<br>'
                                f'</div>',
                                unsafe_allow_html=True
                            )

                        st.write("---")

                        st.markdown("##### Employee Time Chart (Comparison of Operational Hours per Shift)")
                        fig_t3_shift = components.generate_shift_chart(df_grouped_emp, time_mode, iot_first=False)
                        st.plotly_chart(fig_t3_shift, use_container_width=True, key="t3_all_shift_chart")

                        st.markdown("##### Cumulative Shift Work Proportion Analysis")
                        fig_t3_bar = components.generate_single_bar_chart(df_grouped_emp, time_mode)
                        st.plotly_chart(fig_t3_bar, use_container_width=True, key="t3_all_single_bar")

                        st.write("---")

                        # คำนวณ Loss Time / Overtime ของแต่ละคน
                        _t3_base = employee_display_df.copy() if 'Employee' in employee_display_df.columns else pd.DataFrame()
                        if not _t3_base.empty:
                            _t3_base = _t3_base[~_t3_base['Employee'].apply(_is_operator)]
                            _t3_base = _t3_base[~_t3_base['Employee'].isin(technician_codes_selected)]

                        t3_metrics_data = []
                        for emp in sorted(_t3_base['Employee'].dropna().unique()) if not _t3_base.empty else []:
                            emp_sub = _t3_base[_t3_base['Employee'] == emp]
                            emp_daily = data_processing.aggregate_by_shift_daily(emp_sub, custom_hours_dict=custom_hours_dict, by_mode="employee")
                            if not emp_daily.empty:
                                # ต้องทำ NAT-zero mask ก่อนคำนวณ Actual Down Time
                                _t2_nat_mask = (
                                    (emp_daily['NOT'].abs() <= 0.001) &
                                    (emp_daily['Unplanned'].abs() <= 0.001) &
                                    (emp_daily['Planned_DT'].abs() <= 0.001)
                                )
                                emp_daily.loc[_t2_nat_mask, 'NAT'] = 0.0
                                emp_daily['Actual Down Time'] = (emp_daily['NOT'] - emp_daily['NAT']).apply(lambda x: x + 0.0)
                                emp_daily['Disaster Downtime'] = -emp_daily['Unplanned']
                                diff = emp_daily['Actual Down Time'] - emp_daily['Disaster Downtime']
                                emp_daily['Loss_Time'] = diff.apply(lambda x: -x if x < -0.02 else 0.0)
                                emp_daily['Overtime']  = diff.apply(lambda x:  x if x >  0.02 else 0.0)

                                # _shift_val_ex: รวมค่าของกะนั้น
                                # NOT=0 กับ Disaster=0 -> ไม่นับ
                                # NOT=0 แต่ Disaster>0 -> นับ แล้ว flag ไว้ highlight
                                def _shift_val_ex(col, shift):
                                    sub = emp_daily[emp_daily['Shift_Group'] == shift]
                                    if sub.empty:
                                        return 0.0
                                    if sub['NOT'].sum() <= 0.001 and sub['Disaster Downtime'].sum() <= 0.001:
                                        return 0.0
                                    return sub[col].sum()

                                def _shift_no_not(shift):
                                    # True ถ้า NOT=0 แต่มี Disaster Downtime ด้วย (เคสนี้ต้อง highlight)
                                    sub = emp_daily[emp_daily['Shift_Group'] == shift]
                                    if sub.empty:
                                        return False
                                    return sub['NOT'].sum() <= 0.001 and sub['Disaster Downtime'].sum() > 0.001

                                t3_metrics_data.append({
                                    'Employee':          emp,
                                    'Shift A Loss Time': _shift_val_ex('Loss_Time', 'Shift A'),
                                    'Shift C Loss Time': _shift_val_ex('Loss_Time', 'Shift C'),
                                    'Shift A Overtime':  _shift_val_ex('Overtime',  'Shift A'),
                                    'Shift C Overtime':  _shift_val_ex('Overtime',  'Shift C'),
                                    'No NOT Shift A':    _shift_no_not('Shift A'),
                                    'No NOT Shift C':    _shift_no_not('Shift C'),
                                })

                        # ── ตาราง Loss Time / Overtime ─────────────────────────────────
                        df_t3_metrics = pd.DataFrame(t3_metrics_data)

                        # helper: โชว์ตาราง แล้ว highlight แถวที่ NOT=0 แต่มี Disaster
                        def _show_t3_table(df_show, value_col, no_not_col):
                            if df_show.empty:
                                return
                            df_disp = df_show[[c for c in df_show.columns if c != no_not_col]].copy().reset_index(drop=True)
                            flag_series = df_show[no_not_col].reset_index(drop=True)
                            df_disp[value_col] = df_disp[value_col].map(lambda x: f"{x:,.2f}")
                            def _hl(row):
                                if flag_series.iloc[row.name]:
                                    return ['background-color:#FFF3CD;color:#856404'] * len(row)
                                return [''] * len(row)
                            st.dataframe(df_disp.style.apply(_hl, axis=1), use_container_width=True)
                            if flag_series.any():
                                st.caption("\U0001f7e1 Highlighted: NOT = 0 but Disaster Downtime recorded — included for reference.")

                        st.markdown("##### Individual Employee Loss Time.")
                        with st.expander("Click to view the Loss Time table for employees of Shift A."):
                            if not df_t3_metrics.empty:
                                df_t3_a_loss = df_t3_metrics[df_t3_metrics['Shift A Loss Time'] > 0.02][['Employee', 'Shift A Loss Time', 'No NOT Shift A']].rename(columns={'Shift A Loss Time': 'Loss Time (Hrs.)'})
                                if not df_t3_a_loss.empty:
                                    _show_t3_table(df_t3_a_loss.sort_values('Loss Time (Hrs.)', ascending=False), 'Loss Time (Hrs.)', 'No NOT Shift A')
                                else:
                                    st.info("No employee data was found with a Loss Time greater than 0.02 in Shift A.")
                            else:
                                st.info("No employee information was found for Shift A.")

                        with st.expander("Click to view the Loss Time table for employees of Shift C."):
                            if not df_t3_metrics.empty:
                                df_t3_c_loss = df_t3_metrics[df_t3_metrics['Shift C Loss Time'] > 0.02][['Employee', 'Shift C Loss Time', 'No NOT Shift C']].rename(columns={'Shift C Loss Time': 'Loss Time (Hrs.)'})
                                if not df_t3_c_loss.empty:
                                    _show_t3_table(df_t3_c_loss.sort_values('Loss Time (Hrs.)', ascending=False), 'Loss Time (Hrs.)', 'No NOT Shift C')
                                else:
                                    st.info("No employee data was found with a Loss Time greater than 0.02 in Shift C.")
                            else:
                                st.info("No employee information was found for Shift C.")

                        st.markdown("##### Individual Employee Overtime.")
                        with st.expander("Click to view the Overtime table for employees of Shift A."):
                            if not df_t3_metrics.empty:
                                df_t3_a_ot = df_t3_metrics[df_t3_metrics['Shift A Overtime'] > 0.02][['Employee', 'Shift A Overtime', 'No NOT Shift A']].rename(columns={'Shift A Overtime': 'Overtime (Hrs.)'})
                                if not df_t3_a_ot.empty:
                                    _show_t3_table(df_t3_a_ot.sort_values('Overtime (Hrs.)', ascending=False), 'Overtime (Hrs.)', 'No NOT Shift A')
                                else:
                                    st.info("No employee data was found with an Overtime greater than 0.02 in Shift A.")
                            else:
                                st.info("No employee information was found for Shift A.")

                        with st.expander("Click to view the Overtime table for employees of Shift C."):
                            if not df_t3_metrics.empty:
                                df_t3_c_ot = df_t3_metrics[df_t3_metrics['Shift C Overtime'] > 0.02][['Employee', 'Shift C Overtime', 'No NOT Shift C']].rename(columns={'Shift C Overtime': 'Overtime (Hrs.)'})
                                if not df_t3_c_ot.empty:
                                    _show_t3_table(df_t3_c_ot.sort_values('Overtime (Hrs.)', ascending=False), 'Overtime (Hrs.)', 'No NOT Shift C')
                                else:
                                    st.info("No employee data was found with an Overtime greater than 0.02 in Shift C.")
                            else:
                                st.info("No employee information was found for Shift C.")
                    else:
                        st.info("No record found to execute workforce overview processing during this specified period.")

                    # ─── ตาราง breakdown (ทุกคน มีคอลัมน์ Department ด้วย) ──────────
                    st.write("---")
                    st.markdown("##### All Employees Operational Breakdown")

                    _tech_set_t3 = set(technician_codes_selected)
                    _sup_set_t3  = set(st.session_state.get('dept_supervisor_codes', []))
                    def _dept_label_t3(emp_code):
                        if emp_code in _tech_set_t3:   return "Technician"
                        if _is_operator(emp_code):      return "Operator"
                        if emp_code in _sup_set_t3:     return "Supervisor"
                        return "Regular"

                    _downtime_map_t3 = {
                        'MC-PAD-1':'Repair jig','MC-PAD-2':'Electric System-Pad',
                        'MC-PAD-3':'Mechanic Sytem-Pad','MC-PAD-4':'Adjust Position',
                        'MC-PAD-5':'Preventive MA. Plan','MC-PAD-6':'Plate Damge',
                        'MC-PAD-7':'Change Silicon+Adjust','MC-PAD-8':'Change Doctor Blade+Adju',
                        'MC-PAD-9':'Ink tray M/C Conversion','OT-PAD-1':'Cleaning and test colors (UV)',
                        'OT-PAD-2':'Waiting QC','OT-PAD-3':'Test','OT-PAD-4':'No Order',
                        'OT-PAD-5':'Formal meeting','OT-PAD-6':'Internal Overhaul',
                        'OT-PAD-7':'Cleaning','OT-PAD-8':'No Operator','OT-PAD-9':'Waiting Technician',
                        'OT-PAD10':'Waiting - Next Operation','OT-PAD11':'Wait Parts Pad-Mask',
                        'OT-PAD12':'5S Activities','OT-PAD13':'Switch Break',
                        'OT-PAD14':'Adjust Viscosity','OT-PAD15':'Other',
                        'OT-PAD16':'INFIRMAL MEETING','OT-PAD17':'EXTERNAL OVERHAUL',
                        'OT-PAD18':'Wait Parts Pa - Plastic'
                    }

                    def display_all_emp_breakdown(df_sub, type_name):
                        if df_sub.empty:
                            st.info(f"No type transaction history discovered under {type_name} over this sector.")
                            return
                        for col in ['Employee','Machine','Reason','Item_Number']:
                            if col in df_sub.columns:
                                df_sub[col] = df_sub[col].astype(str).str.strip()
                        if type_name == "BACKFLSH":
                            df_display = df_sub.groupby(['Employee','Machine']).agg({
                                'Plan_Runtime':'sum','Actual_Runtime':'sum',
                                'Item_Number': lambda x: ", ".join([str(i) for i in x.unique() if str(i).upper() != 'NAN' and str(i).strip() != ''])
                            }).reset_index().rename(columns={'Plan_Runtime':'Total IOT (Hrs.)','Actual_Runtime':'Total NOT (Hrs.)','Item_Number':'Processed Item Numbers'})
                        elif type_name == "DOWNTIME":
                            df_display = df_sub.groupby(['Employee','Machine','Reason']).agg({'Actual_Runtime':'sum'}).reset_index()
                            df_display['Description'] = df_display['Reason'].map(lambda r: _downtime_map_t3.get(r, 'Unknown'))
                            df_display['Total NOT Loss (Hrs.)'] = df_display['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                            df_display = df_display.drop(columns=['Actual_Runtime'])
                            df_tot = df_sub.groupby(['Employee','Machine']).agg({'Actual_Runtime':'sum'}).reset_index()
                            df_tot['Total (Hrs.)'] = df_tot['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                            df_display = df_display.merge(df_tot.drop(columns=['Actual_Runtime']), on=['Employee','Machine'], how='left')
                            df_display = df_display[['Employee','Machine','Reason','Description','Total NOT Loss (Hrs.)','Total (Hrs.)']]
                            mask = df_display.duplicated(subset=['Employee','Machine'], keep='last')
                            df_display.loc[mask, 'Total (Hrs.)'] = ""
                        elif type_name == "SETUP":
                            df_display = df_sub.groupby(['Employee','Machine']).agg({'Actual_Setup_Time':'sum'}).reset_index()
                            df_display = df_display.rename(columns={'Actual_Setup_Time':'Total Actual Setup Time (Hrs.)'})
                        elif type_name == "REWORK":
                            df_display = df_sub.groupby(['Employee','Machine']).agg({'Actual_Runtime':'sum'}).reset_index()
                            df_display = df_display.rename(columns={'Actual_Runtime':'Total NOT Rework (Hrs.)'})
                        else:
                            df_display = df_sub.copy()
                        # ── แทรกคอลัมน์ Department ต่อจาก Employee ──
                        if 'Employee' in df_display.columns:
                            df_display.insert(1, 'Department', df_display['Employee'].apply(_dept_label_t3))
                        if not df_display.empty:
                            df_display.index = range(1, len(df_display) + 1)
                            st.dataframe(df_display, use_container_width=True)
                        else:
                            st.info(f"No structural record calculated for {type_name}.")

                    with st.expander("Click to view information about Shift A."):
                        _all_a = individual_df[individual_df['Shift_Group'] == 'Shift A']
                        _t3a1, _t3a2, _t3a3, _t3a4 = st.tabs([":blue[BACKFLSH]",":red[DOWNTIME]",":orange[SETUP]",":violet[REWORK]"])
                        with _t3a1: display_all_emp_breakdown(_all_a[_all_a['Type'] == 'BACKFLSH'], "BACKFLSH")
                        with _t3a2: display_all_emp_breakdown(_all_a[_all_a['Type'] == 'DOWNTIME'], "DOWNTIME")
                        with _t3a3: display_all_emp_breakdown(_all_a[_all_a['Type'] == 'SETUP'],    "SETUP")
                        with _t3a4: display_all_emp_breakdown(_all_a[_all_a['Type'] == 'REWORK'],   "REWORK")

                    with st.expander("Click to view information about Shift C."):
                        _all_c = individual_df[individual_df['Shift_Group'] == 'Shift C']
                        _t3c1, _t3c2, _t3c3, _t3c4 = st.tabs([":blue[BACKFLSH]",":red[DOWNTIME]",":orange[SETUP]",":violet[REWORK]"])
                        with _t3c1: display_all_emp_breakdown(_all_c[_all_c['Type'] == 'BACKFLSH'], "BACKFLSH")
                        with _t3c2: display_all_emp_breakdown(_all_c[_all_c['Type'] == 'DOWNTIME'], "DOWNTIME")
                        with _t3c3: display_all_emp_breakdown(_all_c[_all_c['Type'] == 'SETUP'],    "SETUP")
                        with _t3c4: display_all_emp_breakdown(_all_c[_all_c['Type'] == 'REWORK'],   "REWORK")

                # ═══ กรณีที่ 2: เลือกพนักงานที่เป็น Technician ═══
                # ใช้ตรรกะเดียวกับ Tab 1 คือวัดจากเวลา setup (Std/Actual Setup Time)
                # ไม่มี NAT เพราะช่างไม่ได้เดินสายผลิต
                elif is_technician_selected:
                    if not individual_df.empty:
                        tech_agg_df = data_processing.aggregate_technician_by_shift_daily(individual_df)

                        if not tech_agg_df.empty:
                            tech_agg_df['Display_Date'] = tech_agg_df['Date'].dt.strftime('%d-%m-%y')

                            # คำนวณ Actual Runtime ของ Technician แยกตาม Shift สำหรับโชว์ผล
                            tech_agg_a = tech_agg_df[tech_agg_df['Shift_Group'] == 'Shift A']
                            tech_agg_c = tech_agg_df[tech_agg_df['Shift_Group'] == 'Shift C']

                            # RUNTIME = Actual_Runtime (คอลัมน์ NOT จากการ aggregate ของ technician)
                            runtime_t_a     = tech_agg_a['NOT'].sum() if not tech_agg_a.empty else 0.0
                            runtime_t_c     = tech_agg_c['NOT'].sum() if not tech_agg_c.empty else 0.0
                            runtime_t_total = tech_agg_df['NOT'].sum()

                            # RUNTIME ตรงนี้ใช้แค่โชว์ในข้อความ (unsafe_allow_html) —
                            # เอา Actual_Runtime ของแถว BACKFLSH มาแทน NOT (Actual_Setup_Time)
                            backflsh_t_df = individual_df[individual_df['Type'] == 'BACKFLSH']
                            runtime_display_t_a     = backflsh_t_df[backflsh_t_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                            runtime_display_t_c     = backflsh_t_df[backflsh_t_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                            runtime_display_t_total = backflsh_t_df['Actual_Runtime'].sum()

                            # ส่วน SETUP
                            setup_t_a = individual_df[(individual_df['Shift_Group'] == 'Shift A') & (individual_df['Type'] == 'SETUP')]['Actual_Setup_Time'].sum()
                            setup_t_c = individual_df[(individual_df['Shift_Group'] == 'Shift C') & (individual_df['Type'] == 'SETUP')]['Actual_Setup_Time'].sum()
                            setup_t_total = individual_df[individual_df['Type'] == 'SETUP']['Actual_Setup_Time'].sum()

                            # DOWNTIME (Unplanned = Unplanned DT + REWORK ให้ตรงกับสูตร Disaster Downtime ของ Tab 1)
                            unplanned_dt_t_df = individual_df[(individual_df['Type'] == 'DOWNTIME') & (~individual_df['Reason'].isin(DOWNTIME_PLAN_CODES))]
                            rework_t_df = individual_df[individual_df['Type'] == 'REWORK']
                            rework_t_a = rework_t_df[rework_t_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                            rework_t_c = rework_t_df[rework_t_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                            rework_t_total = rework_t_df['Actual_Runtime'].sum()

                            unplanned_t_a     = unplanned_dt_t_df[unplanned_dt_t_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum() + rework_t_a
                            unplanned_t_c     = unplanned_dt_t_df[unplanned_dt_t_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum() + rework_t_c
                            unplanned_t_total = unplanned_dt_t_df['Actual_Runtime'].sum() + rework_t_total

                            # Disaster Downtime (สูตรเดียวกับ Tab 1): Unplanned DT Actual_Runtime + SETUP Actual_Setup_Time
                            disaster_t_a     = unplanned_dt_t_df[unplanned_dt_t_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum() + setup_t_a
                            disaster_t_c     = unplanned_dt_t_df[unplanned_dt_t_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum() + setup_t_c
                            disaster_t_total = unplanned_dt_t_df['Actual_Runtime'].sum() + setup_t_total

                            # Total Actual Runtime = NOT (Actual_Runtime) — เหมือนเดิม ไม่ต้องแก้
                            actual_t_shift_a = runtime_t_a + unplanned_t_a
                            actual_t_shift_c = runtime_t_c + unplanned_t_c
                            actual_t_total   = runtime_t_total + unplanned_t_total

                            st.markdown("##### Total Actual Runtime for Selected Employee")
                            tech_a_col1, tech_a_col2, tech_a_col3 = st.columns(3)

                            with tech_a_col1:
                                st.metric(label="Shift A", value=f"{actual_t_shift_a:,.2f} Hrs.")
                                st.markdown(
                                    f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #1E90FF;">'
                                    f'<b>Shift A:</b><br>'
                                    f'• RUNTIME: {runtime_display_t_a:,.2f} Hrs.<br>'
                                    f'• DOWNTIME: {unplanned_t_a:,.2f} Hrs.<br>'
                                    f'• SETUP: {setup_t_a:,.2f} Hrs.<br>'
                                    f'• REWORK: {rework_t_a:,.2f} Hrs.<br>'
                                    f'</div>',
                                    unsafe_allow_html=True
                                )

                            with tech_a_col2:
                                st.metric(label="Shift C", value=f"{actual_t_shift_c:,.2f} Hrs.")
                                st.markdown(
                                    f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #F39C12;">'
                                    f'<b>Shift C:</b><br>'
                                    f'• RUNTIME: {runtime_display_t_c:,.2f} Hrs.<br>'
                                    f'• DOWNTIME: {unplanned_t_c:,.2f} Hrs.<br>'
                                    f'• SETUP: {setup_t_c:,.2f} Hrs.<br>'
                                    f'• REWORK: {rework_t_c:,.2f} Hrs.<br>'
                                    f'</div>',
                                    unsafe_allow_html=True
                                )

                            with tech_a_col3:
                                st.metric(label="Total Actual Runtime Hours", value=f"{actual_t_total:,.2f} Hrs.")
                                st.markdown(
                                    f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #2ECC71;">'
                                    f'<b>Total:</b><br>'
                                    f'• RUNTIME: {runtime_display_t_total:,.2f} Hrs.<br>'
                                    f'• DOWNTIME: {unplanned_t_total:,.2f} Hrs.<br>'
                                    f'• SETUP: {setup_t_total:,.2f} Hrs.<br>'
                                    f'• REWORK: {rework_t_total:,.2f} Hrs.<br>'
                                    f'</div>',
                                    unsafe_allow_html=True
                                )

                            st.markdown(f"##### Detailed 2-Core Operational Dimension Metric Chart for: {search_emp}")
                            fig_tech_1 = components.generate_shift_chart(tech_agg_df, time_mode, iot_first=False)
                            st.plotly_chart(fig_tech_1, use_container_width=True, key="individual_tech_chart_1")

                            st.write("---")
                            st.markdown(f"##### Employee Operational Breakdown.")

                            def display_emp_table(df_sub, search_emp):
                                st.markdown(f"**Summary table of item information {search_emp}**")

                                if df_sub.empty:
                                    st.info(f"No type transaction history discovered under {search_emp} over this sector.")
                                    return

                                for col in ['Employee', 'Machine', 'Reason', 'Item_Number']:
                                    if col in df_sub.columns:
                                        df_sub[col] = df_sub[col].astype(str).str.strip()

                                if search_emp == "BACKFLSH":
                                    df_display = df_sub.groupby(['Employee', 'Machine']).agg({
                                        'Plan_Runtime': 'sum',
                                        'Actual_Runtime': 'sum',
                                        'Item_Number': lambda x: ", ".join([str(i) for i in x.unique() if str(i).upper() != 'NAN' and str(i).strip() != ''])
                                    }).reset_index()
                                    df_display = df_display.rename(columns={
                                        'Plan_Runtime': 'Total IOT (Hrs.)',
                                        'Actual_Runtime': 'Total NOT (Hrs.)',
                                        'Item_Number': 'Processed Item Numbers'
                                    })
                                elif search_emp == "DOWNTIME":
                                    df_display = df_sub.groupby(['Employee', 'Machine', 'Reason']).agg({
                                        'Actual_Runtime': 'sum'
                                    }).reset_index()

                                    downtime_mapping = {
                                            'MC-PAD-1': {'Description': 'Repair jig'}, 'MC-PAD-2': {'Description': 'Electric System-Pad'},
                                            'MC-PAD-3': {'Description': 'Mechanic Sytem-Pad'}, 'MC-PAD-4': {'Description': 'Adjust Position'},
                                            'MC-PAD-5': {'Description': 'Preventive MA. Plan'}, 'MC-PAD-6': {'Description': 'Plate Damge'},
                                            'MC-PAD-7': {'Description': 'Change Silicon+Adjust'}, 'MC-PAD-8': {'Description': 'Change Doctor Blade+Adju'},
                                            'MC-PAD-9': {'Description': 'Ink tray M/C Conversion'}, 'OT-PAD-1': {'Description': 'Cleaning and test colors (UV)'},
                                            'OT-PAD-2': {'Description': 'Waiting QC'}, 'OT-PAD-3': {'Description': 'Test'},
                                            'OT-PAD-4': {'Description': 'No Order'}, 'OT-PAD-5': {'Description': 'Formal meeting'},
                                            'OT-PAD-6': {'Description': 'Internal Overhaul'}, 'OT-PAD-7': {'Description': 'Cleaning'},
                                            'OT-PAD-8': {'Description': 'No Operator'}, 'OT-PAD-9': {'Description': 'Waiting Technician'},
                                            'OT-PAD10': {'Description': 'Waiting - Next Operation'}, 'OT-PAD11': {'Description': 'Wait Parts Pad-Mask'},
                                            'OT-PAD12': {'Description': '5S Activities'}, 'OT-PAD13': {'Description': 'Switch Break'},
                                            'OT-PAD14': {'Description': 'Adjust Viscosity'}, 'OT-PAD15': {'Description': 'Other'},
                                            'OT-PAD16': {'Description': 'INFIRMAL MEETING'}, 'OT-PAD17': {'Description': 'EXTERNAL OVERHAUL'},
                                            'OT-PAD18': {'Description': 'Wait Parts Pa - Plastic'}
                                        }

                                    df_display['Description'] = df_display['Reason'].map(lambda r: downtime_mapping.get(r, {}).get('Description', 'Unknown'))
                                    df_display['Total NOT Loss (Hrs.)'] = df_display['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                    df_display = df_display.drop(columns=['Actual_Runtime'])

                                    df_total = df_sub.groupby(['Employee', 'Machine']).agg({'Actual_Runtime': 'sum'}).reset_index()
                                    df_total['Total (Hrs.)'] = df_total['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                    df_total = df_total.drop(columns=['Actual_Runtime'])

                                    df_display = df_display.merge(df_total, on=['Employee', 'Machine'], how='left')

                                    column_order = ['Employee', 'Machine', 'Reason', 'Description', 'Total NOT Loss (Hrs.)', 'Total (Hrs.)']
                                    df_display = df_display[column_order]

                                    mask = df_display.duplicated(subset=['Employee', 'Machine'], keep='last')
                                    df_display.loc[mask, 'Total (Hrs.)'] = ""
                                elif search_emp == "SETUP":
                                    df_display = df_sub.groupby(['Employee', 'Machine']).agg({
                                        'Actual_Setup_Time': 'sum'
                                    }).reset_index()
                                    df_display = df_display.rename(columns={'Actual_Setup_Time': 'Total Actual Setup Time (Hrs.)'})
                                elif search_emp == "REWORK":
                                    df_display = df_sub.groupby(['Employee', 'Machine']).agg({
                                        'Actual_Runtime': 'sum'
                                    }).reset_index()
                                    df_display = df_display.rename(columns={'Actual_Runtime': 'Total NOT Rework (Hrs.)'})
                                else:
                                    df_display = df_sub.copy()

                                if not df_display.empty:
                                    df_display.index = range(1, len(df_display) + 1)
                                    st.dataframe(df_display, use_container_width=True)
                                else:
                                    st.info(f"No structural record calculated for {search_emp}.")

                            with st.expander("Click to view information about Shift A."):
                                shift_a_df = individual_df[individual_df['Shift_Group'] == 'Shift A']
                                sub_tab_a1, sub_tab_a2, sub_tab_a3, sub_tab_a4 = st.tabs([":blue[BACKFLSH]", ":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                                with sub_tab_a1:
                                    display_emp_table(shift_a_df[shift_a_df['Type'] == 'BACKFLSH'], "BACKFLSH")
                                with sub_tab_a2:
                                    display_emp_table(shift_a_df[shift_a_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                                with sub_tab_a3:
                                    display_emp_table(shift_a_df[shift_a_df['Type'] == 'SETUP'], "SETUP")
                                with sub_tab_a4:
                                    display_emp_table(shift_a_df[shift_a_df['Type'] == 'REWORK'], "REWORK")

                            with st.expander("Click to view information about Shift C."):
                                shift_c_df = individual_df[individual_df['Shift_Group'] == 'Shift C']
                                sub_tab_c1, sub_tab_c2, sub_tab_c3, sub_tab_c4 = st.tabs([":blue[BACKFLSH]", ":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                                with sub_tab_c1:
                                    display_emp_table(shift_c_df[shift_c_df['Type'] == 'BACKFLSH'], "BACKFLSH")
                                with sub_tab_c2:
                                    display_emp_table(shift_c_df[shift_c_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                                with sub_tab_c3:
                                    display_emp_table(shift_c_df[shift_c_df['Type'] == 'SETUP'], "SETUP")
                                with sub_tab_c4:
                                    display_emp_table(shift_c_df[shift_c_df['Type'] == 'REWORK'], "REWORK")
                        else:
                            st.info("No NAT/IOT data available to calculate for this Technician within the selected period.")
                    else:
                        st.info("No transaction profile matched this specific employee ID during the chosen period.")

                # ═══ กรณีที่ 3: เลือกพนักงานที่ไม่ใช่ Technician ═══
                # แยกต่ออีกชั้นว่าเป็น Forman/Operator (ไม่มี NAT ใช้ _render_actual_runtime_only_view
                # ตัวเดียวกันทั้งคู่) หรือเป็น SUB/MJT/พนักงานทั่วไป (คำนวณ NAT/NOT/Loss Time/Overtime
                # เต็มรูปแบบ ด้วย aggregate_by_shift_daily เหมือน Tab 1/Tab 3)
                else:
                    # เช็คว่าเป็น Forman มั้ย (ใช้ logic เดียวกับ Operator)
                    _sup_codes_t3 = set(st.session_state.get('dept_supervisor_codes', []))
                    _is_sup_selected = search_emp in _sup_codes_t3

                    # เช็คว่าเป็น Operator มั้ย
                    _is_op_selected = _is_operator(search_emp)

                    def _render_actual_runtime_only_view(_df, _label, _chart_key, _table_key_prefix):
                        """
                        แสดงผล Total Actual Runtime + Overview Chart + Operational Breakdown
                        แบบเดียวกับ Operator (ไม่มี NAT) — ใช้ร่วมกันทั้ง Forman และ Operator
                        """
                        backflash_df = _df[_df['Type'] == 'BACKFLSH']
                        not_a = backflash_df[backflash_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                        not_c = backflash_df[backflash_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                        not_total = backflash_df['Actual_Runtime'].sum()

                        setup_a = _df[(_df['Shift_Group'] == 'Shift A') & (_df['Type'] == 'SETUP')]['Actual_Setup_Time'].sum()
                        setup_c = _df[(_df['Shift_Group'] == 'Shift C') & (_df['Type'] == 'SETUP')]['Actual_Setup_Time'].sum()
                        setup_total = _df[_df['Type'] == 'SETUP']['Actual_Setup_Time'].sum()

                        unplanned_dt_df = _df[(_df['Type'] == 'DOWNTIME') & (~_df['Reason'].isin(DOWNTIME_PLAN_CODES))]
                        unplanned_a = unplanned_dt_df[unplanned_dt_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                        unplanned_c = unplanned_dt_df[unplanned_dt_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                        unplanned_total = unplanned_dt_df['Actual_Runtime'].sum()

                        rework_df = _df[_df['Type'] == 'REWORK']
                        rework_a = rework_df[rework_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                        rework_c = rework_df[rework_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                        rework_total = rework_df['Actual_Runtime'].sum()

                        actual_shift_a = not_a + unplanned_a
                        actual_shift_c = not_c + unplanned_c
                        actual_total = not_total + unplanned_total

                        st.markdown("##### Total Actual Runtime for Selected Employee")
                        col1, col2, col3 = st.columns(3)

                        with col1:
                            st.metric(label="Shift A", value=f"{actual_shift_a:,.2f} Hrs.")
                            st.markdown(
                                f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #1E90FF;">'
                                f'<b>Shift A:</b><br>'
                                f'• RUNTIME: {not_a:,.2f} Hrs.<br>'
                                f'• DOWNTIME: {unplanned_a:,.2f} Hrs.<br>'
                                f'• SETUP: {setup_a:,.2f} Hrs.<br>'
                                f'• REWORK: {rework_a:,.2f} Hrs.'
                                f'</div>',
                                unsafe_allow_html=True
                            )

                        with col2:
                            st.metric(label="Shift C", value=f"{actual_shift_c:,.2f} Hrs.")
                            st.markdown(
                                f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #F39C12;">'
                                f'<b>Shift C:</b><br>'
                                f'• RUNTIME: {not_c:,.2f} Hrs.<br>'
                                f'• DOWNTIME: {unplanned_c:,.2f} Hrs.<br>'
                                f'• SETUP: {setup_c:,.2f} Hrs.<br>'
                                f'• REWORK: {rework_c:,.2f} Hrs.'
                                f'</div>',
                                unsafe_allow_html=True
                            )

                        with col3:
                            st.metric(label="Total Actual Runtime Hours", value=f"{actual_total:,.2f} Hrs.")
                            st.markdown(
                                f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #2ECC71;">'
                                f'<b>Total:</b><br>'
                                f'• RUNTIME: {not_total:,.2f} Hrs.<br>'
                                f'• DOWNTIME: {unplanned_total:,.2f} Hrs.<br>'
                                f'• SETUP: {setup_total:,.2f} Hrs.<br>'
                                f'• REWORK: {rework_total:,.2f} Hrs.'
                                f'</div>',
                                unsafe_allow_html=True
                            )

                        # ทำข้อมูลรายวันไว้วาดกราฟ: IOT, NOT, Actual Down Time, Disaster Downtime
                        # เรียก aggregate_by_shift_daily เพื่อให้ได้ NAT/Unplanned ที่ถูกต้อง
                        # (Actual Down Time = NOT - NAT, Disaster Downtime = Unplanned DT + Setup)
                        _agg_for_chart = data_processing.aggregate_by_shift_daily(
                            _df, custom_hours_dict=custom_hours_dict, by_mode="employee"
                        )
                        chart_records = []
                        if not _agg_for_chart.empty:
                            for _, _row in _agg_for_chart.iterrows():
                                if _row['Shift_Group'] not in ['Shift A', 'Shift C']:
                                    continue
                                chart_records.append({
                                    'Date':             _row['Date'],
                                    'Shift_Group':      _row['Shift_Group'],
                                    'IOT':              _row['IOT'],
                                    'NOT':              _row['NOT'],
                                    'Actual Down Time': round(_row['NOT'] - _row['NAT'], 2) + 0.0,
                                    'Disaster Downtime': -_row['Unplanned'],
                                })

                        agg_df = pd.DataFrame(chart_records)
                        if not agg_df.empty:
                            agg_df['Display_Date'] = agg_df['Date'].dt.strftime('%d-%m-%y')

                            st.markdown(f"##### {_label} Overview Chart — {search_emp}")
                            fig_overview = components.generate_shift_chart(agg_df, time_mode, iot_first=False)
                            st.plotly_chart(fig_overview, use_container_width=True, key=_chart_key)
                        else:
                            st.info(f"No {_label} Overview Chart.")

                        st.write("---")
                        st.markdown(f"##### Employee Operational Breakdown.")

                        def display_emp_table(df_sub, type_name):
                            st.markdown(f"**Summary table of item information {type_name}**")
                            if df_sub.empty:
                                st.info(f"No type transaction history discovered under {type_name} over this sector.")
                                return
                            for col in ['Employee', 'Machine', 'Reason', 'Item_Number']:
                                if col in df_sub.columns:
                                    df_sub[col] = df_sub[col].astype(str).str.strip()
                            if type_name == "BACKFLSH":
                                df_display = df_sub.groupby(['Employee', 'Machine']).agg({
                                    'Plan_Runtime': 'sum',
                                    'Actual_Runtime': 'sum',
                                    'Item_Number': lambda x: ", ".join([str(i) for i in x.unique() if str(i).upper() != 'NAN' and str(i).strip() != ''])
                                }).reset_index()
                                df_display = df_display.rename(columns={
                                    'Plan_Runtime': 'Total IOT (Hrs.)',
                                    'Actual_Runtime': 'Total NOT (Hrs.)',
                                    'Item_Number': 'Processed Item Numbers'
                                })
                            elif type_name == "DOWNTIME":
                                df_display = df_sub.groupby(['Employee', 'Machine', 'Reason']).agg({'Actual_Runtime': 'sum'}).reset_index()
                                downtime_mapping = {
                                    'MC-PAD-1': 'Repair jig', 'MC-PAD-2': 'Electric System-Pad',
                                    'MC-PAD-3': 'Mechanic Sytem-Pad', 'MC-PAD-4': 'Adjust Position',
                                    'MC-PAD-5': 'Preventive MA. Plan', 'MC-PAD-6': 'Plate Damge',
                                    'MC-PAD-7': 'Change Silicon+Adjust', 'MC-PAD-8': 'Change Doctor Blade+Adju',
                                    'MC-PAD-9': 'Ink tray M/C Conversion', 'OT-PAD-1': 'Cleaning and test colors (UV)',
                                    'OT-PAD-2': 'Waiting QC', 'OT-PAD-3': 'Test', 'OT-PAD-4': 'No Order',
                                    'OT-PAD-5': 'Formal meeting', 'OT-PAD-6': 'Internal Overhaul',
                                    'OT-PAD-7': 'Cleaning', 'OT-PAD-8': 'No Operator',
                                    'OT-PAD-9': 'Waiting Technician', 'OT-PAD10': 'Waiting - Next Operation',
                                    'OT-PAD11': 'Wait Parts Pad-Mask', 'OT-PAD12': '5S Activities',
                                    'OT-PAD13': 'Switch Break', 'OT-PAD14': 'Adjust Viscosity',
                                    'OT-PAD15': 'Other', 'OT-PAD16': 'INFIRMAL MEETING',
                                    'OT-PAD17': 'EXTERNAL OVERHAUL', 'OT-PAD18': 'Wait Parts Pa - Plastic'
                                }
                                df_display['Description'] = df_display['Reason'].map(lambda r: downtime_mapping.get(r, 'Unknown'))
                                df_display['Total NOT Loss (Hrs.)'] = df_display['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                df_display = df_display.drop(columns=['Actual_Runtime'])
                                df_total = df_sub.groupby(['Employee', 'Machine']).agg({'Actual_Runtime': 'sum'}).reset_index()
                                df_total['Total (Hrs.)'] = df_total['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                df_total = df_total.drop(columns=['Actual_Runtime'])
                                df_display = df_display.merge(df_total, on=['Employee', 'Machine'], how='left')
                                df_display = df_display[['Employee', 'Machine', 'Reason', 'Description', 'Total NOT Loss (Hrs.)', 'Total (Hrs.)']]
                                mask = df_display.duplicated(subset=['Employee', 'Machine'], keep='last')
                                df_display.loc[mask, 'Total (Hrs.)'] = ""
                            elif type_name == "SETUP":
                                df_display = df_sub.groupby(['Employee', 'Machine']).agg({'Actual_Setup_Time': 'sum'}).reset_index()
                                df_display = df_display.rename(columns={'Actual_Setup_Time': 'Total Actual Setup Time (Hrs.)'})
                            elif type_name == "REWORK":
                                df_display = df_sub.groupby(['Employee', 'Machine']).agg({'Actual_Runtime': 'sum'}).reset_index()
                                df_display = df_display.rename(columns={'Actual_Runtime': 'Total NOT Rework (Hrs.)'})
                            else:
                                df_display = df_sub.copy()
                            if not df_display.empty:
                                df_display.index = range(1, len(df_display) + 1)
                                st.dataframe(df_display, use_container_width=True)
                            else:
                                st.info(f"No structural record calculated for {type_name}.")

                        with st.expander("Click to view information about Shift A."):
                            shift_a_df = _df[_df['Shift_Group'] == 'Shift A']
                            sub_tab_a1, sub_tab_a2, sub_tab_a3, sub_tab_a4 = st.tabs([":blue[BACKFLSH]", ":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                            with sub_tab_a1:
                                display_emp_table(shift_a_df[shift_a_df['Type'] == 'BACKFLSH'], "BACKFLSH")
                            with sub_tab_a2:
                                display_emp_table(shift_a_df[shift_a_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                            with sub_tab_a3:
                                display_emp_table(shift_a_df[shift_a_df['Type'] == 'SETUP'], "SETUP")
                            with sub_tab_a4:
                                display_emp_table(shift_a_df[shift_a_df['Type'] == 'REWORK'], "REWORK")

                        with st.expander("Click to view information about Shift C."):
                            shift_c_df = _df[_df['Shift_Group'] == 'Shift C']
                            sub_tab_c1, sub_tab_c2, sub_tab_c3, sub_tab_c4 = st.tabs([":blue[BACKFLSH]", ":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                            with sub_tab_c1:
                                display_emp_table(shift_c_df[shift_c_df['Type'] == 'BACKFLSH'], "BACKFLSH")
                            with sub_tab_c2:
                                display_emp_table(shift_c_df[shift_c_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                            with sub_tab_c3:
                                display_emp_table(shift_c_df[shift_c_df['Type'] == 'SETUP'], "SETUP")
                            with sub_tab_c4:
                                display_emp_table(shift_c_df[shift_c_df['Type'] == 'REWORK'], "REWORK")

                    if _is_sup_selected and not individual_df.empty:
                        # Forman: logic เดียวกับ Operator เป๊ะ ๆ
                        _render_actual_runtime_only_view(
                            individual_df, "Forman",
                            "individual_sup_chart_1", "sup"
                        )

                    elif _is_op_selected and not individual_df.empty:
                        # Operator: logic เดียวกับ Forman เป๊ะ ๆ
                        _render_actual_runtime_only_view(
                            individual_df, "Operator",
                            "individual_op_chart_1", "op"
                        )

                    else:
                        # คำนวณของพนักงานทั่วไป (MJT / SUB)
                        # ใช้ individual_df ของคนที่เลือกอย่างเดียว ไม่ใช่รวมทั้งแผนก
                        if not individual_df.empty:
                            emp_agg_df = data_processing.aggregate_by_shift_daily(individual_df, custom_hours_dict=custom_hours_dict, by_mode="employee")

                            if not emp_agg_df.empty:
                                emp_agg_df['Display_Date'] = emp_agg_df['Date'].dt.strftime('%d-%m-%y')
                                emp_agg_df['Actual Down Time'] = (emp_agg_df['NOT'] - emp_agg_df['NAT']).apply(lambda x: x + 0.0)
                                emp_agg_df['Disaster Downtime'] = -emp_agg_df['Unplanned']

                                # กราฟ: เช็ค NOT=0 ทีละแถว
                                # - NOT=0 ไม่มี Disaster -> NAT=0 ไม่โชว์ในกราฟ
                                # - NOT=0 แต่มี Disaster -> โชว์กราฟปกติ คำนวณ NAT เหมือนเดิม
                                _no_prod_mask = (
                                    (emp_agg_df['NOT'].abs() <= 0.001) &
                                    (emp_agg_df['Disaster Downtime'].abs() <= 0.001)
                                )
                                emp_agg_df.loc[_no_prod_mask, 'NAT'] = 0.0
                                emp_agg_df_chart = emp_agg_df[~_no_prod_mask].copy()

                                emp_agg_a = emp_agg_df[emp_agg_df['Shift_Group'] == 'Shift A']
                                emp_agg_c = emp_agg_df[emp_agg_df['Shift_Group'] == 'Shift C']

                                plan_e_shift_a = emp_agg_a['NAT'].sum() if not emp_agg_a.empty else 0.0
                                plan_e_shift_c = emp_agg_c['NAT'].sum() if not emp_agg_c.empty else 0.0
                                plan_e_total = emp_agg_df['NAT'].sum()

                                not_e_a = emp_agg_a['NOT'].sum() if not emp_agg_a.empty else 0.0
                                setup_e_a = individual_df[(individual_df['Shift_Group'] == 'Shift A') & (individual_df['Type'] == 'SETUP')]['Actual_Setup_Time'].sum()

                                not_e_c = emp_agg_c['NOT'].sum() if not emp_agg_c.empty else 0.0
                                setup_e_c = individual_df[(individual_df['Shift_Group'] == 'Shift C') & (individual_df['Type'] == 'SETUP')]['Actual_Setup_Time'].sum()

                                not_e_total = emp_agg_df['NOT'].sum()
                                setup_e_total = individual_df[individual_df['Type'] == 'SETUP']['Actual_Setup_Time'].sum()

                                unplanned_dt_e_df = individual_df[(individual_df['Type'] == 'DOWNTIME') & (~individual_df['Reason'].isin(DOWNTIME_PLAN_CODES))]
                                unplanned_e_a = unplanned_dt_e_df[unplanned_dt_e_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                                unplanned_e_c = unplanned_dt_e_df[unplanned_dt_e_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                                unplanned_e_total = unplanned_dt_e_df['Actual_Runtime'].sum()

                                rework_e_df = individual_df[individual_df['Type'] == 'REWORK']
                                rework_e_a = rework_e_df[rework_e_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                                rework_e_c = rework_e_df[rework_e_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                                rework_e_total = rework_e_df['Actual_Runtime'].sum()

                                actual_e_shift_a = not_e_a + unplanned_e_a + rework_e_a
                                actual_e_shift_c = not_e_c + unplanned_e_c + rework_e_c
                                actual_e_total = not_e_total + unplanned_e_total + rework_e_total

                                # Disaster Downtime = Unplanned DT Actual_Runtime + SETUP Actual_Setup_Time (สูตรจาก Tab 1)
                                disaster_e_a     = unplanned_e_a + setup_e_a
                                disaster_e_c     = unplanned_e_c + setup_e_c
                                disaster_e_total = unplanned_e_total + setup_e_total

                                st.markdown("##### Total Planned Runtime for Selected Employee")
                                emp_p_col1, emp_p_col2, emp_p_col3 = st.columns(3)
                                with emp_p_col1:
                                    st.metric(label="Shift A (NAT)", value=f"{plan_e_shift_a:,.2f} Hrs.")
                                with emp_p_col2:
                                    st.metric(label="Shift C (NAT)", value=f"{plan_e_shift_c:,.2f} Hrs.")
                                with emp_p_col3:
                                    st.metric(label="Total Planned Runtime Hours", value=f"{plan_e_total:,.2f} Hrs.")

                                st.markdown("##### Total Actual Runtime for Selected Employee")
                                emp_a_col1, emp_a_col2, emp_a_col3 = st.columns(3)
                                with emp_a_col1:
                                    st.metric(label="Shift A", value=f"{actual_e_shift_a:,.2f} Hrs.")
                                    st.markdown(
                                        f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #1E90FF;">'
                                        f'<b>Shift A:</b><br>'
                                        f'• RUNTIME: {not_e_a:,.2f} Hrs.<br>'
                                        f'• DOWNTIME: {unplanned_e_a:,.2f} Hrs.<br>'
                                        f'• SETUP: {setup_e_a:,.2f} Hrs.<br>'
                                        f'• REWORK: {rework_e_a:,.2f} Hrs.<br>'
                                        f'</div>',
                                        unsafe_allow_html=True
                                    )

                                with emp_a_col2:
                                    st.metric(label="Shift C", value=f"{actual_e_shift_c:,.2f} Hrs.")
                                    st.markdown(
                                        f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #F39C12;">'
                                        f'<b>Shift C:</b><br>'
                                        f'• RUNTIME: {not_e_c:,.2f} Hrs.<br>'
                                        f'• DOWNTIME: {unplanned_e_c:,.2f} Hrs.<br>'
                                        f'• SETUP: {setup_e_c:,.2f} Hrs.<br>'
                                        f'• REWORK: {rework_e_c:,.2f} Hrs.<br>'
                                        f'</div>',
                                        unsafe_allow_html=True
                                    )

                                with emp_a_col3:
                                    st.metric(label="Total Actual Runtime Hours", value=f"{actual_e_total:,.2f} Hrs.")
                                    st.markdown(
                                        f'<div style="font-size:0.85rem;color:#666;background-color:#f9f9f9;padding:5px 10px;border-radius:4px;line-height:1.4;border-left:3px solid #2ECC71;">'
                                        f'<b>Total:</b><br>'
                                        f'• RUNTIME: {not_e_total:,.2f} Hrs.<br>'
                                        f'• DOWNTIME: {unplanned_e_total:,.2f} Hrs.<br>'
                                        f'• SETUP: {setup_e_total:,.2f} Hrs.<br>'
                                        f'• REWORK: {rework_e_total:,.2f} Hrs.<br>'
                                        f'</div>',
                                        unsafe_allow_html=True
                                    )

                                st.markdown(f"##### Detailed 5-Core Operational Dimension Metric Chart for: {search_emp}")
                                fig_emp_5bar = components.generate_shift_chart(emp_agg_df_chart, time_mode, iot_first=False)
                                st.plotly_chart(fig_emp_5bar, use_container_width=True, key="individual_emp_5bar_chart")

                                st.write("---")
                                st.markdown(f"##### Cumulative Time Proportion Analysis for: {search_emp}")
                                fig_emp_prop = components.generate_single_bar_chart(emp_agg_df_chart, time_mode)
                                st.plotly_chart(fig_emp_prop, use_container_width=True, key="individual_emp_prop_chart")

                                st.write("---")
                                st.markdown(f"##### Individual Employee Loss Time & Overtime — {search_emp}")
                                # ใช้ emp_agg_df เต็ม ๆ (ไม่ใช่ emp_agg_df_chart ที่ตัดแถว NOT=0-ไม่มี-Disaster ออกไปแล้ว)
                                # จะได้ไม่พลาดแถวที่ NOT=0 แต่มี Disaster Downtime
                                _emp_lt_ot = emp_agg_df.copy()
                                _emp_lt_ot_diff = _emp_lt_ot['Actual Down Time'] - _emp_lt_ot['Disaster Downtime']
                                _emp_lt_ot['Loss Time (Hrs.)'] = _emp_lt_ot_diff.apply(lambda x: round(-x, 2) if x < -0.02 else 0.0)
                                _emp_lt_ot['Overtime (Hrs.)']  = _emp_lt_ot_diff.apply(lambda x: round( x, 2) if x >  0.02 else 0.0)
                                _emp_lt_ot['No NOT (Disaster)'] = (
                                    (_emp_lt_ot['NOT'].abs() <= 0.001) & (_emp_lt_ot['Disaster Downtime'].abs() > 0.001)
                                )

                                # เอาแค่แถวที่ Loss Time หรือ Overtime เกิน 0.02 (ต่ำกว่านี้ตัดทิ้ง)
                                _emp_lt_ot_show = _emp_lt_ot[
                                    (_emp_lt_ot['Loss Time (Hrs.)'] > 0.0) | (_emp_lt_ot['Overtime (Hrs.)'] > 0.0)
                                ]

                                if not _emp_lt_ot_show.empty:
                                    _emp_lt_ot_tbl = _emp_lt_ot_show[
                                        ['Display_Date', 'Shift_Group', 'Loss Time (Hrs.)', 'Overtime (Hrs.)', 'No NOT (Disaster)']
                                    ].rename(columns={'Display_Date': 'Date', 'Shift_Group': 'Shift'}).sort_values('Date').reset_index(drop=True)

                                    _emp_lt_ot_flag = _emp_lt_ot_tbl['No NOT (Disaster)']
                                    _emp_lt_ot_disp = _emp_lt_ot_tbl.drop(columns=['No NOT (Disaster)']).copy()
                                    _emp_lt_ot_disp['Loss Time (Hrs.)'] = _emp_lt_ot_disp['Loss Time (Hrs.)'].map(lambda x: f"{x:,.2f}")
                                    _emp_lt_ot_disp['Overtime (Hrs.)'] = _emp_lt_ot_disp['Overtime (Hrs.)'].map(lambda x: f"{x:,.2f}")

                                    def _hl_emp_lt_ot(row):
                                        if _emp_lt_ot_flag.iloc[row.name]:
                                            return ['background-color:#FFF3CD;color:#856404'] * len(row)
                                        return [''] * len(row)

                                    st.dataframe(_emp_lt_ot_disp.style.apply(_hl_emp_lt_ot, axis=1), use_container_width=True)
                                    if _emp_lt_ot_flag.any():
                                        st.caption("\U0001f7e1 Highlighted: NOT = 0 but Disaster Downtime recorded — included for reference.")
                                else:
                                    st.info("No Loss Time or Overtime greater than 0.02 was found for this employee.")


                            st.write("---")
                            st.markdown(f"##### Employee Operational Breakdown.")

                            def display_emp_table(df_sub, type_name):
                                st.markdown(f"**Summary table of item information {type_name}**")

                                if df_sub.empty:
                                    st.info(f"No type transaction history discovered under {type_name} over this sector.")
                                    return

                                for col in ['Employee', 'Machine', 'Reason', 'Item_Number']:
                                    if col in df_sub.columns:
                                        df_sub[col] = df_sub[col].astype(str).str.strip()

                                if type_name == "BACKFLSH":
                                    df_display = df_sub.groupby(['Employee', 'Machine']).agg({
                                        'Plan_Runtime': 'sum',
                                        'Actual_Runtime': 'sum',
                                        'Item_Number': lambda x: ", ".join([str(i) for i in x.unique() if str(i).upper() != 'NAN' and str(i).strip() != ''])
                                    }).reset_index()
                                    df_display = df_display.rename(columns={
                                        'Plan_Runtime': 'Total IOT (Hrs.)',
                                        'Actual_Runtime': 'Total NOT (Hrs.)',
                                        'Item_Number': 'Processed Item Numbers'
                                    })
                                elif type_name == "DOWNTIME":
                                    df_display = df_sub.groupby(['Employee', 'Machine', 'Reason']).agg({
                                        'Actual_Runtime': 'sum'
                                    }).reset_index()
                                    downtime_mapping = {
                                        'MC-PAD-1': {'Description': 'Repair jig'}, 'MC-PAD-2': {'Description': 'Electric System-Pad'},
                                        'MC-PAD-3': {'Description': 'Mechanic Sytem-Pad'}, 'MC-PAD-4': {'Description': 'Adjust Position'},
                                        'MC-PAD-5': {'Description': 'Preventive MA. Plan'}, 'MC-PAD-6': {'Description': 'Plate Damge'},
                                        'MC-PAD-7': {'Description': 'Change Silicon+Adjust'}, 'MC-PAD-8': {'Description': 'Change Doctor Blade+Adju'},
                                        'MC-PAD-9': {'Description': 'Ink tray M/C Conversion'}, 'OT-PAD-1': {'Description': 'Cleaning and test colors (UV)'},
                                        'OT-PAD-2': {'Description': 'Waiting QC'}, 'OT-PAD-3': {'Description': 'Test'},
                                        'OT-PAD-4': {'Description': 'No Order'}, 'OT-PAD-5': {'Description': 'Formal meeting'},
                                        'OT-PAD-6': {'Description': 'Internal Overhaul'}, 'OT-PAD-7': {'Description': 'Cleaning'},
                                        'OT-PAD-8': {'Description': 'No Operator'}, 'OT-PAD-9': {'Description': 'Waiting Technician'},
                                        'OT-PAD10': {'Description': 'Waiting - Next Operation'}, 'OT-PAD11': {'Description': 'Wait Parts Pad-Mask'},
                                        'OT-PAD12': {'Description': '5S Activities'}, 'OT-PAD13': {'Description': 'Switch Break'},
                                        'OT-PAD14': {'Description': 'Adjust Viscosity'}, 'OT-PAD15': {'Description': 'Other'},
                                        'OT-PAD16': {'Description': 'INFIRMAL MEETING'}, 'OT-PAD17': {'Description': 'EXTERNAL OVERHAUL'},
                                        'OT-PAD18': {'Description': 'Wait Parts Pa - Plastic'}
                                    }
                                    df_display['Description'] = df_display['Reason'].map(lambda r: downtime_mapping.get(r, {}).get('Description', 'Unknown'))
                                    df_display['Total NOT Loss (Hrs.)'] = df_display['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                    df_display = df_display.drop(columns=['Actual_Runtime'])
                                    df_total = df_sub.groupby(['Employee', 'Machine']).agg({'Actual_Runtime': 'sum'}).reset_index()
                                    df_total['Total (Hrs.)'] = df_total['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                    df_total = df_total.drop(columns=['Actual_Runtime'])
                                    df_display = df_display.merge(df_total, on=['Employee', 'Machine'], how='left')
                                    column_order = ['Employee', 'Machine', 'Reason', 'Description', 'Total NOT Loss (Hrs.)', 'Total (Hrs.)']
                                    df_display = df_display[column_order]
                                    mask = df_display.duplicated(subset=['Employee', 'Machine'], keep='last')
                                    df_display.loc[mask, 'Total (Hrs.)'] = ""
                                elif type_name == "SETUP":
                                    df_display = df_sub.groupby(['Employee', 'Machine']).agg({'Actual_Setup_Time': 'sum'}).reset_index()
                                    df_display = df_display.rename(columns={'Actual_Setup_Time': 'Total Actual Setup Time (Hrs.)'})
                                elif type_name == "REWORK":
                                    df_display = df_sub.groupby(['Employee', 'Machine']).agg({'Actual_Runtime': 'sum'}).reset_index()
                                    df_display = df_display.rename(columns={'Actual_Runtime': 'Total NOT Rework (Hrs.)'})
                                else:
                                    df_display = df_sub.copy()

                                if not df_display.empty:
                                    df_display.index = range(1, len(df_display) + 1)
                                    st.dataframe(df_display, use_container_width=True)
                                else:
                                    st.info(f"No structural record calculated for {type_name}.")

                            with st.expander("Click to view information about Shift A."):
                                shift_a_df = individual_df[individual_df['Shift_Group'] == 'Shift A']
                                sub_tab_a1, sub_tab_a2, sub_tab_a3, sub_tab_a4 = st.tabs([":blue[BACKFLSH]", ":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                                with sub_tab_a1:
                                    display_emp_table(shift_a_df[shift_a_df['Type'] == 'BACKFLSH'], "BACKFLSH")
                                with sub_tab_a2:
                                    display_emp_table(shift_a_df[shift_a_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                                with sub_tab_a3:
                                    display_emp_table(shift_a_df[shift_a_df['Type'] == 'SETUP'], "SETUP")
                                with sub_tab_a4:
                                    display_emp_table(shift_a_df[shift_a_df['Type'] == 'REWORK'], "REWORK")

                            with st.expander("Click to view information about Shift C."):
                                shift_c_df = individual_df[individual_df['Shift_Group'] == 'Shift C']
                                sub_tab_c1, sub_tab_c2, sub_tab_c3, sub_tab_c4 = st.tabs([":blue[BACKFLSH]", ":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                                with sub_tab_c1:
                                    display_emp_table(shift_c_df[shift_c_df['Type'] == 'BACKFLSH'], "BACKFLSH")
                                with sub_tab_c2:
                                    display_emp_table(shift_c_df[shift_c_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                                with sub_tab_c3:
                                    display_emp_table(shift_c_df[shift_c_df['Type'] == 'SETUP'], "SETUP")
                                with sub_tab_c4:
                                    display_emp_table(shift_c_df[shift_c_df['Type'] == 'REWORK'], "REWORK")
                        else:
                            st.info("No transaction records found for this employee in the selected period.")

            # ─────────────────────────────────────────────────────────────────
            # Tab 3 — "Machine Overview": ภาพรวมเครื่องจักรทั้งหมด
            # โครงสร้างคล้าย Tab 1 (Technician Overview) แต่มองที่เครื่องจักรแทนคน
            # ใช้ filtered_df (ตัด EXCLUDE_MACHINES ออกไปแล้ว) เป็นข้อมูลตั้งต้นเสมอ
            # ดังนั้นเครื่องจักรรหัส 001-100 (ของปลอม/คีย์ข้อมูลผิด) จะไม่โผล่มาที่นี่เลย
            # ขั้นตอนหลัก: วาดกราฟรวม -> คำนวณ Loss Time/Overtime แยกทีละเครื่อง (วนลูป) -> โชว์ตาราง
            # ─────────────────────────────────────────────────────────────────
            with tab3:
                st.subheader("Equipment Time Efficiency Overview Analysis")
                check_machine_alerts(filtered_df)

                if not df_grouped_mach.empty:
                    st.markdown("##### Machine Time Chart (Comparison of Operational Hours per Shift)")
                    fig_m1 = components.generate_shift_chart(df_grouped_mach, time_mode, iot_first=False)
                    st.plotly_chart(fig_m1, use_container_width=True, key="mach_shift_chart")

                    st.write("---")
                    st.markdown("##### Cumulative Machine Operational Proportion Analysis")
                    fig_m2 = components.generate_single_bar_chart(df_grouped_mach, time_mode)
                    st.plotly_chart(fig_m2, use_container_width=True, key="mach_single_bar_chart")

                    st.write("---")

                    # วนลูปคำนวณ Loss Time / Overtime ทีละเครื่องจักร (เรียก aggregate_by_shift_daily
                    # ซ้ำหนึ่งครั้งต่อเครื่อง) เพื่อเอาไปทำตารางเปรียบเทียบด้านล่าง — จุดนี้เป็น hot path
                    # ที่รู้กันว่าไม่ใช่วิธีเร็วที่สุด (เทียบกับการรวมทุกเครื่องในการ groupby ครั้งเดียว)
                    # แต่ผลลัพธ์ถูกต้อง เก็บไว้แบบนี้เพื่อความง่ายในการอ่านโค้ด
                    mach_metrics_data = []
                    if 'Machine' in filtered_df.columns:
                        _excl_mach_loop = set(data_processing.EXCLUDE_MACHINES)
                        for mach in sorted(m for m in filtered_df['Machine'].dropna().unique()
                                           if m not in _excl_mach_loop):
                            mach_sub = filtered_df[filtered_df['Machine'] == mach]
                            mach_daily = data_processing.aggregate_by_shift_daily(mach_sub, custom_hours_dict=custom_hours_dict, by_mode="machine")
                            if not mach_daily.empty:
                                # ตัดแถว zero-runtime (NOT=0,IOT=0,Disaster=0) ออกก่อนคำนวณ
                                if 'Is_Zero_Runtime' in mach_daily.columns:
                                    mach_daily = mach_daily[~mach_daily['Is_Zero_Runtime']].copy()
                                if mach_daily.empty:
                                    continue
                                mach_daily['Actual Down Time'] = (mach_daily['NOT'] - mach_daily['NAT']).apply(lambda x: x + 0.0)
                                mach_daily['Disaster Downtime'] = -mach_daily['Unplanned']

                                diff = mach_daily['Actual Down Time'] - mach_daily['Disaster Downtime']
                                mach_daily['Loss_Time'] = diff.apply(lambda x: -x if x < -0.02 else 0.0)
                                mach_daily['Overtime'] = diff.apply(lambda x:  x if x >  0.02 else 0.0)

                                loss_a = mach_daily[mach_daily['Shift_Group'] == 'Shift A']['Loss_Time'].sum()
                                loss_c = mach_daily[mach_daily['Shift_Group'] == 'Shift C']['Loss_Time'].sum()
                                ot_a = mach_daily[mach_daily['Shift_Group'] == 'Shift A']['Overtime'].sum()
                                ot_c = mach_daily[mach_daily['Shift_Group'] == 'Shift C']['Overtime'].sum()

                                mach_metrics_data.append({
                                    'Machine': mach,
                                    'Shift A Loss Time': loss_a,
                                    'Shift C Loss Time': loss_c,
                                    'Shift A Overtime': ot_a,
                                    'Shift C Overtime': ot_c
                                })
                    df_mach_metrics = pd.DataFrame(mach_metrics_data)

                    st.markdown("##### Individual Machine Loss Time.")
                    with st.expander("Click to view the detailed Loss Time table for Shift A machines."):
                        if not df_mach_metrics.empty:
                            df_m_a_show = df_mach_metrics[df_mach_metrics['Shift A Loss Time'] > 0.02][['Machine', 'Shift A Loss Time']].rename(columns={'Shift A Loss Time': 'Loss Time (Hrs.)'})
                            if not df_m_a_show.empty:
                                df_m_a_show = df_m_a_show.sort_values(by='Loss Time (Hrs.)', ascending=False).reset_index(drop=True)
                                st.dataframe(df_m_a_show, use_container_width=True)
                            else:
                                st.info("No machine data with a Loss Time greater than 0.02 was found in Shift A.")
                        else:
                            st.info("No machine information was found for Shift A.")

                    with st.expander("Click to view the detailed Loss Time table for Shift C machines."):
                        if not df_mach_metrics.empty:
                            df_m_c_show = df_mach_metrics[df_mach_metrics['Shift C Loss Time'] > 0.02][['Machine', 'Shift C Loss Time']].rename(columns={'Shift C Loss Time': 'Loss Time (Hrs.)'})
                            if not df_m_c_show.empty:
                                df_m_c_show = df_m_c_show.sort_values(by='Loss Time (Hrs.)', ascending=False).reset_index(drop=True)
                                st.dataframe(df_m_c_show, use_container_width=True)
                            else:
                                st.info("No machine data with a Loss Time greater than 0.02 was found in Shift C.")
                        else:
                            st.info("No machine information was found for Shift C.")

                    st.markdown("##### Individual Machine Overtime.")
                    with st.expander("Click to view the detailed Overtime table for Shift A machines."):
                        if not df_mach_metrics.empty:
                            df_m_a_ot_show = df_mach_metrics[df_mach_metrics['Shift A Overtime'] > 0.02][['Machine', 'Shift A Overtime']].rename(columns={'Shift A Overtime': 'Overtime (Hrs.)'})
                            if not df_m_a_ot_show.empty:
                                df_m_a_ot_show = df_m_a_ot_show.sort_values(by='Overtime (Hrs.)', ascending=False).reset_index(drop=True)
                                st.dataframe(df_m_a_ot_show, use_container_width=True)
                            else:
                                st.info("No machine data with an Overtime greater than 0.02 was found in Shift A.")
                        else:
                            st.info("No machine information was found for Shift A.")

                    with st.expander("Click to view the detailed Overtime table for Shift C machines."):
                        if not df_mach_metrics.empty:
                            df_m_c_ot_show = df_mach_metrics[df_mach_metrics['Shift C Overtime'] > 0.02][['Machine', 'Shift C Overtime']].rename(columns={'Shift C Overtime': 'Overtime (Hrs.)'})
                            if not df_m_c_ot_show.empty:
                                df_m_c_ot_show = df_m_c_ot_show.sort_values(by='Overtime (Hrs.)', ascending=False).reset_index(drop=True)
                                st.dataframe(df_m_c_ot_show, use_container_width=True)
                            else:
                                st.info("No machine data with an Overtime greater than 0.02 was found in Shift C.")
                        else:
                            st.info("No machine information was found for Shift C.")
                else:
                    st.info("No record found to execute asset allocation summary matrix over this section.")

            # ─────────────────────────────────────────────────────────────────
            # Tab 4 — "by Machine": ค้นหาและดูรายละเอียดของเครื่องจักรทีละตัว
            # โครงสร้างเดียวกับ Tab 2 (by Employee) แต่สลับแกนเป็นเครื่องจักรแทนพนักงาน
            # เลือก "All Equipment" ดูสรุปทั้งหมด หรือเลือกเครื่องเดียวเพื่อดู breakdown
            # แยกตามประเภท BACKFLSH/DOWNTIME/SETUP/REWORK และแยกตามกะ A/C
            # ─────────────────────────────────────────────────────────────────
            with tab4:
                st.subheader("Equipment System Status and Performance Analytics Inquiry")

                if 'Machine' in filtered_df.columns:
                    _excl_mach_sel = set(data_processing.EXCLUDE_MACHINES)
                    mach_list = sorted([m for m in filtered_df['Machine'].dropna().unique()
                                        if m not in _excl_mach_sel])
                    search_mach = st.selectbox("Select or Search Equipment ID:", ["All Equipment"] + mach_list)

                    individual_mach_df = filtered_df[filtered_df['Machine'] == search_mach].copy() if search_mach != "All Equipment" else filtered_df.copy()

                    check_machine_alerts(individual_mach_df)

                    if not individual_mach_df.empty:
                        mach_agg_df = data_processing.aggregate_by_shift_daily(individual_mach_df, custom_hours_dict=custom_hours_dict, by_mode="machine")

                        if not mach_agg_df.empty:
                            mach_agg_df['Display_Date'] = mach_agg_df['Date'].dt.strftime('%d-%m-%y')

                            _izr = 'Is_Zero_Runtime' in mach_agg_df.columns

                            # All Equipment: ตัดทุกแถว zero ออกจากภาพรวม
                            if search_mach == 'All Equipment' and _izr:
                                mach_agg_df = mach_agg_df[~mach_agg_df['Is_Zero_Runtime']].copy()

                            # Individual machine: ระบุกะที่เป็น zero ทั้งหมด
                            # กะเหล่านั้นให้ NAT และค่าอื่นๆ = 0, ไม่แสดงในกราฟ
                            _zero_shifts = set()
                            if _izr and search_mach != 'All Equipment':
                                for _sh in ['Shift A', 'Shift C']:
                                    _sh_rows = mach_agg_df[mach_agg_df['Shift_Group'] == _sh]
                                    if not _sh_rows.empty and _sh_rows['Is_Zero_Runtime'].all():
                                        _zero_shifts.add(_sh)

                            mach_agg_df['Actual Down Time'] = (mach_agg_df['NOT'] - mach_agg_df['NAT']).apply(lambda x: x + 0.0)
                            mach_agg_df['Disaster Downtime'] = -mach_agg_df['Unplanned']

                            # DataFrame สำหรับกราฟ: ตัดกะที่เป็น zero ทั้งหมดออก
                            mach_agg_df_charts = mach_agg_df[~mach_agg_df['Shift_Group'].isin(_zero_shifts)].copy()

                            mach_agg_a = mach_agg_df[~mach_agg_df['Shift_Group'].isin(_zero_shifts) & (mach_agg_df['Shift_Group'] == 'Shift A')]
                            mach_agg_c = mach_agg_df[~mach_agg_df['Shift_Group'].isin(_zero_shifts) & (mach_agg_df['Shift_Group'] == 'Shift C')]

                            plan_m_shift_a = 0.0 if 'Shift A' in _zero_shifts else (mach_agg_a['NAT'].sum() if not mach_agg_a.empty else 0.0)
                            plan_m_shift_c = 0.0 if 'Shift C' in _zero_shifts else (mach_agg_c['NAT'].sum() if not mach_agg_c.empty else 0.0)
                            plan_m_total = plan_m_shift_a + plan_m_shift_c

                            not_a = 0.0 if 'Shift A' in _zero_shifts else (mach_agg_a['NOT'].sum() if not mach_agg_a.empty else 0.0)
                            _setup_df = individual_mach_df[individual_mach_df['Type'] == 'SETUP']
                            setup_a = 0.0 if 'Shift A' in _zero_shifts else _setup_df[_setup_df['Shift_Group'] == 'Shift A']['Actual_Setup_Time'].sum()

                            not_c = 0.0 if 'Shift C' in _zero_shifts else (mach_agg_c['NOT'].sum() if not mach_agg_c.empty else 0.0)
                            setup_c = 0.0 if 'Shift C' in _zero_shifts else _setup_df[_setup_df['Shift_Group'] == 'Shift C']['Actual_Setup_Time'].sum()

                            not_total = mach_agg_df['NOT'].sum()
                            setup_total = individual_mach_df[individual_mach_df['Type'] == 'SETUP']['Actual_Setup_Time'].sum()

                            unplanned_dt_df = individual_mach_df[(individual_mach_df['Type'] == 'DOWNTIME') & (~individual_mach_df['Reason'].isin(DOWNTIME_PLAN_CODES))]
                            unplanned_a = 0.0 if 'Shift A' in _zero_shifts else unplanned_dt_df[unplanned_dt_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                            unplanned_c = 0.0 if 'Shift C' in _zero_shifts else unplanned_dt_df[unplanned_dt_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                            unplanned_total = unplanned_a + unplanned_c

                            # เอา REWORK ของเครื่องมาคำนวณรวมด้วยตามเงื่อนไข
                            rework_m_df = individual_mach_df[individual_mach_df['Type'] == 'REWORK']
                            rework_m_a = rework_m_df[rework_m_df['Shift_Group'] == 'Shift A']['Actual_Runtime'].sum()
                            rework_m_c = rework_m_df[rework_m_df['Shift_Group'] == 'Shift C']['Actual_Runtime'].sum()
                            rework_m_total = rework_m_df['Actual_Runtime'].sum()

                            actual_m_shift_a = not_a + unplanned_a + setup_a
                            actual_m_shift_c = not_c + unplanned_c + setup_c
                            actual_m_total = not_total + unplanned_total + setup_total

                            st.markdown("##### Total Planned Runtime for Selected Machine")
                            mc_p_col1, mc_p_col2, mc_p_col3 = st.columns(3)
                            with mc_p_col1:
                                st.metric(label="Shift A (NAT)", value=f"{plan_m_shift_a:,.2f} Hrs.")
                            with mc_p_col2:
                                st.metric(label="Shift C (NAT)", value=f"{plan_m_shift_c:,.2f} Hrs.")
                            with mc_p_col3:
                                st.metric(label="Total Planned Runtime Hours", value=f"{plan_m_total:,.2f} Hrs.")

                            st.markdown("##### Total Actual Runtime for Selected Machine")
                            mc_a_col1, mc_a_col2, mc_a_col3 = st.columns(3)
                            with mc_a_col1:
                                st.metric(label="Shift A", value=f"{actual_m_shift_a:,.2f} Hrs.")
                                st.markdown(f"""
                                <div style="font-size: 0.85rem; color: #666; background-color: #f9f9f9; padding: 5px 10px; border-radius: 4px; line-height: 1.4; border-left: 3px solid #1E90FF;">
                                    <b>Shift A:</b><br>
                                    • RUNTIME: {not_a:,.2f} Hrs.<br>
                                    • DOWNTIME: {unplanned_a:,.2f} Hrs.<br>
                                    • SETUP: {setup_a:,.2f} Hrs.<br>
                                    • REWORK: {rework_m_a:,.2f} Hrs.
                                    </div>
                                """, unsafe_allow_html=True)

                            with mc_a_col2:
                                st.metric(label="Shift C", value=f"{actual_m_shift_c:,.2f} Hrs.")
                                st.markdown(f"""
                                <div style="font-size: 0.85rem; color: #666; background-color: #f9f9f9; padding: 5px 10px; border-radius: 4px; line-height: 1.4; border-left: 3px solid #F39C12;">
                                    <b>Shift C:</b><br>
                                    • RUNTIME: {not_c:,.2f} Hrs.<br>
                                    • DOWNTIME: {unplanned_c:,.2f} Hrs.<br>
                                    • SETUP: {setup_c:,.2f} Hrs.<br>
                                    • REWORK: {rework_m_c:,.2f} Hrs.
                                    </div>
                                """, unsafe_allow_html=True)

                            with mc_a_col3:
                                st.metric(label="Total Actual Runtime Hours", value=f"{actual_m_total:,.2f} Hrs.")
                                st.markdown(f"""
                                <div style="font-size: 0.85rem; color: #666; background-color: #f9f9f9; padding: 5px 10px; border-radius: 4px; line-height: 1.4; border-left: 3px solid #2ECC71;">
                                    <b>Total:</b><br>
                                    • RUNTIME: {not_total:,.2f} Hrs.<br>
                                    • DOWNTIME: {unplanned_total:,.2f} Hrs.<br>
                                    • SETUP: {setup_total:,.2f} Hrs.<br>
                                    • REWORK: {rework_m_total:,.2f} Hrs.
                                    </div>
                                """, unsafe_allow_html=True)

                            st.markdown(f"##### Equipment Performance Comparison Chart: {search_mach}")
                            if not mach_agg_df_charts.empty:
                                fig_mach_5bar = components.generate_shift_chart(mach_agg_df_charts, time_mode, iot_first=False)
                                st.plotly_chart(fig_mach_5bar, use_container_width=True, key="individual_mach_5bar_chart")

                                st.write("---")
                                st.markdown(f"##### Cumulative Proportion Tracking for: {search_mach}")
                                fig_mach_prop = components.generate_single_bar_chart(mach_agg_df_charts, time_mode)
                                st.plotly_chart(fig_mach_prop, use_container_width=True, key="individual_mach_prop_chart")
                            else:
                                st.info(f"ไม่มีข้อมูลกราฟสำหรับเครื่อง **{search_mach}** — ทุกกะมี NOT = 0, IOT = 0 และ Disaster = 0")

                        st.write("---")
                        st.markdown(f"##### Machine Operational Breakdown")

                        def display_mach_table(df_sub, type_name):
                            st.markdown(f"**Summary table of item information {type_name}**")

                            if df_sub.empty:
                                st.info(f"No machine type transaction history discovered under {type_name} over this sector.")
                                return

                            for col in ['Machine', 'Reason', 'Item_Number', 'Employee']:
                                if col in df_sub.columns:
                                    df_sub[col] = df_sub[col].astype(str).str.strip()

                            if type_name == "BACKFLSH":
                                df_display = df_sub.groupby(['Machine', 'Employee']).agg({
                                    'Plan_Runtime': 'sum',
                                    'Actual_Runtime': 'sum',
                                    'Item_Number': lambda x: ", ".join([str(i) for i in x.unique() if str(i).upper() != 'NAN' and str(i).strip() != ''])
                                }).reset_index()
                                df_display = df_display.rename(columns={
                                    'Plan_Runtime': 'Total IOT (Hrs.)',
                                    'Actual_Runtime': 'Total NOT (Hrs.)',
                                    'Item_Number': 'Processed Item Numbers'
                                })
                            elif type_name == "DOWNTIME":
                                df_display = df_sub.groupby(['Machine', 'Reason']).agg({
                                    'Actual_Runtime': 'sum'
                                }).reset_index()

                                downtime_mapping = {
                                    'MC-PAD-1': {'Description': 'Repair jig'},
                                    'MC-PAD-2': {'Description': 'Electric System-Pad'},
                                    'MC-PAD-3': {'Description': 'Mechanic Sytem-Pad'},
                                    'MC-PAD-4': {'Description': 'Adjust Position'},
                                    'MC-PAD-5': {'Description': 'Preventive MA. Plan'},
                                    'MC-PAD-6': {'Description': 'Plate Damge'},
                                    'MC-PAD-7': {'Description': 'Change Silicon+Adjust'},
                                    'MC-PAD-8': {'Description': 'Change Doctor Blade+Adju'},
                                    'MC-PAD-9': {'Description': 'Ink tray M/C Conversion'},
                                    'OT-PAD-1': {'Description': 'Cleaning and test colors (UV)'},
                                    'OT-PAD-2': {'Description': 'Waiting QC'},
                                    'OT-PAD-3': {'Description': 'Test'},
                                    'OT-PAD-4': {'Description': 'No Order'},
                                    'OT-PAD-5': {'Description': 'Formal meeting'},
                                    'OT-PAD-6': {'Description': 'Internal Overhaul'},
                                    'OT-PAD-7': {'Description': 'Cleaning'},
                                    'OT-PAD-8': {'Description': 'No Operator'},
                                    'OT-PAD-9': {'Description': 'Waiting Technician'},
                                    'OT-PAD10': {'Description': 'Waiting - Next Operation'},
                                    'OT-PAD11': {'Description': 'Wait Parts Pad-Mask'},
                                    'OT-PAD12': {'Description': '5S Activities'},
                                    'OT-PAD13': {'Description': 'Switch Break'},
                                    'OT-PAD14': {'Description': 'Adjust Viscosity'},
                                    'OT-PAD15': {'Description': 'Other'},
                                    'OT-PAD16': {'Description': 'INFIRMAL MEETING'},
                                    'OT-PAD17': {'Description': 'EXTERNAL OVERHAUL'},
                                    'OT-PAD18': {'Description': 'Wait Parts Pa - Plastic'}
                                }

                                df_display['Description'] = df_display['Reason'].map(lambda r: downtime_mapping.get(r, {}).get('Description', 'Unknown'))
                                df_display['Total NOT Loss (Hrs.)'] = df_display['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                df_display = df_display.drop(columns=['Actual_Runtime'])

                                df_total = df_sub.groupby('Machine').agg({'Actual_Runtime': 'sum'}).reset_index()
                                df_total['Total (Hrs.)'] = df_total['Actual_Runtime'].map(lambda x: f"{x:,.2f}")
                                df_total = df_total.drop(columns=['Actual_Runtime'])

                                df_display = df_display.merge(df_total, on='Machine', how='left')

                                column_order = ['Machine', 'Reason', 'Description', 'Total NOT Loss (Hrs.)', 'Total (Hrs.)']
                                df_display = df_display[column_order]
                                mask = df_display.duplicated(subset=['Machine'], keep='last')
                                df_display.loc[mask, 'Total (Hrs.)'] = ""

                            elif type_name == "SETUP":
                                df_display = df_sub.groupby(['Machine']).agg({
                                    'Actual_Setup_Time': 'sum'
                                }).reset_index()
                                df_display = df_display.rename(columns={'Actual_Setup_Time': 'Total Actual Setup Time (Hrs.)'})
                            elif type_name == "REWORK":
                                df_display = df_sub.groupby(['Machine']).agg({
                                    'Actual_Runtime': 'sum'
                                }).reset_index()
                                df_display = df_display.rename(columns={'Actual_Runtime': 'Total NOT Rework (Hrs.)'})
                            else:
                                df_display = df_sub.copy()

                            if not df_display.empty:
                                df_display.index = range(1, len(df_display) + 1)
                                st.dataframe(df_display, use_container_width=True)
                            else:
                                st.info(f"No structural machine record calculated for {type_name}.")

                        with st.expander("Click to view information about Shift A machinery."):
                            mach_shift_a_df = individual_mach_df[individual_mach_df['Shift_Group'] == 'Shift A']
                            sub_tab_ma1, sub_tab_ma2, sub_tab_ma3, sub_tab_ma4 = st.tabs([":blue[BACKFLSH]", ":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                            with sub_tab_ma1:
                                display_mach_table(mach_shift_a_df[mach_shift_a_df['Type'] == 'BACKFLSH'], "BACKFLSH")
                            with sub_tab_ma2:
                                display_mach_table(mach_shift_a_df[mach_shift_a_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                            with sub_tab_ma3:
                                display_mach_table(mach_shift_a_df[mach_shift_a_df['Type'] == 'SETUP'], "SETUP")
                            with sub_tab_ma4:
                                display_mach_table(mach_shift_a_df[mach_shift_a_df['Type'] == 'REWORK'], "REWORK")

                        with st.expander("Click to view information about Shift C machinery."):
                            mach_shift_c_df = individual_mach_df[individual_mach_df['Shift_Group'] == 'Shift C']
                            sub_tab_mc1, sub_tab_mc2, sub_tab_mc3, sub_tab_mc4 = st.tabs([":blue[BACKFLSH]", ":red[DOWNTIME]", ":orange[SETUP]", ":violet[REWORK]"])
                            with sub_tab_mc1:
                                display_mach_table(mach_shift_c_df[mach_shift_c_df['Type'] == 'BACKFLSH'], "BACKFLSH")
                            with sub_tab_mc2:
                                display_mach_table(mach_shift_c_df[mach_shift_c_df['Type'] == 'DOWNTIME'], "DOWNTIME")
                            with sub_tab_mc3:
                                display_mach_table(mach_shift_c_df[mach_shift_c_df['Type'] == 'SETUP'], "SETUP")
                            with sub_tab_mc4:
                                display_mach_table(mach_shift_c_df[mach_shift_c_df['Type'] == 'REWORK'], "REWORK")
                else:
                    st.error("System Error: The uploaded schema does not contain an identifiable 'Machine' system field.")

            # Tab 5: รายงาน Loss Time
            with tab5:
                st.subheader("Loss Time & Overtime Report")
                st.markdown("รายงาน Loss Time, Overtime และจำนวนวันทำงานแยกตาม Shift")

                # ─── เลือก dataset ผ่าน multiselect ───────────────────────────────
                _RPT_ALL_OPTIONS = [
                    "Emp Daily — Shift A",
                    "Emp Daily — Shift C",
                    "Emp Sum — Shift A",
                    "Emp Sum — Shift C",
                    "M/C Daily — Shift A",
                    "M/C Daily — Shift C",
                    "M/C Sum — Shift A",
                    "M/C Sum — Shift C",
                ]
                _rpt_selected = st.multiselect(
                    "เลือกข้อมูลที่ต้องการโหลด",
                    options=_RPT_ALL_OPTIONS,
                    default=_RPT_ALL_OPTIONS,
                    key="rpt_dataset_multiselect",
                )
                _sel_ea  = "Emp Daily — Shift A"   in _rpt_selected
                _sel_ec  = "Emp Daily — Shift C"   in _rpt_selected
                _sel_esa = "Emp Sum — Shift A" in _rpt_selected
                _sel_esc = "Emp Sum — Shift C" in _rpt_selected
                _sel_ma  = "M/C Daily — Shift A"    in _rpt_selected
                _sel_mc  = "M/C Daily — Shift C"    in _rpt_selected
                _sel_msa = "M/C Sum — Shift A"  in _rpt_selected
                _sel_msc = "M/C Sum — Shift C"  in _rpt_selected

                _need_emp  = any([_sel_ea, _sel_ec, _sel_esa, _sel_esc])
                _need_mach = any([_sel_ma, _sel_mc, _sel_msa, _sel_msc])

                st.write("---")

                # ─── helper: ทำ loss/overtime รายวันแยกตาม entity ────────────────────
                def _build_loss_report(df_src, entity_col, by_mode_str):
                    records = []
                    for entity_id in sorted(df_src[entity_col].dropna().unique()):
                        sub = df_src[df_src[entity_col] == entity_id]
                        daily = data_processing.aggregate_by_shift_daily(
                            sub, custom_hours_dict=custom_hours_dict, by_mode=by_mode_str
                        )
                        if daily.empty:
                            continue
                        # ใช้ x + 0.0 (ไม่ใช่ max(x,0)) ให้เหมือน tab อื่น ๆ
                        # เมื่อก่อนใช้ max(x, 0.0) มันไปหนีบค่าลบให้เป็น 0 หมด
                        # ผลคือ abs(Actual Down Time) - abs(Disaster) ไม่มีทางติดลบ
                        # เลยทำให้ branch ของ Overtime (-x > 0.02) ไม่มีวันเข้าเงื่อนไข — บั๊กนี้แก้แล้ว
                        daily['Actual Down Time'] = (daily['NOT'] - daily['NAT']).apply(lambda x: x + 0.0)
                        daily['Disaster Downtime'] = -daily['Unplanned']
                        # เงื่อนไข (เฉพาะพนักงาน): NOT = 0 และ Unplanned = 0 → ตั้ง NAT = 0
                        if entity_col == 'Employee':
                            _t5_mask = (
                                (daily['NOT'].abs() <= 0.001) &
                                (daily['Unplanned'].abs() <= 0.001) &
                                (daily['Planned_DT'].abs() <= 0.001)
                            )
                            daily.loc[_t5_mask, 'NAT'] = 0.0
                        # เงื่อนไข (เฉพาะเครื่องจักร): ตัดออกเมื่อครบทั้ง 4 เงื่อนไข AND
                        # NOT=0 AND IOT=0 AND Disaster/Unplanned=0 AND Planned DT (DOWNTIME_PLAN_CODES)=0
                        elif entity_col == 'Machine':
                            if 'Is_Zero_Runtime' in daily.columns:
                                daily = daily[~daily['Is_Zero_Runtime']].copy()
                            else:
                                _t5_mach_mask = (
                                    (daily['NOT'].abs() <= 0.001) &
                                    (daily['IOT'].abs() <= 0.001) &
                                    (daily['Unplanned'].abs() <= 0.001) &
                                    (daily['Planned_DT'].abs() <= 0.001)
                                )
                                daily = daily[~_t5_mach_mask].copy()
                            if daily.empty:
                                continue
                        diff = daily['Actual Down Time'] - daily['Disaster Downtime']
                        daily['Loss_Time'] = diff.apply(lambda x: x  if  x > 0.02 else 0.0)
                        daily['Overtime']  = diff.apply(lambda x: -x if -x > 0.02 else 0.0)
                        daily[entity_col]  = entity_id
                        records.append(daily)
                    if not records:
                        return pd.DataFrame()
                    return pd.concat(records, ignore_index=True)

                # ─── คำนวณแค่ dataset ที่เลือกไว้ ─────────────────────
                _has_emp  = 'Employee' in employee_filtered_df.columns
                _has_mach = 'Machine' in filtered_df.columns

                df_e_rpt = _build_loss_report(employee_filtered_df, 'Employee', 'employee') if (_has_emp  and _need_emp)  else pd.DataFrame()
                df_m_rpt = _build_loss_report(filtered_df,          'Machine',  'machine')  if (_has_mach and _need_mach) else pd.DataFrame()

                # ─── ทำตาราง output จากผลที่คำนวณได้ ─────────────────────────────────────────
                def _daily_table(df_rpt, entity_col, shift):
                    if df_rpt.empty:
                        return pd.DataFrame()
                    sub = df_rpt[df_rpt['Shift_Group'] == shift].copy()
                    sub['Date'] = sub['Date'].dt.strftime('%d-%m-%Y')
                    if entity_col == 'Employee':
                        # Employee Daily: ต้องมี NAT, Runtime (NOT), Unplanned DT ด้วย
                        avail = [c for c in [entity_col, 'Date', 'NAT', 'NOT', 'Unplanned', 'Loss_Time', 'Overtime'] if c in sub.columns]
                        base = sub[avail].rename(columns={
                            'NOT':       'Runtime (Hrs.)',
                            'Unplanned': 'Unplanned DT (Hrs.)',
                            'Loss_Time': 'Loss Time (Hrs.)',
                            'Overtime':  'Overtime (Hrs.)',
                        }).reset_index(drop=True)
                    else:
                        base = sub[[entity_col, 'Date', 'Loss_Time', 'Overtime']].rename(columns={
                            'Loss_Time': 'Loss Time (Hrs.)',
                            'Overtime':  'Overtime (Hrs.)',
                        }).reset_index(drop=True)
                        # เฉพาะ Machine: เพิ่มคอลัมน์ Status เอามาจาก NOT
                        if 'NOT' in sub.columns:
                            base.insert(2, 'Status', sub['NOT'].apply(
                                lambda v: 'On' if float(v) > 0.0 else 'Off'
                            ).reset_index(drop=True))
                    return base.sort_values([entity_col, 'Date']).reset_index(drop=True)

                def _summary_table(df_rpt, entity_col, shift):
                    if df_rpt.empty:
                        return pd.DataFrame()
                    sub = df_rpt[df_rpt['Shift_Group'] == shift]
                    if sub.empty:
                        return pd.DataFrame()
                    days_w   = sub.groupby(entity_col)['Date'].nunique().reset_index(name='Days Worked')
                    summary  = sub.groupby(entity_col).agg(
                        Loss_Time=('Loss_Time', 'sum'),
                        Overtime=('Overtime', 'sum')
                    ).reset_index().merge(days_w, on=entity_col, how='left')
                    return summary.rename(columns={
                        'Loss_Time': 'Total Loss Time (Hrs.)',
                        'Overtime':  'Total Overtime (Hrs.)',
                    }).sort_values(entity_col).reset_index(drop=True)

                # ตาราง Employee — สร้างแค่ตอนที่เลือกไว้
                t_ea  = _daily_table(df_e_rpt,   'Employee', 'Shift A') if _sel_ea  else pd.DataFrame()
                t_ec  = _daily_table(df_e_rpt,   'Employee', 'Shift C') if _sel_ec  else pd.DataFrame()
                t_esa = _summary_table(df_e_rpt, 'Employee', 'Shift A') if _sel_esa else pd.DataFrame()
                t_esc = _summary_table(df_e_rpt, 'Employee', 'Shift C') if _sel_esc else pd.DataFrame()
                # ตาราง Machine — สร้างแค่ตอนที่เลือกไว้
                t_ma  = _daily_table(df_m_rpt,   'Machine',  'Shift A') if _sel_ma  else pd.DataFrame()
                t_mc  = _daily_table(df_m_rpt,   'Machine',  'Shift C') if _sel_mc  else pd.DataFrame()
                t_msa = _summary_table(df_m_rpt, 'Machine',  'Shift A') if _sel_msa else pd.DataFrame()
                t_msc = _summary_table(df_m_rpt, 'Machine',  'Shift C') if _sel_msc else pd.DataFrame()

                # ─── ฟังก์ชันจัดรูปแบบเลข: 0 -> "0", ไม่ใช่ 0 -> "0.00" ────────────────────
                def _fmt_num(v):
                    try:
                        f = float(v)
                    except (TypeError, ValueError):
                        return str(v)
                    return "0" if f == 0.0 else f"{f:.2f}"

                def _fmt_int(v):
                    try:
                        return str(int(round(float(v))))
                    except (TypeError, ValueError):
                        return str(v)

                def _apply_num_fmt(df_tbl):
                    """แปลงคอลัมน์ตัวเลขทุกคอลัมน์ใน table ให้แสดงทศนิยม 2 ตำแหน่ง หรือ 0 (ไม่มีทศนิยม) ถ้าค่าเป็น 0
                    ยกเว้นคอลัมน์ 'Days Worked' ซึ่งแสดงเป็นเลขจำนวนเต็ม (ไม่มีทศนิยม)"""
                    df_out = df_tbl.copy()
                    if 'Days Worked' in df_out.columns:
                        df_out['Days Worked'] = df_out['Days Worked'].apply(_fmt_int)
                    num_cols = [c for c in df_out.columns if c not in ('Employee', 'Machine', 'Date', 'Days Worked')]
                    for col in num_cols:
                        df_out[col] = df_out[col].apply(_fmt_num)
                    return df_out

                # ─── ฟังก์ชันช่วยจัดสไตล์ ──────────────────────────────────────────────────
                import re as _re_rpt
                _excl_mach_set = set(data_processing.EXCLUDE_MACHINES)
                _sup_code_set  = set(data_processing.SUPERVISOR_CODES)
                _tech_code_set = set(technician_codes_selected)

                def _style_machine_table(df_tbl):
                    """แถวที่ Machine อยู่ใน EXCLUDE_MACHINES → ไฮไลต์พื้นหลังสีแดงอ่อน
                    (ไม่แสดงใน export เพราะ export ใช้ raw DataFrame ที่ไม่ผ่าน styling)
                    คอลัมน์ Status: 'On' = ตัวอักษรสีเขียว, 'Off' = ตัวอักษรสีแดง"""
                    def _row_style(row):
                        is_excluded = str(row.get('Machine', '')).strip() in _excl_mach_set
                        row_base = 'background-color: #FAD7A0; color: #922B21; font-weight: bold' if is_excluded else ''
                        styles = []
                        for col_name, val in row.items():
                            if col_name == 'Status':
                                if val == 'On':
                                    status_txt = 'color: #1E8449; font-weight: bold'
                                elif val == 'Off':
                                    status_txt = 'color: #C0392B; font-weight: bold'
                                else:
                                    status_txt = ''
                                # แถวนี้ highlight อยู่แล้ว (EXCLUDE_MACHINES) ก็คง background เดิมไว้ เปลี่ยนแค่สีตัวอักษรตามสถานะ
                                if is_excluded:
                                    styles.append(f'background-color: #FAD7A0; font-weight: bold; {status_txt}')
                                else:
                                    styles.append(status_txt)
                            else:
                                styles.append(row_base)
                        return styles
                    return df_tbl.style.apply(_row_style, axis=1)

                def _style_emp_table(df_tbl):
                    """สีตามบทบาท: Forman = ฟ้า, Technician = เขียว, Operator = ม่วง"""
                    def _row_style(row):
                        _emp_code = str(row.get('Employee', '')).strip()
                        if _emp_code in _sup_code_set:
                            return ['background-color: #AED6F1; color: #1A5276; font-weight: bold'] * len(row)
                        if _emp_code in _tech_code_set:
                            return ['background-color: #A9DFBF; color: #196F3D; font-weight: bold'] * len(row)
                        if _is_operator(_emp_code):
                            return ['background-color: #D7BDE2; color: #6C3483; font-weight: bold'] * len(row)
                        return [''] * len(row)
                    return df_tbl.style.apply(_row_style, axis=1)

                # ─── export Excel (ครบ 8 sheet — สีไฮไลต์ให้ตรงกับที่โชว์บนหน้าเว็บ) ──
                def _to_excel_bytes():
                    import io
                    from openpyxl.styles import PatternFill, Font
                    buf = io.BytesIO()

                    # สีพวกนี้ใช้ openpyxl ต้องให้ตรงกับ _style_machine_table กับ _style_emp_table
                    _fill_mach = PatternFill(fill_type='solid', fgColor='FAD7A0')   # amber — EXCLUDE_MACHINES
                    _font_mach = Font(color='922B21', bold=True)
                    _fill_emp  = PatternFill(fill_type='solid', fgColor='AED6F1')   # light blue — SUPERVISOR_CODES
                    _font_emp  = Font(color='1A5276', bold=True)
                    _fill_tech = PatternFill(fill_type='solid', fgColor='A9DFBF')   # light green — Technician
                    _font_tech = Font(color='196F3D', bold=True)
                    _fill_op   = PatternFill(fill_type='solid', fgColor='D7BDE2')   # light purple — Operator
                    _font_op   = Font(color='6C3483', bold=True)

                    def _emp_colorizer(entity_val):
                        if entity_val in _sup_code_set:
                            return (_fill_emp, _font_emp)
                        if entity_val in _tech_code_set:
                            return (_fill_tech, _font_tech)
                        if _is_operator(entity_val):
                            return (_fill_op, _font_op)
                        return (None, None)

                    def _mach_colorizer(entity_val):
                        if entity_val in _excl_mach_set:
                            return (_fill_mach, _font_mach)
                        return (None, None)

                    # แต่ละ sheet เช็คคอลัมน์ไหน แล้วใช้ colorizer ตัวไหน
                    _sheet_cfg = {
                        'Emp Daily Shift A':    (t_ea,  'Employee', _emp_colorizer),
                        'Emp Daily Shift C':    (t_ec,  'Employee', _emp_colorizer),
                        'Emp Summary Shift A':  (t_esa, 'Employee', _emp_colorizer),
                        'Emp Summary Shift C':  (t_esc, 'Employee', _emp_colorizer),
                        'Mach Daily Shift A':   (t_ma,  'Machine',  _mach_colorizer),
                        'Mach Daily Shift C':   (t_mc,  'Machine',  _mach_colorizer),
                        'Mach Summary Shift A': (t_msa, 'Machine',  _mach_colorizer),
                        'Mach Summary Shift C': (t_msc, 'Machine',  _mach_colorizer),
                    }

                    _font_status_on  = Font(color='1E8449', bold=True)   # green — Status "On"
                    _font_status_off = Font(color='C0392B', bold=True)   # red — Status "Off"

                    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
                        for sheet_name, (df_sheet, ent_col, colorizer) in _sheet_cfg.items():
                            if df_sheet.empty:
                                pd.DataFrame(columns=['(No data)']).to_excel(writer, sheet_name=sheet_name, index=False)
                                continue
                            df_sheet.to_excel(writer, sheet_name=sheet_name, index=False)
                            ws = writer.sheets[sheet_name]
                            # หา index คอลัมน์ Excel ที่ตรงกับ ent_col (นับจาก 1, header อยู่แถวแรก)
                            col_idx = None
                            status_col_idx = None
                            for ci, cell in enumerate(ws[1], start=1):
                                if cell.value == ent_col:
                                    col_idx = ci
                                if cell.value == 'Status':
                                    status_col_idx = ci
                            if col_idx is None:
                                continue
                            # ใส่ fill + font ให้ทุกแถวตาม role/category ของมัน
                            for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
                                entity_val = str(row[col_idx - 1].value).strip()
                                fill, font = colorizer(entity_val)
                                if fill is not None:
                                    for cell in row:
                                        cell.fill = fill
                                        cell.font = font
                                # คอลัมน์ Status: เปลี่ยนสีตัวอักษรตามสถานะ (fill เดิมของแถวไม่แตะ)
                                if status_col_idx is not None:
                                    status_cell = row[status_col_idx - 1]
                                    if status_cell.value == 'On':
                                        status_cell.font = _font_status_on
                                    elif status_cell.value == 'Off':
                                        status_cell.font = _font_status_off
                    buf.seek(0)
                    return buf.read()

                _col_dl, _ = st.columns([1, 5])
                with _col_dl:
                    # ตั้งชื่อไฟล์ให้โชว์ช่วงวันที่ของข้อมูลที่กรองไว้
                    try:
                        _d0 = df_e_rpt['Date'].min() if not df_e_rpt.empty else (df_m_rpt['Date'].min() if not df_m_rpt.empty else None)
                        _d1 = df_e_rpt['Date'].max() if not df_e_rpt.empty else (df_m_rpt['Date'].max() if not df_m_rpt.empty else None)
                        if _d0 is None or pd.isnull(_d0):
                            _d0 = _d1 = None
                        if _d0 is not None:
                            import datetime as _dt_mod
                            _d0, _d1 = pd.Timestamp(_d0).date(), pd.Timestamp(_d1).date()
                            if _d0 == _d1:
                                # วันเดียว: "15 Jun 2025"
                                _fname = f"{_d0.day:02d} {_d0.strftime('%b %Y')}.xlsx"
                            elif _d0.year == _d1.year and _d0.month == _d1.month:
                                # เดือนเดียวกัน: "01-15 Jun 2025"
                                _fname = f"{_d0.day:02d}-{_d1.day:02d} {_d1.strftime('%b %Y')}.xlsx"
                            elif _d0.year == _d1.year:
                                # ปีเดียวกันคนละเดือน: "28 Jun - 05 Jul 2025"
                                _fname = f"{_d0.day:02d} {_d0.strftime('%b')} - {_d1.day:02d} {_d1.strftime('%b %Y')}.xlsx"
                            else:
                                # คนละปี: "28 Dec 2024 - 03 Jan 2025"
                                _fname = f"{_d0.day:02d} {_d0.strftime('%b %Y')} - {_d1.day:02d} {_d1.strftime('%b %Y')}.xlsx"
                        else:
                            _fname = "report.xlsx"
                    except Exception:
                        _fname = "report.xlsx"

                    st.download_button(
                        label="Export all to Excel",
                        data=_to_excel_bytes(),
                        file_name=_fname,
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="dl_report_xlsx"
                    )

                st.write("---")

                # ─── 4 sheet ย่อยด้านใน ───────────────────────────────────────────────────
                rpt_s1, rpt_s2, rpt_s3, rpt_s4 = st.tabs([
                    "Employee Daily",
                    "Employee Summary",
                    "Machine Daily",
                    "Machine Summary",
                ])

                with rpt_s1:
                    st.markdown("#### Daily — Employees")
                    st.caption("แถวสีน้ำเงิน = Forman | แถวสีเขียว = Technician | แถวสีม่วง = Operator")

                    # ตัวเลือกวันที่ — มีผลแค่ตารางนี้ ไม่กระทบ tab อื่นหรือตอน export
                    _emp_daily_all_dates = []
                    if not df_e_rpt.empty and 'Date' in df_e_rpt.columns:
                        _emp_daily_all_dates = sorted(pd.to_datetime(df_e_rpt['Date']).dt.strftime('%d-%m-%Y').unique())
                    if _emp_daily_all_dates:
                        _emp_daily_sel_dates = st.multiselect(
                            "เลือกวันที่ที่ต้องการแสดง:",
                            options=_emp_daily_all_dates,
                            default=_emp_daily_all_dates,
                            key="rpt_s1_date_filter"
                        )
                        _emp_daily_sel_set = set(_emp_daily_sel_dates)
                        def _filter_date(df_tbl):
                            if df_tbl.empty or 'Date' not in df_tbl.columns:
                                return df_tbl
                            return df_tbl[df_tbl['Date'].isin(_emp_daily_sel_set)].reset_index(drop=True)
                    else:
                        def _filter_date(df_tbl):
                            return df_tbl

                    t_ea_view = _filter_date(t_ea)
                    t_ec_view = _filter_date(t_ec)

                    with st.expander(f"Shift A  ({len(t_ea_view)} rows)", expanded=True):
                        if not t_ea_view.empty:
                            st.dataframe(_style_emp_table(_apply_num_fmt(t_ea_view)), use_container_width=True)
                        else:
                            st.info("No data." if _sel_ea else "Did not choose to download this data.")
                    with st.expander(f"Shift C  ({len(t_ec_view)} rows)", expanded=True):
                        if not t_ec_view.empty:
                            st.dataframe(_style_emp_table(_apply_num_fmt(t_ec_view)), use_container_width=True)
                        else:
                            st.info("No data." if _sel_ec else "Did not choose to download this data.")

                with rpt_s2:
                    st.markdown("#### Summary — Employees")
                    st.caption("แถวสีน้ำเงิน = Forman | แถวสีเขียว = Technician | แถวสีม่วง = Operator")
                    with st.expander(f"Shift A  ({len(t_esa)} employees)", expanded=True):
                        if not t_esa.empty:
                            st.dataframe(_style_emp_table(_apply_num_fmt(t_esa)), use_container_width=True)
                        else:
                            st.info("No data." if _sel_esa else "Did not choose to download this data.")
                    with st.expander(f"Shift C  ({len(t_esc)} employees)", expanded=True):
                        if not t_esc.empty:
                            st.dataframe(_style_emp_table(_apply_num_fmt(t_esc)), use_container_width=True)
                        else:
                            st.info("No data." if _sel_esc else "Did not choose to download this data.")

                with rpt_s3:
                    st.markdown("#### Daily — Machinery")
                    st.caption("แถวสีส้ม = เครื่องจักรที่คีย์ข้อมูลผิด")
                    with st.expander(f"Shift A  ({len(t_ma)} rows)", expanded=True):
                        if not t_ma.empty:
                            st.dataframe(_style_machine_table(_apply_num_fmt(t_ma)), use_container_width=True)
                        else:
                            st.info("No data." if _sel_ma else "Did not choose to download this data.")
                    with st.expander(f"Shift C  ({len(t_mc)} rows)", expanded=True):
                        if not t_mc.empty:
                            st.dataframe(_style_machine_table(_apply_num_fmt(t_mc)), use_container_width=True)
                        else:
                            st.info("No data." if _sel_mc else "Did not choose to download this data.")

                with rpt_s4:
                    st.markdown("#### Summary — Machinery")
                    st.caption("แถวสีส้ม = เครื่องจักรที่คีย์ข้อมูลผิด")
                    with st.expander(f"Shift A  ({len(t_msa)} machines)", expanded=True):
                        if not t_msa.empty:
                            st.dataframe(_style_machine_table(_apply_num_fmt(t_msa)), use_container_width=True)
                        else:
                            st.info("No data." if _sel_msa else "Did not choose to download this data.")
                    with st.expander(f"Shift C  ({len(t_msc)} machines)", expanded=True):
                        if not t_msc.empty:
                            st.dataframe(_style_machine_table(_apply_num_fmt(t_msc)), use_container_width=True)
                        else:
                            st.info("No data." if _sel_msc else "Did not choose to download this data.")

            # Tab 6: หน้าตั้งค่าแผนกต่าง ๆ
            with tab6:
                st.subheader(" Department & Employee Configuration")
                st.markdown("ตั้งค่าการจัดกลุ่มพนักงานแต่ละฝ่าย")

                import re as _re_cfg

                # เอารหัสพนักงานทั้งหมดในไฟล์มารวมกัน
                all_emp_in_file = sorted(df['Employee'].dropna().unique()) if 'Employee' in df.columns else []

                # ฟังก์ชันจัดกลุ่มรหัสพนักงานตาม logic ที่ใช้อยู่ตอนนี้
                def classify_all_employees(all_codes):
                    groups = {
                        'Forman': [],
                        'Technician (Both Shifts)': [],
                        'Technician (Shift A)': [],
                        'Technician (Shift C)': [],
                        'Operator (Both Shifts)': [],
                        'Operator (Shift A)': [],
                        'Operator (Shift C)': [],
                        'SUB': [],
                        'MJT': [],
                        'Excluded': [],
                        'Unknown': [],
                    }
                    warnings_list = []
                    sup  = set(st.session_state['dept_supervisor_codes'])
                    excl = set(st.session_state['dept_excluded_codes'])
                    ta   = set(st.session_state['dept_tech_shift_a'])
                    tc   = set(st.session_state['dept_tech_shift_c'])
                    oa   = set(st.session_state['dept_operator_shift_a'])
                    oc   = set(st.session_state['dept_operator_shift_c'])
                    sub_manual = set(st.session_state.get('dept_sub_codes', []))
                    mjt_manual = set(st.session_state.get('dept_mjt_codes', []))

                    for code in all_codes:
                        c = str(code).strip()
                        if c in excl:
                            groups['Excluded'].append(c); continue
                        if c in sup:
                            groups['Forman'].append(c); continue
                        suffix4 = c[-4:] if len(c) >= 4 else c
                        # Technician — เช็ค Both Shifts ก่อนเลย
                        if suffix4 in ta and suffix4 in tc:
                            groups['Technician (Both Shifts)'].append(c); continue
                        if suffix4 in ta:
                            groups['Technician (Shift A)'].append(c); continue
                        if suffix4 in tc:
                            groups['Technician (Shift C)'].append(c); continue
                        # Operator — เช็ค Both Shifts ก่อนเลย
                        if suffix4 in oa and suffix4 in oc:
                            groups['Operator (Both Shifts)'].append(c); continue
                        if suffix4 in oa:
                            groups['Operator (Shift A)'].append(c); continue
                        if suffix4 in oc:
                            groups['Operator (Shift C)'].append(c); continue
                        if c in sub_manual:
                            groups['SUB'].append(c); continue
                        if c in mjt_manual:
                            groups['MJT'].append(c); continue
                        digits_only = _re_cfg.sub(r'\D', '', c)
                        if _re_cfg.match(r'^\d', c):
                            groups['SUB'].append(c)
                            if len(digits_only) < 5:
                                warnings_list.append(f" **SUB** — รหัส {c} ({len(digits_only)} หลัก) กรุณาตรวจสอบ")
                            continue
                        if _re_cfg.match(r'^[A-Za-z]{2}', c):
                            groups['MJT'].append(c); continue
                        if len(digits_only) == 4:
                            groups['MJT'].append(c)
                            warnings_list.append(f" **MJT** — รหัส {c} กรุณาตรวจสอบ")
                            continue
                        groups['Unknown'].append(c)
                        warnings_list.append(f" รหัส {c} ไม่สามารถจัดหมวดหมู่ได้ กรุณาตรวจสอบ")

                    return groups, warnings_list

                classified, dept_warnings = classify_all_employees(all_emp_in_file)

                # --- โชว์คำเตือน ---
                if dept_warnings:
                    with st.expander(f" พบข้อสังเกต {len(dept_warnings)} รายการ — คลิกเพื่อดูรายละเอียด", expanded=False):
                        for w in dept_warnings:
                            st.markdown(w)

                # --- ตาราง overview รหัสพนักงานทั้งหมด (default ปิดไว้ก่อน ไม่ให้รก) ---
                with st.expander(f"สรุปรหัสพนักงานทั้งหมดในไฟล์ ({len(all_emp_in_file)} รายการ)", expanded=False):
                    overview_rows = []
                    dept_color_map = {
                        'Forman': '', 'Technician (Shift A)': '', 'Technician (Shift C)': '',
                        'Operator (Shift A)': '', 'Operator (Shift C)': '', 'SUB': '', 'MJT': '',
                        'Excluded': '', 'Unknown': '',
                    }
                    for dept_name, codes in classified.items():
                        for c in codes:
                            overview_rows.append({'Employee Code': c, 'Department': dept_name, 'Icon': dept_color_map.get(dept_name, '')})
                    if overview_rows:
                        df_overview = pd.DataFrame(overview_rows)
                        st.dataframe(df_overview[['Employee Code', 'Department']].assign(
                            **{'Department': df_overview['Icon'] + ' ' + df_overview['Department']}
                        ), use_container_width=True)

                st.write("---")

                _move_msg = st.session_state.pop('_dept_move_done', None)
                if _move_msg:
                    st.success(_move_msg)
                if st.session_state.pop('_dept_reset_done', False):
                    st.success("รีเซ็ตค่าทั้งหมดเรียบร้อยแล้ว")

                # ตัวเลือกของ multiselect แต่ละ section ด้านล่าง
                _all_fullcode_options = sorted(set(all_emp_in_file)
                    | set(st.session_state['dept_supervisor_codes'])
                    | set(st.session_state.get('dept_sub_codes', []))
                    | set(st.session_state.get('dept_mjt_codes', []))
                    | set(st.session_state['dept_excluded_codes']))

                _all_suffix_in_file = sorted(set(
                    c[-4:] if len(c) >= 4 else c for c in all_emp_in_file
                ))
                _all_suffix_options = sorted(set(_all_suffix_in_file)
                    | set(st.session_state['dept_tech_shift_a'])
                    | set(st.session_state['dept_tech_shift_c'])
                    | set(st.session_state['dept_operator_shift_a'])
                    | set(st.session_state['dept_operator_shift_c']))

                # ============================================================
                st.markdown("#### ฝ่าย Forman")

                sup_selected = st.multiselect(
                    "เลือกรหัสพนักงาน Forman:",
                    options=_all_fullcode_options,
                    default=[c for c in st.session_state['dept_supervisor_codes'] if c in _all_fullcode_options],
                    key=f"sup_multiselect_v{st.session_state['_dept_widget_version']}"
                )
                if set(sup_selected) != set(st.session_state['dept_supervisor_codes']):
                    st.session_state['_pending_party_move'] = ('dept_supervisor_codes', sup_selected, 'Supervisor')
                    st.rerun()
                st.caption(f"ปัจจุบัน: {', '.join(st.session_state['dept_supervisor_codes']) or '(ว่าง)'}")

                st.write("---")

                # ============================================================
                # Section 2: Technician — ตารางชื่อ + เพิ่ม + ลบ
                # ============================================================
                st.markdown("#### Technician Department Settings")
                st.caption("รายชื่อช่างเทคนิคแยกตามกะ — เพิ่มหรือลบรายชื่อได้ด้านล่าง Sidebar จะอัปเดตโดยอัตโนมัติ")

                _t6_blank_names = [s for s, n in st.session_state.get('_tech_name_additions', {}).items() if not n.strip()]

                _tech_in_file_a    = classified.get('Technician (Shift A)', [])
                _tech_in_file_c    = classified.get('Technician (Shift C)', [])
                _tech_in_file_both = classified.get('Technician (Both Shifts)', [])

                # เอา TECHNICIAN_NAME_MAP มารวมกับที่เพิ่มเองใน session
                _tech_name_map_live = dict(TECHNICIAN_NAME_MAP)
                _tech_name_map_live.update(st.session_state.get('_tech_name_additions', {}))
                _tech_additions_set = set(st.session_state.get('_tech_name_additions', {}).keys())

                # ตารางรายชื่อแยกตามกะ (ปิดไว้ก่อน)
                # กะ "Both Shifts" เอา suffix จาก intersection ของสองรายการ
                _both_sfx_set = set(st.session_state.get('dept_tech_shift_a', [])) & \
                                set(st.session_state.get('dept_tech_shift_c', []))
                for _t6_shift, _t6_key, _t6_in_file, _t6_sfx_override in [
                    ("Shift A",          "dept_tech_shift_a", _tech_in_file_a,    None),
                    ("Shift C",          "dept_tech_shift_c", _tech_in_file_c,    None),
                    ("Both Shifts (A&C)", None,               _tech_in_file_both, _both_sfx_set),
                ]:
                    _t6_sfx_set = _t6_sfx_override if _t6_sfx_override is not None else set(st.session_state.get(_t6_key, []))
                    _t6_rows = []
                    for _sfx, _nm in _tech_name_map_live.items():
                        if _sfx in _t6_sfx_set:
                            _full_c = [c for c in all_emp_in_file if str(c).strip().endswith(_sfx)]
                            _t6_rows.append({
                                'suffix': _sfx,
                                'รหัสในไฟล์': ', '.join(_full_c) if _full_c else '(ไม่พบ)',
                                'ชื่อ': _nm,
                                '_added': _sfx in _tech_additions_set,
                            })
                    _t6_has_blank = any(_r['suffix'] in _t6_blank_names for _r in _t6_rows)
                    with st.expander(f"{_t6_shift} — {len(_t6_rows)} คน", expanded=_t6_has_blank):
                        if _t6_rows:
                            for _row in _t6_rows:
                                _rc1, _rc2, _rc3 = st.columns([3, 3, 1])
                                with _rc1:
                                    st.write(f"**{_row['รหัสในไฟล์']}**")
                                with _rc2:
                                    if _row['_added']:
                                        _edited_name = st.text_input(
                                            "ชื่อ", value=_row['ชื่อ'],
                                            key=f"tech_name_edit_{_row['suffix']}",
                                            label_visibility="collapsed",
                                        )
                                        if _edited_name != _row['ชื่อ']:
                                            _adds = dict(st.session_state.get('_tech_name_additions', {}))
                                            _adds[_row['suffix']] = _edited_name
                                            st.session_state['_tech_name_additions'] = _adds
                                            # อัปเดตชื่อในไฟล์ที่เซฟไว้ด้วย
                                            _persisted = _load_tech_name_additions()
                                            _persisted[_row['suffix']] = {'name': _edited_name, 'shift': _t6_shift}
                                            _save_tech_name_additions(_persisted)
                                            st.session_state['_dept_widget_version'] += 1
                                            st.rerun()
                                    else:
                                        st.write(_row['ชื่อ'])
                                with _rc3:
                                    # ลบได้แค่รายชื่อที่เพิ่มเองใน session เท่านั้น
                                    if _row['_added']:
                                        if st.button("ลบ", key=f"del_tech_{_row['suffix']}"):
                                            _adds = dict(st.session_state.get('_tech_name_additions', {}))
                                            _adds.pop(_row['suffix'], None)
                                            st.session_state['_tech_name_additions'] = _adds
                                            st.session_state[_t6_key] = [
                                                s for s in st.session_state[_t6_key] if s != _row['suffix']
                                            ]
                                            # ลบชื่อนี้ออกจากไฟล์ที่เซฟไว้ด้วย
                                            _persisted = _load_tech_name_additions()
                                            _persisted.pop(_row['suffix'], None)
                                            _save_tech_name_additions(_persisted)
                                            st.session_state['_dept_widget_version'] += 1
                                            st.rerun()
                        else:
                            st.caption("(ไม่มีรายชื่อ)")

                # ── เพิ่มช่างใหม่ (เลือกทีละหลายคนด้วยรหัสพนักงานได้) ──────────────
                st.markdown("**เพิ่มช่างเทคนิคใหม่**")
                st.caption("เลือกรหัสพนักงานจากไฟล์ — เมื่อกด 'เพิ่ม' รายชื่อจะถูกเพิ่มเข้าไปในตาราง แล้วสามารถพิมพ์ชื่อได้โดยตรงในตาราง")

                _tech_existing_suffixes = set(st.session_state['dept_tech_shift_a']) | set(st.session_state['dept_tech_shift_c'])
                _add_multi_opts = [c for c in all_emp_in_file if _suffix4(c) not in _tech_existing_suffixes]

                _mc1, _mc2, _mc3 = st.columns([4, 2, 1])
                with _mc1:
                    _new_codes_selected = st.multiselect(
                        "เลือกรหัสพนักงานที่ต้องการเพิ่มเป็นช่างเทคนิค",
                        options=_add_multi_opts,
                        key=f"add_tech_multiselect_v{st.session_state['_dept_widget_version']}",
                        label_visibility="collapsed",
                    )
                with _mc2:
                    _new_sh_multi = st.selectbox(
                        "กะ (Shift)", options=["Shift A", "Shift C"],
                        key="add_tech_multiselect_shift", label_visibility="collapsed",
                    )
                with _mc3:
                    _do_add_multi = st.button("เพิ่ม", key="add_tech_multiselect_btn")

                if _do_add_multi:
                    if not _new_codes_selected:
                        st.warning("กรุณาเลือกรหัสพนักงานอย่างน้อย 1 คน")
                    else:
                        _additions = dict(st.session_state.get('_tech_name_additions', {}))
                        _persisted = _load_tech_name_additions()
                        _key_a, _key_c = 'dept_tech_shift_a', 'dept_tech_shift_c'
                        _key_target = _key_a if _new_sh_multi == 'Shift A' else _key_c
                        _key_other  = _key_c if _new_sh_multi == 'Shift A' else _key_a
                        _added_count = 0
                        for _c in _new_codes_selected:
                            _sfx = _suffix4(_c)
                            if _sfx not in _additions and _sfx not in TECHNICIAN_NAME_MAP:
                                _additions[_sfx] = ''  # เว้นชื่อว่างไว้ก่อน ไปกรอกทีหลังในตารางด้านบนได้
                            if _sfx not in st.session_state[_key_target]:
                                st.session_state[_key_target] = st.session_state[_key_target] + [_sfx]
                                _added_count += 1
                            st.session_state[_key_other] = [s for s in st.session_state[_key_other] if s != _sfx]
                            # เซฟลงไฟล์แค่รายชื่อที่เพิ่มเองเท่านั้น อย่าไปทับชื่อ default เดิม
                            if _sfx in _additions:
                                _persisted[_sfx] = {'name': _additions.get(_sfx, ''), 'shift': _new_sh_multi}
                        st.session_state['_tech_name_additions'] = _additions
                        _save_tech_name_additions(_persisted)
                        st.session_state['_dept_widget_version'] += 1
                        st.success(f"เพิ่ม {_added_count} รายการ ({_new_sh_multi}) เรียบร้อยแล้ว — ไปกรอกชื่อในตารางด้านบนได้เลย")
                        st.rerun()

                st.write("---")

                # Section 3: ฝ่าย Operator
                st.markdown("#### ฝ่าย Operator")

                op_col1, op_col2 = st.columns(2)
                with op_col1:
                    st.markdown("**Shift A**")
                    op_a_selected = st.multiselect(
                        "Operator Shift A",
                        options=_all_suffix_options,
                        default=[c for c in st.session_state['dept_operator_shift_a'] if c in _all_suffix_options],
                        key=f"op_a_multiselect_v{st.session_state['_dept_widget_version']}", label_visibility="collapsed"
                    )
                    st.caption(f"ปัจจุบัน {len(st.session_state['dept_operator_shift_a'])} รายการ — ในไฟล์: {', '.join(classified.get('Operator (Shift A)', []) + classified.get('Operator (Both Shifts)', [])) or '(ไม่พบ)'}")

                with op_col2:
                    st.markdown("**Shift C**")
                    op_c_selected = st.multiselect(
                        "Operator Shift C",
                        options=_all_suffix_options,
                        default=[c for c in st.session_state['dept_operator_shift_c'] if c in _all_suffix_options],
                        key=f"op_c_multiselect_v{st.session_state['_dept_widget_version']}", label_visibility="collapsed"
                    )
                    st.caption(f"ปัจจุบัน {len(st.session_state['dept_operator_shift_c'])} รายการ — ในไฟล์: {', '.join(classified.get('Operator (Shift C)', []) + classified.get('Operator (Both Shifts)', [])) or '(ไม่พบ)'}")

                if set(op_a_selected) != set(st.session_state['dept_operator_shift_a']):
                    st.session_state['_pending_party_move'] = ('dept_operator_shift_a', op_a_selected, 'Operator Shift A')
                    st.rerun()
                if set(op_c_selected) != set(st.session_state['dept_operator_shift_c']):
                    st.session_state['_pending_party_move'] = ('dept_operator_shift_c', op_c_selected, 'Operator Shift C')
                    st.rerun()

                st.write("---")

                # Section 4: SUB / MJT — เดาอัตโนมัติอย่างเดียว โชว์ให้ดูเฉย ๆ แก้ไม่ได้
                _sub_codes_detected = classified.get('SUB', [])
                _mjt_codes_detected = classified.get('MJT', [])
                sub_warn = [w for w in dept_warnings if 'SUB' in w]
                mjt_warn = [w for w in dept_warnings if 'MJT' in w]

                s4_col1, s4_col2 = st.columns(2)
                with s4_col1:
                    with st.expander(f"ฝ่าย SUB — {len(_sub_codes_detected)} รายการ", expanded=False):
                        if _sub_codes_detected:
                            st.dataframe(pd.DataFrame({'Employee Code': _sub_codes_detected}), use_container_width=True, hide_index=True)
                        else:
                            st.info("ไม่พบพนักงานฝ่าย SUB ในไฟล์นี้")
                        for w in sub_warn:
                            st.warning(w)
                with s4_col2:
                    with st.expander(f"ฝ่าย MJT — {len(_mjt_codes_detected)} รายการ", expanded=False):
                        if _mjt_codes_detected:
                            st.dataframe(pd.DataFrame({'Employee Code': _mjt_codes_detected}), use_container_width=True, hide_index=True)
                        else:
                            st.info("ไม่พบพนักงานฝ่าย MJT ในไฟล์นี้")
                        for w in mjt_warn:
                            st.warning(w)

                st.write("---")

                # Section 5: รายชื่อที่ตัดออก
                st.markdown("#### รายชื่อที่ตัดออกจากการคำนวณทั้งหมด")
                st.caption("รหัสพนักงานในรายการนี้จะถูกกรองออกจากทุก Tab และทุกการคำนวณ — เลือกรหัสจากรายการ หรือคลิก × เพื่อนำออก")

                excl_selected = st.multiselect(
                    "เลือกรหัสพนักงานที่ต้องการตัดออก:",
                    options=_all_fullcode_options,
                    default=[c for c in st.session_state['dept_excluded_codes'] if c in _all_fullcode_options],
                    key=f"excl_multiselect_v{st.session_state['_dept_widget_version']}"
                )
                if set(excl_selected) != set(st.session_state['dept_excluded_codes']):
                    st.session_state['_pending_party_move'] = ('dept_excluded_codes', excl_selected, 'Excluded')
                    st.rerun()
                st.caption(f"ปัจจุบัน: {', '.join(st.session_state['dept_excluded_codes']) or '(ว่าง — ไม่มีรหัสที่ถูกตัดออก)'}")

                st.write("---")

                # Section 6: รีเซ็ตกลับค่า default
                st.markdown("#### รีเซ็ตค่าทั้งหมดกลับเป็นค่าเริ่มต้น")
                if st.button("Reset to Default Settings", key="reset_dept_cfg"):
                    st.session_state['_pending_dept_reset'] = True
                    st.rerun()


            st.write("---")
            st.subheader("Time Ledger Consolidated Fiscal Statement and Analytical Data Table")

            ledger_mode = st.radio("Select Statement Dimension View:", ["View by Employee NAT Base", "View by Machine NAT Base"], horizontal=True)
            target_grouped = df_grouped_emp if ledger_mode == "View by Employee NAT Base" else df_grouped_mach

            if not target_grouped.empty:
                df_table_show = pd.DataFrame()
                df_table_show['Analytical Period'] = target_grouped['Display_Date'].astype(str)
                df_table_show['Work Shift Group'] = target_grouped['Shift_Group']
                df_table_show['NAT'] = target_grouped['NAT']
                df_table_show['IOT (Plan Runtime)'] = target_grouped['IOT']
                df_table_show['NOT (Actual Run Time)'] = target_grouped['NOT']
                df_table_show['Actual Downtime (NAT - NOT)'] = target_grouped['Actual Down Time']
                df_table_show['Disaster Downtime (Unplanned Downtime + Setup + Rework)'] = target_grouped['Disaster Downtime']

                diff = target_grouped['Actual Down Time'] - target_grouped['Disaster Downtime']

                df_table_show['Loss Time (Hrs.)'] = diff.apply(lambda x: x if x > 0.02 else 0.0)
                df_table_show['Overtime (Hrs.)'] = diff.apply(lambda x: -x if -x > 0.02 else 0.0)

                df_table_show['Planned Downtime Allocation'] = target_grouped['Planned_DT']

                st.dataframe(df_table_show, use_container_width=True)
            else:
                st.info("No financial time ledger statement available for extraction during this timeline.")
    else:
        st.error("Data ingestion failed. The uploaded document contains inconsistent column layouts or contains null keys.")
else:
    st.info("Please upload a file.")
