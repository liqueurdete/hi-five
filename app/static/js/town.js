/* Pixel town on canvas: arrow keys/WASD walk, Enter at door opens page. */
(function () {
  var canvas = document.getElementById('town');
  if (!canvas) return;
  var town = JSON.parse(document.getElementById('town-data').textContent);
  var TILE = 32;
  var lang = document.documentElement.lang === 'ms' ? 'name_ms' : 'name_en';
  var ctx = canvas.getContext('2d');
  var player = { x: town.start[0], y: town.start[1] };
  var statusEl = document.getElementById('town-status');
  var listEl = document.getElementById('building-list');
  var near = null;
  var blocked = {};

  // blocked tiles: buildings, water, out of bounds
  town.water.forEach(function (w) {
    for (var y = w[1]; y < w[1] + w[3]; y++)
      for (var x = w[0]; x < w[0] + w[2]; x++) blocked[x + ',' + y] = true;
  });
  town.buildings.forEach(function (b) {
    for (var y = b.y; y < b.y + b.h; y++)
      for (var x = b.x; x < b.x + b.w; x++) blocked[x + ',' + y] = true;
  });

  function canWalk(x, y) {
    return x >= 0 && y >= 0 && x < town.cols && y < town.rows && !blocked[x + ',' + y];
  }

  function draw() {
    // ground
    for (var y = 0; y < town.rows; y++) {
      for (var x = 0; x < town.cols; x++) {
        ctx.fillStyle = town.grass_color;
        if ((x + y) % 2 === 0) ctx.fillStyle = shade(town.grass_color);
        ctx.fillRect(x * TILE, y * TILE, TILE, TILE);
      }
    }
    // water
    ctx.fillStyle = town.water_color;
    town.water.forEach(function (w) {
      ctx.fillRect(w[0] * TILE, w[1] * TILE, w[2] * TILE, w[3] * TILE);
    });
    // roads
    ctx.fillStyle = town.path_color;
    town.roads.forEach(function (r) {
      ctx.fillRect(r[0] * TILE, r[1] * TILE, r[2] * TILE, r[3] * TILE);
    });
    // decor
    ctx.font = TILE - 4 + 'px serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    town.decor.forEach(function (d) {
      ctx.fillText(d.emoji, d.x * TILE + TILE / 2, d.y * TILE + TILE / 2);
    });
    // buildings
    town.buildings.forEach(function (b) {
      ctx.fillStyle = b.color;
      ctx.fillRect(b.x * TILE, b.y * TILE, b.w * TILE, (b.h - 1) * TILE);
      ctx.fillStyle = shade(b.color);
      ctx.fillRect(b.x * TILE, b.y * TILE, b.w * TILE, 6);
      ctx.fillStyle = '#5b3a1a';
      ctx.fillRect((b.x + Math.floor(b.w / 2)) * TILE + TILE / 2 - 8,
                   (b.y + b.h - 1) * TILE - 4, 16, 20); // door
      ctx.font = (b.w * 18) + 'px serif';
      ctx.fillText(b.emoji, (b.x + b.w / 2) * TILE, (b.y + (b.h - 1) / 2) * TILE);
      if (b === near) {
        ctx.font = 'bold 14px sans-serif';
        ctx.fillStyle = '#ffffff';
        ctx.strokeStyle = '#1a2a5e';
        ctx.lineWidth = 3;
        var label = '⬆ ' + b[lang];
        ctx.strokeText(label, (b.x + b.w / 2) * TILE, b.y * TILE - 8);
        ctx.fillText(label, (b.x + b.w / 2) * TILE, b.y * TILE - 8);
      }
    });
    // player: Harimau Hi-Five tiger cub
    ctx.font = (TILE - 6) + 'px serif';
    ctx.fillText('🐯', player.x * TILE + TILE / 2, player.y * TILE + TILE / 2);
  }

  function shade(hex) {
    var n = parseInt(hex.slice(1), 16);
    var r = Math.max(0, ((n >> 16) & 255) - 25);
    var g = Math.max(0, ((n >> 8) & 255) - 25);
    var b = Math.max(0, (n & 255) - 25);
    return 'rgb(' + r + ',' + g + ',' + b + ')';
  }

  function buildingAt(x, y) {
    for (var i = 0; i < town.buildings.length; i++) {
      var b = town.buildings[i];
      if (x >= b.x && x < b.x + b.w && y >= b.y - 1 && y < b.y + b.h) return b;
    }
    return null;
  }

  function updateNear() {
    near = buildingAt(player.x, player.y);
    statusEl.textContent = near ? town.enter_hint + ' ' + near[lang] : '';
  }

  function enter() {
    if (near) window.location.href = near.url;
  }

  var KEYS = {
    ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0],
    w: [0, -1], s: [0, 1], a: [-1, 0], d: [1, 0],
    W: [0, -1], S: [0, 1], A: [-1, 0], D: [1, 0]
  };

  document.addEventListener('keydown', function (e) {
    if (KEYS[e.key]) {
      e.preventDefault();
      var dx = KEYS[e.key][0], dy = KEYS[e.key][1];
      if (canWalk(player.x + dx, player.y + dy)) {
        player.x += dx; player.y += dy;
      }
      updateNear();
      draw();
    } else if (e.key === 'Enter') {
      enter();
    }
  });

  // clickable building list
  town.buildings.forEach(function (b) {
    var li = document.createElement('li');
    var a = document.createElement('a');
    a.href = b.url;
    a.textContent = b.emoji + ' ' + b[lang];
    li.appendChild(a);
    listEl.appendChild(li);
  });

  updateNear();
  draw();
})();
