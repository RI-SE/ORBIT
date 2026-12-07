# ORBIT User Guide

Complete guide for creating OpenDRIVE road networks from aerial imagery using ORBIT.

**Version**: 0.13.0 | **OpenDRIVE**: 1.8

---

## Contents

- [Getting Started](#getting-started)
- [Basic Workflow](#basic-workflow)
- [Drawing Polylines](#drawing-polylines)
- [Creating Roads](#creating-roads)
- [Lane Sections](#lane-sections)
- [Junctions](#junctions)
- [Connecting Roads](#connecting-roads)
- [Junction Groups](#junction-groups)
- [Lane Connections](#lane-connections)
- [Signals & Objects](#signals--objects)
- [Parking Spaces](#parking-spaces)
- [Georeferencing](#georeferencing)
- [Import Features](#import-features)
- [Export to OpenDRIVE](#export-to-opendrive)
- [Export Layout Mask](#export-layout-mask)
- [View Controls](#view-controls)
- [Preferences](#preferences)
- [Keyboard Shortcuts](#keyboard-shortcuts)
- [Troubleshooting](#troubleshooting)
- [Best Practices](#best-practices)

### How Do I...?

| Task | See |
|------|-----|
| Trace a road on the image | [Drawing Polylines](#drawing-polylines) |
| Turn polylines into a road with lanes | [Creating Roads](#creating-roads) |
| Change lane count / width for a whole road | [Creating Roads → Road Properties](#road-properties) |
| Change lanes along part of a road | [Lane Sections](#lane-sections) |
| Add a turn lane / model a lane split or merge | [Adding and Removing Lanes](#adding-and-removing-lanes) |
| Connect roads at an intersection | [Junctions](#junctions), [Connecting Roads](#connecting-roads) |
| Define which lane leads where in a junction | [Lane Connections](#lane-connections) |
| Build a roundabout | [Junctions → Roundabout Wizard](#roundabout-wizard) |
| Place traffic signs, poles, buildings | [Signals & Objects](#signals--objects) |
| Map pixels to real-world coordinates | [Georeferencing](#georeferencing) |
| Start from OpenStreetMap data | [Import Features](#import-features) |
| Produce the .xodr file | [Export to OpenDRIVE](#export-to-opendrive) |
| Fix an export or drawing problem | [Troubleshooting](#troubleshooting) |

---

## Getting Started

### Installation

```bash
# Using uv (recommended)
uv sync

# Or using pip
pip install -e .
```

### Launch

```bash
# Start with image
orbit path/to/aerial_image.jpg

# Start empty (load image via File menu)
orbit

# Enable verbose logging
orbit --verbose

# Enable XSD schema validation for exports
orbit --xodr_schema /path/to/OpenDRIVE_Core.xsd
```

> **Note**: If `orbit` is not in your PATH, use `uv run orbit` instead.

---

## Basic Workflow

![ORBIT interface overview](screenshot_ui_overview.png)

The typical workflow from aerial image to OpenDRIVE export:

```
Load Image → Draw Polylines → Create Roads → Add Junctions → Georeference → Export
```

### Quick Start Example

1. **Load image**: `orbit intersection.jpg` or File → Load Image
2. **Draw centerline**: Click "New Polyline", trace road center, double-click to finish
3. **Set as centerline**: Double-click polyline, change Line Type to "Centerline"
4. **Draw boundaries** (optional): trace lane edges; road marks are set per lane in Lane Properties
5. **Create road**: Select polylines, press Ctrl+G to group into road
6. **Add control points**: Georeferencing → Control Points (minimum 3 points)
7. **Export**: File → Export → Export to OpenDrive

---

## Drawing Polylines

![Drawing mode](screenshot_drawing_mode.png)

Polylines represent road centerlines and lane boundaries.

### Line Types

| Type | Color | Purpose |
|------|-------|---------|
| **Centerline** | Orange | Road reference line (exactly one per road) |
| **Lane Boundary** | Cyan | Visual lane markings (solid, broken, etc.) |

New polylines default to **Lane Boundary**. Change type via double-click.

### Drawing Operations

**Start Drawing**:
- Click "New Polyline" in the toolbar
- Or press **Ctrl+P**
- Or menu: Draw → New Polyline

**Add Points**:
- Click on image to add points
- Points connect with colored lines

**Finish Polyline**:
- **Double-click** to finish
- Or press **Enter**
- Or press **Escape** to cancel

### Editing Points

| Action | How |
|--------|-----|
| Move point | Click and drag |
| Insert point | Ctrl+Click on line segment |
| Delete point | Right-click on point |
| Delete polyline | Select + Delete key |

### Batch Delete

For deleting multiple items at once:

1. Use area selection to select multiple items on the canvas
2. Press **Delete** or use Edit → Delete Selected
3. A confirmation dialog appears showing all items to be deleted in a tree view
4. Review and confirm to delete

### Polyline Properties

Double-click a polyline to edit:

- **Line Type**: Centerline or Lane Boundary

Road marks are not stored on polylines. Set them on the lane (Lane Properties).
Projects saved by older versions had a mark type on boundary polylines; on
opening, it is copied to the lane it used to override on export, and a dialog
lists what changed.

---

## Creating Roads

Roads group polylines and define lane configuration.

### Method 1: Quick Creation

1. Select a polyline by clicking on it
2. Press **Ctrl+G** (or Roads → Group to Road)
3. Fill in road properties
4. Click OK

### Method 2: Create Empty Road First

1. Open Roads panel (right sidebar)
2. Click "New Road"
3. Fill in properties
4. Assign polylines later via "Assign Selected"

### Road Properties

![Road properties dialog](screenshot_road_properties_dialog.png)

**Basic Properties**:
- **Road Name**: Descriptive name (e.g., "Main Street")
- **Road Type**: ASAM OpenDRIVE road type (motorway, town, rural, etc.)
- **Speed Limit**: In km/h (0 = no limit)

**Centerline Selection**:
- Green: Exactly one centerline (correct)
- Orange: No centerline (needs one)
- Red: Multiple centerlines (only one allowed)

**Lane Configuration**:
- **Left/Right Lanes**: Number of lanes in each direction
- **Lane Width**: Default width in meters (1.0-10.0m, default 3.5m)
- **Traffic Direction**: Right-hand (default) or left-hand traffic

### Roads Panel Operations

The Roads panel shows a hierarchical tree:

```
├─ Highway 101 (motorway) - 100 km/h
│  ├─ Polyline (5 points)
│  └─ Polyline (8 points)
├─ Main Street (town) - 50 km/h
│  └─ Polyline (12 points)
└─ Unassigned Polylines
   └─ Polyline (3 points)
```

- **Double-click** road → Edit properties
- **Right-click** road → Context menu (Edit, Delete)
- **Double-click** polyline → Highlight in view

---

## Lane Sections

![Road Tree with sections and context menu](screenshot_road_tree_sections.png)

Roads can be divided into sections where lane configuration changes.

Section commands live in three places:

| Right-click on... | Menu items |
|---|---|
| A **centerline point** on the canvas | Split Section Here, Split Road Here, Delete Point |
| A **section** in the Road Tree | Edit Section Properties, Add Lane..., Delete Section (shown only when the road has more than one section) |
| A **lane** in the Road Tree | Edit Lane Properties, Remove Lane |

### Creating Sections

1. Right-click on a centerline point
2. Select "Split Section Here"
3. A new section is created with the same lane configuration
4. Edit each section independently

### Editing Sections

1. In Road Tree, expand road to see sections
2. Double-click section or right-click → "Edit Section Properties"
3. Modify the `singleSide` attribute if needed (OpenDRIVE attribute)

### Merging Sections

Two or more consecutive sections with the same lane IDs can be merged back into one:

1. In the Road Tree, hold **Shift** and click to select two or more consecutive sections under the same road
2. Right-click → **Merge Lane Sections**
3. If any lane attributes differ across sections (speed limit, road mark type, etc.) a dialog appears — choose which value to keep per attribute
4. Width is always handled as a linear taper: start width from the first section, end width from the last

> **Note**: Merging resets the width polynomial to linear. If sections had cubic width polynomials those are simplified.

### Adding and Removing Lanes

![Add lane dialog](screenshot_add_lane_dialog.png)

A lane can be added to or removed from a single section — this is how lane
splits, merges, and turn pockets are modeled:

1. In the Road Tree, expand the road and right-click a section → **Add Lane...**
2. Choose the side (left/right) and insert position (innermost = next to the
   center lane)
3. Set lane type and road mark
4. Set width: equal start/end values give a constant width; different values
   give a linear taper (e.g. 0 → 3.5 m for a lane that appears)

Outward lanes on the same side are renumbered automatically, and lane
links and junction lane connections are updated to follow the renumbered
lanes. Lanes of type **median** are drawn with a diagonal hatch pattern on
the canvas (in the side color) so painted separation areas stand out from
driving lanes. To remove a lane, right-click it in the Road Tree → **Remove Lane**
(junction connections referencing the lane are deleted; undo restores them).

> **Warning**: Changing the road-level lane counts in Road Properties
> regenerates all lanes and replaces custom sections with a single uniform
> section. A confirmation is shown when sections would be lost.

### Example: Turn Lane at a Junction (Lane Split)

To model a turn pocket that tapers out of a through lane before a junction:

1. Split the section twice on the approach: right-click a centerline point at
   the start of the taper → **Split Section Here**, and again where the pocket
   reaches full width. This gives three sections: approach / taper / pocket.
2. **Taper section** → Add Lane...: travel side, innermost position, driving,
   width 0 → 3.5 m.
3. **Pocket section** → Add Lane...: same position, constant 3.5 m.
4. Open the junction's **Edit Lane Connections** and add the turn movement
   from the new pocket lane (the existing connections keep following the
   renumbered through lane automatically).

For a merge lane after the junction, mirror the pattern with a
3.5 → 0 m taper.

### Example: Approach Splitting into Left/Right Turn Lanes

Where a single-lane approach to a T-junction widens into a dedicated
left-turn lane and right-turn lane:

1. Split the approach section twice: where both lanes reach full width and
   where the widening begins. This gives full-width / taper / single-lane
   sections.
2. **Full-width section** → Add Lane...: approach side, **innermost**
   position, driving, constant width. The innermost lane is the leftmost
   lane in the direction of travel, so it becomes the left-turn lane; the
   original lane is renumbered outward and becomes the right-turn lane.
3. **Taper section** → Add Lane...: same position, tapering to 0 toward the
   single-lane section. Width start/end follow the road's s-direction: if
   the junction is at the road's *start*, the taper is 3.5 → 0 m; if at the
   *end*, 0 → 3.5 m.
4. Open **Edit Lane Connections**: the original lane's movements were
   remapped to the renumbered (outer) lane. Move the left-turn connection to
   the new innermost lane and keep the right turn on the outer lane.

### Section Properties

- **Section Number**: Sequential numbering (1, 2, 3...)
- **s_start / s_end**: Position along centerline
- **singleSide**: OpenDRIVE attribute (left, right, or none)

### Lane Properties

![Lane properties dialog](screenshot_lane_properties_dialog.png)

Double-click a lane in the Road Tree (or right-click → **Edit Lane
Properties**) to edit an individual lane within a section:

- **Lane Type**: driving, biking, sidewalk, shoulder, parking, etc.
- **Road Marks**: a list of marks along the lane, each starting at an s-offset
  (metres from the section start) and valid until the next one, e.g. solid
  turning broken. **Add** copies the selected mark 10 m further on; the first
  always starts at 0. Each mark has type, color, weight, width, lane change
  (Default = both, none on the centre lane) and **Dash Length** / **Dash Gap**
  for broken marks. Set both to export them as an OpenDRIVE `<type><line>`;
  **Default** leaves the dash pattern to the simulator. The centre lane (lane 0)
  holds the centre-line marks, also on connecting roads. Splitting or merging
  sections keeps the marks in place.
- **Width**: constant, or check **Variable width** for a linear start → end
  taper; advanced polynomial coefficients (b, c, d) are available under
  Advanced
- **Speed**: per-lane speed limit
- **Access**: bicycle/pedestrian access restrictions
- **Outer Boundary**: bind the lane's outer edge to a drawn polyline
  (explicit boundary) instead of the width-based offset
- **OpenDRIVE 1.8**: direction, advisory, level flag, and explicit
  predecessor/successor lane links (0 = none)
- **Junction Connections**: every junction movement that starts or ends in
  this lane, with editable connecting road and connecting-road lane — a
  quick alternative to the junction's full lane connection editor (which is
  still needed to add or remove movements)

For **connecting road lanes** (double-click a lane inside a junction), the
dialog instead shows a **Road Attachments** group: the incoming and outgoing
road lanes this connecting-road lane links, each editable — pick a different
lane to reattach the movement, e.g. onto a newly added turn pocket.

---

## Junctions

Junctions handle intersections where multiple roads meet.

### Creating a Junction

1. Press **Ctrl+J** or Roads → Add Junction
2. Click on the map where the intersection is located
3. Fill in junction properties:
   - **Junction Name**: e.g., "Main & Oak Intersection"
   - **Junction Type**: default or virtual
   - **Connected Roads**: Select and add roads
4. Click OK

### Junction Operations

- **Move junction**: Click and drag the marker
- **Edit junction**: Double-click the marker
- **Delete junction**: Select + Delete key
- **Merge Selected Roads**: Roads → Merge Selected Roads (merges roads that share a junction endpoint)

### Junction Types

- **default**: Normal intersection (T-junction, crossroads)
- **virtual**: Path crossing without traffic connection

### Roundabout Wizard

![Roundabout wizard dialog](screenshot_roundabout_wizard.png)

Create roundabouts via Roads → Create Roundabout (**Ctrl+Shift+R**):

- **Center Point**: Click "Pick on Map" or enter coordinates
- **Radius**: Ring radius (enter or "Pick Radius from Map") and ring resolution
- **Lanes**: Number of circular lanes
- **Traffic Direction**: Clockwise or counter-clockwise
- **Approach Roads**: Select connecting roads

---

## Connecting Roads

Connecting roads define the paths vehicles take through junctions. Each connecting road links an incoming road to an outgoing road with its own geometry.

### What Are Connecting Roads?

In OpenDRIVE, junctions contain short road segments (connecting roads) that describe each valid path through the intersection. For example, a T-junction might have connecting roads for left-turn, right-turn, and through movements.

### Editing Connecting Roads

1. In the Elements tree, expand a junction to see its connecting roads
2. Right-click a connecting road → **Edit Properties**
3. Configure:
   - **Lane Configuration**: Left and right lane counts
   - **Contact Points**: Start/end contact point for predecessor and successor roads
   - **Geometry Type**: ParamPoly3D (smooth curve) or Polyline
   - **Tangent Scale**: Adjusts the curvature of ParamPoly3D geometry (higher values produce wider curves)

### ParamPoly3D Geometry

Connecting roads use parametric cubic polynomials (ParamPoly3D) for smooth curves through junctions. The geometry is defined by polynomial coefficients (aU, bU, cU, dU, aV, bV, cV, dV) that are typically computed automatically from the road endpoints and headings.

Use the **Tangent Scale** slider to adjust how tightly the connecting road curves between its endpoints.

---

## Junction Groups

Junction groups combine multiple junctions into a logical unit, as defined in OpenDRIVE 1.8.

### Creating Junction Groups

1. Go to **Edit → Junction Groups**
2. Click "Add Group"
3. Set group properties:
   - **Name**: Descriptive name
   - **Group Type**: One of:
     - `roundabout` — for roundabout junctions
     - `complexJunction` — for complex multi-junction intersections
     - `highwayInterchange` — for highway interchange structures
4. Assign junctions to the group from the available junctions list

---

## Lane Connections

Lane connections define the lane-level mappings through junctions — which incoming lane connects to which outgoing lane.

![Lane connections dialog](screenshot_lane_connections_dialog.png)

### Editing Lane Connections

1. Right-click a junction in the Elements tree → **Edit Lane Connections**
2. The connection table shows:
   - **From Road / Lane**: Incoming road and lane ID
   - **To Road / Lane**: Outgoing road and lane ID
   - **Connecting Road**: The connecting road providing the geometry
   - **Turn Type**: straight, left, right, uturn, merge, or diverge
   - **Priority**: Connection priority value
3. Use **Auto-Generate** to automatically create lane connections based on road geometry and lane counts

Connecting road lane widths are taken from the road lanes each movement
connects, and follow later edits to those lanes. After changing lane widths on
an approach road, use **Refresh Widths From Roads** in the junction dialog (or
re-align the junction) to pull the new widths into the connecting roads. Export
reports any movement whose lanes do not exist, any lane left without a movement,
and any remaining width step at a junction boundary.

---

## Signals & Objects

### Signals (Traffic Signs)

Place traffic signs from country-specific sign libraries.

**Adding a Signal**:
1. Press **Ctrl+T** or Draw → Add Signal
2. Click on the map to place the signal
3. In the signal dialog:
   - Select from the **sign library** (organized by category)
   - Set signal properties (value, orientation, width, height)
   - Assign to a road
4. Click OK

**Editing/Removing**:
- Double-click a signal to edit properties
- Right-click → Edit Properties or Remove

### Objects (Road Furniture)

Place physical objects along roads.

**Adding an Object**:
1. Press **Ctrl+Alt+O** or Draw → Add Object
2. Click on the map to place the object
3. Select object type:
   - Lamppost
   - Guardrail
   - Building
   - Trees
   - Bush
4. Set properties (dimensions, orientation, road assignment)
5. Click OK

**Editing/Removing**:
- Double-click an object to edit properties
- Right-click → Edit Properties or Remove

### Land Use Areas

Draw polygon areas representing land use and natural features.

**Adding a Land Use Area**:
1. Press **Ctrl+Shift+L** or Draw → Add Land Use
2. A dialog asks for the land use type:
   - Forest, Farmland, Meadow / Grass, Scrub / Heath, Water, Wetland
3. Click on the map to place polygon vertices; double-click or press **Enter** to finish
4. Press **Esc** to cancel

**Panning while drawing**: Hold **Shift** and drag to pan the view without placing a vertex. This works for land use, parking, and any other polygon drawing mode.

**Editing**:
- Double-click a land use area to open properties
- The **Type** field is a drop-down — you can change the land use category after placement

---

## Parking Spaces

### Adding Parking

1. Press **Ctrl+Shift+P** or Draw → Add Parking
2. Choose drawing mode:
   - **Single space**: Click to place an individual parking space
   - **Polygon area**: Multi-click to draw a parking lot outline, double-click to finish

### Parking Properties

**Type** (ParkingType):
- Surface, Underground, Multi-storey, Rooftop, Street, Carports

**Access** (ParkingAccess):
- Standard, Handicapped, Private, Reserved, Permit, Company, Customers, Residents, Women

**Dimensions and Layout**:
- **Capacity**: Number of parking spaces (for lots)
- **Width**: Space width in meters (default 2.5m)
- **Length**: Space length in meters (default 5.0m)
- **Orientation**: Angle in degrees

**Road Assignment**:
- Assign to a road for s/t coordinate calculation in OpenDRIVE export

---

## Georeferencing

![Georeferencing dialog](screenshot_georeference_dialog.png)

Georeferencing converts pixel coordinates to real-world geographic coordinates.

### Why Georeference?

- Accurate distance measurements (lane widths in meters)
- OpenDRIVE export requires metric coordinates
- OSM import requires image-to-world mapping
- GIS integration

### Adding Control Points

1. Go to **Georeferencing → Control Points** (Ctrl+Shift+G)
2. Click "Pick Point on Image"
3. Click on a distinctive feature
4. Enter latitude/longitude coordinates
5. Click "Add Control Point"
6. Repeat (minimum 3 points required)

**CSV Import**: Import control points from a CSV file with columns for pixel coordinates and geographic coordinates.

### Control Point Placement

**Good placement**:
- Spread across entire image
- Cover corners and edges
- Use distinctive features (road intersections, building corners)
- Verify coordinates from reliable sources

**Poor placement** (avoid):
- All points clustered in one area
- Points in a straight line
- Vague features

### Transformation Methods

- **Affine** (3+ points): Best for orthoimages, nadir views
- **Homography** (4+ points): Best for drone images, oblique angles

### Uncertainty Analysis

![Uncertainty overlay](screenshot_uncertainty.png)

For quality assessment:
- Click "Compute Uncertainty (Monte Carlo)"
- Review mean/max uncertainty
- Enable View → Uncertainty Overlay to visualize
- Use "Suggest GCP Locations" for optimal placement

### Additional Georeferencing Tools

- **Adjust Alignment** (Ctrl+Shift+A): Fine-tune image alignment using arrow keys for incremental adjustments
- **Measure Distance** (Ctrl+M): Measure real-world distances between two points on the image
- **Show Scale Factor** (Ctrl+K): Display the current meters-per-pixel scale factor

See the [Georeferencing Guide](GEOREFERENCING.md) for complete details.

---

## Import Features

### OpenStreetMap Import

Import road networks from OSM via Overpass API.

**Prerequisites**:
- Image loaded in ORBIT
- At least 3 control points set up

**Process**:
1. File → Import → Import OpenStreetMap Data (Ctrl+Shift+I)
2. Configure options:
   - Import Mode: Add or Replace
   - Detail Level: Moderate or Full
   - Lane Width: Default when not in OSM
3. Click Import
4. Review the **import report dialog** showing:
   - Statistics (roads, junctions, signals imported)
   - Warnings and geometry conversion notes

See the [OSM Import Guide](OSM_IMPORT.md) for details.

### OpenDRIVE Import

Import existing .xodr files for round-trip editing:

1. File → Import → Import from OpenDrive (Ctrl+Shift+O)
2. Select .xodr file
3. Review the **import dialog** with options and preview
4. Check the import report for:
   - Number of roads, junctions, signals, objects imported
   - Geometry type conversions performed
   - Any warnings about unsupported elements

---

## Export to OpenDRIVE

![Export dialog](screenshot_export_dialog.png)

### Export Process

1. Press **Ctrl+E** or File → Export → Export to OpenDrive
2. Review the Export Dialog:
   - Project Summary: counts of elements
   - Georeferencing Status: Active (green) required
   - Transformation Info: control points, RMS error, scale
3. Set export options:
   - **Preserve Geometry**: Keep all polyline points (default). Uncheck to
     enable curve fitting with **Line/Arc Tolerance** (maximum deviation in
     meters)
   - **Projection**: UTM, Transverse Mercator, or Preserved
   - **Origin Point**: Control point or custom latitude/longitude for the
     coordinate origin
   - **Signal Codes**: Optionally use German (DE) equivalent codes for signals
   - **Compatibility**: CARLA compatibility mode (OpenDRIVE 1.4)
   - **Feature Categories**: Select which object types to include (shown when
     the project contains objects)
4. Click "Browse" to select output location
5. Click "Export"

> **Note**: XSD schema validation runs automatically when ORBIT was launched
> with the `--xodr_schema` flag — there is no toggle in the dialog.

### Export Georeferencing

Export georeferencing parameters separately:

1. File → Export → Export Georeferencing
2. Select output location for the JSON file
3. The export includes:
   - Control points (pixel and geographic coordinates)
   - Transformation matrices (forward and inverse)
   - Scale factors (meters per pixel)
   - Reprojection error statistics

### Schema Validation

Enable XSD validation against ASAM schema:

```bash
orbit --xodr_schema /path/to/OpenDRIVE_Core.xsd
```

Download schema from [ASAM OpenDRIVE Specification](https://publications.pages.asam.net/standards/ASAM_OpenDRIVE/ASAM_OpenDRIVE_Specification/latest/specification/).

### Export Contents

The generated .xodr file includes:
- Road geometry (lines, arcs, clothoids)
- Lane sections with proper s-coordinates
- Lane widths and road marks
- Junction connections
- Signals and objects
- Parking spaces
- Geographic reference (PROJ4)

---

## Export Layout Mask

Export a semantic segmentation mask where each pixel value identifies a lane region. The mask is accompanied by a JSON metadata file describing region properties, adjacency, and connectivity.

### Access

File → Export → Export Layout Mask...

### Export Methods

| Method | Description | Requirements |
|--------|-------------|--------------|
| **Pixel-space** | Polygons from rendered lane visualization | None |
| **OpenDRIVE-accurate** | Polygons from the export pipeline (curve-fitted reference lines + lane widths in meters) | Georeferencing (3+ control points) |

The pixel-space method is fast and uses the same lane polygons shown in the GUI. The OpenDRIVE-accurate method runs the full curve fitting pipeline to produce geometrically precise lane polygons in metric space, then projects them back to pixel coordinates.

### Output Files

For an output path `image_layout_mask.png`:

| File | Contents |
|------|----------|
| `image_layout_mask.png` | Raw mask (uint8/uint16), pixel value = region ID |
| `image_layout_mask_vis.png` | Colorized visualization for inspection |
| `image_layout_mask.json` | Region metadata (lane IDs, adjacency, connectivity) |
| `image_layout_mask.pgw` | World file for GIS (optional, requires georeferencing) |

### Options

- **GeoTIFF**: Write a world file (.pgw) alongside the mask for GIS compatibility. Requires georeferencing.
- **Curve Fitting Settings** (OpenDRIVE method only):
  - **Line tolerance**: Maximum deviation for line segments (meters)
  - **Arc tolerance**: Maximum deviation for arc segments (meters)
  - **Preserve geometry**: Keep all original polyline vertices

---

## View Controls

### Navigation

| Action | Method |
|--------|--------|
| Zoom in/out | Mouse wheel |
| Pan view | Click and drag (when not drawing) |
| Pan while drawing | **Shift** + drag (works in all polygon drawing modes) |
| Zoom in | Ctrl + + |
| Zoom out | Ctrl + - |
| Fit to window | Ctrl + 0 |
| Reset view | Ctrl + R |

### Overlays

| Overlay | Menu | Description |
|---------|------|-------------|
| Show Lanes | View → Show Lanes (Ctrl+L) | Display lane polygons for all roads |
| Show S-Offsets | View → Show S-Offsets | Display s-coordinate markers along roads |
| Show Road Marks | View → Show Road Marks | Draw each lane's road mark as exported (type, colour, width, dashes) |
| Show Junction Debug | View → Show Junction Debug | Show junction geometry debug information |
| Show Uncertainty Overlay | View → Show Uncertainty Overlay | Visualize georeferencing uncertainty across the image |

---

## Preferences

Access via **Edit → Preferences**.

### General

- **Map Name**: Name used in the OpenDRIVE header
- **Transformation Method**: Affine or Homography
- **Traffic Side**: Right-hand or left-hand traffic
- **Country Code**: ISO country code for sign library and export

### Junction Offsets

- **Junction Offset Distance**: Distance to trim roads at junctions
- **Roundabout Ring Offset**: Offset for roundabout ring road generation
- **Roundabout Approach Offset**: Offset for roundabout approach roads

### Sign Library

- **Active Library**: Select the sign library to use (based on country)

---

## Keyboard Shortcuts

### File Operations

| Shortcut | Action |
|----------|--------|
| Ctrl+N | New Project |
| Ctrl+O | Open Project |
| Ctrl+S | Save Project |
| Ctrl+Shift+S | Save As |
| Ctrl+I | Load Image |
| Ctrl+E | Export to OpenDrive |
| Ctrl+Shift+I | Import OSM Data |
| Ctrl+Shift+O | Import from OpenDRIVE |
| Ctrl+Q | Quit |

### Editing

| Shortcut | Action |
|----------|--------|
| Ctrl+Z | Undo |
| Ctrl+Y | Redo |
| Delete | Delete selected item |
| Esc | Cancel current operation |

### Drawing & Tools

| Shortcut | Action |
|----------|--------|
| Ctrl+P | Start new polyline |
| Enter | Finish polyline |
| Esc | Cancel polyline |
| Ctrl+G | Group to road |
| Ctrl+J | Add junction |
| Ctrl+Shift+R | Create roundabout |
| Ctrl+T | Add signal |
| Ctrl+Alt+O | Add object |
| Ctrl+Shift+L | Add land use area |
| Ctrl+Shift+P | Add parking |

### Georeferencing

| Shortcut | Action |
|----------|--------|
| Ctrl+Shift+G | Control points (Georeferencing) |
| Ctrl+Shift+A | Adjust alignment |
| Ctrl+M | Measure distance |
| Ctrl+K | Show scale factor |

### View

| Shortcut | Action |
|----------|--------|
| Ctrl + + | Zoom in |
| Ctrl + - | Zoom out |
| Ctrl+0 | Fit to window |
| Ctrl+R | Reset view |
| Ctrl+L | Show lanes |

---

## Troubleshooting

### Common Issues

**Image won't load**
- Check file path is correct
- Verify format is supported (JPG, PNG, BMP, TIF)
- Try absolute path

**Can't draw polylines**
- Ensure "New Polyline" mode is active (toolbar button toggled)
- Check that image is loaded

**Can't export**
- Verify at least one road exists
- Check georeferencing (minimum 3 control points)
- Ensure each road has exactly one centerline

**High RMS error**
- Add more control points
- Check coordinate accuracy
- Ensure points are well-distributed

**Roads don't align with OSM import**
- Review control point coordinates
- Add more control points for better accuracy
- Check lat/lon not swapped

---

## Best Practices

### Polyline Drawing

1. Follow road centerlines precisely
2. Use enough points to capture curves
3. Draw consistently in traffic flow direction
4. Create separate polylines for different road segments

### Road Organization

1. Use descriptive, unique names
2. Apply consistent road type classification
3. Set realistic speed limits
4. Verify exactly one centerline per road

### Georeferencing

1. Place 4 corner control points first
2. Add 2-4 edge/interior points
3. Target RMSE < 3 pixels
4. Run uncertainty analysis for quality assessment

### Project Management

1. Save frequently (Ctrl+S)
2. Use descriptive filenames with location/date
3. Keep images and projects together
4. Make backup copies of important work

---

## Related Documentation

- [Georeferencing Guide](GEOREFERENCING.md) - Detailed control point guide
- [OSM Import Guide](OSM_IMPORT.md) - OpenStreetMap import
- [Validation Guide](VALIDATION.md) - Uncertainty analysis
- [Developer Guide](DEV_GUIDE.md) - Architecture and contribution

---

**Last Updated**: 2026-07
