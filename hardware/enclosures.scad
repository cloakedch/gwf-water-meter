// Revision 3: removable snap lids on both enclosures.
// GWF MTK3coder MP: two removable external mounts.
// Units: mm. Individual parts sit at Z=0 in print orientation.
part = "assembly"; // [assembly,sensor_base,sensor_base_2mm,sensor_lid,feather_base,feather_lid,feather_tray]
strap_width = 12.7;  // Nominal strap width
strap_thickness = 2.0;  // One strap layer; keep the buckle outside the guides
feather_strap_axis = 22; // Distance from cable end; 68 mm protrude on the other side
lid_clearance = 0.25; // Clearance per side
$fn = 48;

wand = 1.8;
deckel = 2.2;
epsilon = 0.02;
sensor_l = 39;
sensor_b = 23.6;
sensor_h = 8.4;
feather_l = 90;
feather_b = 40;
feather_h = 25.6;
traeger_z = 13.8;
traeger_d = 2;
band_schlitz = strap_thickness + 0.9;
ohr_tiefe = 1.4 + band_schlitz + 2.6;
assert(strap_width >= 8 && strap_width <= 25, "Strap width must be 8 to 25 mm");
assert(strap_thickness >= 0.7 && strap_thickness <= 3, "Strap thickness must be 0.7 to 3 mm");

module rundprofil(l,b,r) {
    translate([r,r]) offset(r=r) square([l-2*r,b-2*r]);
}
module platte(l,b,h,r) {
    linear_extrude(height=h) rundprofil(l,b,r);
}
module block(x,y,z,l,b,h) {
    translate([x,y,z]) cube([l,b,h]);
}
// Strap guides in the base leave the enclosure interior closed.
// Thread from the meter across the lid and back to the meter.
module ohren(l,b,achse) {
    schlitz_l = strap_width + 1.4;
    ohr_l = schlitz_l + 3.0;
    assert(achse >= ohr_l/2 && achse <= l-ohr_l/2, "Strap guides too close to the end");
    for (oben=[false,true]) {
        a = oben ? b : 0;
        sy = oben ? b+1.4 : -1.4-band_schlitz;
        difference() {
            translate([achse-ohr_l/2,oben ? a-2 : a-ohr_tiefe,0])
                platte(ohr_l,ohr_tiefe+2,3.2,2.3);
            translate([achse-schlitz_l/2,sy,-epsilon])
                platte(schlitz_l,band_schlitz,3.2+2*epsilon,0.6);
        }
    }
}
// Radial stand-off from the ring to the flat Feather base.
feather_abstand = 8.5; // 7 mm brass shoulder plus 1.5 mm clearance
radius = 36.2; // Nominal radius plus 0.2 mm fit clearance
auflage = 12; // Usable height on the 15 mm ring
function tiefe(b) = radius-sqrt(radius*radius-b*b/4);
module sattel(b,achse) {
    d = tiefe(b)+feather_abstand;
    difference() {
        translate([achse-auflage/2,0,-d]) cube([auflage,b,d+0.15]);
        translate([achse-auflage/2-1,b/2,-radius-feather_abstand])
            rotate([0,90,0]) cylinder(r=radius,h=auflage+2,$fn=360);
    }
}
module schale(l,b,h,boden,r,achse,mit_sattel=true,aussen=0) {
    union() {
        difference() {
            translate([0,0,aussen]) platte(l,b,h-aussen,r);
            translate([wand,wand,boden])
                platte(l-2*wand,b-2*wand,h-boden+epsilon,r-wand);
        }
        ohren(l,b,achse);
        if(mit_sattel) sattel(b,achse);
    }
}
// Lid coordinates: Z=0 at the seam.
module deckel_roh(l,b,r,rechts,mitte,breite) {
    lippe = 1.8;
    rand = wand + lid_clearance;
    union() {
        platte(l,b,deckel,r);
        difference() {
            translate([rand,rand,-lippe])
                platte(l-2*rand,b-2*rand,lippe+epsilon,max(0.55,r-rand));
            translate([rand+1.2,rand+1.2,-lippe-epsilon])
                platte(l-2*(rand+1.2),b-2*(rand+1.2),lippe+epsilon,max(0.45,r-rand-1.2));
            block(rechts ? l-5 : -1,mitte-breite/2-0.45,-lippe-epsilon,
                  6,breite+0.9,lippe+2*epsilon);
        }
    }
}
// Sensor PCB: 25.40 x 17.78; hole centres 2.54 from edges.
sx = 3.2;
sy = (sensor_b-17.78)/2;
// The lid sets internal clearance and board location.
sensor_f = 0.8;         // Interior floor level
sensor_wand = 1.6;      // Free-standing floor thickness
sensor_aussen = sensor_f - sensor_wand;
sensor_sockel = 0.8;
pcb_d = 1.6;
sensor_lochpunkte = [for(x=[2.54,22.86], y=[2.54,15.24]) [sx+x,sy+y]];
// Wires exit toward the long side after the plug.
sensor_auslass_x = 34;
module sensor_auslass(z,h) {
    block(sensor_auslass_x-3.3,sensor_b-5,z,6.6,6,h);
}
// Y=0 rests on brass; +Y points toward the register lid.
ringhoehe = 15;
deckelreserve = 2.0; // Alternative when the register lid overhangs
module sensor_ringkontakt(reserve) {
    // The arc touches the flat rear plane at its centre.
    kontakt_h = ringhoehe-1;
    breite = sensor_l-0.4; // Allowance for the rounded outside edge
    d = tiefe(breite)+reserve;
    difference() {
        translate([(sensor_l-breite)/2,0,sensor_aussen-d]) cube([breite,kontakt_h,d+epsilon]);
        translate([sensor_l/2,-1,sensor_aussen-radius-reserve])
            rotate([-90,0,0]) cylinder(r=radius,h=kontakt_h+2,$fn=360);
    }
}
module sensor_schale_roh(reserve=0) {
    // Continuous rear wall under the board supports.
    // Extra material follows the ring and keeps the PCB cavity clear.

    // Chamfer leaves clearance for the rounded brass transition.
    difference() {
        sensor_ringkontakt(reserve);
        translate([sensor_l/2,-epsilon,sensor_aussen-radius-reserve]) rotate([-90,0,0])
            cylinder(h=0.8+epsilon,r1=radius+0.8,r2=radius,$fn=360);
    }
    difference() {
        translate([sensor_l,0,0]) rotate([0,0,90])
            schale(sensor_b,sensor_l,sensor_h,sensor_f,3.3,8.6,false,sensor_aussen);
        sensor_auslass(3.4,sensor_h);
    }
    for(i=[0:3]) {
        p=sensor_lochpunkte[i];
        translate([p[0],p[1],sensor_f-epsilon])
            cylinder(h=sensor_sockel+epsilon,d=4.2);
        if(i==0 || i==3)
            translate([p[0],p[1],sensor_f+sensor_sockel-epsilon])
                cylinder(h=1.3+epsilon,d1=2.0,d2=1.7);
    }
}
module sensor_kappe_roh() {
    translate([sensor_l,0,0]) rotate([0,0,90])
        deckel_roh(sensor_b,sensor_l,3.3,true,sensor_l-sensor_auslass_x,6.6);
    // Stops are 0.45 mm above the PCB over its screw holes.
    laenge=sensor_h-(sensor_f+sensor_sockel+pcb_d+0.45);
    for(p=sensor_lochpunkte)
        translate([p[0],p[1],-laenge]) cylinder(h=laenge+epsilon,d=3.8);
}
// Removable tray; the shell faces the meter.
tray_x=23;
tray_r=87.2;
tray_y=2.35;
tray_b=feather_b-2*tray_y;
// Four supports leave the battery pocket free.
supports=[for(x=[tray_x+2.7,tray_r-2.7],y=[4.9,feather_b-4.9]) [x,y]];
kabel_y=18.4;
f_fach_x=31.5;
f_fach_y=9.4;
fach_l=33;  // Clearance for a 902030 cell
fach_b=23;
module feather_schale_roh() {
    difference() {
        schale(feather_l,feather_b,feather_h,1.8,3.8,feather_strap_axis);
        block(-1,kabel_y-6.3,17.9,wand+2,12.6,feather_h);
    }
    for(p=supports)
        translate([p[0],p[1],1.8-epsilon])
            cylinder(h=traeger_z-1.8+epsilon,d=5.2);
    // Diagonal locating pins
    for(i=[0,3]) translate([supports[i][0],supports[i][1],traeger_z-epsilon])
        cylinder(h=1.65+epsilon,d1=2.5,d2=2.1);
    // Low retaining rim with a lead exit
    difference() {
        translate([f_fach_x-1.2,f_fach_y-1.2,1.8-epsilon])
            platte(fach_l+2.4,fach_b+2.4,4.3,2.0);
        block(f_fach_x,f_fach_y,1.75,fach_l,fach_b,5);
        block(f_fach_x-2,f_fach_y+10,1.75,4,11,5);
    }
}
pcb_x=34;
pcb_y=7.1;
pcb_l=50.8;
pcb_b=22.86;
module feather_traeger() {
    difference() {
        translate([tray_x,tray_y,0]) platte(tray_r-tray_x,tray_b,traeger_d,2.2);
        for(i=[0,3]) translate([supports[i][0],supports[i][1],-epsilon])
            cylinder(h=traeger_d+2*epsilon,d=3.05);
        // Two alternative pairs of slots for a 2.5 mm nylon tie
        for(x=[46,67], y=[pcb_y-2.0,pcb_y+pcb_b+0.6])
            block(x,y,-epsilon,3.3,1.4,traeger_d+2*epsilon);
        // Open channel for the JST lead
        block(30.0,31.5,-epsilon,13.5,7.0,traeger_d+2*epsilon);
    }
    // Four edge supports with clearance for the USB plug
    for(x=[pcb_x+1,pcb_x+pcb_l-6], y=[pcb_y,pcb_y+pcb_b-2])
        block(x,y,traeger_d-epsilon,5,2,1.1+epsilon);
    for(x=[pcb_x+5,pcb_x+pcb_l-8]) {
        for(y=[pcb_y-1.45,pcb_y+pcb_b+0.4])
            block(x,y,traeger_d-epsilon,6,1.05,3.9+epsilon);
    }
    for(y=[pcb_y+3,pcb_y+pcb_b-6]) {
        block(pcb_x-1.45,y,traeger_d-epsilon,1.05,3,3.6+epsilon);
        block(pcb_x+pcb_l+0.4,y,traeger_d-epsilon,1.05,3,3.6+epsilon);
    }
}
module feather_kappe_roh() {
    deckel_roh(feather_l,feather_b,3.8,false,kabel_y,12.6);
    // Spacers touch the tray, clear of electronic components.
    abstand=feather_h-traeger_z-traeger_d-0.3;
    for(p=supports) translate([p[0],p[1],-abstand])
        cylinder(h=abstand+epsilon,d=3.4);
}
// Local axes: X across the latch, +Y inward, Z=0 at the seam.
// External latch; the lid lip resists lateral movement.
rast_eingriff = 0.52;
rast_seitenspiel = 0.40;
sensor_zunge = 4.5;
feather_zunge = 7;
module rastlagen(sensor, z=0) {
    if (sensor) {
        translate([0,19.65,z]) rotate([0,0,-90]) children();
        translate([sensor_l,19.65,z]) rotate([0,0,90]) children();
    } else {
        for(x=[9,73]) {
            translate([x,0,z]) children();
            translate([x,feather_b,z]) mirror([0,1,0]) children();
        }
    }
}
module rastzunge(b) {
    // Straight spring arm 0.98 mm thick with an entry ramp.
    multmatrix([[0,0,1,-b/2],[1,0,0,0],[0,1,0,0],[0,0,0,1]])
        linear_extrude(height=b,convexity=4)
            polygon([[1.35,deckel-0.12],[-1.32,deckel-0.12],[-1.32,1.40],[-1.22,0.70],
                     [-1.22,-5.45],[-1.74,-5.95],[-1.74,-6.25],[-1.05,-6.65],
                     [-0.32,-6.65],[rast_eingriff,-5.70],[rast_eingriff,-5.28],
                     [-0.24,-5.15],[-0.24,0.70],[0.32,1.28],[1.35,1.28]]);
}
module rasttasche(b) {
    // Blind pocket leaves at least 0.90 mm of wall.
    block(-b/2-rast_seitenspiel,-2,-6.95,b+2*rast_seitenspiel,2.90,1.93);
}
module sensor_boden(reserve=0) {
    difference() {
        sensor_schale_roh(reserve);
        rastlagen(true,sensor_h) rasttasche(sensor_zunge);
    }
}
module feather_boden() {
    difference() {
        feather_schale_roh();
        rastlagen(false,feather_h) rasttasche(feather_zunge);
    }
}
module sensor_deckel() {
    union() {
        sensor_kappe_roh();
        rastlagen(true) rastzunge(sensor_zunge);
    }
}
module feather_deckel() {
    union() {
        feather_kappe_roh();
        rastlagen(false) rastzunge(feather_zunge);
    }
}

module druck_deckel(b) { translate([0,b,deckel]) rotate([180,0,0]) children(); }
if(part=="sensor_base") rotate([90,0,0]) sensor_boden();
if(part=="sensor_base_2mm") rotate([90,0,0]) sensor_boden(deckelreserve);
if(part=="sensor_lid") druck_deckel(sensor_b) sensor_deckel();
// Print on the closed antenna end with the cable exit upwards.
if(part=="feather_base") translate([0,0,feather_l]) rotate([0,90,0]) feather_boden();
if(part=="feather_tray") translate([-tray_x,-tray_y,0]) feather_traeger();
if(part=="feather_lid") druck_deckel(feather_b) feather_deckel();
if(part=="assembly") {
    color("SteelBlue") feather_boden();
    color("LightSteelBlue") translate([0,0,traeger_z]) feather_traeger();
    color("DarkSlateGray",0.55) translate([0,0,feather_h]) feather_deckel();
    translate([feather_l+10,0,0]) {
        color("SteelBlue") sensor_boden();
        color("DarkSlateGray",0.55) translate([0,0,sensor_h]) sensor_deckel();
    }
}
