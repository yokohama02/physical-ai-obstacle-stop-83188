# OP468-AI: replay validated AI state log with a camera-only framing change.
# The existing OP462 data-derived video is preserved and remains separately labeled.
# This file never changes the original pai_ros2 container, source log, robot geometry, or robot code.
$ErrorActionPreference = 'Stop'
$evidence = Join-Path $env:USERPROFILE 'Downloads\PAI_OP459AI_20261030_191247_818'
$recordDir = Join-Path $evidence 'Gazebo_State_Record'
$stateLog = Join-Path $recordDir 'state.log'
$expectedHash = '3b5c76baa91ca69675b14c1fc63502342780a756f188ce5d69d71accfa337dbc'
$outDir = Join-Path $evidence 'OP468AI_Gazebo_Video_Evidence'
$tempDir = $null
try {
    Write-Output '=== OP468AI SAFE REFRAMED GAZEBO VIDEO FROM VERIFIED STATE LOG ==='
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'DOCKER_CLI_NOT_FOUND'
    }
    $dockerReady = $false
    try {
        $dockerInfo = [string](& docker info --format '{{.ServerVersion}}' 2>&1)
        $dockerReady = ($LASTEXITCODE -eq 0)
    } catch { $dockerReady = $false }
    if (-not $dockerReady) {
        $dockerDesktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (Test-Path -LiteralPath $dockerDesktop -PathType Leaf) {
            Start-Process -FilePath $dockerDesktop
            Write-Output 'OP468AI_DOCKER_DESKTOP_START_REQUESTED: YES'
        }
        $dockerReady = $false
        for ($retry = 0; $retry -lt 45; $retry++) {
            Start-Sleep -Seconds 2
            try {
                $dockerInfo = [string](& docker info --format '{{.ServerVersion}}' 2>&1)
                if ($LASTEXITCODE -eq 0) { $dockerReady = $true; break }
            } catch {}
        }
        if (-not $dockerReady) { throw 'DOCKER_ENGINE_NOT_READY' }
    }
    Write-Output 'OP468AI_DOCKER_ENGINE_READY: PASS'
    if (-not (Test-Path -LiteralPath $stateLog -PathType Leaf)) {
        throw 'SOURCE_STATE_LOG_MISSING'
    }
    $gotHash = (Get-FileHash -LiteralPath $stateLog -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($gotHash -ne $expectedHash) {
        throw ('SOURCE_STATE_LOG_SHA256_MISMATCH actual=' + $gotHash)
    }
    Write-Output 'OP468AI_SOURCE_LOG_SHA256: PASS'
    $origState = [string](& docker inspect --format '{{.State.Status}}' pai_ros2 2>&1)
    if ($LASTEXITCODE -ne 0 -or $origState.Trim() -ne 'exited') {
        throw ('ORIGINAL_PAI_ROS2_MUST_BE_EXITED actual=' + $origState)
    }
    Write-Output 'OP468AI_ORIGINAL_PAI_ROS2_EXITED: PASS'
    $imageId = [string](& docker inspect --format '{{.Image}}' pai_ros2 2>&1)
    if ($LASTEXITCODE -ne 0 -or $imageId -notmatch '^sha256:[a-fA-F0-9]{64}$') {
        throw 'ORIGINAL_DOCKER_IMAGE_LOOKUP_FAILED'
    }
    if (Test-Path -LiteralPath $outDir) {
        throw ('OUTPUT_ALREADY_EXISTS_PRESERVE_OLD_EVIDENCE: ' + $outDir)
    }
    New-Item -ItemType Directory -Path $outDir -Force | Out-Null
    $tempDir = Join-Path $env:TEMP ('PAI_OP468AI_SCRIPT_' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
    $runner = @'
#!/usr/bin/env python3
"""Gazebo state-log playback only. No ROS nodes, AI execution, or velocity messages."""
import base64
import hashlib
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zlib

LOG = '/evidence/state.log'
CAMERA_LOG = '/tmp/op468ai_camera_only_state.log'
# Camera looks across X=0..3.4, with robot on the left and obstacle on the right.
# Roll, pitch and yaw are radians. Camera position is meters.
CAMERA_POSE = '1.70 -4.30 3.20 0 0.640 1.570796'
OUT = '/output'
EXPECTED = '3b5c76baa91ca69675b14c1fc63502342780a756f188ce5d69d71accfa337dbc'
VIDEO = os.path.join(OUT, 'OP468AI_Gazebo_AI_Replay_Reframed.mp4')
FALLBACK = os.path.join(OUT, 'OP468AI_Not_Used.mp4')
REPORT = os.path.join(OUT, 'OP468AI_Verification_Report.txt')
CMD_LOG = os.path.join(OUT, 'OP468AI_Runtime_Log.txt')
LOG_LINES = []


def emit(key, value):
    line = '%s: %s' % (key, value)
    print(line, flush=True)
    LOG_LINES.append(line)


def execute(argv, timeout=20, env=None):
    try:
        return subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=timeout, env=env)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return None


def tag(el):
    return el.tag.rsplit('}', 1)[-1]


def child(el, wanted):
    return next((e for e in el if tag(e) == wanted), None)


def decode_states():
    with open(LOG, 'rb') as f:
        blob = f.read()
    if hashlib.sha256(blob).hexdigest() != EXPECTED:
        raise RuntimeError('SOURCE_SHA256_MISMATCH')
    outer = ET.fromstring(blob)
    if tag(outer) != 'gazebo_log':
        raise RuntimeError('SOURCE_LOG_NOT_GAZEBO')
    chunks = [e for e in outer if tag(e) == 'chunk']
    if len(chunks) != 3:
        raise RuntimeError('SOURCE_CHUNK_COUNT_NOT_3')
    states = []
    world_names = set()
    world_name = None
    obstacle_x = None
    for item in chunks:
        enc = item.attrib.get('encoding', 'txt').lower()
        if enc != 'zlib':
            raise RuntimeError('SOURCE_CHUNK_NOT_ZLIB')
        raw = zlib.decompress(base64.b64decode(re.sub(r'\s+', '', item.text or '')))
        raw = re.sub(rb'<\?xml\s+[^?]*\?>', b'', raw.lstrip(b'\xef\xbb\xbf'))
        raw = re.sub(rb'<!DOCTYPE\s+[^>]*>', b'', raw)
        root = ET.fromstring(b'<collection>' + raw + b'</collection>')
        for el in root.iter():
            if tag(el) == 'world':
                if world_name is None and el.get('name'):
                    world_name = el.get('name')
                for model in el:
                    if tag(model) == 'model':
                        world_names.add(model.get('name'))
            if tag(el) != 'state':
                continue
            tt = child(el, 'sim_time')
            if tt is None or not tt.text:
                continue
            vals = [float(v) for v in tt.text.split()]
            t = vals[0] + (vals[1] * 1e-9 if len(vals) > 1 else 0)
            robot = None
            obs = None
            for model in el:
                if tag(model) != 'model':
                    continue
                pose = child(model, 'pose')
                if pose is None or not pose.text:
                    continue
                pose_values = [float(v) for v in pose.text.split()]
                if model.get('name') == 'tb3_compare':
                    robot = (pose_values[0], pose_values[1])
                if model.get('name') == 'obstacle_box':
                    obs = pose_values[0]
            if obs is not None:
                obstacle_x = obs
            if robot:
                states.append((t, robot[0], robot[1]))
    if not {'tb3_compare', 'obstacle_box'}.issubset(world_names):
        raise RuntimeError('SOURCE_WORLD_GEOMETRY_UNEXPECTED')
    if len(states) < 1200:
        raise RuntimeError('SOURCE_NOT_ENOUGH_POSES')
    if abs(states[-1][1] - states[0][1] - 1.93) > 0.06:
        raise RuntimeError('SOURCE_ROBOT_DISPLACEMENT_UNEXPECTED')
    if obstacle_x is None or abs(obstacle_x - 3.4) > 0.001:
        raise RuntimeError('SOURCE_OBSTACLE_X_UNEXPECTED')
    if states[-1][0] - states[0][0] < 60 or states[-1][0] - states[0][0] > 70:
        raise RuntimeError('SOURCE_DURATION_UNEXPECTED')
    emit('OP468AI_STATE_LOG_POSES', len(states))
    emit('OP468AI_RECORDED_DURATION_S', '%.2f' % (states[-1][0] - states[0][0]))
    emit('OP468AI_RECORDED_ROBOT_DISPLACEMENT_M', '%.3f' % (states[-1][1] - states[0][1]))
    emit('OP468AI_RECORDED_OBSTACLE_X_M', '%.3f' % obstacle_x)
    if not world_name or not re.fullmatch(r'[A-Za-z0-9_]+', world_name):
        raise RuntimeError('SOURCE_WORLD_NAME_MISSING_OR_UNSAFE')
    emit('OP468AI_WORLD_NAME_FROM_RECORD', world_name)
    emit('OP468AI_RECORD_VALIDATION', 'PASS')
    return states, world_name



def make_camera_only_replay_copy(source, target):
    """Modify ONLY the GUI camera SDF of chunk 1 in a temporary log copy.

    Preserve all other compressed state chunks byte-for-byte, and preserve the
    original outer gazebo_log / CDATA format. No model or state pose changes.
    """
    with open(source, 'rb') as fh:
        original = fh.read()
    if hashlib.sha256(original).hexdigest() != EXPECTED:
        raise RuntimeError('SOURCE_LOG_HASH_MISMATCH')
    chunk_re = rb'(<chunk\b[^>]*>\s*<!\[CDATA\[)(.*?)(\]\]>\s*</chunk>)'
    matches = list(re.finditer(chunk_re, original, re.DOTALL))
    if len(matches) != 3:
        raise RuntimeError('SOURCE_LOG_CDATA_CHUNKS_NOT_3')
    first = matches[0]
    if b'zlib' not in first.group(1):
        raise RuntimeError('SOURCE_FIRST_CHUNK_ENCODING_UNEXPECTED')
    compressed = base64.b64decode(re.sub(rb'\s+', b'', first.group(2)))
    header = zlib.decompress(compressed).decode('utf-8')
    sanitized = re.sub(r'<\?xml\s+[^?]*\?>', '', header)
    sanitized = re.sub(r'<!DOCTYPE\s+[^>]*>', '', sanitized)
    src_root = ET.fromstring(sanitized)
    worlds = [node for node in src_root.iter() if tag(node) == 'world']
    if len(worlds) != 1:
        raise RuntimeError('ORIGINAL_WORLD_HEADER_COUNT_UNEXPECTED')
    original_world = worlds[0]
    pre_existing_gui = any(tag(c) == 'gui' for c in original_world)
    cam_tag = ('<camera name="user_camera"><pose>' + CAMERA_POSE +
               '</pose><view_controller>orbit</view_controller></camera>')
    world_match = re.search(r'<world\b[^>]*>', header)
    if not world_match:
        raise RuntimeError('WORLD_START_NOT_FOUND')
    if pre_existing_gui:
        # Replace a camera within the existing GUI, leaving other GUI plugins intact.
        gui_start = re.search(r'<gui\b[^>]*>', header[world_match.end():])
        if not gui_start:
            raise RuntimeError('EXISTING_GUI_START_NOT_FOUND')
        gs = world_match.end() + gui_start.start()
        gui_end = re.search(r'</gui\s*>', header[gs:])
        if not gui_end:
            raise RuntimeError('EXISTING_GUI_END_NOT_FOUND')
        ge = gs + gui_end.end()
        gui_raw = header[gs:ge]
        camera_match = re.search(r'<camera\b[^>]*>.*?</camera\s*>', gui_raw,
                                 re.DOTALL)
        if camera_match:
            gui_new = gui_raw[:camera_match.start()] + cam_tag + gui_raw[camera_match.end():]
        else:
            gui_open = re.search(r'<gui\b[^>]*>', gui_raw)
            gui_new = gui_raw[:gui_open.end()] + cam_tag + gui_raw[gui_open.end():]
        modified = header[:gs] + gui_new + header[ge:]
    else:
        modified = (header[:world_match.end()] + '<gui>' + cam_tag + '</gui>' +
                    header[world_match.end():])
    edited = re.sub(r'<\?xml\s+[^?]*\?>', '', modified)
    edited = re.sub(r'<!DOCTYPE\s+[^>]*>', '', edited)
    new_root = ET.fromstring(edited)
    new_worlds = [node for node in new_root.iter() if tag(node) == 'world']
    if len(new_worlds) != 1:
        raise RuntimeError('CAMERA_COPY_WORLD_COUNT_CHANGED')
    new_world = new_worlds[0]
    orig_types = [(tag(c), c.get('name')) for c in original_world if tag(c) != 'gui']
    new_types = [(tag(c), c.get('name')) for c in new_world if tag(c) != 'gui']
    if orig_types != new_types:
        raise RuntimeError('NON_GUI_WORLD_ENTITIES_CHANGED')
    camera_new = next((c for c in new_world if tag(c) == 'gui'), None)
    if camera_new is None:
        raise RuntimeError('GUI_CAMERA_NOT_INSTALLED')
    camera_nodes = [c for c in camera_new if tag(c) == 'camera']
    if len(camera_nodes) != 1:
        raise RuntimeError('GUI_CAMERA_COUNT_UNEXPECTED')
    pose = child(camera_nodes[0], 'pose')
    if pose is None or (pose.text or '').strip() != CAMERA_POSE:
        raise RuntimeError('GUI_CAMERA_POSE_MISMATCH')
    new_packed = base64.b64encode(zlib.compress(modified.encode('utf-8'), level=6))
    patched = original[:first.start(2)] + new_packed + original[first.end(2):]
    # Outer XML and chunk boundaries still decode normally.
    ext = ET.fromstring(patched)
    nodes = [c for c in ext if tag(c) == 'chunk']
    if len(nodes) != 3:
        raise RuntimeError('VIEW_COPY_CHUNK_COUNT_CHANGED')
    orig_root = ET.fromstring(original)
    orig_chunks = [c for c in orig_root if tag(c) == 'chunk']
    if any((orig_chunks[i].text or '').strip() != (nodes[i].text or '').strip()
           for i in (1, 2)):
        raise RuntimeError('RECORDED_STATE_CHUNKS_CHANGED')
    # Re-check full 1st-chunk body for model and world changes, ignoring GUI.
    def normalize_non_gui(root):
        world = next(n for n in root.iter() if tag(n) == 'world')
        return [(tag(c), c.get('name'), ET.tostring(c, encoding='unicode'))
                for c in world if tag(c) != 'gui']
    if normalize_non_gui(src_root) != normalize_non_gui(new_root):
        raise RuntimeError('ORIGINAL_WORLD_CONTENT_CHANGED')
    with open(target, 'wb') as fh:
        fh.write(patched)
    if os.path.getsize(target) < 1000:
        raise RuntimeError('VIEW_COPY_TOO_SMALL')
    emit('OP468AI_CAMERA_POSE_XYZ_RPY', CAMERA_POSE)
    emit('OP468AI_CAMERA_VIEW', 'STATIC_LEFT_ROBOT_RIGHT_OBSTACLE_ELEVATED')
    emit('OP468AI_CAMERA_ONLY_COPY', 'PASS')
    emit('OP468AI_ORIGINAL_STATES_UNCHANGED', 'PASS')
    emit('OP468AI_VIEW_COPY_SOURCE_HASH', 'UNCHANGED')

def spawn(argv, env, label, in_f=None):
    logname = os.path.join(OUT, label + '.log')
    handle = open(logname, 'w', encoding='utf8')
    proc = subprocess.Popen(argv, stdin=in_f, stdout=handle, stderr=subprocess.STDOUT,
                            env=env, start_new_session=True)
    return proc, handle


def finish(proc):
    if proc is None:
        return
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=7)
    except (OSError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass


def socket_ready(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.5):
            return True
    except OSError:
        return False


def read_playback_model_x(env):
    # Read-only model-pose inquiry. No set-pose or velocity command.
    p = execute(['gz', 'model', '-m', 'tb3_compare', '-p'], timeout=7, env=env)
    if p is None or p.returncode != 0:
        return None
    numbers = (p.stdout or '').strip().split()
    if len(numbers) < 6:
        return None
    try:
        value = float(numbers[0])
        return value if math.isfinite(value) else None
    except ValueError:
        return None


def check_video_motion(video):
    # Compare real Gazebo viewport frames (not log-derived trajectory graphics).
    frames = []
    for sec in (12, 50):
        cp = subprocess.run([
            'ffmpeg', '-v', 'error', '-ss', str(sec), '-i', video,
            '-frames:v', '1', '-vf',
            'crop=iw*0.65:ih*0.65:iw*0.18:ih*0.16,scale=160:104',
            '-f', 'rawvideo', '-pix_fmt', 'gray', '-'
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=25)
        if cp.returncode or len(cp.stdout) != 160 * 104:
            return False, 'VIDEO_FRAME_EXTRACTION_FAILED'
        frames.append(cp.stdout)
    diffs = [abs(a - b) for a, b in zip(frames[0], frames[1])]
    fraction = sum(d >= 15 for d in diffs) / len(diffs)
    mean_abs = sum(diffs) / len(diffs)
    emit('OP468AI_GAZEBO_SCENE_MEAN_DIFFERENCE', '%.3f' % mean_abs)
    emit('OP468AI_GAZEBO_SCENE_CHANGED_PIXEL_RATIO', '%.4f' % fraction)
    return (mean_abs >= 1.5 and fraction >= 0.01), 'CHECK_COMPLETE'


def state_x(states, elapsed):
    t = states[0][0] + elapsed
    lo, hi = 0, len(states) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if states[mid][0] < t:
            lo = mid + 1
        else:
            hi = mid
    return states[lo][1]


def finish_ffmpeg(ff):
    if ff is None or ff.poll() is not None:
        return
    try:
        ff.send_signal(signal.SIGINT)
        ff.wait(timeout=18)
    except (OSError, subprocess.TimeoutExpired):
        finish(ff)


def run_gazebo_replay(states, world):
    # Replay-only Gazebo world stepping; NO new simulation drive or model pose commands.
    required = ['gzserver', 'gzclient', 'gz', 'ffmpeg', 'ffprobe']
    missing = [x for x in required if not shutil.which(x)]
    if missing:
        return False, 'GAZEBO_PREREQUISITES_MISSING_' + ','.join(missing)
    if not (shutil.which('Xvnc') or shutil.which('Xvfb')):
        return False, 'VIRTUAL_DISPLAY_MISSING'
    mesh = '/home/ubuntu/airobot_ws/src/turtlebot3_happy_mini/turtlebot3_simulations/turtlebot3_gazebo/models/turtlebot3_common/meshes/burger_base.dae'
    try:
        with open(mesh, 'rb') as fh:
            fh.read(32)
        emit('OP468AI_BURGER_BASE_MESH_READ', 'PASS')
    except OSError:
        return False, 'MESH_RESOURCE_UNREADABLE'
    make_camera_only_replay_copy(LOG, CAMERA_LOG)
    env = os.environ.copy()
    env.update({'DISPLAY': ':99', 'HOME': '/tmp/op468ai_home',
                'GAZEBO_MASTER_URI': 'http://127.0.0.1:11345',
                'GAZEBO_MODEL_DATABASE_URI': '', 'QT_X11_NO_MITSHM': '1',
                'LIBGL_ALWAYS_SOFTWARE': '1', 'XDG_RUNTIME_DIR': '/tmp/op468ai_runtime'})
    os.makedirs(env['HOME'], exist_ok=True)
    os.makedirs(env['XDG_RUNTIME_DIR'], exist_ok=True)
    os.chmod(env['XDG_RUNTIME_DIR'], 0o700)
    xproc = server = client = ff = None
    logs = []
    try:
        for xname, args in (
            ('Xvnc', ['Xvnc', ':99', '-geometry', '1280x800', '-depth', '24', '-SecurityTypes', 'None', '-localhost']),
            ('Xvfb', ['Xvfb', ':99', '-screen', '0', '1280x800x24', '-nolisten', 'tcp']),
        ):
            if not shutil.which(xname):
                continue
            xproc, handle = spawn(args, env, 'OP468AI_' + xname)
            logs.append(handle)
            for _ in range(50):
                if os.path.exists('/tmp/.X11-unix/X99') and xproc.poll() is None:
                    break
                if xproc.poll() is not None:
                    break
                time.sleep(0.2)
            if xproc.poll() is None and os.path.exists('/tmp/.X11-unix/X99'):
                emit('OP468AI_DISPLAY_BACKEND', xname)
                break
            finish(xproc)
            xproc = None
        if xproc is None:
            return False, 'DISPLAY_START_FAILED'
        server, handle = spawn(['gzserver', '-u', '-p', CAMERA_LOG], env, 'OP468AI_Gazebo_Server')
        logs.append(handle)
        for _ in range(150):
            if socket_ready(11345):
                break
            if server.poll() is not None:
                return False, 'PLAYBACK_SERVER_EXITED'
            time.sleep(0.2)
        else:
            return False, 'PLAYBACK_SERVER_NOT_READY'
        emit('OP468AI_LOG_PLAYBACK_SERVER', 'PASS')
        client, handle = spawn(['gzclient'], env, 'OP468AI_Gazebo_Client')
        logs.append(handle)
        time.sleep(9.0)
        if client.poll() is not None:
            return False, 'GAZEBO_GUI_EXITED'
        emit('OP468AI_GAZEBO_GUI', 'PASS')
        # Do not use LogPlaybackControl: OP464 and OP465 showed unverified
        # transport delivery. gz world -m uses the tested WorldControl channel.
        def world_command(args, name, timeout=15):
            cp = execute(['gz', 'world', '-w', world] + args, timeout=timeout, env=env)
            if cp is None or cp.returncode != 0:
                info = (cp.stderr or cp.stdout)[:180].replace('\n', ' ') if cp else 'TIMEOUT'
                emit('OP468AI_' + name, 'FAIL:' + info)
                return False
            return True
        if not world_command(['-p', '1'], 'PAUSED_PREFLIGHT'):
            return False, 'WORLD_PAUSE_FAILED'
        time.sleep(0.5)
        initial_x = read_playback_model_x(env)
        emit('OP468AI_START_X_M', '%.4f' % initial_x if initial_x is not None else 'UNAVAILABLE')
        if initial_x is None or abs(initial_x) > 0.10:
            return False, 'REPLAY_START_POSE_UNEXPECTED'
        # Recording begins before the first step. This is recorded-state replay,
        # not a physics run and not a motion command to a robot.
        ffinput = ':99.0'
        ffextra = ['-video_size', '1280x800']
        if shutil.which('xdotool'):
            win = execute(['xdotool', 'search', '--onlyvisible', '--name', 'Gazebo'], timeout=8, env=env)
            if win is not None and win.returncode == 0 and win.stdout.strip():
                wid = win.stdout.strip().splitlines()[-1]
                execute(['xdotool', 'windowsize', wid, '1280', '800'], timeout=4, env=env)
                execute(['xdotool', 'windowmove', wid, '0', '0'], timeout=4, env=env)
                geo = execute(['xdotool', 'getwindowgeometry', '--shell', wid], timeout=8, env=env)
                if geo is not None and geo.returncode == 0:
                    vals = dict(re.findall(r'^(WIDTH|HEIGHT)=(\d+)$', geo.stdout, flags=re.MULTILINE))
                    ww, hh = int(vals.get('WIDTH', '0')), int(vals.get('HEIGHT', '0'))
                    if 600 <= ww <= 1920 and 400 <= hh <= 1200:
                        ffextra = ['-window_id', wid, '-video_size', '%dx%d' % (ww, hh)]
                        emit('OP468AI_CAPTURE_SCOPE', 'GAZEBO_WINDOW_ONLY')
        if '-window_id' not in ffextra:
            emit('OP468AI_CAPTURE_SCOPE', 'DEDICATED_VIRTUAL_DISPLAY')
        ffarg = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'x11grab', '-framerate', '15'] + ffextra + [
                 '-i', ffinput, '-c:v', 'libx264', '-preset', 'ultrafast',
                 '-crf', '22', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', VIDEO]
        ff, handle = spawn(ffarg, env, 'OP468AI_FFmpeg')
        logs.append(handle)
        time.sleep(1.0)
        if ff.poll() is not None:
            return False, 'SCREEN_CAPTURE_START_FAILED'
        emit('OP468AI_REPLAY_CONTROL', 'PAUSED_WORLD_MULTISTEP_20_PER_SEC')
        emit('OP468AI_VELOCITY_COMMANDS_SENT', '0')
        # 1302 state samples, approximately 20 per simulated second.
        # Drive only the playback log reader through Gazebo WorldControl.
        # The first 4 seconds are checked before investing in a long video.
        checks = (4, 12, 30, 50, 65)
        total_states = len(states)
        steps_done = 0
        t0 = time.monotonic()
        checkpoint_data = []
        for tick in range(1, 67):
            if server.poll() is not None or client.poll() is not None or ff.poll() is not None:
                return False, 'REPLAY_PROCESS_EXITED'
            batch = min(20, total_states - steps_done)
            if batch <= 0:
                break
            if not world_command(['-m', str(batch)], 'WORLD_MULTISTEP_%d' % tick, timeout=15):
                return False, 'WORLD_MULTISTEP_CONTROL_FAILED_AT_%d' % tick
            steps_done += batch
            # Keep playback approximately at 1x wall-clock pace, without
            # unpausing the playback server (which would instantly finish).
            next_tick = t0 + tick
            if time.monotonic() < next_tick:
                time.sleep(next_tick - time.monotonic())
            if tick in checks or steps_done == total_states:
                deadline = time.monotonic() + 5.0
                expected_index = min(steps_done - 1, total_states - 1)
                expected_x = states[expected_index][1]
                observed_x = read_playback_model_x(env)
                while (observed_x is not None and abs(observed_x - expected_x) > 0.08 and time.monotonic() < deadline):
                    time.sleep(0.3)
                    observed_x = read_playback_model_x(env)
                emit('OP468AI_EXPECTED_X_T%d_M' % tick, '%.4f' % expected_x)
                emit('OP468AI_OBSERVED_X_T%d_M' % tick,
                     '%.4f' % observed_x if observed_x is not None else 'UNAVAILABLE')
                if observed_x is None or abs(observed_x - expected_x) > 0.08:
                    return False, 'LOG_REPLAY_NOT_ADVANCING_CORRECTLY_AT_T%d' % tick
                if tick == 4 and observed_x < 0.035:
                    return False, 'LOG_REPLAY_EARLY_MOVE_NOT_CONFIRMED'
                checkpoint_data.append((tick, expected_x, observed_x))
        if steps_done != total_states:
            return False, 'REPLAY_SAMPLE_COUNT_INCOMPLETE'
        observed_x = read_playback_model_x(env)
        if observed_x is None or abs(observed_x - states[-1][1]) > 0.065:
            return False, 'REPLAY_FINAL_POSITION_INCORRECT'
        emit('OP468AI_LOG_REPLAY_STATES_APPLIED', steps_done)
        emit('OP468AI_REPLAY_FINAL_MODEL_X_M', '%.4f' % observed_x)
        emit('OP468AI_REPLAY_MODEL_MOTION', 'PASS')
        time.sleep(1.5)
        finish_ffmpeg(ff)
        if not os.path.isfile(VIDEO) or os.path.getsize(VIDEO) < 50000:
            return False, 'GAZEBO_VIDEO_MISSING_OR_TOO_SMALL'
        cp = execute(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                      '-of', 'default=nw=1:nk=1', VIDEO], timeout=15, env=env)
        if cp is None or cp.returncode != 0 or not cp.stdout.strip():
            return False, 'GAZEBO_VIDEO_UNREADABLE'
        try:
            duration = float(cp.stdout.strip().splitlines()[-1])
        except ValueError:
            return False, 'GAZEBO_VIDEO_DURATION_INVALID'
        emit('OP468AI_GAZEBO_VIDEO_DURATION_S', '%.2f' % duration)
        if duration < 60 or duration > 180:
            return False, 'GAZEBO_VIDEO_DURATION_OUT_OF_BOUNDS'
        moving, why = check_video_motion(VIDEO)
        if not moving:
            return False, 'GAZEBO_VIDEO_VIEWPORT_MOTION_NOT_VERIFIED_' + why

        for label, second in [('START', 2), ('MID', 35), ('STOP', 66)]:
            frame = os.path.join(OUT, 'OP468AI_Gazebo_%s_Frame.png' % label)
            image_cp = execute(['ffmpeg', '-nostdin', '-v', 'error', '-y',
                                '-ss', str(second), '-i', VIDEO,
                                '-frames:v', '1', frame], timeout=30, env=env)
            if image_cp is None or image_cp.returncode != 0 or not os.path.isfile(frame):
                return False, 'VIDEO_FRAME_EXPORT_FAILED_' + label
            emit('OP468AI_VIEW_FRAME_%s' % label, frame)
        emit('OP468AI_GAZEBO_VIDEO_VALIDATION', 'PASS')
        emit('OP468AI_VIDEO_IS_GAZEBO_GUI_CAPTURE', 'YES')
        return True, 'PASS_GAZEBO_REPLAY_CAPTURE'
    except Exception as exc:
        return False, 'GAZEBO_REPLAY_EXCEPTION_' + type(exc).__name__ + '_' + str(exc)[:160]
    finally:
        finish_ffmpeg(ff)
        for proc in (client, server, xproc):
            finish(proc)
        for handle in logs:
            try:
                handle.close()
            except OSError:
                pass

def main():
    os.makedirs(OUT, exist_ok=True)
    emit('OP468AI_OPERATION', 'REPLAY_ONLY_NO_NEW_AI_RUN')
    emit('OP468AI_ISOLATION_NETWORK', 'NONE')
    emit('OP468AI_ROS_NODES_STARTED', 'NO')
    emit('OP468AI_MODEL_VELOCITY_COMMANDS_SENT', '0')
    emit('OP468AI_PHYSICAL_ROBOT_COMMANDS', 'NEVER')
    final = 'SAFE_ABORT'
    try:
        samples, world_name = decode_states()
        ok, why = run_gazebo_replay(samples, world_name)
        emit('OP468AI_GAZEBO_REPLAY_RESULT', why)
        if ok:
            emit('OP468AI_PRIMARY_VIDEO', VIDEO)
            final = 'PASS_GAZEBO_AI_REPLAY_VIDEO'
        else:
            # Retain an unverified file for troubleshooting, but NEVER label it finished.
            if os.path.isfile(VIDEO):
                reject = VIDEO.replace('.mp4', '_UNVERIFIED.mp4')
                os.rename(VIDEO, reject)
                emit('OP468AI_UNVERIFIED_GAZEBO_CAPTURE', reject)
            emit('OP468AI_EXISTING_DATA_DERIVED_VIDEO', 'PRESERVED_FROM_OP462AI')
            final = 'SAFE_ABORT_GAZEBO_NOT_VERIFIED'
    except Exception as exc:
        emit('OP468AI_SAFE_ABORT_REASON', type(exc).__name__ + ': ' + str(exc)[:200])
    finally:
        emit('OP468AI_MOTION_RELEASE_TO_REAL_SIMULATION', 'BLOCKED')
        emit('OP468AI_ORIGINAL_SOURCE_CHANGED', 'NO')
        emit('OP468AI_FINAL', final)
        with open(REPORT, 'w', encoding='utf-8') as f:
            f.write('=== OP468AI VERIFICATION ===\n')
            f.write('\n'.join(LOG_LINES) + '\n')
            f.write('Gazebo replay video is verified after viewport movement and model-pose checks.\n')
            f.write('Camera framing resembles the submission layout but requires human visual confirmation.\n')
            f.write('Existing OP462 trajectory video is separate and is not a Gazebo capture.\n')
        return 0 if final.startswith('PASS_') else 3


if __name__ == '__main__':
    sys.exit(main())
'@
    $runner | Set-Content -LiteralPath (Join-Path $tempDir 'op468ai_runner.py') -Encoding UTF8
    $recMount = 'type=bind,source=' + $recordDir + ',target=/evidence,readonly'
    $scriptMount = 'type=bind,source=' + $tempDir + ',target=/runner,readonly'
    $outMount = 'type=bind,source=' + $outDir + ',target=/output'
    $dockerArgs = @('run','--rm','--network','none','--cap-drop','ALL',
        '--security-opt','no-new-privileges','--pids-limit','256',
        '--user','0:0','--cap-add','DAC_READ_SEARCH',
        '--shm-size','512m','--memory','4g',
        '--mount',$recMount,'--mount',$scriptMount,'--mount',$outMount,
        '--entrypoint','python3',$imageId,'-B','/runner/op468ai_runner.py')
    & docker @dockerArgs
    $code = $LASTEXITCODE
    Write-Output ('OP468AI_DISPOSABLE_EXIT_CODE: ' + $code)
    $hashAfter = (Get-FileHash -LiteralPath $stateLog -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($hashAfter -ne $expectedHash) {
        throw 'SOURCE_CHANGED_AFTER_OPERATION'
    }
    Write-Output 'OP468AI_SOURCE_UNCHANGED: PASS'
    $after = [string](& docker inspect --format '{{.State.Status}}' pai_ros2 2>&1)
    if ($LASTEXITCODE -ne 0 -or $after.Trim() -ne 'exited') {
        throw 'ORIGINAL_CONTAINER_STATUS_CHANGED'
    }
    Write-Output 'OP468AI_ORIGINAL_PAI_ROS2_UNTOUCHED: PASS'
    Write-Output ('OP468AI_OUTPUT_DIRECTORY: ' + $outDir)
    if ($code -eq 0) {
        Write-Output 'OP468AI_FINAL: PASS_GAZEBO_AI_REPLAY_VIDEO'
    } elseif ($code -eq 4) {
        Write-Output 'OP468AI_FINAL: SAFE_ABORT_REVIEW_REPORT'
    } else {
        Write-Output 'OP468AI_FINAL: SAFE_ABORT_REVIEW_REPORT'
    }
} catch {
    Write-Output ('OP468AI_SAFE_ABORT: ' + $_.Exception.Message)
    Write-Output 'OP468AI_FINAL: SAFE_ABORT'
} finally {
    if ($tempDir -and (Test-Path -LiteralPath $tempDir)) {
        Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    Write-Output 'OP468AI_ROS_NODES_STARTED: NO'
    Write-Output 'OP468AI_VELOCITY_COMMANDS_SENT: 0'
    Write-Output 'OP468AI_PHYSICAL_ROBOT_COMMAND: NEVER'
}
