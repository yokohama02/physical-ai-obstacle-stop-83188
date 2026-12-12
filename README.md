# Physical AI 応用1 — LiDAR / AI活用1 / AI活用2

**Source bundle completed:** the eight AI2 runtime files were recovered and their SHA-256 values match the exact OP459AI launch-manifest fingerprints.

## Video correspondence

| Video section | Code folder | System |
| --- | --- | --- |
| LiDAR-only run | `01_LiDAR_only/`, `04_Gazebo/` | LiDAR threshold stop / independent Guardian |
| AI version 1 | `02_AI_version1/`, `04_Gazebo/` | trained single-feature AI inference / Watchdog / Guardian |
| AI version 2 | `03_AI_version2/`, `04_Gazebo/` | trained approach-risk inference using front distance and closing-rate; independent Guardian |
| Final video | `05_Video_Editing/` | Gazebo state replay, camera framing, hidden LiDAR visualization, cropping and 2x composition |

The AI2 recording was made with the Gazebo-only OP459AI implementation at obstacle X=3.4 m and maximum commanded speed 0.030 m/s. The recording reported `STOP_AI_RISK` at front distance approximately 1.331653 m, with odometry displacement about 1.928748 m. The state log inspection confirmed 1,302 recorded world states, 65.85 s, and approximately 1.930 m model displacement. The videos are separate assets, not included in this source ZIP.

### Folder map
- `01_LiDAR_only/`: OP440W original sources, manifest and self-test.
- `02_AI_version1/`: OP440 original source, logistic model and simulation recording control.
- `03_AI_version2/inference/`: verified `approach_risk.py` and exact trained `approach_risk_model.npz`.
- `03_AI_version2/runtime_shared/`: exact `op395_logic.py`.
- `03_AI_version2/launcher/`: exact host OP459AI launch script (for historical record, **not** for execution without safety preflight).
- `03_AI_version2/runtime_exact/`: eight missing original runtime files, added only after SHA-256 verification.
- `04_Gazebo/`: source world configurations and robot model reference.
- `05_Video_Editing/`: recording/replay and final video-composition source scripts.
- `06_Evidence_version1/`: small captured test summaries from earlier baseline.
- `00_AUDIT/`: SHA-256 inventory and completeness assessment.

## Critical disclosure

This repository is **not** a turn-key executable application. Historical run scripts rely on ROS 2 Humble, Gazebo Classic 11, installed TurtleBot3 meshes/plugins and absolute paths within a Docker-based simulator. They were preserved as actual source for code-submission transparency. Reproduction requires explicitly established safe simulation isolation and user authorization. No real-world robot motion is authorized by the code package.

AI2's approach model is a two-feature logistic model. It uses estimated closing speed derived from recent distance measurements; this is not evidence that a general learned controller outperforms threshold control across situations. The synthetic-label predictor `matched_predictive_rule` in `approach_risk.py` illustrates the designed prediction objective.

The source bundle does not include Gazebo's state.log or MP4 video. The final 154.16-second MP4 (account ID 83188, OP477AI edit) is uploaded to YouTube; the PDF report and GitHub public repository URL are submitted via OmniCampus. In the video, the final segment is 2x speed and must be labeled as such.

Do not publish contact details, local private records or credentials. OmniCampus account labels are permitted by the assignment rules. No live simulation was run while preparing this source bundle.

## Display privacy update
The public bundle uses OmniCampus account ID `83188` in titles and output file references. Some legacy video composition scripts were adapted only to remove account-name-derived display values; to reproduce the original historical outputs verbatim, consult the original private archive. All AI2 runtime exact files and trained models remain unchanged. See `00_AUDIT/ID83188_REPLACEMENTS.csv`.

## Final ID-labeled submission video (OP477AI)

- YouTube title: `PAI最終課題_83188`
- Local final MP4 filename: `PAI_FinalTask_83188_AI2_FirstSubmission.mp4` (154.16 seconds; media not bundled here)
- Video sections: AI version 2 at normal speed, followed by the original AI version 1 + LiDAR comparison section at **2x**. Playback-speed labeling is included in the video.
- The final video editing source is `05_Video_Editing/AI2_Processing/PAI_OP477AI_AccountID83188_Video_Rename.ps1`. Its public copy changes only the default historical input-video filename to a generic placeholder. If that path does not exist, the script prompts for a local input file; it still validates the expected input SHA-256. This archived script is **not a turnkey rerun command**.
- The public copy's SHA-256 and the original's SHA-256 are documented in `00_AUDIT/OP477AI_PUBLIC_REDACTION.md`.

## License and availability notice

The included robot/world configuration references TurtleBot3 mesh/plugin resources that are **not embedded in this ZIP**. Reuse and distribution of external assets follow their own applicable licenses. This repository does not grant rights to third-party resources and does not claim that its scripts can run without the documented simulator environment.
