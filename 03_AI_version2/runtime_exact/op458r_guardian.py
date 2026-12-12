"""Independent simulator-only STOP Guardian. Never grants authority to GO.

Monitors the owner heartbeat with a bounded deadline. On STOP, stale owner,
invalid content, or overspeed it sends PAUSE and kills Gazebo if PAUSE fails.
"""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path('/tmp')
SESSION=os.environ.get('OP458R_SESSION','')
HEALTH=ROOT/'OP458R_guardian_health.json'
OWNER=ROOT/'OP458R_owner.json'
REPORT=ROOT/'OP458R_guardian_result.json'

def atomic_json(path,p):
    tmp=path.with_suffix('.pending')
    tmp.write_text(json.dumps(p,sort_keys=True)+'\n',encoding='utf-8')
    tmp.replace(path)

def status_reason(now,activated):
    try:
        d=json.loads(OWNER.read_text(encoding='utf-8'))
        stamp=float(d['stamp'])
        if d.get('session')!=SESSION:return 'STOP_OWNER_SESSION_INVALID'
        if not math.isfinite(stamp) or stamp>now or now-stamp>.50:
            return 'STOP_OWNER_STALE'
        if d.get('stop_reason'):return str(d['stop_reason'])
        if not isinstance(d.get('nonzero_sent'),int):return 'STOP_OWNER_REPORT_INVALID'
        if d.get('max_command_mps',0)>.0300001:return 'STOP_OWNER_OVERSPEED_REPORT'
        return None
    except Exception:
        return 'STOP_OWNER_HEARTBEAT_INVALID' if activated else None

def main():
    if (os.environ.get('OP458R_SIM_ONLY')!='1'
        or os.environ.get('ROS_LOCALHOST_ONLY')!='1'
        or len(SESSION)<20 or not os.path.exists('/.dockerenv')):
        raise RuntimeError('GUARDIAN_ISOLATION_INVALID')
    report={'session':SESSION,'result':'SAFE_ABORT','stop_reason':None,'pause_command_exit':None,
            'role':'SIMULATION_ONLY_STOP','production_auth':'NOT_VERIFIED'}
    activated=False
    start=time.monotonic()
    try:
        while time.monotonic()-start<75:
            now=time.monotonic()
            atomic_json(HEALTH,{'session':SESSION,'stamp':now,'state':'MONITORING'})
            if OWNER.exists():activated=True
            reason=status_reason(now,activated)
            if reason:
                report['stop_reason']=reason
                break
            if not activated and now-start>5:
                report['stop_reason']='STOP_NO_WATCHDOG_START'
                break
            time.sleep(.08)
        if report['stop_reason'] is None:
            report['stop_reason']='STOP_GUARDIAN_RUN_LIMIT'
        r=subprocess.run(['gz','world','-p','1'],capture_output=True,text=True,timeout=8)
        report['pause_command_exit']=r.returncode
        report['pause_diagnostic']=(r.stdout+' '+r.stderr)[-500:]
        verified=False
        if r.returncode==0:
            import re
            for _ in range(3):
                try:
                    q=subprocess.run(['gz','topic','-e','/gazebo/default/world_stats','-d','2'],
                                     capture_output=True,text=True,timeout=12)
                    matches=re.findall(r'\bpaused\s*:\s*(true|false|0|1)\b',q.stdout,re.I)
                    if q.returncode==0 and matches and all(v.lower() in ('true','1') for v in matches):
                        verified=True
                        break
                except Exception:pass
        report['pause_verified']=verified
        if not verified:
            # Sim-only final containment: kill the sole isolated gzserver.
            subprocess.run(['pkill','-TERM','-x','gzserver'],capture_output=True,text=True,timeout=4)
            raise RuntimeError('PAUSE_NOT_CONFIRMED_GAZEBO_TERMINATED')
        report['result']='PASS_SIMULATED_GUARDIAN_PAUSE_REQUEST' 
    except Exception as ex:
        report['error']=type(ex).__name__+': '+str(ex)
    finally:
        atomic_json(REPORT,report)
        print('OP458R_GUARDIAN_STOP_REASON: '+str(report['stop_reason']),flush=True)
        print('OP458R_GUARDIAN_RESULT: '+report['result'],flush=True)
    return 0 if report['result']=='PASS_SIMULATED_GUARDIAN_PAUSE_REQUEST' else 3

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as ex:
        print('OP458R_GUARDIAN_SAFE_ABORT: '+type(ex).__name__+': '+str(ex),flush=True)
        sys.exit(3)
