#!/usr/bin/env python3
"""Post-capture title and integrity verification. Never issues ROS/Gazebo commands."""
from pathlib import Path
import json,hashlib,subprocess,math,sys
from PIL import Image,ImageDraw,ImageFont
ROOT=Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')
REPORT=ROOT/'op440w_capture_result.json'
COMPARE=ROOT/'PAI_Stage8_Submission_AIvLiDAR_OP440W.mp4'
FINALREPORT=ROOT/'PAI_OP440W_Final_Video_Report.json'

def require(ok,name):
 print(name+': '+('PASS' if ok else 'BLOCKED'),flush=True)
 if not ok: raise RuntimeError(name)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def probe(p):
 s=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration:stream=codec_name,width,height',
                   '-select_streams','v:0','-of','json',str(p)],text=True,capture_output=True,timeout=35)
 require(s.returncode==0,'FFPROBE_'+p.name)
 data=json.loads(s.stdout)
 return float(data['format']['duration']),data['streams'][0]
def main():
 require(REPORT.is_file() and COMPARE.is_file() and not FINALREPORT.exists(),'UNTOUCHED_FINAL_INPUTS')
 report=json.loads(REPORT.read_text())
 li=report.get('lidar',{})
 vi=report.get('final_video',{})
 gr=li.get('guardian_result',{})
 require(report.get('result')=='PASS' and report.get('originals_unchanged') is True and
         report.get('ai',{}).get('result')=='PASS' and li.get('result')=='PASS' and
         li.get('reason')=='STOP_OBSTACLE' and li.get('obstacle_stop') is True and
         li.get('world_pause_command_ok') is True and
         gr.get('reason')=='CONTROLLER_RESULT_VERIFIED_STOP_OBSTACLE' and
         gr.get('pause_command_ok') is True and
         isinstance(li.get('trigger_front_m'),(int,float)) and
         0<float(li['trigger_front_m'])<=1.05 and
         li.get('measured_displacement_m',0)<2.35,
         'NEW_LIDAR_TRUE_END_TO_END_PASS')
 require(report.get('video_gui_clean_gate',{}).get('result')=='PASS' and
         report['video_gui_clean_gate'].get('method')=='FFMPEG_X11GRAB_WINDOW_ID',
         'GAZEBO_WINDOW_CAPTURE_REPORT_VALID')
 require(vi.get('result')=='PASS' and sha(COMPARE)==vi.get('sha256'),'COMPARISON_INTEGRITY')
 speed=vi.get('playback_rate_lidar')
 require(speed in (1.0,2.0),'KNOWN_PLAYBACK_RATE')
 require(vi.get('mode') == ('AI_1X_LIDAR_1X' if speed==1.0 else 'AI_1X_LIDAR_2X_LABELED'),
         'HONEST_SPEED_LABEL')
 duration,meta=probe(COMPARE)
 require(60<=duration+2<=180 and meta.get('width')==1280 and meta.get('height')==720 and
         meta.get('codec_name')=='h264','TARGET_DURATION_AND_CODEC')
 dst=ROOT/('PAI_FinalTask_83188_AI1x_LiDAR{}x_OP440W.mp4'.format(int(speed)))
 require(not dst.exists(),'OUTPUT_NOT_PREEXISTING')
 title='PAI最終課題_83188'
 path=next((Path(p) for p in (
     '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
     '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc') if Path(p).is_file()),None)
 require(path is not None,'JAPANESE_FONT_PRESENT')
 img=Image.new('RGB',(1280,720),(17,26,43));draw=ImageDraw.Draw(img)
 f=ImageFont.truetype(str(path),56)
 bbox=draw.textbbox((0,0),title,font=f)
 draw.text(((1280-(bbox[2]-bbox[0]))//2-bbox[0],(650-(bbox[3]-bbox[1]))//2-bbox[1]),
           title,fill=(255,255,255),font=f)
 lab='AI 1x  /  LiDAR {}x'.format(int(speed))
 sf=ImageFont.truetype(str(path),27)
 box=draw.textbbox((0,0),lab,font=sf)
 draw.text(((1280-(box[2]-box[0]))//2-box[0],470),lab,fill=(213,226,239),font=sf)
 titlepath=Path('/tmp/PAI_OP440W_title.png')
 require(not titlepath.exists(),'NEW_TITLE_FILE')
 img.save(titlepath)
 filt='[0:v]fps=10,trim=duration=2,setpts=PTS-STARTPTS,format=yuv420p[t];[1:v]fps=10,setpts=PTS-STARTPTS,format=yuv420p[r];[t][r]concat=n=2:v=1:a=0[v]'
 command=['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-n',
   '-loop','1','-framerate','10','-t','2','-i',str(titlepath),'-i',str(COMPARE),
   '-filter_complex',filt,'-map','[v]','-an','-c:v','libx264','-preset','ultrafast',
   '-crf','24','-pix_fmt','yuv420p','-movflags','+faststart',str(dst)]
 p=subprocess.run(command,capture_output=True,text=True,timeout=240)
 if p.returncode: print('ENCODE_ERROR:',p.stderr[-900:],flush=True)
 require(p.returncode==0 and dst.is_file(),'FINAL_TITLE_AND_ACTUAL_RUNS')
 final_duration,v=probe(dst)
 require(60<=final_duration<=180 and abs(final_duration-(duration+2))<0.45 and
         v.get('width')==1280 and v.get('height')==720,'FINAL_VIDEO_DURATION')
 result={'result':'PASS','ai_run':'REUSED_VERIFIED_OP440F','lidar_run':'NEW_OP440W_GAZEBO_WINDOW_ONLY_CAPTURE',
     'lidar_trigger_front_m':li['trigger_front_m'],'lidar_end_front_m':li.get('last_front_m'),
     'lidar_guardian_result_verified':True,'playback_rate_ai':1,
     'playback_rate_lidar':speed,'two_full_runs':True,'window_only_white_marker_precheck_and_live_gate':'PASS','manual_visual_review_required':True,'duration_seconds':final_duration,
     'final_video':dst.name,'final_sha256':sha(dst),'comparison_sha256':sha(COMPARE),
     'historic_op440m_original_result_preserved':True}
 FINALREPORT.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
 print('OP440W_FINAL_VIDEO: PASS',flush=True)
 print('OP440W_FINAL_VIDEO_NAME:',dst.name,flush=True)
 print('OP440W_FINAL_DURATION_S:',round(final_duration,2),flush=True)
 print('OP440W_FINAL_PLAYBACK_LIDAR_X:',speed,flush=True)
if __name__=='__main__':
 try:main()
 except Exception as exc:
  print('OP440W_FINAL_VIDEO: BLOCKED_OR_FAIL',flush=True)
  print('OP440W_FINAL_REASON:',type(exc).__name__,str(exc),flush=True)
  sys.exit(3)
