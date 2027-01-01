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
for (const confirmForm of document.querySelectorAll("form[data-confirm]")) {
  confirmForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const choice = confirmForm.querySelector("select")?.selectedOptions[0].text;
    document.getElementById("confirm-text").textContent = confirmForm.dataset.confirm.replace("{choice}", () => choice);
    document.getElementById("confirm-yes").textContent = event.submitter.textContent.trim();
    confirmBox.returnValue = "";
    confirmBox.onclose = () => { if (confirmBox.returnValue === "yes") confirmForm.submit(); };
    confirmBox.showModal();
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
