# คู่มืออธิบายโค้ด — Shift Productivity Dashboard

**เป้าหมายของเอกสารนี้:** พาคุณจากศูนย์ไปสู่ "อ่านโค้ดนี้แล้วเข้าใจว่าอะไรอยู่ที่ไหน" ภายในเวลาประมาณ 30 นาที เอกสารนี้ครอบคลุมทั้ง 3 ไฟล์ตามลำดับที่ควรอ่านจริง ๆ คือ metrics หลักก่อน (เพราะอย่างอื่นจะไม่เข้าใจถ้าไม่รู้เรื่องนี้ก่อน) ตามด้วย `data_processing.py`, `components.py`, และ `app.py`

---

## 1. ภาพรวมทั้งหมด

นี่คือแอป **Streamlit** (หน้าเดียว แบ่งเป็นแท็บ) ที่รับไฟล์ export ของ production-log ดิบ (CSV/XLSX ที่ดูเหมือนมาจากระบบ MES/ERP) แล้วแปลงเป็น dashboard วัดผลผลิตของแต่ละกะ: มีชั่วโมง "พร้อมทำงาน" กี่ชั่วโมง ทำงานจริงไปกี่ชั่วโมง เสียเวลาไปกับ downtime เท่าไหร่ แยกตามพนักงานและตามเครื่องจักร สำหรับ **Shift A** และ **Shift C** เท่านั้น (มีกลุ่ม "Shift Other" ที่ถูกกรองออกทุกที่)

สามไฟล์ สามหน้าที่:

| ไฟล์ | หน้าที่ |
|---|---|
| `data_processing.py` | ตรรกะข้อมูลล้วน ๆ — ไม่มีโค้ด UI เลย โหลดไฟล์ ทำความสะอาดข้อมูล และคำนวณ NAT/IOT/NOT จริง ๆ |
| `components.py` | ตรรกะการทำกราฟล้วน ๆ — รับ DataFrame ที่รวมข้อมูลไว้แล้ว และคืนค่าเป็น Plotly figure ไม่มีการทำความสะอาดข้อมูล ไม่มีการเรียก Streamlit |
| `app.py` | ทุกอย่างที่เหลือ: UI, ทั้ง 6 แท็บ, session state, ตัวกรองใน sidebar, การ export เป็น Excel, การบันทึกค่า settings นี่คือไฟล์ที่คุณจะใช้เวลาอยู่ด้วยมากที่สุด 90% |

`app.py` import อีกสองไฟล์เป็น module ปกติ (`import data_processing`, `import components`) และเรียกใช้ฟังก์ชันจากไฟล์เหล่านั้น — ไม่มี shared state ระหว่างไฟล์นอกจากสิ่งที่ส่งผ่านเป็น argument ของฟังก์ชัน

---

## 2. Metrics — อ่านส่วนนี้ก่อนอย่างอื่นทั้งหมด

ทุกอย่างที่ตามมาถูกสร้างจากตัวเลขหลัก 6 ตัว ซึ่งคำนวณต่อกลุ่ม (Date, Shift) ในฟังก์ชัน `aggregate_by_shift_daily()`:

- **NAT** (Net Available Time) — จำนวนชั่วโมงที่ *ควร* ถูกทำงาน สูตร: `(จำนวนคนหรือเครื่องจักรในกะนั้น) × (ชั่วโมงพื้นฐานของวันนั้น) − Planned Downtime − Rework` ชั่วโมงพื้นฐานค่าเริ่มต้นคือ 8.0 ในวันเสาร์ และ 10.67 ในวันอื่น ๆ แต่สามารถ override เป็นค่าเฉพาะแต่ละวันได้จาก sidebar
- **IOT** (Ideal Operation Time) — ระยะเวลาทำงานตาม *แผน* รวมจากคอลัมน์ `Plan_Runtime` เฉพาะแถวที่เป็น `BACKFLSH` เท่านั้น
- **NOT** (Net Operation Time) — ระยะเวลาทำงาน *จริง* รวมจากคอลัมน์ `Actual_Runtime` เฉพาะแถวที่เป็น `BACKFLSH` เท่านั้น นี่คือตัวเลขที่บอกว่า "งานเกิดขึ้นจริงหรือไม่"
- **Unplanned** (แสดงใน UI เป็น **Disaster Downtime**) — downtime ที่ไม่ได้วางแผน + เวลา setup นี่คือเวลาที่กินเข้าไปใน NAT แต่ไม่ได้อยู่ในแผน
- **Planned_DT** — downtime ที่มี `Reason` code อยู่ใน `DOWNTIME_PLAN_CODES` — ตัวนี้จะถูก *หัก* ออกตอนคำนวณ NAT เพราะเป็นสิ่งที่คาดไว้แล้ว
- **NOT_Deficit** — `max(0, IOT − NOT)` คือวัดว่าล้าหลังแผนไปเท่าไหร่

จากตัวเลขเหล่านี้ `app.py` คำนวณต่ออีก 2 ตัวที่ปรากฏอยู่ทั่วไปในตารางและกราฟ:

- **Actual Down Time** = `NOT − NAT`
- **Loss Time** / **Overtime** — สองค่านี้จะไม่เกิดพร้อมกันในแถวเดียวกัน คำนวณจาก `|Actual Down Time| − |Disaster Downtime|` ถ้าเป็นค่าบวก → Loss Time ถ้าเป็นค่าลบ → Overtime ค่าที่ต่ำกว่า **0.02** จะถือว่าเป็นศูนย์ และมักจะถูกกรองออกจากตารางไปเลย

กรณีพิเศษที่ควรรู้: ถ้า `NOT = 0` **และ** `Disaster Downtime = 0` แถวนั้นจะถูกมองว่า "ไม่มีใครถูก schedule มาทำงานเลย" ทำให้ NAT ถูกทำให้เป็นศูนย์ หรือแถวนั้นถูกตัดออกจากกราฟ แต่ถ้า `NOT = 0` **และ** `Disaster Downtime > 0` แถวนั้นจะถูกเก็บไว้และถูก highlight (ปกติเป็นสีเหลืองอำพัน) แทนที่จะถูกตัดออก — เพราะมีคนอยู่ที่นั่นจริง แค่ไม่มีผลผลิต มีแต่ downtime การเช็ค "NOT=0-แต่มี-Disaster" แบบนี้จะเห็นซ้ำ ๆ ในเกือบทุกแท็บ

---

## 3. `data_processing.py` — ชั้นข้อมูล

### Imports & constants (ด้านบนของไฟล์)
`pandas`/`numpy` แบบปกติ บวกกับ `streamlit as st` (ที่เพิ่มมาโดยเฉพาะเพื่อให้ `load_file` และ `process_data` สามารถใส่ decorator `@st.cache_data` ได้ — เหตุผลอธิบายด้านล่าง)

Constants สำคัญ:
- `DOWNTIME_PLAN_CODES` — reason code ที่ถือเป็น downtime ที่ *วางแผนไว้แล้ว*
- `EXCLUDE_MACHINES` — `"001"` ถึง `"100"` แบบ zero-padded โค้ดเครื่องจักรเหล่านี้จะถูกตัดออกจากข้อมูลทั้งหมดตอน `process_data()` — เพราะถือว่าเป็นข้อมูลที่กรอกผิดพลาด ไม่ใช่เครื่องจักรจริง
- `EXCLUDE_TYPES` — `{'MOVE', 'CLOSE', 'SCRAP-O'}` ประเภท transaction ที่ถูกกรองออกเพราะมักมีโค้ดพนักงานที่ไม่ถูกต้อง
- `SUPERVISOR_CODES` — โค้ดพนักงาน 2 ตัวที่ hardcode ไว้ (`CM0374`, `BM0515`) ซึ่งได้รับการปฏิบัติเป็นพิเศษ (ถูกซ่อนจากบางตาราง แต่ยังถูกนับรวมในผลรวม)
- `TECHNICIAN_ID_NUMBERS` — รายการเลขท้าย 4 หลักเริ่มต้นที่ใช้ตรวจจับ technician อัตโนมัติ (นี่คือค่า *เริ่มต้นสำรอง*; `app.py` มีสำเนาของตัวเองที่แก้ไขได้และมีความสำคัญกว่า — ดู §5)

### Code-lookup helpers
`get_employee_id_number`, `is_technician_code`, `get_technician_codes_in_data` — ทั้งหมดเป็นการเช็คว่าเลข 4 หลักท้ายของโค้ดพนักงานอยู่ใน list ของ technician ที่รู้จักหรือไม่ เป็นการตัด string ธรรมดา ไม่มีอะไรซับซ้อน

### `load_file(uploaded_file)` — cached
อ่านไฟล์ CSV (ลองใช้ encoding `utf-8`, `utf-8-sig`, `tis-620`, `cp874` ตามลำดับ — เพื่อรองรับไฟล์ export ภาษาไทย) หรือ Excel **มี cache ด้วย `@st.cache_data`** เรื่องนี้สำคัญมาก: ถ้าไม่มี cache นี้ Streamlit จะ parse ไฟล์ดิบใหม่ทั้งหมดทุกครั้งที่มีการโต้ตอบใด ๆ ในแอป (ทุกครั้งที่กด dropdown ทุกครั้งที่กด checkbox) เพราะ Streamlit จะรัน script ทั้งหมดใหม่จากบนลงล่างทุกครั้งที่มีการโต้ตอบ นี่คือบั๊กด้านประสิทธิภาพจริงที่ถูกแก้ไปแล้ว — ดู §8

### `parse_date(series)`
รองรับรูปแบบวันที่ 2 แบบ: แบบมาตรฐาน (อะไรก็ตามที่ `pd.to_datetime` เข้าใจ) และแบบเดือนย่อภาษาไทย เช่น `"26-มิ.ย.-26"` โค้ดจะลองใช้ `pd.to_datetime(..., format='mixed')` แบบ vectorized ที่เร็วก่อน แล้วค่อย fallback ไปใช้ตัว parser เดือนไทยแบบทีละแถวที่ช้ากว่า เฉพาะกับแถวที่ parse ไม่สำเร็จเท่านั้น (เดิมทีเป็นแบบทีละแถวด้วย try/except ทั้งหมด 100% ซึ่งช้ามากกับไฟล์ขนาดใหญ่ — แก้ไปแล้วเช่นกัน ดู §8)

### `process_data(df)` — cached ฟังก์ชันทำความสะอาดข้อมูลหลัก
นี่คือฟังก์ชันที่คุณต้องเข้าใจถ้ากำลัง debug ปัญหา "ทำไมข้อมูลของฉันผิด" ฟังก์ชันนี้ทำสิ่งต่อไปนี้:
1. หาคอลัมน์โดยการจับคู่ keyword กับชื่อ header (เพื่อให้ทนทานต่อการเปลี่ยนชื่อเล็กน้อยในไฟล์ export ต้นทาง) — เช่น `find_col(['Effective Date'])`
2. สร้าง DataFrame สะอาดด้วยชื่อคอลัมน์มาตรฐาน: `Date`, `RawShift`, `Type`, `Employee`, `Machine`, `Plan_Runtime`, `Actual_Runtime`, `Actual_Setup_Time`, `Std_Setup_Time`, `Reason`, `Item_Number`, `Operation`, `Document_ID`
3. ตัดแถวที่มีวันที่ parse ไม่ได้ออก
4. ปรับโค้ด `Machine` ให้เป็นมาตรฐาน — ตัดส่วนต่อท้าย `.0` จากตัวเลขที่อ่านมาจาก Excel และเติม zero ให้เป็น 3 หลัก
5. **ตัดแถวใน `EXCLUDE_MACHINES` ออกทันที** — นี่เป็นเรื่องใหญ่ เพราะหมายความว่าข้อมูลพนักงานที่ผูกกับเครื่องจักร 001–100 จะหายไปจากทั้งชุดข้อมูล ไม่ใช่แค่จาก view ที่เกี่ยวกับเครื่องจักรเท่านั้น
6. ตัดแถวใน `EXCLUDE_TYPES` ออก
7. แปลง `RawShift` เป็น `Shift_Group` — อะไรที่ลงท้ายด้วย `4` → `Shift A`, ลงท้ายด้วย `5` → `Shift C`, อย่างอื่นทั้งหมด → `Shift Other`

### `aggregate_by_shift_daily(df_filtered, custom_hours_dict, by_mode)`
การรวมข้อมูลหลักที่อธิบายไว้ใน §2 จัดกลุ่มตาม `(Date, Shift_Group)` แล้วคำนวณ metrics ทั้ง 6 ตัวต่อกลุ่ม `by_mode` ใช้สลับระหว่างการนับพนักงานที่ไม่ซ้ำกันกับเครื่องจักรที่ไม่ซ้ำกันเป็น "จำนวนทรัพยากร" ในสูตร NAT สังเกตว่าฟังก์ชันนี้ถูกเรียก **ครั้งละหนึ่ง entity** (ครั้งละหนึ่งพนักงาน หนึ่งเครื่องจักร) ในหลายที่ใน `app.py` — เป็น hot path ที่รู้กันอยู่แล้ว ดู §8

### `aggregate_technician_by_shift_daily` / `count_setup_rows_per_operator` / `count_setup_rows_per_technician`
เป็นตัวแปรที่เล็กกว่าและเจาะจงกว่า ใช้เฉพาะใน Tab 1 (Technician Overview) — technician จะถูกวัดด้วยเวลา setup (`Std_Setup_Time` / `Actual_Setup_Time`) ไม่ใช่ runtime แบบ `BACKFLSH` เหมือนคนอื่น เพราะ technician ไม่ได้เดินสายผลิต แต่เป็นคนตั้งเครื่อง

---

## 4. `components.py` — ชั้นการทำกราฟ

ทุกฟังก์ชันในไฟล์นี้รับ DataFrame ที่รวมข้อมูลไว้แล้วและ string `time_mode` และคืนค่าเป็น Plotly `go.Figure` ไม่มีฟังก์ชันไหนแตะ Streamlit หรืออ่านไฟล์เลย — แยกส่วนกันชัดเจน

- **`generate_shift_chart`** — กราฟแท่งแบบจัดกลุ่ม 5 metrics (NAT / IOT / NOT / Actual Down Time / Disaster Downtime) ที่เห็นอยู่บนสุดของแท็บส่วนใหญ่ พารามิเตอร์ `iot_first` ควบคุมลำดับแท่ง: `True` → NAT, IOT, NOT, ...; `False` → NAT, NOT, IOT, ... พารามิเตอร์ตัวนี้ตัวเดียวเป็นสาเหตุที่กราฟของ Tab 3 และ Tab 4 แสดงลำดับแท่งต่างกัน — ตั้งค่าเฉพาะจุดที่เรียกใช้ ไม่ใช่ตั้งแบบ global
- **`generate_single_bar_chart`** — กราฟแท่งซ้อน "สัดส่วนสะสม" ลำดับการซ้อนคือ NOT (ล่างสุด) → Disaster Downtime → แล้วตามด้วยตัวใดตัวหนึ่งของ Loss Time/Overtime ที่ไม่เป็นศูนย์จะขึ้นไปอยู่บนสุดโดยอัตโนมัติ (Plotly ซ้อนตามลำดับที่เรียก `add_trace` ภายใต้ `barmode='stack'`)
- **`generate_operator_*` / `generate_technician_*`** — กราฟเปรียบเทียบ กราฟเส้น และกราฟนับ setup ที่เจาะจงเฉพาะ ใช้เฉพาะใน view ของ Operator และ Technician

ถ้ากราฟดูผิดปกติ นี่คือไฟล์ที่ควรเช็ค — แต่ 90% ของบั๊กเกี่ยวกับกราฟจริง ๆ แล้วมักอยู่ที่ DataFrame ที่ `app.py` ส่งเข้าไปในฟังก์ชันเหล่านี้ ไม่ใช่ที่ตัวโค้ด plotting เอง

---

## 5. `app.py` — ตัวแอปพลิเคชัน

### ด้านบนของไฟล์: imports, page config, constants
เป็น Streamlit boilerplate ทั่วไป จากนั้นมี:
- `_DEFAULT_OPERATOR_SHIFT_A/C`, `_DEFAULT_TECH_SHIFT_A/C`, `_DEFAULT_SUPERVISOR_CODES` — รายการเลขท้าย 4 หลักเริ่มต้นสำหรับแต่ละแผนก/กะ
- `TECHNICIAN_NAME_MAP` — ตาราง lookup เลขท้าย → ชื่อภาษาไทยของ technician ที่ hardcode ไว้

### การตั้งค่า Session-state ของแผนกต่าง ๆ (§ "session state: ตั้งค่าแผนกต่าง ๆ")
แอปนี้ติดตาม 5 "กลุ่ม" ที่โค้ดหนึ่งตัวสามารถอยู่ใน: **Operator** (Shift A/C), **Technician** (Shift A/C), **Supervisor/Forman**, **SUB**, **MJT** (เปลี่ยนชื่อมาจาก MAT), และ **Excluded** แต่ละกลุ่มเก็บข้อมูลไว้ใน list ของ `st.session_state` ซึ่งถูก initialize จาก constants `_DEFAULT_*` ตอนรันครั้งแรก

**ชั้นการบันทึกข้อมูล (persistence layer):** ชื่อ technician ที่เพิ่มเข้ามาผ่าน UI ด้วยตนเองจะถูกเขียนลงไฟล์ `tech_name_additions.json` บน disk (`_load_tech_name_additions` / `_save_tech_name_additions`) เพื่อให้ข้อมูลอยู่รอดหลังจาก server restart — ข้อมูลจะถูกโหลดกลับเข้า `session_state` หนึ่งครั้งต่อ session ตอนเริ่มต้น

**ตัวนับเวอร์ชันของ widget (`_dept_widget_version`):** เทคนิคนี้คุ้มค่าที่จะเข้าใจเพราะปรากฏอยู่ทุกที่ widget `multiselect` ของ Streamlit จะจำการเลือกของตัวเองไว้เมื่อมี `key` กำกับ แม้ว่าข้อมูลที่ป้อนให้ `default=` จะเปลี่ยนไปก็ตาม ดังนั้นทุกครั้งที่รายการของแผนกเปลี่ยนแปลงโดยโปรแกรม (reset, ย้ายกลุ่ม, เพิ่ม/ลบ technician) โค้ดจะเพิ่มค่า `_dept_widget_version` และ `key` ของ multiselect ที่เกี่ยวข้องทุกตัวจะรวมตัวเลขนั้นไว้ด้วย (เช่น `f"op_a_multiselect_v{st.session_state['_dept_widget_version']}"`) การเพิ่มตัวเลขนี้จะบังคับให้ Streamlit มองว่าเป็น widget ใหม่ทั้งหมด ทำให้มันวาดใหม่จากค่า default ล่าสุดแทนที่จะยึดติดกับ state เก่า

**การซิงค์ตอนย้ายกลุ่ม (`_sync_party_move`):** เมื่อโค้ดหนึ่งตัวถูกย้ายจากแผนกหนึ่งไปอีกแผนกหนึ่ง (เช่น ผ่านการเปรียบเทียบความต่างใน multiselect) ฟังก์ชันนี้จะลบโค้ดนั้นออกจากรายการของแผนกอื่นทั้งหมดโดยอัตโนมัติ เพื่อไม่ให้โค้ดหนึ่งตัวอยู่ในสองที่พร้อมกันโดยไม่รู้ตัว มีข้อยกเว้นอยู่หนึ่งอย่าง: ภายใน "กลุ่มกะเดียวกัน" (เช่น Technician Shift A กับ Technician Shift C) โค้ดหนึ่งตัวสามารถปรากฏในทั้งสองที่ได้ถ้าทำงานทั้งสองกะจริง

**`_classify_employee(code)`** — รับโค้ดพนักงานดิบมา แล้วตัดสินว่าควรอยู่แผนกไหน: เช็ค Technician ก่อน (ผ่าน session state) จากนั้นเช็ค override ของ SUB/MJT ที่ผู้ใช้กำหนดไว้ แล้วจึง fallback ไปใช้การตรวจจับอัตโนมัติตามรูปแบบ (ตัวเลขล้วน → SUB, เริ่มด้วยตัวอักษร 2 ตัว → MJT เป็นต้น)

### ส่วนอัปโหลดไฟล์ (`if uploaded_file is not None:`)
ทุกอย่างที่เหลือใน `app.py` — ตัวกรองใน sidebar, ทั้ง 6 แท็บ — อยู่ภายใน block `if` นี้ทั้งหมด ซึ่งจะรันก็ต่อเมื่อมีการอัปโหลดไฟล์และไฟล์นั้นถูกทำความสะอาดสำเร็จโดย `data_processing.process_data()`

หลังจากอัปโหลดทันที โค้ดจะสร้าง:
- `all_employee_codes_master` — โค้ดพนักงานทุกตัวที่พบในไฟล์
- `technician_codes_selected` — กลุ่มย่อยที่ถูกจัดว่าเป็น Technician ในปัจจุบัน
- **Sidebar Technician multiselect** (Shift A / Shift C) — ให้เลือกพนักงาน *คนไหนก็ได้* จากไฟล์ ไม่ใช่แค่ technician ที่รู้จักอยู่แล้ว การเลือกคนใหม่จะสร้างแถวชื่อเปล่าให้อัตโนมัติใน Tab 6 และแสดงคำเตือน "กรุณากรอกชื่อ" (เนื่องจาก Streamlit ไม่สามารถกระโดดไปแท็บอื่นโดยโปรแกรมได้ วิธีเตือนแล้วเตรียมข้อมูลไว้ก่อนนี้จึงเป็นทางออกที่ใช้งานได้จริง)
- `employee_filtered_df` (รวม Supervisor ไว้ด้วย ใช้กับทุกกราฟ) เทียบกับ `employee_display_df` (ไม่รวม Supervisor ใช้เฉพาะตารางที่แสดงบนหน้าจอใน Tab 1/3) เทียบกับ `machine_filtered_df` (ไม่รวม `EXCLUDE_MACHINES` ใช้สำหรับการคำนวณและค้นหาใน Tab 3/4)

### ตัวกรองใน Sidebar
ตัวเลือกช่วงวันที่ / สัปดาห์ / เดือน / ปี (`time_mode`), ตัวกรอง Shift A/C/Both และตารางสำหรับ override ชั่วโมงพื้นฐานเป็นรายวัน ("x ชั่วโมง" ที่ใช้ในสูตร NAT)

### Tab 1 — Technician Overview
ใช้ `aggregate_technician_by_shift_daily` และ helper ที่นับ setup มีกราฟ 3 อัน (ภาพรวม, เปรียบเทียบเวลา technician, จำนวน transaction แบบ SETUP) พร้อมตารางสรุปผลงานรายบุคคล ตัดออกทุก technician ที่มี `NOT = 0` ใน *กะใดกะหนึ่ง* ทั้งหมด (ไม่ใช่แค่ตอนที่ทั้งสองกะรวมกันเป็นศูนย์ — นี่เป็นการแก้ไขที่ตั้งใจทำ เพื่อไม่ให้ technician ที่มีข้อมูลเป็นศูนย์บางส่วนแสดงเป็นแท่งเปล่า)

### Tab 2 — by Employee
แท็บที่ใหญ่ที่สุด มี 2 โหมด: "All Employees" (เลียนแบบ layout ของ Tab 1 แต่สำหรับพนักงานทั้งหมด) และการค้นหาพนักงานรายบุคคล ภายในแยกเป็น 3 ทางขึ้นอยู่กับว่าเลือกใคร:
- **Operator / Supervisor** — ใช้ตรรกะการแสดงผลเดียวกัน (`_render_actual_runtime_only_view`) เพราะทั้งสองกลุ่มไม่มีการแยก Loss Time/Overtime แบบอิง NAT มีแค่ผลรวม runtime
- **คนอื่น ๆ ทั้งหมด (SUB/MJT)** — ได้รับการคำนวณแบบ NAT/NOT/Loss-Time/Overtime แบบครบถ้วน รวมถึงตาราง "Loss Time & Overtime" รายบุคคล (เพิ่มเข้ามาทีหลังในประวัติของโปรเจกต์นี้) ที่ยึดตามกฎ NOT=0-แต่มี-Disaster จาก §2

### Tab 3 — Machine Overview / Tab 4 — by Machine
มีโครงสร้างเหมือน Tab 1/2 แต่สำหรับเครื่องจักรแทนพนักงาน สร้างขึ้นบน `machine_filtered_df` เพื่อให้ `EXCLUDE_MACHINES` ไม่รั่วเข้าไปในการคำนวณหรือ dropdown ค้นหาใด ๆ ในนี้เลย

### Tab 5 — Report
สร้างตาราง export ได้ 4 ตาราง (Employee Daily/Summary, Machine Daily/Summary) พร้อมการลงสีแถวตามบทบาท: น้ำเงิน = Supervisor/Forman, เขียว = Technician, ม่วง = Operator (ตารางพนักงาน), เหลืองอำพัน = `EXCLUDE_MACHINES` (ตารางเครื่องจักร เพื่อให้เห็นชัดเจนเท่านั้น — ไม่ได้ถูกตัดออกจาก report ต่างจาก Tab 3/4) ตาราง Machine Daily ยังมีคอลัมน์ **Status** ที่ลงสีด้วย (เขียว "On" / แดง "Off") ทุกอย่างในนี้ถูกทำซ้ำในปุ่ม "Export all to Excel" โดยใช้ object fill/font ของ `openpyxl` เพื่อให้ไฟล์ที่ดาวน์โหลดตรงกับที่เห็นบนหน้าจอ

### Tab 6 — Settings
UI สำหรับตั้งค่าแผนก: มี 6 ส่วน (Forman, Technician, Operator, การแสดงผล SUB/MJT แบบอ่านอย่างเดียว, Excluded, Reset) ส่วน Technician รองรับการเพิ่มหลายคนพร้อมกันผ่าน multiselect ของโค้ดพนักงาน (สร้างแถวชื่อเปล่าให้อัตโนมัติเพื่อกรอกในตารางโดยตรง) และการลบรายการ — ทั้งสองการกระทำนี้ซิงค์กลับไปที่ multiselect ใน sidebar ผ่านตัวนับเวอร์ชัน widget และบันทึกลง `tech_name_additions.json`

---

## 6. การไหลของคำขอหนึ่งครั้งผ่านระบบ (ตัวอย่างที่ลองทำจริง)

สมมติว่าคุณเลือกพนักงานรายบุคคลในกล่องค้นหาของ Tab 2:
1. `individual_df = employee_filtered_df[employee_filtered_df['Employee'] == search_emp]`
2. `_classify_employee` (หรือการเช็ค Operator/Supervisor) จะตัดสินว่าจะใช้ branch การแสดงผลไหนจากทั้ง 3 แบบ
3. สำหรับพนักงานทั่วไป: `data_processing.aggregate_by_shift_daily(individual_df, custom_hours_dict, by_mode="employee")` จะสร้างหนึ่งแถวต่อ (Date, Shift)
4. `Actual Down Time` และ `Disaster Downtime` ถูกคำนวณต่อใน `app.py` และ mask ของ NOT=0-แต่มี-Disaster ถูกนำมาใช้
5. `components.generate_shift_chart(...)` และ `generate_single_bar_chart(...)` แปลง DataFrame นั้นเป็นสองกราฟที่คุณเห็น
6. อีกทางหนึ่ง `emp_agg_df` ตัวเดียวกันนี้ถูกใช้ป้อนตาราง Loss Time/Overtime (กรองด้วยเกณฑ์ >0.02 และจัดรูปแบบ 2 ตำแหน่งทศนิยม)

---

## 7. อ้างอิงด่วน — "ต้องไปดูที่ไหนถ้าจะเปลี่ยน X?"

| ต้องการจะ... | ไปดูที่ |
|---|---|
| เปลี่ยนวิธีคำนวณ NAT/NOT/IOT | `data_processing.aggregate_by_shift_daily` |
| เปลี่ยนว่าเครื่องจักร/พนักงานตัวไหนถูกตัดออก | `EXCLUDE_MACHINES` / `SUPERVISOR_CODES` ใน `data_processing.py` หรือ list `dept_excluded_codes` ใน session ของ `app.py` |
| เพิ่มประเภทกราฟใหม่ | `components.py` แล้วเรียกใช้จากแท็บที่เกี่ยวข้องใน `app.py` |
| แก้ตารางที่แสดงข้อมูลเก่าหลังจากโต้ตอบกับ widget | เช็คว่า `key=` ของ widget นั้นรวม `_dept_widget_version` หรือยัง |
| เปลี่ยนลำดับสีของกราฟแท่ง | argument `iot_first` ที่ส่งเข้า `generate_shift_chart` ในจุดที่เรียกใช้เฉพาะนั้น |
| เปลี่ยนกฎการจัดประเภทแผนก | `_classify_employee` ใน `app.py` |
| เปลี่ยนสิ่งที่ export ไปยัง Excel | dict `_sheet_cfg` และฟังก์ชันลงสีใน block export ของ Tab 5 |

---

## 8. สองเรื่องที่ควรรู้ซึ่งไม่ชัดเจนจากการอ่านไล่จากบนลงล่าง

- **การ cache ถูกเพิ่มเข้ามาทีหลัง** `load_file` และ `process_data` มี decorator `@st.cache_data` โดยเฉพาะเพราะว่า ถ้าไม่มีมัน Streamlit จะรัน script *ทั้งหมด* ใหม่ — รวมถึง parse ไฟล์ดิบใหม่ — ทุกครั้งที่มีการโต้ตอบกับ UI ถ้าคุณเคยเห็นแอปทำงานช้าหลังจากอัปโหลดไฟล์ ให้เช็คว่า decorator เหล่านี้ยังอยู่ครบก่อนจะไปสงสัยที่อื่น
- **`aggregate_by_shift_daily` ถูกเรียกในลูป ครั้งละหนึ่ง entity** ในหลายที่ (การแยกข้อมูล "All Employees" ใน Tab 2, metrics ต่อเครื่องจักรใน Tab 3, report ใน Tab 5) วิธีนี้ให้ผลลัพธ์ถูกต้อง แต่ไม่ใช่วิธีที่เร็วที่สุด — มันรัน groupby machinery ทั้งหมดใหม่สำหรับพนักงาน/เครื่องจักรแต่ละตัวทีละครั้ง แทนที่จะทำ vectorize รวมกันทั้งหมดในครั้งเดียว ควรรู้ไว้เผื่อประสิทธิภาพกลายเป็นปัญหาอีกครั้งกับไฟล์ขนาดใหญ่มาก ๆ
