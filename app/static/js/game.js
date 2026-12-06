/* Treasure Path — pixel game UI. All rules stay on the server; this only animates. */
(function () {
  'use strict';
  var $ = function (sel) { return document.querySelector(sel); };
  var i18n = JSON.parse($('#game-i18n').textContent);
  var reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var audio = { ctx: null, muted: localStorage.getItem('game_muted') === '1' };
  function play(name) {
    if (audio.muted) return;
    try {
      if (!audio.ctx) audio.ctx = new (window.AudioContext || window.webkitAudioContext)();
      if (audio.ctx.state === 'suspended') audio.ctx.resume();
      var a = new Audio('/static/game/sfx/' + name + '.ogg');
      if (a.canPlayType && !a.canPlayType('audio/ogg')) a.src = '/static/game/sfx/' + name + '.mp3';
      a.volume = 0.6;
      a.play().catch(function () {});
    } catch (e) { /* audio unavailable */ }
  }

  var hero = localStorage.getItem('game_hero') || 'boy';

  var GEM_SVG = '<svg class="px-gem" viewBox="0 0 16 16" width="32" height="32" aria-hidden="true">' +
    '<rect x="6" y="1" width="4" height="2" fill="#7FE9E2"/>' +
    '<rect x="4" y="3" width="8" height="3" fill="#2EC4B6"/>' +
    '<rect x="2" y="6" width="12" height="4" fill="#1FA398"/>' +
    '<rect x="4" y="10" width="8" height="3" fill="#18867E"/>' +
    '<rect x="6" y="13" width="4" height="2" fill="#10645F"/>' +
    '<rect x="5" y="4" width="2" height="2" fill="#C8FFF9"/>' +
    '<rect x="3" y="7" width="2" height="2" fill="#C8FFF9"/></svg>';

  var state = { active: false, step: 0, gems: 0, busy: false, question: null,
                totalGems: 0, rank: 0, path: [], runGems: 0 };

  function post(url, data) {
    var body = new URLSearchParams(data);
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded',
                 'Accept': 'application/json' },
      body: body.toString(), credentials: 'same-origin'
    }).then(function (r) { return r.json(); });
  }

  function sprite(file, cls) {
    return '<img class="px ' + (cls || '') + '" src="/static/game/sprites/' + file +
           '" alt="" draggable="false">';
  }

  function buildPath() {
    var html = '';
    for (var i = 0; i < 8; i++) {
      html += '<div class="game-tile" data-i="' + i + '">' +
        sprite(i % 2 ? 'floor_sand.png' : 'floor_dirt.png') +
        '<span class="game-mark"></span></div>';
    }
    $('#game-path').innerHTML = '<div class="game-hero">' + sprite('hero_' + hero + '.png') +
      '</div>' + html;
  }

  function updateTop() {
    $('#gem-count').textContent = state.gems;
    $('#step-count').textContent = Math.min(state.step + (state.active ? 1 : 0), 8) + ' / 8';
    $('#top-total').textContent = state.totalGems;
  }

  function drawMarks() {
    var marks = document.querySelectorAll('.game-mark');
    state.path.forEach(function (p, i) {
      if (marks[i]) marks[i].innerHTML = (p === 'question') ? '?' : GEM_SVG;
    });
  }

  function draw() {
    updateTop();
    drawMarks();
    var heroEl = $('#game-path .game-hero');
    var tile = document.querySelector('.game-tile[data-i="' + Math.min(state.step, 7) + '"]');
    if (heroEl && tile) {
      heroEl.style.left = tile.offsetLeft + 'px';
      if (!reduced) {
        heroEl.classList.remove('game-hop');
        void heroEl.offsetWidth;
        heroEl.classList.add('game-hop');
      }
    }
  }

  function confetti() {
    var box = $('#game-confetti');
    var colors = ['#2EC4B6', '#FFE59E', '#B9C3F7', '#F7B4B4'];
    for (var i = 0; i < 40; i++) {
      var s = document.createElement('span');
      s.className = 'game-confetti';
      s.style.left = (50 + (Math.random() * 40 - 20)) + '%';
      s.style.background = colors[i % colors.length];
      s.style.animationDelay = (Math.random() * 0.6) + 's';
      box.appendChild(s);
    }
    setTimeout(function () { box.innerHTML = ''; }, 3000);
  }

  function endCard(line, showConfetti) {
    unlock();
    play('run_end');
    var card = document.createElement('div');
    card.className = 'game-endcard';
    var h = document.createElement('h2');
    h.textContent = state.finishedAll ? i18n.made_it_all : i18n.run_over;
    var p = document.createElement('p');
    p.textContent = line;
    var p2 = document.createElement('p');
    p2.textContent = i18n.your_rank + ': #' + state.rank + ' · ' +
      i18n.your_gems + ': ' + state.runGems;
    var b = document.createElement('button');
    b.className = 'btn big';
    b.id = 'game-again';
    b.textContent = i18n.play_again;
    b.addEventListener('click', startRun);
    card.appendChild(h); card.appendChild(p); card.appendChild(p2); card.appendChild(b);
    var msg = $('#game-msg');
    msg.innerHTML = '';
    msg.appendChild(card);
    if (showConfetti && !reduced) confetti();
    renderLeaderboard();
  }

  function resetDoors() {
    document.querySelectorAll('.game-door img').forEach(function (img) {
      img.src = '/static/game/sprites/door_closed.png';
    });
    $('#game-reveal').innerHTML = '';
  }

  function apply(s, outcome) {
    state.active = s.active; state.step = s.step; state.gems = s.gems;
    state.path = s.path; state.totalGems = s.total_gems;
    state.rank = s.rank; state.question = s.question;
    state.runGems = s.gems;
    updateTop();
    if (outcome === 'question') {
      playDoorAnimation(function () {
        play('question');
        draw();
        document.querySelectorAll('.game-door').forEach(function (b) { b.disabled = true; });
        state.busy = false;
        showQuestion(s.question);
      });
      return;
    }
    if (outcome === 'bomb') {
      playDoorAnimation(function () {
        $('#game-reveal').innerHTML = sprite('chest_mimic.png');
        var chest = $('#game-reveal').firstChild;
        if (chest && !reduced) chest.classList.add('game-shake');
        play('trap');
        state.active = false;
        endCard(i18n.found_bomb, false);
      });
      return;
    }
    if (outcome === 'wrong') {
      playDoorAnimation(function () {
        play('wrong');
        state.active = false;
        endCard(i18n.answered_wrong, false);
      });
      return;
    }
    if (outcome === 'gem' || outcome === 'answered') {
      if (outcome === 'answered') $('#game-msg').innerHTML = '';
      playDoorAnimation(function () {
        $('#game-reveal').innerHTML = sprite('chest_closed.png');
        setTimeout(function () {
          $('#game-reveal').innerHTML = sprite('chest_open.png');
          play(outcome === 'answered' ? 'correct' : 'gem');
          flyGem(function () {
            var c = $('#gem-count');
            c.classList.remove('game-bump');
            void c.offsetWidth;
            c.classList.add('game-bump');
            draw();
            state.finishedAll = !s.active && s.step >= s.max_steps;
            state.active = s.active;
            if (state.finishedAll) {
              endCard(i18n.run_finished, true);
            } else {
              resetDoors();
              unlock();
            }
          });
        }, reduced ? 0 : 350);
      });
      return;
    }
    // No outcome (state refresh / resume): normal redraw.
    state.finishedAll = false;
    if (s.question) {
      document.querySelectorAll('.game-door').forEach(function (b) { b.disabled = true; });
      state.busy = false;
      showQuestion(s.question);
      return;
    }
    if (!s.active) {
      var line = s.outcome === 'bomb' ? i18n.found_bomb
        : s.outcome === 'wrong' ? i18n.answered_wrong : i18n.run_finished;
      endCard(line, s.outcome === 'finished' && !reduced);
      return;
    }
    resetDoors();
    draw();
    unlock();
  }

  function flyGem(done) {
    if (reduced) { done(); return; }
    var fly = document.createElement('span');
    fly.className = 'game-fly';
    fly.innerHTML = GEM_SVG;
    $('#game-stage').appendChild(fly);
    var counter = $('#gem-count').getBoundingClientRect();
    var r = fly.getBoundingClientRect();
    setTimeout(function () {
      fly.style.transform = 'translate(' + (counter.left - r.left) + 'px,' +
        (counter.top - r.top) + 'px) scale(0.5)';
      fly.style.opacity = '0.2';
    }, 30);
    setTimeout(function () { fly.remove(); done(); }, 800);
  }

  function playDoorAnimation(done) {
    play('door_open');
    var frames = ['door_open_1.png', 'door_open_2.png', 'door_open_3.png'];
    var chosen = document.querySelector('.game-door[data-door="' +
      (state.lastDoor === 'right' ? 'right' : 'left') + '"] img');
    if (!chosen || reduced) { done(); return; }
    var i = 0;
    chosen.src = '/static/game/sprites/door_closed.png';
    var t = setInterval(function () {
      if (i >= frames.length) { clearInterval(t); done(); return; }
      chosen.src = '/static/game/sprites/' + frames[i++];
    }, 80);
  }

  function showQuestion(q) {
    $('#game-msg').innerHTML = '';
    $('#game-reveal').innerHTML = '';
    var card = document.createElement('div');
    card.className = 'game-card game-question-card';
    var p = document.createElement('p');
    p.className = 'question-text';
    p.textContent = q.text;
    var row = document.createElement('div');
    row.className = 'choice-row';
    [['a', q.a], ['b', q.b]].forEach(function (pair) {
      var b = document.createElement('button');
      b.className = 'btn choice';
      b.textContent = pair[1];
      b.addEventListener('click', function () { answer(pair[0]); });
      row.appendChild(b);
    });
    card.appendChild(p); card.appendChild(row);
    $('#game-msg').appendChild(card);
  }

  function answer(choice) {
    if (state.busy) return;
    lock();
    play('tap');
    post('/child/game/answer', { choice: choice }).then(function (s) {
      apply(s, s.outcome);
    }).catch(unlock);
  }

  function chooseDoor(door) {
    if (state.busy || !state.active || state.question) return;
    lock();
    state.lastDoor = door;
    play('tap');
    post('/child/game/door', { door: door }).then(function (s) {
      apply(s, s.outcome);
    }).catch(unlock);
  }

  function lock() {
    state.busy = true;
    document.querySelectorAll('.game-door').forEach(function (b) {
      b.disabled = true; b.setAttribute('aria-disabled', 'true');
    });
  }
  function unlock() {
    state.busy = false;
    if (state.active) {
      document.querySelectorAll('.game-door').forEach(function (b) {
        b.disabled = false; b.removeAttribute('aria-disabled');
      });
    }
  }

  function startRun() {
    if (state.busy) return;
    lock();
    play('tap');
    $('#game-msg').innerHTML = '';
    $('#game-reveal').innerHTML = '';
    $('#game-doors').classList.remove('game-hidden');
    state.path = [];
    buildPath();
    post('/child/game/start', {}).then(function (s) {
      state.path = [];
      apply(s, null);
    }).catch(unlock);
  }

  function renderLeaderboard() {
    fetch('/child/game/state', { headers: { 'Accept': 'application/json' },
                                credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (s) {
        var ol = $('#game-leaderboard');
        ol.innerHTML = '';
        var rows = (s.leaderboard || []);
        if (!rows.length) {
          var li = document.createElement('li');
          li.className = 'game-lb-note';
          li.textContent = i18n.be_first_explorer;
          ol.appendChild(li);
        } else {
          rows.forEach(function (c) {
            var li = document.createElement('li');
            if (c.you) li.className = 'game-lb-me';
            li.textContent = c.nickname + ' — ';
            var span = document.createElement('span');
            span.innerHTML = GEM_SVG;
            li.appendChild(span.firstChild);
            li.appendChild(document.createTextNode(' ' + c.gems));
            ol.appendChild(li);
          });
        }
        state.totalGems = s.total_gems; state.rank = s.rank;
        updateTop();
      }).catch(function () {});
  }

  function showStartScreen() {
    $('#game-stage').classList.add('game-hidden');
    $('#game-start').classList.remove('game-hidden');
  }
  function showGame() {
    $('#game-start').classList.add('game-hidden');
    $('#game-stage').classList.remove('game-hidden');
  }

  function init() {
    $('#gem-svg-top').innerHTML = GEM_SVG;
    $('#mute-btn').textContent = audio.muted ? i18n.unmute : i18n.mute;
    $('#mute-btn').addEventListener('click', function () {
      audio.muted = !audio.muted;
      localStorage.setItem('game_muted', audio.muted ? '1' : '0');
      $('#mute-btn').textContent = audio.muted ? i18n.unmute : i18n.mute;
      if (!audio.muted) play('tap');
    });

    var picker = $('#hero-picker');
    ['boy', 'girl'].forEach(function (h) {
      var b = document.createElement('button');
      b.className = 'btn game-hero-btn' + (hero === h ? ' game-hero-sel' : '');
      b.dataset.hero = h;
      b.setAttribute('aria-label', h);
      var holder = document.createElement('span');
      holder.innerHTML = sprite('hero_' + h + '.png');
      b.appendChild(holder.firstChild);
      b.addEventListener('click', function () {
        hero = h;
        localStorage.setItem('game_hero', h);
        picker.querySelectorAll('button').forEach(function (x) {
          x.classList.toggle('game-hero-sel', x.dataset.hero === h);
        });
        play('tap');
      });
      picker.appendChild(b);
    });
    $('#game-start-btn').textContent = i18n.start_adventure;
    $('#game-start-btn').addEventListener('click', function () {
      play('tap');
      showGame();
      startRun();
    });

    document.querySelectorAll('.game-door').forEach(function (b) {
      b.addEventListener('click', function () { chooseDoor(b.dataset.door); });
    });

    document.addEventListener('keydown', function (e) {
      if (!$('#game-start').classList.contains('game-hidden')) return;
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        var doors = document.querySelectorAll('.game-door:not([disabled])');
        if (!doors.length) return;
        var focus = document.activeElement;
        var idx = (focus && focus.classList.contains('game-door'))
          ? (focus.dataset.door === 'right' ? 1 : 0) : -1;
        var next = e.key === 'ArrowLeft' ? 0 : doors.length - 1;
        if (idx === 0 && e.key === 'ArrowRight') next = 1;
        if (idx === 1 && e.key === 'ArrowLeft') next = 0;
        doors[next === 0 ? 0 : doors.length - 1].focus();
        e.preventDefault();
      }
    });

    fetch('/child/game/state', { headers: { 'Accept': 'application/json' },
                                credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (s) {
        renderLeaderboard();
        if (s.active || s.question || s.outcome || s.step > 0) {
          showGame();
          buildPath();
          apply(s, null);
        } else {
          showStartScreen();
        }
      })
      .catch(function () { showStartScreen(); });
  }

  document.addEventListener('DOMContentLoaded', init);
})();
