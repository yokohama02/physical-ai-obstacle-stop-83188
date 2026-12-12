#!/usr/bin/env python3
"""OP440X: Postprocess already validated OP440W video evidence, no ROS/Gazebo actions."""
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path('/home/ubuntu/ros2_forward_test/stage8_capture_OP386')
AI_HASH = 'b4e4c1a304dfa64b1ba975eef30b31f176144282d83a45b2378c26fef5456eeb'
AI_LABEL = 'AI活用版'
LIDAR_LABEL = 'AI非活用⁻LiDAR単独'
TITLE = 'PAI最終課題_83188'
FONT_CJK_CANDIDATES = [
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
]
FONT_FALLBACK = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'


def need(ok, tag):
    print(tag + ': ' + ('PASS' if ok else 'BLOCKED'), flush=True)
    if not ok:
        raise RuntimeError(tag)


def sha256(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def probe(p):
    r = subprocess.run(
        ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
         '-show_entries', 'format=duration,size:stream=codec_name,width,height,r_frame_rate',
         '-of', 'json', str(p)], text=True, capture_output=True, timeout=40)
    need(r.returncode == 0, 'SOURCE_PROBE_' + p.name)
    d = json.loads(r.stdout)
    return float(d['format']['duration']), d['streams'][0]


def font_path():
    return next((p for p in FONT_CJK_CANDIDATES if Path(p).is_file()), None)


def print_label(draw, text, font, fallback, top, left=None, center=False, fill='white'):
    # Render a separate fallback glyph for U+207B (superscript minus).
    glyphs = [(char, fallback if char == '⁻' else font) for char in text]
    w = sum(f.getlength(ch) for ch, f in glyphs)
    x = (1280 - w) / 2 if center else left
    for ch, f in glyphs:
        draw.text((round(x), top), ch, font=f, fill=fill, stroke_width=0)
        x += f.getlength(ch)
    return w


def make_cards(out, font_file):
    cjk58 = ImageFont.truetype(font_file, 58)
    cjk48 = ImageFont.truetype(font_file, 48)
    cjk31 = ImageFont.truetype(font_file, 31)
    alt48 = ImageFont.truetype(FONT_FALLBACK, 48)
    alt31 = ImageFont.truetype(FONT_FALLBACK, 31)
    dark = (17, 26, 43)
    # Preserve the original two-second opening with a visually matching title.
    p = out / 'opening_title.png'
    im = Image.new('RGB', (1280, 720), dark)
    d = ImageDraw.Draw(im)
    print_label(d, TITLE, cjk58, alt48, 308, center=True)
    print_label(d, 'AI 1x  /  LiDAR 1x', cjk31, alt31, 470, center=True, fill='#D5E2EF')
    im.save(p)
    cards = {}
    for key, text in (('ai', AI_LABEL), ('lidar', LIDAR_LABEL)):
        im = Image.new('RGB', (1280, 720), dark)
        d = ImageDraw.Draw(im)
        d.rectangle((195, 337, 1085, 341), fill=(52, 150, 193))
        print_label(d, text, cjk48, alt48, 276, center=True)
        cards[key] = out / (key + '_intro_3s.png')
        im.save(cards[key])
    panels = {}
    for key, text in (('ai', AI_LABEL), ('lidar', LIDAR_LABEL)):
        f = cjk31
        alt = alt31
        w = sum((alt if x == '⁻' else f).getlength(x) for x in text)
        im = Image.new('RGBA', (1280, 720), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((22, 21, int(22 + w + 39), 91), radius=11, fill=(8, 15, 29, 196))
        print_label(d, text, f, alt, 36, left=41)
        panels[key] = out / (key + '_corner_label.png')
        im.save(panels[key])
    return p, cards['ai'], cards['lidar'], panels['ai'], panels['lidar']


def render(out, ai, lidar, ad, ld, font_file):
    opening, card_a, card_l, label_a, label_l = make_cards(out, font_file)
    output = out / 'PAI_FinalTask_83188_Case1plus2_OP440X.mp4'
    need(not output.exists(), 'FINAL_VIDEO_NO_OVERWRITE')
    # Both intros are exactly 3 seconds, all source driving remains 1x and untrimmed.
    ai_panel_duration = math.ceil(ad) + 2
    lidar_panel_duration = math.ceil(ld) + 2
    cmd = ['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-n',
           '-loop', '1', '-framerate', '10', '-t', '2', '-i', str(opening),
           '-loop', '1', '-framerate', '10', '-t', '3', '-i', str(card_a),
           '-i', str(ai),
           '-loop', '1', '-framerate', '10', '-t', '3', '-i', str(card_l),
           '-i', str(lidar),
           '-loop', '1', '-framerate', '10', '-t', str(ai_panel_duration), '-i', str(label_a),
           '-loop', '1', '-framerate', '10', '-t', str(lidar_panel_duration), '-i', str(label_l)]
    filters = (
        '[0:v]fps=10,trim=duration=2,setpts=PTS-STARTPTS,format=yuv420p[t];'
        '[1:v]fps=10,trim=duration=3,setpts=PTS-STARTPTS,format=yuv420p[ta];'
        '[2:v]fps=10,setpts=PTS-STARTPTS,setsar=1,format=yuv420p[ar];'
        '[5:v]fps=10,setpts=PTS-STARTPTS,format=rgba[ap];'
        '[ar][ap]overlay=0:0:shortest=1:format=auto,format=yuv420p[a];'
        '[3:v]fps=10,trim=duration=3,setpts=PTS-STARTPTS,format=yuv420p[tl];'
        '[4:v]fps=10,setpts=PTS-STARTPTS,setsar=1,format=yuv420p[lr];'
        '[6:v]fps=10,setpts=PTS-STARTPTS,format=rgba[lp];'
        '[lr][lp]overlay=0:0:shortest=1:format=auto,format=yuv420p[l];'
        '[t][ta][a][tl][l]concat=n=5:v=1:a=0[v]'
    )
    cmd += ['-filter_complex', filters, '-map', '[v]', '-an',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '24',
            '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(output)]
    r = subprocess.run(cmd, text=True, capture_output=True, timeout=480)
    if r.returncode:
        print('ENCODE_ERROR_TAIL: ' + r.stderr[-1700:], flush=True)
    need(r.returncode == 0 and output.is_file(), 'CASE1_AND_CASE2_VIDEO_ENCODE')
    return output


def main():
    need(len(sys.argv) == 2 and re.fullmatch(r'20\d{6}_\d{6}', sys.argv[1]), 'UNIQUE_EDIT_ID')
    stamp = sys.argv[1]
    need(ROOT.is_dir(), 'CAPTURE_ROOT_EXISTS')
    report_path = ROOT / 'op440w_capture_result.json'
    proof_path = ROOT / 'PAI_OP440W_Final_Video_Report.json'
    need(report_path.is_file() and proof_path.is_file(), 'OP440W_SUCCESS_REPORTS_PRESENT')
    run_report = json.loads(report_path.read_text(encoding='utf-8'))
    proof = json.loads(proof_path.read_text(encoding='utf-8'))
    ai_result, li = run_report.get('ai', {}), run_report.get('lidar', {})
    gr = li.get('guardian_result', {})
    need(run_report.get('result') == 'PASS' and
         ai_result.get('result') == 'PASS' and
         li.get('result') == 'PASS' and
         li.get('reason') == 'STOP_OBSTACLE' and
         li.get('obstacle_stop') is True and
         li.get('world_pause_command_ok') is True and
         gr.get('reason') == 'CONTROLLER_RESULT_VERIFIED_STOP_OBSTACLE' and
         gr.get('pause_command_ok') is True and
         0.0 < float(li.get('trigger_front_m', 99.0)) <= 1.05 and
         run_report.get('video_gui_clean_gate', {}).get('method') == 'FFMPEG_X11GRAB_WINDOW_ID' and
         run_report.get('video_gui_clean_gate', {}).get('result') == 'PASS',
         'OP440W_AI_LIDAR_GUARDIAN_AND_CLEAN_SOURCE_PASS')
    comp = ROOT / 'PAI_Stage8_Submission_AIvLiDAR_OP440W.mp4'
    vi = run_report.get('final_video', {})
    need(comp.is_file() and vi.get('result') == 'PASS' and
         vi.get('mode') == 'AI_1X_LIDAR_1X' and
         vi.get('playback_rate_lidar') == 1.0 and
         sha256(comp) == vi.get('sha256'), 'ORIGINAL_COMPARISON_INTEGRITY')
    w_final_name = proof.get('final_video')
    need(proof.get('result') == 'PASS' and
         proof.get('lidar_guardian_result_verified') is True and
         isinstance(w_final_name, str) and
         w_final_name == 'PAI_FinalTask_83188_AI1x_LiDAR1x_OP440W.mp4',
         'OP440W_FINAL_COMPLETION_PROOF')
    origfinal = ROOT / w_final_name
    need(origfinal.is_file() and sha256(origfinal) == proof.get('final_sha256'),
         'OP440W_FINAL_VIDEO_PRESERVED')
    ai = ROOT / 'PAI_OP440_AI_Run_1x.mp4'
    lname = li.get('video')
    need(isinstance(lname, str) and
         re.fullmatch(r'PAI_OP440_[A-Za-z0-9_]+_Run_1x\.mp4', lname),
         'LIDAR_SOURCE_FILENAME_FROM_VALIDATED_REPORT')
    lidar = ROOT / lname
    need(ai.is_file() and sha256(ai) == AI_HASH and lidar.is_file(),
         'BOTH_ORIGINAL_RUN_CLIPS_PRESENT')
    ad, am = probe(ai)
    ld, lm = probe(lidar)
    need(all(s.get('width') == 1280 and s.get('height') == 720 and
             s.get('codec_name') == 'h264' for s in (am, lm)) and
         abs(ad - float(ai_result.get('duration_normal_seconds', 0))) <= 0.25 and
         abs(ld - float(li.get('duration_normal_seconds', 0))) <= 0.25 and
         50.0 < ad < 100.0 and 50.0 < ld < 120.0,
         'ORIGINAL_AI_AND_LIDAR_ONE_TIMES_CLIPS_VERIFIED')
    expected = 2 + 3 + ad + 3 + ld
    need(60.0 <= expected <= 179.5, 'CASE1_AND_CASE2_WITHIN_3_MINUTES')
    f = font_path()
    need(f is not None and Path(FONT_FALLBACK).is_file(), 'CJK_AND_SUPERSCRIPT_MINUS_FONTS_AVAILABLE')
    out = ROOT / ('op440x_case1plus2_video_edit_' + stamp)
    need(not out.exists() and not out.is_symlink(), 'NEW_EDIT_DIRECTORY_NO_OVERWRITE')
    out.mkdir(mode=0o700)
    print('AI_CLIP_SECONDS: {:.2f}'.format(ad), flush=True)
    print('LIDAR_CLIP_SECONDS: {:.2f}'.format(ld), flush=True)
    print('EXPECTED_DURATION_SECONDS: {:.2f}'.format(expected), flush=True)
    video = render(out, ai, lidar, ad, ld, f)
    dur, info = probe(video)
    need(60 <= dur <= 180 and abs(dur - expected) <= 0.5 and
         info.get('codec_name') == 'h264' and
         info.get('width') == 1280 and info.get('height') == 720,
         'FINAL_VIDEO_DURATION_CODEC_AND_SPEED')
    # Sample exact label/title intervals for evidence without video alteration.
    marks = {'main_title':[0,2], 'AI_intro':[2,5],
             'AI_labeled_run':[5,5+ad],
             'LiDAR_intro':[5+ad,8+ad],
             'LiDAR_labeled_run':[8+ad,8+ad+ld]}
    evidence = {'result':'PASS', 'mode':'POSTPROCESS_ONLY_NO_ROS_GAZEBO_COMMANDS',
                'case1':'LEFT_TOP_LABEL_DURING_EACH_RUN',
                'case2':'THREE_SECOND_INTRO_BEFORE_EACH_RUN',
                'sequence':marks, 'ai_text':AI_LABEL,'lidar_text':LIDAR_LABEL,
                'ai_source_video':ai.name,'ai_source_sha256':sha256(ai),
                'lidar_source_video':lidar.name,'lidar_source_sha256':sha256(lidar),
                'op440w_original_final_sha256':sha256(origfinal),
                'no_motion_performed':True,'replay_or_speedchange':False,
                'playback_rate_ai':1.0,'playback_rate_lidar':1.0,
                'duration_seconds':dur,'video':video.name,
                'video_sha256':sha256(video), 'manual_visual_review_required':True}
    (out/'PAI_OP440X_Edit_Report.json').write_text(
        json.dumps(evidence,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('OP440X_CASE1_LABELS: PASS',flush=True)
    print('OP440X_CASE2_THREE_SECOND_INTROS: PASS',flush=True)
    print('OP440X_EDIT_ONLY_NO_SIMULATION: PASS',flush=True)
    print('OP440X_VIDEO_DURATION_S: {:.2f}'.format(dur),flush=True)
    print('OP440X_VIDEO_SHA256: '+evidence['video_sha256'],flush=True)
    print('OP440X_REMOTE_OUTPUT: '+str(video),flush=True)
    print('OP440X_REMOTE_REPORT: '+str(out/'PAI_OP440X_Edit_Report.json'),flush=True)
    print('OP440X_EDIT_RESULT: PASS',flush=True)

if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print('OP440X_EDIT_RESULT: BLOCKED_OR_FAIL',flush=True)
        print('OP440X_REASON: '+type(exc).__name__+' '+str(exc),flush=True)
        sys.exit(3)
