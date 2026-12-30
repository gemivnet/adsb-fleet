// ADS-B node enclosure: Raspberry Pi 3B+/4-size board, two USB receiver
// sticks (1090 and 978) and an 80 mm fan. Indoor use, PLA, no supports.
//
//   openscad -D 'part="body"' -o body.stl node_case.scad
//
// Coordinates: z = 0 is the INSIDE floor. x runs from the antenna wall (0) to
// the USB end (L). y = 0 is the centre line. The 1090 stick is at -y, 978 at +y.
include <cables.scad>

only = "";   // draw one colour only: tools/render.py gives each colour its own material
module paint(c) if (only == "" || only == c) color(c) children();

part = "assembly";  // body | lid | power_plate | assembly | exploded | open | c_<component>

/* [Box] */
L = 245.5;  W = 117.4;  H = 40.5;   // inside
wall = 2;  floor_t = 4;  lid_t = 2.6;
fit = 0.3;                          // gap between printed parts

/* [Raspberry Pi 3B+, official mechanical drawing] */
pi_x = 87;                          // board edge nearest the antenna wall
pi_y = 4;                           // off centre: the power plug needs room on the 1090 side
pi_l = 85;  pi_w = 56;  pi_t = 1.6;
standoff = 4;
pi_z = standoff + pi_t;             // top of the board
pi_holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 52.5], [61.5, 52.5]];

/* [Receiver sticks: 95 x 32 x 13 overall, standing on edge. Measure yours] */
stick = [95, 13, 32];
x978 = 100;  x1090 = 94.5;           // antenna end of each stick
y978 = 48.4;  y1090 = -50.4;
sma_z = stick[2] / 2;               // the sticks stand on the floor
saddles = [[119, y978], [165, y978], [115, y1090], [161, y1090]];
saddle_l = 16;  saddle_h = 13;  tie_gap = 5;
tie_in = 6.4;  tie_out = 8.3;       // slots through the floor, from the stick's centre line
tie_deep = 1.6;                     // recess under the floor, so the tie does not touch the shelf
slot_w = stick[1] + 1;

sma_overlap = 7;                    // a male nut covers this much of the female thread

/* [Fan: Noctua NF-A8, 80 x 80 x 25, holes 71.5] */
fan = 80;  fan_t = 25;  fan_pitch = 71.5;  fan_x = 112;  fan_y = -1.9;
                                    // clear of the USB sockets, so it can hang lower than their tops

/* [Hardware] */
m25_d = 2.9;  m25_af = 5.2;  m25_nut = 2.4;
m3_d = 3.4;   m3_af = 5.7;   m3_nut = 2.8;
m4_d = 4.5;
jack_d = 16.3;                      // M16 bulkhead of the SMA pigtails
jack_y = 25;  jack_z = 10.6;

/* [Power inlet plate] */
pp_y = 0;  pp_z = 30.9;  pp_w = 54;  pp_h = 18;  pp_t = 2;  pp_pitch = 46;

/* [Lid blocks: screwed from the side, above the sticks] */
block_x = [52, 195];  block_w = 12;  block_d = 10;  block_h = 7.7;
lid_screw_z = H - 4.2;
$fn = 48;

module hexhole(af, h) cylinder(d = af / cos(30), h = h, $fn = 6);
module rbox(x, y, z, r) {
    linear_extrude(z) offset(r) offset(-r) square([x, y]);
}
module shell_origin() translate([-wall, -W / 2 - wall, -floor_t]) children();
// ---------------------------------------------------------------- printed parts

module saddle(x, y) {   // two pairs of cheeks; the zip tie runs between them
    w = slot_w + 6;
    difference() {
        translate([x - saddle_l / 2, y - w / 2, -0.01]) cube([saddle_l, w, saddle_h]);
        translate([x - saddle_l, y - slot_w / 2, -1]) cube([2 * saddle_l, slot_w, 50]);
        translate([x - tie_gap / 2, y - w, 0]) cube([tie_gap, 2 * w, 50]);
    }
}
module lid_screws() for (x = block_x, s = [-1, 1])   // z points out of the box
    translate([x, s * (W / 2 + wall), lid_screw_z]) rotate([-s * 90, 0, 0]) children();

module body() {
    difference() {
        union() {
            difference() {
                shell_origin() rbox(L + 2 * wall, W + 2 * wall, H + floor_t, 5);
                translate([0, -W / 2, 0]) rbox(L, W, H + 1, 2.5);
            }
            for (h = pi_holes) translate([pi_x + h[0], pi_y + h[1] - pi_w / 2, -0.01])
                cylinder(d1 = 9, d2 = 6, h = standoff);
            intersection() {
                for (p = saddles) saddle(p[0], p[1]);
                translate([-1, -W / 2 - 1, -1]) cube([L + 2, W + 2, H]);
            }
        }
        // Pi: nut pocket under the floor, one 0.2 mm skin over it to bridge
        for (h = pi_holes) translate([pi_x + h[0], pi_y + h[1] - pi_w / 2, 0]) {
            translate([0, 0, -floor_t + m25_nut + 0.2]) cylinder(d = m25_d, h = 20);
            translate([0, 0, -floor_t - 0.01]) hexhole(m25_af, m25_nut);
        }
        lid_screws() translate([0, 0, -wall - 1]) cylinder(d = m3_d, h = wall + 2);
        // each zip tie goes down one slot, under the floor and up the other
        for (p = saddles) translate([p[0] - tie_gap / 2, p[1], -floor_t - 0.01]) {
            translate([0, -tie_out, 0]) cube([tie_gap, 2 * tie_out, tie_deep]);
            for (y = [-tie_out, tie_in]) translate([0, y, 0]) cube([tie_gap, tie_out - tie_in, floor_t + 1]);
        }
        // antenna jacks
        for (s = [-1, 1]) translate([-wall - 1, s * jack_y, jack_z])
            rotate([0, 90, 0]) cylinder(d = jack_d, h = wall + 2);
        // power inlet window and plate screws
        translate([-wall - 1, pp_y - 19, pp_z - 7]) cube([wall + 2, 38, 14]);
        for (s = [-1, 1]) translate([-wall - 1, pp_y + s * pp_pitch / 2, pp_z])
            rotate([0, 90, 0]) cylinder(d = m3_d, h = wall + 2);
        // air in, low on both long walls
        for (x = [18 : 7 : L - 18], s = [-1, 1])
            translate([x - 1.5, s > 0 ? W / 2 - 1 : -W / 2 - wall - 1, 3]) cube([3, wall + 2, 20]);
        // stick-on rubber feet
        for (x = [12, L - 12], s = [-1, 1])
            translate([x, s * (W / 2 - 12), -floor_t - 0.01]) cylinder(d = 13, h = 0.8);
        // labels
        translate([-wall + 1, 0, 0]) rotate([90, 0, -90]) linear_extrude(5) {
            translate([jack_y + 20.5, jack_z - 3]) text("1090", 5.5, halign = "center", font = "Liberation Sans:style=Bold");
            translate([-jack_y - 20.5, jack_z - 3]) text("978", 5.5, halign = "center", font = "Liberation Sans:style=Bold");
        }
    }
}

module lid() {   // z = H is its underside
    difference() {
        union() {
            translate([0, 0, H + floor_t]) shell_origin() rbox(L + 2 * wall, W + 2 * wall, lid_t, 5);
            difference() {   // locating lip
                translate([fit, -W / 2 + fit, H - 3]) rbox(L - 2 * fit, W - 2 * fit, 3.01, 2.5);
                translate([fit + 2, -W / 2 + fit + 2, H - 4]) rbox(L - 2 * fit - 4, W - 2 * fit - 4, 6, 1.5);
            }
            for (x = block_x, s = [-1, 1]) translate([x - block_w / 2, s > 0 ? W / 2 - fit - block_d : -W / 2 + fit, H - block_h])
                cube([block_w, block_d, block_h + 0.01]);
        }
        lid_screws() {   // nuts slide in from below
            translate([0, 0, -20]) cylinder(d = m3_d, h = 20);
            translate([0, 0, -wall - 6.6]) {
                rotate(90) hexhole(m3_af + 0.2, m3_nut);
            }
        }
        for (x = block_x, s = [-1, 1])
            translate([x - (m3_af + 0.2) / 2, s > 0 ? W / 2 - 6.6 : -W / 2 + 6.6 - m3_nut, H - 20]) cube([m3_af + 0.2, m3_nut, lid_screw_z - H + 20]);
        translate([fan_x, fan_y, H - 1]) {
            for (a = [-1, 1], b = [-1, 1])
                translate([a * fan_pitch / 2, b * fan_pitch / 2, 0]) cylinder(d = m4_d, h = 10);
            difference() {
                cylinder(d = fan - 4, h = 10, $fn = 96);
                for (r = [8 : 7.5 : 38]) difference() {
                    cylinder(r = r + 0.9, h = 10, $fn = 96);
                    translate([0, 0, -1]) cylinder(r = r - 0.9, h = 12, $fn = 96);
                }
                for (a = [0, 60, 120]) rotate(a) translate([-fan / 2, -1.2, 0]) cube([fan, 2.4, 10]);
            }
        }
    }
}

// Small and quick to reprint if the USB extension has other ears: the slots
// take screws 16 to 29 mm apart.
module power_plate() {
    translate([-wall - pp_t, 0, 0]) difference() {
        translate([0, pp_y - pp_w / 2, pp_z - pp_h / 2]) cube([pp_t, pp_w, pp_h]);
        translate([-1, pp_y - 6, pp_z - 4.25]) cube([pp_t + 2, 12, 8.5]);
        for (s = [-1, 1]) {
            hull() for (o = [8, 14.5]) translate([-1, pp_y + s * o, pp_z])
                rotate([0, 90, 0]) cylinder(d = 3.2, h = pp_t + 2);
            translate([-1, pp_y + s * pp_pitch / 2, pp_z]) rotate([0, 90, 0]) cylinder(d = m3_d, h = pp_t + 2);
        }
    }
}

// ---------------------------------------------------------------- bought parts

module c_pi() {
    translate([pi_x, pi_y - pi_w / 2, standoff]) {
        paint("#1b7a3d") difference() {
            rbox(pi_l, pi_w, pi_t, 3);
            for (h = pi_holes) translate([h[0], h[1], -1]) cylinder(d = 2.75, h = 5);
        }
        translate([0, 0, pi_t]) {
            paint("#c0c4c8") {
                translate([69.5, 29 - 6.6, 0]) cube([17.5, 13.2, 16]);
                translate([69.5, 47 - 6.6, 0]) cube([17.5, 13.2, 16]);
                translate([65.8, 10.25 - 8, 0]) cube([21.2, 16, 13.5]);
                translate([10.6 - 3.8, -1, 0]) cube([7.6, 5.6, 2.8]);
                translate([32 - 7.3, -1, 0]) cube([14.6, 12, 6.5]);
            }
            paint("#222") { translate([50, -2, 0]) cube([7, 14.5, 6]);
                            translate([7.1, 49.8, 0]) cube([51, 5.1, 8.5]); }
            paint("#9aa0a6") translate([20, 24, 0]) cube([14, 14, 2.2]);
        }
    }
}
module one_stick(x, y, col) translate([x, y, 0]) {
    paint(col) translate([10, -stick[1] / 2, 0]) cube([stick[0] - 28, stick[1], stick[2]]);
    paint("#d4af37") translate([0, 0, stick[2] / 2]) rotate([0, 90, 0]) cylinder(d = 6.4, h = 11);
    paint("#c0c4c8") translate([stick[0] - 18, -2.3, stick[2] / 2 - 6]) cube([18, 4.6, 12]);
}
module c_stick1090() one_stick(x1090, y1090, "#1f6fd1");
module c_stick978() one_stick(x978, y978, "#f07d1a");
module c_fan() translate([fan_x, fan_y, H - fan_t]) {
    paint("#d8c7a3") difference() {
        translate([-fan / 2, -fan / 2, 0]) cube([fan, fan, fan_t]);
        translate([0, 0, -1]) cylinder(d = 76, h = fan_t + 2, $fn = 96);
        for (a = [-1, 1], b = [-1, 1]) translate([a * fan_pitch / 2, b * fan_pitch / 2, -1]) cylinder(d = 4.4, h = 30);
    }
    paint("#7a4a2b") { translate([0, 0, 3]) cylinder(d = 28, h = 19);
        for (i = [0 : 8]) rotate(i * 40) translate([0, -1, 8]) rotate([35, 0, 0]) cube([36, 2, 12]); }
}
// usb_*: moulded ends of the extension leads and of the fan's USB adaptor
module c_usb978() paint("#2b2b2b") {
    translate([pi_x + 87, pi_y + 1 - 8.5, pi_z + 0.5]) cube([20, 17, 7.6]);
    translate([x978 + stick[0] - 1, y978 - 4.5, sma_z - 9]) cube([usb_f_l, 9, 18]);
}
module c_usb1090() paint("#2b2b2b") {
    translate([pi_x + 87, pi_y + 1 - 8.5, pi_z + 8.3]) cube([20, 17, 7.6]);
    translate([x1090 + stick[0] - 1, y1090 - 4.5, sma_z - 9]) cube([usb_f_l, 9, 18]);
}
module c_usbfan() paint("#444") translate([pi_x + 87, pi_y + 19 - 8, pi_z + 8.3]) cube([34, 16, 7.6]);
module pigtail(side, plug_x, y) {   // plug_x: open end of the male nut
    translate([0, side * jack_y, jack_z]) rotate([0, 90, 0]) {
        paint("#d4af37") { translate([0, 0, -wall - 9]) cylinder(d = 6.4, h = 12); cylinder(d = 6, h = 17); }
        paint("#b8bec4") { translate([0, 0, -wall - 3]) cylinder(d = 21, h = 3, $fn = 6);
                           cylinder(d = 15.8, h = 9); translate([0, 0, 0.2]) cylinder(d = 21, h = 3, $fn = 6); }
    }
    paint("#d4af37") translate([plug_x - 18, y, sma_z]) rotate([0, 90, 0]) {
        cylinder(d = 6, h = 7);  translate([0, 0, 6]) cylinder(d = 9.2, h = 12, $fn = 6); }
}
module c_pigtail1090() pigtail(-1, x1090 + sma_overlap, y1090);
module c_pigtail978() pigtail(1, x978 + sma_overlap, y978);
module c_microusb() paint("#333") {
    difference() {
        translate([-wall - 1.7, pp_y - 5.2, pp_z - 3.2]) cube([21.7, 10.4, 6.4]);
        translate([-wall - 3, pp_y - 4, pp_z - 1.6]) cube([8, 8, 3.2]);
    }
    translate([-wall, pp_y - 13, pp_z - 3.2]) cube([2, 26, 6.4]);
    // right-angle plug, lead leaving toward the antenna wall
    translate([pi_x + 10.6 - 14, pi_y - pi_w / 2 - 13, pi_z - 2]) cube([19.5, 12, 7]);
}
module c_inlet() paint("#c0c4c8") difference() {   // the socket's metal shell
    translate([-wall - 1.5, pp_y - 3.9, pp_z - 1.5]) cube([6, 7.8, 3]);
    translate([-wall - 2, pp_y - 3.4, pp_z - 1]) cube([6, 6.8, 2]);
}
module c_ties() paint("#151515") for (p = saddles) translate([p[0] - 2, p[1], 0]) difference() {
    translate([0, -7.8, tie_deep - floor_t - 1.3]) cube([4, 15.6, stick[2] + floor_t - tie_deep + 2.5]);
    translate([-1, -6.6, tie_deep - floor_t - 0.1]) cube([6, 13.2, stick[2] + floor_t - tie_deep + 0.2]);
    }
module c_tieheads() paint("#151515") for (p = saddles) translate([p[0] - 3.5, p[1] - 3, stick[2] + 1.2]) cube([7, 6, 4]);
module screw(d, l, af) { translate([0, 0, 0]) hexhole(af, d * 0.7); translate([0, 0, -l]) cylinder(d = d, h = l); }
module c_hardware() paint("#8d949b") {
    for (h = pi_holes) translate([pi_x + h[0], pi_y + h[1] - pi_w / 2, pi_z]) screw(2.5, 10, 5);
    for (h = pi_holes) translate([pi_x + h[0], pi_y + h[1] - pi_w / 2, -floor_t + 0.2]) hexhole(5, 2);
    lid_screws() { screw(3, 12, 5.5);  translate([0, 0, -wall - 6.4]) rotate(90) hexhole(5.5, 2.4); }
    for (a = [-1, 1], b = [-1, 1]) translate([fan_x + a * fan_pitch / 2, fan_y + b * fan_pitch / 2, H + lid_t]) {
        screw(4, 35, 7);  translate([0, 0, -lid_t - fan_t - 3.2]) hexhole(7, 3.2);
    }
    inlet_screws();
}
module inlet_screws() for (s = [-1, 1]) translate([-wall - pp_t, pp_y, pp_z]) rotate([0, -90, 0]) {
    translate([0, s * pp_pitch / 2, 0]) { screw(3, 12, 5.5);  translate([0, 0, -wall - pp_t - 2.4]) hexhole(5.5, 2.4); }
    translate([0, s * 9, 0]) { screw(2.5, 8, 5);  translate([0, 0, -pp_t - 2 - 2]) hexhole(5, 2); }
}
module tube(p, d) for (i = [0 : len(p) - 2]) hull() {
    translate(p[i]) sphere(d = d, $fn = 10);  translate(p[i + 1]) sphere(d = d, $fn = 10);
}
module c_w978() paint("#1a1a1a") tube(cable_usb978, 5);
module c_w1090() paint("#1a1a1a") tube(cable_usb1090, 5);
module c_wsma978() paint("#c98f7a") tube(cable_sma978, 2.5);
module c_wsma1090() paint("#c98f7a") tube(cable_sma1090, 2.5);
module c_wpower() paint("#555") tube(cable_power, 4);
module c_wfan() paint("#6b4a35") tube(cable_fan, 3);

module guts() { c_pi(); c_stick1090(); c_stick978(); c_usb978(); c_usb1090(); c_usbfan();
                c_pigtail978(); c_pigtail1090(); c_microusb(); c_w978(); c_w1090(); c_wsma978(); c_wsma1090(); c_wpower(); c_wfan(); c_ties(); c_tieheads(); c_inlet();
                paint("#8d949b") inlet_screws(); }
module printed(c = "#e9e6df") paint(c) children();

if (part == "body") translate([0, 0, floor_t]) body();
else if (part == "lid") translate([0, 0, H + lid_t]) rotate([180, 0, 0]) lid();
else if (part == "power_plate") translate([0, 0, wall + pp_t]) rotate([0, -90, 0]) power_plate();
else if (part == "assembly") { printed() body(); printed("#cfd6dc") lid(); printed("#cfd6dc") power_plate(); guts(); c_fan(); c_hardware(); }
else if (part == "open") { printed() body(); printed("#cfd6dc") power_plate(); guts(); }
else if (part == "exploded") {
    printed() body();  translate([-30, 0, 0]) printed("#cfd6dc") power_plate();
    translate([0, 0, 75]) guts();
    translate([0, 0, 125]) c_fan();
    translate([0, 0, 165]) printed("#cfd6dc") lid();
}
else if (part == "guts") guts();
else if (part == "raw_body") body();
else if (part == "raw_lid") lid();
else if (part == "raw_power_plate") power_plate();
else if (part == "c_pi") c_pi();
else if (part == "c_stick1090") c_stick1090();
else if (part == "c_stick978") c_stick978();
else if (part == "c_fan") c_fan();
else if (part == "c_usb978") c_usb978();
else if (part == "c_usb1090") c_usb1090();
else if (part == "c_usbfan") c_usbfan();
else if (part == "c_pigtail978") c_pigtail978();
else if (part == "c_pigtail1090") c_pigtail1090();
else if (part == "c_microusb") c_microusb();
else if (part == "c_hardware") c_hardware();
else if (part == "c_ties") { c_ties(); c_tieheads(); }
