#!/usr/bin/env python3
"""ROS-free unit tests: source integrity and LiDAR decision boundaries."""
import ast,math,json,hashlib
from pathlib import Path
ROOT=Path('/tmp/op440w_payload')
manifest=json.loads((ROOT/'manifest.json').read_text())
for name,digest in manifest.items():
 actual=hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
 assert digest==actual,'SOURCE_HASH_'+name
 ast.parse((ROOT/name).read_text(),filename=name)
print('OP440W_SOURCE_INTEGRITY: PASS',flush=True)
src=ast.parse((ROOT/'op440w_lidar_controller.py').read_text())
funcs=[n for n in src.body if isinstance(n,ast.FunctionDef) and n.name in ('scan_decision','odom_decision')]
assert {f.name for f in funcs}=={'scan_decision','odom_decision'}
ns={'math':math,'OBSTACLE_DISTANCE':1.05,'MAX_SPEED':0.08}
exec(compile(ast.Module(body=funcs,type_ignores=[]),'<pure_decisions>','exec'),ns)
def scan(dist):
 rr=[3.0]*360;rr[180]=dist
 return ns['scan_decision'](-math.pi,2*math.pi/360,.12,3.5,rr)
assert scan(1.049)[0]=='STOP_OBSTACLE'
assert scan(1.05)[0]=='STOP_OBSTACLE'
assert scan(1.0524271726608276)[0]=='CLEAR'
assert scan(1.06)[0]=='CLEAR'
assert ns['odom_decision'](0.,0.,0.030)=='CLEAR'
assert ns['odom_decision'](0.,0.,0.081)=='STOP_OVERSPEED'
assert ns['odom_decision'](0.,0.,float('nan'))=='STOP_INVALID_ODOM'
controller=(ROOT/'op440w_lidar_controller.py').read_text()
guardian=(ROOT/'op440w_lidar_guardian.py').read_text()
runner=(ROOT/'op440w_runner.py').read_text()
for key in ('MAX_LINEAR=0.030','OBSTACLE_DISTANCE=1.05','MAX_SPEED=0.08',
            'MAX_DISPLACEMENT=2.35','MAX_RUN_SECONDS=118.0','SENSOR_TIMEOUT=0.70'):
 assert key in controller,key
assert "'trigger_front_m':node.trigger_front_m" in controller
assert "'LIDAR_TRIGGER_DISTANCE_VERIFIED'" in runner
assert "'CONTROLLER_RESULT_VERIFIED_STOP_OBSTACLE'" in guardian
assert "'CONTROLLER_RESULT_VERIFIED_STOP_OBSTACLE'" in runner
assert "get('trigger_front_m'" in guardian
print('OP440W_OFFLINE_BOUNDARIES: PASS',flush=True)
print('OP440W_STOP_TRIGGER_FIELD: PASS',flush=True)
print('OP440W_GUARDIAN_RESULT_CONTRACT: PASS',flush=True)

# Guardian POST-STOP progression must NEVER relax the running heartbeat guard.
g_ast=ast.parse((ROOT/'op440w_lidar_guardian.py').read_text())
funcs=[n for n in g_ast.body if isinstance(n,ast.FunctionDef) and
       n.name in ('validate_final_result','poststop_wait_timed_out')]
assert len(funcs)==2
gns={'POSTSTOP_RESULT_TIMEOUT':30.0}
exec(compile(ast.Module(body=funcs,type_ignores=[]),'<guardian_pure_decisions>','exec'),gns)
valid={'reason':'STOP_OBSTACLE','obstacle_stop':True,
       'world_pause_command_ok':True,'trigger_front_m':1.0493073463439941}
assert gns['validate_final_result'](valid)
for wrong in [dict(valid,reason='HEARTBEAT_STALE'),
              dict(valid,world_pause_command_ok=False),
              dict(valid,trigger_front_m=1.0524271726608276),
              dict(valid,trigger_front_m=float('nan')),
              dict(valid,trigger_front_m=-0.1)]:
 assert not gns['validate_final_result'](wrong)
assert not gns['poststop_wait_timed_out'](12.01)
assert not gns['poststop_wait_timed_out'](29.9)
assert gns['poststop_wait_timed_out'](30.01)
assert 'MAX_WALL=138.0' in guardian and "time.monotonic()-float(hb['monotonic_s'])>1.2" in guardian
print('OP440W_POSTSTOP_DELAY_AND_FAIL_CLOSED_OFFLINE: PASS',flush=True)

assert "reset_and_position();configure_capture_awake(size);authorize('LIDAR_ONLY')" in runner
assert "DESKTOP_MUST_BE_UNLOCKED_MANUALLY_BEFORE_CAPTURE" in runner
assert "ACTIVE_TEMPORARY_LOCK_INHIBITOR_" in runner
assert "verify_capture_still_clean(size,label)" in runner
assert "restore_desktop_idle()" in runner
assert "X11_SCREENSAVER_TIMER_ZERO" in runner
assert "GAZEBO_WINDOW_PREVIEW_WITHOUT_WHITE_MARKS" in runner
assert "xdotool" not in runner
assert "visual_checked=True" in runner
assert "'-window_id',wid" in runner
assert "if WINDOW_CAPTURE is None:" in runner and "need(paused(),'WINDOW_IDENTIFICATION_WHILE_PAUSED')" in runner
assert "EXACT_ONE_GAZEBO_WINDOW" in runner
assert "WINDOW_ID_AND_GEOMETRY_UNCHANGED" in runner
assert "GAZEBO_WINDOW_PREVIEW_CAPTURE_" in runner
assert "WINDOW_ONLY_RECORDER_READY_" in runner
assert "OP440W_VIDEO_INPUT: VERIFIED_GAZEBO_WINDOW_ONLY" in runner
print('OP440W_WINDOW_CAPTURE_AND_FAIL_CLOSED_GATE: PASS',flush=True)

# OP440W bounded pose verification: never infer success from the substring 3.4.
import ast as _ast
fns=[node for node in _ast.parse(runner).body if isinstance(node,_ast.FunctionDef)
     and node.name in ('parse_obstacle_pose','pose_matches_target')]
assert len(fns)==2
ns={'math':math}
exec(compile(_ast.Module(body=fns,type_ignores=[]),'<pose_pure_tests>','exec'),ns)
parse=ns['parse_obstacle_pose'];match=ns['pose_matches_target']
assert match(parse('3.400000 0.000000 0.000000 0.000000 0.000000 0.000000\n'))
assert match(parse('Requesting state for world [default]...\n3.4 0 0 0 0 0\n'))
assert not match(parse('3.470000 0 0 0 0 0\n'))
assert not match(parse('3.4 0.2 0 0 0 0\n'))
assert not match(parse('3.4 0 0 nan 0 0\n'))
assert parse('no response') is None
assert "for attempt in (1,2)" in runner
assert "need(paused(),'PAUSED_BEFORE_POSE_READ_'+str(attempt))" in runner
assert "OBSTACLE_POSE_READ_TIMEOUT_ATTEMPT" in runner
assert "OBSTACLE_NUMERIC_POSE_X3P4_CONFIRMED" in runner
assert "['gz','model','-w','default','-m','obstacle_box','-p'],32" in runner
print('OP440W_BOUNDED_POSE_READ_AND_NUMERIC_VALIDATION: PASS',flush=True)
