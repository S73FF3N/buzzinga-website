/* Buzzinga – playing a quiz online, alone (gameFiles/services/play.py is the referee).
 *
 * The page asks the server for the current question (GET frage/), shows it, sends the answer
 * (POST antwort/) and shows what the server says: right or wrong, the solution, the points.
 * Solutions never reach the browser before the answer. Everything user-written goes in via
 * textContent, never as HTML.
 */
(function () {
  "use strict";

  const root = document.getElementById("play");
  if (!root) return;
  const stage = document.getElementById("play-stage");
  const progress = document.getElementById("play-progress");
  const scoreEl = document.getElementById("play-score");
  const timer = document.getElementById("play-timer");
  const timerBar = timer.querySelector(".bz-timer-bar");
  const csrf = root.querySelector("input[name=csrfmiddlewaretoken]").value;
  let countdown = null;
  let current = null;

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([key, value]) => {
      if (key === "text") node.textContent = value;
      else if (key === "class") node.className = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value);
    });
    (children || []).forEach((child) => child && node.appendChild(child));
    return node;
  }

  function show(...nodes) {
    stage.replaceChildren(...nodes.filter(Boolean));
  }

  function failure(message) {
    show(el("div", { class: "alert alert-warning" }, [
      el("p", { class: "mb-2", text: message || "Da ist etwas schiefgegangen." }),
      el("button", { class: "btn btn-outline-light btn-sm", type: "button", text: "Neu laden", onclick: () => location.reload() }),
    ]));
  }

  async function request(url, body) {
    const options = body === undefined ? {} : {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify(body),
    };
    const response = await fetch(url, { credentials: "same-origin", ...options });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "Der Server antwortet nicht.");
    return data;
  }

  function send(body) {
    return request(root.dataset.answerUrl, { element: current && current.element, ...body });
  }

  // --- clock -----------------------------------------------------------------------------------

  function startClock(q, onTimeout) {
    stopClock();
    if (q.seconds_left === null || q.seconds_left === undefined) { timer.hidden = true; return; }
    timer.hidden = false;
    const end = Date.now() + q.seconds_left * 1000;
    const tick = () => {
      const left = Math.max(0, end - Date.now());
      timerBar.style.width = (100 * left / (q.seconds * 1000)) + "%";
      timer.classList.toggle("is-low", left < 5000);
      if (left <= 0) { stopClock(); onTimeout(); }
    };
    tick();
    countdown = setInterval(tick, 200);
  }

  function stopClock() {
    if (countdown) clearInterval(countdown);
    countdown = null;
  }

  // --- flow ------------------------------------------------------------------------------------

  async function load() {
    let q;
    try {
      q = await request(root.dataset.questionUrl);
    } catch (error) {
      return failure(error.message);
    }
    if (q.done) { location.href = q.url; return; }
    current = q;
    progress.textContent = `${q.index} / ${q.count}`;
    scoreEl.textContent = `${q.score} Punkte`;
    ({ choice: renderChoice, image: renderChoice, list: renderList, sort: renderSort, hint: renderHint })[q.kind](q);
  }

  function nextButton(result) {
    const last = result.done;
    const button = el("button", {
      class: "btn btn-primary mt-3", type: "button", id: "play-next",
      text: last ? "Zum Ergebnis" : "Weiter",
      onclick: () => (last ? (location.href = result.url) : load()),
    });
    setTimeout(() => button.focus(), 0);
    return button;
  }

  function pointsLine(result) {
    scoreEl.textContent = `${result.score} Punkte`;
    return el("p", { class: "bz-points", text: `+${result.points} von ${current.max_points} Punkten` });
  }

  // --- Multiple Choice and Bilderquiz ----------------------------------------------------------

  function renderChoice(q) {
    let answered = false;
    const buttons = q.options.map((option, index) => el("button", {
      class: "bz-option", type: "button", text: option, "data-index": index,
      onclick: () => choose(index),
    }));
    const media = q.image ? el("figure", { class: "bz-play-image" }, [
      el("img", { src: q.image, alt: "Bild zur Frage" }),
      el("figcaption", { text: q.credit }),
    ]) : null;
    const feedback = el("div", { class: "bz-feedback" });
    show(media, el("h1", { class: "bz-prompt", text: q.prompt }),
         el("div", { class: "bz-options" }, buttons), feedback);

    async function choose(index) {
      if (answered) return;
      answered = true;
      stopClock();
      buttons.forEach((b) => (b.disabled = true));
      let result;
      try {
        result = await send({ choice: index });
      } catch (error) {
        return failure(error.message);
      }
      buttons.forEach((b, i) => {
        if (i === result.solution) b.classList.add("is-right");
        else if (i === result.chosen) b.classList.add("is-wrong");
      });
      const verdict = result.correct ? "Richtig!" : result.late ? "Zeit abgelaufen." : "Leider falsch.";
      feedback.replaceChildren(
        el("p", { class: "bz-verdict " + (result.correct ? "is-right" : "is-wrong"), text: verdict }),
        result.correct ? null : el("p", { text: `Richtig ist: ${result.solution_text}` }),
        pointsLine(result), nextButton(result));
    }

    startClock(q, () => choose(null));
    document.onkeydown = (event) => {
      const number = parseInt(event.key, 10);
      if (!answered && number >= 1 && number <= buttons.length) choose(number - 1);
    };
  }

  // --- 10 Hinweise ------------------------------------------------------------------------------

  function renderHint(q) {
    let answered = false;
    let busy = false;
    const hints = el("ol", { class: "bz-hints", "aria-label": "Hinweise" });
    const worth = el("span", { class: "bz-points m-0" });
    const more = el("button", { class: "btn btn-outline-light btn-sm", type: "button", id: "play-more", onclick: nextHint });
    const buttons = q.options.map((option, index) => el("button", {
      class: "bz-option", type: "button", text: option, onclick: () => choose(index),
    }));
    const feedback = el("div", { class: "bz-feedback" });

    function showHints(list, points) {
      const before = hints.children.length;
      hints.replaceChildren(...list.map((text, i) => el("li", { class: i >= before && before ? "is-new" : "", text })));
      worth.textContent = `Jetzt richtig: ${points} Punkte`;
      more.textContent = `Nächster Hinweis (${list.length}/${q.total_hints})`;
      more.disabled = list.length >= q.total_hints;
    }

    async function nextHint() {
      if (answered || busy) return;
      busy = true;
      try {
        const result = await send({ more: true });
        if (result.late) return choose(null);
        showHints(result.hints, result.points_now);
      } catch (error) {
        return failure(error.message);
      } finally {
        busy = false;
      }
    }

    async function choose(index) {
      if (answered) return;
      answered = true;
      stopClock();
      more.disabled = true;
      buttons.forEach((b) => (b.disabled = true));
      let result;
      try {
        result = await send({ choice: index });
      } catch (error) {
        return failure(error.message);
      }
      buttons.forEach((b, i) => {
        if (i === result.solution) b.classList.add("is-right");
        else if (i === result.chosen) b.classList.add("is-wrong");
      });
      worth.textContent = "";
      const verdict = result.correct ? `Richtig, nach ${result.shown} Hinweis${result.shown === 1 ? "" : "en"}!`
        : result.late ? "Zeit abgelaufen." : "Leider falsch.";
      feedback.replaceChildren(
        el("p", { class: "bz-verdict " + (result.correct ? "is-right" : "is-wrong"), text: verdict }),
        result.correct ? null : el("p", { text: `Gesucht war: ${result.solution_text}` }),
        result.hints.length > result.shown ? el("details", {}, [
          el("summary", { class: "small text-muted", text: "Alle Hinweise" }),
          el("ol", { class: "bz-hints small" }, result.hints.map((text) => el("li", { text }))),
        ]) : null,
        pointsLine(result), nextButton(result));
    }

    show(el("h1", { class: "bz-prompt", text: q.prompt }), hints,
         el("div", { class: "bz-hint-bar" }, [more, worth]),
         el("div", { class: "bz-options" }, buttons), feedback);
    showHints(q.hints, q.points_now);
    startClock(q, () => choose(null));
    document.onkeydown = (event) => {
      const number = parseInt(event.key, 10);
      if (!answered && number >= 1 && number <= buttons.length) choose(number - 1);
      if (!answered && (event.key === "h" || event.key === "H")) nextHint();
    };
  }

  // --- Wer weiß mehr? ---------------------------------------------------------------------------

  function renderList(q) {
    let finished = false;
    // One tile per possible answer, empty at first; every right answer fills the next free one
    // (in the order found, so a tile's place tells nothing about its answer).
    const tiles = Array.from({ length: q.total }, () => el("li", { class: "bz-tile" }));
    const found = el("ol", { class: "bz-tiles", "aria-label": `Lösungen, ${q.total} Felder` }, tiles);
    const count = el("p", { class: "bz-found-count" });
    const note = el("p", { class: "bz-note", role: "status" });
    const input = el("input", {
      class: "form-control form-control-lg", type: "text", autocomplete: "off", autocapitalize: "off",
      spellcheck: "false", placeholder: "Antwort eingeben und Enter", "aria-label": "Antwort", id: "play-guess",
    });
    const form = el("form", { class: "bz-guess", onsubmit: guess }, [
      input, el("button", { class: "btn btn-primary", type: "submit", text: "OK" }),
    ]);
    const stop = el("button", { class: "btn btn-outline-light btn-sm mt-2", type: "button", text: "Fertig – auflösen", onclick: finish });
    const feedback = el("div", { class: "bz-feedback" });

    function update(list, missed) {
      list.forEach((answer, i) => {
        if (tiles[i].textContent !== answer) {
          tiles[i].textContent = answer;
          tiles[i].className = "bz-tile is-found is-new";
        }
      });
      (missed || []).forEach((answer, i) => {
        const tile = tiles[list.length + i];
        if (tile) { tile.textContent = answer; tile.className = "bz-tile is-missed"; }
      });
      count.textContent = `${list.length} von ${q.total} gefunden`;
    }

    async function guess(event) {
      event.preventDefault();
      const text = input.value.trim();
      if (!text || finished) return;
      input.value = "";
      let result;
      try {
        result = await send({ guess: text });
      } catch (error) {
        return failure(error.message);
      }
      if (result.late) return finish();
      update(result.found);
      note.className = "bz-note " + (result.match && !result.already ? "is-right" : "is-wrong");
      note.textContent = result.match ? (result.already ? `„${result.match}“ hast du schon.` : `✓ ${result.match}`) : `„${text}“ ist nicht dabei.`;
      if (result.found.length === q.total) finish();
    }

    async function finish() {
      if (finished) return;
      finished = true;
      stopClock();
      input.disabled = true;
      stop.disabled = true;
      let result;
      try {
        result = await send({ finish: true });
      } catch (error) {
        return failure(error.message);
      }
      update(result.found, result.missed);
      feedback.replaceChildren(
        result.missed.length ? el("p", { class: "mb-1 text-muted", text: `${result.missed.length} nicht gefunden (grau).` })
          : el("p", { class: "bz-verdict is-right", text: "Alle gefunden!" }),
        pointsLine(result), nextButton(result));
    }

    show(el("h1", { class: "bz-prompt", text: q.prompt }), form, note, count, found, stop, feedback);
    update(q.found);
    input.focus();
    document.onkeydown = null;
    startClock(q, finish);
  }

  // --- Sortieren --------------------------------------------------------------------------------

  function renderSort(q) {
    let done = false;
    const list = el("ol", { class: "bz-sort", "aria-label": "Reihenfolge" });

    function move(item, step) {
      const items = [...list.children];
      const index = items.indexOf(item);
      const target = index + step;
      if (done || target < 0 || target >= items.length) return;
      if (step < 0) list.insertBefore(item, items[target]);
      else list.insertBefore(item, items[target].nextSibling);
      item.querySelector(step < 0 ? ".bz-up" : ".bz-down").focus();
    }

    q.items.forEach((item) => {
      const li = el("li", { class: "bz-sort-item" + (item.reference ? " is-reference" : ""), "data-key": item.key }, [
        el("span", { class: "bz-handle", "aria-hidden": "true", text: "⠿" }),
        el("span", { class: "bz-sort-name", text: item.name }),
        item.value ? el("span", { class: "bz-sort-value", text: item.value }) : null,
        el("span", { class: "bz-sort-buttons" }, [
          el("button", { class: "btn btn-outline-light btn-sm bz-up", type: "button", "aria-label": `${item.name} nach oben`, text: "↑", onclick: () => move(li, -1) }),
          el("button", { class: "btn btn-outline-light btn-sm bz-down", type: "button", "aria-label": `${item.name} nach unten`, text: "↓", onclick: () => move(li, 1) }),
        ]),
      ]);
      enableDrag(li);
      list.appendChild(li);
    });

    function enableDrag(li) {
      // Listeners on the document, not the handle: moving the item in the DOM would lose a pointer capture.
      li.querySelector(".bz-handle").addEventListener("pointerdown", (event) => {
        if (done) return;
        event.preventDefault();
        li.classList.add("is-dragging");
        const onMove = (e) => {
          const others = [...list.children].filter((other) => other !== li);
          const below = others.find((other) => {
            const box = other.getBoundingClientRect();
            return e.clientY < box.top + box.height / 2;
          });
          if (below !== li.nextSibling || !below) list.insertBefore(li, below || null);
        };
        const onUp = () => {
          li.classList.remove("is-dragging");
          document.removeEventListener("pointermove", onMove);
          document.removeEventListener("pointerup", onUp);
          document.removeEventListener("pointercancel", onUp);
        };
        document.addEventListener("pointermove", onMove);
        document.addEventListener("pointerup", onUp);
        document.addEventListener("pointercancel", onUp);
      });
    }

    const feedback = el("div", { class: "bz-feedback" });
    const check = el("button", { class: "btn btn-primary mt-3", type: "button", text: "Prüfen", id: "play-check", onclick: submit });

    async function submit() {
      if (done) return;
      done = true;
      check.disabled = true;
      const order = [...list.children].map((li) => li.dataset.key);
      let result;
      try {
        result = await send({ order });
      } catch (error) {
        return failure(error.message);
      }
      [...list.children].forEach((li, i) => li.classList.add(result.placed[i] ? "is-right" : "is-wrong"));
      list.classList.add("is-checked");
      check.hidden = true;
      feedback.replaceChildren(
        el("p", { class: "mb-1", text: `${result.right} von ${result.pairs} Paaren in der richtigen Reihenfolge. Richtig wäre:` }),
        el("ol", { class: "bz-sort is-solution" }, result.solution.map((item) => el("li", { class: "bz-sort-item" + (item.reference ? " is-reference" : "") }, [
          el("span", { class: "bz-sort-name", text: item.name }), el("span", { class: "bz-sort-value", text: item.value }),
        ]))),
        pointsLine(result), nextButton(result));
    }

    show(el("h1", { class: "bz-prompt", text: q.prompt }),
         el("p", { class: "bz-sort-label", text: `▲ ${q.top_label}` }), list,
         el("p", { class: "bz-sort-label", text: `▼ ${q.bottom_label}` }), check, feedback);
    document.onkeydown = null;
    startClock(q, submit);
  }

  load();
})();
