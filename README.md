# VECTOR (`bag_metashape_export`)

VECTOR (Bag Metashape Export) extracts the down-facing and forward-facing camera streams from one ROS1 `.bag`, joins each frame to an interpolated vehicle pose, and writes Agisoft Metashape import files. The operator runs it to start a 3D reconstruction from an AUV dive.

- Tags: AUV, 3D | Version: 1.1.0 | Type: extract | Status: active | Owner: Lauren K Olinger
- Repo: `vicarius/modules/bag_metashape_export/github_repo` (`laurenkolinger/bag_metashape_export`) | Related studies: S1_historical, S2_3D_structure, S3_colony_tracking

## What it does and why it exists

Agisoft Metashape builds a georeferenced 3D reconstruction from a folder of images and a reference table that gives a position and an attitude for each image. A rangerbot-class AUV records neither. It records a ROS1 `.bag`, a single file that interleaves raw camera messages and navigation messages on their own clocks. VECTOR decodes the camera messages into JPEGs and aligns every frame to the vehicle track, so the reconstruction starts from a standard Metashape image folder and reference CSV instead of a raw ROS bag.

The module reads one `.bag`, extracts the down-facing 4K science camera and the forward-facing ZED2 left camera to JPEG, linearly interpolates the `/pose` navigation track to each frame, and writes one Metashape-format georeference CSV per camera. It also renders a mission-map PNG so the operator can review the track and the sample counts before committing to a reconstruction.

The operator runs this module once per bag, right after a dive and before opening Metashape, as the first step of the 3D reconstruction workflow. The module stops at frames and reference tables; photogrammetry and model building happen in Metashape.

## Where it sits in the pipeline

The upstream input is a ROS1 `.bag` that the vehicle recorder writes during a dive; no VICARIUS module produces it. The operator supplies the bag path at run time.

The downstream consumer is Agisoft Metashape, which the operator runs by hand outside VICARIUS: add the extracted images as photos, import the matching reference CSV, and build the reconstruction.

This module stands apart from the platform's 3D survey chain, `3D_phase_1 -> manual_edit -> 3D_phase2 -> tagfab` (VOYAGER 1, Start manual edit, VOYAGER 2, then VIGIL). VOYAGER 1 builds its models from TCRMP transect video listed in the TCRMP 3D registry. No VICARIUS module reads this module's `down_images/`, `forward_images/` or reference CSVs; the Metashape project built from them by hand is the end of this module's line.

## Inputs

| Input | Type | Formats | Required | What it is |
|-------|------|---------|----------|------------|
| `bag_file` | file | `.bag` | yes | One ROS1 bag file that holds the camera image topics and the `/pose` navigation track. The path is supplied at run time and normally points at a file on the NAS. |

The bag must contain the `/pose` topic and at least one of the two camera topics. The script registers each custom message type from the `msgdef` embedded in its connection, so reading a custom type such as `rangerbot_msgs/pose` needs no external ROS message package.

The script reads three topics:

| Topic | Message type | Role |
|-------|--------------|------|
| `/pose` | `rangerbot_msgs/pose` | Navigation track. Each sample carries `x` (longitude), `y` (latitude), `depth`, `altitudeUsed` (DVL altitude above the seafloor), `heading`, `pitch`, `roll`. This topic is required; if it is absent or empty the run aborts. |
| `/science/image_raw` | `sensor_msgs/Image` | Down-facing 4K science camera. Drives `down_images/` and `down_reference.csv`. |
| `/zed2/zed_node/left/image_rect_color` | `sensor_msgs/Image` | Forward-facing ZED2 left camera. Drives `forward_images/` and `forward_reference.csv`. |

When a camera topic is missing, the script skips that camera and continues with the other. Other topics that can appear in these bags (`/pressure`, `/dvl_dr`, `/dvl_fix`) are declared in `module.yaml` as optional; the extractor ignores them. The script reads the `depth` field of `/pose` into memory but writes it to no output.

## Parameters

The module declares no parameters (`parameters: []` in `module.yaml`). The script's only runtime settings are its two positional arguments, `bag_file` and `output_dir`, which the Bag file and Output directory fields on the module homepage supply. `output_dir` is the base output directory: the script creates a subfolder named after the bag file inside it and writes every artifact there. Both arguments are required: a missing or blank `output_dir` stops the script with a usage message and exit status 2 before anything is written. Camera topics, JPEG quality and interpolation method are fixed in the script.

## Outputs and data-dictionary entries

The script creates `<output_dir>/<bag_name>/` and writes everything under it, where `<bag_name>` is the bag filename without its `.bag` extension. `<output_dir>` is exactly what the operator supplies: the CLI's second positional argument, or the runner form's Output directory field passed through unchanged. The `path_template` entries in `module.yaml` and the table below write that layout as `${output_dir}/{bag_name}/...`: `${output_dir}` is the Output directory and `{bag_name}` is the bag filename without `.bag`. This module never runs inside a numbered `inprocess/` run folder, because VICARIUS mints a run folder only for a module whose `module.yaml` sets `ui.style: launcher`.

Every artifact binds to a data-dictionary descriptor, the YAML file in the data dictionary that documents that output. Each descriptor is `status: draft`, and `module.yaml` marks `eml: true` on all five outputs. When a run launched through the runner (the module homepage or `vicarius run`, see How to run it) exits with status 0, the runner writes a metadata sidecar, `<file>.meta.json`, beside `down_reference.csv`, `forward_reference.csv` and `mission_map.png`. The runner matches `{bag_name}` as any one folder name under the Output directory and keeps only files written during that run, so a bag extracted earlier into the same Output directory gets no new sidecar. `down_images/` and `forward_images/` are folders and get none. A direct script call (From the CLI) writes no sidecar.

| Output dataset | Path template | Descriptor | What it is |
|----------------|---------------|------------|------------|
| `bag_metashape_export_down_images` | `${output_dir}/{bag_name}/down_images/` | [down_images](../../../_METADATA/dictionary/datasets/bag_metashape_export_down_images.yaml) | Directory of JPEG frames from the down-facing 4K science camera. Filenames are `down_{NNNN}.jpg`, where `NNNN` is the zero-padded four-digit message index in bag order (`down_0000.jpg`, `down_0001.jpg`, ...). The script decodes each frame to BGR per its ROS encoding and re-encodes it as JPEG at OpenCV quality 95. The resolution follows the source camera, and the script does not resize it. |
| `bag_metashape_export_forward_images` | `${output_dir}/{bag_name}/forward_images/` | [forward_images](../../../_METADATA/dictionary/datasets/bag_metashape_export_forward_images.yaml) | Directory of JPEG frames from the forward-facing ZED2 left-rectified camera. Filenames are `forward_{NNNN}.jpg` with the same four-digit index scheme and the same quality-95 JPEG encoding. |
| `bag_metashape_export_down_reference` | `${output_dir}/{bag_name}/down_reference.csv` | [down_reference](../../../_METADATA/dictionary/datasets/bag_metashape_export_down_reference.yaml) | Metashape camera-reference table for the down camera. One header row, then one row per down frame. Seven columns in Metashape import order: `label`, `longitude`, `latitude`, `altitude`, `yaw`, `pitch`, `roll` (WGS84 / EPSG:4326, attitude in degrees). |
| `bag_metashape_export_forward_reference` | `${output_dir}/{bag_name}/forward_reference.csv` | [forward_reference](../../../_METADATA/dictionary/datasets/bag_metashape_export_forward_reference.yaml) | Metashape camera-reference table for the forward camera. Same seven-column schema as `down_reference.csv`; the camera source and the `label` prefix differ. |
| `bag_metashape_export_mission_map` | `${output_dir}/{bag_name}/mission_map.png` | [mission_map](../../../_METADATA/dictionary/datasets/bag_metashape_export_mission_map.yaml) | One QA PNG. A two-panel matplotlib figure (14 by 7 inches, saved at 150 dpi): the left panel plots the `/pose` longitude against latitude, colored by time progression, with green Start and red End markers on equal-aspect Cartesian axes; the right panel is a monospace mission-statistics block, whose start and end times are in Atlantic Standard Time (`YYYY-MM-DD HH:MM:SS AST`) on any machine. The map is for review only. It is not georeferenced and is not a Metashape input. |

### Reference CSV schema

`down_reference.csv` and `forward_reference.csv` share one layout. Row 1 is the header; data starts on row 2. The script linearly interpolates the `/pose` track to each frame (`scipy.interpolate.interp1d`, `fill_value='extrapolate'`), then converts the attitude channels from radians to degrees.

| Column | Name | Content |
|--------|------|---------|
| 1 | `label` | Frame filename, for example `down_0000.jpg`. The join key to the image in `down_images/` or `forward_images/`. |
| 2 | `longitude` | Decimal degrees, WGS84 (EPSG:4326), interpolated from the `/pose` `x` field. |
| 3 | `latitude` | Decimal degrees, WGS84 (EPSG:4326), interpolated from the `/pose` `y` field. |
| 4 | `altitude` | Meters, interpolated from the `/pose` `altitudeUsed` field (DVL altitude above the seafloor). This is the only vertical channel written. `depth` is read but never exported. |
| 5 | `yaw` | Degrees, from `/pose` `heading` (radians converted to degrees). |
| 6 | `pitch` | Degrees, from `/pose` `pitch` (radians converted to degrees). |
| 7 | `roll` | Degrees, from `/pose` `roll` (radians converted to degrees). |

## How to run it

### From the UI

The VICARIUS UI serves on port 5090. The `vicarius` command starts it: it sweeps stale processes on port 5090, starts the Flask app detached, waits up to 15 seconds for the port to come up, and opens `http://127.0.0.1:5090/` (the root arms the loading splash and goes to `/desktop`):

```
vicarius
```

The `vicarius` launcher is a symlink at `~/.local/bin/vicarius`. When the command is not on the PATH, install it once with `bash /mnt/rip/vicarius_drive/vicarius_ui_os/install.sh`, then run `vicarius`. The first launch creates the UI's bundled virtual environment and installs the UI requirements. The UI server runs under that environment; the extractor runs under a different interpreter (see Environment for a UI run). To force a fresh server, run `/mnt/rip/vicarius_drive/vicarius_ui_os/restart_vicarius.sh`. To check that the server is up, run `curl -sf http://127.0.0.1:5090/desktop && echo UP`. That is all this module needs; `/mnt/rip/vicarius_drive/vicarius/_DOCS/START_HERE.md` covers the rest of the platform bootstrap.

Navigate to the module. The desktop loads at `http://127.0.0.1:5090/desktop`. Open the module browser at `http://127.0.0.1:5090/modules`, find the card labeled "VECTOR" (the module name is `bag_metashape_export`), and click it. The card opens the module homepage at `http://127.0.0.1:5090/modules/bag_metashape_export`, which also opens directly from its URL.

Fill the form and run. The homepage shows the generic runner form with two fields, labelled by the `ui:` block in `module.yaml`: Bag file and Output directory. Enter a Purpose (the runner requires it), paste the path to the `.bag` into Bag file, and fill Output directory with a folder the operator controls, for example a folder set aside on the NAS for this bag's extraction; the runner creates it when it does not exist. The homepage neither creates a run folder nor fills this field: left empty, the script stops with a usage message and writes nothing. The module takes no interactive prompts, so the runner drives the script from the form alone, and both Run (in page) and Run in terminal launch it with the form at its defaults. The extractor runs straight through to completion with no pause or resume step. A run takes roughly 1 to 5 minutes, depending on how many frames the bag holds.

Environment for a UI run. The runner launches the extractor as `python3 extract_georeferenced_images.py <bag_file> <output_dir>` (see `_build_argv` in the UI runner). The runner activates no per-module virtual environment and installs nothing from `requirements.txt`, and the module homepage has no field to select an interpreter. Run in page uses the `python3` that the UI server process inherited from the PATH of the shell that started the VICARIUS UI, which differs from the private virtual environment the UI itself runs under. Run in terminal uses the `python3` a login shell resolves. The extractor imports `rosbags`, `cv2` (opencv-python), `scipy`, `pandas`, `numpy`, and `matplotlib`. When the interpreter that runs the job lacks any one of them, the script stops with a `ModuleNotFoundError` and writes no output. `requirements.txt` also lists `pyyaml`, which the extractor never imports: `pyyaml` backs only the unused `src/` run-folder scaffolding (`init_run.py`, `shelve_run.py`), so a missing copy does not stop extraction. Before the first UI run, test the interpreter in the shell that launches the UI:

```
python3 -c "import rosbags, cv2, scipy, pandas, numpy, matplotlib; print('deps OK')"
```

A printed `deps OK` means a UI run imports cleanly. A `ModuleNotFoundError` means that interpreter cannot run the extractor. To fix it, either install the dependencies into that interpreter with `python3 -m pip install -r requirements.txt` from the `github_repo` directory and start the UI from that same shell, or use the CLI route below with a dedicated Python 3.10 or newer virtual environment that holds `requirements.txt`. The module ships no pre-built virtual environment; the Resume from cold section gives the commands to build one.

### From the CLI

The script takes two positional arguments and no flags:

```
python3 extract_georeferenced_images.py <bag_file> <output_dir>
```

Run the script with a Python 3.10 or newer interpreter that has `requirements.txt` installed. The Resume from cold section below builds and activates a dedicated `.venv` inside `github_repo` in four commands.

Example against the smoke-test bag (see Resume from cold, Inputs), run from the module `github_repo` directory:

```
python3 extract_georeferenced_images.py tests/DocNsur_1_UTC_2026-01-07_16-03-26.bag /path/to/output
# writes /path/to/output/DocNsur_1_UTC_2026-01-07_16-03-26/
#   down_images/, forward_images/, down_reference.csv, forward_reference.csv, mission_map.png
```

The entry script is `extract_georeferenced_images.py` at the `github_repo` root (the `cli.main_script` in `module.yaml`). It accepts no `--input`, `--output`, or `--purpose` flags, and the module has no presets or `analysis_params.yaml`.

Getting a run into the platform's audit trail. A direct script call writes no row to `vicarius/_METADATA/logs/processing_log.csv` and no metadata sidecar (see Outputs and data-dictionary entries). To record a real extraction, launch it through the platform's generic run command, which shares its launch code with the module homepage:

```
vicarius run bag_metashape_export --input <bag_file> --output <existing_directory> --purpose "<why>"
```

`--output` must point at a directory that already exists. Like a homepage launch, this command creates no numbered run folder under `inprocess/`: the extractor writes `<output>/<bag_name>/` directly under the directory supplied, as the raw script call does. The module declares no parameters, so the command passes no `--param`. On completion, success or failure, the command appends one row to `processing_log.csv`, the same audit trail a UI-launched run produces, and on success it writes the metadata sidecars described under Outputs and data-dictionary entries.

## How it works inside

One script, `extract_georeferenced_images.py`, does the whole job; there are no step modules. The order of operations in `main()`:

1. `parse_args` reads the two required positionals, `bag_file` and `output_dir`, and stops with a usage message when `output_dir` is blank.
2. `main` checks that the bag exists, sets `bag_name` to the bag stem, and creates `output_base = output_dir / bag_name`.
3. If the VICARIUS logging module imports, `main` calls `process_start` on the event log. Logging is best-effort: if the import or call fails, the script prints a warning and continues.
4. `main` hands the work to `run_extraction`, which opens the bag with `rosbags.rosbag1.Reader`. `setup_typestore` builds a `ROS1_NOETIC` typestore and registers the embedded `msgdef` of each connection, which is how custom types such as `rangerbot_msgs/pose` deserialize without an external package.
5. `extract_poses` reads every `/pose` message into a DataFrame (`timestamp_ns`, `x`, `y`, `depth`, `altitude_dvl`, `heading`, `pitch`, `roll`). If the DataFrame is empty, `run_extraction` prints an error and exits with status 1.
6. `run_extraction` computes the mission statistics: duration, longitude and latitude range, a metric span (degrees times 111000 m per degree, longitude scaled by `cos(latitude)`), DVL altitude min, max, and mean, pose sample count, and pose rate.
7. For each camera in `CAMERA_CONFIG` (`down`, then `forward`): `extract_and_save_images` reads the camera topic message by message, decodes each `sensor_msgs/Image` to BGR by its `encoding` (`mono8`, `bgr8`, `rgb8`, `bgra8`, or a generic three-channel fallback), and writes `{prefix}_{idx:04d}.jpg` at JPEG quality 95. It records the image header timestamp, the bag receive timestamp, and the index for each frame. `interpolate_poses_to_images` then linearly interpolates the six pose channels to the bag receive timestamp of each frame and converts heading, pitch, and roll from radians to degrees. `export_metashape_csv` writes the seven-column CSV.
8. `create_mission_map` renders the two-panel PNG from the pose track and the statistics.
9. `run_extraction` prints an extraction summary and the Metashape import settings. `main` then calls `process_end` on the event log with the start event's id, so the two events pair up. A run that stops early, on an error, an exit or an interrupt, records a `failed` end event before it stops. Logging stays best-effort: a failed call prints one warning and the run carries on.

External software and versions come from `requirements.txt`: `rosbags>=0.9.0`, `numpy>=1.24.0`, `pandas>=2.0.0`, `scipy>=1.10.0`, `opencv-python>=4.8.0`, `matplotlib>=3.7.0`, `pyyaml>=6.0`. The runtime is Python 3.10 or newer, tested on Ubuntu 22.04 and 24.04, and needs no GPU.

## Gotchas and troubleshooting

- The script interpolates pose at the bag receive time of each frame. It stores the image header (capture) timestamp in the field `timestamp_ns` but interpolates against `bag_timestamp_ns`, the time the recorder received the message. When the recorder's receive time lags the sensor's capture time, every CSV row inherits that offset. Version 1.0.0 and version 1.0.1 both apply no clock-offset alignment between the pose and image streams. Verify a known position on the mission map before trusting the georeference.
- The extractor assumes `/pose` `x` is longitude and `y` is latitude, following the field comments in the script. If the upstream convention is swapped, the CSVs stay self-consistent but plot in the wrong place; check against a known fix.
- ROS1 bags only: the script reads with `rosbags.rosbag1.Reader`, which cannot open `.mcap` or ROS2 bags.
- `CAMERA_CONFIG` hard-codes exactly two cameras. Adding or renaming a stream takes a code edit at the top of `extract_georeferenced_images.py`; no runtime flag remaps topics.
- A missing or empty `/pose` topic aborts the run with exit status 1 and the message "No pose data found. Cannot continue." A missing camera topic only draws a warning: the script skips that camera and continues.
- A bag path that does not exist exits with status 1 and "Bag file not found" before any work starts.
- The script hard-codes JPEG quality (95), the per-encoding decode path, and image dimensions.
- The extractor needs `rosbags`, `cv2` (opencv-python), `scipy`, `pandas`, `numpy`, and `matplotlib`, which not every VICARIUS interpreter holds. The runner launches the module with a bare `python3` and activates no per-module virtual environment, so a UI run whose interpreter lacks a dependency stops with a `ModuleNotFoundError` and writes no output. The From the UI section gives the one-line import check and the fix. The CLI route avoids the failure with a Python 3.10 or newer virtual environment the operator builds and fills from `requirements.txt`; the Resume from cold section gives the commands.
- The generic run-folder scaffolding under `src/` (`init_run.py`, `shelve_run.py`) is not part of this extractor: the script never imports or calls either file, and this module never runs inside a run folder, because it is not `ui.style: launcher` (see Outputs and data-dictionary entries).
- `module.yaml` declares no parameters on purpose. The runner passes every declared parameter to a script like this one as a `--name value` flag, and the extractor takes only its two positional arguments, so any parameter entry would make argparse stop the launch with "unrecognized arguments".

## Resume from cold

This section assumes the VICARIUS platform is already running. To bring up the UI itself, follow `/mnt/rip/vicarius_drive/vicarius/_DOCS/START_HERE.md`.

Environment. The module runs on Python 3.10 or newer with no GPU and ships no pre-built virtual environment. Create one, activate it, and install the module's `requirements.txt`, from the `github_repo` directory:

```
cd /mnt/rip/vicarius_drive/vicarius/modules/bag_metashape_export/github_repo
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

These commands build a dedicated interpreter at `.venv/bin/python` inside `github_repo` and install `rosbags`, `numpy`, `pandas`, `scipy`, `opencv-python`, `matplotlib`, and `pyyaml`. `.gitignore` already lists `.venv`, so the environment stays out of version control. Activate it with `source .venv/bin/activate` in any shell before running the extractor from the CLI. The VICARIUS runner neither pins nor activates this interpreter: it launches the module with a bare `python3` (see `_build_argv` in the UI runner), inherited from the shell that started the UI, and installs nothing from `requirements.txt`. `module.yaml` declares only `python_version: ">=3.10"` and `dependencies: requirements.txt`, and the module page offers no interpreter selector. Any Python 3.10 or newer environment with `requirements.txt` installed runs the extractor from the CLI; for a UI run, the interpreter on the PATH that the UI server process inherited must import the dependencies. Test any interpreter before relying on it:

```
python3 -c "import rosbags, cv2, scipy, pandas, numpy, matplotlib; print('deps OK')"
```

A `ModuleNotFoundError` here means that interpreter cannot run the extractor. The optional event logging looks for the VICARIUS logging module under `$VICARIUS_ROOT/_logging/src`, and under the platform root `/mnt/rip/vicarius_drive/vicarius/_logging/src` when `VICARIUS_ROOT` is unset (see `/mnt/rip/vicarius_drive/vicarius/_DOCS/START_HERE.md`). Logging is best-effort: when the script cannot find the logging module it runs without it, and extraction proceeds either way.

Inputs. The input is one ROS1 `.bag`, supplied by path at run time and normally on the NAS. A 1.5 GB smoke-test bag sits in the lab machine's copy of this clone at `tests/DocNsur_1_UTC_2026-01-07_16-03-26.bag`. Git ignores `.bag` files, so the GitHub repository does not hold it: a fresh clone has no test bag, and the quick suite in `tests/` needs none.

Outputs. The script writes to `<output_dir>/<bag_name>/`, where `<output_dir>` is the CLI's second positional argument or the runner form's Output directory field, and `<bag_name>` is the bag filename without `.bag`. This module never runs inside a numbered `inprocess/{run_name}/` run folder (see Outputs and data-dictionary entries). The output folder contains `down_images/`, `forward_images/`, `down_reference.csv`, `forward_reference.csv`, and `mission_map.png`.

Run it. From the CLI, with the `.venv` from the Environment step active, run from the module `github_repo` directory. The module homepage's Run buttons also work. The raw script call below writes no row to `processing_log.csv`; use `vicarius run` (see From the CLI) when the run must appear in the platform's audit trail:

```
source .venv/bin/activate   # if the environment is not already active
python3 extract_georeferenced_images.py tests/DocNsur_1_UTC_2026-01-07_16-03-26.bag ./out
```

Verify success. The script exits with status 0 and prints "EXTRACTION COMPLETE". The output folder holds `down_images/` and `forward_images/` populated with `down_0000.jpg`, `forward_0000.jpg`, and so on, both `*_reference.csv` files, and `mission_map.png`. Each reference CSV has one header row plus one seven-column data row per frame, so the number of data rows in `down_reference.csv` equals the number of files in `down_images/`. Open `mission_map.png` and confirm the plotted track matches the expected dive area.

Metashape import. After extraction, in Metashape: add photos from `down_images/` or `forward_images/`; in the Reference pane, import the matching `down_reference.csv` or `forward_reference.csv`; in the import dialog set Coordinate System to `WGS 84 (EPSG:4326)`, Columns to Label=1, Longitude=2, Latitude=3, Altitude=4, Yaw=5, Pitch=6, Roll=7, Start row to 2, and Rotation format to `Yaw, Pitch, Roll (degrees)`. These values are also recorded in `module.yaml` under `metashape_import`.

## Provenance and links

- Repo: `vicarius/modules/bag_metashape_export/github_repo`
- Entry script: `extract_georeferenced_images.py`
- Related studies: S1_historical, S2_3D_structure, S3_colony_tracking
- Survey chain: outside it; the 3D survey chain is `3D_phase_1 -> manual_edit -> 3D_phase2 -> tagfab`.
- Data-dictionary descriptors:
  - [bag_metashape_export_down_images](../../../_METADATA/dictionary/datasets/bag_metashape_export_down_images.yaml)
  - [bag_metashape_export_forward_images](../../../_METADATA/dictionary/datasets/bag_metashape_export_forward_images.yaml)
  - [bag_metashape_export_down_reference](../../../_METADATA/dictionary/datasets/bag_metashape_export_down_reference.yaml)
  - [bag_metashape_export_forward_reference](../../../_METADATA/dictionary/datasets/bag_metashape_export_forward_reference.yaml)
  - [bag_metashape_export_mission_map](../../../_METADATA/dictionary/datasets/bag_metashape_export_mission_map.yaml)
- Platform bootstrap: `/mnt/rip/vicarius_drive/vicarius/_DOCS/START_HERE.md`

## Changelog

| Version | Date | Changes |
|---------|------|---------|
| 1.1.0 | 2026-12-24 | A run folder made by `src/init_run.py` now stores a `code` block (repository, branch, full commit, unsaved changes yes or no, module version, desktop commit) in its `analysis_params.yaml`. `module.yaml` declares contract 2. The tests in `tests/` are tracked; only `.bag` files are ignored. |
| 1.0.1 | 2026-10-29 | Fixed the desktop launch: `module.yaml` carried a duplicate `output_dir` parameter that reached the script as a flag it rejects, so neither Run button could start an extraction; the two form fields now reach the script as its two positional arguments. The five outputs' path templates now match where the script actually writes, so a finished run gets a sidecar beside the two reference CSVs and the mission map. The `VICARIUS_ROOT` fallback in the extractor now names the real platform root, so event logging no longer switches off silently when that variable is unset. |
| 1.0.0 | 2026-02-04 | Initial VICARIUS integration. |
