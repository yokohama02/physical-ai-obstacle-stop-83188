"""Independent capture-only process/heartbeat guardian; not started in OP395."""
import json,os,time,sys,subprocess
from pathlib import Path
ROOT=Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')

def preflight():
    if (os.environ.get('GAZEBO_MASTER_URI')!='http://127.0.0.1:11397' or
        os.environ.get('ROS_DOMAIN_ID')!='137' or os.environ.get('ROS_LOCALHOST_ONLY')!='1'):
        raise RuntimeError('NOT_CAPTURE_ISOLATED')
    marker=ROOT/'op440_run_authorization.json'
    if not marker.exists():raise RuntimeError('EXPLICIT_AUTH_REQUIRED')
    d=json.loads(marker.read_text())
    if not(d.get('approved') is True and d.get('domain')==137 and d.get('integration')=='OP440_BOUNDED_CAPTURE'):
        raise RuntimeError('BAD_AUTH')

def pause():
    helper=Path('/tmp/op440_pause_service.py')
    if not helper.is_file():return False
    for _ in range(2):
        try:
            result=subprocess.run([sys.executable,str(helper),'pause'],capture_output=True,text=True,timeout=12)
            if result.returncode==0 and 'ISOLATED_SERVICE_PAUSE: PASS' in result.stdout:return True
        except Exception:pass
    return False

def main():
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--op440-capture-only-authorized',action='store_true')
    if not p.parse_args().op440_capture_only_authorized:raise RuntimeError('EXPLICIT_FLAG_REQUIRED')
    preflight()
    (ROOT/'op440_guardian_ready.json').write_text(json.dumps({'pid':os.getpid(),'monotonic':time.monotonic()}))
    start=time.monotonic();reason=None
    while time.monotonic()-start<95:
        time.sleep(0.10)
        t=time.monotonic();data={}
        for prefix in ('ai','watchdog'):
            path=ROOT/('op440_'+prefix+'_heartbeat.json')
            if not path.exists():
                if t-start>4:reason='STOP_MISSING_'+prefix.upper()+'_HEARTBEAT'
                break
            try:
                h=json.loads(path.read_text());os.kill(int(h['pid']),0)
                if t-float(h['monotonic_s'])>1.2:reason='STOP_STALE_'+prefix.upper()+'_HEARTBEAT'
                data[prefix]=h
            except Exception:reason='STOP_INVALID_'+prefix.upper()+'_HEARTBEAT'
            if reason:break
        if reason:break
        if len(data)<2:continue
        a=data['ai'];w=data['watchdog']
        if w.get('fault_latched_local'):
            reason='STOP_WATCHDOG_FAULT_'+str(w.get('fault_reason'));break
        if a.get('ai_stop_latched_local') and a.get('motion_started'):
            if (w.get('last_output_mps')==0 and w.get('zero_since') is not None and
                t-float(w['zero_since'])>=1.0 and abs(w.get('speed_mps') or 0)<0.002):
                reason='AI_STOP_CONFIRMED';break
    if reason is None:reason='STOP_GUARDIAN_DEADLINE'
    ok=pause()
    (ROOT/'op440_guardian_result.json').write_text(json.dumps({'reason':reason,'pause_command_ok':ok},indent=2))
    print('OP440_GUARDIAN_REASON:',reason,'PAUSE:',ok,flush=True)
    return 0 if ok else 3
if __name__=='__main__':sys.exit(main())
