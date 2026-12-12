"""Read-only ROS 2 graph preflight for OP458R paused Gazebo."""
import json
from pathlib import Path
import sys
import time


def main():
    import rclpy
    from rclpy.node import Node
    rclpy.init()
    try:
        node=Node('op458r_prearm_graph_reader',enable_rosout=False)
        deadline=time.monotonic()+9
        result={}
        while time.monotonic()<deadline:
            rclpy.spin_once(node,timeout_sec=.20)
            publishers=node.get_publishers_info_by_topic('/tb3_compare/cmd_vel')
            subscribers=node.get_subscriptions_info_by_topic('/tb3_compare/cmd_vel')
            scan_publishers=node.get_publishers_info_by_topic('/tb3_compare/scan')
            odom_publishers=node.get_publishers_info_by_topic('/tb3_compare/odom')
            result={'owner_publishers':[{'node':x.node_name,'type':x.topic_type} for x in publishers],
                    'robot_subscribers':[{'node':x.node_name,'type':x.topic_type} for x in subscribers],
                    'scan_pub_count':len(scan_publishers),'odom_pub_count':len(odom_publishers)}
            if (len(publishers)==1 and publishers[0].node_name=='op458r_watchdog_output_owner'
                and subscribers and len(scan_publishers)>0 and len(odom_publishers)>0):
                result['result']='PASS'
                break
            time.sleep(.25)
        else:result['result']='BLOCKED'
        Path('/tmp/OP458R_graph.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
        print('OP458R_PREARM_REAL_ROS_GRAPH: '+result['result'],flush=True)
        return 0 if result['result']=='PASS' else 3
    finally:
        node.destroy_node()
        rclpy.shutdown()

if __name__=='__main__':sys.exit(main())
