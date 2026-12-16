# ============================================================================
# data_processing.py — ชั้นข้อมูล (Data Layer)
# ============================================================================
# ไฟล์นี้ไม่มีโค้ด UI เลย มีหน้าที่ 3 อย่างเท่านั้น:
#   1) โหลดไฟล์ดิบ (load_file) — รองรับ CSV/Excel และภาษาไทย
#   2) ทำความสะอาดข้อมูล (process_data) — เปลี่ยนชื่อคอลัมน์ให้เป็นมาตรฐาน, ตัดแถว/เครื่องจักร
#      ที่ไม่ต้องการออก, จัดกลุ่มกะ (Shift A / Shift C / Shift Other)
#   3) คำนวณตัวเลข NAT/IOT/NOT และตัวเลขอื่น ๆ (aggregate_by_shift_daily และเพื่อน ๆ)
# app.py เรียกใช้ฟังก์ชันในไฟล์นี้เป็น module ธรรมดา (import data_processing) เท่านั้น
# ============================================================================
# imports
import pandas as pd
import numpy as np
import re
import io

# constants

# รหัส downtime Unplanned
DOWNTIME_PLAN_CODES = [
    'MC-PAD-5', 'MC-PAD-9', 'OT-PAD-3', 'OT-PAD-4',
    'OT-PAD-5', 'OT-PAD13', 'OT-PAD17', 'OT-PAD18'
]

# Machin ที่เกิดกาคีย์ข้อมูลผิด (เครื่อง 001-100 ตัดทิ้ง)
EXCLUDE_MACHINES = [f"{i:03d}" for i in range(1, 101)]

# Type ที่มีการเอาออก
EXCLUDE_TYPES = {'MOVE', 'CLOSE', 'SCRAP-O'}

# รหัส Forman — ซ่อนออกจากตาราง Tab 1, Tab 2 แต่ยังโชว์ตามปกติใน Tab 3, Tab 4
SUPERVISOR_CODES = ['CM0374', 'BM0515']

# เลข 4 ตัวท้ายรหัสพนักงาน เพื่อเช็คว่าใครอยู่แผนก Technician หรือไม่
TECHNICIAN_ID_NUMBERS = [
    '0093', '1343', '1530', '2182', '2310', '2381', '2382', '2543', '2829',
    '0254', '1187', '1462', '2185', '2325', '2383', '2458', '2691', '2830'
]

# ฟังก์ชันค้นหาหรือเช็ครหัส

def get_employee_id_number(employee_code):
    """
    ดึงเลขประจำตัว 4 หลักสุดท้ายจากรหัสพนักงาน
    """
    s = str(employee_code).strip().upper()
    # ดึงเลข 4 ตัวสุดท้ายจากรหัส
    match = re.search(r'(\d{4})$', s)
    return match.group(1) if match else None


def is_technician_code(employee_code, technician_numbers=None):
    """
    ตรวจสอบว่ารหัสพนักงานที่ส่งเข้ามา จัดอยู่ในกลุ่มแผนก Technician หรือไม่
    โดยจะพิจารณาจากเลข 4 หลักท้ายว่าตรงกับรายการใน TECHNICIAN_ID_NUMBERS หรือไม่
    """
    # ถ้าไม่ส่ง list มาจะใช้ TECHNICIAN_ID_NUMBERS default
    numbers = set(technician_numbers) if technician_numbers is not None else set(TECHNICIAN_ID_NUMBERS)
    id_number = get_employee_id_number(employee_code)
    # True ถ้าเลข 4 ตัวท้ายอยู่ในกลุ่ม Technician
    return id_number is not None and id_number in numbers


def get_technician_codes_in_data(employee_series, technician_numbers=None):
    """
    กรองและดึงรายชื่อรหัสพนักงานทั้งหมดในชุดข้อมูล
    ที่มีคุณสมบัติเป็นพนักงานแผนก Technician โดยจะคืนค่าเป็น List ที่ไม่ซ้ำกันและเรียงลำดับ
    """
    if employee_series is None:
        return []
    numbers = set(technician_numbers) if technician_numbers is not None else set(TECHNICIAN_ID_NUMBERS)
    # unique -> ตัด NaN ออก -> เช็คทีละคนว่าเป็น tech มั้ย -> เก็บลง list
    codes = [c for c in employee_series.dropna().unique() if is_technician_code(c, numbers)]
    return sorted(codes)

# โหลดไฟล์ + parse วันที่

def load_file(uploaded_file):
    """
    รองรับการโหลดไฟล์ข้อมูลดิบ ทั้งรูปแบบ CSV และ Excel
    พร้อมทั้งมีระบบ Auto-detect Encoding สำหรับไฟล์ CSV เพื่อป้องกันปัญหาภาษาไทยเพี้ยน
    """
    filename = uploaded_file.name.lower()

    # ถ้าเป็น CSV
    if filename.endswith('.csv'):
        content = uploaded_file.read()
        # ไล่ลอง encoding ทีละตัว เผื่อไฟล์ภาษาไทยอ่านไม่ออก
        for encoding in ['utf-8', 'utf-8-sig', 'tis-620', 'cp874']:
            try:
                return pd.read_csv(io.BytesIO(content), encoding=encoding)
            except UnicodeDecodeError:
                continue # encoding ไม่ตรง ลองตัวต่อไป
        raise ValueError("ไม่สามารถอ่านไฟล์ CSV ได้ กรุณาตรวจสอบ")

    # ถ้าเป็น Excel
    elif filename.endswith(('.xlsx', '.xls')):
        return pd.read_excel(uploaded_file)

    return None

def parse_date(series):
    """
    แปลงวันที่ให้อยู่ในรูปแบบสากล (Datetime)
    รองรับทั้งวันที่แบบมาตรฐานสากล และวันที่รูปแบบภาษาไทย (เช่น 26-มิ.ย.-2026 หรือ 26-ม.ค.-26)
    """
    if isinstance(series, pd.DataFrame):
        series = series.iloc[:, 0]

    if series is None or not hasattr(series, 'apply'):
        return pd.Series(dtype='datetime64[ns]')

    # ชื่อเดือนย่อภาษาไทย -> เลขเดือน 2 หลัก
    thai_months = {
        'ม.ค.': '01', 'ก.พ.': '02', 'มี.ค.': '03', 'เม.ย.': '04',
        'พ.ค.': '05', 'มิ.ย.': '06', 'ก.ค.': '07', 'ส.ค.': '08',
        'ก.ย.': '09', 'ต.ค.': '10', 'พ.ย.': '11', 'ธ.ค.': '12'
    }

    def _convert(val):
        if pd.isna(val): return pd.NaT
        val_str = str(val).strip()

        # ลองให้ pandas แปลงตรง ๆ ก่อน เผื่อมันเป็นฟอร์แมตปกติอยู่แล้ว
        try:
            return pd.to_datetime(val_str, errors='raise')
        except:
            pass

        # แปลงตรง ๆ ไม่ผ่าน ลองเช็คแบบวันที่ไทยที่คั่นด้วย "-" เช่น "26-มิ.ย.-26"
        parts = val_str.split('-')
        if len(parts) == 3:
            day, month_thai, year = parts
            month_num = thai_months.get(month_thai.strip())
            if month_num:
                year_str = year.strip()
                # ปี 2 หลัก (เช่น 26) เติม 20 ข้างหน้าให้เป็น 2026
                if len(year_str) == 2: year_str = "20" + year_str
                # ต่อ string เป็น YYYY-MM-DD แล้วยัดเข้า pd.to_datetime
                return pd.to_datetime(f"{year_str}-{month_num}-{day.strip().zfill(2)}", errors='coerce')
        return pd.NaT

    return series.apply(_convert)

# ทำความสะอาดข้อมูลหลัก

def process_data(df):
    """
    ฟังก์ชันหลักในการเตรียมข้อมูล (Data Cleansing & Transformation)
    - ช่วยค้นหาคอลัมน์จากคำสำคัญ (Keyword) ลดความเสียหายหากชื่อคอลัมน์ในไฟล์ Excel เปลี่ยนไปเล็กน้อย
    - ล้างช่องว่าง (Trim space) และแปลงอักษรเป็นตัวพิมพ์ใหญ่ (Upper case)
    - กรองข้อมูลเครื่องจักรที่ไม่ต้องการ (EXCLUDE_MACHINES) ออกทันที
    - จัดกลุ่ม (Shift A / Shift C)
    """
    if df is None or df.empty: return pd.DataFrame()
    df = df.copy()

    # trim ชื่อคอลัมน์ทุกตัว กันเหนียวไม่ให้ bug จากช่องว่างหลุดมา
    df.columns = [str(c).strip() for c in df.columns]

    # helper หาคอลัมน์จาก keyword (เผื่อชื่อคอลัมน์ใน Excel เปลี่ยนนิดหน่อย)
    def find_col(keywords):
        for c in df.columns:
            if any(k.lower() in c.lower() for k in keywords):
                res = df[c]
                if isinstance(res, pd.DataFrame): # เจอคอลัมน์ชื่อซ้ำใน Excel เอาตัวแรกพอ
                    return res.iloc[:, 0]
                return res
        return None

    # map คอลัมน์จากไฟล์ดิบให้ตรงกับชื่อที่ระบบใช้
    date_s = find_col(['Effective Date'])
    shift_s = find_col(['Shift'])
    type_s = find_col(['Type'])
    emp_s = find_col(['Employee'])
    mach_s = find_col(['Machine'])
    plan_s = find_col(['Plan Runtime'])
    actual_s = find_col(['Actual Run Time'])
    actual_setup_s = find_col(['Actual Setup Time'])
    std_setup_s = find_col(['Std Setup Time'])
    reason_s = find_col(['Down Time Reason'])
    item_s = find_col(['Item Number'])
    operation_s = find_col(['Operation'])
    doc_id_s = find_col(['Document ID', 'Document No', 'Doc ID', 'DocumentID', 'Doc No'])

    # ไม่มี Date หรือ Shift มาด้วยก็ทำต่อไม่ได้ ต้อง return เปล่าไปเลย
    if date_s is None or shift_s is None:
        return pd.DataFrame()

    # ประกอบ DataFrame ใหม่ที่คลีนแล้ว
    clean_df = pd.DataFrame({
        'Date': parse_date(date_s),
        'RawShift': shift_s,
        'Type': type_s.astype(str).str.strip().str.upper() if type_s is not None else 'UNKNOWN',
        'Employee': emp_s.astype(str).str.strip().str.upper() if emp_s is not None else 'UNKNOWN',
        'Machine': mach_s.astype(str).str.strip().str.upper() if mach_s is not None else 'UNKNOWN',
        'Plan_Runtime': pd.to_numeric(plan_s, errors='coerce').fillna(0.0) if plan_s is not None else 0.0,
        'Actual_Runtime': pd.to_numeric(actual_s, errors='coerce').fillna(0.0) if actual_s is not None else 0.0,
        'Actual_Setup_Time': pd.to_numeric(actual_setup_s, errors='coerce').fillna(0.0) if actual_setup_s is not None else 0.0,
        'Std_Setup_Time': pd.to_numeric(std_setup_s, errors='coerce').fillna(0.0) if std_setup_s is not None else 0.0,
        'Reason': reason_s.astype(str).str.strip().str.upper() if reason_s is not None else '',
        'Item_Number': item_s.astype(str).str.strip().str.upper() if item_s is not None else '',
        'Operation': operation_s.astype(str).str.strip().str.upper() if operation_s is not None else '',
        'Document_ID': doc_id_s.astype(str).str.strip().str.upper() if doc_id_s is not None else ''
    })

    # วันที่แปลงไม่ผ่าน (NaT) ทิ้งไปเลย
    clean_df = clean_df.dropna(subset=['Date'])

    # Excel มันชอบอ่านเลขเป็น "105.0" ต้องตัด .0 ทิ้ง แล้ว pad ให้ครบ 3 หลัก (1 -> 001)
    def _normalise_machine(val):
        s = str(val).strip()
        if s.endswith('.0'):
            s = s[:-2]
        # เป็นเลขล้วนก็ pad 3 หลัก ไม่งั้นจะไม่ตรงกับ EXCLUDE_MACHINES
        if s.isdigit():
            s = s.zfill(3)
        return s
    clean_df['Machine'] = clean_df['Machine'].apply(_normalise_machine)

    # สำคัญ: ตัดเครื่องจักรที่ไม่เอาออกตรงนี้เลย — ผลคือพนักงานที่ใช้เครื่องพวกนี้หลุดไปด้วย
    clean_df = clean_df[~clean_df['Machine'].isin(EXCLUDE_MACHINES)]

    # ตัด MOVE, CLOSE, SCRAP-O ทิ้ง พวกนี้ทำให้รหัสพนักงานเพี้ยนกับมี NaN โผล่มา
    clean_df = clean_df[~clean_df['Type'].isin(EXCLUDE_TYPES)]

    # helper แปลงรหัสกะดิบให้เข้ากลุ่ม Shift A / Shift C
    def map_shift(val):
        s = str(val).strip()
        if s.endswith('.0'): s = s[:-2] # Excel อ่านมาเป็น "4.0" ตัด .0 ทิ้ง
        if s.endswith('4'): return 'Shift A'
        if s.endswith('5'): return 'Shift C'
        return 'Shift Other'

    clean_df['Shift_Group'] = clean_df['RawShift'].apply(map_shift)
    return clean_df

# สรุปผล/คำนวณตามเงื่อนไข

def aggregate_by_shift_daily(df_filtered, custom_hours_dict=None, by_mode="machine"):
    """
    ฟังก์ชันสรุปผลข้อมูลเป็นรายวันแยกตามกะ (Shift A / Shift C) สำหรับหน้าจอหลัก
    - รองรับ 2 โหมดการนับจำนวนทรัพยากร (by_mode): "machine" หรือ "employee"
    - ดึงชั่วโมงทำงานฐาน (x_base_hours) จากโครงสร้างที่ผู้ใช้กรอกผ่าน Sidebar หรือใช้ค่า default (เสาร์=8ชม., วันอื่น=10.67ชม.)
    - คำนวณค่า NAT, IOT, NOT, Unplanned Loss, Planned DT และ NOT Deficit ตามหลักการธุรกิจ
    """
    if df_filtered is None or df_filtered.empty:
        return pd.DataFrame()

    daily_records = []
    # group ตาม วันที่ + กะ
    for (dt, shift_grp), group in df_filtered.groupby(['Date', 'Shift_Group']):
        # สนใจแค่ Shift A กับ Shift C พอ ตัวอื่นข้าม
        if shift_grp not in ['Shift A', 'Shift C']: continue

        calc_group = group.copy()

        # 1. นับจำนวนคน/เครื่องที่เข้าเกณฑ์ก่อน แล้วค่อยสร้าง active_group
        #    เพื่อให้ทุก sum ด้านล่างคำนวณจากเฉพาะ entity ที่ active เท่านั้น
        if by_mode == "employee":
            unique_resources = [e for e in calc_group['Employee'].unique() if e not in ['UNKNOWN', '', 'nan']]

            qualifying_employees = []
            for _emp in unique_resources:
                _emp_rows = calc_group[calc_group['Employee'] == _emp]
                _emp_not = _emp_rows[_emp_rows['Type'] == 'BACKFLSH']['Actual_Runtime'].sum()
                _emp_unplanned = (
                    _emp_rows[(_emp_rows['Type'] == 'DOWNTIME') & (~_emp_rows['Reason'].isin(DOWNTIME_PLAN_CODES))]['Actual_Runtime'].sum() +
                    _emp_rows[_emp_rows['Type'] == 'SETUP']['Actual_Setup_Time'].sum()
                )
                if _emp_not > 0.001 or _emp_unplanned > 0.001:
                    qualifying_employees.append(_emp)

            resource_count = len(qualifying_employees)
            active_group = calc_group[calc_group['Employee'].isin(qualifying_employees)].copy() if qualifying_employees else calc_group.iloc[0:0]

            if custom_hours_dict and dt in custom_hours_dict:
                x_base_hours = custom_hours_dict[dt]
            else:
                x_base_hours = 8.0 if dt.dayofweek == 5 else 10.67

            total_x_hours = resource_count * x_base_hours

        else:
            unique_machines_all = [m for m in calc_group['Machine'].unique() if m not in ['UNKNOWN', '', 'nan']]
            qualifying_machines = []
            for _mach in unique_machines_all:
                _mach_rows = calc_group[calc_group['Machine'] == _mach]
                _mach_not  = _mach_rows[_mach_rows['Type'] == 'BACKFLSH']['Actual_Runtime'].sum()
                _mach_iot  = _mach_rows[_mach_rows['Type'] == 'BACKFLSH']['Plan_Runtime'].sum()
                _mach_unpl = (
                    _mach_rows[(_mach_rows['Type'] == 'DOWNTIME') & (~_mach_rows['Reason'].isin(DOWNTIME_PLAN_CODES))]['Actual_Runtime'].sum() +
                    _mach_rows[_mach_rows['Type'] == 'SETUP']['Actual_Setup_Time'].sum()
                )
                _mach_plan_dt = _mach_rows[(_mach_rows['Type'] == 'DOWNTIME') & (_mach_rows['Reason'].isin(DOWNTIME_PLAN_CODES))]['Actual_Runtime'].sum()
                # ตัดออกเฉพาะเมื่อ NOT=0 AND IOT=0 AND Disaster=0 AND Planned DT=0
                # หากมี Planned DT → เครื่องนี้ยังคงนับใน NAT
                if _mach_not <= 0.001 and _mach_iot <= 0.001 and _mach_unpl <= 0.001 and _mach_plan_dt <= 0.001:
                    continue
                qualifying_machines.append(_mach)

            resource_count = len(qualifying_machines) if len(qualifying_machines) > 0 else 0
            active_group = calc_group[calc_group['Machine'].isin(qualifying_machines)].copy() if qualifying_machines else calc_group.iloc[0:0]

            if custom_hours_dict and dt in custom_hours_dict:
                x_base_hours = custom_hours_dict[dt]
            else:
                x_base_hours = 8.0 if dt.dayofweek == 5 else 10.67

            total_x_hours = resource_count * x_base_hours

        # 2. IOT / NOT — คำนวณจาก active_group เท่านั้น
        backflash_rows = active_group[active_group['Type'] == 'BACKFLSH']
        iot_sum = backflash_rows['Plan_Runtime'].sum()
        not_sum = backflash_rows['Actual_Runtime'].sum()

        # 3. Planned Downtime และ Rework จาก active_group
        planned_dt_rows = active_group[(active_group['Type'] == 'DOWNTIME') & (active_group['Reason'].isin(DOWNTIME_PLAN_CODES))]
        planned_dt_sum = planned_dt_rows['Actual_Runtime'].sum()

        rework_rows = active_group[active_group['Type'] == 'REWORK']
        rework_sum = rework_rows['Actual_Runtime'].sum()

        # 4. NAT
        nat_sum = round(total_x_hours - planned_dt_sum - rework_sum, 2)

        # 5. Disaster Downtime = Unplanned DT + Setup Time (จาก active_group)
        unplanned_dt_rows = active_group[(active_group['Type'] == 'DOWNTIME') & (~active_group['Reason'].isin(DOWNTIME_PLAN_CODES))]
        setup_rows = active_group[active_group['Type'] == 'SETUP']

        unplanned_sum = (
            unplanned_dt_rows['Actual_Runtime'].sum() +
            setup_rows['Actual_Setup_Time'].sum()
        )

        # 6. Deficit
        deficit = max(0.0, iot_sum - not_sum)

        # Is_Zero_Runtime: TRUE เมื่อ machine mode และ resource_count = 0
        # (ไม่มีเครื่องผ่านเกณฑ์ 4 ข้อ AND: NOT=0 AND IOT=0 AND Disaster/Unplanned=0 AND Planned DT=0)
        is_zero_runtime = (
            by_mode == 'machine'
            and resource_count == 0
        )
        daily_records.append({
            'Date': dt,
            'Shift_Group': shift_grp,
            'NAT': round(nat_sum, 2),
            'IOT': round(iot_sum, 2),
            'NOT': round(not_sum, 2),
            'Unplanned': round(unplanned_sum, 2),
            'Planned_DT': round(planned_dt_sum, 2),
            'NOT_Deficit': round(deficit, 2),
            'Is_Zero_Runtime': is_zero_runtime,
        })

    return pd.DataFrame(daily_records)


def _cancel_matched_setup_pairs(setup_rows):
    """
    จับคู่แถว SETUP ที่ Actual_Setup_Time หักล้างกันพอดี (ค่าบวกกับค่าลบขนาดเท่ากัน เช่น
    +1 กับ -1, +0.33 กับ -0.33) แล้วตัดแถวทั้งคู่ออกจากผลรวมทั้ง Std_Setup_Time และ
    Actual_Setup_Time — ถือว่าเป็นรายการที่ถูกกลับ/ยกเลิก จึงไม่ควรนับทั้งฝั่ง Std และ Actual

    ตัวอย่าง:
        Std, Actual
        1,    1        หักล้างกัน (Actual รวม = 0) -> ตัดทิ้งทั้งคู่
        1,   -1        หักล้างกัน (Actual รวม = 0) -> ตัดทิ้งทั้งคู่
        0.83, 0.33     หักล้างกัน (Actual รวม = 0) -> ตัดทิ้งทั้งคู่
        0.83, -0.33    หักล้างกัน (Actual รวม = 0) -> ตัดทิ้งทั้งคู่
        1.5,  2.58     ไม่หักล้าง -> เก็บไว้ตามปกติ
        1,    1        ไม่หักล้าง -> เก็บไว้ตามปกติ
        ผลลัพธ์: Std เหลือ 2.5, Actual เหลือ 3.58

    แถวลบที่ไม่มีคู่บวกขนาดเท่ากันมาหักล้าง จะถูกตัดทิ้งไปด้วย (ถือเป็นค่าที่ไม่ถูกต้อง
    ไม่ให้ลากผลรวมลงติดลบโดยไม่มีเหตุผล)
    """
    if setup_rows.empty or 'Actual_Setup_Time' not in setup_rows.columns:
        return setup_rows

    actual = setup_rows['Actual_Setup_Time']

    pos_by_mag = {}
    for idx, val in actual[actual > 0].items():
        mag = round(val, 6)
        pos_by_mag.setdefault(mag, []).append(idx)

    cancelled = set()
    for idx, val in actual[actual < 0].items():
        mag = round(-val, 6)
        bucket = pos_by_mag.get(mag)
        if bucket:
            match_idx = bucket.pop(0)
            cancelled.add(idx)
            cancelled.add(match_idx)
        else:
            # ค่าลบที่ไม่มีคู่บวกมาหักล้าง -> ตัดทิ้งเช่นกัน ไม่ให้ติดลบเข้าไปในผลรวม
            cancelled.add(idx)

    if not cancelled:
        return setup_rows

    return setup_rows.drop(index=list(cancelled))


def aggregate_technician_by_shift_daily(df_filtered, custom_hours_dict=None, cancel_matched_pairs=False):
    """
    ฟังก์ชันสรุปผลข้อมูลรายวันเฉพาะกลุ่มพนักงานแผนก Technician (เช่น รายงานใน Tab 3 / Tab 4)
    มีหลักเกณฑ์เฉพาะของแผนกดังนี้:
    - ไม่มีการคำนวณค่า NAT (เนื่องจากลักษณะงานเป็นการสแตนด์บายซัพพอร์ต)
    - ค่า IOT จะคำนวณจากคอลัมน์ 'Std Setup Time' ของแถวข้อมูลประเภท SETUP
    - ค่า NOT จะคำนวณจากคอลัมน์ 'Actual Setup Time' ของแถวข้อมูลประเภท SETUP

    cancel_matched_pairs: เมื่อ True (ใช้เฉพาะ Tab 1) จะจับคู่แถว SETUP ที่ Actual_Setup_Time
    หักล้างกันพอดี (บวก/ลบ ขนาดเท่ากัน) แล้วตัดทั้ง Std และ Actual ของคู่นั้นออกจากผลรวม
    ก่อนคำนวณ IOT/NOT — ดู _cancel_matched_setup_pairs ด้านบน
    """
    if df_filtered is None or df_filtered.empty:
        return pd.DataFrame()

    tech_records = []
    # group ตาม วันที่ + กะ
    for (dt, shift_grp), group in df_filtered.groupby(['Date', 'Shift_Group']):
        if shift_grp not in ['Shift A', 'Shift C']:
            continue

        calc_group = group.copy()

        # เอาแค่แถว SETUP
        setup_rows = calc_group[calc_group['Type'] == 'SETUP']

        if cancel_matched_pairs:
            setup_rows = _cancel_matched_setup_pairs(setup_rows)

        # IOT/NOT ของ Technician อ้างจากเวลา setup มาตรฐาน vs เวลาจริง
        iot_tech_sum = setup_rows['Std_Setup_Time'].sum() if 'Std_Setup_Time' in calc_group.columns else 0.0
        not_tech_sum = setup_rows['Actual_Setup_Time'].sum() if 'Actual_Setup_Time' in calc_group.columns else 0.0

        # เก็บผลของกะนี้ (ฝั่ง Technician) ลง list
        tech_records.append({
            'Date': dt,
            'Shift_Group': shift_grp,
            'IOT': round(iot_tech_sum, 2),
            'NOT': round(not_tech_sum, 2),
        })

    return pd.DataFrame(tech_records)


def count_setup_rows_per_operator(df_filtered):
    """
    นับจำนวนแถว SETUP ต่อพนักงาน (Employee) แยกตามกะ (Shift_Group) สำหรับ Operator
    - นับเฉพาะแถวที่ Type == SETUP เท่านั้น
    - ตัดแถวที่ Actual_Setup_Time < 0 ออก (ค่าติดลบถือว่าไม่ถูกต้อง)
    - ตัดค่าที่ไม่ใช่บวก (Count <= 0) ออก
    - คืนค่า DataFrame ที่มีคอลัมน์: Employee, Shift_Group, Count
    """
    if df_filtered is None or df_filtered.empty:
        return pd.DataFrame(columns=['Employee', 'Shift_Group', 'Count'])

    setup_df = df_filtered[df_filtered['Type'] == 'SETUP'].copy()

    if setup_df.empty:
        return pd.DataFrame(columns=['Employee', 'Shift_Group', 'Count'])

    # ตัดแถวที่ Actual_Setup_Time ติดลบทิ้งไป
    if 'Actual_Setup_Time' in setup_df.columns:
        setup_df = setup_df[setup_df['Actual_Setup_Time'] >= 0]

    if setup_df.empty:
        return pd.DataFrame(columns=['Employee', 'Shift_Group', 'Count'])

    count_df = (
        setup_df.groupby(['Employee', 'Shift_Group'])
        .size()
        .reset_index(name='Count')
    )

    count_df = count_df[count_df['Count'] > 0].reset_index(drop=True)

    return count_df


def count_setup_rows_per_technician(df_filtered):
    """
    นับจำนวนแถว SETUP ต่อพนักงาน (Employee) แยกตามกะ (Shift_Group)
    - นับเฉพาะแถวที่ Type == SETUP เท่านั้น
    - จับคู่แถวที่ Actual_Setup_Time หักล้างกันพอดี (บวก/ลบ ขนาดเท่ากัน เช่น +1 กับ -1)
      ภายใน Employee+Shift_Group เดียวกัน แล้วตัดทั้งคู่ออกจากการนับ (เหมือนกับที่ใช้ตัด
      ผลรวม Std/Actual Setup Time ใน aggregate_technician_by_shift_daily — ดู
      _cancel_matched_setup_pairs)
    - ตัดค่าที่ไม่ใช่บวก (Count <= 0) ออก
    - คืนค่า DataFrame ที่มีคอลัมน์: Employee, Shift_Group, Count
    """
    if df_filtered is None or df_filtered.empty:
        return pd.DataFrame(columns=['Employee', 'Shift_Group', 'Count'])

    setup_df = df_filtered[df_filtered['Type'] == 'SETUP'].copy()

    if setup_df.empty:
        return pd.DataFrame(columns=['Employee', 'Shift_Group', 'Count'])

    # จับคู่แถวที่หักล้างกันพอดีทิ้งไป ก่อนนับ (แยกทำทีละ Employee+Shift_Group)
    if 'Actual_Setup_Time' in setup_df.columns:
        cancelled_parts = []
        for _, group in setup_df.groupby(['Employee', 'Shift_Group']):
            cancelled_parts.append(_cancel_matched_setup_pairs(group))
        setup_df = pd.concat(cancelled_parts, ignore_index=True) if cancelled_parts else setup_df.iloc[0:0]

    if setup_df.empty:
        return pd.DataFrame(columns=['Employee', 'Shift_Group', 'Count'])

    count_df = (
        setup_df.groupby(['Employee', 'Shift_Group'])
        .size()
        .reset_index(name='Count')
    )

    # เอาแต่ค่าบวก ที่ไม่บวกตัดทิ้ง
    count_df = count_df[count_df['Count'] > 0].reset_index(drop=True)

    return count_df
