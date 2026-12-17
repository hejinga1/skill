import os
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment
from openpyxl.chart import ScatterChart, Reference, Series
from openpyxl.utils import get_column_letter

class CreateStiffnessXlsx:
    """将支反力刚度结果和 U3/RF3/CF3 历史数据写入工作簿。"""

    SUMMARY_FIELDS = [
        ("odb_name", "ODB文件"),
        ("step_name", "分析步"),
        ("history_region", "历史输出区域"),
        ("node_set", "测量节点集"),
        ("force_history_region", "支反力历史区域"),
        ("displacement_history_region", "位移历史区域"),
        ("force_output", "实际使用力分量"),
        ("force_node_set", "支反力节点集"),
        ("displacement_node_set", "位移节点集"),
        ("u3_range", "采用U3变化范围(mm)"),
        ("time_start", "历史起始时间"),
        ("time_end", "历史结束时间"),
        ("fit_start_force_n", "拟合起始值(N)"),
        ("fit_end_force_n", "拟合截至值(N)"),
        ("reaction_force_direction", "实际力分量受力方向系数"),
        ("fit_time_start", "刚度拟合起始时间"),
        ("fit_time_end", "刚度拟合终止时间"),
        ("fit_sample_count", "拟合点数"),
        ("stiffness", "曲线斜率绝对值(N/mm)"),
        ("signed_stiffness", "曲线斜率带符号(N/mm)"),
        ("intercept", "拟合区间截距(N)"),
        ("r_squared", "拟合区间R²"),
        ("cutoff_frequency_hz", "Butterworth截止频率(Hz)"),
        ("cracking_limit_force_n", "开裂极限力(N)"),
        ("cracking_peak_time", "开裂极限力时刻"),
        ("cracking_peak_displacement_mm", "开裂极限力对应位移(mm)"),
        ("peak_is_fallback", "峰值是否回退全程最大力"),
        ("peak_method", "原峰值判据"),
        ("cutoff_frequency_khz", "Butterworth截止频率(kHz)"),
        ("animation_file", "三杆弯动画"),
        ("reverse_animation_file", "三杆弯背面动画"),
        ("animation_frame_count", "动画帧数"),
        ("animation_status", "动画生成状态"),
        ("animation_error", "动画错误信息"),
        ("curve_excel_file", "F-U曲线工作簿"),
        ("curve_export_status", "F-U曲线导出状态"),
        ("curve_export_error", "F-U曲线导出错误"),
    ]

    def __init__(self, save_path):
        self.save_path = save_path

    @staticmethod
    def _style_header(ws, row=1):
        for cell in ws[row]:
            cell.font = Font(name='Arial', size=11, bold=True)
            cell.alignment = Alignment(horizontal='center', vertical='center')

    def save(self, result):
        summary = result.get("summary", {})
        history_data = result.get("history_data", [])

        wb = Workbook()
        ws = wb.active
        ws.title = "刚度结果"
        ws.append(["项目", "数值"])
        self._style_header(ws)
        for key, label in self.SUMMARY_FIELDS:
            ws.append([label, summary.get(key, "")])
        ws.column_dimensions['A'].width = 24
        ws.column_dimensions['B'].width = 34

        force_output = summary.get("force_output") or "RF3"
        data_ws = wb.create_sheet("U3-{}历史数据".format(force_output))
        data_ws.append([
            "时间", "U3(mm)", "原始{}(N)".format(force_output),
            "滤波{}(N)".format(force_output),
            "是否位于拟合区间", "拟合{}(N)".format(force_output),
        ])
        self._style_header(data_ws)
        slope = summary.get("signed_stiffness")
        intercept = summary.get("intercept")
        direction = summary.get("reaction_force_direction", 1.0)
        for item in history_data:
            (time_value, displacement, reaction_force, filtered_force,
             in_fit_range) = item
            fitted_force = ""
            if in_fit_range and slope is not None and intercept is not None:
                fitted_force = slope * displacement + intercept
            data_ws.append([
                time_value,
                displacement,
                reaction_force,
                direction * filtered_force,
                "是" if in_fit_range else "否",
                fitted_force,
            ])
        for column, width in zip("ABCDEF", [16, 18, 20, 20, 28, 24]):
            data_ws.column_dimensions[column].width = width
        data_ws.freeze_panes = "A2"
        if data_ws.max_row >= 2:
            chart = ScatterChart()
            chart.title = "U3-{}曲线".format(force_output)
            chart.style = 13
            chart.x_axis.title = "U3 (mm)"
            chart.y_axis.title = "{} (N)".format(force_output)
            chart.height = 10
            chart.width = 18
            x_values = Reference(
                data_ws,
                min_col=2,
                min_row=2,
                max_row=data_ws.max_row,
            )
            for column in (3, 4, 6):
                y_values = Reference(
                    data_ws,
                    min_col=column,
                    min_row=1,
                    max_row=data_ws.max_row,
                )
                series = Series(y_values, x_values, title_from_data=True)
                chart.series.append(series)
            data_ws.add_chart(chart, "H2")

        os.makedirs(os.path.dirname(self.save_path), exist_ok=True)
        wb.save(self.save_path)

    @classmethod
    def save_summary(cls, save_path, results):
        wb = Workbook()
        ws = wb.active
        ws.title = "刚度汇总"
        headers = [label for _, label in cls.SUMMARY_FIELDS] + ["状态", "错误信息"]
        ws.append(headers)
        cls._style_header(ws)

        for item in results:
            result = item.get("result", {})
            summary = result.get("summary", {})
            row = [summary.get(key, "") for key, _ in cls.SUMMARY_FIELDS]
            row.extend(["成功" if item.get("success") else "失败", item.get("error", "")])
            ws.append(row)

        for index in range(1, len(headers) + 1):
            ws.column_dimensions[get_column_letter(index)].width = 18
        ws.column_dimensions['A'].width = 28
        ws.column_dimensions['C'].width = 35
        ws.column_dimensions[get_column_letter(len(headers))].width = 45
        ws.freeze_panes = "A2"
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        wb.save(save_path)
