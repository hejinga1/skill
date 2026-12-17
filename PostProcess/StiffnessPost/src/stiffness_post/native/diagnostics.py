# -*- coding: utf-8 -*-
"""Read-only solver evidence; compatible with Abaqus Python 2 and 3."""
from __future__ import unicode_literals
import sys

try:
    text_type = unicode
except NameError:
    text_type = str
try:
    integer_types = (int, long)
except NameError:
    integer_types = (int,)


SUCCESS = ('JOB_STATUS_COMPLETED_SUCCESSFULLY', 'COMPLETED_SUCCESSFULLY')


class ODBValidationError(ValueError):
    code = 'ODB_VALIDATION_FAILED'


def _text(value):
    if isinstance(value, bytes):
        for encoding in ('utf-8', sys.getfilesystemencoding() or 'utf-8'):
            try:
                return value.decode(encoding)
            except UnicodeError:
                pass
        return value.decode('utf-8', 'replace')
    try:
        return text_type(value)
    except UnicodeError:
        return _text(str(value))


def _read(value, name, issues):
    try:
        return getattr(value, name, None)
    except Exception as exc:
        issues.append('Cannot read {}: {}'.format(name, _text(exc)))
        return None


def _messages(value, issues, name):
    if value is None:
        return None
    if isinstance(value, (text_type, bytes)):
        issues.append('{} is not a diagnostic message collection'.format(name))
        return None
    try:
        rows = list(value)
        result = []
        for row in rows:
            message = None
            for attribute in ('message', 'description', 'text'):
                message = _read(row, attribute, issues)
                if message is not None:
                    break
            result.append(_text(row if message is None else message))
        return result
    except Exception as exc:
        issues.append('Cannot read {}: {}'.format(name, _text(exc)))
        return None


def _count(value, messages, name, issues):
    if value is not None and (isinstance(value, bool) or not isinstance(value, integer_types) or value < 0):
        issues.append('{} is not a nonnegative integer'.format(name))
        return None
    if messages is None:
        return value
    return max(len(messages), value if value is not None else 0)


def inspect_odb_diagnostics(odb):
    issues = []
    diagnostics = _read(odb, 'diagnosticData', issues)
    job_status = _read(diagnostics, 'jobStatus', issues) if diagnostics is not None else None
    job_status = _text(job_status).strip().upper() if job_status is not None else 'UNKNOWN'
    errors = _messages(_read(diagnostics, 'analysisErrors', issues), issues, 'analysisErrors')
    warnings = _messages(_read(diagnostics, 'analysisWarnings', issues), issues, 'analysisWarnings')
    error_count = _count(_read(diagnostics, 'numberOfAnalysisErrors', issues), errors,
                         'numberOfAnalysisErrors', issues)
    warning_count = _count(_read(diagnostics, 'numberOfAnalysisWarnings', issues), warnings,
                           'numberOfAnalysisWarnings', issues)
    reasons = list(issues)
    if error_count is not None and error_count > 0:
        reasons.append('ODB contains {} analysis error(s)'.format(error_count))
    if any(word in job_status for word in ('ABORT', 'TERMINAT', 'FAIL', 'ERROR')):
        reasons.append('Solver did not complete successfully: ' + job_status)
    if reasons and (error_count is not None and error_count > 0 or any(
            word in job_status for word in ('ABORT', 'TERMINAT', 'FAIL', 'ERROR'))):
        status = 'failed'
    elif job_status in SUCCESS and error_count == 0 and not issues:
        status = 'passed'
    else:
        status = 'not_checked'
        if job_status not in SUCCESS:
            reasons.append('Solver completion is not verified: ' + job_status)
        if error_count is None:
            reasons.append('Analysis error count is unavailable')
    return {'schema_version': 1, 'status': status, 'job_status': job_status,
            'error_count': error_count, 'warning_count': warning_count,
            'analysis_errors': errors or [], 'analysis_warnings': warnings or [],
            'read_issues': issues, 'reasons': reasons, 'physical_result_verified': False}


def require_odb_validation(value):
    if (not isinstance(value, dict) or value.get('status') != 'passed'
            or value.get('job_status') not in SUCCESS
            or isinstance(value.get('error_count'), bool)
            or not isinstance(value.get('error_count'), integer_types)
            or value['error_count'] != 0
            or not isinstance(value.get('analysis_errors'), list) or value['analysis_errors']
            or value.get('read_issues')):
        reasons = value.get('reasons') if isinstance(value, dict) else None
        message = '; '.join(_text(reason) for reason in reasons) if isinstance(reasons, list) else ''
        raise ODBValidationError(message or 'Verified solver completion and zero analysis errors are required; inspect the ODB again')
    return value
