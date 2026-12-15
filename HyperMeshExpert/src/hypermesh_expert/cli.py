"""JSON CLI for the offline core and dry-run job kernel; no native execution."""
import argparse
import json
import sys

from .api import (api_command, break_lock, build_api_index, cancel_job, create_job,
                  inspect_job, resolve_job, run_job, runtime_info, search_api)
from .config import ConfigError

COMMANDS = ['runtime-info', 'build-api-index', 'search-api', 'api-command',
            'create-job', 'run-job', 'inspect-job', 'cancel-job', 'resolve-job', 'break-lock']


def main(argv=None):
    parser = argparse.ArgumentParser(prog='hypermesh-expert')
    parser.add_argument('--config', help='Explicit private TOML configuration')
    parser.add_argument('--spec', help='Job spec JSON for create-job')
    parser.add_argument('--job', help='Job id')
    parser.add_argument('--approval', help='Trusted-host approval JSON for run-job')
    parser.add_argument('--resume', action='store_true', help='Allow resuming failed/cancelled jobs')
    parser.add_argument('--decision', help='failed or cancelled, for resolve-job')
    parser.add_argument('--reason', help='Explicit reason for resolve-job/break-lock')
    parser.add_argument('--confirm', action='store_true', help='Confirm breaking a stale lock')
    parser.add_argument('command', choices=COMMANDS)
    parser.add_argument('argument', nargs='?', help='Query or command name')
    args = parser.parse_args(argv)

    def need(value, name):
        if not value:
            parser.error(args.command + ' requires --' + name)
        return value

    try:
        if args.command == 'runtime-info':
            result = runtime_info(args.config)
        elif args.command == 'build-api-index':
            result = build_api_index(args.config)
        elif args.command == 'search-api':
            result = search_api(need(args.argument, 'query'), args.config)
        elif args.command == 'api-command':
            result = api_command(need(args.argument, 'name'), args.config)
        elif args.command == 'create-job':
            result = create_job(need(args.spec, 'spec'), args.config)
        elif args.command == 'run-job':
            result = run_job(need(args.job, 'job'), approval_path=args.approval,
                             resume=args.resume, config_path=args.config)
        elif args.command == 'inspect-job':
            result = inspect_job(need(args.job, 'job'), args.config)
        elif args.command == 'cancel-job':
            result = cancel_job(need(args.job, 'job'), args.config)
        elif args.command == 'resolve-job':
            result = resolve_job(need(args.job, 'job'), need(args.decision, 'decision'),
                                 need(args.reason, 'reason'), args.config)
        else:
            result = break_lock(need(args.reason, 'reason'), confirm=args.confirm,
                                config_path=args.config)
    except ConfigError as exc:
        print(json.dumps({'success': False, 'status': 'invalid_configuration', 'error': str(exc),
                          'native_execution_allowed': False}), file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(json.dumps({'success': False, 'status': 'error', 'error': str(exc),
                          'native_execution_allowed': False}), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
