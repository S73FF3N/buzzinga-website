/* Buzzinga – confirmation dialogs as modals (instead of the browser's confirm(), which looks different
 * everywhere and is easy to tap away on phones).
 *
 * In templates:
 *   <form method="post" data-confirm="Quiz löschen?" data-confirm-label="Löschen" data-confirm-danger>
 *   <button name="action" value="cancel" data-confirm="Die Teams absagen?">…</button>
 *   <a href="…" data-confirm="…">…</a>
 * On a form the dialog comes before it is sent (whichever button sends it), on a button or link before
 * its click counts. Confirming sends the form with the button that was pressed, or follows the link.
 *
 * In scripts: bzConfirm("Text", { label: "Abbrechen", danger: true }).then((ok) => …)
 *
 * Pages that still use onclick/onsubmit="return confirm('…')" (e.g. those of a package) are switched over
 * when the page has loaded. Without Bootstrap the browser's own dialog is the fallback.
 */
(function () {
  "use strict";

  if (window.bzConfirm) return;

  let modal = null;
  let parts = null;
  let pending = null;

  function build() {
    const root = document.createElement("div");
    root.className = "modal fade bz-confirm";
    root.id = "bz-confirm";
    root.tabIndex = -1;
    root.setAttribute("aria-hidden", "true");
    root.setAttribute("aria-labelledby", "bz-confirm-title");
    root.innerHTML =
      '<div class="modal-dialog modal-dialog-centered">' +
      '<div class="modal-content">' +
      '<div class="modal-header border-0 pb-0">' +
      '<h2 class="modal-title h5" id="bz-confirm-title"></h2>' +
      '<button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Schließen"></button>' +
      "</div>" +
      '<div class="modal-body"><p class="mb-0 bz-confirm-text"></p></div>' +
      '<div class="modal-footer border-0 pt-0">' +
      '<button type="button" class="btn btn-outline-light bz-confirm-cancel" data-bs-dismiss="modal">Abbrechen</button>' +
      '<button type="button" class="btn bz-confirm-ok"></button>' +
      "</div></div></div>";
    document.body.appendChild(root);
    parts = {
      title: root.querySelector(".modal-title"),
      text: root.querySelector(".bz-confirm-text"),
      ok: root.querySelector(".bz-confirm-ok"),
    };
    parts.ok.addEventListener("click", () => {
      settle(true);
      modal.hide();
    });
    root.addEventListener("shown.bs.modal", () => parts.ok.focus());
    root.addEventListener("hidden.bs.modal", () => settle(false));
    return new window.bootstrap.Modal(root);
  }

  function settle(value) {
    if (!pending) return;
    const resolve = pending;
    pending = null;
    resolve(value);
  }

  /** Ask; resolves to true when confirmed. options: title, label (confirm button), danger. */
  function bzConfirm(message, options) {
    const opts = options || {};
    if (!window.bootstrap || !window.bootstrap.Modal) return Promise.resolve(window.confirm(message));
    if (!modal) modal = build();
    settle(false); // an older question still open counts as cancelled
    parts.title.textContent = opts.title || "Bitte bestätigen";
    parts.text.textContent = message;
    parts.ok.textContent = opts.label || "Ja";
    parts.ok.className = "btn bz-confirm-ok " + (opts.danger ? "btn-danger" : "btn-primary");
    return new Promise((resolve) => {
      pending = resolve;
      modal.show();
    });
  }

  // Without a label of its own, a question like "… löschen?" gets "Löschen" on a red button
  const DESTRUCTIVE = /\b(löschen|entfernen|absagen|abbrechen|zurückziehen|ablehnen)\?/i;

  function optionsOf(node) {
    const options = {
      title: node.dataset.confirmTitle,
      label: node.dataset.confirmLabel,
      danger: node.hasAttribute("data-confirm-danger"),
    };
    const verb = !options.label && (node.dataset.confirm || "").match(DESTRUCTIVE);
    if (verb) {
      options.label = verb[1].charAt(0).toUpperCase() + verb[1].slice(1).toLowerCase();
      options.danger = true;
    }
    return options;
  }

  // Elements confirmed a moment ago: their next click or submit goes through.
  const passed = new WeakSet();

  document.addEventListener("click", (event) => {
    const node = event.target.closest("[data-confirm]");
    if (!node || node.tagName === "FORM" || node.disabled) return;
    if (passed.has(node)) {
      passed.delete(node);
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    bzConfirm(node.dataset.confirm, optionsOf(node)).then((ok) => {
      if (!ok) return;
      passed.add(node);
      if (node.form) passed.add(node.form); // the form's own question has been answered too
      node.click();
    });
  }, true);

  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.hasAttribute("data-confirm")) return;
    if (passed.has(form)) {
      passed.delete(form);
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    const submitter = event.submitter;
    bzConfirm(form.dataset.confirm, optionsOf(form)).then((ok) => {
      if (!ok) return;
      passed.add(form);
      if (form.requestSubmit) form.requestSubmit(submitter || undefined);
      else form.submit();
    });
  }, true);

  // Forms whose button was confirmed: the submit that follows needs no second question.
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (form instanceof HTMLFormElement && !form.hasAttribute("data-confirm")) passed.delete(form);
  });

  // onclick="return confirm('…')" / onsubmit="return confirm('…')" → data-confirm
  const LEGACY = /^\s*return\s+confirm\(\s*(['"])([\s\S]*)\1\s*\)\s*;?\s*$/;

  function unescapeJs(text) {
    try {
      return JSON.parse('"' + text.replace(/\\'/g, "'").replace(/"/g, '\\"') + '"');
    } catch (e) {
      return text;
    }
  }

  function upgrade(scope) {
    scope.querySelectorAll("[onclick*='confirm('], [onsubmit*='confirm(']").forEach((node) => {
      const attr = node.hasAttribute("onsubmit") ? "onsubmit" : "onclick";
      const match = (node.getAttribute(attr) || "").match(LEGACY);
      if (!match) return;
      node.removeAttribute(attr);
      node.setAttribute("data-confirm", unescapeJs(match[2]));
    });
  }

  window.bzConfirm = bzConfirm;
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => upgrade(document));
  else upgrade(document);
})();
