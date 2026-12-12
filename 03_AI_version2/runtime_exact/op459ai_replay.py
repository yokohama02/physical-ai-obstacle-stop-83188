#!/usr/bin/env python3
"""Gazebo Classic state-log replay to MP4; no ROS motion nodes or Twist publishers."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time
import xml.etree.ElementTree as ET
import zlib

ROOT = Path('/tmp')
LOG = ROOT / 'state.log'
VIDEO = ROOT / 'OP459AI_Gazebo_Replay_StepControlled.mp4'
PREVIEW = ROOT / 'OP459AI_preview.png'
REPORT = ROOT / 'OP459AI_Result.json'
EXPECTED = (ROOT / 'OP459AI_state_sha256.txt').read_text('ascii').strip() if (ROOT / 'OP459AI_state_sha256.txt').is_file() else ''
files_to_close = []
processes = {}
report = {'operation': 'OP459AI', 'result': 'SAFE_ABORT', 'replay_only': True,
          'state_log_original_sha256': EXPECTED, 'motion_commands_sent': 0,
          'robot_motion_nodes_started': False, 'physical_robot_command': 'NEVER',
          'production_guardian_auth': 'NOT_APPLICABLE_REPLAY_ONLY'}


def info(text):
    print(text, flush=True)


def call(args, env=None, timeout=12):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          check=False, env=env)


def start(name, argv, env):
    f = (ROOT / (name + '.log')).open('w', encoding='utf-8')
    files_to_close.append(f)
    proc = subprocess.Popen(argv, stdout=f, stderr=subprocess.STDOUT,
                            env=env, start_new_session=True)
    processes[name] = proc
    return proc


def stop(proc):
    if proc is None:
        return True
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGINT)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                return False
    return proc.poll() is not None


def record_check():
    data = LOG.read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED:
        raise RuntimeError('STATE_LOG_SHA256_MISMATCH')
    tree = ET.fromstring(data)
    if tree.tag != 'gazebo_log' or tree.findtext('header/gazebo_version') != '11.10.2':
        raise RuntimeError('INVALID_GAZEBO_LOG_HEADER')
    chunks = tree.findall('chunk')
    if len(chunks) < 2 or any(x.get('encoding') != 'zlib' for x in chunks):
        raise RuntimeError('INVALID_STATE_LOG_CHUNKS')
    raw = [zlib.decompress(base64.b64decode(''.join(x.itertext()).strip())) for x in chunks]
    states = sum(len(re.findall(rb'<state\b', x)) for x in raw[1:])
    if states < 750 or b"<model name='tb3_compare'>" not in raw[0] or not any(b'<sim_time>' in x for x in raw[1:]):
        raise RuntimeError('STATE_LOG_CONTENT_MISSING')
    source = json.loads((ROOT / 'OP458R_Result.json').read_text('utf-8'))
    if (source.get('result') != 'PASS_SIMULATED_AI_EARLY_STOP' or
        source.get('owner_state', {}).get('stop_reason') != 'STOP_AI_RISK' or
        not source.get('guardian_state', {}).get('pause_verified', False) or
        float(source.get('observed_odom_displacement_m', 0)) < 1.5):
        raise RuntimeError('SOURCE_RUN_EVIDENCE_NOT_PASS')
    if source.get('matched_scenario',{}).get('obstacle_x_m') != 3.4 or source.get('owner_state',{}).get('max_command_mps',1) > 0.030001:
        raise RuntimeError('SOURCE_COMPARISON_CONDITIONS_NOT_MET')
    sim_times = re.findall(rb'<sim_time>\s*(\d+)\s+(\d+)\s*</sim_time>', b''.join(raw[1:]))
    if len(sim_times) < 500:
        raise RuntimeError('RECORDED_SIM_TIME_NOT_FOUND')
    times = [int(a)+int(b)*1e-9 for a,b in sim_times]
    recorded_secs = times[-1]-times[0]
    if recorded_secs < 40 or recorded_secs > 160:
        raise RuntimeError('UNEXPECTED_RECORDED_DURATION')
    report['recorded_sim_seconds'] = recorded_secs
    report['recorded_state_initial_sec'] = times[0]
    report['recorded_state_final_sec'] = times[-1]
    report['state_log_bytes'] = len(data)
    report['state_count'] = states
    report['recorded_robot_displacement_m'] = source['observed_odom_displacement_m']
    report['recorded_ai_stop_distance_m'] = source['owner_state']['stop_trigger_front_m']
    info('OP459AI_SOURCE_LOG_XML_ZLIB_AND_AI_EVIDENCE: PASS')


def display_candidates():
    if shutil.which('Xvfb'):
        yield 'Xvfb', ['Xvfb', ':94', '-screen', '0', '1024x768x24', '-ac', '-nolisten', 'tcp']
    for name in ('Xvnc', 'Xtigervnc', 'Xtightvnc'):
        if shutil.which(name):
            yield name, [name, ':94', '-geometry', '1024x768', '-depth', '24',
                         '-SecurityTypes', 'None', '-localhost', '-rfbport', '5994']


def setup_display(env):
    for name, cmd in display_candidates():
        proc = start('OP459AI_display', cmd, env)
        for _ in range(35):
            if proc.poll() is not None:
                break
            try:
                x = call(['xwininfo', '-root'], env, timeout=3)
                if x.returncode == 0:
                    report['display_backend'] = name
                    info('OP459AI_DISPLAY_BACKEND: ' + name)
                    return
            except subprocess.TimeoutExpired:
                pass
            time.sleep(.35)
        stop(proc)
        processes.pop('OP459AI_display', None)
    raise RuntimeError('NO_WORKING_ISOLATED_DISPLAY')


def locate_window(env):
    try:
        q = call(['xwininfo', '-root', '-tree'], env, 8)
        if q.returncode != 0:
            return None
        for line in q.stdout.splitlines():
            m = re.search(r'^\s*(0x[0-9a-fA-F]+)\s+"([^"]+)"\s*:', line)
            if not m or 'gazebo' not in m.group(2).lower():
                continue
            w = call(['xwininfo', '-id', m.group(1)], env, 6)
            if w.returncode != 0 or not re.search(r'^\s*Map State:\s*IsViewable\s*$', w.stdout, re.M):
                continue
            def field(n, text):
                z = re.search(r'^\s*' + re.escape(n) + r':\s*(-?\d+)\s*$', text, re.M)
                return int(z.group(1)) if z else None
            x, y = field('Absolute upper-left X', w.stdout), field('Absolute upper-left Y', w.stdout)
            width, height = field('Width', w.stdout), field('Height', w.stdout)
            root = call(['xwininfo', '-root'], env, 5)
            rootw, rooth = field('Width', root.stdout), field('Height', root.stdout)
            if None in (x, y, width, height, rootw, rooth) or x < 0 or y < 0:
                continue
            width = min(width, rootw-x) // 2 * 2
            height = min(height, rooth-y) // 2 * 2
            if width >= 600 and height >= 420:
                return {'x': x, 'y': y, 'width': width, 'height': height,
                        'window_title': m.group(2)}
    except subprocess.TimeoutExpired:
        pass
    return None


def screenshot_gray(env, rect):
    # Cropped rendered scene to avoid false visual change from GUI timer updates.
    cw = max(200, rect['width'] // 2)
    ch = max(180, rect['height'] // 2)
    x = rect['x'] + (rect['width'] - cw)//2
    y = rect['y'] + (rect['height'] - ch)//2
    argv = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error',
            '-f', 'x11grab', '-video_size', f'{cw}x{ch}',
            '-i', f':94.0+{x},{y}', '-frames:v', '1', '-vf', 'scale=80:60,format=gray',
            '-f', 'rawvideo', '-']
    t = subprocess.run(argv, capture_output=True, timeout=10, env=env)
    if t.returncode != 0 or len(t.stdout) != 4800:
        raise RuntimeError('VISUAL_FRAME_SAMPLE_FAILED')
    return t.stdout


def difference(a,b):
    return round(sum(abs(x-y) for x,y in zip(a,b))/len(a), 4)


def video_check(env):
    if not VIDEO.exists() or VIDEO.stat().st_size < 120000:
        raise RuntimeError('NO_USABLE_REPLAY_MP4')
    p = call(['ffprobe', '-v', 'error', '-show_entries',
              'stream=width,height,avg_frame_rate:format=duration,size',
              '-select_streams', 'v:0', '-of', 'json', str(VIDEO)], env, 20)
    if p.returncode != 0:
        raise RuntimeError('FFPROBE_FAILED')
    d = json.loads(p.stdout)
    seconds = float(d['format']['duration'])
    width = int(d['streams'][0]['width'])
    height = int(d['streams'][0]['height'])
    if not (60.0 <= seconds <= 180.0 and width >= 600 and height >= 420):
        raise RuntimeError('MP4_DURATION_OR_RESOLUTION_INVALID')
    f = call(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel','error', '-y',
              '-ss', '12', '-i', str(VIDEO), '-frames:v', '1', str(PREVIEW)], env, 15)
    if f.returncode != 0 or not PREVIEW.exists() or PREVIEW.stat().st_size < 3000:
        raise RuntimeError('PREVIEW_EXTRACTION_FAILED')
    report['video'] = {'duration_seconds': seconds, 'width': width,
        'height':height, 'bytes':VIDEO.stat().st_size,
        'sha256':hashlib.sha256(VIDEO.read_bytes()).hexdigest(),
        'source':'Recorded Gazebo Classic state.log replay',
        'actual_recorded_simulation_seconds': report.get('recorded_sim_seconds'),
        'includes_pre_and_post_playback_static_sections':True,
        'not_new_simulation':True}
    info('OP459AI_VIDEO_1_TO_3_MIN: PASS')



VIEW_LOG = ROOT / 'OP459AI_view_only_state.log'
FRAME_START = ROOT / 'OP459AI_frame_start.png'
FRAME_STOP = ROOT / 'OP459AI_frame_stop.png'
STATS_TOPIC = '/gazebo/default/world_stats'
PLAY_TOPIC = '/gazebo/default/playback_control'


def prepare_view_copy():
    """Edit one base64 payload while keeping Gazebo's original CDATA log format."""
    original = LOG.read_bytes()
    matches = list(re.finditer(
        rb"(<chunk\s+encoding=['\"]zlib['\"]>\s*<!\[CDATA\[)(.*?)(\]\]>\s*</chunk>)",
        original, re.S))
    if len(matches) < 2:
        raise RuntimeError('SOURCE_CDATA_CHUNKS_UNEXPECTED')
    root_original = ET.fromstring(original)
    chunks = root_original.findall('chunk')
    world = zlib.decompress(base64.b64decode(''.join(chunks[0].itertext()).strip())).decode('utf-8')
    if world.count('<visualize>1</visualize>') != 1 or '<gui' in world:
        raise RuntimeError('UNEXPECTED_SOURCE_VIEW_STRUCTURE')
    world = world.replace('<visualize>1</visualize>', '<visualize>0</visualize>', 1)
    camera = ("  <gui fullscreen='0'>\n"
              "    <camera name='user_camera'>\n"
              "      <pose>1.45 -5.5 3.25 0 0.53 1.57</pose>\n"
              "      <view_controller>orbit</view_controller>\n"
              "    </camera>\n"
              "  </gui>\n")
    if world.count('</world>') != 1:
        raise RuntimeError('WORLD_TAG_NOT_UNIQUE')
    world = world.replace('</world>', camera + '</world>', 1)
    if ET.fromstring(world).find('world/gui/camera') is None:
        raise RuntimeError('VIEW_CAMERA_INSERT_FAILED')
    state_chunks_original = [x.group(0) for x in matches[1:]]
    encoded = base64.b64encode(zlib.compress(world.encode('utf-8'), 6))
    # Do NOT round-trip through ElementTree.tostring: it strips CDATA delimiters.
    first = matches[0]
    derived = original[:first.start(2)] + encoded + original[first.end(2):]
    new_matches = list(re.finditer(
        rb"(<chunk\s+encoding=['\"]zlib['\"]>\s*<!\[CDATA\[)(.*?)(\]\]>\s*</chunk>)",
        derived, re.S))
    if len(new_matches) != len(matches) or [x.group(0) for x in new_matches[1:]] != state_chunks_original:
        raise RuntimeError('GAZEBO_CDATA_STRUCTURE_OR_STATE_CHANGED')
    doc = ET.fromstring(derived)
    check = doc.findall('chunk')
    if len(check) != len(chunks) or any(a.text != b.text for a,b in zip(check[1:],chunks[1:])):
        raise RuntimeError('REPLAY_STATE_SERIES_MODIFIED')
    if zlib.decompress(base64.b64decode(''.join(check[0].itertext()).strip())).decode('utf-8') != world:
        raise RuntimeError('VIEW_COPY_PAYLOAD_MISMATCH')
    VIEW_LOG.write_bytes(derived)
    report['replay_copy'] = {
        'original_sha256': hashlib.sha256(original).hexdigest(),
        'view_copy_sha256': hashlib.sha256(derived).hexdigest(),
        'cdata_chunks_preserved': True,
        'original_all_state_chunks_byte_identical': True,
        'source_unchanged': hashlib.sha256(LOG.read_bytes()).hexdigest() == EXPECTED,
        'only_view_changed': 'initial_camera_pose_and_lidar_visualization'
    }
    info('OP459AI_REPLAY_COPY_CDATA_PRESERVED: PASS')
    info('OP459AI_REPLAY_VIEW_COPY_SOURCE_PRESERVED: PASS')


def playback_cmd(env, body, timeout=9):
    args=['gz','topic','-p',PLAY_TOPIC,'-m',body]
    c=call(args,env,timeout)
    report.setdefault('playback_controls',[]).append({'message':body,'exit':c.returncode,
                                                       'stderr':c.stderr[-900:], 'stdout_tail':c.stdout[-900:]})
    if c.returncode != 0:
        info('OP459AI_PLAYBACK_CONTROL_DIAGNOSTIC: '+repr((c.stdout+' '+c.stderr)[-440:]))
        raise RuntimeError('PLAYBACK_CONTROL_FAILED: '+body+' '+(c.stdout+' '+c.stderr)[-240:])


def snapshot_time(env):
    c=call(['gz','topic','-e',STATS_TOPIC,'-d','3'],env,8)
    txt=c.stdout
    matches=list(re.finditer(r'sim_time\s*\{([^}]*)\}',txt,re.S))
    seconds=[]
    for m in matches:
        s=re.search(r'\bsec:\s*(\d+)',m.group(1))
        ns=re.search(r'\bnsec:\s*(\d+)',m.group(1))
        if s:
            seconds.append(int(s.group(1))+(int(ns.group(1)) if ns else 0)*1e-9)
    if not seconds:
        report.setdefault('world_stats_echo_errors',[]).append({'exit':c.returncode,
          'stdout_tail':txt[-1000:], 'stderr_tail':c.stderr[-1000:]})
        info('OP459AI_WORLD_STATS_DIAGNOSTIC: rc=' + str(c.returncode) + ' stdout=' + repr(txt[-220:]) + ' stderr=' + repr(c.stderr[-220:]))
        raise RuntimeError('WORLD_STATS_SIM_TIME_NOT_READABLE')
    return max(seconds)


def save_frame(env,rect,path):
    c=call(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y',
        '-f','x11grab','-video_size',f"{rect['width']}x{rect['height']}",
        '-i',f":94.0+{rect['x']},{rect['y']}",'-frames:v','1',str(path)],env,12)
    if c.returncode or not path.is_file() or path.stat().st_size < 5000:
        raise RuntimeError('REPLAY_SCREENSHOT_FAILED: '+path.name)



def main():
    env=os.environ.copy()
    env.update({'DISPLAY':':94.0', 'QT_X11_NO_MITSHM':'1',
                'LIBGL_ALWAYS_SOFTWARE':'1','GAZEBO_MODEL_DATABASE_URI':'',
                'GAZEBO_MASTER_URI':'http://127.0.0.1:12419',
                'GAZEBO_IP':'127.0.0.1','HOME':'/tmp',
                'OMP_NUM_THREADS':'1', 'LP_NUM_THREADS':'1'})
    try:
        if env.get('OP459AI_REPLAY_ONLY') != '1':
            raise RuntimeError('REPLAY_ISOLATION_NOT_AUTHORIZED')
        record_check()
        prepare_view_copy()
        topic_help = call(['gz','topic','-h'],env,6)
        topic_help_text = topic_help.stdout + topic_help.stderr
        report['gazebo_topic_cli_help_excerpt'] = topic_help_text[-2000:]
        if topic_help.returncode != 0 or '--echo' not in topic_help_text or '--publish' not in topic_help_text:
            raise RuntimeError('GAZEBO_CLASSIC_TOPIC_CLI_UNCONFIRMED')
        info('OP459AI_CLASSIC_CLI_SYNTAX_PREFLIGHT: PASS')
        for program in ('gzserver','gzclient','gz','xwininfo','ffmpeg','ffprobe'):
            if not shutil.which(program):
                raise RuntimeError('REPLAY_TOOL_MISSING_'+program)
        setup_display(env)
        server=start('OP459AI_gzserver',
                     ['gzserver','--verbose','-u','-p',str(VIEW_LOG)],env)
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            if server.poll() is not None:
                raise RuntimeError('REPLAY_GZSERVER_EXITED')
            try:
                c=call(['gz','topic','-l'],env,5)
                if c.returncode==0 and STATS_TOPIC in c.stdout.splitlines():
                    break
            except subprocess.TimeoutExpired:
                pass
            time.sleep(.5)
        else:
            log_path = ROOT / 'OP459AI_gzserver.log'
            tail = log_path.read_text('utf-8',errors='replace')[-1800:] if log_path.exists() else 'GZSERVER_LOG_MISSING'
            report['replay_world_ready_failure_gzserver_tail'] = tail
            report['replay_world_ready_failure_server_exit'] = server.poll()
            info('OP459AI_REPLAY_SERVER_LOG_TAIL: ' + tail.replace('\n',' | ')[-900:])
            raise RuntimeError('REPLAY_WORLD_NOT_READY')
        info('OP459AI_GAZEBO_REPLAY_WORLD: PASS')
        gui=start('OP459AI_gzclient',['nice','-n','15','gzclient','--verbose'],env)
        deadline=time.monotonic()+40
        rect=None
        while time.monotonic()<deadline:
            if gui.poll() is not None or server.poll() is not None:
                raise RuntimeError('REPLAY_GUI_OR_SERVER_EXITED')
            rect=locate_window(env)
            if rect:
                break
            time.sleep(.6)
        if not rect:
            raise RuntimeError('REPLAY_WINDOW_NOT_FOUND')
        report['capture_rect']=rect
        info('OP459AI_GAZEBO_GUI_WINDOW: PASS')
        time.sleep(2)
        pre=snapshot_time(env)
        report['preflight_time_initial']=pre
        info('OP459AI_TIME_INITIAL: %.3f'%pre)
        # Use step control rather than attempting an unconstrained playback at RTF=0.
        playback_cmd(env,'multi_step: 25')
        time.sleep(.7)
        after=snapshot_time(env)
        report['preflight_time_after_step']=after
        if after-pre<.45:
            raise RuntimeError('REPLAY_TIME_DID_NOT_ADVANCE_ON_STEP')
        info('OP459AI_NUMERICAL_REPLAY_TIME_ADVANCES: PASS')
        playback_cmd(env,'rewind: true')
        playback_cmd(env,'multi_step: 1')
        time.sleep(.5)
        rewound=snapshot_time(env)
        report['preflight_time_after_rewind']=rewound
        if rewound>pre+0.3:
            raise RuntimeError('REPLAY_REWIND_NOT_VERIFIED')
        info('OP459AI_REPLAY_REWIND: PASS')
        # Capture visual starting state only after the log has proven it can play.
        save_frame(env,rect,FRAME_START)
        before=screenshot_gray(env,rect)
        ff=start('OP459AI_ffmpeg', ['nice','-n','15','ffmpeg','-nostdin',
            '-hide_banner','-loglevel','warning','-y','-f','x11grab',
            '-draw_mouse','0','-framerate','5',
            '-video_size',f"{rect['width']}x{rect['height']}",
            '-i',f":94.0+{rect['x']},{rect['y']}",
            '-an','-c:v','libx264','-threads','1','-preset','ultrafast',
            '-crf','25','-pix_fmt','yuv420p','-movflags','+faststart',str(VIDEO)],env)
        time.sleep(2)
        if ff.poll() is not None:
            raise RuntimeError('REPLAY_CAPTURE_START_FAILED')
        begin=time.monotonic()
        # Approximate real-time stepping from the recorded state count/duration.
        step_count=15
        interval=.75
        n_steps=int((report['state_count'] + step_count - 1)//step_count) + 2
        if 5 + n_steps * interval + 5 > 179:
            raise RuntimeError('REPLAY_WOULD_EXCEED_3_MINUTE_LIMIT')
        report['replay_step_count']=n_steps
        report['replay_speed_note']='Approximate 1x, actual replay speed is not calibrated'
        for i in range(n_steps):
            if any(p.poll() is not None for p in (ff,gui,server)):
                raise RuntimeError('REPLAY_RUNTIME_PROCESS_EXITED')
            wait=begin+(i+1)*interval-time.monotonic()
            if wait>0:
                time.sleep(wait)
            if time.monotonic()-begin>175:
                raise RuntimeError('REPLAY_STEPS_TOO_SLOW')
            playback_cmd(env,'multi_step: '+str(step_count),timeout=9)
        time.sleep(1)
        final_time=snapshot_time(env)
        report['final_simulation_time']=final_time
        if final_time < report['recorded_state_final_sec'] - 1.0:
            raise RuntimeError('REPLAY_TIME_NOT_NEAR_RECORDED_END: '+str(final_time))
        info('OP459AI_REPLAY_RECORDED_TIME_END: PASS')
        save_frame(env,rect,FRAME_STOP)
        after_frame=screenshot_gray(env,rect)
        delta=difference(before,after_frame)
        report['scene_difference_start_to_end']=delta
        info('OP459AI_SCENE_DIFFERENCE_START_STOP: '+str(delta))
        if delta<.35:
            raise RuntimeError('SCENE_DIFFERENCE_TOO_SMALL')
        while time.monotonic()-begin<max(60, n_steps*interval+4):
            if any(p.poll() is not None for p in (ff,gui,server)):
                raise RuntimeError('REPLAY_PROCESS_EXITED_DURING_END_FRAME')
            time.sleep(.3)
        if not stop(ff):
            raise RuntimeError('REPLAY_CAPTURE_CLOSE_FAILED')
        video_check(env)
        report['video']['presentation_note']='Stepped replay; exact playback speed not verified, simulation time used for run evidence'
        report['video']['view_copy_lidar_visualization_hidden']=True
        report['video']['view_copy_camera_changed']=True
        info('OP459AI_REPLAY_VIDEO_DURATION_PASS: PASS')
        info('OP459AI_REPLAY_TIME_AND_VISUAL_CHANGE: PASS')
        report['result']='PASS_REPLAY_TIME_AND_VISUAL_CHANGE_REQUIRES_USER_VISUAL_REVIEW'
    except Exception as ex:
        report['error']=type(ex).__name__+': '+str(ex)
        info('OP459AI_SAFE_ABORT: '+report['error'])
    finally:
        for name in ('OP459AI_ffmpeg','OP459AI_gzclient','OP459AI_gzserver','OP459AI_display'):
            report[name+'_cleaned']=stop(processes.get(name))
        for fh in files_to_close:
            try: fh.close()
            except Exception: pass
        if not all(report.get(n+'_cleaned',False) for n in processes):
            report['result']='SAFE_ABORT'
        REPORT.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
        info('OP459AI_VIDEO_FILENAME: '+VIDEO.name if VIDEO.exists() else 'OP459AI_VIDEO_FILENAME: NOT_AVAILABLE')
        info('OP459AI_MOTION_COMMANDS_SENT: 0')
        info('OP459AI_MOTION_RELEASE: BLOCKED')
        info('OP459AI_FINAL: '+report['result'])
    return 0 if report['result'].startswith('PASS_REPLAY_TIME_') else 3


if __name__=='__main__':
    raise SystemExit(main())
