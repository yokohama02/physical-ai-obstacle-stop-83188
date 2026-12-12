"""New capture-only AI inference node, not the disabled Stage7 original."""
import os,json,math,time,sys
from pathlib import Path
ROOT=Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')
PKG=ROOT/'op395_ai_watchdog'
sys.path.insert(0,str(PKG))
from op395_logic import scan_front,ai_decision,SCAN_TIMEOUT

def preflight():
    if (os.environ.get('GAZEBO_MASTER_URI')!='http://127.0.0.1:11397' or
        os.environ.get('ROS_DOMAIN_ID')!='137' or
        os.environ.get('ROS_LOCALHOST_ONLY')!='1'):
        raise RuntimeError('CAPTURE_ISOLATION_REQUIRED')
    marker=ROOT/'op440_run_authorization.json'
    if not marker.is_file():raise RuntimeError('OP440_EXPLICIT_AUTHORIZATION_REQUIRED')
    a=json.loads(marker.read_text())
    if not (a.get('approved') is True and a.get('master')=='http://127.0.0.1:11397' and a.get('domain')==137 and a.get('integration')=='OP440_BOUNDED_CAPTURE'):
        raise RuntimeError('INVALID_OP440_AUTHORIZATION')

def atomic_json(filename,obj):
    p=ROOT/filename
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,allow_nan=False),encoding='utf-8')
    os.replace(tmp,p)

def main():
    import argparse
    ap=argparse.ArgumentParser(); ap.add_argument('--op440-capture-only-authorized',action='store_true')
    args=ap.parse_args()
    if not args.op440_capture_only_authorized:raise RuntimeError('EXPLICIT_FLAG_REQUIRED')
    preflight()
    import numpy as np
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import QoSProfile,ReliabilityPolicy
    from sensor_msgs.msg import LaserScan
    from geometry_msgs.msg import Twist
    model=Path('/home/ubuntu/ros2_forward_test/stage8_recording_isolated_OP371/ai_stage7_model.npz')
    with np.load(model) as loaded: weights=[float(x) for x in loaded['weights']]
    class AI(Node):
        def __init__(self):
            super().__init__('pai_op440_ai_capture_only')
            self.scan_time=None;self.front=None;self.scan_status='STOP_NO_SCAN'
            self.started=False;self.stopped=False;self.decision='WAIT_NO_SCAN'
            self.p=None;self.stop_at=None;self.start_time=time.monotonic()
            self.scan_sub=self.create_subscription(LaserScan,'/tb3_compare/scan',self.on_scan,
                QoSProfile(depth=10,reliability=ReliabilityPolicy.BEST_EFFORT))
            self.pub=self.create_publisher(Twist,'/cmd_vel_candidate',10)
            self.timer=self.create_timer(0.05,self.tick)
        def on_scan(self,msg):
            self.scan_time=time.monotonic()
            self.scan_status,self.front=scan_front(msg.angle_min,msg.angle_increment,msg.range_min,msg.range_max,msg.ranges)
            if self.scan_status!='ALLOW':self.stopped=True;self.decision=self.scan_status
        def tick(self):
            now=time.monotonic()
            m=Twist()
            if self.stopped:
                if not self.decision.startswith('STOP_'):self.decision='STOP_AI_LATCHED'
            elif self.scan_time is None:
                self.decision='WAIT_NO_SCAN'
            elif now-self.scan_time>SCAN_TIMEOUT:
                self.decision='STOP_SCAN_TIMEOUT';self.stopped=True
            elif self.scan_status!='ALLOW':
                self.decision=self.scan_status;self.stopped=True
            else:
                self.decision,self.started,self.stopped,self.p=ai_decision(self.front,weights,self.started,self.stopped)
                if self.decision=='GO_AI':m.linear.x=0.030
            if self.stopped and self.stop_at is None:self.stop_at=now
            self.pub.publish(m)
            atomic_json('op440_ai_heartbeat.json',{'monotonic_s':now,'pid':os.getpid(),
                'decision':self.decision,'front_m':self.front,'p_go':self.p,'motion_started':self.started,
                'ai_stop_latched_local':self.stopped,'stop_at':self.stop_at})
    rclpy.init()
    node=AI()
    try:
        atomic_json('op440_ai_ready.json',{'pid':os.getpid(),'master':os.environ['GAZEBO_MASTER_URI']})
        rclpy.spin(node)
    finally:
        try:
            for _ in range(10):node.pub.publish(Twist())
        except Exception:pass
        node.destroy_node();rclpy.shutdown()
if __name__=='__main__':main()
