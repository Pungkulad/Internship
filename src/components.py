# ============================================================================
# components.py — ชั้นทำกราฟ (Charting Layer)
# ============================================================================
# ทุกฟังก์ชันในไฟล์นี้รับ DataFrame ที่ "รวมข้อมูลไว้แล้ว" (มาจาก data_processing.py
# หรือคำนวณต่อใน app.py) เข้ามา แล้วคืนค่าเป็น Plotly Figure (go.Figure) อย่างเดียว
# ไม่มีการอ่านไฟล์ ไม่มีการทำความสะอาดข้อมูล และไม่มีการเรียก Streamlit เลยในไฟล์นี้
# — ถ้ากราฟดูผิดปกติ ส่วนใหญ่ (90%) มักเป็นเพราะ DataFrame ที่ app.py ส่งเข้ามาผิด
#   ไม่ใช่โค้ดวาดกราฟในไฟล์นี้
# ============================================================================
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

def generate_shift_chart(df_chart, time_mode, iot_first=True, label_map=None):
    """
    กราฟแท่งจัดกลุ่ม (grouped bar) แสดง 5 metrics หลัก: NAT / IOT / NOT /
    Actual Down Time / Disaster Downtime ต่อวัน+กะ — เป็นกราฟที่ขึ้นอยู่บนสุด
    ของแท็บส่วนใหญ่ในแอป

    - Actual Down Time และ Disaster Downtime จะถูกวาดเป็นค่าลบ (ใต้เส้น 0) เพื่อให้
      แยกจาก NAT/IOT/NOT ที่เป็นค่าบวกได้ง่ายด้วยตา
    - iot_first=True  -> ลำดับแท่ง NAT, IOT, NOT, ...
      iot_first=False -> ลำดับแท่ง NAT, NOT, IOT, ...
      (พารามิเตอร์นี้ตั้งเฉพาะจุดที่เรียกใช้ ไม่ใช่ค่า global — ทำให้ Tab 3/Tab 4 เลือกลำดับต่างกันได้)
    - label_map ใช้เปลี่ยนชื่อที่แสดงใน legend โดยไม่ต้องเปลี่ยนชื่อคอลัมน์จริง
    """
    if df_chart is None or df_chart.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig = go.Figure()

    if label_map is None:
        label_map = {}

    if iot_first:
        color_discrete_map = {
            'NAT': '#1f77b4',
            'IOT': '#ff7f0e',
            'NOT': '#2ca02c',
            'Actual Down Time': '#d62728',
            'Disaster Downtime': '#9467bd'
        }
    else:
        color_discrete_map = {
            'NAT': '#1f77b4',
            'NOT': '#2ca02c',
            'IOT': '#ff7f0e',
            'Actual Down Time': '#d62728',
            'Disaster Downtime': '#9467bd'
        }

    for col, color in color_discrete_map.items():
        if col in df_chart.columns:
            if col in ['Actual Down Time', 'Disaster Downtime']:
                y_val = -df_chart[col].abs()
                text_val = df_chart[col].apply(lambda x: f"-{abs(x):,.2f}" if abs(x) > 0.01 else "")
            else:
                y_val = df_chart[col]
                text_val = df_chart[col].apply(lambda x: f"{x:,.2f}" if abs(x) > 0.01 else "")

            fig.add_trace(go.Bar(
                x=[df_chart['Display_Date'], df_chart['Shift_Group']],
                y=y_val,
                name=label_map.get(col, col),
                marker_color=color,
                text=text_val,
                textposition='outside'
            ))

    fig.update_layout(
        barmode='group',
        xaxis_title="Dates and work shifts.",
        yaxis_title="TIME (HR.)",
        hovermode="x unified",
        legend_title_text="variables",
        yaxis=dict(zeroline=True, zerolinewidth=2.5, zerolinecolor='#444444')
    )
    return fig


def generate_single_bar_chart(df_chart, time_mode):
    """
    Stacked Bar Chart: NOT -> Disaster Downtime -> (Loss Time or Overtime at top)
    Loss Time and Overtime are mutually exclusive per bar.
    They are rendered using explicit base = NOT + Disaster Downtime so they always
    appear at the top of the stack regardless of Plotly stacking behaviour.
    """
    if df_chart is None or df_chart.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig = go.Figure()
    x_axis_data = [df_chart['Display_Date'], df_chart['Shift_Group']]

    # layer 1 (ล่างสุด): NOT
    not_vals = pd.Series([0.0] * len(df_chart))
    if 'NOT' in df_chart.columns:
        y_not = df_chart['NOT'].apply(lambda x: x if x >= 0.02 else 0.0)
        not_vals = y_not
        fig.add_trace(go.Bar(
            x=x_axis_data, y=y_not, name='NOT',
            marker_color='#2ecc71',
            text=y_not.apply(lambda x: f"{x:,.2f}" if x >= 0.02 else ""),
            textposition='inside'
        ))

    # layer 2: Disaster Downtime
    disaster_vals = pd.Series([0.0] * len(df_chart))
    if 'Disaster Downtime' in df_chart.columns:
        y_disaster = df_chart['Disaster Downtime'].apply(lambda x: -x if -x >= 0.02 else 0.0)
        disaster_vals = y_disaster
        fig.add_trace(go.Bar(
            x=x_axis_data, y=y_disaster, name='Disaster Downtime',
            marker_color='#3498db',
            text=y_disaster.apply(lambda x: f"{x:,.2f}" if x >= 0.02 else ""),
            textposition='inside'
        ))

    # layer 3-4 (บนสุด): Loss Time / Overtime
    # สองอันนี้ไม่มีทางมีค่าพร้อมกัน (อีกตัวจะเป็น 0.0 เสมอ)
    # เพราะ barmode='stack' Plotly มันสแตกตามลำดับ add_trace ให้เอง
    # ตัวไหนไม่ใช่ 0 ก็จะลอยไปอยู่บนสุดของ NOT + Disaster Downtime — ไม่ต้องกำหนด base= เอง
    if 'Actual Down Time' in df_chart.columns and 'Disaster Downtime' in df_chart.columns:
        # diff = Actual Down Time + Disaster Downtime
        # DDT is negative, so diff = ADT - |DDT|
        # diff < 0 → Loss Time = -diff ; diff > 0 → Overtime = diff
        diff = df_chart['Actual Down Time'] - df_chart['Disaster Downtime']

        loss_val     = diff.apply(lambda x: -x if x <= -0.02 else 0.0)
        overtime_val = diff.apply(lambda x:  x if x >=  0.02 else 0.0)

        # Loss Time — layer 3
        fig.add_trace(go.Bar(
            x=x_axis_data,
            y=loss_val,
            name='Loss Time',
            marker=dict(color='rgba(231, 76, 60, 0.55)',
                        pattern=dict(shape="/", solidity=0.8, fillmode="overlay", fgcolor="white")),
            text=loss_val.apply(lambda x: f"{x:,.2f}" if x >= 0.02 else ""),
            textposition="outside"
        ))

        # Overtime — layer 4 (บนสุด)
        fig.add_trace(go.Bar(
            x=x_axis_data,
            y=overtime_val,
            name='Overtime',
            marker=dict(color='rgba(155, 89, 182, 0.55)',
                        pattern=dict(shape="\\", solidity=0.8, fillmode="overlay", fgcolor="white")),
            text=overtime_val.apply(lambda x: f"{x:,.2f}" if x >= 0.02 else ""),
            textposition="outside"
        ))

    fig.update_layout(
        barmode='stack',
        title="The bar chart shows the proportions.",
        xaxis_title="Date and work shift",
        yaxis_title="TIME (HR.)",
        hovermode="x unified",
        legend_title_text="variables",
        legend=dict(traceorder='reversed')   # legend ให้อ่านบนลงล่างให้ตรงกับที่สแตกจริง
    )
    return fig

def generate_operator_compare_chart(df_chart):
    """
    สร้างกราฟแท่งเปรียบเทียบ IOT vs NOT ต่อ Operator รายบุคคล แบ่ง Subplot ตาม Shift A / Shift C
    รับ DataFrame ที่มีคอลัมน์: Employee, Shift_Group, IOT, NOT
    """
    if df_chart is None or df_chart.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    df_filtered = df_chart[~((df_chart['NOT'].abs() <= 0.001) & (df_chart['IOT'].abs() <= 0.001))].copy()

    if df_filtered.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ (ข้อมูลเป็น 0 ทั้งหมด)")

    shifts = ['Shift A', 'Shift C']
    fig = make_subplots(
        rows=1, cols=2,
        shared_yaxes=True,
        subplot_titles=shifts,
        horizontal_spacing=0.05
    )

    color_discrete_map = {
        'NOT': '#2ca02c',
        'IOT': '#ff7f0e'
    }

    has_data = False
    _legend_shown_op = {'NOT': False, 'IOT': False}
    for col_idx, shift_grp in enumerate(shifts, start=1):
        df_sub = df_filtered[df_filtered['Shift_Group'] == shift_grp]
        if df_sub.empty:
            continue

        has_data = True
        for metric, color in color_discrete_map.items():
            if metric in df_sub.columns:
                y_val = df_sub[metric]
                text_val = df_sub[metric].apply(lambda x: f"{x:,.2f}" if abs(x) > 0.01 else "")

                fig.add_trace(
                    go.Bar(
                        x=df_sub['Employee'],
                        y=y_val,
                        name=metric,
                        marker_color=color,
                        text=text_val,
                        textposition='outside',
                        showlegend=(not _legend_shown_op[metric])
                    ),
                    row=1, col=col_idx
                )
                _legend_shown_op[metric] = True

    if not has_data:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig.update_layout(
        barmode='group',
        title="Operator Metrics Comparison Classified by Shift Group",
        yaxis_title="TIME (HR.)",
        hovermode="x unified",
        legend_title_text="variables",
        yaxis=dict(zeroline=True, zerolinewidth=2.5, zerolinecolor='#444444'),
        height=500
    )
    fig.update_xaxes(type='category')
    fig.update_annotations(font_size=14)

    return fig


def generate_operator_overview_line_chart(df_chart):
    """
    สร้างกราฟเส้นแสดงแนวโน้ม IOT vs NOT รายวันของ Operator ทั้งหมด แบ่งตามกะ
    รับ DataFrame ที่มีคอลัมน์: Date, Shift_Group, IOT, NOT, Display_Date
    """
    if df_chart is None or df_chart.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig = go.Figure()

    metric_color_map = {'NOT': '#2ca02c', 'IOT': '#ff7f0e'}
    shift_dash_map = {'Shift A': 'solid', 'Shift C': 'dash'}

    has_any_trace = False
    for metric, color in metric_color_map.items():
        if metric not in df_chart.columns:
            continue
        for shift_grp, dash_style in shift_dash_map.items():
            sub_df = df_chart[df_chart['Shift_Group'] == shift_grp].sort_values('Date')
            if sub_df.empty:
                continue

            sub_df_clean = sub_df[sub_df[metric].abs() > 0.001]
            if sub_df_clean.empty:
                continue

            fig.add_trace(go.Scatter(
                x=sub_df_clean['Display_Date'],
                y=sub_df_clean[metric],
                mode='lines+markers',
                name=f"{metric} - {shift_grp}",
                line=dict(color=color, dash=dash_style, width=2.5),
                marker=dict(size=6),
                connectgaps=False
            ))
            has_any_trace = True

    if not has_any_trace:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig.update_layout(
        title="Operator Group Overview Trend (by Shift)",
        xaxis_title="Date",
        yaxis_title="TIME (HR.)",
        hovermode="x unified",
        legend_title_text="variables"
    )
    return fig


def generate_operator_setup_count_chart(df_task_count):
    """
    กราฟแท่งแสดงจำนวนแถว SETUP (ที่ Actual_Setup_Time >= 0) ต่อ Operator แต่ละคน
    แบ่งเป็น 2 Subplot แยกตาม Shift A และ Shift C
    รับ DataFrame ที่มีคอลัมน์: Employee, Shift_Group, Count
    """
    from plotly.subplots import make_subplots

    if df_task_count is None or df_task_count.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    df_task_count = df_task_count[df_task_count['Count'] > 0].copy()

    if df_task_count.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    shifts = ['Shift A', 'Shift C']
    shift_colors = {'Shift A': '#1f77b4', 'Shift C': '#ff7f0e'}

    fig = make_subplots(
        rows=1, cols=2,
        shared_yaxes=True,
        subplot_titles=shifts,
        horizontal_spacing=0.05
    )

    has_data = False
    for col_idx, shift_grp in enumerate(shifts, start=1):
        df_sub = df_task_count[df_task_count['Shift_Group'] == shift_grp].sort_values('Employee')
        if df_sub.empty:
            continue

        has_data = True
        fig.add_trace(
            go.Bar(
                x=df_sub['Employee'],
                y=df_sub['Count'],
                name=shift_grp,
                marker_color=shift_colors[shift_grp],
                text=df_sub['Count'].apply(lambda x: f"{int(x):,}"),
                textposition='outside',
                showlegend=True
            ),
            row=1, col=col_idx
        )

    if not has_data:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig.update_layout(
        title="SETUP Transaction Count per Operator Classified by Shift Group\n(Excluding rows with negative Actual Setup Time)",
        yaxis_title="Count (Rows)",
        hovermode="x unified",
        legend_title_text="Shift Group",
        yaxis=dict(zeroline=True, zerolinewidth=2.5, zerolinecolor='#444444'),
        height=500
    )
    fig.update_xaxes(type='category')
    fig.update_annotations(font_size=14)

    return fig


def generate_technician_compare_chart(df_chart):
    """
    สร้างกราฟแท่งเปรียบเทียบ IOT vs NOT ต่อช่างเทคนิครายบุคคล แบ่ง Subplot ตาม Shift A / Shift C
    (คล้าย generate_operator_compare_chart แต่ปรับลำดับสี IOT/NOT ให้ตรงกับที่ Tab 1 ใช้)
    รับ DataFrame ที่มีคอลัมน์: Employee, Shift_Group, IOT, NOT
    """
    import plotly.express as px
    from plotly.subplots import make_subplots
    import plotly.graph_objects as go

    if df_chart is None or df_chart.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    df_filtered = df_chart[~((df_chart['NOT'].abs() <= 0.001) & (df_chart['IOT'].abs() <= 0.001))].copy()

    if df_filtered.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ (ข้อมูลเป็น 0 ทั้งหมด)")

    shifts = ['Shift A', 'Shift C']
    fig = make_subplots(
        rows=1, cols=2,
        shared_yaxes=True,
        subplot_titles=shifts,
        horizontal_spacing=0.05
    )

    # IOT ใส่ก่อน เลยไปอยู่แถบซ้าย, NOT ใส่หลัง ไปอยู่แถบขวา
    color_discrete_map = {
        'IOT': '#ff7f0e',
        'NOT': '#2ca02c',
    }

    has_data = False
    _legend_shown = {'IOT': False, 'NOT': False}

    for col_idx, shift_grp in enumerate(shifts, start=1):
        df_sub = df_filtered[df_filtered['Shift_Group'] == shift_grp]
        if df_sub.empty:
            continue

        has_data = True
        x_col = df_sub['Display_Employee'] if 'Display_Employee' in df_sub.columns else df_sub['Employee']
        for metric, color in color_discrete_map.items():
            if metric in df_sub.columns:
                y_val = df_sub[metric]

                text_val = df_sub[metric].apply(lambda x: f"{x:,.2f}" if abs(x) > 0.01 else "")

                fig.add_trace(
                    go.Bar(
                        x=x_col,
                        y=y_val,
                        name=metric,
                        marker_color=color,
                        text=text_val,
                        textposition='outside',
                        showlegend=(not _legend_shown[metric])
                    ),
                    row=1, col=col_idx
                )
                _legend_shown[metric] = True

    if not has_data:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig.update_layout(
        barmode='group',
        title="Technician Metrics Comparison Classified by Shifts Group",
        yaxis_title="TIME (HR.)",
        hovermode="x unified",
        legend_title_text="variables",
        yaxis=dict(zeroline=True, zerolinewidth=2.5, zerolinecolor='#444444'),
        height=500
    )

    fig.update_xaxes(type='category')
    fig.update_annotations(font_size=14)

    return fig

def generate_technician_overview_line_chart(df_chart):
    """
    กราฟเส้นแสดงแนวโน้ม NOT vs IOT รายวันของช่างเทคนิคทั้งหมด แบ่งเส้นทึบ/เส้นประตามกะ
    รับ DataFrame ที่มีคอลัมน์: Date, Shift_Group, IOT, NOT, Display_Date
    """
    if df_chart is None or df_chart.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig = go.Figure()

    metric_color_map = {'NOT': '#2ca02c', 'IOT': '#ff7f0e'}
    shift_dash_map = {'Shift A': 'solid', 'Shift C': 'dash'}

    has_any_trace = False
    for metric, color in metric_color_map.items():
        if metric not in df_chart.columns:
            continue
        for shift_grp, dash_style in shift_dash_map.items():
            sub_df = df_chart[df_chart['Shift_Group'] == shift_grp].sort_values('Date')
            if sub_df.empty:
                continue

            sub_df_clean = sub_df[sub_df[metric].abs() > 0.001]

            if sub_df_clean.empty:
                continue

            fig.add_trace(go.Scatter(
                x=sub_df_clean['Display_Date'],
                y=sub_df_clean[metric],
                mode='lines+markers',
                name=f"{metric} - {shift_grp}",
                line=dict(color=color, dash=dash_style, width=2.5),
                marker=dict(size=6),
                connectgaps=False
            ))
            has_any_trace = True

    if not has_any_trace:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig.update_layout(
        title="Technician Group Overview Trend (by Shift)",
        xaxis_title="Date",
        yaxis_title="TIME (HR.)",
        hovermode="x unified",
        legend_title_text="variables"
    )
    return fig

def generate_technician_setup_count_chart(df_technicians):
    """
    กราฟแท่งแสดงจำนวนแถว (Row Count) ของประเภท SETUP ต่อช่างเทคนิคแต่ละคน
    แบ่งเป็น 2 Subplot แยกตาม Shift A และ Shift C
    """
    from plotly.subplots import make_subplots

    if df_technicians is None or df_technicians.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    setup_df = df_technicians[df_technicians['Type'] == 'SETUP'].copy()
    if setup_df.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    # นับแถวของพนักงานแต่ละคนแยกตาม Shift แล้วตัดค่าที่ไม่บวกทิ้ง
    count_df = (
        setup_df.groupby(['Employee', 'Shift_Group'])
        .size()
        .reset_index(name='Count')
    )
    count_df = count_df[count_df['Count'] > 0]

    if count_df.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    shifts = ['Shift A', 'Shift C']
    shift_colors = {'Shift A': '#1f77b4', 'Shift C': '#ff7f0e'}

    fig = make_subplots(
        rows=1, cols=2,
        shared_yaxes=True,
        subplot_titles=shifts,
        horizontal_spacing=0.05
    )

    has_data = False
    for col_idx, shift_grp in enumerate(shifts, start=1):
        df_sub = count_df[count_df['Shift_Group'] == shift_grp].sort_values('Employee')
        if df_sub.empty:
            continue

        has_data = True
        fig.add_trace(
            go.Bar(
                x=df_sub['Employee'],
                y=df_sub['Count'],
                name=shift_grp,
                marker_color=shift_colors[shift_grp],
                text=df_sub['Count'].apply(lambda x: f"{int(x):,}"),
                textposition='outside',
                showlegend=True
            ),
            row=1, col=col_idx
        )

    if not has_data:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig.update_layout(
        title="SETUP Transaction Count per Technician Classified by Shift Group",
        yaxis_title="Count (Rows)",
        hovermode="x unified",
        legend_title_text="Shift Group",
        yaxis=dict(zeroline=True, zerolinewidth=2.5, zerolinecolor='#444444'),
        height=500
    )
    fig.update_xaxes(type='category')
    fig.update_annotations(font_size=14)

    return fig

def generate_technician_task_count_chart(df_task_count):
    """
    กราฟแท่งแสดงจำนวนแถว SETUP ต่อช่างเทคนิคแต่ละคน แบ่งเป็น 2 Subplot แยกตาม Shift A และ Shift C
    รับ DataFrame ที่มีคอลัมน์: Employee, Shift_Group, Count
    """
    from plotly.subplots import make_subplots

    if df_task_count is None or df_task_count.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    # เอาแต่ค่าบวก กันเคสค่าติดลบหลุดมา
    df_task_count = df_task_count[df_task_count['Count'] > 0].copy()

    if df_task_count.empty:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    shifts = ['Shift A', 'Shift C']
    shift_colors = {'Shift A': '#1f77b4', 'Shift C': '#ff7f0e'}

    fig = make_subplots(
        rows=1, cols=2,
        shared_yaxes=True,
        subplot_titles=shifts,
        horizontal_spacing=0.05
    )

    has_data = False
    for col_idx, shift_grp in enumerate(shifts, start=1):
        df_sub = df_task_count[df_task_count['Shift_Group'] == shift_grp].sort_values('Employee')
        if df_sub.empty:
            continue

        has_data = True
        x_col = df_sub['Display_Employee'] if 'Display_Employee' in df_sub.columns else df_sub['Employee']
        fig.add_trace(
            go.Bar(
                x=x_col,
                y=df_sub['Count'],
                name=shift_grp,
                marker_color=shift_colors[shift_grp],
                text=df_sub['Count'].apply(lambda x: f"{int(x):,}"),
                textposition='outside',
                showlegend=True
            ),
            row=1, col=col_idx
        )

    if not has_data:
        return px.scatter(title="ไม่มีข้อมูลในการแสดงกราฟ")

    fig.update_layout(
        title="SETUP Transaction Count per Technician Classified by Shift Group",
        yaxis_title="Count (Rows)",
        hovermode="x unified",
        legend_title_text="Shift Group",
        yaxis=dict(zeroline=True, zerolinewidth=2.5, zerolinecolor='#444444'),
        height=500
    )
    fig.update_xaxes(type='category')
    fig.update_annotations(font_size=14)

    return fig
