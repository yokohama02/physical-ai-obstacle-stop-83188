#!/usr/bin/env python3
"""OP440 one-shot Gazebo only: AI then LiDAR 0.030m/s, x=3.4m, 1x videos.
No physical robot support. No Stage7 changes. Fail closed on safety faults.
"""
import os,sys,time,math,json,subprocess,signal,hashlib,re,traceback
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
REPORT=ROOT/'op440_capture_result.json'
AUTH=ROOT/'op440_run_authorization.json'
READY=ROOT/'op440_ready_to_unpause.json'
PROCESSES={};LOGFILES=[];SERVER_VERIFIED=False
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
 return int(m.group(1)) if p.returncode==0 and m else None
def launch(name,program):
 path=ROOT/'logs'/('op440_'+name+'.log');path.parent.mkdir(exist_ok=True)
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
 pose=cmd(['gz','model','-m','obstacle_box','-p'],16)
 need(pose.returncode==0 and '3.4' in pose.stdout+pose.stderr,'OBSTACLE_X3P4_POSE_CONFIRMED')
 need(paused(),'PAUSED_AFTER_MOVING_OBSTACLE')
 need(graph('/tb3_compare/cmd_vel','Subscription')==1 and graph('/tb3_compare/cmd_vel','Publisher')==0,'GAZEBO_EXCLUSIVE_OUTPUT_PRECHECK')
 need(graph('/tb3_compare/scan','Publisher')==1 and graph('/tb3_compare/odom','Publisher')==1,'GAZEBO_SENSOR_GRAPH')

def authorize(mode):
 need(mode in ('AI_WATCHDOG','LIDAR_ONLY'),'KNOWN_MODE')
 need(paused(),'PAUSE_REQUIRED_FOR_AUTH')
 AUTH.write_text(json.dumps({'approved':True,'master':MASTER,'domain':137,'integration':'OP440_BOUNDED_CAPTURE','mode':mode,'max_run_seconds':118.0,'scope':'ONLY_ISOLATED_CAPTURE_GAZEBO_11397'}))

def start_recorder(label,size):
 w,h=size
 raw=ROOT/('PAI_OP440_'+label+'_Run_Raw.mp4')
 need(not raw.exists(),'NO_RAW_OVERWRITE_'+label)
 display=ENV['DISPLAY'] if '.' in ENV['DISPLAY'] else ENV['DISPLAY']+'.0'
 t=time.monotonic()
 launch('recorder',['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-n','-f','x11grab','-framerate','10','-video_size',f'{w}x{h}','-i',display,'-vf','scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1','-c:v','libx264','-preset','ultrafast','-crf','25','-pix_fmt','yuv420p',str(raw)])
 time.sleep(1.2)
 need(live('recorder'),'RECORDER_READY_'+label)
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
 need(graph('/cmd_vel_candidate','Publisher')==0 and graph('/cmd_vel_candidate','Subscription')==0,'NO_OLD_AI_NODES')
 raw,record_start=start_recorder(label,size)
 launch('watchdog',['python3','-u',str(STAGE/'op440_ai_watchdog.py'),'--op440-capture-only-authorized'])
 wait_ready('op440_watchdog_ready.json','watchdog',12)
 launch('ai',['python3','-u',str(STAGE/'op440_ai_candidate.py'),'--op440-capture-only-authorized'])
 wait_ready('op440_ai_ready.json','ai',12)
 need(graph('/cmd_vel_candidate','Publisher')==1 and graph('/cmd_vel_candidate','Subscription')==1,'AI_TO_WATCHDOG_CONNECTED')
 need(graph('/tb3_compare/cmd_vel','Publisher')==1,'WATCHDOG_EXCLUSIVE_OUTPUT')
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
 need(graph('/tb3_compare/cmd_vel','Publisher')==0 and graph('/cmd_vel_candidate','Publisher')==0,'AI_COMMAND_PUBLISHERS_CLOSED')
 return clip,seconds

def run_lidar(size):
 label='LiDAR';say('=== OP440 LIDAR-ONLY COMPARISON RUN ===')
 reset_and_position();authorize('LIDAR_ONLY')
 for suffix in ('controller_ready','controller_result','controller_heartbeat','guardian_ready','guardian_result','go.flag'):
  need(not (ROOT/('op440_lidar_'+suffix if not suffix.endswith('flag') else 'op440_lidar_go.flag')).exists(),'NO_STALE_LIDAR_'+suffix)
 raw,record_start=start_recorder(label,size)
 launch('guardian',['python3','-u',str(STAGE/'op440_lidar_guardian.py')])
 wait_ready('op440_lidar_guardian_ready.json','guardian',8)
 launch('lidar',['python3','-u',str(STAGE/'op440_lidar_controller.py'),'--op393-authorize-isolated-run'])
 wait_ready('op440_lidar_controller_ready.json','lidar',8)
 need(graph('/tb3_compare/cmd_vel','Publisher')==1 and graph('/cmd_vel_candidate','Publisher')==0,'LIDAR_ONLY_DIRECT_OUTPUT')
 READY.write_text(json.dumps({'ready':True,'mode':'LIDAR_ONLY','time':time.monotonic()}))
 need(pause('unpause'),'LIDAR_PHYSICS_UNPAUSE_AUTHORIZED')
 (ROOT/'op440_lidar_go.flag').write_text('isolated one-shot capture\n')
 first=None;stop=None;initialfront=None
 end=time.monotonic()+145;last_update=time.monotonic()
 while time.monotonic()<end:
  if not live('recorder'):raise RuntimeError('LIDAR_RECORDER_DIED')
  hb=ROOT/'op440_lidar_controller_heartbeat.json'
  if hb.exists():
   try:
    h=json.loads(hb.read_text())
    now=time.monotonic()
    if now-float(h['monotonic_s'])>2.0:raise RuntimeError('LIDAR_HEARTBEAT_STALE')
    if h.get('has_motion') and first is None:first=now;initialfront=h.get('front_m')
    if h.get('stop_reason') and stop is None:stop=now
   except (OSError,ValueError):pass
  res=ROOT/'op440_lidar_controller_result.json'
  if res.exists():
   if stop is None:stop=time.monotonic()
   break
  if time.monotonic()-last_update>=10:
   say('LIDAR_RUN_PROGRESS_SECONDS:',round(time.monotonic()-record_start,1))
   last_update=time.monotonic()
  if not live('lidar'):raise RuntimeError('LIDAR_CONTROLLER_DIED')
  if not live('guardian') and not (ROOT/'op440_lidar_guardian_result.json').exists():raise RuntimeError('LIDAR_GUARDIAN_DIED')
  time.sleep(.14)
 else:raise RuntimeError('LIDAR_SUPERVISOR_TIMEOUT')
 need(pause('pause') and paused(),'LIDAR_GAZEBO_STOPPED')
 result=json.loads((ROOT/'op440_lidar_controller_result.json').read_text())
 need(result.get('reason')=='STOP_OBSTACLE' and result.get('obstacle_stop') is True,'LIDAR_REAL_OBSTACLE_STOP')
 need(result.get('world_pause_command_ok') is True,'LIDAR_CONTROLLER_PAUSE_PROVEN')
 need(1.5<float(result.get('measured_displacement_m',0))<2.10,'LIDAR_DISTANCE_WITHIN_GUARD')
 need(float(result.get('last_front_m',99))<=1.05,'LIDAR_STOP_THRESHOLD_REACHED')
 need(.020<float(result.get('max_speed_mps',0))<.040,'LIDAR_SPEED_0P030')
 need(first is not None and stop is not None and initialfront is not None and 3.0<float(initialfront)<3.3,'LIDAR_X3P4_MOTION_VERIFIED')
 time.sleep(.8);stop_process('recorder')
 clip,seconds=trim_run(label,raw,record_start,first,stop)
 result.update({'result':'PASS','initial_front_m':initialfront,'duration_normal_seconds':seconds,'video':clip.name})
 RUN_RESULT['lidar']=result
 say('OP440_LIDAR_RUN:', 'PASS','CLIP_SECONDS:',round(seconds,2))
 need(pause('pause') and paused(),'PAUSED_AFTER_LIDAR')
 stop_workers();time.sleep(1)
 need(graph('/tb3_compare/cmd_vel','Publisher')==0,'LIDAR_COMMAND_PUBLISHER_CLOSED')
 return clip,seconds

def make_video(ai_clip,ai_sec,lidar_clip,lidar_sec):
 output=ROOT/'PAI_Stage8_Submission_AIvLiDAR_OP440.mp4'
 need(not output.exists(),'NO_SUBMISSION_OVERWRITE')
 total=ai_sec+lidar_sec
 # The user's constraints rule out slow motion, explanatory slides, replay or invented frames.
 # Preserve both full trials if the combined normal-speed duration is <= 3 minutes.
 if 60.0<=total<=179.0:
  mode='TWO_FULL_RUNS_1X';inputs=[ai_clip,lidar_clip]
 else:
  need(60.0<=ai_sec<=180.0,'AI_STANDALONE_1_TO_3_MIN')
  mode='AI_ONLY_1X__LIDAR_SEPARATE_EVIDENCE';inputs=[ai_clip]
 if len(inputs)==2:
  filt='[0:v]setpts=PTS-STARTPTS,format=yuv420p[a];[1:v]setpts=PTS-STARTPTS,format=yuv420p[b];[a][b]concat=n=2:v=1:a=0[v]'
  command=['ffmpeg','-nostdin','-v','error','-n','-i',str(inputs[0]),'-i',str(inputs[1]),'-filter_complex',filt,'-map','[v]','-an','-c:v','libx264','-preset','ultrafast','-crf','24','-pix_fmt','yuv420p','-movflags','+faststart',str(output)]
 else:
  command=['ffmpeg','-nostdin','-v','error','-n','-i',str(inputs[0]),'-c','copy',str(output)]
 r=cmd(command,220)
 if r.returncode:say('SUBMISSION_ENCODE_ERROR:',r.stderr[-1000:])
 need(r.returncode==0 and output.exists(),'SUBMISSION_VIDEO_ENCODE')
 v,d=probe(output)
 need(60<=d<=180 and v.get('codec_name')=='h264' and v.get('width')==1280,'SUBMISSION_1_TO_3_MIN_1X')
 note=ROOT/'PAI_OP440_Submission_Evidence.txt'
 note.write_text('OP440 capture only: no video titles, captions, overlays, replay, slow motion or speed changes.\nMode: '+mode+'\nPlayback rate: 1.000x\nTwo robot runs: AI then LiDAR, if combined.\nAI model SHA256: '+MODEL_SHA+'\nAI inference evidence: '+str(RUN_RESULT.get('ai'))+'\nLiDAR evidence: '+str(RUN_RESULT.get('lidar'))+'\n')
 RUN_RESULT['final_video']={'name':output.name,'seconds':d,'mode':mode,'sha256':sha(output),'playback_rate':1.0}
 say('VIDEO_CONTENT:',mode)
 say('VIDEO_PLAYBACK_RATE: 1.000x')
 say('FINAL_VIDEO_SECONDS:',round(d,2))
 say('FINAL_VIDEO_SHA256:',sha(output))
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
  if (ROOT/'op440_lidar_go.flag').exists():
   try:(ROOT/'op440_lidar_go.flag').unlink()
   except OSError:pass
  if AUTH.exists():
   try:AUTH.unlink()
   except OSError:pass

def main():
 say('=== OP440 0.030 m/s x3.4m AI/LiDAR CAPTURE ===')
 size=preflight()
 ai,ai_s=run_ai(size)
 lidar,lidar_s=run_lidar(size)
 make_video(ai,ai_s,lidar,lidar_s)
 for name,d in SRC_HASH.items():need(sha(SOURCE/name)==d,'AFTER_STAGE7_UNCHANGED_'+name)
 need(sha(SOURCE/'ai_stage7_model.npz')==MODEL_SHA,'AFTER_AI_MODEL_UNCHANGED')
 need(paused(),'END_PAUSED')
 RUN_RESULT['result']='PASS';RUN_RESULT['originals_unchanged']=True
 REPORT.write_text(json.dumps(RUN_RESULT,indent=2,allow_nan=False))
 say('OP440_RESULT: PASS')
 say('MOTION_RELEASE: BLOCKED')
 say('RESULT_REPORT:',REPORT)
if __name__=='__main__':
 failed=False
 try:main()
 except BaseException as e:
  failed=True
  say('OP440_RESULT: BLOCKED_OR_FAIL')
  say('OP440_REASON:',type(e).__name__,str(e))
  RUN_RESULT['result']='BLOCKED_OR_FAIL';RUN_RESULT['error']=type(e).__name__+': '+str(e)
  for name in ('ai','watchdog','lidar','guardian','recorder'):
   path=ROOT/'logs'/('op440_'+name+'.log')
   if path.is_file():
    say('LOG_TAIL_'+name+':')
    for line in path.read_text(errors='replace').splitlines()[-6:]:say(' ',line)
 finally:
  cleanup()
  if not REPORT.exists():
   try:REPORT.write_text(json.dumps(RUN_RESULT,indent=2,allow_nan=False))
   except BaseException:pass
 sys.exit(3 if failed else 0)
