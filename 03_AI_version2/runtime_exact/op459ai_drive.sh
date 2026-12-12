#!/usr/bin/env bash
# OP459AI: simulation-only headless state recording with proven 458R safety.
set -euo pipefail
if [[ "${OP458R_SIM_ONLY:-}" != '1' || "${ROS_DOMAIN_ID:-}" != '42' || "${ROS_LOCALHOST_ONLY:-}" != '1' || "${RMW_IMPLEMENTATION:-}" != 'rmw_cyclonedds_cpp' ]]; then
  echo 'OP459AI_SAFE_ABORT: ISOLATION_CONTRACT_FAILED'
  exit 3
fi
set +u
source /opt/ros/humble/setup.bash
set -u
exec python3 -B /tmp/op458r_runner.py
