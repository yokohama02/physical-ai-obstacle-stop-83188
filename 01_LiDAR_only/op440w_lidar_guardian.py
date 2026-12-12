#!/usr/bin/env python3
"""Independent wall-clock fail-safe for OP389; not launched in OP388."""
import os,sys,time,json,subprocess,re
from pathlib import Path
ROOT=Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')
MASTER='http://127.0.0.1:11397'
DOMAIN='137'
MAX_WALL=138.0
POSTSTOP_RESULT_TIMEOUT=30.0 # STOP already asserted and physics independently paused
HEARTBEAT=ROOT/'op440w_lidar_controller_heartbeat.json'

def pause():
    import fcntl
    with (ROOT/'op440w_lidar_pause.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for attempt in range(2):
            try:
                p=subprocess.run(['python3','/tmp/op440_pause_service.py','pause'],
                     env=os.environ.copy(),capture_output=True,text=True,timeout=18)
                if p.returncode==0:return True
            except Exception:pass
        return False

def validate_final_result(completed):
    """Only a controller-confirmed obstacle STOP with real trigger evidence passes."""
    return (completed.get('reason')=='STOP_OBSTACLE' and
            completed.get('obstacle_stop') is True and
            completed.get('world_pause_command_ok') is True and
            isinstance(completed.get('trigger_front_m'),(float,int)) and
            0.0<float(completed['trigger_front_m'])<=1.05)

def poststop_wait_timed_out(seconds):
    # This wait occurs AFTER the independent pause succeeds; no motion permit.
    return seconds>POSTSTOP_RESULT_TIMEOUT

def verify_paused():
    # Read-only double-sample confirmation of Gazebo physics pause.
    try:
        p=subprocess.run(['gz','topic','-e','/gazebo/default/world_stats','-d','2'],
             env=os.environ.copy(),capture_output=True,text=True,timeout=12)
        vals=re.findall(r'\bpaused\s*:\s*(true|false|0|1)\b',p.stdout,re.I)
        return (p.returncode==0 and len(vals)>=2 and
                all(v.lower() in ('true','1') for v in vals))
    except Exception:
        return False

def main():
    assert os.environ.get('GAZEBO_MASTER_URI')==MASTER
    assert os.environ.get('ROS_DOMAIN_ID')==DOMAIN
    sess=json.loads((ROOT/'session.json').read_text())
    assert sess['server_pid']>0 and sess['gazebo_master_uri']==MASTER
    assert 'gzserver' in Path('/proc/'+str(sess['server_pid'])+'/cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
    assert (ROOT/'op440_run_authorization.json').is_file()
    marker=ROOT/'op440w_lidar_guardian_ready.json'
    marker.write_text(json.dumps({'pid':os.getpid(),'time':time.monotonic()}),encoding='utf-8')
    start=time.monotonic()
    last_heartbeat_age_allowed=2.5 # start grace; normal heartbeat expected every 0.17s
    reason=None
    terminal_seen_at=None
    terminal_pause_verified=False
    while time.monotonic()-start<MAX_WALL:
        time.sleep(0.1)
        # Independently stop on any fault. Completion is accepted only for
        # a genuinely written STOP_OBSTACLE result with Gazebo pause proof.
        result_path=ROOT/'op440w_lidar_controller_result.json'
        if result_path.is_file():
            try:
                completed=json.loads(result_path.read_text())
                if validate_final_result(completed):
                    reason='CONTROLLER_RESULT_VERIFIED_STOP_OBSTACLE'
                else:
                    reason='CONTROLLER_RESULT_NOT_VALID_STOP'
            except (OSError,ValueError,TypeError):
                reason='CONTROLLER_RESULT_INVALID'
            break
        # Independently stop the world when controller dies, heartbeat stalls, or sim exceeds duration.
        if HEARTBEAT.exists():
            try:
                hb=json.loads(HEARTBEAT.read_text())
                if hb.get('stop_reason')=='STOP_OBSTACLE':
                    if terminal_seen_at is None:
                        terminal_seen_at=time.monotonic()
                        terminal_pause_verified=pause()
                        if not terminal_pause_verified:
                            reason='TERMINAL_PAUSE_FAILURE';break
                    if poststop_wait_timed_out(time.monotonic()-terminal_seen_at):
                        reason='CONTROLLER_RESULT_TIMEOUT_AFTER_STOP';break
                    continue
                if time.monotonic()-float(hb['monotonic_s'])>1.2:
                    reason='HEARTBEAT_STALE';break
                if hb.get('stop_reason'):
                    reason='CONTROLLER_STOP_'+str(hb['stop_reason']);break
                pid=int(hb.get('pid',-1))
                os.kill(pid,0)
            except Exception:
                reason='CONTROLLER_UNREACHABLE';break
        elif time.monotonic()-start>last_heartbeat_age_allowed:
            reason='NO_HEARTBEAT';break
        if (ROOT/'op440w_lidar_controller_result.json').exists():
            reason='CONTROLLER_COMPLETE';break
    if reason is None:reason='WALL_LIMIT_138S'
    # Do not contend for a second slow pause-service call if independently
    # paused at the terminal event. Verify physics is still paused instead.
    ok=(verify_paused() or pause()) if terminal_pause_verified else pause()
    (ROOT/'op440w_lidar_guardian_result.json').write_text(json.dumps({'reason':reason,'pause_command_ok':ok},indent=2))
    print('OP389_GUARDIAN:',reason,'PAUSE:',ok,flush=True)
    return 0 if ok else 3

if __name__=='__main__':sys.exit(main())
