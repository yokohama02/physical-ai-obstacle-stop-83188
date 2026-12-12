# OP459AI matched comparison, 2.0m -> 3.4m; headless AI run then optional Gazebo replay.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$dl = Join-Path $env:USERPROFILE 'Downloads'
$package = Split-Path -Parent $MyInvocation.MyCommand.Path
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss_fff'
$out = Join-Path $dl ('PAI_OP459AI_' + $stamp)
$disposable = 'pai_op459ai_' + $stamp
$created = $false
$runPass = $false
$videoPass = $false
$originalId = $null
$docker = (Get-Command docker.exe -ErrorAction Stop).Source

function DockerCall([string[]]$arguments) {
    $tmp = Join-Path $env:TEMP ('op459ai_' + [guid]::NewGuid().ToString('N'))
    $stdout = $tmp + '.out'
    $stderr = $tmp + '.err'
    try {
        $p = Start-Process -FilePath $script:docker -ArgumentList $arguments -Wait -PassThru -NoNewWindow `
            -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        $o = if (Test-Path -LiteralPath $stdout) { [IO.File]::ReadAllText($stdout) } else { '' }
        $e = if (Test-Path -LiteralPath $stderr) { [IO.File]::ReadAllText($stderr) } else { '' }
        return @{Code=[int]$p.ExitCode; Out=[string]$o; Err=[string]$e}
    } finally {
        Remove-Item -LiteralPath $stdout,$stderr -Force -ErrorAction SilentlyContinue
    }
}
function ExportEvidence([string]$name) {
    $target = Join-Path $out $name
    $r = DockerCall @('cp',($disposable+':/tmp/'+$name),$target)
    if ($r.Code -eq 0 -and (Test-Path -LiteralPath $target)) {
        Write-Output ('OP459AI_SAVED: '+$target)
        return $true
    }
    Write-Output ('OP459AI_NOT_AVAILABLE: '+$name)
    return $false
}
Write-Output '=== OP459AI MATCHED X3P4 AI VIDEO / HEADLESS RUN + REPLAY ==='
Write-Output 'GAZEBO_ONLY_0P030_MPS_INDEPENDENT_GUARDIAN_REQUIRED'
Write-Output 'REPLAY_PHASE_NO_ROS_NODES_NO_MOTION_COMMANDS'
try {
    $a = DockerCall @('inspect','--format={{.State.Status}}|{{.Id}}|{{.Image}}','pai_ros2')
    if ($a.Code -ne 0) { throw 'ORIGINAL_INSPECT_FAILED' }
    $parts = $a.Out.Trim().Split('|')
    if ($parts.Count -ne 3 -or $parts[0] -ne 'exited' -or
        $parts[1] -notmatch '^[0-9a-f]{64}$' -or $parts[2] -notmatch '^sha256:[0-9a-f]{64}$') {
        throw 'ORIGINAL_CONTAINER_MUST_BE_EXITED'
    }
    $originalId = $parts[1]
    $image = $parts[2]
    Write-Output 'OP459AI_ORIGINAL_PAI_ROS2_EXITED: PASS'
    $expected = @{
        'README.txt' = '89c117f9f61231858692c7ae4235c6e7dce4f7d0e33284012e9c7429b030f021'
        'approach_risk.py' = 'd306c231bbb0abc46156bb0ba0f9213f1b06ca0ab1d6bf847949836ad878593b'
        'approach_risk_model.npz' = '64ec236773fef42ca6f864a9632a811a5f8206cd863e7b496755deb82876c619'
        'op395_logic.py' = 'ba7e1b4a7a33b83219def72a569282db7ee4deb8437045f1d643e47c1e1fd8d8'
        'op458r_graph.py' = '9945a4beac70515d371547b7d40a5dd737092069ffe5df91059c8b784c1607a6'
        'op458r_guardian.py' = '51ca174a16d3ddb7aff0ff3cb4d85e7a82181e50c1d69dc0b6baf1ce4d162d8c'
        'op458r_owner.py' = '5e6fbed5bc97c1ed7f595efb1b154df5e0fe54caab13b90c20e392a6932dd3dd'
        'op458r_runner.py' = '9390c4a3b214c5e47c6d0d9b923fb205070f3c9e0c082e66427ae77e5c941a21'
        'op459ai_drive.sh' = '63247bd29a9f656e6f7fac34460f6a68e111b6d455223a8313d955072fd61896'
        'op459ai_replay.py' = 'ab8a75ba68d956d6cceb02adff0196703abe464d043657b2e0f9f26219a897c1'
        'op459ai_replay.sh' = '91ce80ace68317f90a1648465742ed676624a2c6b5a9fba5b0804e41cb6b0ff5'
        'stage8A2_dynamic_preflight322.world' = '47fbfab92d5b8926801cdb174ffdd54fb63f13cbd87d08a7323772d74eb2acad'
    }
    foreach ($name in $expected.Keys) {
        $path = Join-Path $package $name
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw ('MISSING_SOURCE_'+$name) }
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected[$name]) {
            throw ('SOURCE_HASH_MISMATCH_'+$name)
        }
    }
    Write-Output 'OP459AI_PACKAGE_SOURCE_HASHES: PASS'
    New-Item -ItemType Directory -Path $out -ErrorAction Stop | Out-Null
    $d = DockerCall @('run','-d','--network','none','--name',$disposable,
        '--env','OP458R_SIM_ONLY=1','--env','ROS_DOMAIN_ID=42',
        '--env','ROS_LOCALHOST_ONLY=1','--env','RMW_IMPLEMENTATION=rmw_cyclonedds_cpp',
        '--env','GAZEBO_MASTER_URI=http://127.0.0.1:12419',
        '--env','GAZEBO_IP=127.0.0.1','--env','HOME=/tmp',
        '--entrypoint','sleep',$image,'900')
    if ($d.Code -ne 0 -or $d.Out.Trim() -notmatch '^[0-9a-f]{64}$') {
        throw ('DISPOSABLE_START_FAILED: '+$d.Err)
    }
    $created = $true
    Write-Output 'OP459AI_DISPOSABLE_NETWORK_NONE: PASS'
    foreach ($name in $expected.Keys) {
        $r = DockerCall @('cp',(Join-Path $package $name),($disposable+':/tmp/'+$name))
        if ($r.Code -ne 0) { throw ('PAYLOAD_COPY_FAILED_'+$name+': '+$r.Err) }
    }
    # Phase 1: actual simulator movement, independent Guardian and state recording.
    Write-Output 'OP459AI_PHASE1_HEADLESS_AI_RUN: START'
    $r = DockerCall @('exec',$disposable,'bash','/tmp/op459ai_drive.sh')
    if ($r.Out.Trim()) { Write-Output $r.Out.TrimEnd() }
    if ($r.Err.Trim()) { Write-Output ('OP459AI_PHASE1_DIAGNOSTIC: '+$r.Err.TrimEnd()) }
    foreach ($name in @('OP458R_Result.json','OP458R_graph.json','OP458R_owner.json',
                        'OP458R_guardian_result.json','OP458R_guardian_health.json',
                        'OP458R_gzserver.log','OP458R_owner.log','OP458R_guardian.log')) {
        $null = ExportEvidence $name
    }
    $recordDest = Join-Path $out 'Gazebo_State_Record'
    $cp = DockerCall @('cp',($disposable+':/tmp/OP459AI_Record'),$recordDest)
    if ($cp.Code -eq 0) { Write-Output ('OP459AI_RECORD_DIRECTORY_SAVED: '+$recordDest) }
    if ($r.Code -ne 0) { throw ('HEADLESS_AI_RUN_SAFE_ABORT_RC_'+$r.Code) }
    $resultPath = Join-Path $out 'OP458R_Result.json'
    if (-not (Test-Path -LiteralPath $resultPath)) { throw 'HEADLESS_RESULT_MISSING' }
    $j = Get-Content -LiteralPath $resultPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($j.result -ne 'PASS_SIMULATED_AI_EARLY_STOP' -or
        $j.owner_state.stop_reason -ne 'STOP_AI_RISK' -or
        $j.matched_scenario.obstacle_x_m -ne 3.4 -or
        $j.owner_state.max_command_mps -gt 0.0300001 -or
        $j.observed_odom_displacement_m -lt 1.5 -or
        $j.guardian_state.pause_verified -ne $true -or
        $j.paused_after -ne $true -or $j.recording_verified -ne $true) {
        throw 'HEADLESS_AI_RESULT_NOT_PROVEN'
    }
    $states = @(Get-ChildItem -LiteralPath $recordDest -File -Filter 'state.log' -Recurse -ErrorAction SilentlyContinue)
    if ($states.Count -ne 1 -or $states[0].Length -le 4096) { throw 'STATE_LOG_MISSING_OR_SMALL' }
    # Size may legitimately grow by the 14-byte closing Gazebo XML tag on termination.
    $expectedBytes = [int64]$j.state_log_bytes[0]
    if ($states[0].Length -lt $expectedBytes -or $states[0].Length -gt ($expectedBytes+128)) {
        throw 'STATE_LOG_COPY_SIZE_UNEXPECTED'
    }
    $sha = (Get-FileHash -LiteralPath $states[0].FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Output ('OP459AI_HEADLESS_STATE_LOG_SHA256: '+$sha)
    Write-Output ('OP459AI_HEADLESS_AI_EARLY_STOP_X3P4: PASS')
    $runPass = $true
    # Phase 2: only log replay. No ROS motion nodes or speed publishers.
    $copy = DockerCall @('cp',$states[0].FullName,($disposable+':/tmp/state.log'))
    if ($copy.Code -ne 0) { throw 'REPLAY_INPUT_COPY_FAILED' }
    # SHA evidence file is prepared inside the isolated container; it is not user-supplied.
    $shaFile = Join-Path $out 'OP459AI_state_sha256.txt'
    [IO.File]::WriteAllText($shaFile,($sha+"`n"),[System.Text.Encoding]::ASCII)
    $copy = DockerCall @('cp',$shaFile,($disposable+':/tmp/OP459AI_state_sha256.txt'))
    if ($copy.Code -ne 0) { throw 'REPLAY_SHA_COPY_FAILED' }
    Write-Output 'OP459AI_PHASE2_REPLAY_VIDEO: START'
    $replay = DockerCall @('exec','--env','OP459AI_REPLAY_ONLY=1',$disposable,'bash','/tmp/op459ai_replay.sh')
    if ($replay.Out.Trim()) { Write-Output $replay.Out.TrimEnd() }
    if ($replay.Err.Trim()) { Write-Output ('OP459AI_PHASE2_DIAGNOSTIC: '+$replay.Err.TrimEnd()) }
    foreach ($name in @('OP459AI_Result.json','OP459AI_Gazebo_Replay_StepControlled.mp4',
                        'OP459AI_preview.png','OP459AI_frame_start.png','OP459AI_frame_stop.png',
                        'OP459AI_view_only_state.log','OP459AI_gzserver.log','OP459AI_gzclient.log',
                        'OP459AI_ffmpeg.log','OP459AI_display.log')) {
        $null = ExportEvidence $name
    }
    if ($replay.Code -ne 0) { throw ('REPLAY_ONLY_SAFE_ABORT_RC_'+$replay.Code) }
    $p = Join-Path $out 'OP459AI_Result.json'
    $v = Join-Path $out 'OP459AI_Gazebo_Replay_StepControlled.mp4'
    if (-not (Test-Path -LiteralPath $p) -or -not (Test-Path -LiteralPath $v)) { throw 'REPLAY_RESULT_OR_VIDEO_MISSING' }
    $jr = Get-Content -LiteralPath $p -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($jr.result -notlike 'PASS_REPLAY_TIME_*' -or $jr.motion_commands_sent -ne 0 -or
        $jr.video.duration_seconds -lt 60 -or $jr.video.duration_seconds -gt 180 -or
        $jr.scene_difference_start_to_end -le 0.35) { throw 'REPLAY_RESULT_NOT_PROVEN' }
    if ((Get-FileHash -LiteralPath $v -Algorithm SHA256).Hash.ToLowerInvariant() -ne $jr.video.sha256) {
        throw 'REPLAY_MP4_HASH_MISMATCH'
    }
    Write-Output 'OP459AI_RECORDED_GAZEBO_REPLAY_VIDEO: PASS_REQUIRES_VISUAL_REVIEW'
    $videoPass = $true
} catch {
    Write-Output ('OP459AI_SAFE_ABORT: '+$_.Exception.Message)
} finally {
    if ($created) {
        $rm = DockerCall @('rm','-f',$disposable)
        Write-Output ('OP459AI_DISPOSABLE_REMOVED: '+$(if ($rm.Code -eq 0) {'PASS'} else {'NOT_VERIFIED'}))
        if ($rm.Code -ne 0) { $videoPass = $false }
    }
    if ($null -ne $originalId) {
        $s = DockerCall @('inspect','--format={{.State.Status}}|{{.Id}}','pai_ros2')
        if ($s.Code -eq 0 -and $s.Out.Trim() -eq ('exited|'+$originalId)) {
            Write-Output 'OP459AI_ORIGINAL_PAI_ROS2_UNTOUCHED: PASS'
        } else {
            Write-Output 'OP459AI_ORIGINAL_PAI_ROS2_UNTOUCHED: NOT_VERIFIED'
            $videoPass = $false
        }
    }
    Write-Output 'OP459AI_PHYSICAL_ROBOT_COMMAND: NEVER'
    Write-Output 'OP459AI_MOTION_RELEASE_AFTER_TEST: BLOCKED'
    if ($videoPass) {
        Write-Output 'OP459AI_FINAL: PASS_AI_RUN_AND_REPLAY_VIDEO_AWAIT_VISUAL_REVIEW'
    } elseif ($runPass) {
        Write-Output 'OP459AI_FINAL: PASS_AI_RUN_REPLAY_PENDING_NO_RERUN_REQUIRED'
    } else {
        Write-Output 'OP459AI_FINAL: SAFE_ABORT'
    }
    Write-Output ('OP459AI_EVIDENCE_DIRECTORY: '+$out)
}
if (-not $runPass) { exit 3 }
if (-not $videoPass) { exit 2 }
