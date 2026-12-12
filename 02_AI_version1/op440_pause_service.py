#!/usr/bin/env python3
"""ROS2 service operations restricted to the verified capture-only Gazebo world."""
import os,sys,json,subprocess,re,time,fcntl
from pathlib import Path
ROOT=Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')
MASTER='http://127.0.0.1:11397'
WORLD=str(ROOT/'stage8A2_dynamic_preflight322_X3.world')

def preflight(unpause=False):
    if any((os.environ.get(k)!=v for k,v in {'GAZEBO_MASTER_URI':MASTER,'ROS_DOMAIN_ID':'137','ROS_LOCALHOST_ONLY':'1'}.items())):
        raise RuntimeError('UNSAFE_ENVIRONMENT')
    s=json.loads((ROOT/'session.json').read_text(encoding='utf-8'))
    if s.get('world_path')!=WORLD or s.get('gazebo_master_uri')!=MASTER or s.get('ros_domain_id')!=137:
        raise RuntimeError('INVALID_ISOLATED_SESSION')
    pid=int(s['server_pid']); proc=Path('/proc')/str(pid)
    cmd=(proc/'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
    env=dict(x.split(b'=',1) for x in (proc/'environ').read_bytes().split(b'\0') if b'=' in x)
    if 'gzserver' not in cmd or WORLD not in cmd or env.get(b'GAZEBO_MASTER_URI')!=MASTER.encode() or env.get(b'ROS_DOMAIN_ID')!=b'137':
        raise RuntimeError('WRONG_GAZEBO_SERVER')
    if unpause:
        a=json.loads((ROOT/'op440_run_authorization.json').read_text(encoding='utf-8'))
        q=json.loads((ROOT/'op440_ready_to_unpause.json').read_text(encoding='utf-8'))
        if not (a.get('approved') is True and a.get('master')==MASTER and a.get('domain')==137 and a.get('integration')=='OP440_BOUNDED_CAPTURE' and a.get('mode') in ('LIDAR_ONLY','AI_WATCHDOG') and a.get('mode')==q.get('mode') and q.get('ready') is True and 0 <= time.monotonic()-float(q['time']) < 8):
            raise RuntimeError('UNPAUSE_NOT_AUTHORIZED')

def pause_status(target,timeout=4):
    p=subprocess.run(['gz','topic','-e','/gazebo/default/world_stats','-d',str(timeout)],text=True,capture_output=True,timeout=timeout+9)
    z=re.findall(r'\bpaused\s*:\s*(true|false|1|0)',p.stdout,re.I)
    return len(z)>=2 and all((s.lower() in ('true','1'))==target for s in z),len(z)

def main():
    if len(sys.argv)!=2 or sys.argv[1] not in ('pause','unpause'):
        print('USAGE: pause|unpause',flush=True);return 2
    action=sys.argv[1]
    try:
        preflight(action=='unpause')
        with (ROOT/'op440_pause.lock').open('a+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            import rclpy
            from std_srvs.srv import Empty
            rclpy.init()
            node=rclpy.create_node('op440_capture_service_'+str(os.getpid()))
            try:
                srv='/unpause_physics' if action=='unpause' else '/pause_physics'
                client=node.create_client(Empty,srv)
                if not client.wait_for_service(timeout_sec=5):raise RuntimeError('SERVICE_MISSING_'+srv)
                future=client.call_async(Empty.Request())
                rclpy.spin_until_future_complete(node,future,timeout_sec=9)
                if not future.done() or future.exception() is not None or future.result() is None:
                    raise RuntimeError('SERVICE_FAILURE_'+srv)
            finally:
                node.destroy_node();rclpy.shutdown()
            ok,n=pause_status(action=='pause',3)
            if not ok:raise RuntimeError('PAUSE_STATE_NOT_CONFIRMED_'+str(n))
            print('OP440_ISOLATED_SERVICE_'+action.upper()+': PASS PAUSE_SAMPLES: '+str(n),flush=True)
        return 0
    except BaseException as e:
        print('OP440_CAPTURE_SERVICE_ERROR:',type(e).__name__,str(e),flush=True)
        return 3
if __name__=='__main__':sys.exit(main())
