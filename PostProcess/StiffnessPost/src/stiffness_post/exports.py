"""Requested CSV/Excel outputs with preserved data and embedded charts."""
import csv
import html
import json
import math
from pathlib import Path

from .excel import CreateStiffnessXlsx
from .curve_excel import export_curve_excel
from .executor import digest


def curve_points(result):
    summary = result['summary']
    direction = float(summary.get('reaction_force_direction', 1.0))
    return [(float(row[1]), float(row[2]), direction * float(row[3]),
             float(summary['signed_stiffness']) * float(row[1]) + float(summary['intercept']) if row[4] else None)
            for row in result['history_data']]


def export_curve(result, directory):
    points = curve_points(result)
    xs = [row[0] for row in points]
    ys = [value for row in points for value in row[1:] if value is not None]
    if not xs or any(not math.isfinite(value) for value in xs + ys):
        raise ValueError('Curve data must be finite')
    low_x, high_x, low_y, high_y = min(xs), max(xs), min(ys), max(ys)
    span_x, span_y = max(high_x-low_x, 1e-12), max(high_y-low_y, 1e-12)
    def point(x, y):
        return (70 + 690 * (x-low_x) / span_x, 430 - 350 * (y-low_y) / span_y)
    colors = ('#2266bb', '#cc4422', '#228844')
    elements = ['<svg xmlns="http://www.w3.org/2000/svg" width="820" height="500" viewBox="0 0 820 500">',
                '<rect width="820" height="500" fill="white"/>', '<path d="M70 70V430H780" fill="none" stroke="black"/>',
                '<text x="340" y="485">U3 (mm)</text>', '<text x="10" y="35">Force (N): raw / filtered / signed fit</text>']
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (820,500), 'white'); draw = ImageDraw.Draw(image)
    draw.line((70,70,70,430,780,430), fill='black', width=2)
    draw.text((340,470),'U3 (mm)',fill='black')
    draw.text((10,30),'Force (N): raw / filtered / signed fit',fill='black')
    for index, color in enumerate(colors, 1):
        line = [point(row[0],row[index]) for row in points if row[index] is not None]
        if not line:
            continue
        coordinates = ' '.join('%.5f,%.5f' % value for value in line)
        elements.append('<polyline points="%s" stroke="%s" fill="none"/>' % (coordinates,color))
        if len(line) >= 2:
            draw.line(line,fill=color,width=2)
    elements.append('</svg>')
    (directory/'force_displacement.svg').write_text('\n'.join(elements),encoding='utf-8')
    image.save(directory/'force_displacement.png')


def export_item(result, directory):
    directory = Path(directory)
    stages = {}
    result['artifact_sha256'] = {}
    try:
        with (directory/'history.csv').open('w',encoding='utf-8-sig',newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['time_ms','u3_mm','raw_force_n','filtered_force_n','in_fit_range','signed_fit_n'])
            points = curve_points(result)
            for row, point in zip(result['history_data'], points):
                writer.writerow([row[0], row[1], row[2], point[2], row[4], point[3] if point[3] is not None else ''])
        result['artifact_sha256']['history.csv'] = digest(directory/'history.csv')
        stages['csv'] = 'passed'
    except Exception:
        stages['csv'] = 'failed'
    try:
        summary = result['summary']
        summary['curve_excel_file'] = export_curve_excel(result, directory)
        result['artifact_sha256']['stiffness_FU_curve.xlsx'] = digest(directory/'stiffness_FU_curve.xlsx')
        summary.update(curve_export_status='success', curve_export_error='')
        stages['curve_excel'] = 'passed'
    except Exception as exc:
        result['summary'].update(curve_excel_file='', curve_export_status='failed', curve_export_error=str(exc))
        stages['curve_excel'] = 'failed'
    try:
        CreateStiffnessXlsx(str(directory/'stiffness.xlsx')).save(result)
        result['artifact_sha256']['stiffness.xlsx'] = digest(directory/'stiffness.xlsx')
        stages['excel'] = 'passed'
    except Exception:
        stages['excel'] = 'failed'
    return stages


def export_summary(items, directory):
    target = Path(directory)/'stiffness_summary.xlsx'
    CreateStiffnessXlsx.save_summary(str(target), items)
    return digest(target)
