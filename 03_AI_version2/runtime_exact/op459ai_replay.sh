#!/usr/bin/env bash
# Isolated Gazebo state-log replay only. No ROS robot controller or Twist.
set -eo pipefail
if [[ "${OP459AI_REPLAY_ONLY:-}" != "1" ]]; then echo "OP459AI_SAFE_ABORT: REPLAY_ONLY_CONTRACT_FAILED"; exit 3; fi
if [[ -f /opt/ros/humble/setup.bash ]]; then set +u; source /opt/ros/humble/setup.bash; fi
exec python3 -B /tmp/op459ai_replay.py
