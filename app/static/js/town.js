/* Hi-Five pixel town — 16x16 Kenney Tiny Town tiles (CC0). */
(function () {
  var canvas = document.getElementById('town');
  if (!canvas) return;
  var town = JSON.parse(document.getElementById('town-data').textContent);
  var T = 16;
  var TILE_SRC = '/static/game/town/tiles/tile_';
  var HERO_SRC = '/static/game/sprites/hero_' + (localStorage.getItem('game_hero') === 'girl' ? 'girl' : 'boy') + '.png';
  var isMs = document.documentElement.lang === 'ms';
  var W = town.cols * T, H = town.rows * T;
  var ctx = canvas.getContext('2d');
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var i18n = {};
  try { i18n = JSON.parse(document.getElementById('town-i18n').textContent); } catch (e) {}

  /* --- preload --- */
  var need = {};
  for (var y = 0; y < town.rows; y++)
    for (var x = 0; x < town.cols; x++) need[groundTile(x, y)] = true;
  town.roads.forEach(function (r) {
    for (var yy = r[1]; yy < r[1] + r[3]; yy++)
      for (var xx = r[0]; xx < r[0] + r[2]; xx++) need[roadTile(xx, yy)] = true;
  });
  town.paths.forEach(function (p) { need[43] = true; });
  town.buildings.forEach(function (b) { b.tiles.forEach(function (t) { need[t] = true; }); });
  town.objects.forEach(function (o) { need[o.t] = true; });
  town.fences.forEach(function (f) { need[f[2]] = true; });
  need[0] = need[1] = need[2] = true;
  var images = {}, left = 0;
  for (var k in need) {
    left++;
    var im = new Image();
    im.onload = function () { if (--left === 0) start(); };
    im.onerror = function () { if (--left === 0) start(); };
    im.src = TILE_SRC + ('000' + k).slice(-4) + '.png';
    images[k] = im;
  }
  var hero = new Image();
  hero.onload = function () { if (left === 0) draw(); };
  hero.src = HERO_SRC;

  /* --- map helpers --- */
  function groundTile(x, y) {
    for (var i = 0; i < town.objects.length; i++)
      if (town.objects[i].t <= 2 && town.objects[i].x === x && town.objects[i].y === y)
        return town.objects[i].t;
    return town.base;
  }
  function isDirt(x, y) {
    for (var i = 0; i < town.roads.length; i++) {
      var r = town.roads[i];
      if (x >= r[0] && x < r[0] + r[2] && y >= r[1] && y < r[1] + r[3]) return true;
    }
    return false;
  }
  function roadTile(x, y) {
    var n = isDirt(x, y - 1), s = isDirt(x, y + 1), w = isDirt(x - 1, y), e = isDirt(x + 1, y);
    if (!n && !w) return 12;
    if (!n && !e) return 14;
    if (!s && !w) return 36;
    if (!s && !e) return 38;
    if (!n) return 13;
    if (!s) return 37;
    if (!w) return 24;
    if (!e) return 26;
    if (!isDirt(x - 1, y - 1)) return 39;
    if (!isDirt(x + 1, y - 1)) return 40;
    if (!isDirt(x + 1, y + 1)) return 41;
    if (!isDirt(x - 1, y + 1)) return 42;
    return 25;
  }

  /* --- blocked map + walkable ground for BFS --- */
  var blocked = {};
  function mark(x, y) { blocked[x + ',' + y] = true; }
  town.buildings.forEach(function (b) {
    for (var yy = b.y; yy < b.y + b.h; yy++)
      for (var xx = b.x; xx < b.x + b.w; xx++) mark(xx, yy);
  });
  town.objects.forEach(function (o) { mark(o.x, o.y); });
  town.fences.forEach(function (f) { mark(f[0], f[1]); });
  function canWalk(x, y) {
    return x >= 0 && y >= 0 && x < town.cols && y < town.rows && !blocked[x + ',' + y];
  }

  /* --- player --- */
  var player = { x: town.start[0], y: town.start[1], px: town.start[0] * T, py: town.start[1] * T };
  var tween = null;
  var near = null, card = null;
  var statusEl = document.getElementById('town-status');
  var listEl = document.getElementById('building-list');
  var cardEl = document.getElementById('town-card');

  function openCard(b) {
    card = b;
    cardEl.querySelector('.town-card-name').textContent = b[isMs ? 'name_ms' : 'name_en'];
    cardEl.querySelector('.town-card-desc').textContent = b[isMs ? 'desc_ms' : 'desc_en'];
    cardEl.querySelector('.town-card-go').href = b.url;
    cardEl.hidden = false;
  }
  function closeCard() { card = null; cardEl.hidden = true; }

  function buildingAt(x, y) {
    for (var i = 0; i < town.buildings.length; i++) {
      var b = town.buildings[i];
      if (x >= b.x && x < b.x + b.w && y >= b.y && y < b.y + b.h) return b;
    }
    return null;
  }
  function buildingByTile(x, y) {
    for (var i = 0; i < town.buildings.length; i++) {
      var b = town.buildings[i];
      if (x >= b.x && x < b.x + b.w && y >= b.y - 1 && y < b.y + b.h + 1) return b;
    }
    return null;
  }
  function updateNear() {
    near = buildingByTile(player.x, player.y);
    if (near && !card) {
      statusEl.textContent = (i18n.town_enter_hint || '') + ': ' + near[isMs ? 'name_ms' : 'name_en'];
    } else if (!near) {
      statusEl.textContent = '';
    }
  }
  function enter() {
    if (card) window.location.href = card.url;
    else if (near) openCard(near);
  }

  /* --- movement --- */
  function stepTween() {
    if (!tween) return;
    var t = Math.min(1, (performance.now() - tween.t0) / 120);
    player.px = (tween.fx + (tween.tx - tween.fx) * t) * T;
    player.py = (tween.fy + (tween.ty - tween.fy) * t) * T;
    if (t >= 1) {
      tween = null;
      updateNear();
      if (queue.length) nextStep();
      else maybeArrive();
    }
    draw();
    if (tween) requestAnimationFrame(stepTween);
  }
  function moveTo(nx, ny) {
    if (tween) return;
    if (reduced) {
      player.x = nx; player.y = ny; player.px = nx * T; player.py = ny * T;
      updateNear(); draw();
      return;
    }
    tween = { fx: player.x, fy: player.y, tx: nx, ty: ny, t0: performance.now() };
    player.x = nx; player.y = ny;
    requestAnimationFrame(stepTween);
  }
  function nextStep() {
    if (!tween && queue.length) {
      var p = queue.shift();
      moveTo(p[0], p[1]);
    }
  }

  /* keyboard */
  var KEYS = {
    ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0],
    w: [0, -1], s: [0, 1], a: [-1, 0], d: [1, 0],
    W: [0, -1], S: [0, 1], A: [-1, 0], D: [1, 0]
  };
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { closeCard(); return; }
    if (KEYS[e.key]) {
      e.preventDefault();
      closeCard();
      var nx = player.x + KEYS[e.key][0], ny = player.y + KEYS[e.key][1];
      if (canWalk(nx, ny)) moveTo(nx, ny);
      else { updateNear(); draw(); }
    } else if (e.key === 'Enter') {
      e.preventDefault();
      enter();
    }
  });

  /* BFS shortest path over walkable tiles */
  function bfs(tx, ty) {
    if (!canWalk(tx, ty)) return null;
    var prev = {}, q = [player.x + ',' + player.y], seen = {};
    seen[q[0]] = true;
    while (q.length) {
      var cur = q.shift().split(',').map(Number);
      if (cur[0] === tx && cur[1] === ty) {
        var path = [], c = cur;
        while (c[0] !== player.x || c[1] !== player.y) {
          path.unshift(c);
          c = prev[c[0] + ',' + c[1]];
        }
        return path;
      }
      [[0, -1], [0, 1], [-1, 0], [1, 0]].forEach(function (d) {
        var nx = cur[0] + d[0], ny = cur[1] + d[1], k = nx + ',' + ny;
        if (canWalk(nx, ny) && !seen[k]) { seen[k] = true; prev[k] = cur; q.push(k); }
      });
    }
    return null;
  }

  var pendingTarget = null;
  var queue = [];
  function maybeArrive() {
    if (!pendingTarget) return;
    if (player.x === pendingTarget[0] && player.y === pendingTarget[1]) {
      var t = pendingTarget; pendingTarget = null;
      if (t[2]) openCard(t[2]);
    }
  }
  function walkTo(tx, ty, b) {
    closeCard();
    if (b) {
      var d = b.door;
      var cands = [[d[0], d[1] + 1], [d[0], d[1] - 1], [d[0] - 1, d[1]], [d[0] + 1, d[1]]];
      tx = ty = -1;
      for (var i = 0; i < cands.length; i++)
        if (canWalk(cands[i][0], cands[i][1])) { tx = cands[i][0]; ty = cands[i][1]; break; }
    }
    if (!canWalk(tx, ty)) return;
    pendingTarget = [tx, ty, b || null];
    var path = bfs(tx, ty);
    if (!path) { pendingTarget = null; return; }
    if (reduced) {
      var last = path[path.length - 1];
      player.x = last[0]; player.y = last[1];
      player.px = last[0] * T; player.py = last[1] * T;
      queue = [];
      updateNear(); draw();
      maybeArrive();
      return;
    }
    queue = path.slice();
    nextStep();
  }

  /* canvas click/tap */
  function canvasPos(ev) {
    var r = canvas.getBoundingClientRect();
    var cx = (ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left;
    var cy = (ev.touches ? ev.touches[0].clientY : ev.clientY) - r.top;
    return [Math.floor(cx * W / r.width / T), Math.floor(cy * H / r.height / T)];
  }
  canvas.addEventListener('click', function (ev) {
    var p = canvasPos(ev);
    var b = buildingByTile(p[0], p[1]);
    if (b) {
      if (player.x === b.door[0] && player.y === b.door[1] && canWalk(b.door[0], b.door[1])) { openCard(b); return; }
      walkTo(p[0], p[1], b);
    } else {
      walkTo(p[0], p[1], null);
    }
  });

  /* building list buttons (icons painted in start() after preload) */
  var icons = [];
  town.buildings.forEach(function (b) {
    var li = document.createElement('li');
    var a = document.createElement('a');
    a.href = b.url;
    var icon = document.createElement('canvas');
    icon.width = T; icon.height = T;
    icon.className = 'town-btn-icon';
    a.appendChild(icon);
    a.appendChild(document.createTextNode(b[isMs ? 'name_ms' : 'name_en']));
    li.appendChild(a);
    listEl.appendChild(li);
    icons.push({ b: b, icon: icon });
  });

  /* card buttons */
  cardEl.querySelector('.town-card-close').addEventListener('click', closeCard);

  /* --- drawing --- */
  var scale = 1, dpr = 1;
  function fitCanvas() {
    var cssW = canvas.clientWidth || W;
    dpr = window.devicePixelRatio || 1;
    scale = (cssW / W) * dpr;
    canvas.width = Math.round(W * scale);
    canvas.height = Math.round(H * scale);
    ctx.imageSmoothingEnabled = false;
    draw();
  }
  function drawTile(t, x, y) {
    var im = images[t];
    if (im && im.complete && im.naturalWidth)
      ctx.drawImage(im, 0, 0, T, T, x * T * scale, y * T * scale, T * scale, T * scale);
  }
  function draw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (var y = 0; y < town.rows; y++)
      for (var x = 0; x < town.cols; x++) drawTile(groundTile(x, y), x, y);
    for (var yy = 0; yy < town.rows; yy++)
      for (var xx = 0; xx < town.cols; xx++)
        if (isDirt(xx, yy)) drawTile(roadTile(xx, yy), xx, yy);
    town.paths.forEach(function (p) { drawTile(43, p[0], p[1]); });
    town.fences.forEach(function (f) { drawTile(f[2], f[0], f[1]); });
    town.objects.forEach(function (o) { drawTile(o.t, o.x, o.y); });
    town.buildings.forEach(function (b) {
      for (var r = 0; r < b.h; r++)
        for (var c = 0; c < b.w; c++) drawTile(b.tiles[r * b.w + c], b.x + c, b.y + r);
    });
    drawSigns();
    ctx.drawImage(hero, 0, 0, T, T, player.px * scale, player.py * scale, T * scale, T * scale);
  }
  function drawSigns() {
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    var placed = [];
    town.buildings.forEach(function (b) {
      var label = b[isMs ? 'name_ms' : 'name_en'];
      var cyp = (b.y * T - 4) * scale;
      ctx.font = 'bold ' + (12 * dpr) + 'px sans-serif';
      var w = ctx.measureText(label).width + 12 * dpr;
      var cxp = Math.min(Math.max((b.x + b.w / 2) * T * scale, w / 2 + 2 * dpr), canvas.width - w / 2 - 2 * dpr);
      // nudge down a row when another sign on the same band would overlap
      var bump = 0;
      function hits() {
        for (var i = 0; i < placed.length; i++) {
          var p = placed[i];
          if (Math.abs(p.y - (cyp + bump)) < 20 * dpr &&
              cxp - w / 2 < p.r && p.l < cxp + w / 2) return true;
        }
        return false;
      }
      while (hits()) bump += 20 * dpr;
      cyp += bump;
      placed.push({ l: cxp - w / 2, r: cxp + w / 2, y: cyp });
      ctx.fillStyle = near === b ? '#8a5a2b' : '#5b3a1a';
      roundRect(cxp - w / 2, cyp - 9 * dpr, w, 18 * dpr, 6 * dpr);
      ctx.fillStyle = '#ffffff';
      ctx.fillText(label, cxp, cyp + 1 * dpr);
    });
  }
  function roundRect(x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.fill();
  }

  function start() {
    icons.forEach(function (it) {
      var ic = it.icon.getContext('2d');
      ic.imageSmoothingEnabled = false;
      var b = it.b;
      var roof = images[b.tiles[1]];
      var door = images[b.tiles[b.h * 3 - 2]];
      if (roof) ic.drawImage(roof, 0, 0);
      if (door) ic.drawImage(door, 0, 0);
    });
    fitCanvas();
    updateNear();
  }
  window.addEventListener('resize', fitCanvas);
})();
