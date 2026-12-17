"""Use the bundled source script's Excel functions without importing Abaqus."""
import ast
from functools import lru_cache
import math
import os
from pathlib import Path
import zipfile
from xml.sax.saxutils import escape


FUNCTIONS = {
    '_xlsx_text', '_xlsx_number', '_xlsx_inline_cell', '_xlsx_number_cell',
    '_xlsx_sheet_name', '_xlsx_title', '_xlsx_series', '_curve_worksheet_xml',
    '_curve_chart_xml', '_xlsx_styles_xml', '_xlsx_drawing_xml', '_xlsx_write_text',
    '_write_curve_xlsx', 'export_curve_excel',
}
FILENAME = 'stiffness_FU_curve.xlsx'


@lru_cache(maxsize=1)
def source_functions():
    # Only these functions from our packaged snapshot are loaded; no Abaqus imports
    # or source application's command-line entry point are executed.
    source = Path(__file__).with_name('native') / 'legacy_post.py'
    tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
    functions = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS]
    if {node.name for node in functions} != FUNCTIONS or len(functions) != len(FUNCTIONS):
        raise ValueError('The source script Excel functions are missing or duplicated')
    namespace = {'math': math, 'os': os, 'zipfile': zipfile, 'escape': escape, 'text_type': str}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), 'exec'), namespace)
    return namespace


def export_curve_excel(result, directory):
    summary = result['summary']
    calculated = {
        'history_data': result['history_data'],
        'signed_stiffness': summary['signed_stiffness'],
        'intercept': summary['intercept'],
        'reaction_force_direction': summary.get('reaction_force_direction', 1.0),
    }
    return source_functions()['export_curve_excel'](
        'stiffness', str(directory), calculated, summary.get('force_output') or 'RF3')
