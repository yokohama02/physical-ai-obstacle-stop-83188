#!/usr/bin/env python3
"""Boot a fresh, paused, isolated Gazebo capture session; never unpause here."""
import os,sys,re,json,hashlib,subprocess,time,signal
from pathlib import Path
ROOT=Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')
SOURCE=Path('/home/ubuntu/ros2_forward_test/stage8_recording_isolated_OP371')
WORLD=ROOT/'stage8A2_dynamic_preflight322_X3.world'
MASTER='http://127.0.0.1:11397'
ENV=os.environ.copy();ENV.update({'GAZEBO_MASTER_URI':MASTER,'GAZEBO_IP':'127.0.0.1','ROS_DOMAIN_ID':'137','ROS_LOCALHOST_ONLY':'1'})
BASE={'cmd_vel_watchdog_stage7.py':'be8cef5b96abd9a6347053e6dcda6ba9a534c64cc38360b1d305eb7b8f970ef8','lidar_drive_stage7.py':'14a23d922c853e7998b90485144e6969980874d1dd8cbc036c6b6b660348de69','ai_drive_stage7.py':'9009e63d79b756879abf4897c4bd0d77c9035d2766f2765b126492a47e81dbcd','ai_fault_store.py':'db7a90a7e3e2551b8443887de0b3db086b9e87cbd1bdc89227d43612f7c95850','ai_fault_latch.json':'13aaddb212eb536e3f3dadff31fb919f781a1b471ec691fb26d860404ec2485a','stage8A2_dynamic_preflight322.world':'6ba3a0e0ebeb09accbc469a20b1d9836bf7182d7ee7ae0452e311ae173297146'}
MODEL='6076fb4d9c50657ea8ac1de80c1f1703a87d4ca1e02e396fd5fb09cdd5d3c770'
WORLD_SHA='5dd458adc1f46287506da4875c6a383a5dbf6a3466f3d091ff9fde0b1f63cc8d'
started=[]
def say(k,v):print(k+': '+str(v),flush=True)
def need(p,k):say(k,'PASS' if p else 'BLOCKED');

def check(p,k):
 need(p,k)
 if not p:raise RuntimeError(k)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def cmd(args,timeout=15):return subprocess.run(args,env=ENV,capture_output=True,text=True,errors='replace',timeout=timeout)
def paused():
 p=cmd(['gz','topic','-e','/gazebo/default/world_stats','-d','2'],12)
 xs=re.findall(r'\bpaused\s*:\s*(true|false|1|0)',p.stdout,re.I)
 return p.returncode==0 and len(xs)>=2 and all(x.lower() in ('true','1') for x in xs)
def launch(args,name):
 log=(ROOT/'logs'/name);log.parent.mkdir(exist_ok=True)
 with log.open('w') as f:p=subprocess.Popen(args,cwd=str(ROOT),env=ENV,stdout=f,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
 started.append(p);return p
def main():
 check(os.geteuid()==1000 and all(os.environ.get(k)==v for k,v in [('GAZEBO_MASTER_URI',MASTER),('ROS_DOMAIN_ID','137'),('ROS_LOCALHOST_ONLY','1')]),'CAPTURE_ENV')
 check(ROOT.is_dir() and SOURCE.is_dir() and WORLD.is_file(),'SOURCE_PATHS')
 check(sha(WORLD)==WORLD_SHA,'ORIGINAL_CAPTURE_WORLD_INTACT')
 for name,digest in BASE.items():check(sha(SOURCE/name)==digest,'PROTECTED_'+name)
 check(sha(SOURCE/'ai_stage7_model.npz')==MODEL,'TRAINED_MODEL_UNCHANGED')
 check(json.loads((SOURCE/'ai_fault_latch.json').read_text())['latched'] is True,'AI_ORIGINAL_LATCH_PRESERVED')
 manifest=json.loads((ROOT/'op395_ai_watchdog/manifest.json').read_text())
 check(manifest['model_sha256']==MODEL,'AI_MANIFEST_MATCH')
 for name,digest in manifest['stage_files_sha256'].items():check(sha(ROOT/'op395_ai_watchdog'/name)==digest,'AI_VERIFIED_'+name)
 for name in ('PAI_OP396_AI_Watchdog_Gazebo_Raw.mp4','PAI_Stage8_Submission_AI_Watchdog_OP396.mp4','PAI_Stage8_Submission_Obstacle3m_Live_OP393.mp4'):
  check((ROOT/name).is_file() and (ROOT/name).stat().st_size>100000,'PREVIOUS_VIDEO_PRESERVED_'+name)
 for name in ('op440_run_authorization.json','op440_ready_to_unpause.json','op440_capture_result.json','PAI_Stage8_Submission_AIvLiDAR_OP440.mp4','PAI_OP440_AI_Run_Raw.mp4','PAI_OP440_LiDAR_Run_Raw.mp4'):
  check(not (ROOT/name).exists(),'NO_PREVIOUS_ATTEMPT_'+name)
 # Reject any pre-existing ROS/Gazebo activity inside this capture container.
 ps=cmd(['ps','-eo','args='])
 check(ps.returncode==0,'PROCESS_INSPECTION')
 busy=('gzserver','gzclient','op395_ai_candidate.py','op395_watchdog.py','op396_capture_guardian.py','op393_capture_controller.py','op440_ai_','op440_lidar_')
 found=[s for s in ps.stdout.splitlines() if any(b in s for b in busy) and 'ps -eo args=' not in s and 'bash -lc' not in s and 'op440_bootstrap.py' not in s]
 check(not found,'NO_PREEXISTING_CAPTURE_GAZEBO_NODES')
 sess=json.loads((ROOT/'session.json').read_text())
 check(sess.get('world_path')==str(WORLD) and sess.get('gazebo_master_uri')==MASTER and sess.get('ros_domain_id')==137,'PREVIOUS_SESSION_PARAMETERS')
 display=sess.get('display',':0')
 check(re.fullmatch(r':[0-9]+(?:\.[0-9]+)?',display) is not None,'DISPLAY_FORMAT')
 ENV['DISPLAY']=display
 if sess.get('xauthority'):ENV['XAUTHORITY']=sess['xauthority']
 xd=cmd(['xdpyinfo','-display',display],10)
 check(xd.returncode==0 and re.search(r'dimensions:\s*\d+x\d+',xd.stdout) is not None,'X11_RECORDABLE')
 # Prior process IDs are stale; save the session before replacing them.
 backup=ROOT/'op440_session_before.json'
 check(not backup.exists(),'NO_BOOTSTRAP_RETRY')
 backup.write_bytes((ROOT/'session.json').read_bytes())
 server=launch(['gzserver','-u','-s','libgazebo_ros_init.so','-s','libgazebo_ros_factory.so',str(WORLD)],'op440_gzserver.log')
 good=False
 for _ in range(12):
  if server.poll() is not None:break
  if paused():good=True;break
  time.sleep(.35)
 check(good and server.poll() is None,'FRESH_GAZEBO_START_PAUSED')
 client=launch(['gzclient'],'op440_gzclient.log')
 time.sleep(3)
 check(client.poll() is None,'GAZEBO_GUI_ACTIVE')
 for p,identity in [(server,'gzserver'),(client,'gzclient')]:
  data=(Path('/proc')/str(p.pid)/'cmdline').read_bytes().replace(b'\0',b' ')
  check(identity.encode() in data,'NEW_PROCESS_'+identity)
 check(paused(),'GAZEBO_PHYSICS_PAUSED')
 new={'world_path':str(WORLD),'gazebo_master_uri':MASTER,'ros_domain_id':137,'server_pid':server.pid,'client_pid':client.pid,'display':display,'xauthority':ENV.get('XAUTHORITY',''),'op440_fresh_session':True}
 (ROOT/'session.json').write_text(json.dumps(new,indent=2)+'\n')
 say('FRESH_SERVER_PID',server.pid);say('FRESH_GUI_PID',client.pid)
 say('OP440_BOOTSTRAP','PASS');say('MOTION_RELEASE','BLOCKED')
if __name__=='__main__':
 try:main()
 except BaseException as e:
  say('OP440_BOOTSTRAP','BLOCKED');say('REASON',type(e).__name__+' '+str(e))
  for p in reversed(started):
   if p.poll() is None:
    try:p.terminate();p.wait(timeout=5)
    except BaseException:
     try:p.kill()
     except BaseException:pass
  sys.exit(3)
