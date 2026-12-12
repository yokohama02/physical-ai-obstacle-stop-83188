"""Single-run, network-isolated Gazebo-only OP458R safety gate and test.

No physical robot support. Initial PAUSE is mandatory. On any unexpected
failure pause Gazebo and terminate all processes, including the server.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
import time

ROOT=Path('/tmp')
WORLD=ROOT/'stage8A2_dynamic_preflight322.world'
WORLD_SHA='47fbfab92d5b8926801cdb174ffdd54fb63f13cbd87d08a7323772d74eb2acad'
REPORT=ROOT/'OP458R_Result.json'
LOG=ROOT/'OP458R_gzserver.log'
RECORD_ROOT=ROOT/'OP459AI_Record'


def call(args,timeout=12):
    return subprocess.run(args,capture_output=True,text=True,check=False,timeout=timeout)


def paused():
    try:
        p=call(['gz','topic','-e','/gazebo/default/world_stats','-d','2'],16)
        matches=re.findall(r'\bpaused\s*:\s*(true|false|0|1)\b',p.stdout,re.I)
        return p.returncode==0 and bool(matches) and all(s.lower() in ('true','1') for s in matches)
    except Exception:return False


def cmd_pause():
    try:return call(['gz','world','-p','1'],timeout=7).returncode==0
    except Exception:return False


def terminate(p):
    if p is None:return True
    if p.poll() is None:
        try:os.killpg(p.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            try:p.wait(timeout=3)
            except subprocess.TimeoutExpired:pass
    return p.poll() is not None


def read_json(filename):
    return json.loads((ROOT/filename).read_text(encoding='utf-8'))


def source_contract():
    s=(ROOT/'op458r_owner.py').read_text(encoding='utf-8')
    g=(ROOT/'op458r_guardian.py').read_text(encoding='utf-8')
    import ast
    tree=ast.parse(s)
    pub=[x for x in ast.walk(tree) if isinstance(x,ast.Call) and isinstance(x.func,ast.Attribute) and x.func.attr=='create_publisher']
    pub_calls=[x for x in ast.walk(tree) if isinstance(x,ast.Call) and isinstance(x.func,ast.Attribute) and x.func.attr=='publish']
    for p in ('op458r_runner.py','op458r_guardian.py','op458r_graph.py'):
        tree_other=ast.parse((ROOT/p).read_text(encoding='utf-8'))
        for x in ast.walk(tree_other):
            if isinstance(x,ast.Call) and isinstance(x.func,ast.Attribute) and x.func.attr in ('publish','create_publisher'):
                raise RuntimeError('UNEXPECTED_PUBLISH_API_IN_'+p)
    if len(pub)!=1 or len(pub_calls)!=2 or s.count('message.linear.x=MAX_LINEAR')!=1:
        # send_zero + only nonzero site
        raise RuntimeError('NOT_SINGLE_VELOCITY_PUBLISHER')
    if ('MAX_LINEAR = 0.030' not in s or '0.0<message.linear.x<=.030' not in s
        or 'if not healthy_guardian(now)' not in s or 'if not armed()' not in s):
        raise RuntimeError('SIMULATION_SPEED_OR_GATE_CONTRACT_FAILED')
    if "['gz','world','-p','1']" not in g or 'STOP_OWNER_STALE' not in g:
        raise RuntimeError('INDEPENDENT_GUARDIAN_CONTRACT_FAILED')


def offline_test():
    from approach_risk import ApproachController
    path=ROOT/'approach_risk_model.npz'
    model=ApproachController(model_path=path)
    if model.model_error:raise RuntimeError('AI_MODEL_LOAD_FAILED')
    origin=10.0
    saw_go=False
    stop_data=None
    for i in range(155):
        # Constant 1.8m first, then 0.03 m/s simulated closing.
        dist=1.8-max(0,i-10)*.2*.03
        t=origin+i*.20
        model.observe(dist,t)
        a=model.evaluate(t)
        if a['decision']=='GO_AI':saw_go=True
        if a['decision']=='STOP_AI_RISK':
            stop_data={'distance':dist,'closing_mps':a['closing_mps'],'p_stop':a['p_stop']}
            break
    if not (saw_go and stop_data and 1.05<stop_data['distance']<1.6):
        raise RuntimeError('ACTUAL_MODEL_OFFLINE_EARLY_STOP_FAILED')
    invalid=ApproachController(model_path=path)
    invalid.observe(float('nan'),10)
    if not invalid.evaluate(10)['decision'].startswith('STOP_'):
        raise RuntimeError('AI_INVALID_FAIL_CLOSED_FAILED')
    return stop_data


def main():
    report={'operation':'OP458R','result':'SAFE_ABORT','motion_release':'BLOCKED',
            'simulation_only':True,'production_auth':'NOT_VERIFIED',
            'nonzero_motion':'NOT_TESTED','guardian_moving_stop':'NOT_TESTED',
            'unpause_executed':False,'owner_cleaned':False,'guardian_cleaned':False,
            'gazebo_cleaned':False,'offline_preflight':False}
    server=owner=guardian=None
    handles=[]
    successfully_paused=False
    session=None
    try:
        wanted={'OP458R_SIM_ONLY':'1','ROS_DOMAIN_ID':'42','ROS_LOCALHOST_ONLY':'1',
                'RMW_IMPLEMENTATION':'rmw_cyclonedds_cpp',
                'GAZEBO_MASTER_URI':'http://127.0.0.1:12419'}
        if any(os.environ.get(k)!=v for k,v in wanted.items()) or not os.path.exists('/.dockerenv'):
            raise RuntimeError('ISOLATION_CONTRACT_FAILED')
        if hashlib.sha256(WORLD.read_bytes()).hexdigest()!=WORLD_SHA:
            raise RuntimeError('WORLD_HASH_MISMATCH')
        if '/opt/ros/humble' not in os.environ.get('AMENT_PREFIX_PATH',''):
            raise RuntimeError('ROS_HUMBLE_SETUP_MISSING')
        if 'obstacle_box' not in WORLD.read_text() or 'tb3_compare' not in WORLD.read_text():
            raise RuntimeError('SIMULATION_WORLD_MISMATCH')
        import xml.etree.ElementTree as ET
        root_xml=ET.fromstring(WORLD.read_bytes())
        obj=root_xml.find("world/model[@name='obstacle_box']")
        robot_xml=root_xml.find("world/model[@name='tb3_compare']")
        if obj is None or robot_xml is None or obj.findtext('pose')!='3.4 0 0 0 0 0' or obj.findtext('link/collision/geometry/box/size')!='0.3 0.5 0.5' or robot_xml.findtext('pose')!='0 0 0.05 0 0 0':
            raise RuntimeError('MATCHED_WORLD_GEOMETRY_FAILED')
        report['matched_scenario']={'obstacle_x_m':3.4,'obstacle_size_m':[0.3,0.5,0.5],'robot_initial_pose':'0 0 0.05 0 0 0','speed_command_cap_mps':0.03,'world_sha256':WORLD_SHA}
        print('OP459AI_MATCHED_OBSTACLE_AND_ROBOT_GEOMETRY: PASS',flush=True)
        source_contract()
        report['offline_model_stop']=offline_test()
        report['offline_preflight']=True
        print('OP458R_ACTUAL_TRAINED_AI_OFFLINE_EARLY_STOP: PASS',flush=True)
        print('OP458R_SINGLE_OUTPUT_GUARDIAN_SPEED_CONTRACT: PASS',flush=True)
        session='OP458R_SIM_'+secrets.token_hex(16)
        os.environ['OP458R_SESSION']=session
        report['session']=session
        gh=LOG.open('w',encoding='utf-8');handles.append(gh)
        server=subprocess.Popen(['gzserver','--verbose','-u','-r','--record_path',str(RECORD_ROOT),'--record_period','0.05',
                  '-s','libgazebo_ros_init.so',
                  '-s','libgazebo_ros_factory.so',str(WORLD)],
                  stdout=gh,stderr=subprocess.STDOUT,start_new_session=True)
        for _ in range(22):
            if server.poll() is not None:break
            if paused():successfully_paused=True;break
            time.sleep(.25)
        print('OP458R_GAZEBO_PAUSED_BEFORE_ARM: '+('PASS' if successfully_paused else 'BLOCKED'),flush=True)
        if not successfully_paused:raise RuntimeError('GAZEBO_INITIAL_PAUSE_FAILED')
        oh=(ROOT/'OP458R_owner.log').open('w',encoding='utf-8');handles.append(oh)
        owner=subprocess.Popen([sys.executable,'-B',str(ROOT/'op458r_owner.py')],
                  stdout=oh,stderr=subprocess.STDOUT,start_new_session=True)
        time.sleep(.6)
        if owner.poll() is not None:raise RuntimeError('OWNER_EXITED_BEFORE_GRAPH')
        graph=call([sys.executable,'-B',str(ROOT/'op458r_graph.py')],timeout=14)
        if graph.stdout:print(graph.stdout.strip(),flush=True)
        if graph.returncode!=0:raise RuntimeError('ROS_GRAPH_PREARM_BLOCKED')
        if not paused():raise RuntimeError('PAUSE_LOST_PREARM')
        gdh=(ROOT/'OP458R_guardian.log').open('w',encoding='utf-8');handles.append(gdh)
        guardian=subprocess.Popen([sys.executable,'-B',str(ROOT/'op458r_guardian.py')],
                  stdout=gdh,stderr=subprocess.STDOUT,start_new_session=True)
        healthy=False
        for _ in range(25):
            if guardian.poll() is not None or owner.poll() is not None:break
            try:
                g=read_json('OP458R_guardian_health.json')
                o=read_json('OP458R_owner.json')
                healthy=(g.get('session')==session and g.get('state')=='MONITORING'
                         and o.get('session')==session and o.get('state')=='READY_ZERO'
                         and o.get('nonzero_sent')==0 and o.get('zero_sent',0)>0
                         and time.monotonic()-float(g['stamp'])<.3)
            except Exception:healthy=False
            if healthy:break
            time.sleep(.16)
        print('OP458R_PREARM_OWNER_AND_GUARDIAN_HEALTH: '+('PASS' if healthy else 'BLOCKED'),flush=True)
        if not healthy:raise RuntimeError('PREARM_OWNER_OR_GUARDIAN_NOT_READY')
        if not paused() or owner.poll() is not None or guardian.poll() is not None:
            raise RuntimeError('PREARM_DISARMED_TOPOLOGY_FAILED')
        # This arm file is valid only inside the disposable, network-none container.
        (ROOT/'OP458R_arm.json').write_text(json.dumps({'session':session,'permit':'GAZEBO_ONLY_0P03'})+'\n')
        # User has explicitly approved Gazebo-only motion, max 0.030 m/s.
        unpause=call(['gz','world','-p','0'],timeout=9)
        if unpause.returncode!=0:raise RuntimeError('GAZEBO_UNPAUSE_FAILED')
        report['unpause_executed']=True
        print('OP458R_GAZEBO_SIMULATION_UNPAUSED_AFTER_GATES: PASS',flush=True)
        began=time.monotonic()
        state=None
        while time.monotonic()-began<210:
            if server.poll() is not None or owner.poll() is not None or guardian.poll() is not None:
                if guardian.poll() is not None:break
                raise RuntimeError('PROCESSES_ENDED_UNEXPECTEDLY')
            try:
                state=read_json('OP458R_owner.json')
                if state.get('session')!=session:raise RuntimeError('OWNER_SESSION_CHANGED')
                if state.get('max_command_mps',0)>.0300001:raise RuntimeError('SIM_SPEED_LIMIT_REPORTED')
                if state.get('stop_reason'):break
            except FileNotFoundError:pass
            time.sleep(.17)
        # Give the INDEPENDENT Guardian first opportunity to pause a MOVING world.
        # Runner PAUSE is strictly a fallback and makes the verdict SAFE_ABORT.
        guardian_completed=False
        if state and state.get('stop_reason'):
            try:
                guardian.wait(timeout=8)
                guardian_completed=True
            except subprocess.TimeoutExpired:
                guardian_completed=False
        if not guardian_completed:
            report['runner_fallback_pause']=cmd_pause()
            raise RuntimeError('GUARDIAN_DID_NOT_PAUSE_INDEPENDENTLY')
        guardian_report=read_json('OP458R_guardian_result.json')
        if (guardian_report.get('result')!='PASS_SIMULATED_GUARDIAN_PAUSE_REQUEST'
            or not guardian_report.get('pause_verified')):
            report['runner_fallback_pause']=cmd_pause()
            raise RuntimeError('GUARDIAN_INDEPENDENT_PAUSE_NOT_VERIFIED')
        report['paused_after']=paused()
        if not report['paused_after']:
            report['runner_fallback_pause']=cmd_pause()
            raise RuntimeError('PHYSICS_PAUSE_NOT_VERIFIED_AFTER_GUARDIAN')
        print('OP458R_INDEPENDENT_GUARDIAN_PAUSED_MOVING_GAZEBO: PASS',flush=True)
        if owner is not None and owner.poll() is None:time.sleep(.4)
        state=read_json('OP458R_owner.json')
        gd=read_json('OP458R_guardian_result.json')
        report['owner_state']=state
        report['guardian_state']=gd
        report['nonzero_motion']='PASS_SIMULATOR_COMMAND_ONLY' if state['nonzero_sent']>=10 else 'NOT_CONFIRMED'
        report['guardian_moving_stop']='PASS_PAUSE_REQUEST' if gd.get('result')=='PASS_SIMULATED_GUARDIAN_PAUSE_REQUEST' else 'NOT_CONFIRMED'
        front=state.get('stop_trigger_front_m')
        start_x=state.get('first_odom_x')
        end_x=state.get('last_odom_x')
        distance_m=(end_x-start_x) if isinstance(start_x,(float,int)) and isinstance(end_x,(float,int)) else None
        report['observed_odom_displacement_m']=distance_m
        print('OP458R_OWNER_AI_DECISION: '+str(state.get('ai_decision')),flush=True)
        print('OP458R_OWNER_STOP_REASON: '+str(state.get('stop_reason')),flush=True)
        print('OP458R_STOP_TRIGGER_FRONT_M: '+str(front),flush=True)
        print('OP458R_ODOM_DISPLACEMENT_M: '+str(distance_m),flush=True)
        good=(state.get('stop_reason')=='STOP_AI_RISK' and isinstance(front,(float,int))
              and 1.05<float(front)<1.65 and state.get('nonzero_sent',0)>=100
              and state.get('max_command_mps',1)<=.0300001
              and isinstance(distance_m,(float,int)) and distance_m>1.5
              and gd.get('result')=='PASS_SIMULATED_GUARDIAN_PAUSE_REQUEST'
              and gd.get('stop_reason')=='STOP_AI_RISK' and report['paused_after']
              and state.get('scan_count',0)>10 and state.get('odom_count',0)>10)
        if not good:raise RuntimeError('AI_EARLY_STOP_RUN_NOT_PROVEN')
        report['result']='PASS_SIMULATED_AI_EARLY_STOP'
    except Exception as ex:
        report['error']=type(ex).__name__+': '+str(ex)
        print('OP458R_SAFE_ABORT: '+report['error'],flush=True)
    finally:
        if server is not None and server.poll() is None:
            report['final_pause_requested']=cmd_pause()
            report['final_pause_observed']=paused()
        # Even when Gazebo PAUSE fails, terminate the isolated physics server.
        report['owner_cleaned']=terminate(owner)
        report['guardian_cleaned']=terminate(guardian)
        report['gazebo_cleaned']=terminate(server)
        for h in handles:h.close()
        if LOG.exists():report['gazebo_log_tail']=LOG.read_text(errors='replace')[-2000:]
        if not all(report[k] for k in ('owner_cleaned','guardian_cleaned','gazebo_cleaned')):
            report['result']='SAFE_ABORT'
        state_files=list(RECORD_ROOT.rglob('state.log')) if RECORD_ROOT.exists() else []
        report['state_log_count']=len(state_files)
        report['state_log_bytes']=[p.stat().st_size for p in state_files]
        header=b''
        if len(state_files)==1 and state_files[0].stat().st_size>4096:
            with state_files[0].open('rb') as f:
                header=f.read(4096)
        header_ok=b'<gazebo_log' in header and b'<header>' in header
        info_ok=False
        if header_ok:
            try:
                record_info=call(['gz','log','-i','-f',str(state_files[0])],timeout=18)
                report['recording_info_tail']=(record_info.stdout+record_info.stderr)[-1500:]
                report['recording_info_exit']=record_info.returncode
                info_ok=record_info.returncode==0
            except Exception as ex:
                report['recording_info_error']=type(ex).__name__+': '+str(ex)
        report['recording_verified']=bool(header_ok and info_ok)
        if not report['recording_verified']:
            report['result']='SAFE_ABORT'
        print('OP459AD_HEADLESS_STATE_RECORD: '+('PASS' if report['recording_verified'] else 'NOT_VERIFIED'),flush=True)
        REPORT.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        for key in ('owner_cleaned','guardian_cleaned','gazebo_cleaned'):
            print('OP458R_'+key.upper()+': '+('PASS' if report[key] else 'NOT_VERIFIED'),flush=True)
        print('OP458R_PRODUCTION_GUARDIAN_AUTH: NOT_VERIFIED',flush=True)
        print('OP458R_PHYSICAL_ROBOT_COMMAND: NEVER',flush=True)
        print('OP458R_FINAL: '+report['result'],flush=True)
    return 0 if report['result']=='PASS_SIMULATED_AI_EARLY_STOP' else 3

if __name__=='__main__':sys.exit(main())
