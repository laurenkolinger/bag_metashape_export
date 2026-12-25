#!/usr/bin/env python3
"""
Extract georeferenced images from ROS bag for Agisoft Metashape.

Extracts down-facing and forward-facing camera images with corresponding
pose data to create camera reference CSV files for Metashape import.

Usage:
    python extract_georeferenced_images.py <bag_file> <output_dir>

Example:
    python extract_georeferenced_images.py /path/to/mission.bag /path/to/output

VICARIUS Integration:
    This module logs to the VICARIUS event stream per Commandment VIII.
"""

import os
import sys
import argparse
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone

# VICARIUS logging integration
VICARIUS_ROOT = os.environ.get("VICARIUS_ROOT", "/mnt/rip/vicarius_drive/vicarius")
sys.path.insert(0, os.path.join(VICARIUS_ROOT, "_logging", "src"))
try:
    from vicarius_log import get_log
    VICARIUS_LOGGING = True
except ImportError:
    VICARIUS_LOGGING = False

import numpy as np
import pandas as pd
import cv2
from scipy import interpolate
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from rosbags.rosbag1 import Reader
from rosbags.typesys import Stores, get_typestore, get_types_from_msg

# Camera topic configuration
CAMERA_CONFIG = {
    "down": {
        "topic": "/science/image_raw",
        "description": "Down-facing science camera (4K)",
        "compressed": False,
    },
    "forward": {
        "topic": "/zed2/zed_node/left/image_rect_color",
        "description": "Forward-facing ZED2 camera",
        "compressed": False,
    },
}

POSE_TOPIC = "/pose"

#: Atlantic Standard Time, the zone every printed time is given in.
AST = timezone(timedelta(hours=-4), "AST")


def format_ast(epoch_seconds):
    """Return a Unix time as "YYYY-MM-DD HH:MM:SS AST", whatever the machine's zone.

    Example: format_ast(0) returns "1969-12-31 20:00:00 AST".
    """
    return datetime.fromtimestamp(epoch_seconds, AST).strftime("%Y-%m-%d %H:%M:%S AST")


def parse_args():
    """Read the bag path and the output folder from the command line.

    Both are required. A blank output folder stops the run with a usage
    message, so the output never falls into the folder the script starts in,
    which for a desktop run is the module's code folder.
    """
    parser = argparse.ArgumentParser(
        description="Extract georeferenced images from ROS bag for Metashape"
    )
    parser.add_argument("bag_file", help="Path to the ROS bag file")
    parser.add_argument(
        "output_dir",
        help="Output directory; a folder named after the bag is made inside it",
    )
    args = parser.parse_args()
    if not args.output_dir.strip():
        parser.error("output_dir is blank; give the folder to write into")
    return args


def setup_typestore(reader):
    """Register custom message types from bag file."""
    typestore = get_typestore(Stores.ROS1_NOETIC)
    for conn in reader.connections:
        if conn.msgdef:
            typestore.register(get_types_from_msg(conn.msgdef, conn.msgtype))
    return typestore


def extract_poses(reader, typestore):
    """Extract all pose data with timestamps."""
    poses = []
    pose_conns = [c for c in reader.connections if c.topic == POSE_TOPIC]

    if not pose_conns:
        print(f"  Warning: No pose topic found at {POSE_TOPIC}")
        return pd.DataFrame()

    for conn, timestamp, rawdata in reader.messages(connections=pose_conns):
        msg = typestore.deserialize_ros1(rawdata, conn.msgtype)
        poses.append({
            "timestamp_ns": timestamp,
            "x": msg.x,  # longitude
            "y": msg.y,  # latitude
            "depth": msg.depth,
            "altitude_dvl": msg.altitudeUsed,
            "heading": msg.heading,
            "pitch": msg.pitch,
            "roll": msg.roll,
        })

    return pd.DataFrame(poses)


def extract_and_save_images(reader, typestore, topic, output_dir, prefix, compressed=False):
    """Extract images from a topic and save to disk."""
    os.makedirs(output_dir, exist_ok=True)

    images = []
    conns = [c for c in reader.connections if c.topic == topic]

    if not conns:
        print(f"  Warning: No topic found at {topic}")
        return pd.DataFrame()

    for idx, (conn, timestamp, rawdata) in enumerate(reader.messages(connections=conns)):
        msg = typestore.deserialize_ros1(rawdata, conn.msgtype)

        if compressed:
            # Decode compressed image
            img_array = cv2.imdecode(
                np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR
            )
        else:
            # Convert raw image to numpy array
            img_array = np.frombuffer(msg.data, dtype=np.uint8)
            if msg.encoding == "mono8":
                img_array = img_array.reshape((msg.height, msg.width))
                img_array = cv2.cvtColor(img_array, cv2.COLOR_GRAY2BGR)
            elif msg.encoding in ["bgr8", "rgb8"]:
                img_array = img_array.reshape((msg.height, msg.width, 3))
                if msg.encoding == "rgb8":
                    img_array = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
            elif msg.encoding == "bgra8":
                img_array = img_array.reshape((msg.height, msg.width, 4))
                img_array = cv2.cvtColor(img_array, cv2.COLOR_BGRA2BGR)
            else:
                # Try generic 3-channel
                img_array = img_array.reshape((msg.height, msg.width, -1))[:, :, :3]

        filename = f"{prefix}_{idx:04d}.jpg"
        filepath = os.path.join(output_dir, filename)
        cv2.imwrite(filepath, img_array, [cv2.IMWRITE_JPEG_QUALITY, 95])

        header_ts_ns = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec

        images.append({
            "filename": filename,
            "timestamp_ns": header_ts_ns,
            "bag_timestamp_ns": timestamp,
            "index": idx,
        })

        if (idx + 1) % 20 == 0:
            print(f"    Extracted {idx + 1} images...")

    return pd.DataFrame(images)


def interpolate_poses_to_images(image_df, pose_df):
    """Interpolate pose data to exact image timestamps."""
    if image_df.empty or pose_df.empty:
        return pd.DataFrame()

    pose_ts = pose_df["timestamp_ns"].values.astype(float)

    interp_x = interpolate.interp1d(pose_ts, pose_df["x"].values, kind='linear', fill_value='extrapolate')
    interp_y = interpolate.interp1d(pose_ts, pose_df["y"].values, kind='linear', fill_value='extrapolate')
    interp_altitude = interpolate.interp1d(pose_ts, pose_df["altitude_dvl"].values, kind='linear', fill_value='extrapolate')
    interp_heading = interpolate.interp1d(pose_ts, pose_df["heading"].values, kind='linear', fill_value='extrapolate')
    interp_pitch = interpolate.interp1d(pose_ts, pose_df["pitch"].values, kind='linear', fill_value='extrapolate')
    interp_roll = interpolate.interp1d(pose_ts, pose_df["roll"].values, kind='linear', fill_value='extrapolate')

    matched = []
    for _, img_row in image_df.iterrows():
        img_time = float(img_row["bag_timestamp_ns"])

        matched.append({
            "filename": img_row["filename"],
            "longitude": float(interp_x(img_time)),
            "latitude": float(interp_y(img_time)),
            "altitude": float(interp_altitude(img_time)),
            "yaw": np.degrees(float(interp_heading(img_time))),
            "pitch": np.degrees(float(interp_pitch(img_time))),
            "roll": np.degrees(float(interp_roll(img_time))),
        })

    return pd.DataFrame(matched)


def export_metashape_csv(matched_df, output_path):
    """Export CSV for Metashape camera reference import."""
    if matched_df.empty:
        return matched_df

    export_df = matched_df[["filename", "longitude", "latitude", "altitude", "yaw", "pitch", "roll"]].copy()
    export_df.columns = ["label", "longitude", "latitude", "altitude", "yaw", "pitch", "roll"]
    export_df.to_csv(output_path, index=False)
    return export_df


def create_mission_map(pose_df, output_path, bag_name, stats):
    """Create a map showing the mission path with statistics."""
    if pose_df.empty:
        return

    fig, axes = plt.subplots(1, 2, figsize=(14, 7))

    # Left plot: Path map
    ax1 = axes[0]
    lon = pose_df["x"].values
    lat = pose_df["y"].values

    # Color by time (index)
    scatter = ax1.scatter(lon, lat, c=range(len(lon)), cmap='viridis', s=1, alpha=0.7)
    ax1.plot(lon[0], lat[0], 'go', markersize=10, label='Start', zorder=5)
    ax1.plot(lon[-1], lat[-1], 'ro', markersize=10, label='End', zorder=5)

    ax1.set_xlabel('Longitude')
    ax1.set_ylabel('Latitude')
    ax1.set_title(f'Mission Path: {bag_name}')
    ax1.legend()
    ax1.grid(True, alpha=0.3)
    ax1.set_aspect('equal')
    plt.colorbar(scatter, ax=ax1, label='Time progression')

    # Right plot: Stats text
    ax2 = axes[1]
    ax2.axis('off')

    stats_text = f"""
MISSION STATISTICS
{'='*40}

Bag File: {bag_name}

TIME
  Start: {stats['start_time']}
  End: {stats['end_time']}
  Duration: {stats['duration']:.1f} seconds

LOCATION (WGS84)
  Longitude: {stats['lon_min']:.6f}° to {stats['lon_max']:.6f}°
  Latitude: {stats['lat_min']:.6f}° to {stats['lat_max']:.6f}°
  Span: {stats['lon_span_m']:.1f}m x {stats['lat_span_m']:.1f}m

DEPTH / ALTITUDE
  DVL Altitude: {stats['alt_min']:.2f}m to {stats['alt_max']:.2f}m
  Mean Altitude: {stats['alt_mean']:.2f}m

IMAGES EXTRACTED
  Down camera: {stats['down_images']} images
  Forward camera: {stats['forward_images']} images

POSE DATA
  Samples: {stats['pose_samples']}
  Rate: {stats['pose_rate']:.1f} Hz
"""

    ax2.text(0.05, 0.95, stats_text, transform=ax2.transAxes,
             fontsize=10, verticalalignment='top', fontfamily='monospace',
             bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()


def main():
    args = parse_args()
    start_time = time.time()
    start_event_id = None

    bag_path = Path(args.bag_file)
    if not bag_path.exists():
        print(f"Error: Bag file not found: {bag_path}")
        sys.exit(1)

    # Create output directory named after bag file
    bag_name = bag_path.stem
    output_base = Path(args.output_dir) / bag_name
    output_base.mkdir(parents=True, exist_ok=True)

    # VICARIUS: Log process start
    if VICARIUS_LOGGING:
        try:
            log = get_log()
            start_event_id = log.process_start(
                module="bag_metashape_export",
                purpose=f"Extract georeferenced images from {bag_name}",
                inputs=[str(bag_path)]
            )
        except Exception as e:
            print(f"  Warning: VICARIUS logging unavailable: {e}")

    try:
        stats = run_extraction(bag_path, output_base, bag_name, start_time)
    except BaseException as exc:  # an exit or an interrupt also ends the run
        _log_process_end(start_event_id, "failed", time.time() - start_time,
                         output_base, f"Extraction from {bag_name} stopped: {exc!r}")
        raise
    total_images = stats["down_images"] + stats["forward_images"]
    _log_process_end(start_event_id, "success", time.time() - start_time,
                     output_base, f"Extracted {total_images} images from {bag_name}")


def run_extraction(bag_path, output_base, bag_name, start_time):
    """Extract both cameras, write the reference CSVs and the mission map.

    Args:
        bag_path: The ROS1 bag to read.
        output_base: The folder named after the bag, already made.
        bag_name: The bag file name without .bag.
        start_time: time.time() when the run began, for the summary.

    Returns:
        The mission statistics, including the image count of each camera.
    """
    print(f"{'='*60}")
    print(f"ROS Bag Georeferenced Image Extractor")
    print(f"{'='*60}")
    print(f"Input: {bag_path}")
    print(f"Output: {output_base}")
    print()

    # Extract pose data
    print("Extracting pose data...")
    with Reader(str(bag_path)) as reader:
        typestore = setup_typestore(reader)
        pose_df = extract_poses(reader, typestore)
    print(f"  Found {len(pose_df)} pose messages")

    if pose_df.empty:
        print("Error: No pose data found. Cannot continue.")
        sys.exit(1)

    # Calculate statistics
    duration = (pose_df["timestamp_ns"].max() - pose_df["timestamp_ns"].min()) / 1e9
    start_ts = pose_df["timestamp_ns"].min() / 1e9
    end_ts = pose_df["timestamp_ns"].max() / 1e9

    stats = {
        "start_time": format_ast(start_ts),
        "end_time": format_ast(end_ts),
        "duration": duration,
        "lon_min": pose_df["x"].min(),
        "lon_max": pose_df["x"].max(),
        "lat_min": pose_df["y"].min(),
        "lat_max": pose_df["y"].max(),
        "lon_span_m": (pose_df["x"].max() - pose_df["x"].min()) * 111000 * np.cos(np.radians(pose_df["y"].mean())),
        "lat_span_m": (pose_df["y"].max() - pose_df["y"].min()) * 111000,
        "alt_min": pose_df["altitude_dvl"].min(),
        "alt_max": pose_df["altitude_dvl"].max(),
        "alt_mean": pose_df["altitude_dvl"].mean(),
        "pose_samples": len(pose_df),
        "pose_rate": len(pose_df) / duration if duration > 0 else 0,
        "down_images": 0,
        "forward_images": 0,
    }

    # Process each camera
    for camera_name, config in CAMERA_CONFIG.items():
        print(f"\nProcessing {camera_name} camera ({config['description']})...")

        image_dir = output_base / f"{camera_name}_images"

        with Reader(str(bag_path)) as reader:
            typestore = setup_typestore(reader)
            image_df = extract_and_save_images(
                reader, typestore,
                config["topic"], str(image_dir),
                camera_name, config["compressed"]
            )

        if image_df.empty:
            print(f"  No images found for {camera_name} camera")
            continue

        print(f"  Extracted {len(image_df)} images to {image_dir}")
        stats[f"{camera_name}_images"] = len(image_df)

        # Interpolate poses
        print(f"  Interpolating poses...")
        matched_df = interpolate_poses_to_images(image_df, pose_df)

        # Export CSV
        csv_path = output_base / f"{camera_name}_reference.csv"
        export_metashape_csv(matched_df, str(csv_path))
        print(f"  Exported reference: {csv_path}")

        if not matched_df.empty:
            print(f"    Altitude range: {matched_df['altitude'].min():.2f}m to {matched_df['altitude'].max():.2f}m")

    # Create mission map
    print(f"\nGenerating mission map...")
    map_path = output_base / "mission_map.png"
    create_mission_map(pose_df, str(map_path), bag_name, stats)
    print(f"  Saved: {map_path}")

    # Print summary
    elapsed = time.time() - start_time
    print(f"\n{'='*60}")
    print("EXTRACTION COMPLETE")
    print(f"{'='*60}")
    print(f"Output directory: {output_base}")
    print(f"  - down_images/: {stats['down_images']} images")
    print(f"  - down_reference.csv")
    print(f"  - forward_images/: {stats['forward_images']} images")
    print(f"  - forward_reference.csv")
    print(f"  - mission_map.png")
    print(f"  - Duration: {elapsed:.1f} seconds")
    print()
    print("METASHAPE IMPORT:")
    print("  1. Add photos from down_images/ or forward_images/")
    print("  2. Reference pane → Import → Select corresponding _reference.csv")
    print("  3. Settings: WGS84, Columns: Label=1, Lon=2, Lat=3, Alt=4, Yaw=5, Pitch=6, Roll=7")

    return stats


def _log_process_end(start_event_id, status, elapsed, output_base, notes):
    """Record the end of the run on the VICARIUS event log, paired with its start.

    Logging is best-effort: a failure prints one warning and never stops the run.

    Args:
        start_event_id: The id process_start returned, or None.
        status: "success" or "failed".
        elapsed: Seconds since the run began.
        output_base: The folder the run wrote into.
        notes: One sentence on the outcome.
    """
    if not VICARIUS_LOGGING:
        return
    try:
        get_log().process_end(
            module="bag_metashape_export",
            status=status,
            duration_sec=elapsed,
            parent_event_id=start_event_id,
            outputs=[str(output_base)],
            notes=notes,
        )
    except Exception as exc:
        print(f"  Warning: VICARIUS logging could not record the end of the run: {exc}")


if __name__ == "__main__":
    main()
