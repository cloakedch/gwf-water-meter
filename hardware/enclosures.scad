// Revision 3: removable snap lids on both enclosures.
// GWF MTK3coder MP: two removable external mounts.
// Units: mm. Individual parts sit at Z=0 in print orientation.
part = "assembly"; // [assembly,sensor_base,sensor_base_2mm,sensor_lid,feather_base,feather_lid,feather_tray]
strap_width = 12.7;  // Sensor bases and assembly: 8–12.8 mm; Feather base: 8–25 mm at the default axis
strap_thickness = 2.0;  // One strap layer; keep the buckle outside the guides
feather_strap_axis = 22; // Distance from cable end; 68 mm protrude on the other side
lid_clearance = 0.25; // Clearance per side
$fn = 48;

wall = 1.8;
lid_thickness = 2.2;
epsilon = 0.02;
sensor_length = 39;
sensor_width = 23.6;
sensor_height = 8.4;
feather_length = 90;
feather_width = 40;
feather_height = 25.6;
tray_height = 13.8;
tray_thickness = 2;
strap_slot_width = strap_thickness + 0.9;
guide_depth = 1.4 + strap_slot_width + 2.6;
assert(strap_width >= 8 && strap_width <= 25, "Strap width must be 8 to 25 mm");
assert(strap_thickness >= 0.7 && strap_thickness <= 3, "Strap thickness must be 0.7 to 3 mm");

module rounded_profile(length_mm,width_mm,r) {
    translate([r,r]) offset(r=r) square([length_mm-2*r,width_mm-2*r]);
}
module rounded_plate(length_mm,width_mm,h,r) {
    linear_extrude(height=h) rounded_profile(length_mm,width_mm,r);
}
module block(x,y,z,length_mm,width_mm,h) {
    translate([x,y,z]) cube([length_mm,width_mm,h]);
}
// Strap guides in the base leave the enclosure interior closed.
// Thread from the meter across the lid and back to the meter.
module strap_guides(length_mm,width_mm,axis) {
    slot_length = strap_width + 1.4;
    guide_length = slot_length + 3.0;
    assert(axis + 0.000001 >= guide_length/2 && axis <= length_mm-guide_length/2 + 0.000001, "Strap guides too close to the end");
    for (upper=[false,true]) {
        a = upper ? width_mm : 0;
        sy = upper ? width_mm+1.4 : -1.4-strap_slot_width;
        difference() {
            translate([axis-guide_length/2,upper ? a-2 : a-guide_depth,0])
                rounded_plate(guide_length,guide_depth+2,3.2,2.3);
            translate([axis-slot_length/2,sy,-epsilon])
                rounded_plate(slot_length,strap_slot_width,3.2+2*epsilon,0.6);
        }
    }
}
// Radial stand-off from the ring to the flat Feather base.
feather_standoff = 8.5; // 7 mm brass shoulder plus 1.5 mm clearance
radius = 36.2; // Nominal radius plus 0.2 mm fit clearance
contact_height = 12; // Usable height on the 15 mm ring
function arc_depth(width_mm) = radius-sqrt(radius*radius-width_mm*width_mm/4);
module saddle(width_mm,axis) {
    d = arc_depth(width_mm)+feather_standoff;
    difference() {
        translate([axis-contact_height/2,0,-d]) cube([contact_height,width_mm,d+0.15]);
        translate([axis-contact_height/2-1,width_mm/2,-radius-feather_standoff])
            rotate([0,90,0]) cylinder(r=radius,h=contact_height+2,$fn=360);
    }
}
module shell(length_mm,width_mm,h,floor_z,r,axis,with_saddle=true,outside_z=0) {
    union() {
        difference() {
            translate([0,0,outside_z]) rounded_plate(length_mm,width_mm,h-outside_z,r);
            translate([wall,wall,floor_z])
                rounded_plate(length_mm-2*wall,width_mm-2*wall,h-floor_z+epsilon,r-wall);
        }
        strap_guides(length_mm,width_mm,axis);
        if(with_saddle) saddle(width_mm,axis);
    }
}
// Lid coordinates: Z=0 at the seam.
module lid_blank(length_mm,width_mm,r,right,center,width) {
    lip = 1.8;
    rim = wall + lid_clearance;
    union() {
        rounded_plate(length_mm,width_mm,lid_thickness,r);
        difference() {
            translate([rim,rim,-lip])
                rounded_plate(length_mm-2*rim,width_mm-2*rim,lip+epsilon,max(0.55,r-rim));
            translate([rim+1.2,rim+1.2,-lip-epsilon])
                rounded_plate(length_mm-2*(rim+1.2),width_mm-2*(rim+1.2),lip+epsilon,max(0.45,r-rim-1.2));
            block(right ? length_mm-5 : -1,center-width/2-0.45,-lip-epsilon,
                  6,width+0.9,lip+2*epsilon);
        }
    }
}
// Sensor PCB: 25.40 x 17.78; hole centres 2.54 from edges.
sx = 3.2;
sy = (sensor_width-17.78)/2;
// The lid sets internal clearance and board location.
sensor_f = 0.8;         // Interior floor level
sensor_wall = 1.6;      // Free-standing floor thickness
sensor_outside_z = sensor_f - sensor_wall;
sensor_pedestal = 0.8;
pcb_d = 1.6;
sensor_hole_centers = [for(x=[2.54,22.86], y=[2.54,15.24]) [sx+x,sy+y]];
// Wires exit toward the long side after the plug.
sensor_exit_x = 34;
module sensor_cable_exit(z,h) {
    block(sensor_exit_x-3.3,sensor_width-5,z,6.6,6,h);
}
// Y=0 rests on brass; +Y points toward the register lid.
ring_height = 15;
lid_allowance = 2.0; // Alternative when the register lid overhangs
module sensor_ring_contact(reserve) {
    // The arc touches the flat rear plane at its centre.
    contact_h = ring_height-1;
    width = sensor_length-0.4; // Allowance for the rounded outside edge
    d = arc_depth(width)+reserve;
    difference() {
        translate([(sensor_length-width)/2,0,sensor_outside_z-d]) cube([width,contact_h,d+epsilon]);
        translate([sensor_length/2,-1,sensor_outside_z-radius-reserve])
            rotate([-90,0,0]) cylinder(r=radius,h=contact_h+2,$fn=360);
    }
}
module sensor_shell_blank(reserve=0) {
    assert(strap_width <= 12.8, "Sensor bases support straps from 8 to 12.8 mm");
    // Continuous rear wall under the board supports.
    // Extra material follows the ring and keeps the PCB cavity clear.

    // Chamfer leaves clearance for the rounded brass transition.
    difference() {
        sensor_ring_contact(reserve);
        translate([sensor_length/2,-epsilon,sensor_outside_z-radius-reserve]) rotate([-90,0,0])
            cylinder(h=0.8+epsilon,r1=radius+0.8,r2=radius,$fn=360);
    }
    difference() {
        translate([sensor_length,0,0]) rotate([0,0,90])
            shell(sensor_width,sensor_length,sensor_height,sensor_f,3.3,8.6,false,sensor_outside_z);
        sensor_cable_exit(3.4,sensor_height);
    }
    for(i=[0:3]) {
        p=sensor_hole_centers[i];
        translate([p[0],p[1],sensor_f-epsilon])
            cylinder(h=sensor_pedestal+epsilon,d=4.2);
        if(i==0 || i==3)
            translate([p[0],p[1],sensor_f+sensor_pedestal-epsilon])
                cylinder(h=1.3+epsilon,d1=2.0,d2=1.7);
    }
}
module sensor_lid_blank() {
    translate([sensor_length,0,0]) rotate([0,0,90])
        lid_blank(sensor_width,sensor_length,3.3,true,sensor_length-sensor_exit_x,6.6);
    // Stops are 0.45 mm above the PCB over its screw holes.
    length=sensor_height-(sensor_f+sensor_pedestal+pcb_d+0.45);
    for(p=sensor_hole_centers)
        translate([p[0],p[1],-length]) cylinder(h=length+epsilon,d=3.8);
}
// Removable tray; the shell faces the meter.
tray_x=23;
tray_r=87.2;
tray_y=2.35;
tray_width=feather_width-2*tray_y;
// Four supports leave the battery pocket free.
supports=[for(x=[tray_x+2.7,tray_r-2.7],y=[4.9,feather_width-4.9]) [x,y]];
cable_y=18.4;
pocket_x=31.5;
pocket_y=9.4;
pocket_length=33;  // Clearance for a 902030 cell
pocket_width=23;
module feather_shell_blank() {
    difference() {
        shell(feather_length,feather_width,feather_height,1.8,3.8,feather_strap_axis);
        block(-1,cable_y-6.3,17.9,wall+2,12.6,feather_height);
    }
    for(p=supports)
        translate([p[0],p[1],1.8-epsilon])
            cylinder(h=tray_height-1.8+epsilon,d=5.2);
    // Diagonal locating pins
    for(i=[0,3]) translate([supports[i][0],supports[i][1],tray_height-epsilon])
        cylinder(h=1.65+epsilon,d1=2.5,d2=2.1);
    // Low retaining rim with a lead exit
    difference() {
        translate([pocket_x-1.2,pocket_y-1.2,1.8-epsilon])
            rounded_plate(pocket_length+2.4,pocket_width+2.4,4.3,2.0);
        block(pocket_x,pocket_y,1.75,pocket_length,pocket_width,5);
        block(pocket_x-2,pocket_y+10,1.75,4,11,5);
    }
}
pcb_x=34;
pcb_y=7.1;
pcb_l=50.8;
pcb_width=22.86;
module feather_tray() {
    difference() {
        translate([tray_x,tray_y,0]) rounded_plate(tray_r-tray_x,tray_width,tray_thickness,2.2);
        for(i=[0,3]) translate([supports[i][0],supports[i][1],-epsilon])
            cylinder(h=tray_thickness+2*epsilon,d=3.05);
        // Two alternative pairs of slots for a 2.5 mm nylon tie
        for(x=[46,67], y=[pcb_y-2.0,pcb_y+pcb_width+0.6])
            block(x,y,-epsilon,3.3,1.4,tray_thickness+2*epsilon);
        // Open channel for the JST lead
        block(30.0,31.5,-epsilon,13.5,7.0,tray_thickness+2*epsilon);
    }
    // Four edge supports with clearance for the USB plug
    for(x=[pcb_x+1,pcb_x+pcb_l-6], y=[pcb_y,pcb_y+pcb_width-2])
        block(x,y,tray_thickness-epsilon,5,2,1.1+epsilon);
    for(x=[pcb_x+5,pcb_x+pcb_l-8]) {
        for(y=[pcb_y-1.45,pcb_y+pcb_width+0.4])
            block(x,y,tray_thickness-epsilon,6,1.05,3.9+epsilon);
    }
    for(y=[pcb_y+3,pcb_y+pcb_width-6]) {
        block(pcb_x-1.45,y,tray_thickness-epsilon,1.05,3,3.6+epsilon);
        block(pcb_x+pcb_l+0.4,y,tray_thickness-epsilon,1.05,3,3.6+epsilon);
    }
}
module feather_lid_blank() {
    lid_blank(feather_length,feather_width,3.8,false,cable_y,12.6);
    // Spacers touch the tray, clear of electronic components.
    standoff=feather_height-tray_height-tray_thickness-0.3;
    for(p=supports) translate([p[0],p[1],-standoff])
        cylinder(h=standoff+epsilon,d=3.4);
}
// Local axes: X across the latch, +Y inward, Z=0 at the seam.
// External latch; the lid lip resists lateral movement.
latch_engagement = 0.52;
latch_side_clearance = 0.40;
sensor_tab_width = 4.5;
feather_tab_width = 7;
module latch_positions(sensor, z=0) {
    if (sensor) {
        translate([0,19.65,z]) rotate([0,0,-90]) children();
        translate([sensor_length,19.65,z]) rotate([0,0,90]) children();
    } else {
        for(x=[9,73]) {
            translate([x,0,z]) children();
            translate([x,feather_width,z]) mirror([0,1,0]) children();
        }
    }
}
module latch_tab(width_mm) {
    // Straight spring arm 0.98 mm thick with an entry ramp.
    multmatrix([[0,0,1,-width_mm/2],[1,0,0,0],[0,1,0,0],[0,0,0,1]])
        linear_extrude(height=width_mm,convexity=4)
            polygon([[1.35,lid_thickness-0.12],[-1.32,lid_thickness-0.12],[-1.32,1.40],[-1.22,0.70],
                     [-1.22,-5.45],[-1.74,-5.95],[-1.74,-6.25],[-1.05,-6.65],
                     [-0.32,-6.65],[latch_engagement,-5.70],[latch_engagement,-5.28],
                     [-0.24,-5.15],[-0.24,0.70],[0.32,1.28],[1.35,1.28]]);
}
module latch_pocket(width_mm) {
    // Blind pocket leaves at least 0.90 mm of wall.
    block(-width_mm/2-latch_side_clearance,-2,-6.95,width_mm+2*latch_side_clearance,2.90,1.93);
}
module sensor_base(reserve=0) {
    difference() {
        sensor_shell_blank(reserve);
        latch_positions(true,sensor_height) latch_pocket(sensor_tab_width);
    }
}
module feather_base() {
    difference() {
        feather_shell_blank();
        latch_positions(false,feather_height) latch_pocket(feather_tab_width);
    }
}
module sensor_lid() {
    union() {
        sensor_lid_blank();
        latch_positions(true) latch_tab(sensor_tab_width);
    }
}
module feather_lid() {
    union() {
        feather_lid_blank();
        latch_positions(false) latch_tab(feather_tab_width);
    }
}

module print_lid(width_mm) { translate([0,width_mm,lid_thickness]) rotate([180,0,0]) children(); }
if(part=="sensor_base") rotate([90,0,0]) sensor_base();
if(part=="sensor_base_2mm") rotate([90,0,0]) sensor_base(lid_allowance);
if(part=="sensor_lid") print_lid(sensor_width) sensor_lid();
// Print on the closed antenna end with the cable exit upwards.
if(part=="feather_base") translate([0,0,feather_length]) rotate([0,90,0]) feather_base();
if(part=="feather_tray") translate([-tray_x,-tray_y,0]) feather_tray();
if(part=="feather_lid") print_lid(feather_width) feather_lid();
if(part=="assembly") {
    color("SteelBlue") feather_base();
    color("LightSteelBlue") translate([0,0,tray_height]) feather_tray();
    color("DarkSlateGray",0.55) translate([0,0,feather_height]) feather_lid();
    translate([feather_length+10,0,0]) {
        color("SteelBlue") sensor_base();
        color("DarkSlateGray",0.55) translate([0,0,sensor_height]) sensor_lid();
    }
}
