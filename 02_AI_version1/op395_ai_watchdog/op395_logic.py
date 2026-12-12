"""Capture-only AI and watchdog safety functions. No ROS imports or outputs."""
import math

MAX_LINEAR=0.05
MAX_ANGULAR=0.25
MAX_ODOM_SPEED=0.08
LIDAR_STOP=1.05
AI_RESTART_CLEAR=1.60
SCAN_TIMEOUT=0.70
ODOM_TIMEOUT=0.70
COMMAND_TIMEOUT=0.30

def scan_front(angle_min, angle_increment, range_min, range_max, ranges):
    try:
        a,b,lo,hi=map(float,(angle_min,angle_increment,range_min,range_max))
        if not all(map(math.isfinite,(a,b,lo,hi))) or b==0 or lo<0 or hi<=lo:
            return ('STOP_SCAN_METADATA',None)
        if not ranges:return ('STOP_SCAN_EMPTY',None)
        good=[]
        for i,d in enumerate(ranges):
            theta=math.atan2(math.sin(a+i*b),math.cos(a+i*b))
            if abs(theta)<=math.radians(15):
                try:dv=float(d)
                except (ValueError,TypeError,OverflowError):continue
                if math.isfinite(dv) and lo<=dv<=hi:good.append(dv)
        if not good:return ('STOP_SCAN_NO_VALID_DISTANCE',None)
        near=min(good)
        return ('STOP_OBSTACLE' if near<=LIDAR_STOP else 'ALLOW',near)
    except (ValueError,TypeError,OverflowError,AttributeError):
        return ('STOP_SCAN_INVALID',None)

def ai_probability(distance,weights):
    try:
        d=float(distance)
        w0,w1=map(float,weights)
        if not all(map(math.isfinite,(d,w0,w1))) or w1<=0 or d<0:
            raise ValueError('BAD_INFERENCE_INPUT')
        z=w0+w1*d
        if not math.isfinite(z):raise ValueError('INFERENCE_OVERFLOW')
        z=max(-30.0,min(30.0,z))
        return 1.0/(1.0+math.exp(-z))
    except (ValueError,TypeError,OverflowError) as exc:
        raise ValueError('STOP_AI_INFERENCE_ERROR') from exc

def valid_twist(lx,ly,lz,ax,ay,az):
    try:
        vals=[float(v) for v in (lx,ly,lz,ax,ay,az)]
    except (TypeError,ValueError,OverflowError):return 'STOP_INVALID_COMMAND'
    if not all(map(math.isfinite,vals)):return 'STOP_INVALID_COMMAND'
    if vals[0]<0 or vals[0]>MAX_LINEAR or abs(vals[5])>MAX_ANGULAR:
        return 'STOP_COMMAND_SPEED_LIMIT'
    if any(v!=0 for v in (vals[1],vals[2],vals[3],vals[4])):
        return 'STOP_UNSUPPORTED_AXIS'
    return 'ALLOW'

def valid_odom(x,y,vx):
    try:values=[float(v) for v in (x,y,vx)]
    except (ValueError,TypeError,OverflowError):return 'STOP_ODOM_INVALID'
    if not all(map(math.isfinite,values)):return 'STOP_ODOM_INVALID'
    if abs(values[2])>MAX_ODOM_SPEED:return 'STOP_ODOM_OVERSPEED'
    return 'ALLOW'

def freshness(now,stamp,max_age,missing):
    if stamp is None:return missing
    age=now-stamp
    if not math.isfinite(age) or age<0:return 'STOP_INVALID_TIME'
    if age>max_age:return missing.replace('STOP_NO_','STOP_')+'_TIMEOUT'
    return 'ALLOW'

def ai_decision(front,weights,started,stopped):
    try:p=ai_probability(front,weights)
    except ValueError:return 'STOP_AI_INFERENCE_ERROR',True,True,None
    if stopped:return 'STOP_AI_LATCHED',started,True,p
    if not started and front<AI_RESTART_CLEAR:return 'WAIT_AI_START_CLEAR',False,False,p
    if p<0.5:return 'STOP_AI',True,True,p
    return 'GO_AI',True,False,p
