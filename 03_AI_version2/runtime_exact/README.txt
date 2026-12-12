OP459AI matched comparison: X=3.4m, max 0.030m/s, trained 2-feature AI.

One Windows PowerShell batch, two sequential network-isolated phases:
1. Headless Gazebo with independent Guardian, run once and record real Gazebo simulator state.log.
2. Only if phase 1 succeeds, replay state.log in isolated Gazebo GUI and record MP4.
If playback fails, phase 1 success record and evidence are still copied and reusable;
never rerun phase 1 unnecessarily. Original pai_ros2 container and submission untouched.
Only simulation-only motion is permitted after prearm safety checks.
Velocity control, AI weights, guardian code and freshness deadlines remain unchanged.
Whole-experiment run-time cap extended for longer path, while short watchdog deadlines remain unchanged.
Replay does not use ROS nodes or publish Twist messages.
Compare initial geometry and stop results with old submission evidence. A video PASS still requires user visual review.
