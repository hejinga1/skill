"""Full outputs are exercised offline; report ownership/media are checked without Office."""
import csv
import json
from pathlib import Path
import zipfile
from unittest.mock import patch

import pytest
from openpyxl import load_workbook
from stiffness_post.exports import export_item, export_summary
from stiffness_post.reporting import verify_ppt, generate_report, SubprocessProxy, ReportAbort
from stiffness_post.executor import ExecutionError
from stiffness_post.config import Config


def result():
    return {'summary': {'odb_name':'sample.odb','force_output':'RF3','signed_stiffness':18.0,'stiffness':18.0,
        'intercept':0.0,'r_squared':1.0,'cutoff_frequency_khz':3.0,'cutoff_frequency_hz':3000.0,'peak_is_fallback':True},
        'history_data':[(0.0,0.0,0.0,0.0,False),(1.0,1.0,18.0,18.0,True),(2.0,2.0,36.0,36.0,True)]}


def test_csv_excel_embedded_chart_svg_png_and_summary(tmp_path):
    value = result()
    stages = export_item(value,tmp_path)
    assert stages == {'csv':'passed','excel':'passed','curves':'passed'}
    workbook = load_workbook(tmp_path/'stiffness.xlsx')
    assert len(workbook['U3-RF3历史数据']._charts) == 1
    assert list(workbook['U3-RF3历史数据'].values)[2][0:4] == (1,1,18,18)
    assert (tmp_path/'force_displacement.svg').read_text().startswith('<svg')
    assert (tmp_path/'force_displacement.png').read_bytes().startswith(b'\x89PNG')
    export_summary([{'success':True,'result':value}],tmp_path)
    assert (tmp_path/'stiffness_summary.xlsx').is_file()


def test_report_requires_embedded_media_not_static_only(tmp_path):
    path = tmp_path/'report.pptx'
    from ppt_fixture import report
    report(path)
    assert verify_ppt(path,2,4)['embedded_animations'] == 2
    with pytest.raises(ValueError):
        verify_ppt(path,3,4)


def test_cancellation_cannot_trigger_legacy_office_fallback(tmp_path):
    proxy = SubprocessProxy(Config.load(tmp_path/'missing.toml'),tmp_path,lambda:True)
    with patch('stiffness_post.reporting.recover_office'):
        with pytest.raises(ReportAbort) as failed:
            proxy.run(['program'])
    assert failed.value.code == 'CANCELLED'


def test_guarded_scripts_only_quit_owned_office_instances():
    directory = Path(__file__).parents[1]/'src/stiffness_post/reports'
    for name in ('ppt_report_offline.ps1','ppt_report_media.ps1'):
        script = (directory/name).read_text(encoding='utf-8-sig')
        assert 'Assert-NoPowerPointSession' in script and 'Register-OwnedPowerPoint' in script
        assert 'if ($script:OwnedPptId -gt 0)' in script
    guard = (directory/'powerpoint_ownership.ps1').read_text()
    assert 'GetWindowThreadProcessId' in guard and 'ToFileTimeUtc' in guard
