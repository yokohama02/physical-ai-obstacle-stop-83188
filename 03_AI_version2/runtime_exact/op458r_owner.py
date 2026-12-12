"""OP458R: simulator-only single-owner, maximum 0.030 m/s.

The owner is armed ONLY in a network-isolated disposable container, and ONLY
by a per-run nonce file from the runner after independent Guardian readiness.
No external velocity candidate, no physical robot and no automatic restart.
"""
import json
import math
import os
from pathlib import Path
import sys
import time

ROOT = Path('/tmp')
SESSION = os.environ.get('OP458R_SESSION', '')
HEARTBEAT = ROOT / 'OP458R_owner.json'
GUARDIAN = ROOT / 'OP458R_guardian_health.json'
ARM = ROOT / 'OP458R_arm.json'
MAX_LINEAR = 0.030


def atomic_json(path, payload):
    temporary = path.with_name(path.name + '.pending')
    temporary.write_text(json.dumps(payload, sort_keys=True) + '\n', encoding='utf-8')
    temporary.replace(path)


def healthy_guardian(now):
    try:
        d = json.loads(GUARDIAN.read_text(encoding='utf-8'))
        stamp = float(d['stamp'])
        return (d.get('session') == SESSION and d.get('state') == 'MONITORING'
                and math.isfinite(stamp) and 0 <= now - stamp < .35)
    except (OSError, ValueError, TypeError, KeyError):
        return False


def armed():
    try:
        d = json.loads(ARM.read_text(encoding='utf-8'))
        return d.get('session') == SESSION and d.get('permit') == 'GAZEBO_ONLY_0P03'
    except (OSError, ValueError, TypeError):
        return False


def isolated():
    wanted = {'OP458R_SIM_ONLY':'1', 'ROS_DOMAIN_ID':'42',
              'ROS_LOCALHOST_ONLY':'1', 'RMW_IMPLEMENTATION':'rmw_cyclonedds_cpp',
              'GAZEBO_MASTER_URI':'http://127.0.0.1:12419'}
    return (len(SESSION) >= 20 and all(os.environ.get(k) == v for k,v in wanted.items())
            and os.path.isfile('/.dockerenv'))


def main():
    if not isolated():
        raise RuntimeError('SIMULATION_ISOLATION_NOT_VERIFIED')
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import LaserScan
    from nav_msgs.msg import Odometry
    from geometry_msgs.msg import Twist
    from approach_risk import ApproachController, scan_front

    ai = ApproachController(model_path=ROOT/'approach_risk_model.npz')
    if ai.model_error:
        raise RuntimeError('REAL_MODEL_LOAD_FAILED')
    status = {'session':SESSION, 'stamp':time.monotonic(),
              'state':'STARTING','stop_reason':'', 'ai_decision':'WAIT_NO_SCAN',
              'scan_count':0,'odom_count':0,'nonzero_sent':0,'zero_sent':0,
              'max_command_mps':0.0,'first_motion_time':None,
              'last_front_m':None,'stop_trigger_front_m':None,
              'last_closing_mps':None,'last_p_stop':None,
              'first_odom_x':None,'last_odom_x':None,
              'independent_guardian_required':True}
    last = {'scan':None,'odom':None,'scan_distance':None,'odom_speed':None}
    def stop(reason):
        if not status['stop_reason']:
            status['stop_reason'] = str(reason)
            status['stop_trigger_front_m'] = last['scan_distance']
            status['state'] = 'STOP_LATCHED'
        send_zero()
        write_status()

    node = None
    publisher = None
    def write_status():
        status['stamp'] = time.monotonic()
        atomic_json(HEARTBEAT, status)

    def send_zero():
        if publisher is not None:
            publisher.publish(Twist())
            status['zero_sent'] += 1

    def on_scan(msg):
        now=time.monotonic()
        if status['stop_reason']: return
        try:
            val,dist=scan_front(msg.angle_min,msg.angle_increment,msg.range_min,msg.range_max,msg.ranges)
            if val.startswith('STOP_'):
                ai.observe(float('nan'),now,scan_status=val)
                stop(val)
                return
            if not isinstance(dist,(int,float)) or not math.isfinite(dist):
                stop('STOP_SCAN_INVALID')
                return
            last['scan']=now
            last['scan_distance']=float(dist)
            status['last_front_m']=float(dist)
            status['scan_count']+=1
            ai.observe(dist,now)
            decision=ai.evaluate(now)
            status['ai_decision']=decision['decision']
            status['last_closing_mps']=decision.get('closing_mps')
            status['last_p_stop']=decision.get('p_stop')
            if status['ai_decision'].startswith('STOP_'):
                stop(status['ai_decision'])
        except Exception:
            stop('STOP_SCAN_CALLBACK_ERROR')

    def on_odom(msg):
        now=time.monotonic()
        if status['stop_reason']: return
        try:
            speed=float(msg.twist.twist.linear.x)
            x=float(msg.pose.pose.position.x)
            if not all(math.isfinite(z) for z in (speed,x)) or abs(speed)>0.08:
                stop('STOP_ODOM_INVALID_OR_OVERSPEED')
                return
            last['odom']=now
            last['odom_speed']=speed
            status['odom_count']+=1
            if status['first_odom_x'] is None:status['first_odom_x']=x
            status['last_odom_x']=x
        except Exception:
            stop('STOP_ODOM_CALLBACK_ERROR')

    rclpy.init()
    try:
        node=Node('op458r_watchdog_output_owner',enable_rosout=False)
        publisher=node.create_publisher(Twist,'/tb3_compare/cmd_vel',10)
        scan_sub=node.create_subscription(LaserScan,'/tb3_compare/scan',on_scan,qos_profile_sensor_data)
        odom_sub=node.create_subscription(Odometry,'/tb3_compare/odom',on_odom,qos_profile_sensor_data)
        if not all((publisher,scan_sub,odom_sub)):
            raise RuntimeError('ROS_ENDPOINT_CREATION_FAILED')
        status['state']='READY_ZERO'
        write_status()
        begin=time.monotonic()
        next_command=begin
        last_graph=begin-2
        while time.monotonic()-begin<186:
            rclpy.spin_once(node,timeout_sec=.045)
            now=time.monotonic()
            if now<next_command:continue
            next_command=now+.10
            if status['stop_reason']:
                send_zero()
                write_status()
                continue
            # Continuous graph, age, scan and Guardian checks on every tick.
            if now-last_graph >= 0.85:
                pubs=node.get_publishers_info_by_topic('/tb3_compare/cmd_vel')
                subs=node.get_subscriptions_info_by_topic('/tb3_compare/cmd_vel')
                if len(pubs)!=1 or len(subs)<1:
                    stop('STOP_OUTPUT_GRAPH_CHANGED')
                last_graph=now
            if status['stop_reason']:continue
            if not healthy_guardian(now):
                # Before launch, stay zero-only. After arm, losing Guardian latches STOP.
                if armed():stop('STOP_GUARDIAN_STALE')
                else:send_zero();write_status()
                continue
            if not armed():
                send_zero();write_status()
                continue
            if now-begin>180:
                stop('STOP_MAX_RUNTIME')
                continue
            if last['scan'] is None or last['odom'] is None:
                if now-begin>8:stop('STOP_SENSOR_NOT_READY')
                else:send_zero();write_status()
                continue
            if now-last['scan']>.65 or now-last['odom']>.65:
                stop('STOP_SENSOR_STALE')
                continue
            if not math.isfinite(last['odom_speed']) or abs(last['odom_speed'])>.08:
                stop('STOP_ODOM_OVERSPEED')
                continue
            d=last['scan_distance']
            if d is None or not math.isfinite(d) or d<=1.05:
                stop('STOP_OBSTACLE')
                continue
            if status['ai_decision'].startswith('STOP_'):
                stop(status['ai_decision']);continue
            if status['ai_decision']!='GO_AI':
                send_zero();write_status()
                continue
            # The ONLY nonzero velocity publication site.
            message=Twist()
            message.linear.x=MAX_LINEAR
            if not (math.isfinite(message.linear.x) and 0.0<message.linear.x<=.030):
                stop('STOP_OUTPUT_LIMIT')
                continue
            publisher.publish(message)
            status['max_command_mps']=max(status['max_command_mps'],float(message.linear.x))
            status['nonzero_sent']+=1
            if status['first_motion_time'] is None:
                status['first_motion_time']=now
            status['state']='SIMULATED_MOVING'
            write_status()
        if not status['stop_reason']:stop('STOP_WATCHDOG_RUN_TIMEOUT')
        for _ in range(10):send_zero();time.sleep(.03)
        write_status()
        return 0
    finally:
        if publisher is not None:
            try:
                for _ in range(8):send_zero();time.sleep(.015)
                write_status()
            except Exception:pass
        if node is not None:node.destroy_node()
        rclpy.shutdown()

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as ex:
        print('OP458R_OWNER_SAFE_ABORT: '+type(ex).__name__+': '+str(ex),flush=True)
        sys.exit(3)
