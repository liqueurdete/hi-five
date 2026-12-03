/* Superpower Adventure: 10 two-choice questions, mascot Harimau Hi-Five, optional
   Web Speech API read-aloud, back button, result posts to /child/adventure/finish. */
(function () {
  var el = document.getElementById('adventure');
  if (!el) return;
  var data = JSON.parse(document.getElementById('adventure-data').textContent);
  var lang = el.dataset.lang;
  var saved = (el.dataset.sp || '').toLowerCase();
  var en = lang === 'en';
  var q = function (key) {
    var qs = { start: en ? 'Start adventure' : 'Mula pengembaraan',
      read: en ? 'Read aloud' : 'Baca kuat',
      back: en ? 'Back' : 'Kembali',
      next: en ? 'Next' : 'Seterusnya',
      step: en ? 'Question' : 'Soalan',
      of: en ? 'of' : 'daripada',
      result: en ? data.result_en : data.result_ms,
      saved: en ? 'Saved on your profile.' : 'Disimpan dalam profil anda.',
      again: en ? 'Try again' : 'Cuba lagi',
      foryou: en ? 'For You' : 'Untuk Anda',
      desc_prefix: en ? 'Your superpower is:' : 'Kuasa super anda ialah:' };
    return qs[key];
  };
  var NAMES = { builder: en ? 'Builder' : 'Pembina', explorer: en ? 'Explorer' : 'Peneroka',
    creator: en ? 'Creator' : 'Pencipta', helper: en ? 'Helper' : 'Penolong',
    leader: en ? 'Leader' : 'Pemimpin', organiser: en ? 'Organiser' : 'Pengatur' };
  var DESCS = {
    builder: en ? 'You love making and fixing things!' : 'Anda suka membuat dan membaiki barang!',
    explorer: en ? 'You love discovering new places and ideas!' : 'Anda suka menemui tempat dan idea baharu!',
    creator: en ? 'You love art, stories and new ideas!' : 'Anda suka seni, cerita dan idea baharu!',
    helper: en ? 'You love helping people around you!' : 'Anda suka membantu orang di sekeliling anda!',
    leader: en ? 'You love bringing friends together!' : 'Anda suka mengumpulkan kawan-kawan!',
    organiser: en ? 'You love planning and keeping things tidy!' : 'Anda suka merancang dan menjaga kerapian!' };
  var questions = data.questions;
  var score = { builder: 0, explorer: 0, creator: 0, helper: 0, leader: 0, organiser: 0 };
  var answers = [];  // chosen superpower per question, for the back button
  var idx = 0;
  var $ = function (id) { return document.getElementById(id); };
  var lineEl = $('mascot-line'), progressEl = $('progress'), qBox = $('question-box');
  var aBtn = $('choice-a'), bBtn = $('choice-b'), backBtn = $('back-btn');
  var startBtn = $('start-btn'), speakBtn = $('speak-btn'), resultBox = $('result-box');

  function say(text) {
    lineEl.textContent = text;
    if (speakBtn.hidden) return;
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      var u = new SpeechSynthesisUtterance(text);
      u.lang = en ? 'en-MY' : 'ms-MY';
      window.speechSynthesis.speak(u);
    }
  }

  function showQuestion() {
    var item = questions[idx];
    qBox.hidden = false;
    resultBox.hidden = true;
    backBtn.hidden = idx === 0;
    progressEl.textContent = q('step') + ' ' + (idx + 1) + ' ' + q('of') + ' ' + questions.length;
    say(en ? item.en : item.ms);
    aBtn.textContent = en ? item.a_en : item.a_ms;
    bBtn.textContent = en ? item.b_en : item.b_ms;
    aBtn.dataset.sp = item.a;
    bBtn.dataset.sp = item.b;
  }

  function choose(sp) {
    answers[idx] = sp;
    idx++;
    if (idx < questions.length) {
      showQuestion();
    } else {
      finish();
    }
  }

  function winner() {
    var best = 'builder', bestN = -1;
    for (var k in score) {
      if (score[k] > bestN) { bestN = score[k]; best = k; }
    }
    return best;
  }

  function finish() {
    var sp = winner();
    qBox.hidden = true;
    backBtn.hidden = true;
    speakBtn.hidden = true;
    progressEl.textContent = '';
    resultBox.hidden = false;
    $('result-name').textContent = '🏅 ' + NAMES[sp];
    $('result-desc').textContent = DESCS[sp];
    say(q('desc_prefix') + ' ' + NAMES[sp] + '. ' + DESCS[sp]);
    var form = new FormData();
    form.append('superpower', sp);
    fetch('/child/adventure/finish', { method: 'POST', body: form, credentials: 'same-origin' });
  }

  function showIntro() {
    idx = 0;
    answers = [];
    score = { builder: 0, explorer: 0, creator: 0, helper: 0, leader: 0, organiser: 0 };
    qBox.hidden = true;
    resultBox.hidden = true;
    backBtn.hidden = true;
    startBtn.hidden = false;
    speakBtn.hidden = false;
    progressEl.textContent = '';
    say(en ? data.intro_en : data.intro_ms);
  }

  startBtn.addEventListener('click', function () {
    startBtn.hidden = true;
    speakBtn.hidden = false;
    showQuestion();
  });
  speakBtn.addEventListener('click', function () {
    if ('speechSynthesis' in window) say(lineEl.textContent);
  });
  aBtn.addEventListener('click', function () { choose(aBtn.dataset.sp); });
  bBtn.addEventListener('click', function () { choose(bBtn.dataset.sp); });
  backBtn.addEventListener('click', function () {
    if (idx === 0) return;
    idx--;
    var prev = answers[idx];
    if (prev) score[prev] = Math.max(0, score[prev] - 1);
    answers[idx] = undefined;
    showQuestion();
  });

  if (saved) {
    qBox.hidden = true;
    startBtn.hidden = true;
    backBtn.hidden = true;
    speakBtn.hidden = false;
    resultBox.hidden = false;
    $('result-name').textContent = '🏅 ' + NAMES[saved];
    $('result-desc').textContent = DESCS[saved];
    var again = document.createElement('button');
    again.className = 'btn';
    again.textContent = q('again');
    again.addEventListener('click', showIntro);
    resultBox.insertBefore(again, resultBox.lastChild);
    say(q('desc_prefix') + ' ' + NAMES[saved] + '. ' + DESCS[saved]);
  } else {
    showIntro();
  }
})();
