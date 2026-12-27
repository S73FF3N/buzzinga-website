/* Buzzinga – Live-Quiz at a Quizabend (quizliga/services/live.py is the referee).
 *
 * Two pages use this script: the quizmaster's (data-master="1": all answers, the buttons and keys to
 * enter what the teams say) and the screen for the room (no solutions before the end of a round).
 * Both ask the server for the state (GET stand/) and draw it; the screen asks again every second.
 * The quizmaster's actions go to POST aktion/, the answer is the new state.
 * Everything user-written goes in via textContent, never as HTML.
 */
(function () {
  "use strict";

  const root = document.getElementById("live");
  if (!root) return;
  const master = root.dataset.master === "1";
  const stateUrl = root.dataset.stateUrl;
  const actionUrl = root.dataset.actionUrl;
  const csrf = root.querySelector("input[name=csrfmiddlewaretoken]").value;
  const board = document.getElementById("live-board");
  const teamsEl = document.getElementById("live-teams");
  const progress = document.getElementById("live-progress");
  const targetEl = document.getElementById("live-target");
  const messageEl = document.getElementById("live-message");
  const controls = document.getElementById("live-controls");
  const POLL_MS = master ? 5000 : 1000;

  let state = null;
  let deadline = null;      // ms timestamp the current turn's clock runs out
  let selected = null;      // Sortieren: element the quizmaster picked
  let typed = "";           // number typed on the keyboard
  let busy = false;
  let seenFound = null;     // Wer weiß mehr?: answers already shown, to animate the new ones
  let seenRound = null;
  let error = "";

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(([key, value]) => {
      if (value === undefined || value === null || value === false) return;
      if (key === "text") node.textContent = value;
      else if (key === "class") node.className = value;
      else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? "" : value);
    });
    (children || []).forEach((child) => child && node.appendChild(child));
    return node;
  }

  function button(label, action, extra, cls) {
    return el("button", {
      type: "button", class: cls || "btn btn-primary", text: label,
      onclick: () => send(Object.assign({ action: action }, extra || {})),
      "data-action": action,
    });
  }

  // --- Server ------------------------------------------------------------------------------------

  function load() {
    return fetch(stateUrl, { headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then((r) => (r.ok ? r.json() : Promise.reject(r)))
      .then(receive)
      .catch(() => {});
  }

  function send(payload) {
    if (busy || !master) return;
    busy = true;
    error = "";
    fetch(actionUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf, Accept: "application/json" },
      body: JSON.stringify(payload),
    })
      .then((r) => r.json().then((data) => ({ ok: r.ok, data: data })))
      .then(({ ok, data }) => {
        if (!ok) {
          error = data.error || "Das ging nicht.";
          if (data.state) receive(data.state, true);
          else render();
          return;
        }
        selected = null;
        typed = "";
        receive(data, true);
      })
      .catch(() => { error = "Keine Verbindung. Versuch es noch einmal."; render(); })
      .finally(() => { busy = false; });
  }

  function receive(data, force) {
    if (!force && state && data.version === state.version) return;
    const turnChanged = !state || data.version !== state.version;
    state = data;
    if (turnChanged) deadline = data.turn_left === null ? null : Date.now() + data.turn_left * 1000;
    render();
  }

  // --- Drawing -----------------------------------------------------------------------------------

  function render() {
    if (!state) return;
    const s = state;
    if (s.phase === "between") progress.textContent = `${s.rounds} Runden`;
    else if (s.phase === "game_over") progress.textContent = `${s.round} von ${s.rounds} Runden gespielt`;
    else progress.textContent = `Runde ${s.round + 1} von ${s.rounds}`;
    targetEl.textContent = `${s.target} ${s.target === 1 ? "Punkt" : "Punkte"} zum Sieg`;
    root.dataset.phase = s.phase;
    root.dataset.kind = s.kind;
    renderTeams();
    renderBoard();
    const text = error || s.message || "";
    messageEl.textContent = text;
    messageEl.className = "bz-live-message" + (error || s.tone === "wrong" ? " is-wrong" : s.tone === "right" ? " is-right" : "");
    if (master) renderControls();
    tick();
    fitScreen();
  }

  // --- Screen: everything fits, nothing scrolls --------------------------------------------------
  // The board and the team list are scaled (CSS transform) to the largest size at which their whole
  // content fits into their box: smaller for long lists, larger on a big screen.

  const MAX_SCALE = 2;

  function fit(box, inner) {
    if (!box || !inner) return;
    const style = getComputedStyle(box);
    const width = box.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    const height = box.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
    if (width <= 0 || height <= 0) return;
    const fits = (scale) => {
      inner.style.width = `${width / scale}px`;
      return inner.scrollHeight * scale <= height + 0.5;
    };
    let low = 0.15;
    let high = MAX_SCALE;
    if (fits(high)) low = high;
    else {
      for (let i = 0; i < 14; i += 1) {
        const mid = (low + high) / 2;
        if (fits(mid)) low = mid;
        else high = mid;
      }
    }
    inner.style.width = `${width / low}px`;
    inner.style.transform = `scale(${low})`;
  }

  function fitScreen() {
    if (master) return;
    fit(document.getElementById("live-board-box"), board);
    fit(document.getElementById("live-side-box"), document.getElementById("live-side"));
  }

  function membersOf(team) {
    if (!team.members || !team.members.length) return null;
    return el("span", { class: "bz-live-team-members", text: team.members.join(", ") });
  }

  function renderTeams() {
    const s = state;
    const best = Math.max(...s.teams.map((t) => t.score));
    teamsEl.replaceChildren(...s.teams.map((team, i) => {
      const classes = ["bz-live-team"];
      if (s.turn === i) classes.push("is-turn");
      if (!team.active && ["turn", "round_over"].includes(s.phase)) classes.push("is-out");
      if (s.phase === "round_over" && s.round_winners.includes(i)) classes.push("is-point");
      if (s.phase === "game_over" && s.winners && s.winners.includes(i)) classes.push("is-winner");
      return el("li", { class: classes.join(" "), "data-team": i }, [
        el("span", { class: "bz-live-team-info" }, [
          el("span", { class: "bz-live-team-name", text: team.name }),
          membersOf(team),
        ]),
        s.turn === i ? el("span", { class: "bz-live-clock", id: "live-clock" }) : null,
        el("span", { class: "bz-live-team-score" + (team.score === best && best > 0 ? " is-best" : ""), text: String(team.score) }),
      ]);
    }));
  }

  function renderBoard() {
    const s = state;
    if (s.status === "aborted") {
      board.replaceChildren(el("div", { class: "bz-live-center" }, [
        el("p", { class: "bz-live-big", text: "Das Quiz wurde abgebrochen." }),
      ]));
      return;
    }
    if (s.phase === "between") {
      board.replaceChildren(el("div", { class: "bz-live-center" }, [
        el("p", { class: "bz-live-big", text: s.quiz }),
        el("p", { class: "text-muted", text: `${s.teams.length} Teams · ${s.rounds} Runden · ${s.target} ${s.target === 1 ? "Punkt" : "Punkte"} zum Sieg` }),
        el("p", { class: "text-muted", text: master ? "Starte die erste Runde, sobald alle bereit sind." : "Gleich geht's los …" }),
      ]));
      return;
    }
    if (s.phase === "game_over") {
      renderGameOver();
      return;
    }
    if (s.kind === "list") renderList();
    else renderSort();
  }

  function renderGameOver() {
    const s = state;
    const names = (s.winners || []).map((i) => s.teams[i].name);
    const ranking = s.teams.map((t, i) => ({ t: t, i: i })).sort((a, b) => b.t.score - a.t.score);
    const children = [
      el("p", { class: "bz-live-kicker", text: names.length > 1 ? "Gewonnen haben" : "Gewonnen hat" }),
      el("p", { class: "bz-live-big bz-live-winner", text: names.join(" & ") }),
      el("ol", { class: "bz-live-final" }, ranking.map(({ t }) => el("li", {}, [
        el("span", { class: "bz-live-team-info" }, [el("span", { class: "bz-live-team-name", text: t.name }), membersOf(t)]),
        el("strong", { text: String(t.score) }),
      ]))),
    ];
    if (master && s.result_url) {
      children.push(el("a", { class: "btn btn-primary mt-3", href: s.result_url, id: "live-result", text: "Zum eingetragenen Ergebnis" }));
    }
    board.replaceChildren(el("div", { class: "bz-live-center" }, children));
  }

  function roundTitle(text) {
    return el("h2", { class: "bz-live-question", text: text });
  }

  // Wer weiß mehr?: one tile per answer; the quizmaster sees all of them and clicks the one named
  function renderList() {
    const s = state;
    const b = s.board;
    const reveal = s.phase === "round_over";
    if (seenRound !== s.round) { seenRound = s.round; seenFound = null; }
    const isNew = (n) => seenFound !== null && !seenFound.has(n);
    const tiles = b.answers.map((a) => {
      const classes = ["bz-tile", "bz-live-tile"];
      if (a.found) classes.push("is-found");
      else if (reveal) classes.push("is-missed");
      if (a.found && isNew(a.n)) classes.push("is-new");
      const label = [el("span", { class: "bz-live-tile-n", text: String(a.n) }), el("span", { text: a.text || "" })];
      if (master && s.phase === "turn" && !a.found) {
        return el("li", {}, [el("button", {
          type: "button", class: classes.join(" ") + " is-open", "data-answer": a.n,
          onclick: () => send({ action: "found", answer: a.n }),
        }, label)]);
      }
      return el("li", { class: classes.join(" "), "data-answer": a.n }, label);
    });
    seenFound = new Set(b.found);
    board.replaceChildren(
      roundTitle(b.title),
      el("p", { class: "bz-found-count", text: `${b.found.length} von ${b.total} gefunden` }),
      el("ol", { class: "bz-tiles bz-live-tiles", id: "live-tiles" }, tiles),
    );
  }

  // Sortieren: the list with numbered places, the pool with numbered elements
  function renderSort() {
    const s = state;
    const b = s.board;
    const reveal = s.phase === "round_over";
    const open = master && s.phase === "turn";
    const list = el("ol", { class: "bz-live-sort", id: "live-sorted" });
    const banner = (text, up) => el("li", { class: "bz-live-banner" }, [
      el("i", { class: `fa-solid fa-arrow-${up ? "up" : "down"}`, "aria-hidden": "true" }),
      el("span", { text: text }),
      el("i", { class: `fa-solid fa-arrow-${up ? "up" : "down"}`, "aria-hidden": "true" }),
    ]);
    list.appendChild(banner(b.top_label, true));
    if (reveal) {
      b.solution.forEach((item) => list.appendChild(el("li", {
        class: "bz-live-item" + (item.reference ? " is-reference" : "") + (item.placed ? "" : " is-unplaced"),
      }, [el("span", { class: "bz-sort-name", text: item.name }), el("span", { class: "bz-sort-value", text: item.value })])));
    } else {
      const slot = (number) => {
        const attrs = { class: "bz-live-slot", "data-slot": number, text: String(number) };
        if (open && selected !== null) {
          return el("li", {}, [el("button", Object.assign(attrs, {
            type: "button", class: "bz-live-slot is-open", title: `Platz ${number}`,
            onclick: () => send({ action: "place", element: selected, slot: number }),
          }))]);
        }
        return el("li", attrs);
      };
      b.sorted.forEach((item, i) => {
        list.appendChild(slot(i + 1));
        list.appendChild(el("li", {
          class: "bz-live-item" + (item.reference ? " is-reference" : "") + (b.last && b.last.right && b.last.n === item.n ? " is-new" : ""),
        }, [el("span", { class: "bz-sort-name", text: item.name }), item.value ? el("span", { class: "bz-sort-value", text: item.value }) : null]));
      });
      list.appendChild(slot(b.sorted.length + 1));
    }
    list.appendChild(banner(b.bottom_label, false));

    const pool = el("ol", { class: "bz-live-pool", id: "live-pool" }, b.pool.map((item) => {
      const label = [el("span", { class: "bz-live-tile-n", text: String(item.n) }), el("span", { text: item.name })];
      const cls = "bz-live-pool-item" + (selected === item.n ? " is-selected" : "") + (b.last && !b.last.right && b.last.n === item.n ? " is-wrong" : "");
      if (open) {
        return el("li", {}, [el("button", {
          type: "button", class: cls + " is-open", "data-element": item.n,
          onclick: () => { selected = selected === item.n ? null : item.n; typed = ""; render(); },
        }, label)]);
      }
      return el("li", { class: cls, "data-element": item.n }, label);
    }));

    board.replaceChildren(
      roundTitle(b.title),
      el("div", { class: "bz-live-sort-grid" + (reveal ? " is-solution" : "") }, [
        el("div", {}, [list]),
        reveal ? null : el("div", {}, [el("p", { class: "bz-sort-label", text: master && open ? (selected === null ? "Element wählen, dann den Platz:" : "Jetzt den Platz wählen:") : "Noch einzusortieren:" }), pool]),
      ]),
    );
  }

  function renderControls() {
    const s = state;
    const items = [];
    if (s.status !== "running") {
      controls.replaceChildren();
      return;
    }
    if (s.phase === "between") items.push(button("Erste Runde starten", "next"));
    if (s.phase === "ready") items.push(button("Countdown starten", "go"));
    if (s.phase === "turn") {
      items.push(button(s.kind === "list" ? "Falsch / keine Antwort" : "Keine Antwort", "wrong", null, "btn btn-danger"));
      if (typed) items.push(el("span", { class: "bz-live-typed", text: `Eingabe: ${typed}` }));
    }
    if (s.phase === "round_over") {
      items.push(button("Nächste Runde", "next"));
      items.push(button("Quiz hier beenden", "end", null, "btn btn-outline-light"));
    }
    if (s.can_undo) items.push(button("Rückgängig", "undo", null, "btn btn-outline-light"));
    const abort = el("button", {
      type: "button", class: "btn btn-link text-danger ms-auto", text: "Quiz abbrechen", "data-action": "abort",
      onclick: () => {
        window.bzConfirm("Das Quiz abbrechen? Es wird kein Ergebnis eingetragen.", { label: "Quiz abbrechen", danger: true })
          .then((ok) => { if (ok) send({ action: "abort" }); });
      },
    });
    items.push(abort);
    controls.replaceChildren(...items);
  }

  // --- Clock -------------------------------------------------------------------------------------

  function tick() {
    const clock = document.getElementById("live-clock");
    if (!clock || deadline === null || !state || state.phase !== "turn") return;
    const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    clock.textContent = left > 0 ? `${left} s` : "Zeit!";
    clock.classList.toggle("is-low", left <= 5);
  }

  // --- Keys (quizmaster) -------------------------------------------------------------------------

  if (master) {
    document.addEventListener("keydown", (event) => {
      if (!state || event.target.closest("input, textarea, select") || event.ctrlKey || event.metaKey || event.altKey) return;
      const s = state;
      const key = event.key;
      if (key === "z" || key === "Z") { if (s.can_undo) send({ action: "undo" }); return; }
      if (key === "Enter") {
        event.preventDefault();
        if (s.phase === "between" || s.phase === "round_over") send({ action: "next" });
        else if (s.phase === "ready") send({ action: "go" });
        else if (s.phase === "turn" && typed) {
          const number = parseInt(typed, 10);
          typed = "";
          if (s.kind === "list") send({ action: "found", answer: number });
          else if (selected === null) {
            if (s.board.pool.some((item) => item.n === number)) { selected = number; error = ""; }
            else error = "Dieses Element gibt es nicht.";
            render();
          } else send({ action: "place", element: selected, slot: number });
        }
        return;
      }
      if (s.phase !== "turn") return;
      if (key === "f" || key === "F") { send({ action: "wrong" }); return; }
      if (/^[0-9]$/.test(key)) { typed += key; error = ""; render(); return; }
      if (key === "Backspace") {
        event.preventDefault();
        if (typed) typed = typed.slice(0, -1);
        else selected = null;
        render();
      }
    });
  }

  const fullscreen = document.getElementById("live-fullscreen");
  if (fullscreen) {
    fullscreen.addEventListener("click", () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else if (root.requestFullscreen) root.requestFullscreen();
    });
  }

  if (!master) {
    window.addEventListener("resize", fitScreen);
    document.addEventListener("fullscreenchange", () => setTimeout(fitScreen, 50));
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitScreen);
  }

  load();
  setInterval(load, POLL_MS);
  setInterval(tick, 250);
})();
