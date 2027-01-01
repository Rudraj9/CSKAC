/* Menu, notices, events, study materials, gallery, faculty and forms for the department website. No libraries needed. */
(function () {
  'use strict';

  var DEPT_EMAIL = 'hod.cs.kac@gmail.com';

  function mailto(subject, body) {
    return 'mailto:' + DEPT_EMAIL + '?subject=' + encodeURIComponent(subject) +
      '&body=' + encodeURIComponent(body);
  }

  document.querySelectorAll('.year').forEach(function (y) { y.textContent = new Date().getFullYear(); });

  // Phone menu: opens below the header. A link, the dark area or Escape closes it.
  var menuBtn = document.querySelector('.menu-btn');
  var nav = document.querySelector('.nav');
  if (menuBtn && nav) {
    var page = document.documentElement;
    var showMenu = function (open) {
      page.style.setProperty('--bar', document.querySelector('.mast').offsetHeight + 'px');
      page.classList.toggle('menu-open', open);
      menuBtn.setAttribute('aria-expanded', String(open));
    };
    menuBtn.addEventListener('click', function () { showMenu(!page.classList.contains('menu-open')); });
    nav.addEventListener('click', function (e) { if (e.target === nav || e.target.closest('a')) showMenu(false); });
    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape' || !page.classList.contains('menu-open')) return;
      showMenu(false);
      menuBtn.focus();
    });
  }

  // On a phone, the semester list starts with only the first semester open.
  var semesterCards = document.querySelectorAll('.sem');
  if (semesterCards.length && window.matchMedia('(max-width: 560px)').matches) {
    semesterCards.forEach(function (card, i) { card.open = !i; });
    var linked = document.getElementById(location.hash.slice(1));
    if (linked) linked.scrollIntoView({ behavior: 'instant' });   // the page is shorter now
  }

  // ---------- Notices, events, study materials, photos and faculty from data/content.js ----------
  var site = window.SITE || { notices: [], events: [], materials: [], sections: [], albums: [] };
  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
    'August', 'September', 'October', 'November', 'December'];

  // el('p', {className: 'x'}, 'text', child, ...): text is always added as text, never as HTML.
  function el(tag, props) {
    var node = Object.assign(document.createElement(tag), props || {});
    for (var i = 2; i < arguments.length; i++) if (arguments[i]) node.append(arguments[i]);
    return node;
  }
  function niceDate(item) {
    if (item.label || !item.date) return item.label || '';
    var d = item.date.split('-');
    return Number(d[2]) + ' ' + MONTHS[d[1] - 1] + ' ' + d[0];
  }
  function when(item) {
    return item.label ? el('span', { className: 'when' }, item.label) : el('time', { dateTime: item.date }, niceDate(item));
  }
  function newestFirst(list) {
    return list.slice().sort(function (a, b) { return (b.date || '').localeCompare(a.date || ''); });
  }
  function picture(photo, small) {
    return el('img', { src: small && photo.thumb || photo.src, alt: photo.alt || '', loading: 'lazy', width: photo.w, height: photo.h });
  }
  function paragraphs(text) {
    var box = document.createDocumentFragment();
    (text || '').split(/\n+/).forEach(function (line) { if (line.trim()) box.append(el('p', null, line)); });
    return box;
  }

  var notices = newestFirst(site.notices).sort(function (a, b) { return Boolean(b.important) - Boolean(a.important); });
  document.querySelectorAll('[data-notices]').forEach(function (list) {
    notices.slice(0, Number(list.dataset.notices) || notices.length).forEach(function (n) {
      var links = el('p', { className: 'files' });
      if (n.file) links.append(el('a', { href: n.file, target: '_blank' }, /\.pdf$/.test(n.file) ? 'Open the PDF' : 'Open the picture'));
      if (n.link) links.append(el('a', { href: n.link }, 'More information'));
      list.append(el('li', null, when(n), el('div', null,
        el('h3', null, n.title, n.important ? el('span', { className: 'tag' }, 'Important') : null),
        paragraphs(n.text), links.childNodes.length ? links : null)));
    });
    if (!notices.length) list.replaceWith(el('p', null, 'There are no department notices at the moment.'));
  });
  var homeNotices = document.getElementById('home-notices');
  if (homeNotices) homeNotices.hidden = !notices.length;

  var events = newestFirst(site.events);
  var homeEvents = document.getElementById('home-events');
  if (homeEvents) {
    var lead = events.filter(function (e) { return e.photo; })[0];
    if (lead) {
      homeEvents.append(el('article', { className: 'news-lead' }, picture(lead.photo),
        el('h3', null, lead.title), el('p', null, when(lead)), paragraphs(lead.text)));
    }
    var recent = el('ul', { className: 'events' });
    events.filter(function (e) { return e !== lead; }).slice(0, 4).forEach(function (e) {
      recent.append(el('li', null, when(e), el('div', null, el('h3', null, e.title), paragraphs(e.text))));
    });
    homeEvents.append(recent);
  }
  var allEvents = document.getElementById('all-events');
  if (allEvents) {
    events.forEach(function (e) {
      allEvents.append(el('li', { className: e.photo ? 'with-photo' : '' }, el('div', null, when(e)),
        el('div', null, el('h3', null, e.title), paragraphs(e.text)), e.photo ? picture(e.photo, true) : null));
    });
  }

  // Photo viewer: steps through the photos of one album.
  var viewer = document.querySelector('dialog.viewer');
  var openAlbum = function () { return false; };
  if (viewer && viewer.showModal) {
    var album, current;
    var show = function (i) {
      var n = album.photos.length;
      current = (i + n) % n;
      viewer.querySelector('img').src = album.photos[current].src;
      viewer.querySelector('img').alt = album.photos[current].alt || '';
      viewer.querySelector('p').textContent = album.title + (n > 1 ? ' (' + (current + 1) + '\u00a0of\u00a0' + n + ')' : '');
      viewer.querySelector('[data-prev]').hidden = viewer.querySelector('[data-next]').hidden = n < 2;
    };
    openAlbum = function (a) { album = a; show(0); viewer.showModal(); return true; };
    viewer.querySelector('[data-close]').addEventListener('click', function () { viewer.close(); });
    viewer.querySelector('[data-prev]').addEventListener('click', function () { show(current - 1); });
    viewer.querySelector('[data-next]').addEventListener('click', function () { show(current + 1); });
    viewer.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft') show(current - 1);
      if (e.key === 'ArrowRight') show(current + 1);
    });
    var touch = null;   // where one finger went down; two fingers are zooming
    viewer.addEventListener('touchstart', function (e) { touch = e.touches.length === 1 ? e.touches[0] : null; }, { passive: true });
    viewer.addEventListener('touchend', function (e) {
      if (!touch || window.visualViewport && window.visualViewport.scale > 1.05) return;
      var x = e.changedTouches[0].clientX - touch.clientX, y = e.changedTouches[0].clientY - touch.clientY;
      touch = null;
      if (Math.abs(x) > 50 && Math.abs(x) > Math.abs(y)) show(current + (x < 0 ? 1 : -1));
    });
  }

  // Puts sections ({id, name, body}) in box, with buttons to show one at a time. The choice is kept in the
  // address, so a link can open one section. A section without an id has no button and always shows.
  function showSections(box, label, sections) {
    var bar = el('div', { className: 'filters' });
    bar.setAttribute('role', 'group');
    bar.setAttribute('aria-label', label);
    box.append(bar);
    var choices = sections.filter(function (s) { return s.id; });
    bar.hidden = choices.length < 2;

    var choose = function (id) {
      if (!choices.some(function (s) { return s.id === id; })) id = '';
      bar.querySelectorAll('button').forEach(function (b) {
        b.setAttribute('aria-pressed', String(b.value === id));
        if (b.value === id) bar.scrollLeft = b.offsetLeft - (bar.clientWidth - b.offsetWidth) / 2;   // one long row on phones
      });
      box.querySelectorAll('section').forEach(function (s) { s.hidden = Boolean(id && s.dataset.id && s.dataset.id !== id); });
    };
    [{ id: '', name: 'All' }].concat(choices).forEach(function (s) {
      var b = el('button', { type: 'button', value: s.id }, s.name);
      b.addEventListener('click', function () {
        choose(s.id);
        history.replaceState(null, '', s.id ? '#' + s.id : location.pathname + location.search);
      });
      bar.append(b);
    });
    sections.forEach(function (s) {
      var part = el('section', null, el('h2', null, s.name), s.body);
      part.dataset.id = s.id;
      box.append(part);
    });
    choose(location.hash.slice(1));
    window.addEventListener('hashchange', function () { choose(location.hash.slice(1)); });
  }

  // Gallery: one section for each kind of event. Sections without photos stay hidden.
  var gallery = document.getElementById('gallery');
  if (gallery) {
    showSections(gallery, 'Show photos of', site.sections.map(function (s) {
      var list = el('ul', { className: 'photos' });
      newestFirst(site.albums.filter(function (a) { return a.section === s.id && a.photos.length; })).forEach(function (a) {
        var n = a.photos.length;
        var link = el('a', { href: a.photos[0].src }, picture(a.photos[0], true), el('b', null, a.title),
          el('span', null, [niceDate(a), n > 1 ? n + ' photos' : ''].filter(Boolean).join(', ')));
        link.addEventListener('click', function (e) { if (openAlbum(a)) e.preventDefault(); });
        list.append(el('li', null, link));
      });
      return { id: s.id, name: s.name, body: list };
    }).filter(function (s) { return s.body.children.length; }));
  }

  // Study materials: one section for each semester. The server has already put them in order.
  function groupBy(list, key) {
    var groups = [];
    list.forEach(function (item) {
      var group = groups.filter(function (g) { return g.key === item[key]; })[0];
      if (!group) groups.push(group = { key: item[key], items: [] });
      group.items.push(item);
    });
    return groups;
  }
  function fileNote(m) {
    if (!m.file) return 'Opens ' + m.link.split('/')[2];
    return (/\.pdf$/.test(m.file) ? 'PDF, ' : 'Picture, ') +
      (m.size < 1e6 ? Math.ceil(m.size / 1e3) + ' KB' : (m.size / 1e6).toFixed(1) + ' MB');
  }
  var materials = document.getElementById('materials');
  if (materials) {
    var semesters = groupBy(site.materials || [], 'semester').map(function (s) {
      var body = el('div');
      groupBy(s.items, 'kind').forEach(function (k) {
        var list = el('ul', { className: 'links' });
        k.items.forEach(function (m) {
          var name = (m.subject ? m.subject + ': ' : '') + m.title + (m.year ? ', ' + m.year : '');
          list.append(el('li', null, el('a', { href: m.file || m.link, target: '_blank' }, name, el('span', null, fileNote(m)))));
        });
        body.append(el('h3', null, k.key), list);
      });
      return { id: s.key ? 'semester-' + s.key : '', name: s.key ? 'Semester ' + s.key : 'For all semesters', body: body };
    });
    if (semesters.length) showSections(materials, 'Show materials for', semesters);
    else materials.append(el('p', null, 'No study materials have been added yet. You can open the ',
      el('a', { href: 'cs-syllabus-2025-28.pdf' }, 'syllabus (PDF)'), ' for now.'));
  }

  // Faculty: each part of the page shows one group. Parts without people stay hidden.
  document.querySelectorAll('[data-faculty]').forEach(function (part) {
    var group = part.dataset.faculty, isHead = group === 'head';
    var people = (site.faculty || []).filter(function (p) { return p.group === group; });
    var photos = people.some(function (p) { return p.photo; });
    part.hidden = !people.length;
    if (people.length) part.closest('section').hidden = false;

    var portrait = function (p) {
      if (p.photo) return Object.assign(picture(p.photo, true), { className: 'portrait' });
      if (!photos) return null;
      var words = p.name.replace(/^(\S+\.\s*)+/, '').split(/\s+/);   // without Mr., Mrs. or Dr.
      var initials = el('span', { className: 'portrait initials' }, words[0].charAt(0) + (words.length > 1 ? words.pop().charAt(0) : ''));
      initials.setAttribute('aria-hidden', 'true');
      return initials;
    };
    var contacts = function (p) {
      var box = el('div', { className: 'contact-lines' }), at = p.email.indexOf('@');
      if (p.email) box.append(el('p', null, el('a', { href: 'mailto:' + p.email }, p.email.slice(0, at), el('wbr'), p.email.slice(at))));
      if (p.phone) box.append(el('p', null, el('a', { href: 'tel:+91' + p.phone.replace(/\D/g, '').slice(-10) }, p.phone)));
      if (p.link && !isHead) box.append(el('p', null, el('a', { href: p.link }, 'Personal website')));
      return box.childNodes.length ? box : null;
    };
    var qualification = function (p) { return p.qualification ? el('p', { className: 'muted' }, p.qualification) : null; };

    if (isHead) {
      people.forEach(function (p) {
        part.append(el('div', { className: photos ? 'head-of who' : '' }, portrait(p), el('div', null, el('h2', null, p.name),
          el('p', { className: 'lead' }, p.role), qualification(p), contacts(p), el('div', { className: 'more-links' },
            p.link ? el('p', null, el('a', { className: 'go', href: p.link }, 'Personal website')) : null,
            el('p', null, el('a', { className: 'go', href: 'about.html#hod-message' }, 'Read the HOD’s message'))))));
      });
      return;
    }
    var list = el('ul', { className: 'people' + (photos ? '' : ' plain') });
    people.forEach(function (p) {
      list.append(el('li', null, portrait(p), el('h3', null, p.name), el('p', null, p.role), qualification(p), contacts(p)));
    });
    part.append(list);
  });

  // Contact form: opens the visitor's own email app with the message filled in.
  var contact = document.getElementById('contact-form');
  if (contact) {
    contact.addEventListener('submit', function (e) {
      e.preventDefault();
      var d = new FormData(contact);
      window.location.href = mailto(d.get('subject'),
        d.get('message') + '\n\n' + d.get('name') + '\n' + (d.get('phone') || ''));
    });
  }

  // Alumni registration: saved by server.py. Where the site runs without it, such as Netlify, it becomes an email.
  var alumni = document.getElementById('alumni-form');
  if (alumni) {
    var msg = document.getElementById('alumni-msg');
    var submit = alumni.querySelector('button[type=submit]');
    var company = document.getElementById('company');
    var byEmail = !document.documentElement.classList.contains('server');
    if (byEmail) {
      submit.textContent = 'Send by email';
      document.getElementById('alumni-note').textContent =
        'This prepares an email to the department with your details. You send it from your own email app.';
    }
    var asEmail = function (data) {
      var lines = [];
      data.forEach(function (v, k) { if (v) lines.push(k.replace(/_/g, ' ') + ': ' + v); });
      return mailto('Alumni registration', lines.join('\n'));
    };

    // Add new years to the list automatically.
    var years = document.getElementById('year');
    for (var y = Number(years.options[1].value) + 1; y <= new Date().getFullYear(); y++) {
      years.insertBefore(el('option', null, String(y)), years.options[1]);
    }

    alumni.addEventListener('change', function (e) {
      if (e.target.name !== 'status') return;
      company.disabled = e.target.value === 'Higher studies';
      if (company.disabled) company.value = '';
    });

    var report = function (text, bad, link) {
      msg.hidden = false;
      msg.className = 'full msg' + (bad ? ' bad' : '');
      msg.textContent = text;
      if (link) msg.append(' ', el('a', { href: link }, 'Send your details by email instead'), '.');
      msg.focus();
    };

    alumni.addEventListener('submit', function (e) {
      e.preventDefault();
      var data = new URLSearchParams(new FormData(alumni));
      if (byEmail) {
        window.location.href = asEmail(data);
        report('Your email app should open now with your details. Press Send there. If nothing opens, write to ' + DEPT_EMAIL + '.');
        return;
      }
      submit.disabled = true;
      submit.textContent = 'Submitting…';
      fetch(alumni.getAttribute('action'), { method: 'POST', body: data })
        .then(function (r) { return r.json(); })
        .then(function (answer) {
          if (answer.ok) {
            alumni.reset();
            company.disabled = false;
            report('Thank you. Your registration has been saved.');
          } else if (answer.message) {
            report(answer.message, true);
          } else {
            throw new Error('Not saved');
          }
        })
        .catch(function () {
          report('Your registration could not be saved just now. Your answers are still in the form.', true, asEmail(data));
        })
        .then(function () {
          submit.disabled = false;
          submit.textContent = 'Submit registration';
        });
    });
  }
})();
