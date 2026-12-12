# OP473-AI: Validate existing clean Gazebo MP4 using motion within the robot scene,
# then combine the clean AI footage (1x) and the other original recording (2x).
# Read-only inputs; no Gazebo launch, ROS node, model command or real robot action.
$ErrorActionPreference = 'Stop'
$base = Join-Path $env:USERPROFILE 'Downloads\PAI_OP459AI_20261030_191247_818'
$stateLog = Join-Path $base 'Gazebo_State_Record\state.log'
$inputDir = Join-Path $base 'OP471AI_Clean_And_Combined_Video'
$cleanSource = Join-Path $inputDir 'OP471AI_Gazebo_AI_Clean_1x_UNVERIFIED.mp4'
$outDir = Join-Path $base 'OP477AI_ID83188_Submission_Video'
$expectedHash = '3b5c76baa91ca69675b14c1fc63502342780a756f188ce5d69d71accfa337dbc'
$tempDir = $null
try {
    Write-Output '=== OP477AI FIRST-SUBMISSION VIDEO: ACCOUNT-ID TITLE AND TRIM LEGACY TITLE ==='
    if (!(Test-Path -LiteralPath $stateLog -PathType Leaf)) { throw 'ORIGINAL_STATE_LOG_NOT_FOUND' }
    if (!(Test-Path -LiteralPath $cleanSource -PathType Leaf)) { throw 'OP471AI_UNVERIFIED_VIDEO_NOT_FOUND' }
    $sourceHash = (Get-FileHash -LiteralPath $stateLog -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($sourceHash -ne $expectedHash) { throw 'ORIGINAL_STATE_LOG_HASH_CHANGED' }
    Write-Output 'OP477AI_ORIGINAL_STATE_LOG_HASH: PASS'
    $cleanHash = (Get-FileHash -LiteralPath $cleanSource -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Output ('OP477AI_CLEAN_INPUT_SHA256: ' + $cleanHash)
    if ($cleanHash -ne 'd963abcef2c2c79190fe50652ba9e02ccdbeb6f52cbe312b9657e6fcba4b4087') { throw 'CLEAN_SOURCE_VIDEO_HASH_MISMATCH' }
    if (!(Get-Command docker -ErrorAction SilentlyContinue)) { throw 'DOCKER_CLI_NOT_FOUND' }
    $ready = $false
    for ($i=0; $i -lt 45; $i++) {
        try {
            $v = & docker info --format '{{.ServerVersion}}' 2>$null
            if ($LASTEXITCODE -eq 0 -and $v) { $ready = $true; break }
        } catch { }
        if ($i -eq 0) {
            $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
            if (Test-Path $desktop) { Start-Process -FilePath $desktop }
        }
        Start-Sleep -Seconds 2
    }
    if (!$ready) { throw 'DOCKER_ENGINE_NOT_READY' }
    Write-Output 'OP477AI_DOCKER_ENGINE_READY: PASS'
    $state = [string](& docker inspect --format '{{.State.Status}}' pai_ros2 2>&1)
    if ($LASTEXITCODE -ne 0 -or $state.Trim() -ne 'exited') { throw ('ORIGINAL_PAI_ROS2_NOT_EXITED: '+$state) }
    Write-Output 'OP477AI_ORIGINAL_PAI_ROS2_EXITED: PASS'
    $imageId = [string](& docker inspect --format '{{.Image}}' pai_ros2 2>&1)
    if ($LASTEXITCODE -ne 0 -or $imageId -notmatch '^sha256:[0-9a-fA-F]{64}$') { throw 'ORIGINAL_DOCKER_IMAGE_MISSING' }
    $previous = Join-Path $env:USERPROFILE 'Downloads\PAI_Original_Run_Video.mp4'
    if (!(Test-Path -LiteralPath $previous -PathType Leaf)) {
        Add-Type -AssemblyName System.Windows.Forms
        $picker = New-Object System.Windows.Forms.OpenFileDialog
        $picker.Filter = 'MP4 Video (*.mp4)|*.mp4'
        $picker.Title = 'Select the original 155-second MP4 source'
        $picker.InitialDirectory = Join-Path $env:USERPROFILE 'Downloads'
        if ($picker.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) {
            throw 'ORIGINAL_SUBMITTED_VIDEO_NOT_SELECTED'
        }
        $previous = $picker.FileName
    }
    $oldHash = (Get-FileHash -LiteralPath $previous -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Output ('OP477AI_SUBMITTED_VIDEO_FILE: ' + $previous)
    Write-Output ('OP477AI_SUBMITTED_VIDEO_SHA256: ' + $oldHash)
    if ($oldHash -ne 'bf561129f431b98e9472e8127220fe07ec9d605d887a596b84a6fcf3a9056396') { throw 'ORIGINAL_SOURCE_VIDEO_HASH_MISMATCH' }
    if (Test-Path -LiteralPath $outDir) { throw ('OUTPUT_ALREADY_EXISTS_PRESERVED: ' + $outDir) }
    New-Item -ItemType Directory -Path $outDir -Force | Out-Null
    $tempDir = Join-Path $env:TEMP ('OP477AI_' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $tempDir -Force | Out-Null
    Add-Type -AssemblyName System.Drawing
    $graphicsDir = Join-Path $tempDir 'graphics'
    New-Item -ItemType Directory -Path $graphicsDir -Force | Out-Null
    function New-TitleCard([string]$path,[string]$line1,[string]$line2) {
        $bmp = [System.Drawing.Bitmap]::new(1280,720)
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $g.Clear([System.Drawing.Color]::FromArgb(17,29,49))
        $white = [System.Drawing.Brushes]::White
        $muted = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(173,207,231))
        $accent = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(69,178,231))
        $mainFont = [System.Drawing.Font]::new('Meiryo',50,[System.Drawing.FontStyle]::Bold,[System.Drawing.GraphicsUnit]::Pixel)
        $smallFont = [System.Drawing.Font]::new('Meiryo',29,[System.Drawing.FontStyle]::Regular,[System.Drawing.GraphicsUnit]::Pixel)
        $sf = [System.Drawing.StringFormat]::new()
        $sf.Alignment = [System.Drawing.StringAlignment]::Center
        $sf.LineAlignment = [System.Drawing.StringAlignment]::Center
        try {
            $g.FillRectangle($accent,160,255,960,7)
            $g.DrawString($line1,$mainFont,$white,[System.Drawing.RectangleF]::new(45,286,1190,110),$sf)
            if ($line2) { $g.DrawString($line2,$smallFont,$muted,[System.Drawing.RectangleF]::new(70,407,1140,75),$sf) }
            $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
        } finally {
            $sf.Dispose();$mainFont.Dispose();$smallFont.Dispose();$muted.Dispose();$accent.Dispose();$g.Dispose();$bmp.Dispose()
        }
    }
    function New-LabelOverlay([string]$path,[string]$label) {
        $bmp = [System.Drawing.Bitmap]::new(1280,720,[System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $g.Clear([System.Drawing.Color]::Transparent)
        $bg = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(195,14,25,39))
        $font = [System.Drawing.Font]::new('Meiryo',26,[System.Drawing.FontStyle]::Bold,[System.Drawing.GraphicsUnit]::Pixel)
        try {
            $g.FillRectangle($bg,14,14,555,59)
            $g.DrawString($label,$font,[System.Drawing.Brushes]::White,24,22)
            $bmp.Save($path,[System.Drawing.Imaging.ImageFormat]::Png)
        } finally { $font.Dispose();$bg.Dispose();$g.Dispose();$bmp.Dispose() }
    }
    New-TitleCard (Join-Path $graphicsDir 'title_main.png') 'PAI 最終課題_83188' ''
    New-TitleCard (Join-Path $graphicsDir 'title_ai2.png') 'AI活用版２' '新AIによる障害物接近予測・早期停止'
    New-TitleCard (Join-Path $graphicsDir 'title_old.png') '走行動画（2倍速）' ''
    New-LabelOverlay (Join-Path $graphicsDir 'label_ai2.png') 'AI活用版２（1倍速）'
    New-LabelOverlay (Join-Path $graphicsDir 'label_old.png') '2倍速再生'
    $mergeScript = @'
#!/usr/bin/env python3
"""Combine completed AI clean replay with the submitted video at 2x; no ROS or motion."""
import hashlib
import json
import os
import subprocess
import shutil
import sys
from pathlib import Path

OUT=Path('/output')
GRAPHICS=Path('/graphics')
AI=Path('/input_ai/OP471AI_Gazebo_AI_Clean_1x_UNVERIFIED.mp4')
VERIFIED_AI=OUT/'OP477AI_Gazebo_AI_Clean_1x_VERIFIED.mp4'
OLD=Path('/input_old')/os.environ['OP477AI_ORIGINAL_VIDEO_NAME']
SEG=OUT/'_op472ai_segments'
FINAL=OUT/'PAI_FinalTask_83188_AI2_FirstSubmission.mp4'

def emit(key,value):
    print(f'{key}: {value}',flush=True)

def run(command, name):
    log=OUT/(name+'.log')
    with open(log,'wb') as fh:
        cp=subprocess.run(command,stdout=fh,stderr=subprocess.STDOUT)
    if cp.returncode:
        raise RuntimeError(name+'_FAILED_RETURN_'+str(cp.returncode))

def probe(path):
    cmd=['ffprobe','-v','error','-show_entries','format=duration:stream=codec_type',
         '-of','json',str(path)]
    p=subprocess.run(cmd,capture_output=True,text=True,timeout=30,check=True)
    data=json.loads(p.stdout)
    duration=float(data['format']['duration'])
    has_audio=any(st.get('codec_type')=='audio' for st in data.get('streams',[]))
    return duration,has_audio

def encode_common(args, output, name):
    cmd=['ffmpeg','-nostdin','-hide_banner','-loglevel','warning','-y']+args+[
        '-r','30','-c:v','libx264','-preset','veryfast','-crf','21','-pix_fmt','yuv420p',
        '-c:a','aac','-b:a','128k','-ar','48000','-ac','2',
        '-movflags','+faststart',str(output)]
    run(cmd,name)

def title_segment(image,seconds,output,name):
    encode_common(['-loop','1','-framerate','30','-i',str(GRAPHICS/image),
                   '-f','lavfi','-i','anullsrc=r=48000:cl=stereo',
                   '-t',f'{seconds:.3f}','-map','0:v:0','-map','1:a:0',
                   '-vf','scale=1280:720,setsar=1'],output,name)

def video_segment(src,label,seconds,speed2,audio,outfile,name):
    cmd=(['-ss','2.10'] if speed2 else [])+['-i',str(src),'-loop','1','-framerate','30','-i',str(GRAPHICS/label)]
    if not audio:
        cmd+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
    video_speed='setpts=(PTS-STARTPTS)/2,' if speed2 else 'setpts=PTS-STARTPTS,'
    vf='[0:v]'+video_speed+'fps=30,scale=1280:720:force_original_aspect_ratio=decrease,'
    vf+='pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1[base];'
    vf+='[base][1:v]overlay=0:0:shortest=1,format=yuv420p[v]'
    cmd+=['-filter_complex',vf,'-map','[v]']
    if audio:
        cmd+=['-map','0:a:0']
        if speed2:
            cmd+=['-af','atempo=2.0']
    else:
        cmd+=['-map','2:a:0']
    cmd+=['-t',f'{seconds:.3f}']
    encode_common(cmd,outfile,name)

def video_frame_gray(src, second):
    # Static Gazebo scene only. Excludes menus, replay timeline and black margins.
    cmd=['ffmpeg','-nostdin','-v','error','-ss',str(second),'-i',str(src),
         '-frames:v','1','-vf','crop=800:340:140:125,scale=400:170',
         '-pix_fmt','gray','-f','rawvideo','-']
    cp=subprocess.run(cmd,capture_output=True,timeout=35)
    if cp.returncode or len(cp.stdout)!=400*170:
        raise RuntimeError('SCENE_FRAME_READ_FAILED_'+str(second))
    return cp.stdout

def video_frame_rgb(src, second):
    cmd=['ffmpeg','-nostdin','-v','error','-ss',str(second),'-i',str(src),
         '-frames:v','1','-vf','scale=160:90',
         '-pix_fmt','rgb24','-f','rawvideo','-']
    cp=subprocess.run(cmd,capture_output=True,timeout=35)
    if cp.returncode or len(cp.stdout)!=160*90*3:
        raise RuntimeError('RGB_FRAME_READ_FAILED_'+str(second))
    return cp.stdout

def verify_clean_video(src):
    if not src.is_file() or src.stat().st_size < 200000:
        raise RuntimeError('CLEAN_REPLAY_SOURCE_MISSING_OR_TOO_SMALL')
    ai_hash=hashlib.sha256(src.read_bytes()).hexdigest()
    p=subprocess.run(['ffprobe','-v','error','-show_entries','stream=width,height,codec_type:format=duration',
                      '-of','json',str(src)],capture_output=True,text=True,timeout=25,check=True)
    meta=json.loads(p.stdout)
    duration=float(meta['format']['duration'])
    videos=[s for s in meta.get('streams',[]) if s.get('codec_type')=='video']
    if not videos or (int(videos[0]['width']),int(videos[0]['height']))!=(1280,720):
        raise RuntimeError('CLEAN_VIDEO_RESOLUTION_UNEXPECTED')
    if not 68.0 <= duration <= 75.0:
        raise RuntimeError('CLEAN_VIDEO_DURATION_UNEXPECTED')
    emit('OP477AI_SOURCE_GAZEBO_VIDEO_DURATION_S',round(duration,2))
    frames={s:video_frame_gray(src,s) for s in (4,12,35,50,65)}
    motion_pairs=[(4,35),(12,50),(35,65)]
    passed=0
    for a,b in motion_pairs:
        aa,bb=frames[a],frames[b]
        n=len(aa)
        changed=sum(abs(x-y)>=25 for x,y in zip(aa,bb))
        ratio=changed/n
        mean=sum(abs(x-y) for x,y in zip(aa,bb))/n
        emit(f'OP477AI_SCENE_ROI_T{a}_T{b}_PIXEL_RATIO',f'{ratio:.5f}')
        emit(f'OP477AI_SCENE_ROI_T{a}_T{b}_MEAN_DIFFERENCE',f'{mean:.4f}')
        if ratio>=0.0015 and mean>=0.06:
            passed+=1
    emit('OP477AI_SCENE_ROI_MOTION_PAIRS_PASS',f'{passed}/3')
    if passed < 2:
        raise RuntimeError('GAZEBO_SCENE_ROBOT_MOVEMENT_NOT_VERIFIED')
    rgb=video_frame_rgb(src,12)
    count=0
    for i in range(0,len(rgb),3):
        r,g,b=rgb[i:i+3]
        if b>55 and b>r*1.20 and b>g*1.08:
            count+=1
    blue_ratio=count/(160*90)
    emit('OP477AI_LIDAR_BLUE_PIXEL_RATIO',f'{blue_ratio:.5f}')
    if blue_ratio>0.05:
        raise RuntimeError('BLUE_LIDAR_VISUALIZATION_STILL_VISIBLE')
    for label,sec in [('START',2),('MID',35),('STOP',66)]:
        img=OUT/f'OP477AI_Gazebo_{label}_Frame.png'
        run(['ffmpeg','-nostdin','-v','error','-y','-ss',str(sec),'-i',str(src),
             '-frames:v','1',str(img)],'OP477AI_Export_Frame_'+label)
    shutil.copy2(src,VERIFIED_AI)
    if hashlib.sha256(VERIFIED_AI.read_bytes()).hexdigest()!=ai_hash:
        raise RuntimeError('VERIFIED_COPY_HASH_MISMATCH')
    emit('OP477AI_STEP1_CLEAN_AI_VIDEO_SHA256',ai_hash)
    emit('OP477AI_STEP1_GAZEBO_SCENE_MOTION','PASS')
    emit('OP477AI_STEP1_LIDAR_LINES_HIDDEN','PASS')
    emit('OP477AI_STEP1_ORIGINAL_VIDEO_UNCHANGED','PASS')
    emit('OP477AI_STEP1_VERIFIED_VIDEO',str(VERIFIED_AI))
    emit('OP477AI_STEP1_FINAL','PASS_CLEAN_GAZEBO_VIDEO_REUSED')
    return ai_hash

def main():
    ai_hash=verify_clean_video(AI)
    SEG.mkdir(parents=True,exist_ok=False)
    for p in [AI,OLD,GRAPHICS/'title_main.png',GRAPHICS/'title_ai2.png',
              GRAPHICS/'title_old.png',GRAPHICS/'label_ai2.png',GRAPHICS/'label_old.png']:
        if not p.is_file():
            raise RuntimeError('REQUIRED_INPUT_MISSING_'+str(p))
    if FINAL.exists():
        raise RuntimeError('FINAL_OUTPUT_ALREADY_EXISTS')
    oldhash=hashlib.sha256(OLD.read_bytes()).hexdigest()
    ai_duration, ai_audio=probe(AI)
    old_duration, old_audio=probe(OLD)
    emit('OP477AI_NEW_AI_DURATION_S',round(ai_duration,2))
    emit('OP477AI_SUBMITTED_DURATION_S',round(old_duration,2))
    emit('OP477AI_SUBMITTED_AUDIO_PRESENT',old_audio)
    if not 60 <= ai_duration <= 95:
        raise RuntimeError('CLEAN_AI_VIDEO_DURATION_UNEXPECTED')
    if not 135 <= old_duration <= 180:
        raise RuntimeError('WRONG_SUBMITTED_VIDEO_DURATION_EXPECTED_AROUND_155S')
    if ai_duration + max(0.0,old_duration-2.10)/2 + 7.0 > 180:
        raise RuntimeError('COMBINED_VIDEO_WOULD_EXCEED_3_MINUTES')
    files=[]
    for file,source,seconds,name in [
        ('01_title.mp4','title_main.png',2.0,'OP477AI_Title_Main'),
        ('02_ai2.mp4','title_ai2.png',3.0,'OP477AI_Title_AI2'),
        ('04_previous_title.mp4','title_old.png',2.0,'OP477AI_Title_Previous')]:
        target=SEG/file
        title_segment(source,seconds,target,name)
        files.append((file,target))
    target_new=SEG/'03_new_ai.mp4'
    video_segment(AI,'label_ai2.png',ai_duration,False,ai_audio,target_new,'OP477AI_New_AI_Encode')
    target_old=SEG/'05_original_two_x.mp4'
    video_segment(OLD,'label_old.png',(old_duration-2.10)/2,True,old_audio,target_old,'OP477AI_Submitted_2x_Encode')
    all_order=[SEG/'01_title.mp4',SEG/'02_ai2.mp4',target_new,SEG/'04_previous_title.mp4',target_old]
    for p in all_order:
        d,a=probe(p)
        if not a or d < 1:
            raise RuntimeError('ENCODED_SEGMENT_BAD_'+str(p.name))
    listing=SEG/'concat.txt'
    listing.write_text(''.join("file '"+p.name+"'\n" for p in all_order),encoding='utf-8')
    run(['ffmpeg','-nostdin','-hide_banner','-loglevel','warning','-y',
         '-f','concat','-safe','0','-i',str(listing),'-c','copy',
         '-movflags','+faststart',str(FINAL)],'OP477AI_Concat_Final')
    final_seconds, final_audio=probe(FINAL)
    emit('OP477AI_FINAL_DURATION_S',round(final_seconds,2))
    if not 140 <= final_seconds <= 180:
        raise RuntimeError('FINAL_DURATION_OUT_OF_EXPECTED_RANGE')
    if hashlib.sha256(OLD.read_bytes()).hexdigest()!=oldhash:
        raise RuntimeError('SUBMITTED_SOURCE_CHANGED')
    if hashlib.sha256(AI.read_bytes()).hexdigest()!=ai_hash:
        raise RuntimeError('CLEAN_AI_SOURCE_CHANGED')
    emit('OP477AI_STEP2_TITLE_MAIN','PAI Final Task - original Japanese title card')
    emit('OP477AI_STEP2_TITLE_AI2','AI Version 2 - Japanese title card')
    emit('OP477AI_PRESENTATION_MODE','FIRST_SUBMISSION')
    emit('OP477AI_LEGACY_NAME_TITLE_REMOVED_BY_TRIM_S',2.10)
    emit('OP477AI_MAIN_TITLE_ACCOUNT_ID','83188')
    emit('OP477AI_2X_SECTION_TITLE','Running Video 2x')
    emit('OP477AI_2X_ONSCREEN_LABEL','2x playback')
    emit('OP477AI_STEP2_SUBMITTED_SPEED','2.0x')
    emit('OP477AI_STEP2_SUBMITTED_SOURCE_UNCHANGED','PASS')
    emit('OP477AI_STEP2_COMBINED_VIDEO',str(FINAL))
    emit('OP477AI_STEP2_FINAL','PASS_COMBINED_VIDEO')
    (OUT/'OP477AI_Combined_Report.txt').write_text(
        'OP477AI_STEP2_FINAL: PASS_COMBINED_VIDEO\n'
        f'NEW_AI_SECONDS: {ai_duration:.3f}\n'
        f'SUBMITTED_ORIGINAL_SECONDS: {old_duration:.3f}\n'
        'PRESENTATION_MODE: FIRST_SUBMISSION\n'
        'LEGACY_TITLE_FIRST_2P10_SECONDS_REMOVED: YES\n'
        'ONSCREEN_2X_SECTION: Neutral 2x playback label\n'
        'SUBMITTED_SPEED: 2.0x\n'
        f'FINAL_SECONDS: {final_seconds:.3f}\n'
        f'SUBMITTED_SHA256: {oldhash}\n'
        'ORDER: Main Title / AI Version 2 / New AI 1x / 2x Playback\n'
        'ORIGINAL_SUBMITTED_FILE_NOT_MODIFIED: PASS\n',encoding='utf-8')
    return 0

if __name__=='__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        emit('OP477AI_STEP2_SAFE_ABORT_REASON',f'{type(exc).__name__}: {exc}')
        emit('OP477AI_STEP2_FINAL','SAFE_ABORT')
        sys.exit(5)
'@
    $mergeScript | Set-Content -LiteralPath (Join-Path $tempDir 'op477ai_merge.py') -Encoding UTF8
    $aiMount = 'type=bind,source=' + $inputDir + ',target=/input_ai,readonly'
    $oldMount = 'type=bind,source=' + (Split-Path -Parent $previous) + ',target=/input_old,readonly'
    $gfxMount = 'type=bind,source=' + $graphicsDir + ',target=/graphics,readonly'
    $outMount = 'type=bind,source=' + $outDir + ',target=/output'
    $scriptMount = 'type=bind,source=' + $tempDir + ',target=/runner,readonly'
    $args = @('run','--rm','--network','none','--cap-drop','ALL','--user','0:0',
              '--security-opt','no-new-privileges','--pids-limit','256','--memory','4g',
              '-e',('OP477AI_ORIGINAL_VIDEO_NAME=' + (Split-Path -Leaf $previous)),
              '--mount',$aiMount,'--mount',$oldMount,'--mount',$gfxMount,
              '--mount',$outMount,'--mount',$scriptMount,
              '--entrypoint','python3',$imageId,'-B','/runner/op477ai_merge.py')
    Write-Output '=== OP477AI VIDEO REBUILD WITHOUT GAZEBO RERUN ==='
    & docker @args
    $exitCode = $LASTEXITCODE
    Write-Output ('OP477AI_DISPOSABLE_EXIT_CODE: ' + $exitCode)
    if ((Get-FileHash -LiteralPath $stateLog -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expectedHash) {
        throw 'ORIGINAL_STATE_LOG_CHANGED'
    }
    if ((Get-FileHash -LiteralPath $cleanSource -Algorithm SHA256).Hash.ToLowerInvariant() -ne $cleanHash) {
        throw 'OP471AI_CLEAN_SOURCE_CHANGED'
    }
    if ((Get-FileHash -LiteralPath $previous -Algorithm SHA256).Hash.ToLowerInvariant() -ne $oldHash) {
        throw 'ORIGINAL_SUBMITTED_VIDEO_CHANGED'
    }
    Write-Output 'OP477AI_ALL_INPUT_HASHES_UNCHANGED: PASS'
    $afterState = [string](& docker inspect --format '{{.State.Status}}' pai_ros2 2>&1)
    if ($LASTEXITCODE -ne 0 -or $afterState.Trim() -ne 'exited') { throw 'ORIGINAL_CONTAINER_CHANGED' }
    Write-Output 'OP477AI_ORIGINAL_PAI_ROS2_UNTOUCHED: PASS'
    if ($exitCode -ne 0) { throw ('VIDEO_VERIFY_OR_MERGE_FAILED_EXIT_' + $exitCode) }
    $finalVideo = Join-Path $outDir 'PAI_FinalTask_83188_AI2_FirstSubmission.mp4'
    if (!(Test-Path -LiteralPath $finalVideo -PathType Leaf)) { throw 'FINAL_COMBINED_VIDEO_MISSING' }
    Write-Output ('OP477AI_FINAL_VIDEO: ' + $finalVideo)
    Write-Output ('OP477AI_OUTPUT_DIRECTORY: ' + $outDir)
    Write-Output 'OP477AI_ROS_NODES_STARTED: NO'
    Write-Output 'OP477AI_VELOCITY_COMMANDS_SENT: 0'
    Write-Output 'OP477AI_PHYSICAL_ROBOT_COMMAND: NEVER'
    Write-Output 'OP477AI_FINAL: PASS_FIRST_SUBMISSION_VIDEO'
} catch {
    Write-Output ('OP477AI_SAFE_ABORT: ' + $_.Exception.Message)
    Write-Output ('OP477AI_OUTPUT_DIRECTORY: ' + $outDir)
    Write-Output 'OP477AI_ROS_NODES_STARTED: NO'
    Write-Output 'OP477AI_VELOCITY_COMMANDS_SENT: 0'
    Write-Output 'OP477AI_PHYSICAL_ROBOT_COMMAND: NEVER'
    Write-Output 'OP477AI_FINAL: SAFE_ABORT'
} finally {
    if ($tempDir -and (Test-Path -LiteralPath $tempDir)) {
        Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
