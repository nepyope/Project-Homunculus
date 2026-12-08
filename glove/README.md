[![YouTube](https://img.shields.io/badge/YouTube-Video-red?logo=youtube)](https://www.youtube.com/watch?v=iPtgvh6fNdQ)  
[![Discord](https://img.shields.io/badge/Discord-Join-blue?logo=discord)](https://discord.gg/bDfjAjGj2C)

# Project Homunculus: Hall Effect VR Glove

A hand exoskeleton that reads every finger joint with Hall effect sensors. Each
joint carries a magnet and an SS49E sensor; a custom ESP32-C3 board scans all 16
sensors through a multiplexer and streams the readings over USB serial.

<p align="center">
  <img src="glove_photo.jpg" width="25.5%" alt="The assembled glove worn on a hand">
  <img src="demo.gif" width="53.5%" alt="Glove model articulating in the viewer">
  <img src="teleop.gif" width="19%" alt="Glove teleoperating a robot hand">
</p>

## Layout

| Path | What |
| --- | --- |
| [`firmware.ino`](firmware.ino) | ESP32-C3 firmware: steps the mux through all 16 channels, reads each sensor on the ADC and prints the values over serial at 115200 baud |
| [`homunculus_pcb/`](homunculus_pcb/) | The sensor board: KiCad project, fab-ready gerbers, BOM and pick-and-place file (see [below](#homunculus_pcb)) |
| [`print/`](print/) | Print plates `left_hand.stl` / `right_hand.stl`: all 47 printed parts per hand, laid flat, about 200 × 204 mm. Also includes each hand's lower tray as a separate printable STL (mm). |
| [`model/`](model/) | URDF of the glove (`glove_non_diametric.urdf`, 23 revolute DOF) plus the STL meshes it references, in `meshes/printed/` (per joint: MCP, PIP, DIP, palm), `meshes/hardware/` and `meshes/electronics/` |
| [`visualizer/`](visualizer/) | Interactive viewer for `model/` (meshcat 3D view + one slider per joint) and a URDF validator for Onshape re-exports |
| [`BOM.md`](BOM.md) | Bill of materials: boards, power, screws, bearings |
| [`assembly.html`](#assembly) | Interactive 3D assembly guide (see [below](#assembly)) |

## Assembly

- Left glove: [3D assembly guide](https://raw.githack.com/nepyope/Project-Homunculus/main/glove/assembly.html?hand=left) · [print plate](print/left_hand.stl) · [lower tray only](print/left_lower_tray.stl)
- Right glove: [3D assembly guide](https://raw.githack.com/nepyope/Project-Homunculus/main/glove/assembly.html?hand=right) · [print plate](print/right_hand.stl) · [lower tray only](print/right_lower_tray.stl)

<a href="https://raw.githack.com/nepyope/Project-Homunculus/main/glove/assembly.html"><img src="assembly_preview.gif" width="100%" alt="Preview of the 3D assembly guide"></a>

Both gloves use the same PCB, wiring and assembly sequence. For the right glove,
[turn the populated PCB over](https://raw.githack.com/nepyope/Project-Homunculus/main/glove/assembly.html?hand=right&step=3)
so the components face the lower tray and the bare side faces up.

On either hand, **connect the twelve finger leads (P01–P12) before installing
the upper frame or finger hinges**. With the tray open, lower each plug beside
its socket, then slide it straight in. Label the free ends for their fingers.
The four thumb plugs (P13–P16) remain accessible from the side later.

Both print plates include the recessed lower tray with intact finger pivots.
If you printed the older right tray with no PCB recesses, or an interim tray
with long plug slots cut into the hinge mounts, replace only the lower tray
for that hand. The PCB mounting position and other printed parts are unchanged.

Both guides are in one self-contained file. To use it offline, download
[`assembly.html`](assembly.html), open it in your browser and choose the hand you're building.

After editing printable meshes under `glove/model/`, run
`python glove/print/sync_print_assets.py` from the repository root (requires
NumPy and SciPy). This rebuilds both plates and individual trays and embeds the
same printed parts in the offline guide. Use `--check` to verify without writing.
For changes to the controller bay, [`check_tray_fit.py`](print/check_tray_fit.py)
checks the populated PCB against the tray, each plug path against the hardware
installed at that step, and the seated plugs against the completed assembly.

### Using the glove with LeRobot

Once assembled and flashed, the glove is supported in LeRobot as the
[`HomunculusGlove`](https://github.com/huggingface/lerobot/blob/main/src/lerobot/teleoperators/homunculus/homunculus_glove.py)
teleoperator. It reads the 16 joint values the firmware streams over serial,
walks you through a per-finger range-of-motion calibration on first connect, and
maps the glove's joints to the HOPE-Jr robot hand.

## homunculus_pcb

<img src="homunculus_pcb/images/pcb_top.png" width="100%" alt="PCB top layers">

<img src="homunculus_pcb/images/pcb_photo.png" width="100%" alt="Assembled PCB">

An 80 × 36 mm two-layer board (glove-v4.2). Each of the 16 JST SH 3-pin
connectors (`H0`–`H15`) takes one Hall sensor. They feed a CD74HC4067 16-channel
analog mux (`U3`) that the ESP32-C3-WROOM-02 (`U1`) switches and samples. It's
powered from USB-C (`J1`) through a fuse and an AMS1117-3.3 regulator (`U2`), and
three OPA340 op-amps (`U4`–`U6`) sit in the analog path to the ADC.

| Path | What |
| --- | --- |
| [`homunculus_pcb/gerber.zip`](homunculus_pcb/gerber.zip) | Gerbers + drill files, ready to upload to a fab (e.g. JLCPCB) |
| [`homunculus_pcb/BOM.csv`](homunculus_pcb/BOM.csv) | Component list with LCSC part numbers, for PCB assembly |
| [`homunculus_pcb/POS.csv`](homunculus_pcb/POS.csv) | Pick-and-place positions, for PCB assembly |
| [`homunculus_pcb/kicad/pcb/`](homunculus_pcb/kicad/pcb/) | KiCad project: open `desk_display.kicad_pro` (schematic + layout, custom footprints in `lib/`) |
| [`homunculus_pcb/images/`](homunculus_pcb/images/) | The top layer plot from `kicad-cli pcb export svg`, and a photo of the assembled board |

## Acknowledgements

Thank you to everyone who made this glove happen:

- **[Max Titov](https://x.com/maxtitovvv)**, who co-designed the PCB and saw early potential in the glove
- **[Remi Cadene](https://remicadene.com/)**, for bringing the glove to the attention of Hugging Face
- **Hugging Face**, for sponsoring development of the glove for the past year
- **[HOMIE](https://homietele.github.io/)**
- **[Eidon](https://github.com/Eidon-AI/eidon-glove)**
- **The Homunculus community**, on [Discord](https://discord.gg/bDfjAjGj2C)

And thanks to everyone else who collaborated on this project: testing, feedback,
ideas and builds all shaped it. 
