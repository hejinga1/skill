"""JSON CLI for independent stiffness post-processing."""
import argparse
import json
from pathlib import Path
import time

from .api import API, envelope
from .contracts import TOOLS


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--config')
    sub = parser.add_subparsers(dest='command',required=True)
    for name in ('runtime-info','tools'):
        sub.add_parser(name)
    call = sub.add_parser('call');call.add_argument('operation');call.add_argument('--json-file',required=True);call.add_argument('--wait',action='store_true')
    inspect = sub.add_parser('inspect');inspect.add_argument('--input',nargs='+',required=True);inspect.add_argument('--parameters',default='{}');inspect.add_argument('--wait',action='store_true')
    plan = sub.add_parser('plan');plan.add_argument('--inspection-job',required=True);plan.add_argument('--output-dir',required=True);plan.add_argument('--parameters',default='{}');plan.add_argument('--selections-file')
    for name in ('run','run-reports'):
        run = sub.add_parser(name);run.add_argument('--plan',required=True);run.add_argument('--confirmed',action='store_true');run.add_argument('--wait',action='store_true')
    report = sub.add_parser('plan-reports');report.add_argument('--source-job',required=True);report.add_argument('--output-dir',required=True)
    for name in ('status','result','log','cancel','recover'):
        item = sub.add_parser(name);item.add_argument('job_id')
        if name=='log':item.add_argument('--lines',type=int,default=100)
        if name=='recover':item.add_argument('--confirmed',action='store_true')
    args = parser.parse_args(argv)
    try:
        api = API(args.config)
        if args.command=='tools':
            result = envelope('tools',True,'ok',{'tools':TOOLS})
        else:
            command = args.command
            if command=='runtime-info': name,values='runtime_info',{}
            elif command=='call': name,values=args.operation,json.loads(Path(args.json_file).read_text(encoding='utf-8-sig'))
            elif command=='inspect': name,values='inspect_odb',{'input_files':args.input,'parameters':json.loads(args.parameters)}
            elif command=='plan':
                name,values='plan_analysis',{'inspection_job_id':args.inspection_job,'output_dir':args.output_dir,'parameters':json.loads(args.parameters)}
                if args.selections_file:values['selections']=json.loads(Path(args.selections_file).read_text(encoding='utf-8-sig'))
            elif command in {'run','run-reports'}:
                plan=json.loads(Path(args.plan).read_text(encoding='utf-8-sig'))
                plan=plan.get('data',plan).get('plan',plan.get('data',plan))
                name,values='run_analysis' if command=='run' else 'run_reports',{'plan':plan,'confirmed':args.confirmed}
            elif command=='plan-reports': name,values='plan_reports',{'source_job_id':args.source_job,'output_dir':args.output_dir}
            else:
                name={'status':'job_status','result':'job_result','log':'job_log','cancel':'cancel_job','recover':'recover_job'}[command]
                values={'job_id':args.job_id}
                if command=='log':values['lines']=args.lines
                if command=='recover':values['confirmed']=args.confirmed
            result=api.call(name,values)
            if getattr(args,'wait',False) and result['status']=='queued':
                identifier=result['data']['job_id']
                while True:
                    polled=api.call('job_result',{'job_id':identifier})
                    if not polled['success'] or polled['status'] in {'completed','partial','failed','cancelled','interrupted'}:
                        result=polled;break
                    time.sleep(.2)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
        if result.get('status') in {'partial','failed','cancelled','interrupted'}:return 1
        return 0 if result['success'] else 1
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print(json.dumps(envelope('cli',False,'failed',error={'message':str(exc)}),ensure_ascii=False))
        return 2


if __name__=='__main__':
    raise SystemExit(main())
