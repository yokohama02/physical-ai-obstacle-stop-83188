"""Independent capture-only fail-shut Watchdog. Stage7 original is never imported."""
import os,sys,json,time,math
from pathlib import Path
ROOT=Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')
PKG=ROOT/'op395_ai_watchdog';sys.path.insert(0,str(PKG))
from op395_logic import (scan_front,valid_twist,valid_odom,freshness,
  SCAN_TIMEOUT,ODOM_TIMEOUT,COMMAND_TIMEOUT,MAX_LINEAR)

def preflight():
    if (os.environ.get('GAZEBO_MASTER_URI')!='http://127.0.0.1:11397' or
        os.environ.get('ROS_DOMAIN_ID')!='137' or os.environ.get('ROS_LOCALHOST_ONLY')!='1'):
        raise RuntimeError('CAPTURE_ISOLATION_REQUIRED')
    auth=ROOT/'op440_run_authorization.json'
    if not auth.is_file():raise RuntimeError('EXPLICIT_OP440_AUTH_REQUIRED')
    a=json.loads(auth.read_text())
    if not(a.get('approved') is True and a.get('master')=='http://127.0.0.1:11397' and
           a.get('domain')==137 and a.get('integration')=='OP440_BOUNDED_CAPTURE'):
        raise RuntimeError('INVALID_CAPTURE_AUTH')

def atomic_json(name,obj):
    p=ROOT/name;t=p.with_suffix('.tmp');t.write_text(json.dumps(obj,allow_nan=False),encoding='utf-8');os.replace(t,p)

def main():
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('--op440-capture-only-authorized',action='store_true')
    if not ap.parse_args().op440_capture_only_authorized:raise RuntimeError('EXPLICIT_FLAG_REQUIRED')
    preflight()
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import QoSProfile,ReliabilityPolicy
    from sensor_msgs.msg import LaserScan
    from nav_msgs.msg import Odometry
    from geometry_msgs.msg import Twist
    class Watchdog(Node):
        def __init__(self):
            super().__init__('pai_op440_watchdog_capture_only')
            self.scan_time=None;self.odom_time=None;self.candidate_time=None
            self.scan_status='STOP_NO_SCAN';self.odom_status='STOP_NO_ODOM'
            self.candidate=None;self.front=None;self.vx=None
            self.fault_latched=False;self.fault_reason=None
            self.last_output=0.0;self.motion_seen=False;self.zero_since=None
            self.create_subscription(LaserScan,'/tb3_compare/scan',self.on_scan,
                QoSProfile(depth=10,reliability=ReliabilityPolicy.BEST_EFFORT))
            self.create_subscription(Odometry,'/tb3_compare/odom',self.on_odom,10)
            self.create_subscription(Twist,'/cmd_vel_candidate',self.on_candidate,10)
            self.pub=self.create_publisher(Twist,'/tb3_compare/cmd_vel',10)
            self.timer=self.create_timer(0.05,self.tick)
            self.t0=time.monotonic()
        def latch(self,reason):
            if not self.fault_latched:self.fault_reason=reason
            self.fault_latched=True
        def on_scan(self,msg):
            self.scan_time=time.monotonic()
            self.scan_status,self.front=scan_front(msg.angle_min,msg.angle_increment,msg.range_min,msg.range_max,msg.ranges)
            if self.scan_status!='ALLOW' and self.motion_seen:self.latch(self.scan_status)
        def on_odom(self,msg):
            self.odom_time=time.monotonic()
            p=msg.pose.pose.position
            self.vx=msg.twist.twist.linear.x
            self.odom_status=valid_odom(p.x,p.y,self.vx)
            if self.odom_status!='ALLOW':self.latch(self.odom_status)
        def on_candidate(self,msg):
            result=valid_twist(msg.linear.x,msg.linear.y,msg.linear.z,
                msg.angular.x,msg.angular.y,msg.angular.z)
            if result!='ALLOW':self.latch(result);return
            self.candidate=msg;self.candidate_time=time.monotonic()
        def tick(self):
            now=time.monotonic()
            out=Twist();status='WAIT_FOR_SENSORS'
            if self.fault_latched:status=self.fault_reason
            else:
                s=freshness(now,self.scan_time,SCAN_TIMEOUT,'STOP_NO_SCAN')
                o=freshness(now,self.odom_time,ODOM_TIMEOUT,'STOP_NO_ODOM')
                c=freshness(now,self.candidate_time,COMMAND_TIMEOUT,'STOP_NO_COMMAND')
                if s!='ALLOW':status=s
                elif o!='ALLOW':status=o
                elif self.scan_status!='ALLOW':status=self.scan_status
                elif self.odom_status!='ALLOW':status=self.odom_status
                elif c!='ALLOW':status=c
                elif self.candidate is None:status='STOP_NO_COMMAND'
                else:
                    out=self.candidate;status='ALLOW'
                if self.motion_seen and status!='ALLOW':self.latch(status)
                if now-self.t0>20 and status!='ALLOW' and not self.motion_seen:self.latch('STOP_START_TIMEOUT')
            if self.fault_latched:out=Twist();status=self.fault_reason
            if abs(out.linear.x)>0:self.motion_seen=True;self.zero_since=None
            elif self.motion_seen and self.zero_since is None:self.zero_since=now
            try:self.pub.publish(out)
            except Exception:self.latch('STOP_PUBLISH_ERROR');raise
            self.last_output=float(out.linear.x)
            atomic_json('op440_watchdog_heartbeat.json',{'monotonic_s':now,'pid':os.getpid(),
                'status':status,'fault_latched_local':self.fault_latched,'fault_reason':self.fault_reason,
                'speed_mps':self.vx,'front_m':self.front,'last_output_mps':self.last_output,
                'motion_seen':self.motion_seen,'zero_since':self.zero_since})
    rclpy.init();node=Watchdog()
    try:
        atomic_json('op440_watchdog_ready.json',{'pid':os.getpid(),'master':os.environ['GAZEBO_MASTER_URI']})
        rclpy.spin(node)
    finally:
        try:
            for _ in range(20):node.pub.publish(Twist())
        except Exception:pass
        node.destroy_node();rclpy.shutdown()
if __name__=='__main__':main()
