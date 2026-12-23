"use strict";

// Cache the building and furniture per floor. Signs and live seats are
// drawn separately to stay legible at the current display resolution.
function createFloorArt(plan, walls, passages, walkable) {
  const [width, height] = plan.view_size;
  const layer = document.createElement("canvas");
  layer.width = width * 2;
  layer.height = height * 2;
  const c = layer.getContext("2d");
  c.scale(2, 2);
  c.lineJoin = "round";
  c.lineCap = "round";
  c.textAlign = "center";
  c.textBaseline = "middle";

  const { draw, box, ellipse, path, gradient, local } = drawingTools(c);

  // Staggered maple boards, glazed perimeter and a recessed stone sill.
  const floor = walls[0];
  local(1, 8, 0, () => draw(floor, "#c8d4df", "#c8d4df", 8));
  draw(floor, gradient(60, 990, "#fffaf1", "#f7eddf"));
  c.save();
  c.clip(floor);
  local(0, 0, -27, () => {
    const boards = ["#cca46e0f", "#fffef983", "#e0b47c13", "#ffffff46", "#b5864309"];
    for (let row = 0; row < 100; row++) {
      for (let col = -5; col < 9; col++) {
        const x = col * 146 + (row * 47) % 146, y = row * 16;
        c.fillStyle = boards[(row * 3 + col + 5) % boards.length];
        c.fillRect(x, y, 146, 16);
        c.strokeStyle = "#b9946e27";
        c.lineWidth = .65;
        c.strokeRect(x, y, 146, 16);
      }
    }
  });
  draw(floor, null, "#b2987d30", 25);
  draw(floor, null, "#fefdfa", 16);
  draw(floor, null, "#9cb6c5", 10);
  c.setLineDash([2.5, 28]);
  draw(floor, null, "#587589", 11);
  c.restore();

  // Two independent wall islands leave the original cross-passages open.
  for (const wall of walls.slice(1, 3)) {
    local(0, 4, 0, () => draw(wall, "#62748435", "#937e6a30", 3));
    draw(wall, gradient(260, 610, "#e5edf3", "#dce6ee"), "#788fa6", 3);
    c.save();
    c.clip(wall);
    draw(wall, null, "#ffffffd9", 11);
    draw(wall, null, "#7e93a6", 4);
    c.setLineDash([1, 8]);
    draw(wall, null, "#6d849a30", 24);
    c.restore();
  }
  for (const [i, passage] of plan.passages.entries()) {
    c.save();
    c.clip(passages[i]);
    draw(passages[i], "#d2e7f2");
    local(passage.x, passage.y, passage.angle, () => {
      for (let x = -84; x <= 84; x += 14) box(x, -70, 1, 140, 0, "#a9c5d54f");
    });
    c.restore();
  }

  function plant(x, y, radius) {
    local(x, y, (x + y) % 45, () => {
      c.scale(radius / 10, radius / 10);
      ellipse(1, 2, 9.5, 9.5, "#42695a28");
      ellipse(0, 0, 8.5, 8.5, "#e7dec9", "#fffcf4", 1.7);
      ellipse(0, 0, 7, 7, "#947e62");
      for (let i = 0; i < 9; i++) {
        c.rotate(2.4);
        const leaf = ["#3d826c", "#63976e", "#86b98e", "#528962"][i % 4];
        path("M 0 0 Q -6 -5 0 -11 Q 5 -6 0 0", leaf);
        path("M 0 -1 L 0 -8", null, "#d0edbd80", .6);
        c.scale(.95, .95);
      }
      ellipse(0, 0, 2.4, 2.4, "#a3c98c");
    });
  }

  // The atrium glazing uses the same silhouette as the cut-out in the plan.
  const atrium = walls[3];
  draw(atrium, gradient(400, 340, "#cee4ed", "#edf6f6"), "#708fa0", 3.2);
  c.save();
  c.clip(atrium);
  local(plan.floor === 4 ? 635 : 604, 565, -28, () => {
    for (let i = -280; i < 300; i += 35) {
      box(i, -220, 1.5, 440, 0, "#ffffffa8");
      box(-240, i, 480, 1.5, 0, "#ffffffa8");
    }
    path("M -120 -180 L -60 -180 L -180 170 L -240 170 Z M 75 -200 L 110 -200 L -18 180 L -53 180 Z", "#ffffff48");
  });
  draw(atrium, null, "#5e819332", 31);
  draw(atrium, null, "#f8fbf8", 15);
  draw(atrium, null, "#7896a3", 5);
  local(plan.floor === 4 ? 636 : 606, plan.floor === 4 ? 561 : 549, 0, () => {
    for (const p of [[-98,-46,17],[-79,-61,11],[-109,-24,12],[99,71,20],[76,85,11],[103,44,12]]) plant(...p);
  });
  c.restore();

  if (plan.reception) local(plan.reception.x, plan.reception.y, 0, () => {
    // Curved service counter, two workstations and brass information plaque.
    ellipse(4, 5, 62, 65, "#af8c581f");
    ellipse(4, 3, 60, 63, "#f2dfbd", "#c9a26a", 1.5);
    ellipse(4, 3, 55, 58, "#fbf3e5", "#fffcf4", 2);
    const counter = "M -32 -24 C -3 -46 41 -31 41 2 Q 41 26 18 37 L 9 18 C 29 8 15 -28 -19 -8 Z";
    local(0, 4, 0, () => path(counter, "#b48951"));
    path(counter, gradient(-38, 72, "#f8d7a1", "#e9b875"), "#996535", 1.8);
    path("M -26 -23 C 3 -41 37 -26 37 2 Q 37 22 20 31", null, "#fff3c9", 2);
    for (const [x, y, a] of [[-1,-23,10],[28,4,91]]) local(x, y, a, () => {
      box(-8, -3, 16, 5, 1, "#43556a");
      box(-5, 3, 10, 4, .8, "#fafbfe", "#91a0b0");
    });
    plant(-38, 14, 11);
    plant(37, -37, 10);
  });

  // The routing nodes extend into the aisles. Only draw the shaft in the wall.
  const lift = plan.markers.find(m => m.kind === "elevator");
  const [outer, inner] = plan.elevator_access;
  const angle = Math.atan2(outer[0] - inner[0], inner[1] - outer[1]) * 180 / Math.PI;
  c.save();
  c.clip(walls[1]);
  local(lift.x, lift.y, angle, () => {
    box(-25, -31, 50, 62, 5, "#dad6ef", "#968bb9", 1.6);
    for (const side of [-1, 1]) {
      box(-16, 29 * side - 2, 32, 4, 1, "#fff", "#8c82ac", 1);
      box(-.6, 29 * side - 2, 1.2, 4, 0, "#8c82ac");
    }
  });
  c.restore();
  for (const area of plan.facility_areas) {
    const region = new Path2D();
    for (const [i, pt] of area.boundary.entries()) i ? region.lineTo(...pt) : region.moveTo(...pt);
    region.closePath();
    if (area.kind === "quiet") {
      draw(region, "#c0e0cb", "#548e70", 2);
      c.save();
      c.clip(region);
      for (const [x, y, a] of [[1075,485,-27],[1093,526,-21],[1108,567,-13],[1119,608,-6],[1122,705,7],[1114,746,15],[1100,786,22]]) {
        local(x, y, a, () => {
          box(-12, -14, 24, 28, 8, "#e9f5e9", "#6eaa88", 1.4);
          path("M -7 -10 H 1 Q 9 -10 9 -3 V 3 Q 9 10 1 10 H -7", null, "#467c68", 4);
          box(-5, -6, 9, 12, 3, "#8bc2a5");
        });
      }
      c.restore();
    } else {
      draw(region, "#c0e2f5", "#3778ab", 2);
      local(...area.label_at, 0, () => {
        path("M -10 -15 H 8 Q 8 -3 1 -3 H -4 Q -10 -3 -10 -15", "#216897");
        path("M 8 -13 C 16 -14 14 -6 7 -6 M -11 -1 H 10 M -4 -19 L -5 -22 M 1 -19 L 0 -22", null, "#216897", 1.9);
      });
    }
  }
  draw(floor, null, "#55748b", 3);

  c.save();
  c.clip(walkable, "evenodd");
  for (const d of plan.desks) local(d.x, d.y, d.angle || 0, () => {
    if (d.shape === "paired") {
      const h = d.rows * 11.6 - .5;
      box(-5, 1 - h / 2, 10, h, 1.7, "#ac8969");
      box(-5, -h / 2, 10, h, 1.7, gradient(-h / 2, h, "#f4dab1", "#e7bf8e"), "#a47950", 1);
      box(-4, 1 - h / 2, 1.4, h - 2, .5, "#fff5db");
      for (let i = 1; i < d.rows; i++) box(-4.8, i * 11.6 - h / 2 - .45, 9.6, .75, .1, "#ba9468");
    } else {
      const triangle = d.shape === "triangle";
      const table = new Path2D();
      const n = triangle ? 3 : 7, r = triangle ? 10 : 16;
      for (let i = 0; i < n; i++) {
        const a = i * 2 * Math.PI / n - Math.PI / 2;
        table.lineTo(Math.cos(a) * r, Math.sin(a) * r);
      }
      table.closePath();
      draw(table, "#efd1a5", "#a07954", 1.5);
      for (let i = 0; i < n; i++) local(0, 0, 360 * i / n + (triangle ? 0 : 9), () => {
        box(-3.7, triangle ? 3 : 11, 7.4, 3, .7, "#415065");
        box(-3, triangle ? 4.5 : 12.5, 6, 1, .2, "#c7e9fd");
      });
    }
  });
  c.restore();
  return layer;
}

function drawingTools(c) {
  function draw(path, fill, stroke, weight = 1) {
    if (fill) { c.fillStyle = fill; c.fill(path); }
    if (stroke) { c.strokeStyle = stroke; c.lineWidth = weight; c.stroke(path); }
  }
  function box(x, y, w, h, r, ...style) {
    const p = new Path2D();
    p.roundRect(x, y, w, h, r);
    draw(p, ...style);
  }
  function ellipse(x, y, w, h, ...style) {
    const p = new Path2D();
    p.ellipse(x, y, w, h, 0, 0, Math.PI * 2);
    draw(p, ...style);
  }
  function path(d, ...style) { draw(new Path2D(d), ...style); }
  function label(text, x, y, size, color) {
    c.fillStyle = color;
    c.font = 'bold ' + size + 'px "Microsoft YaHei UI", sans-serif';
    c.fillText(text, x, y);
  }
  function gradient(y, length, top, bottom) {
    const g = c.createLinearGradient(0, y, 0, y + length);
    g.addColorStop(0, top);
    g.addColorStop(1, bottom);
    return g;
  }
  function local(x, y, angle, paint) {
    c.save();
    c.translate(x, y);
    c.rotate(angle * Math.PI / 180);
    paint();
    c.restore();
  }

  return { draw, box, ellipse, path, label, gradient, local };
}

function paintFloorSigns(c, plan, scale) {
  // Keep a minimum font size in CSS pixels, including in the full-floor view.
  const { local, box, label, path, ellipse } = drawingTools(c);
  c.save();
  c.textAlign = "center";
  c.textBaseline = "middle";
  function plaque(x, y, angle, text, color, size, w, h) {
    local(x, y, angle, () => {
      const ratio = Math.max(1, 10 / (size * scale));
      c.scale(ratio, ratio);
      box(-w / 2, -h / 2, w, h, h * .25, color, "#fff", 1.7);
      label(text, 0, .6, size, "white");
    });
  }
  const desk = plan.reception;
  if (desk) plaque(desk.x, desk.y + 43, 0, desk.label, "#925720", 21, 68, 32);
  for (const m of plan.markers) {
    if (m.kind === "elevator") {
      local(m.x, m.y, 0, () => {
        const ratio = Math.min(1.13, Math.max(.9, 8 / (14 * scale)));
        c.scale(ratio, ratio);
        box(-22, -23, 44, 46, 7, "#655a9a", "#fafaff", 2);
        path("M -10 1 V -14 M -16 -8 L -10 -14 L -4 -8 M 9 -14 V 1 M 3 -5 L 9 1 L 15 -5", null, "white", 2.5);
        label("电梯", 0, 12, 14, "white");
      });
    } else if (m.kind === "toilet") {
      local(m.x, m.y, 0, () => {
        const ratio = Math.min(1.25, Math.max(1, 17 / (40 * scale)));
        c.scale(ratio, ratio);
        box(-20, -18, 40, 36, 7, "#b55b3b", "#fff", 1.6);
        box(-.6, -12, 1.2, 24, .6, "#ffffffa6");
        for (const x of [-9.5, 9.5]) ellipse(x, -10.3, 3.1, 3.1, "#fff");
        path("M -16 3 V -3 Q -16 -6 -13 -6 H -6 Q -3 -6 -3 -3 V 3 H -5.5 V -2 H -6.5 V 13 H -9 V 4 H -10 V 13 H -12.5 V -2 H -13.5 V 3 Z", "#fff");
        path("M 6 -6 H 13 L 17 3 H 14.5 L 11.5 -2 L 15 7 H 12.5 V 13 H 10 V 7 H 9 V 13 H 6.5 V 7 H 4 L 7.5 -2 L 4.5 3 H 2 Z", "#fff");
      });
    }
  }
  for (const area of plan.facility_areas) {
    const [x, y] = area.label_at;
    if (area.kind === "quiet") plaque(x, y, -90, area.label, "#276b58", 16, 75, 24);
    else plaque(x, y + 15, 0, area.label, "#2c79ac", 16, 60, 24);
  }
  for (const p of plan.passages) local(p.x, p.y, p.angle, () => {
    if (scale > .43) path("M -29 -5 L -35 0 L -29 5 M 29 -5 L 35 0 L 29 5", null, "#708fa5", 2);
    label("过道", 0, 1, Math.max(19, 9 / scale), "#365a75");
  });
  local(plan.floor === 4 ? 636 : 606, plan.floor === 4 ? 561 : 549, 0, () => {
    label("中 庭", 0, -4, Math.max(25, 12 / scale), "#415f71");
    if (scale >= .55) label("A T R I U M", 0, 20, 10, "#638392");
  });
  c.restore();
}
