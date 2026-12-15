"""Preserved Excel data/charts plus independent CSV, SVG and PNG curves."""
import csv
import html
import json
import math
from pathlib import Path

from .excel import CreateStiffnessXlsx


def curve_points(result):
    summary = result['summary']
    return [(float(row[1]), float(row[2]), float(row[3]),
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
    try:
        with (directory/'history.csv').open('w',encoding='utf-8-sig',newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['time_ms','u3_mm','raw_force_n','filtered_force_n','in_fit_range','signed_fit_n'])
            points = curve_points(result)
            for row, point in zip(result['history_data'], points):
                writer.writerow([*row, point[3] if point[3] is not None else ''])
        stages['csv'] = 'passed'
    except Exception:
        stages['csv'] = 'failed'
    try:
        CreateStiffnessXlsx(str(directory/'stiffness.xlsx')).save(result)
        stages['excel'] = 'passed'
    except Exception:
        stages['excel'] = 'failed'
    try:
        export_curve(result,directory)
        stages['curves'] = 'passed'
    except Exception:
        stages['curves'] = 'failed'
    return stages


def export_summary(items, directory):
    CreateStiffnessXlsx.save_summary(str(Path(directory)/'stiffness_summary.xlsx'), items)
