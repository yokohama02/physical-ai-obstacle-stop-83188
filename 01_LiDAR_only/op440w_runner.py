#!/usr/bin/env python3
"""OP440W visual-clean capture. OP440 one-shot Gazebo only: existing AI video plus LiDAR 0.030m/s, x=3.4m, 1x videos.
No physical robot support. No Stage7 changes. Fail closed on safety faults.
"""
import os,sys,time,math,json,subprocess,signal,hashlib,re,traceback,shutil
from pathlib import Path
from xml.etree import ElementTree as ET
ROOT=Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')
SOURCE=Path('/home/ubuntu/ros2_forward_test/stage8_recording_isolated_OP371')
WORLD=ROOT/'stage8A2_dynamic_preflight322_X3.world'
HELPER=Path('/tmp/op440_pause_service.py')
STAGE=Path('/tmp/op440_payload')
MASTER='http://127.0.0.1:11397'
ENV=os.environ.copy();ENV.update({'GAZEBO_MASTER_URI':MASTER,'GAZEBO_IP':'127.0.0.1','ROS_DOMAIN_ID':'137','ROS_LOCALHOST_ONLY':'1'})
SRC_HASH={'cmd_vel_watchdog_stage7.py':'be8cef5b96abd9a6347053e6dcda6ba9a534c64cc38360b1d305eb7b8f970ef8','lidar_drive_stage7.py':'14a23d922c853e7998b90485144e6969980874d1dd8cbc036c6b6b660348de69','ai_drive_stage7.py':'9009e63d79b756879abf4897c4bd0d77c9035d2766f2765b126492a47e81dbcd','ai_fault_store.py':'db7a90a7e3e2551b8443887de0b3db086b9e87cbd1bdc89227d43612f7c95850','ai_fault_latch.json':'13aaddb212eb536e3f3dadff31fb919f781a1b471ec691fb26d860404ec2485a','stage8A2_dynamic_preflight322.world':'6ba3a0e0ebeb09accbc469a20b1d9836bf7182d7ee7ae0452e311ae173297146'}
MODEL_SHA='6076fb4d9c50657ea8ac1de80c1f1703a87d4ca1e02e396fd5fb09cdd5d3c770'
WORLD_SHA='5dd458adc1f46287506da4875c6a383a5dbf6a3466f3d091ff9fde0b1f63cc8d'
REPORT=ROOT/'op440w_capture_result.json'
AUTH=ROOT/'op440_run_authorization.json'
READY=ROOT/'op440_ready_to_unpause.json'
PROCESSES={};LOGFILES=[];SERVER_VERIFIED=False
LOCK_INHIBITORS=[]
XSET_PREVIOUS=None
WINDOW_CAPTURE=None
RUN_RESULT={}

def say(*args):print(*args,flush=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def need(ok,label):
 say(label+':','PASS' if ok else 'BLOCKED')
 if not ok:raise RuntimeError(label)
def cmd(args,timeout=20):return subprocess.run(args,env=ENV,text=True,capture_output=True,errors='replace',timeout=timeout)
def paused():
 p=cmd(['gz','topic','-e','/gazebo/default/world_stats','-d','2'],12)
 vals=re.findall(r'\bpaused\s*:\s*(true|false|1|0)',p.stdout,re.I)
 return p.returncode==0 and len(vals)>=2 and all(v.lower() in ('true','1') for v in vals)
def procinfo(pid):
 p=Path('/proc')/str(pid)
 z=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
 e=dict(v.split(b'=',1) for v in (p/'environ').read_bytes().split(b'\0') if b'=' in v)
 return z,e
def pause(action):
 p=cmd(['python3',str(HELPER),action],40)
 say('OP440_SERVICE_'+action.upper()+':',p.stdout.strip()[-200:],p.stderr.strip()[-100:])
 return p.returncode==0 and 'OP440_ISOLATED_SERVICE_'+action.upper()+': PASS' in p.stdout
def graph(topic,kind):
 p=cmd(['ros2','topic','info',topic],18)
 m=re.search(r'\b'+kind+r' count:\s*(\d+)',p.stdout)
 if p.returncode==0 and m:
  return int(m.group(1))
 # Only the as-yet-uncreated candidate topic may be treated as zero.
 # Confirm its exact absence with an independent ROS graph listing.
 # If the topic EXISTS but topic-info failed, fail closed as None.
 if topic=='/cmd_vel_candidate' and kind in ('Publisher','Subscription'):
  listing=cmd(['ros2','topic','list','-t'],18)
  if listing.returncode==0:
   entries=[x.strip().split(' [',1)[0] for x in listing.stdout.splitlines()]
   if '/cmd_vel_candidate' not in entries:
    return 0
 return None
def stable_graph(requirements,label,max_rounds=10):
 # Keep Gazebo paused until two consecutive read-only endpoint samples match.
 stable=0
 for index in range(1,max_rounds+1):
  values={}
  for topic,kind,want in requirements:
   values[(topic,kind)]=graph(topic,kind)
  details=', '.join('{} {}={}/{}'.format(topic,kind,values[(topic,kind)],want)
                    for topic,kind,want in requirements)
  say('OP440_GRAPH_SAMPLE_{}:'.format(index),details)
  if all(values[(topic,kind)]==want for topic,kind,want in requirements):
   stable+=1
   if stable>=2:
    say(label+': PASS')
    return
  else:
   stable=0
  time.sleep(.8)
 need(False,label)
def launch(name,program):
 path=ROOT/'logs'/('op440w_'+name+'.log');path.parent.mkdir(exist_ok=True)
 h=path.open('w');LOGFILES.append(h)
 p=subprocess.Popen(program,cwd=str(ROOT),env=ENV,stdin=subprocess.DEVNULL,stdout=h,stderr=subprocess.STDOUT,start_new_session=True)
 PROCESSES[name]=p
 return p
def live(name):return name in PROCESSES and PROCESSES[name].poll() is None
def wait_ready(filename,name,limit=8):
 path=ROOT/filename
 deadline=time.monotonic()+limit
 while time.monotonic()<deadline:
  if path.exists() and live(name):
   try:
    dat=json.loads(path.read_text())
    if int(dat.get('pid',-1))==PROCESSES[name].pid:return
   except (ValueError,OSError,TypeError):pass
  if not live(name):raise RuntimeError('PROCESS_DIED_'+name)
  time.sleep(.12)
 raise RuntimeError('READY_TIMEOUT_'+name)
def stop_process(name):
 p=PROCESSES.get(name)
 if p is None or p.poll() is not None:return
 try:
  if name=='recorder':p.send_signal(signal.SIGINT)
  else:p.terminate()
  p.wait(timeout=7)
 except BaseException:
  try:p.kill();p.wait(timeout=4)
  except BaseException:pass
def stop_workers():
 for name in ('ai','watchdog','lidar','guardian','recorder'):stop_process(name)
 PROCESSES.clear()
 for h in LOGFILES:
  try:h.close()
  except Exception:pass
 LOGFILES.clear()
def probe(path):
 r=cmd(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=codec_name,width,height','-show_entries','format=duration,size','-of','json',str(path)],30)
 need(r.returncode==0,'FFPROBE_'+path.name)
 j=json.loads(r.stdout);return j['streams'][0],float(j['format']['duration'])
def preflight():
 global SERVER_VERIFIED
 need(os.geteuid()==1000 and all(os.environ.get(k)==v for k,v in [('GAZEBO_MASTER_URI',MASTER),('ROS_DOMAIN_ID','137'),('ROS_LOCALHOST_ONLY','1')]),'ISOLATED_GAZEBO_ENV')
 sess=json.loads((ROOT/'session.json').read_text())
 need(sess.get('op440_fresh_session') is True and sess.get('gazebo_master_uri')==MASTER and sess.get('ros_domain_id')==137 and sess.get('world_path')==str(WORLD),'FRESH_CAPTURE_ONLY_SESSION')
 for key,ident in [('server_pid','gzserver'),('client_pid','gzclient')]:
  text,env=procinfo(int(sess[key]))
  need(ident in text and env.get(b'GAZEBO_MASTER_URI')==MASTER.encode() and env.get(b'ROS_DOMAIN_ID')==b'137','ISOLATED_PID_'+ident)
 need(str(WORLD) in procinfo(int(sess['server_pid']))[0],'EXPECTED_CAPTURE_WORLD')
 SERVER_VERIFIED=True
 need(paused(),'PHYSICS_PAUSED_PRE_RUN')
 for name,digest in SRC_HASH.items():need(sha(SOURCE/name)==digest,'STAGE7_PROTECTED_'+name)
 need(json.loads((SOURCE/'ai_fault_latch.json').read_text())['latched'] is True,'AI_ORIGINAL_FAULT_LATCH_TRUE')
 need(sha(SOURCE/'ai_stage7_model.npz')==MODEL_SHA and sha(WORLD)==WORLD_SHA,'MODEL_AND_CAPTURE_WORLD_UNCHANGED')
 manifest=json.loads((ROOT/'op395_ai_watchdog/manifest.json').read_text())
 for name,h in manifest['stage_files_sha256'].items():need(sha(ROOT/'op395_ai_watchdog'/name)==h,'OP395_VERIFIED_'+name)
 need(manifest['model_sha256']==MODEL_SHA,'AI_MODEL_VERIFIED')
 need((ROOT/'PAI_Stage8_Submission_AI_Watchdog_OP396.mp4').is_file(),'PRIOR_SUBMISSION_RETAINED')
 # Verify staged copies against the embedded manifest before any actuation.
 hashes=json.loads((STAGE/'stage_checksums.json').read_text())
 for name,h in hashes.items():need(sha(STAGE/name)==h,'STAGED_PATCH_VERIFIED_'+name)
 need(sha(HELPER)==hashes['op440_pause_service.py'],'OP440_HELPER_INTEGRITY')
 d=cmd(['xdpyinfo','-display',sess['display']],10)
 match=re.search(r'dimensions:\s*(\d+)x(\d+)',d.stdout)
 need(d.returncode==0 and match is not None,'X11_CAPTURE_AVAILABLE')
 ENV['DISPLAY']=sess['display'];
 if sess.get('xauthority'):ENV['XAUTHORITY']=sess['xauthority']
 dims=tuple(map(int,match.groups()))
 need(sha(WORLD)==WORLD_SHA and paused(),'PRE_RUN_MODEL_AND_PAUSE')
 return dims

def parse_obstacle_pose(text):
 """Gazebo Classic `gz model -p` yields a space-separated 6-tuple.
 Reject headers, trailing data, nonfinite coordinates and partial replies.
 """
 for line in text.splitlines():
  fields=line.strip().split()
  if len(fields)!=6:continue
  try:values=tuple(float(token) for token in fields)
  except ValueError:continue
  if len(values)==6 and all(math.isfinite(v) for v in values):
   return values
 return None

def pose_matches_target(values):
 return (values is not None and len(values)==6 and
         all(math.isfinite(v) for v in values) and
         abs(values[0]-3.4)<=0.010 and abs(values[1])<=0.010 and
         abs(values[2])<=0.020 and
         all(abs(v)<=0.025 for v in values[3:]))

def reset_and_position():
 import rclpy
 from std_srvs.srv import Empty
 rclpy.init();node=rclpy.create_node('pai_op440_reset_'+str(os.getpid()))
 try:
  client=node.create_client(Empty,'/reset_simulation')
  need(client.wait_for_service(timeout_sec=6),'RESET_SERVICE_READY')
  f=client.call_async(Empty.Request());rclpy.spin_until_future_complete(node,f,timeout_sec=9)
  need(f.done() and f.exception() is None and f.result() is not None,'RESET_SERVICE_OK')
 finally:node.destroy_node();rclpy.shutdown()
 need(paused(),'PAUSED_AFTER_RESET')
 command=['gz','model','-m','obstacle_box','-x','3.4','-y','0','-z','0','-R','0','-P','0','-Y','0']
 r=cmd(command,20)
 if r.returncode:say('OBSTACLE_SET_ERROR:',r.stdout[-200:],r.stderr[-200:])
 need(r.returncode==0,'OBSTACLE_MOVED_TO_X3P4')
 # No motion authorization until the model pose is confirmed numerically.
 # A timed-out read does not imply a wrong pose; retry the read at most once.
 need(paused(),'PAUSED_BEFORE_POSE_CONFIRMATION')
 verified=False
 for attempt in (1,2):
  need(paused(),'PAUSED_BEFORE_POSE_READ_'+str(attempt))
  try:
   pose=cmd(['gz','model','-w','default','-m','obstacle_box','-p'],32)
  except subprocess.TimeoutExpired:
   say('OBSTACLE_POSE_READ_TIMEOUT_ATTEMPT:',attempt)
   need(paused(),'PAUSED_AFTER_POSE_TIMEOUT_'+str(attempt))
   if attempt==1:
    time.sleep(1.5)
    continue
   need(False,'OBSTACLE_POSE_READ_EXHAUSTED')
  if pose.returncode!=0:
   say('OBSTACLE_POSE_READ_ERROR:',pose.returncode,pose.stderr[-240:])
   need(False,'OBSTACLE_POSE_QUERY_FAILED')
  values=parse_obstacle_pose(pose.stdout+'\n'+pose.stderr)
  if values is None:
   say('OBSTACLE_POSE_UNPARSEABLE:',(pose.stdout+' '+pose.stderr)[-240:])
   need(False,'OBSTACLE_POSE_RESPONSE_UNPARSEABLE')
  say('OBSTACLE_POSE_VALUES:',','.join('{:.6f}'.format(x) for x in values))
  need(pose_matches_target(values),'OBSTACLE_NUMERIC_POSE_X3P4_CONFIRMED')
  verified=True
  break
 need(verified,'OBSTACLE_POSE_VERIFICATION_COMPLETED')
 need(paused(),'PAUSED_AFTER_MOVING_OBSTACLE')
 stable_graph([('/tb3_compare/cmd_vel','Subscription',1),('/tb3_compare/cmd_vel','Publisher',0)],'GAZEBO_EXCLUSIVE_OUTPUT_PRECHECK')
 stable_graph([('/tb3_compare/scan','Publisher',1),('/tb3_compare/odom','Publisher',1)],'GAZEBO_SENSOR_GRAPH')

def authorize(mode):
 need(mode in ('AI_WATCHDOG','LIDAR_ONLY'),'KNOWN_MODE')
 need(paused(),'PAUSE_REQUIRED_FOR_AUTH')
 AUTH.write_text(json.dumps({'approved':True,'master':MASTER,'domain':137,'integration':'OP440_BOUNDED_CAPTURE','mode':mode,'max_run_seconds':118.0,'scope':'ONLY_ISOLATED_CAPTURE_GAZEBO_11397'}))

def identify_gazebo_window():
 """Find the single named Gazebo GUI window in the already verified X11 session.
 This read-only query uses exactly the method independently verified in OP440U.
 """
 global WINDOW_CAPTURE
 import shutil
 if WINDOW_CAPTURE is None:
  need(paused(),'WINDOW_IDENTIFICATION_WHILE_PAUSED')
 need(shutil.which('xwininfo') is not None,'XWININFO_AVAILABLE')
 p=cmd(['xwininfo','-root','-tree'],15)
 need(p.returncode==0,'X11_WINDOW_TREE_READABLE')
 ids=[]
 for line in p.stdout.splitlines():
  if '"Gazebo"' in line:
   match=re.search(r'0x[0-9a-fA-F]+',line)
   if match: ids.append(match.group(0))
 ids=list(dict.fromkeys(ids))
 need(len(ids)==1,'EXACT_ONE_GAZEBO_WINDOW')
 wid=ids[0]
 v=cmd(['xwininfo','-id',wid],12)
 mw=re.search(r'Width:\s*(\d+)',v.stdout)
 mh=re.search(r'Height:\s*(\d+)',v.stdout)
 ms=re.search(r'Map State:\s*(.+)',v.stdout)
 need(v.returncode==0 and mw and mh and ms and
      'IsViewable' in ms.group(1),'GAZEBO_WINDOW_IS_VIEWABLE')
 width,height=int(mw.group(1)),int(mh.group(1))
 need(600<=width<=3840 and 400<=height<=2160,'SAFE_WINDOW_DIMENSIONS')
 found=(wid,width,height)
 if WINDOW_CAPTURE is None:
  WINDOW_CAPTURE=found
  say('FROZEN_GAZEBO_WINDOW:',wid,'SIZE:',f'{width}x{height}')
 else:
  need(found==WINDOW_CAPTURE,'WINDOW_ID_AND_GEOMETRY_UNCHANGED')
 return found

def start_recorder(label,size):
 wid,w,h=identify_gazebo_window()
 raw=ROOT/('PAI_OP440_'+label+'_Run_Raw.mp4')
 need(not raw.exists(),'NO_RAW_OVERWRITE_'+label)
 display=ENV['DISPLAY'] if '.' in ENV['DISPLAY'] else ENV['DISPLAY']+'.0'
 t=time.monotonic()
 launch('recorder',['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-n',
   '-f','x11grab','-framerate','10','-window_id',wid,'-video_size',f'{w}x{h}',
   '-i',display,'-vf',
   'scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1',
   '-c:v','libx264','-preset','ultrafast','-crf','25','-pix_fmt','yuv420p',str(raw)])
 time.sleep(1.2)
 need(live('recorder'),'WINDOW_ONLY_RECORDER_READY_'+label)
 say('OP440W_VIDEO_INPUT: VERIFIED_GAZEBO_WINDOW_ONLY')
 return raw,t

def trim_run(label,raw,t_rec,first,stop):
 _,dur=probe(raw)
 need(first is not None and stop is not None and stop>first,'OBSERVED_REAL_RUN_START_STOP_'+label)
 a=max(0.,first-t_rec-.5);b=min(dur,stop-t_rec+1.0)
 need(b>a+10 and b-a<160,'VALID_CONTINUOUS_SEGMENT_'+label)
 target=ROOT/('PAI_OP440_'+label+'_Run_1x.mp4')
 need(not target.exists(),'OUTPUT_NOT_PREEXISTING_'+label)
 filt=f'trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS,fps=10,format=yuv420p,setsar=1'
 result=cmd(['ffmpeg','-nostdin','-v','error','-n','-i',str(raw),'-vf',filt,'-an','-c:v','libx264','-preset','ultrafast','-crf','24','-pix_fmt','yuv420p','-movflags','+faststart',str(target)],200)
 if result.returncode:say('ENCODE_ERROR:',result.stderr[-500:])
 need(result.returncode==0 and target.is_file(),'ONE_TIMES_CLIP_ENCODED_'+label)
 stream,seconds=probe(target)
 need(stream.get('width')==1280 and stream.get('height')==720 and stream.get('codec_name')=='h264','NORMAL_SPEED_H264_'+label)
 say('VIDEO_'+label+'_SECONDS:',round(seconds,2))
 return target,seconds

def run_ai(size):
 label='AI';say('=== OP440 AI TRAINED MODEL RUN ===')
 reset_and_position();authorize('AI_WATCHDOG')
 for suffix in ('ai_ready','watchdog_ready','guardian_ready','guardian_result','ai_heartbeat','watchdog_heartbeat'):
  need(not (ROOT/('op440_'+suffix+'.json')).exists(),'NO_STALE_AI_STATUS_'+suffix)
 stable_graph([('/cmd_vel_candidate','Publisher',0),('/cmd_vel_candidate','Subscription',0)],'NO_OLD_AI_NODES')
 raw,record_start=start_recorder(label,size)
 launch('watchdog',['python3','-u',str(STAGE/'op440_ai_watchdog.py'),'--op440-capture-only-authorized'])
 wait_ready('op440_watchdog_ready.json','watchdog',12)
 launch('ai',['python3','-u',str(STAGE/'op440_ai_candidate.py'),'--op440-capture-only-authorized'])
 wait_ready('op440_ai_ready.json','ai',12)
 stable_graph([('/cmd_vel_candidate','Publisher',1),('/cmd_vel_candidate','Subscription',1)],'AI_TO_WATCHDOG_CONNECTED')
 stable_graph([('/tb3_compare/cmd_vel','Publisher',1)],'WATCHDOG_EXCLUSIVE_OUTPUT')
 launch('guardian',['python3','-u',str(STAGE/'op440_ai_guardian.py'),'--op440-capture-only-authorized'])
 wait_ready('op440_guardian_ready.json','guardian',8)
 for name in ('ai','watchdog'):
  hb=ROOT/('op440_'+name+'_heartbeat.json')
  now=time.monotonic()
  for _ in range(25):
   if hb.exists():break
   time.sleep(.10)
  data=json.loads(hb.read_text())
  need(data.get('pid')==PROCESSES[name].pid and time.monotonic()-float(data['monotonic_s'])<1.2,'LIVE_HEARTBEAT_'+name)
 READY.write_text(json.dumps({'ready':True,'mode':'AI_WATCHDOG','time':time.monotonic()}))
 need(pause('unpause'),'AI_PHYSICS_UNPAUSE_AUTHORIZED')
 first=None;stop=None;seen_go=False;zero=False;firstfront=None;records=[]
 end=time.monotonic()+102;last_update=time.monotonic()
 while time.monotonic()<end:
  if not (live('recorder') and live('watchdog') and live('ai')):raise RuntimeError('AI_PROCESS_DIED')
  status={}
  for n in ('ai','watchdog'):
   path=ROOT/('op440_'+n+'_heartbeat.json')
   try:status[n]=json.loads(path.read_text())
   except (OSError,ValueError):pass
  if len(status)==2:
   a,w=status['ai'],status['watchdog'];now=time.monotonic()
   if now-float(a['monotonic_s'])>1.5 or now-float(w['monotonic_s'])>1.5:raise RuntimeError('AI_HEARTBEAT_STALE')
   if a.get('decision')=='GO_AI' and w.get('last_output_mps',0)>0 and first is None:
    first=now;firstfront=a.get('front_m');seen_go=True
   if a.get('decision')=='GO_AI':seen_go=True
   if a.get('decision')=='STOP_AI' and stop is None:stop=float(a.get('stop_at') or now)
   if stop is not None and w.get('last_output_mps')==0 and not w.get('fault_latched_local') and abs(w.get('speed_mps') or 0)<.003:zero=True
   if len(records)<1000:records.append({'elapsed_s':round(now-record_start,2),'ai':a,'watchdog':w})
  if time.monotonic()-last_update>=10:
   say('AI_RUN_PROGRESS_SECONDS:',round(time.monotonic()-record_start,1),'AI_STATE:',status.get('ai',{}).get('decision','WAIT'))
   last_update=time.monotonic()
  if (ROOT/'op440_guardian_result.json').exists():break
  if not live('guardian'):raise RuntimeError('GUARDIAN_EXIT_WITHOUT_RESULT_AI')
  time.sleep(.13)
 else:raise RuntimeError('AI_SUPERVISOR_WALL_TIMEOUT')
 need(pause('pause') and paused(),'AI_GAZEBO_STOPPED')
 need((ROOT/'op440_guardian_result.json').is_file(),'AI_GUARDIAN_RESULT_PRESENT')
 g=json.loads((ROOT/'op440_guardian_result.json').read_text())
 need(g.get('reason')=='AI_STOP_CONFIRMED' and g.get('pause_command_ok') is True,'AI_INFERENCE_INDEPENDENT_STOP')
 a=json.loads((ROOT/'op440_ai_heartbeat.json').read_text())
 need(seen_go and first is not None and stop is not None and a.get('decision')=='STOP_AI' and a.get('ai_stop_latched_local') is True,'AI_GO_TO_STOP_TRACE')
 need(isinstance(firstfront,(float,int)) and 3.00<=firstfront<=3.30,'AI_X3P4_INITIAL_RANGE')
 need(1.05<float(a['front_m'])<1.55 and 0<=float(a['p_go'])<0.5,'AI_MODEL_STOP_EVIDENCE')
 need(zero,'WATCHDOG_ZERO_ON_AI_STOP')
 time.sleep(.8);stop_process('recorder')
 clip,seconds=trim_run(label,raw,record_start,first,stop)
 (ROOT/'op440_AI_trace.json').write_text(json.dumps(records,indent=1,allow_nan=False))
 result={'result':'PASS','initial_front_m':firstfront,'ai_stop_front_m':a['front_m'],'ai_p_go_at_stop':a['p_go'],'guardian':g,'zero_output_verified':zero,'first_motion_monotonic':first,'ai_stop_monotonic':stop,'duration_normal_seconds':seconds,'video':clip.name}
 say('OP440_AI_RUN:', 'PASS', 'GO_PROB_AT_STOP:',round(a['p_go'],5),'CLIP_SECONDS:',round(seconds,2))
 RUN_RESULT['ai']=result
 need(pause('pause') and paused(),'PAUSED_AFTER_AI')
 stop_workers();time.sleep(1)
 stable_graph([('/tb3_compare/cmd_vel','Publisher',0),('/cmd_vel_candidate','Publisher',0)],'AI_COMMAND_PUBLISHERS_CLOSED')
 return clip,seconds


def op440w_capture_frame(label,size):
 """Capture exact Gazebo window, excluding unrelated desktop-layer white glyphs.
 A conservative whiteness gate adds defense in depth, not a proof of all frames.
 """
 from PIL import Image
 from numpy import asarray,all as array_all
 wid,w,h=identify_gazebo_window()
 png=ROOT/('op440w_'+label+'.png')
 need(not png.exists(),'NEW_WINDOW_PREVIEW_'+label)
 display=ENV['DISPLAY'] if '.' in ENV['DISPLAY'] else ENV['DISPLAY']+'.0'
 p=cmd(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-n',
   '-f','x11grab','-window_id',wid,'-video_size',f'{w}x{h}','-i',display,
   '-frames:v','1','-update','1',str(png)],30)
 if p.returncode:say('WINDOW_PREVIEW_ERROR:',p.stderr[-250:])
 need(p.returncode==0 and png.is_file() and png.stat().st_size>10000,
      'GAZEBO_WINDOW_PREVIEW_CAPTURE_'+label)
 a=asarray(Image.open(png).convert('RGB'))
 hh,ww=a.shape[:2]
 roi=a[int(hh*.09):int(hh*.83),int(ww*.14):int(ww*.91)]
 ratio=float(array_all(roi>245,axis=2).mean())
 say('OP440W_GAZEBO_WINDOW_BRIGHT_WHITE_RATIO_'+label+':',round(ratio,6))
 say('OP440W_WINDOW_PREVIEW_FILE_'+label+':',png)
 return ratio

def known_locker_processes():
 """Names only, without modifying any user desktop process."""
 recognized={'xfce4-screensaver','light-locker','xscreensaver'}
 running=set()
 for entry in Path('/proc').iterdir():
  if not entry.name.isdigit(): continue
  try:
   buf=(entry/'cmdline').read_bytes().split(b'\x00')
   if buf and Path(os.fsdecode(buf[0])).name in recognized:
    running.add(Path(os.fsdecode(buf[0])).name)
  except (OSError,PermissionError):pass
 return running

def assert_not_locked():
 """Use locker-specific read-only state when available; never submit credentials."""
 for command in ('xfce4-screensaver-command','light-locker-command'):
  if not shutil.which(command):continue
  try:q=cmd([command,'--query'],6)
  except (subprocess.TimeoutExpired,OSError):continue
  if q.returncode!=0:continue
  text=(q.stdout+' '+q.stderr).lower()
  if 'inactive' in text or 'not active' in text or 'not locked' in text:
   say('SCREEN_LOCK_STATE_'+command+': UNLOCKED')
  elif re.search(r'\b(active|locked)\b',text):
   say('SCREEN_LOCK_STATE_'+command+': LOCKED')
   need(False,'DESKTOP_MUST_BE_UNLOCKED_MANUALLY_BEFORE_CAPTURE')


def configure_capture_awake(size):
 """Only temporary X11 idle prevention and documented per-process locker inhibitors.
 No password injection, window manipulation, desktop permanent preference changes.
 """
 global XSET_PREVIOUS
 need(paused(),'KEEP_AWAKE_REQUIRES_PAUSED_SIMULATION')
 session=json.loads((ROOT/'session.json').read_text())
 try:
  _,gui_env=procinfo(int(session['client_pid']))
  key=gui_env.get(b'DBUS_SESSION_BUS_ADDRESS')
  if key: ENV['DBUS_SESSION_BUS_ADDRESS']=key.decode('utf-8','replace')
 except (ValueError,OSError):pass
 need(shutil.which('xset') is not None,'XSET_AVAILABLE')
 old=cmd(['xset','q'],8)
 need(old.returncode==0,'XSET_STATE_READABLE')
 timeout=re.search(r'timeout:\s*(\d+)\s+cycle:\s*(\d+)',old.stdout)
 need(timeout is not None,'XSET_PRIOR_TIMER_CAPTURED')
 XSET_PREVIOUS={'timeout':int(timeout.group(1)),'cycle':int(timeout.group(2)),
                'blank':bool(re.search(r'prefer blanking:\s*yes',old.stdout,re.I)),
                'dpms':bool(re.search(r'DPMS is Enabled',old.stdout,re.I))}
 for args in (['xset','s','off'],['xset','s','noblank']):
  r=cmd(args,7)
  need(r.returncode==0,'TEMP_X11_IDLE_INHIBIT_'+args[1].replace('-','').upper())
 d=cmd(['xset','-dpms'],7)
 if d.returncode!=0:
  need('DPMS is Enabled' not in old.stdout,'TEMP_X11_DPMS_DISABLE_IF_SUPPORTED')
  say('TEMP_X11_DPMS: UNSUPPORTED_BY_DISPLAY')
 else:say('TEMP_X11_DPMS: DISABLED')
 now=cmd(['xset','q'],8)
 need(now.returncode==0 and bool(re.search(r'timeout:\s*0\s+cycle:',now.stdout)),
      'X11_SCREENSAVER_TIMER_ZERO')
 running=known_locker_processes()
 say('KNOWN_DESKTOP_LOCKER_PROCESSES:',','.join(sorted(running)) if running else 'NONE_DETECTED')
 assert_not_locked()
 # Per-command inhibit is held until post-run cleanup. These CLI options are
 # documented for xfce4-screensaver-command and light-locker-command.
 for binary,daemon in (('xfce4-screensaver-command','xfce4-screensaver'),
                       ('light-locker-command','light-locker')):
  if daemon not in running:continue
  need(shutil.which(binary) is not None,'AVAILABLE_INHIBIT_COMMAND_'+daemon)
  process=subprocess.Popen([binary,'--inhibit','--application-name','PAI_OP440W',
       '--reason','Screen recording on isolated Gazebo'],env=ENV,
       stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
       start_new_session=True)
  LOCK_INHIBITORS.append(process)
  time.sleep(.65)
  need(process.poll() is None,'ACTIVE_TEMPORARY_LOCK_INHIBITOR_'+daemon)
 need('xscreensaver' not in running,'UNSUPPORTED_XSCREENSAVER_REQUIRES_MANUAL_DISABLE')
 assert_not_locked()
 before=op440w_capture_frame('WINDOW_ONLY_BEFORE',size)
 # Window-only capture was visually verified clean in OP440U.
 # A conservative extra metric blocks abnormal bright overlays but is not
 # a guarantee against every possible overlay; final manual review required.
 need(before<=0.0045,'GAZEBO_WINDOW_PREVIEW_WITHOUT_WHITE_MARKS')
 need(paused(),'STILL_PAUSED_AFTER_LOCK_GUARD')
 say('OP440W_CLEAN_GAZEBO_WINDOW_CAPTURE_GATE: PASS')

def verify_capture_still_clean(size,label):
 assert_not_locked()
 for process in LOCK_INHIBITORS:
  need(process.poll() is None,'LOCK_INHIBITOR_STILL_ACTIVE')
 ratio=op440w_capture_frame(label,size)
 need(ratio<=0.0045,'NO_WHITE_GLYPHS_IN_GAZEBO_WINDOW_'+label)


def restore_desktop_idle():
 """Restore X11 settings even after failures; terminate only our inhibitors."""
 global XSET_PREVIOUS
 for process in LOCK_INHIBITORS:
  if process.poll() is None:
   try:process.terminate();process.wait(timeout=4)
   except BaseException:
    try:process.kill();process.wait(timeout=2)
    except BaseException:pass
 LOCK_INHIBITORS.clear()
 if XSET_PREVIOUS is not None:
  prior=XSET_PREVIOUS
  XSET_PREVIOUS=None
  attempts=[['xset','s',str(prior['timeout']),str(prior['cycle'])],
            ['xset','s','blank' if prior['blank'] else 'noblank'],
            ['xset','+dpms' if prior['dpms'] else '-dpms']]
  for args in attempts:
   try:
    out=cmd(args,6)
    say('X11_IDLE_RESTORE_'+args[1]+':','PASS' if out.returncode==0 else 'FAILED')
   except BaseException as e:say('X11_IDLE_RESTORE_EXCEPTION:',type(e).__name__)

def run_lidar(size):
 label='LiDAR_W';say('=== OP440W LIDAR-ONLY COMPARISON RUN ===')
 reset_and_position();configure_capture_awake(size);authorize('LIDAR_ONLY')
 for suffix in ('controller_ready','controller_result','controller_heartbeat','guardian_ready','guardian_result','go.flag'):
  need(not (ROOT/('op440w_lidar_'+suffix if not suffix.endswith('flag') else 'op440w_lidar_go.flag')).exists(),'NO_STALE_LIDAR_'+suffix)
 raw,record_start=start_recorder(label,size)
 launch('guardian',['python3','-u',str(Path('/tmp/op440w_payload/op440w_lidar_guardian.py'))])
 wait_ready('op440w_lidar_guardian_ready.json','guardian',8)
 launch('lidar',['python3','-u',str(Path('/tmp/op440w_payload/op440w_lidar_controller.py')),'--op393-authorize-isolated-run'])
 wait_ready('op440w_lidar_controller_ready.json','lidar',8)
 stable_graph([('/tb3_compare/cmd_vel','Publisher',1),('/cmd_vel_candidate','Publisher',0)],'LIDAR_ONLY_DIRECT_OUTPUT')
 READY.write_text(json.dumps({'ready':True,'mode':'LIDAR_ONLY','time':time.monotonic()}))
 need(pause('unpause'),'LIDAR_PHYSICS_UNPAUSE_AUTHORIZED')
 (ROOT/'op440w_lidar_go.flag').write_text('isolated one-shot capture\n')
 first=None;stop=None;initialfront=None;supervisor_paused_on_stop=False
 visual_checked=False;unpause_time=time.monotonic();visual_next_s=3;visual_sample_count=0
 end=time.monotonic()+145;last_update=time.monotonic()
 while time.monotonic()<end:
  if not live('recorder'):raise RuntimeError('LIDAR_RECORDER_DIED')
  if time.monotonic()-unpause_time>visual_next_s:
   label='LIVE' if visual_sample_count==0 else 'LIVE_{}'.format(visual_sample_count+1)
   verify_capture_still_clean(size,label)
   say('OP440W_WINDOW_LIVE_CLEAN_SAMPLE: PASS',label)
   visual_checked=True
   visual_sample_count+=1
   visual_next_s+=12
  hb=ROOT/'op440w_lidar_controller_heartbeat.json'
  if hb.exists():
   try:
    h=json.loads(hb.read_text())
    now=time.monotonic()
    if h.get('has_motion') and first is None:first=now;initialfront=h.get('front_m')
    if h.get('stop_reason'):
     if stop is None:
      stop=now
      say('LIDAR_TERMINAL_STOP_HEARTBEAT:',h['stop_reason'])
     if not supervisor_paused_on_stop:
      # Terminal transition is signalled by the live controller, not inferred
      # from a missing heartbeat. Supervisor independently stops Gazebo.
      need(paused() or (pause('pause') and paused()),'LIDAR_SUPERVISOR_PAUSE_VERIFIED')
      supervisor_paused_on_stop=True
     if now-stop>22.0:raise RuntimeError('LIDAR_STOP_COMPLETION_TIMEOUT')
    elif now-float(h['monotonic_s'])>2.0:
     raise RuntimeError('LIDAR_HEARTBEAT_STALE_WHILE_RUNNING')
   except (OSError,ValueError):pass
  res=ROOT/'op440w_lidar_controller_result.json'
  if res.exists():
   if stop is None:stop=time.monotonic()
   break
  if time.monotonic()-last_update>=10:
   say('LIDAR_RUN_PROGRESS_SECONDS:',round(time.monotonic()-record_start,1))
   last_update=time.monotonic()
  if not live('lidar'):raise RuntimeError('LIDAR_CONTROLLER_DIED')
  if not live('guardian') and not (ROOT/'op440w_lidar_guardian_result.json').exists():raise RuntimeError('LIDAR_GUARDIAN_DIED')
  time.sleep(.14)
 else:raise RuntimeError('LIDAR_SUPERVISOR_TIMEOUT')
 need(pause('pause') and paused(),'LIDAR_GAZEBO_STOPPED')
 need(visual_checked,'OP440W_GUI_LIVE_VISUAL_VERIFIED')
 result=json.loads((ROOT/'op440w_lidar_controller_result.json').read_text())
 need(result.get('reason')=='STOP_OBSTACLE' and result.get('obstacle_stop') is True,'LIDAR_REAL_OBSTACLE_STOP')
 need(result.get('world_pause_command_ok') is True,'LIDAR_CONTROLLER_PAUSE_PROVEN')
 guardian_result_file=ROOT/'op440w_lidar_guardian_result.json'
 until=time.monotonic()+14.0
 while not guardian_result_file.is_file() and time.monotonic()<until:
  time.sleep(0.10)
 need(guardian_result_file.is_file(),'LIDAR_GUARDIAN_RESULT_PRESENT')
 guardian_result=json.loads(guardian_result_file.read_text())
 need(guardian_result.get('reason')=='CONTROLLER_RESULT_VERIFIED_STOP_OBSTACLE' and
      guardian_result.get('pause_command_ok') is True,
      'LIDAR_GUARDIAN_RESULT_VERIFIED_AND_PAUSED')
 need(1.5<float(result.get('measured_displacement_m',0))<2.35,'LIDAR_DISTANCE_WITHIN_GUARD')
 need(0<float(result.get('trigger_front_m',99))<=1.05,'LIDAR_TRIGGER_DISTANCE_VERIFIED')
 need(.020<float(result.get('max_speed_mps',0))<.040,'LIDAR_SPEED_0P030')
 need(first is not None and stop is not None and initialfront is not None and 3.0<float(initialfront)<3.3,'LIDAR_X3P4_MOTION_VERIFIED')
 time.sleep(.8);stop_process('recorder')
 clip,seconds=trim_run(label,raw,record_start,first,stop)
 result.update({'result':'PASS','initial_front_m':initialfront,'duration_normal_seconds':seconds,
                'video':clip.name,'guardian_result':guardian_result})
 RUN_RESULT['lidar']=result
 RUN_RESULT['video_gui_clean_gate']={'result':'PASS','preflight':'GAZEBO_WINDOW_ONLY_PAUSED_FRAME_INSPECTED',
    'live':'GAZEBO_WINDOW_ONLY_RUN_FRAME_SAMPLED','method':'FFMPEG_X11GRAB_WINDOW_ID',
    'window_id':WINDOW_CAPTURE[0],'window_dimensions':[WINDOW_CAPTURE[1],WINDOW_CAPTURE[2]],
    'manual_final_video_review_required':True}
 say('OP440W_LIDAR_RUN:', 'PASS','CLIP_SECONDS:',round(seconds,2))
 need(pause('pause') and paused(),'PAUSED_AFTER_LIDAR')
 stop_workers();time.sleep(1)
 stable_graph([('/tb3_compare/cmd_vel','Publisher',0)],'LIDAR_COMMAND_PUBLISHER_CLOSED')
 return clip,seconds

def make_video(ai_clip,ai_sec,lidar_clip,lidar_sec):
 output=ROOT/'PAI_Stage8_Submission_AIvLiDAR_OP440W.mp4'
 need(not output.exists(),'NO_SUBMISSION_OVERWRITE')
 normal_duration=ai_sec+lidar_sec+2.0
 # Entire actual-run clips; no fabricated movements, no replay, no cropping.
 speed=1.0 if 60<=normal_duration<=180 else 2.0
 final_duration=ai_sec+lidar_sec/speed+2.0
 need(60<=final_duration<=180,'FULL_TWO_RUNS_PLUS_TITLE_WITHIN_1_TO_3_MIN')
 mode='AI_1X_LIDAR_1X' if speed==1.0 else 'AI_1X_LIDAR_2X_LABELED'
 if speed==1.0:
  lidarfilter='[1:v]setpts=PTS-STARTPTS,fps=10,format=yuv420p[b]'
 else:
  font='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
  need(Path(font).is_file(),'LABEL_FONT_PRESENT')
  lidarfilter="[1:v]setpts=0.5*(PTS-STARTPTS),fps=10,drawtext=fontfile='{}':text='LiDAR 2x playback':fontcolor=white:fontsize=35:x=24:y=24:box=1:boxcolor=black@0.6,format=yuv420p[b]".format(font)
 filt='[0:v]setpts=PTS-STARTPTS,fps=10,format=yuv420p[a];'+lidarfilter+';[a][b]concat=n=2:v=1:a=0[v]'
 command=['ffmpeg','-nostdin','-v','error','-n','-i',str(ai_clip),'-i',str(lidar_clip),'-filter_complex',filt,'-map','[v]','-an','-c:v','libx264','-preset','ultrafast','-crf','24','-pix_fmt','yuv420p','-movflags','+faststart',str(output)]
 p=cmd(command,240)
 if p.returncode:say('VIDEO_ENCODE_ERROR:',p.stderr[-900:])
 need(p.returncode==0 and output.is_file(),'TWO_REAL_TRIAL_VIDEO_ENCODE')
 _,seconds=probe(output)
 need(abs(seconds-(final_duration-2.0))<=1.0,'TWO_REAL_TRIAL_VIDEO_LENGTH')
 RUN_RESULT['final_video']={'result':'PASS','mode':mode,'playback_rate_ai':1.0,
    'playback_rate_lidar':speed,'seconds_without_title':seconds,'filename':output.name,
    'sha256':sha(output),'full_continuous_runs':True}
 say('COMPARISON_VIDEO_MODE:',mode,'SECONDS:',round(seconds,2))
 return output

def cleanup():
 try:
  if READY.exists():READY.unlink()
  if SERVER_VERIFIED:
   safe=False
   try:safe=pause('pause') and paused()
   except BaseException:pass
   if not safe:
    try:
     p=cmd(['gz','world','-p','1'],8)
     safe=paused()
    except BaseException:pass
   if not safe:
    try:
     sess=json.loads((ROOT/'session.json').read_text());pid=int(sess['server_pid'])
     line,env=procinfo(pid)
     if 'gzserver' in line and str(WORLD) in line and env.get(b'GAZEBO_MASTER_URI')==MASTER.encode() and env.get(b'ROS_DOMAIN_ID')==b'137':
      os.kill(pid,signal.SIGKILL);say('EMERGENCY_CAPTURE_SERVER_KILL: EXECUTED')
    except BaseException as exc:say('EMERGENCY_STOP_REQUIRES_REVIEW:',str(exc))
   say('FINAL_GAZEBO_PAUSE:', 'PASS' if safe else 'EMERGENCY_STOP_PATH')
 finally:
  stop_workers()
  if (ROOT/'op440w_lidar_go.flag').exists():
   try:(ROOT/'op440w_lidar_go.flag').unlink()
   except OSError:pass
  if AUTH.exists():
   try:AUTH.unlink()
   except OSError:pass
  restore_desktop_idle()

def main():
 say('=== OP440W SINGLE WINDOW CLEAN LIDAR RESHOOT ===')
 # First verify no previous OP440W attempt. Do not delete old failure files.
 for name in ('op440w_capture_result.json','PAI_Stage8_Submission_AIvLiDAR_OP440W.mp4',
              'PAI_OP440_LiDAR_W_Run_Raw.mp4','PAI_OP440_LiDAR_W_Run_1x.mp4',
              'op440w_lidar_controller_result.json','op440w_lidar_controller_heartbeat.json',
              'op440w_lidar_guardian_result.json','op440w_lidar_guardian_ready.json',
              'op440w_lidar_controller_ready.json','op440w_lidar_go.flag',
              'op440_run_authorization.json','op440_ready_to_unpause.json'):
  need(not (ROOT/name).exists(),'NO_PRIOR_H_ATTEMPT_'+name)
 size=preflight()
 # Verify a completed AI simulation and the exact untouched 1x video.
 ai_clip=ROOT/'PAI_OP440_AI_Run_1x.mp4'
 need(ai_clip.is_file() and sha(ai_clip)=='b4e4c1a304dfa64b1ba975eef30b31f176144282d83a45b2378c26fef5456eeb',
      'EXISTING_AI_VIDEO_SHA256')
 ai_stream,ai_sec=probe(ai_clip)
 need(60<=ai_sec<=180 and ai_stream.get('codec_name')=='h264' and
      ai_stream.get('width')==1280 and ai_stream.get('height')==720,'PREVIOUS_AI_VIDEO_1X_VALID')
 ai_hb=json.loads((ROOT/'op440_ai_heartbeat.json').read_text())
 ai_guard=json.loads((ROOT/'op440_guardian_result.json').read_text())
 need(ai_hb.get('decision')=='STOP_AI' and float(ai_hb.get('p_go',1))<0.5 and
      1.05<float(ai_hb['front_m'])<1.55 and ai_hb.get('ai_stop_latched_local') is True and
      ai_guard.get('reason')=='AI_STOP_CONFIRMED' and ai_guard.get('pause_command_ok') is True,
      'AI_INFERENCE_AND_GUARDIAN_RETAINED')
 trace=json.loads((ROOT/'op440_AI_trace.json').read_text())
 need(any(r.get('ai',{}).get('decision')=='GO_AI' for r in trace) and
      any(r.get('ai',{}).get('decision')=='STOP_AI' and r.get('watchdog',{}).get('last_output_mps')==0
          for r in trace),'AI_GO_STOP_AND_WATCHDOG_ZERO_RETAINED')
 RUN_RESULT['ai']={'result':'PASS','source':'REUSED_VERIFIED_OP440F_AI_SIMULATION',
                    'video':ai_clip.name,'duration_normal_seconds':ai_sec,
                    'p_go_at_stop':ai_hb['p_go'],'ai_stop_front_m':ai_hb['front_m']}
 # Enforce exact H-only safety changes; never weaken LiDAR obstacle/overspeed/timeout guards.
 from pathlib import Path as _Path
 hc=_Path('/tmp/op440w_payload/op440w_lidar_controller.py')
 hg=_Path('/tmp/op440w_payload/op440w_lidar_guardian.py')
 need(sha(hc)=='97c62e475fe1068d6c4a9ca24b5cda23f4292c183a2c05afe17e91acbfb994eb' and sha(hg)=='66147c27ccedc6e4eebe04e2b3c1fedf9e58117ff4f7d9d314d2eccb0eafa974','P_PATCH_INTEGRITY')
 text=hc.read_text()
 need(all(tag in text for tag in ('MAX_LINEAR=0.030','OBSTACLE_DISTANCE=1.05','MAX_SPEED=0.08',
         'MAX_DISPLACEMENT=2.35','MAX_RUN_SECONDS=118.0','SENSOR_TIMEOUT=0.70',
         '3.00<=self.front<=3.30','if self.max_displacement>MAX_DISPLACEMENT:',
         "self.stop_reason='STOP_MAX_DISPLACEMENT'",'STOP_OBSTACLE')) and
      all(tag in hg.read_text() for tag in ('MAX_WALL=138.0','POSTSTOP_RESULT_TIMEOUT=30.0',"reason='HEARTBEAT_STALE'",'1.2')),
      'BOUNDED_LIDAR_P_SAFETY_CONSTANTS')
 need(paused(),'STILL_PAUSED_BEFORE_H_RUN')
 lidar_clip,lidar_sec=run_lidar(size)
 # This is the only actuation. The prior AI trial is NOT repeated.
 make_video(ai_clip,ai_sec,lidar_clip,lidar_sec)
 for name,d in SRC_HASH.items():need(sha(SOURCE/name)==d,'AFTER_STAGE7_UNCHANGED_'+name)
 need(sha(SOURCE/'ai_stage7_model.npz')==MODEL_SHA,'AFTER_AI_MODEL_UNCHANGED')
 need(sha(ai_clip)=='b4e4c1a304dfa64b1ba975eef30b31f176144282d83a45b2378c26fef5456eeb','AI_VIDEO_UNCHANGED_AFTER')
 need(paused(),'END_PAUSED')
 RUN_RESULT['result']='PASS';RUN_RESULT['originals_unchanged']=True
 REPORT.write_text(json.dumps(RUN_RESULT,indent=2,allow_nan=False))
 say('OP440W_RESULT: PASS')
 say('MOTION_RELEASE: BLOCKED')
 say('RESULT_REPORT:',REPORT)

if __name__=='__main__':
 failed=False
 try:main()
 except BaseException as e:
  failed=True
  say('OP440W_RESULT: BLOCKED_OR_FAIL')
  say('OP440_REASON:',type(e).__name__,str(e))
  RUN_RESULT['result']='BLOCKED_OR_FAIL';RUN_RESULT['error']=type(e).__name__+': '+str(e)
  for name in ('ai','watchdog','lidar','guardian','recorder'):
   path=ROOT/'logs'/('op440w_'+name+'.log')
   if path.is_file():
    say('LOG_TAIL_'+name+':')
    for line in path.read_text(errors='replace').splitlines()[-6:]:say(' ',line)
 finally:
  cleanup()
  if not REPORT.exists():
   try:REPORT.write_text(json.dumps(RUN_RESULT,indent=2,allow_nan=False))
   except BaseException:pass
 sys.exit(3 if failed else 0)
