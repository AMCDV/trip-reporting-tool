// Small extras. The report still works if this script does not run.

// Move focus to the error summary.
document.getElementById("error-summary")?.focus();

// On small screens, start with the step list closed.
if (window.matchMedia("(max-width: 639px)").matches) {
  document.querySelector(".steps details")?.removeAttribute("open");
}

// Ask before an action that changes an account or deletes data. The text comes from data-confirm, and {choice} is the selected option.
// This is not window.confirm, because a browser can block that. Then nothing happens and the user does not know why.
const confirmBox = document.getElementById("confirm");
// The listener is on the document, so it also works for rows that a filter adds later.
document.addEventListener("submit", (event) => {
  const confirmForm = event.target;
  if (confirmForm.matches("form[data-confirm]")) {
    event.preventDefault();
    const choice = confirmForm.querySelector("select")?.selectedOptions[0].text;
    document.getElementById("confirm-text").textContent = confirmForm.dataset.confirm.replace("{choice}", () => choice);
    document.getElementById("confirm-yes").textContent = event.submitter.textContent.trim();
    confirmBox.returnValue = "";
    confirmBox.onclose = () => { if (confirmBox.returnValue === "yes") confirmForm.submit(); };
    confirmBox.showModal();
  }
});

// Update a long list without a new page. The server finds the rows, so a search looks at all pages of the list.
// This gets the same page that the browser would open, and replaces only the parts with data-live.
const filterForm = document.querySelector(".filter-form");
if (filterForm && !document.getElementById("error-summary")) { // after an error, the button opens a new page
  const status = document.createElement("p"); // screen readers read this after each update
  status.setAttribute("role", "status");
  status.className = "visually-hidden";
  filterForm.after(status);
  let shown = location.pathname + location.search;
  let request;
  let timer;
  let typing = false; // one search makes one step in the browser history, not one for each letter

  // Return true after the update.
  async function update(address, { history: step = "pushState", copyFilters = false } = {}) {
    clearTimeout(timer);
    request?.abort(); // an older reply must not replace a newer one
    request = new AbortController();
    const { signal } = request;
    const results = document.getElementById("results");
    results.setAttribute("aria-busy", "true");
    let fresh;
    try {
      const reply = await fetch(address, { signal });
      if (reply.redirected || !reply.ok) { location.assign(address); return false; } // for example, the user is signed out
      fresh = new DOMParser().parseFromString(await reply.text(), "text/html");
    } catch {
      if (signal.aborted) return false;
      results.removeAttribute("aria-busy");
      status.className = "alert alert-error";
      status.textContent = `⚠ The list did not update. Check your connection. Then select “${filterForm.querySelector("[type=submit]").textContent.trim()}”.`;
      return false;
    }
    const parts = [...document.querySelectorAll("[data-live]")].map((old) => [old, fresh.getElementById(old.id)]);
    if (fresh.getElementById("error-summary") || parts.some(([, part]) => !part)) { location.assign(address); return false; }
    for (const [old, part] of parts) old.replaceWith(part);
    if (copyFilters) {
      for (const field of filterForm.elements) {
        const source = field.id && fresh.getElementById(field.id);
        if (source) field.value = source.value;
      }
    }
    if (step) history[step](null, "", address);
    shown = location.pathname + location.search;
    status.className = "visually-hidden";
    status.textContent = document.querySelector("#results caption, #results p")?.textContent.replace(/\s+/g, " ").trim() ?? "";
    return true;
  }

  function filterAddress() {
    const filled = [...new FormData(filterForm)].filter(([, value]) => value.trim());
    return `${location.pathname}?${new URLSearchParams(filled)}`;
  }

  filterForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const address = filterAddress();
    update(address, { history: address === shown ? null : "pushState" });
    typing = false;
  });
  filterForm.addEventListener("input", (event) => {
    if (event.target.type !== "search") return;
    clearTimeout(timer);
    timer = setTimeout(() => {
      update(filterAddress(), { history: typing ? "replaceState" : "pushState" });
      typing = true;
    }, 300);
  });
  filterForm.addEventListener("change", (event) => {
    if (event.target.type === "search") return;
    update(filterAddress());
    typing = false;
  });

  // The links that open the same list: sort, clear, and the other pages.
  document.querySelector("main").addEventListener("click", async (event) => {
    const link = event.target.closest("[data-live] a");
    if (!link || link.pathname !== location.pathname) return;
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return; // opens a new tab
    event.preventDefault();
    typing = false;
    if (!await update(link.pathname + link.search, { copyFilters: true })) return;
    // The link is gone. Move focus to the new copy of it, to the table, or to the first filter.
    if (link.id) document.getElementById(link.id)?.focus({ preventScroll: true });
    else if (link.hash) {
      const table = document.getElementById(link.hash.slice(1));
      table?.scrollIntoView();
      table?.focus({ preventScroll: true });
    } else filterForm.querySelector("input:not([type=hidden])").focus();
  });

  window.addEventListener("popstate", () => { // the browser's Back and Forward buttons
    typing = false;
    if (location.pathname + location.search !== shown) update(location.href, { history: null, copyFilters: true });
  });
}

// Sending an email can take some seconds. Show that, and ignore a second click.
for (const busyForm of document.querySelectorAll("form[data-busy]")) {
  const button = busyForm.querySelector("button[type=submit]");
  const label = button.innerHTML;
  busyForm.addEventListener("submit", () => {
    button.disabled = true;
    button.textContent = busyForm.dataset.busy;
  });
  window.addEventListener("pageshow", () => { // the browser's Back button can show the old page again
    button.disabled = false;
    button.innerHTML = label;
  });
}

// Show only the questions that apply. data-only lists the cases, for example "paddling Custom":
// the committee kind, and on standard reports the distance type that the leader selected.
const committee = document.getElementById("committee");
const questions = committee?.form;
function showRelevantFields() {
  const kind = committee.value === "Paddling" ? "paddling" : "standard";
  const active = [kind];
  if (kind === "standard") {
    active.push(questions.querySelector("input[name=distance_type]:checked")?.value);
  }
  for (const field of document.querySelectorAll("[data-only]")) {
    field.hidden = !field.dataset.only.split(" ").some((name) => active.includes(name));
  }
  const distance = document.getElementById("distance");
  if (kind === "paddling" && !distance.value) {
    distance.value = document.getElementById("paddling-default").dataset.value;
  }
}
if (committee) {
  questions.addEventListener("change", (event) => {
    if (event.target === committee || event.target.name === "distance_type") showRelevantFields();
  });
  showRelevantFields();
}

// The user types dates as MM/DD/YYYY. The browser's calendar uses YYYY-MM-DD.
function toIsoDate(text) {
  const parts = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text.trim());
  return parts ? `${parts[3]}-${parts[1].padStart(2, "0")}-${parts[2].padStart(2, "0")}` : "";
}
function toTypedDate(iso) {
  const [year, month, day] = iso.split("-");
  return `${month}/${day}/${year}`;
}

// The calendar button. It stays hidden in a browser that cannot open the calendar.
for (const box of document.querySelectorAll(".date-field")) {
  const field = box.querySelector("input[name]");
  const calendar = box.querySelector(".date-native");
  const button = box.querySelector(".date-button");
  if (!calendar.showPicker) continue;
  button.hidden = false;
  button.addEventListener("click", () => {
    const first = toIsoDate(document.getElementById(box.dataset.after)?.value ?? "");
    calendar.min = first;
    calendar.value = toIsoDate(field.value) || first; // open at the start date
    calendar.showPicker();
  });
  calendar.addEventListener("change", () => {
    field.value = calendar.value ? toTypedDate(calendar.value) : "";
    field.dispatchEvent(new Event("input", { bubbles: true }));        // counts as an unsaved change
    field.dispatchEvent(new FocusEvent("focusout", { bubbles: true })); // checks the new date
  });
}

const form = document.querySelector("form[data-autosave]");
if (form) {
  const state = document.getElementById("save-state");
  let changes = 0;       // increases with each edit
  let savedChanges = 0;  // value of "changes" at the last good save
  let leavingByButton = false;

  form.addEventListener("input", () => {
    changes += 1;
    state.textContent = "Unsaved changes";
  });

  async function autosave() {
    if (changes === savedChanges) return;
    const sending = changes;
    state.textContent = "Saving";
    try {
      const reply = await fetch(form.dataset.autosave, { method: "POST", body: new FormData(form), redirect: "error" });
      if (!reply.ok) throw new Error(reply.status);
      savedChanges = sending;
      state.textContent = changes === sending ? "All changes saved" : "Unsaved changes";
    } catch {
      state.textContent = "Could not save. Check your connection.";
    }
  }
  setInterval(autosave, 30000);

  // Check a field when the user leaves it. The server has the rules.
  form.addEventListener("focusout", async (event) => {
    const name = event.target.name;
    const message = document.getElementById(`${name}-error`);
    if (!message || event.target.type === "radio" || !event.target.value) return;
    try {
      const reply = await fetch(form.dataset.check, { method: "POST", body: new FormData(form), redirect: "error" });
      const errors = await reply.json();
      message.querySelector(".error-text").textContent = errors[name] || "";
      message.hidden = !errors[name];
      event.target.toggleAttribute("aria-invalid", Boolean(errors[name]));
      if (errors[name]) event.target.setAttribute("aria-invalid", "true");
    } catch {
      // The Next button checks all fields again.
    }
  });

  // Warn before the user leaves with unsaved changes.
  form.addEventListener("submit", () => { leavingByButton = true; });
  window.addEventListener("beforeunload", (event) => {
    if (changes !== savedChanges && !leavingByButton) event.preventDefault();
  });
}
