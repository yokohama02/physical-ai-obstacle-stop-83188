#!/usr/bin/env python3
"""Capture-only bounded ROS2 Gazebo Classic run. Not a source replacement.
Not used until a separate, expressly authorized OP389. Fail shut.
"""
import os, sys, math, time, json, argparse, subprocess
from pathlib import Path

ROOT=Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')
MASTER='http://127.0.0.1:11397'
DOMAIN='137'
TOPIC_CMD='/tb3_compare/cmd_vel'
TOPIC_SCAN='/tb3_compare/scan'
TOPIC_ODOM='/tb3_compare/odom'
MAX_LINEAR=0.030
OBSTACLE_DISTANCE=1.05
MAX_SPEED=0.08
MAX_DISPLACEMENT=2.35
MAX_RUN_SECONDS=118.0
SENSOR_TIMEOUT=0.70
HEARTBEAT=ROOT/'op440w_lidar_controller_heartbeat.json'
EVENT_LOG=ROOT/'op440w_lidar_controller_events.jsonl'


def scan_decision(angle_min, angle_increment, range_min, range_max, ranges):
    vals=(angle_min,angle_increment,range_min,range_max)
    if not all(isinstance(x,(int,float)) and math.isfinite(x) for x in vals):
        return 'STOP_SCAN_METADATA', None
    if angle_increment==0 or range_min<0 or range_max<=range_min or not ranges:
        return 'STOP_SCAN_METADATA', None
    distances=[]
    for i,d in enumerate(ranges):
        a=angle_min+i*angle_increment
        a=math.atan2(math.sin(a),math.cos(a))
        if abs(a)<=math.radians(15):
            if isinstance(d,(int,float)) and math.isfinite(d) and range_min<=d<=range_max:
                distances.append(float(d))
    if not distances:
        return 'STOP_SCAN_NO_VALID_DISTANCE',None
    front=min(distances)
    return ('STOP_OBSTACLE', front) if front <=OBSTACLE_DISTANCE else ('CLEAR',front)


def odom_decision(x,y,speed):
    if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in (x,y,speed)):
        return 'STOP_INVALID_ODOM'
    if abs(speed)>MAX_SPEED:
        return 'STOP_OVERSPEED'
    return 'CLEAR'


def check_env():
    if os.environ.get('GAZEBO_MASTER_URI')!=MASTER:
        raise RuntimeError('WRONG_GAZEBO_MASTER')
    if os.environ.get('ROS_DOMAIN_ID')!=DOMAIN:
        raise RuntimeError('WRONG_ROS_DOMAIN')
    if os.environ.get('ROS_LOCALHOST_ONLY')!='1':
        raise RuntimeError('ROS_NOT_LOCAL_ONLY')
    session=json.loads((ROOT/'session.json').read_text())
    if session.get('gazebo_master_uri')!=MASTER or session.get('ros_domain_id')!=int(DOMAIN):
        raise RuntimeError('INVALID_CAPTURE_SESSION')
    marker=ROOT/'op440_run_authorization.json'
    if not marker.is_file():
        raise RuntimeError('EXPLICIT_ISOLATED_RUN_AUTHORIZATION_REQUIRED')
    data=json.loads(marker.read_text())
    if not (data.get('approved') is True and data.get('master')==MASTER
            and data.get('domain')==int(DOMAIN) and data.get('max_run_seconds')==MAX_RUN_SECONDS):
        raise RuntimeError('INVALID_ISOLATED_RUN_AUTHORIZATION')


def pause_world():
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

def save_event(obj):
    try:
        with EVENT_LOG.open('a',encoding='utf-8') as f:
            f.write(json.dumps(obj,ensure_ascii=False)+'\n')
    except Exception:
        pass


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--op393-authorize-isolated-run',action='store_true')
    args=parser.parse_args()
    if not args.op393_authorize_isolated_run:
        raise RuntimeError('EXPLICIT_RUN_FLAG_REQUIRED')
    check_env()
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import QoSProfile, ReliabilityPolicy
    from sensor_msgs.msg import LaserScan
    from nav_msgs.msg import Odometry
    from geometry_msgs.msg import Twist

    class SafeCapture(Node):
        def __init__(self):
            super().__init__('pai_op440w_lidar_capture_only_controller')
            self.pub=self.create_publisher(Twist,TOPIC_CMD,10)
            self.scan_sub=self.create_subscription(LaserScan,TOPIC_SCAN,self.on_scan,
                QoSProfile(depth=10,reliability=ReliabilityPolicy.BEST_EFFORT))
            self.odom_sub=self.create_subscription(Odometry,TOPIC_ODOM,self.on_odom,10)
            self.scan_time=None
            self.odom_time=None
            self.front=None
            self.trigger_front_m=None
            self.front_decision='STOP_NO_SCAN'
            self.odom_decision='STOP_NO_ODOM'
            self.position=None
            self.start_position=None
            self.speed=None
            self.last_move=False
            self.active_motion=False
            self.move_started_at=None
            self.first_clear_at=None
            self.stop_reason=None
            self.stop_time=None
            self.max_observed_speed=0.0
            self.max_displacement=0.0
            self.t0=time.monotonic()
            self._last_heartbeat=0
        def on_scan(self,msg):
            self.scan_time=time.monotonic()
            self.front_decision,self.front=scan_decision(msg.angle_min,msg.angle_increment,
                    msg.range_min,msg.range_max,msg.ranges)
            if self.front_decision!='CLEAR' and self.active_motion:
                if self.front_decision=='STOP_OBSTACLE' and self.trigger_front_m is None:
                    self.trigger_front_m=self.front
                self.stop_reason=self.front_decision
        def on_odom(self,msg):
            self.odom_time=time.monotonic()
            x=msg.pose.pose.position.x
            y=msg.pose.pose.position.y
            speed=msg.twist.twist.linear.x
            self.odom_decision=odom_decision(x,y,speed)
            if self.odom_decision=='CLEAR':
                self.position=(x,y)
                self.speed=speed
                self.max_observed_speed=max(self.max_observed_speed,abs(speed))
                if self.start_position is None:self.start_position=(x,y)
                self.max_displacement=max(self.max_displacement,
                    math.hypot(x-self.start_position[0],y-self.start_position[1]))
                if self.max_displacement>MAX_DISPLACEMENT:
                    self.stop_reason='STOP_MAX_DISPLACEMENT'
            else:
                self.stop_reason=self.odom_decision
        def send(self,velocity):
            m=Twist()
            m.linear.x=float(velocity)
            self.pub.publish(m)
        def heartbeat(self):
            now=time.monotonic()
            if now-self._last_heartbeat<0.17:return
            self._last_heartbeat=now
            obj={'monotonic_s':now,'pid':os.getpid(),'elapsed_s':now-self.t0,
                 'stop_reason':self.stop_reason,'front_m':self.front,
                 'moved_m':self.max_displacement,'has_motion':self.active_motion}
            temp=HEARTBEAT.with_suffix('.tmp')
            temp.write_text(json.dumps(obj),encoding='utf-8')
            os.replace(temp,HEARTBEAT)
        def guard(self):
            now=time.monotonic()
            if self.stop_reason:return self.stop_reason
            if now-self.t0>MAX_RUN_SECONDS:return 'STOP_WALL_DEADLINE'
            if not (ROOT/'op440w_lidar_go.flag').is_file():return 'WAIT_FOR_GO'
            if self.scan_time is None or self.odom_time is None:
                return 'WAIT_FOR_SENSORS' if now-self.t0<6.0 else 'STOP_SENSOR_START_TIMEOUT'
            if now-self.scan_time>SENSOR_TIMEOUT:return 'STOP_SCAN_TIMEOUT'
            if now-self.odom_time>SENSOR_TIMEOUT:return 'STOP_ODOM_TIMEOUT'
            if self.front_decision!='CLEAR':return self.front_decision
            if self.odom_decision!='CLEAR':return self.odom_decision
            if self.max_displacement>MAX_DISPLACEMENT:return 'STOP_MAX_DISPLACEMENT'
            if self.pub.get_subscription_count()!=1:return 'STOP_COMMAND_SUBSCRIBER_COUNT'
            if self.front is not None and self.front>3.3:return 'STOP_UNEXPECTED_INITIAL_RANGE'
            if not self.active_motion and self.front is not None and not (3.00<=self.front<=3.30):return 'STOP_INITIAL_RANGE_NOT_X34'
            return 'CLEAR'

    rclpy.init()
    node=SafeCapture()
    try:
        ready=ROOT/'op440w_lidar_controller_ready.json'
        ready.write_text(json.dumps({'pid':os.getpid(),'ready_monotonic':time.monotonic(),
              'master':MASTER,'domain':DOMAIN}),encoding='utf-8')
        save_event({'event':'READY','time':time.monotonic()})
        # OP389 supervisor unpauses only after independent guardian and recording are ready.
        while True:
            rclpy.spin_once(node,timeout_sec=0.04)
            node.heartbeat()
            reason=node.guard()
            if reason in ('WAIT_FOR_SENSORS','WAIT_FOR_GO'):
                node.send(0.0)
                continue
            if reason!='CLEAR':
                node.stop_reason=reason
                if reason=='STOP_OBSTACLE' and node.trigger_front_m is None:
                    node.trigger_front_m=node.front
                # Make the terminal STOP reason visible immediately, without changing
                # any running heartbeat limit. The guardian can independently pause.
                node._last_heartbeat=0.0
                node.heartbeat()
                save_event({'event':'STOP_REQUESTED','reason':reason,'trigger_front_m':node.trigger_front_m,'time':time.monotonic()})
                break
            node.send(MAX_LINEAR)
            if not node.active_motion:
                node.active_motion=True
                node.move_started_at=time.monotonic()
                save_event({'event':'MOTION_STARTED','front_m':node.front})
        # STOP: zero velocity redundantly, then forcibly pause the *isolated* world.
        for _ in range(20):
            node.send(0.0)
            rclpy.spin_once(node,timeout_sec=0.03)
        node.active_motion=False
        did_pause=pause_world()
        result={
           'reason':node.stop_reason,'world_pause_command_ok':did_pause,
           'max_speed_mps':node.max_observed_speed,
           'measured_displacement_m':node.max_displacement,
           'last_front_m':node.front,
           'trigger_front_m':node.trigger_front_m,
           'obstacle_stop':node.stop_reason=='STOP_OBSTACLE'
               and node.max_displacement>0.08 and did_pause,
           'run_wall_seconds':round(time.monotonic()-node.t0,2)
        }
        result_final=ROOT/'op440w_lidar_controller_result.json'
        result_tmp=ROOT/('op440w_controller_result_'+str(os.getpid())+'.tmp')
        result_tmp.write_text(json.dumps(result,indent=2),encoding='utf-8')
        os.replace(result_tmp,result_final)
        save_event({'event':'STOP','result':result})
        print('OP389_CONTROLLER_RESULT:',json.dumps(result),flush=True)
    finally:
        # Best effort shutdown. Independent guardian handles failure if controller exits.
        try:
            for _ in range(8):node.send(0.0)
        except Exception:pass
        pause_world()
        try:node.destroy_node()
        except Exception:pass
        rclpy.shutdown()

if __name__=='__main__':
    main()
