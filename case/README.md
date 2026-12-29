# Node enclosure

A shelf box for one dual-band node. The Pi sits in the middle with a stick standing on each side, an 80 mm fan in the lid, and both antenna jacks and the power inlet on one end. It prints in PLA without supports and closes with ordinary hex screws and nuts. For indoor or attic use; it is not weatherproof.

> **No unit has been printed or assembled yet.** The model passes its own fit checks, but some bought parts were sized from shop listings. Do [Measure first](#measure-first) before you print the large parts.

![Closed box, antenna end](../docs/images/enclosure.jpg)

| Open | From above |
|---|---|
| ![Open box](../docs/images/inside.jpg) | ![Open box from above](../docs/images/inside-top.jpg) |
| **Ethernet end** | **Exploded** |
| ![Ethernet end](../docs/images/usb-end.jpg) | ![Exploded view](../docs/images/exploded.jpg) |

Orange is the 978 MHz stick with its filter in line. Blue is the 1090 MHz stick, which has its filter built in.

## Bill of materials, per unit

### Electronics

| Qty | Part | Notes |
|---|---|---|
| 1 | Raspberry Pi 3B+ | The Pi 4 has its power and network sockets elsewhere and does not fit this model as it is |
| 1 | microSD card, 32 GB | |
| 1 | 5 V 3 A micro-USB power supply | A real supply, not a computer's USB port |
| 1 | FlightAware Pro Stick Plus (blue) | 1090 MHz |
| 1 | FlightAware Pro Stick (orange) | 978 MHz |
| 1 | FlightAware Dual 978-1090 MHz band-pass filter | In line on the orange stick |
| 2 | Antenna covering 978 and 1090 MHz, SMA male lead | One per stick, no splitter |
| 2 | SMA male to SMA female bulkhead pigtail, M16 thread, RG316, 6 in | The panel jacks |
| 1 + 1 | USB 3 extension, 8 in, one with a left-angle plug and one with a right-angle plug | One per stick. Two the same will not do: the leads must leave the Pi in opposite directions. Sold as a pair |
| 1 | Micro-USB panel-mount extension, screw ears, about 9 in over its plugs | Power inlet. A much longer one will not fit |
| 1 | Ethernet extension, male to female, 1 ft | Stays in the box with its socket end outside. The Pi's own socket is out of reach once the lid is on. Leave it out only for a site that will never need a cable |
| 1 | Noctua NF-A8 5V PWM fan | The 5 V version. It comes with the USB power cable it needs |

### Hardware

| Qty | Part | Where |
|---|---|---|
| 4 | M2.5 x 12 hex screw and nut | Pi to floor |
| 4 | M3 x 12 hex screw and nut | Lid to body |
| 2 | M3 x 12 hex screw and nut | Power plate to body |
| 4 | M4 x 35 hex screw and nut | Fan to lid |
| 2 | Screw and nut to suit the extension's ears | Often supplied with it; M2.5 or 4-40, about 8 mm |
| 4 | Zip tie, up to 4 mm wide | Two per stick |
| 4 | Stick-on rubber foot, 12 mm or smaller, at least 2 mm thick | Needed: the Pi screws may stand 0.4 mm proud of the floor |

### Printed

| Qty | File | Size on the bed | PLA |
|---|---|---|---|
| 1 | [stl/body.stl](stl/body.stl) | 251.2 x 131.2 x 62 mm | up to 330 g |
| 1 | [stl/lid.stl](stl/lid.stl) | 251.2 x 131.2 x 6 mm | up to 116 g |
| 1 | [stl/power_plate.stl](stl/power_plate.stl) | 54 x 20 x 2 mm | 2 g |

Weights are for solid parts, so expect less. [3mf/node-case.3mf](3mf/node-case.3mf) holds all three parts; move them to separate plates in the slicer.

## Measure first

These sizes are not confirmed. Compare your parts with the model and change the number in [node_case.scad](node_case.scad) if they differ, then run `build.sh`.

| Part | The model assumes | Setting |
|---|---|---|
| Filter | 79 mm long over its connectors, 20 mm across | `filter_l`, `filter_d` |
| Sticks | 95 x 32 x 13 mm, SMA in the middle of the end | `stick` |
| Pigtail bulkhead | M16 thread | `jack_d` |
| Micro-USB extension ears | Screws 16 to 29 mm apart | slots in `power_plate` |
| Micro-USB extension wire | 190 mm between its moulded ends | `power` in `tools/gen_cables.py` |
| Micro-USB extension body | Passes a 12 x 8.5 mm window | `power_plate` |
| USB plug mouldings | Female end 36 mm long | `c_usb978`, `c_usb1090` |

Confirmed: the Raspberry Pi 3B+ against its official drawing, and the fan's 80 x 80 x 25 mm body with holes 71.5 mm apart.

If only the power inlet is wrong, reprint the power plate. It takes a few minutes.

## Print settings

- PLA, 0.4 mm nozzle, 0.2 mm layers.
- 4 walls, 20% infill, no supports.
- Files are already turned the right way up: body floor down, lid top down.
- The bed must be at least 256 x 256 mm. The body leaves about 2 mm at each end, so turn off any skirt, and use a brim only if your slicer still fits it.

The nut pockets under the Pi are closed by a single 0.2 mm layer. Push the screw through it.

PLA softens at about 55 C. Keep the box out of direct sun and out of an attic that gets that hot in summer; print it in PETG for one that does.

## Assembly

You need a small screwdriver or nut driver for the screw heads, pliers and side cutters. Give the sticks their serial numbers first ([step 3 of the runbook](../node/README.md#3-give-each-stick-a-serial)), because it needs one stick plugged in at a time.

1. **Feet.** Stick the four feet into the round recesses under the body.
2. **Jacks.** Push each pigtail's bulkhead through its hole from inside, with the washer, and tighten the nut outside. Hold the inner part so the cable does not twist.
3. **Power inlet.** Screw the micro-USB extension's ears to the back of the power plate. Feed the cable through the wall and fix the plate outside with two M3 screws, nuts inside.
4. **Pi.** Insert the microSD card first; it cannot be reached later. Set the Pi on its four posts with the USB sockets toward the end with the square opening. Screw down with the M2.5 screws, nuts in the pockets underneath.
5. **978 side.** Screw the filter onto the orange stick. Stand the stick on edge in the supports on the side marked 978, SMA end toward the jacks. Fix it with two zip ties through the slots in the supports. Put the tie heads on top of the stick: on the inner side they would hit the fan.
6. **1090 side.** The same with the blue stick on the side marked 1090. It has no filter.
7. **Antenna leads.** Connect the 978 pigtail to the filter and the 1090 pigtail to the blue stick. Finger tight plus a slight nip. Keep bends wider than a pencil.
8. **USB leads.** Plug one extension into each stick and into the Pi. Let the cables make the wide loops shown in the picture.
9. **Power and Ethernet.** Plug the micro-USB extension into the Pi. Plug the Ethernet extension into the Pi and pass its other end out through the square opening, from inside. If the socket end is too big for the 17 x 17 mm hole, feed the plug in from outside instead.
10. **Fan.** Bolt the fan under the lid with the M4 screws, nuts on the inside. Air leaves a Noctua fan on the side with the struts and the sticker: that side faces the lid, so warm air is pushed out of the box. Connect its USB power cable to a free USB socket on the Pi.
11. **Lid.** Slide an M3 nut into the slot in each corner post. Close the lid, check no cable is pinched or touching the fan, and fit four M3 screws.
12. **Antennas.** Connect each antenna to its marked jack **before** you power up.

Then run the [bench checks](../docs/shipping-checklist.md) in the closed box.

## Change and rebuild

```sh
pip install -r case/requirements.txt
case/build.sh             # cables, fit check, STL and 3MF
case/build.sh --render    # also the pictures; needs Blender 4.x
```

It needs Docker for OpenSCAD. The build stops if a cable has to bend too tightly or if any two parts overlap:

- `tools/gen_cables.py` lays each cable at its real length and lets it relax, then checks the tightest bend.
- `tools/check_fit.py` intersects every pair of parts and cables.
- `tests/` checks the committed STLs: closed, flat on the bed, and within it. CI runs these.
