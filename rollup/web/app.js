/** The page. All numbers come from the small server in server.py, this file only shows them. */

const main = document.getElementById("main");
const letter = document.getElementById("letter");
const calm = matchMedia("(prefers-reduced-motion: reduce)");

let state = { processes: [], today: "", demo: false, source: "" };
let view = { process: null, day: "" };

// ---- Small helpers

const escape = (text) => String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const number = (value) => (value === null || value === undefined ? "" : value.toLocaleString("en-US", { maximumFractionDigits: 2 }));
const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
const at = (day) => new Date(`${day}T12:00`);
const show = (day, options) => at(day).toLocaleDateString("en-GB", options);
const iso = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
const move = (day, by) => {
  const date = at(day);
  date.setDate(date.getDate() + by);
  return iso(date);
};
const range = (first, last) => {
  const sameMonth = first.slice(0, 7) === last.slice(0, 7);
  return `${show(first, sameMonth ? { day: "numeric" } : { day: "numeric", month: "long" })} to ${show(last, { day: "numeric", month: "long", year: "numeric" })}`;
};

async function ask(path, data) {
  const options = data && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
  let response;
  try {
    response = await fetch(`/api/${path}`, options);
  } catch {
    throw new Error("The program is not running any more. Start python main.py again, then reload this page.");
  }
  const answer = await response.json();
  if (!response.ok) throw new Error(answer.error);
  return answer;
}

/** Shows an error in place of the content, with a way to try again. */
function fail(place, error, again) {
  place.innerHTML = `<div class="problem" role="alert"><p>${escape(error.message)}</p><button class="key">Try again</button></div>`;
  place.querySelector("button").onclick = again;
}

/** The address keeps the process and the week, so a reload stays where you are. */
function remember() {
  history.replaceState(null, "", `#${new URLSearchParams(Object.entries(view).filter(([, value]) => value))}`);
}

// ---- The week

const NOTES = { missing: "No email came", waiting: "Not here yet", later: "", free: "Day off" };

function tabs(active) {
  const list = state.processes.map(
    ({ key, name }) => `<button class="tab" data-process="${escape(key)}" ${key === active ? 'aria-current="page"' : ""}>${escape(name)}</button>`,
  );
  return `<nav class="tabs" aria-label="Processes">${list.join("")}<button class="tab add" data-add>Add a process</button></nav>`;
}

function slot(day) {
  const letters = day.readings.map(
    ({ id, subject, time }) =>
      `<button class="envelope" data-email="${escape(id)}" title="${escape(subject)}"><span>${time}</span><span class="sr">Open the email "${escape(subject)}"</span></button>`,
  );
  const note = day.state === "incomplete" ? "Number missing" : (NOTES[day.state] ?? "");
  return `<li class="slot ${day.state}">
    <h3><b>${show(day.date, { weekday: "short" })}</b> ${show(day.date, { day: "numeric" })}</h3>
    <div class="hole">${letters.join("")}</div>
    <p>${note}</p>
  </li>`;
}

function problems(week) {
  const list = week.days.flatMap((day) => {
    const name = show(day.date, { weekday: "long" });
    if (day.state === "missing") return [`${name}: no email came.`];
    if (day.state === "incomplete") return [`${name}: ${day.missing.join(" and ")} could not be found in the email.`];
    return [];
  });
  if (!list.length) return `<p class="fine">${week.complete ? "Every email came, and every number was found." : "Everything is here so far."}</p>`;
  return `<div class="look"><h2>Look at this before you trust the total</h2><ul>${list.map((text) => `<li>${escape(text)}</li>`).join("")}</ul></div>`;
}

function compare(week, name) {
  if (!week.previous) return "";
  const difference = week.totals[name] - week.previous[name];
  return difference ? `${difference > 0 ? "+" : "\u2212"}${number(Math.abs(difference))}` : "same";
}

/** The paper of the adding machine: one line per day, and the totals. */
function tape(week) {
  const cells = (values, change = number) => week.fields.map((name) => `<td>${change(values[name], name)}</td>`).join("");
  const days = week.days.map((day) => {
    const values =
      day.state === "missing"
        ? [`<td colspan="${week.fields.length}">no email</td>`]
        : week.fields.map((name) =>
            day.missing.includes(name) ? `<td class="red">${number(day.values[name])}?</td>` : `<td>${number(day.values[name])}</td>`,
          );
    return `<tr class="${day.state}"><th scope="row">${show(day.date, { weekday: "short", day: "2-digit" })}</th>${values.join("")}</tr>`;
  });
  const before = week.previous
    ? `<tr class="before"><th scope="row">${week.complete ? "Week before" : "Same days last week"}</th>${cells(week.previous)}</tr>
       <tr class="before"><th scope="row">Difference</th>${cells({}, (_, name) => compare(week, name))}</tr>`
    : "";
  return `<table class="${week.fields.length > 4 ? "wide" : ""}">
    <caption>${escape(week.name)}<br />${range(week.first, week.last)}</caption>
    <thead><tr><th></th>${week.fields.map((name) => `<th scope="col">${escape(name)}</th>`).join("")}</tr></thead>
    <tbody>${days.join("")}</tbody>
    <tfoot><tr class="total"><th scope="row">Total</th>${cells(week.totals)}</tr>${before}</tfoot>
  </table>`;
}

/** The new paper comes out of the machine line by line. */
function print(paper) {
  if (calm.matches) return;
  const lines = paper.querySelectorAll("tr").length + 2;
  paper.animate([{ transform: "translateY(100%)" }, { transform: "none" }], { duration: lines * 75, easing: `steps(${lines}, end)` });
}

const machine = (keys) => `<div class="machine"><div class="mouth"></div><div class="keys">${keys}</div></div>`;

async function showWeek() {
  remember();
  const { process, day } = view;
  let week;
  try {
    week = await ask(`week?${new URLSearchParams({ process, day })}`);
  } catch (error) {
    return fail(main, error, start);
  }
  if (view.process !== process || view.day !== day) return; // Somebody was faster
  const query = new URLSearchParams({ process, day });
  main.innerHTML = `${tabs(process)}
  <div class="desk">
    <section class="mail" aria-label="Emails of the week">
      <div class="week">
        <button class="arrow" data-move="-7" aria-label="The week before">&larr;</button>
        <h2>${range(week.first, week.last)}</h2>
        <button class="arrow" data-move="7" aria-label="The next week" ${week.last >= state.today ? "disabled" : ""}>&rarr;</button>
        <button class="link" data-change>Change this process</button>
      </div>
      <ol class="cabinet">${week.days.map(slot).join("")}</ol>
      ${problems(week)}
    </section>
    <section class="counter" aria-label="Totals of the week">
      <div class="roll"><div class="paper">${tape(week)}</div></div>
      ${machine(`<a class="key main" href="/api/report?${query}" download>Save as Excel</a>
        <a class="key" href="/api/report?${new URLSearchParams({ day })}" download>All processes</a>`)}
    </section>
  </div>`;
  print(main.querySelector(".paper"));
}

// ---- One email

const DATE = { weekday: "long", day: "numeric", month: "long" };
const when = (received) => `${show(received.slice(0, 10), DATE)}, ${received.slice(11)}`;

/** The text of a cell with its numbers. `wrap` gets the number and its place. */
function withNumbers(cell, wrap) {
  let html = "";
  let end = 0;
  for (const [from, to] of cell.numbers) {
    html += escape(cell.text.slice(end, from)) + wrap(cell.text.slice(from, to), from);
    end = to;
  }
  return (html + escape(cell.text.slice(end))).replaceAll("\n", "<br />");
}

function body(blocks, wrap) {
  return blocks
    .map((block, b) => {
      if (!Array.isArray(block)) return `<p>${withNumbers(block, (text, start) => wrap(text, [b, 0, 0, start]))}</p>`;
      const rows = block.map((row, r) => `<tr>${row.map((cell, c) => `<td>${withNumbers(cell, (text, start) => wrap(text, [b, r, c, start]))}</td>`).join("")}</tr>`);
      return `<div class="scroll"><table>${rows.join("")}</table></div>`;
    })
    .join("");
}

async function openEmail(id, values) {
  const email = await ask(`email?${new URLSearchParams({ id, process: view.process })}`);
  const mark = (text, place) => (email.used[place.join()] ? `<mark title="${escape(email.used[place.join()])}">${escape(text)}</mark>` : escape(text));
  const found = Object.entries(values).map(([name, value]) => `<li class="${value === null ? "red" : ""}"><span>${escape(name)}</span> <b>${value === null ? "not found" : number(value)}</b></li>`);
  letter.innerHTML = `<form method="dialog"><button class="close" aria-label="Close">&times;</button></form>
    <h2>${escape(email.subject || "Without a subject")}</h2>
    <p class="from">${escape(email.sender)}<br />${when(email.received)}</p>
    <ul class="found">${found.join("")}</ul>
    <div class="body">${body(email.blocks, mark)}</div>`;
  letter.showModal();
}

// ---- Add or change a process

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const EMPTY = { display_name: "", folder: "Inbox", subject_contains: "", match_text: "", sender_contains: "", repeat: "sum", days: DAYS.slice(0, 5), fields: [] };

async function edit(key) {
  const old = state.processes.find((process) => process.key === key);
  const draft = structuredClone({ ...EMPTY, ...old?.config });
  const places = new Map(); // name of a field -> its place in the open email
  let email = null;

  main.innerHTML = `${tabs(null)}
  <div class="desk">
    <section class="mail"><div id="choose"></div></section>
    <section class="counter">
      <div class="roll"><form class="paper" id="draft"></form></div>
      ${machine(`<button class="key main" id="save">Save</button><button class="key" id="cancel">Cancel</button>${old ? '<button class="key red" id="delete">Delete</button>' : ""}`)}
      <p class="said" role="alert" id="said"></p>
    </section>
  </div>`;
  const choose = document.getElementById("choose");
  const form = document.getElementById("draft");
  const said = document.getElementById("said");
  if (!old) main.querySelector("[data-add]").setAttribute("aria-current", "page");

  async function list() {
    email = null;
    // Keep an old list until the new one is here, so that nothing jumps
    if (!choose.querySelector(".pile")) choose.innerHTML = `<p class="wait">Reading the newest emails</p>`;
    let emails;
    try {
      emails = await ask(`emails?${new URLSearchParams({ folder: draft.folder })}`);
    } catch (error) {
      return fail(choose, error, () => {
        draft.folder = "Inbox";
        drawDraft();
        list();
      });
    }
    choose.innerHTML = `<h2>Choose an email of this process</h2>
      <p>Then click on the numbers that you want to add up.</p>
      <ul class="pile">${emails.map((mail) => `<li><button data-choose="${escape(mail.id)}"><b>${escape(mail.subject || "Without a subject")}</b><span>${escape(mail.sender)}</span><time>${show(mail.received.slice(0, 10), { weekday: "short", day: "numeric", month: "short" })} ${mail.received.slice(11)}</time></button></li>`).join("")}</ul>
      ${emails.length ? "" : "<p>There are no emails in this folder.</p>"}`;
  }

  function drawEmail() {
    const chosen = new Map([...places].map(([name, place]) => [place, name]));
    choose.innerHTML = `<button class="link" id="other">Choose another email</button>
      <article class="sheet">
        <h2>${escape(email.subject)}</h2>
        <p class="from">${escape(email.sender)}<br />${when(email.received)}</p>
        <div class="body">${body(email.blocks, (text, place) => {
          const name = chosen.get(place.join());
          return `<button class="pick" data-place="${place}" aria-pressed="${Boolean(name)}" ${name ? `title="${escape(name)}"` : ""}>${escape(text)}</button>`;
        })}</div>
      </article>`;
    document.getElementById("other").onclick = list;
  }

  async function open(id) {
    email = await ask(`email?${new URLSearchParams({ id })}`);
    places.clear();
    if (!draft.subject_contains && !draft.match_text && !draft.sender_contains) draft.subject_contains = email.words;
    if (!draft.display_name) draft.display_name = email.words.replace(/ (is |has )?(finished|completed|done|summary|report)$/i, "");
    drawEmail();
    drawDraft();
  }

  async function pick(button) {
    const place = button.dataset.place;
    const old = [...places].find(([, at]) => at === place)?.[0];
    if (old) {
      places.delete(old);
      draft.fields = draft.fields.filter((field) => field.name !== old);
    } else {
      const [block, row, column, start] = place.split(",").map(Number);
      const { field } = await ask("suggest", { id: email.id, block, row, column, start });
      if (!field) {
        said.textContent = `Nothing next to ${button.textContent} says what it is, so it could not be found again tomorrow. Choose a number with a label.`;
        return;
      }
      const base = field.name;
      for (let i = 2; draft.fields.some(({ name }) => name === field.name); i++) field.name = `${base} ${i}`;
      draft.fields.push(field);
      places.set(field.name, place);
    }
    said.textContent = "";
    drawEmail();
    drawDraft();
  }

  function clean() {
    const process = { ...draft };
    for (const name of ["subject_contains", "match_text", "sender_contains"]) if (!process[name]?.trim()) delete process[name];
    return process;
  }

  let turn = 0;
  /** Shows what the last emails would give, so that mistakes are visible before saving. */
  async function test() {
    const mine = ++turn;
    const place = form.querySelector(".tests");
    if (!draft.fields.length) return;
    let result;
    try {
      result = await ask("try", { process: { ...clean(), display_name: draft.display_name || "New" } });
    } catch (error) {
      if (mine === turn) place.textContent = error.message;
      return;
    }
    if (mine !== turn) return;
    const { found, looked } = result;
    const head = draft.fields.map(({ name }) => `<th scope="col">${escape(name)}</th>`).join("");
    const rows = found.slice(0, 6).map((mail) => `<tr><th scope="row">${show(mail.received.slice(0, 10), { weekday: "short", day: "2-digit" })}</th>${draft.fields.map(({ name }) => (mail.values[name] === null ? '<td class="red">?</td>' : `<td>${number(mail.values[name])}</td>`)).join("")}</tr>`);
    place.innerHTML = `<p>${found.length ? `Fits ${found.length} of the last ${plural(looked, "email")}.` : `<span class="red">Fits none of the last ${plural(looked, "email")}.</span>`}</p>
      ${found.length ? `<table><thead><tr><th></th>${head}</tr></thead><tbody>${rows.join("")}</tbody></table>` : ""}`;
  }

  function drawDraft() {
    const input = (name, label, value, hint = "") => `<label>${label}<input name="${name}" value="${escape(value ?? "")}" placeholder="${hint}" autocomplete="off" /></label>`;
    form.innerHTML = `<div class="fields">
      ${input("display_name", "Name of the process", draft.display_name)}
      <fieldset><legend>Its emails have</legend>
        ${input("subject_contains", "in the subject", draft.subject_contains, "anything")}
        ${input("match_text", "in the text", draft.match_text, "anything")}
      </fieldset>
      <fieldset><legend>Numbers</legend>
        ${draft.fields.length ? draft.fields.map((field, i) => `<div class="number"><input name="field-${i}" value="${escape(field.name)}" aria-label="Name of the number" autocomplete="off" /><button type="button" data-remove="${i}" aria-label="Remove ${escape(field.name)}">&times;</button></div>`).join("") : "<p>None yet. Click on them in the email.</p>"}
      </fieldset>
      <div class="tests" aria-live="polite"></div>
      <details><summary>More</summary>
        ${input("folder", "Folder in Outlook", draft.folder)}
        ${input("sender_contains", "Sender contains", draft.sender_contains, "anything")}
        <fieldset><legend>Days with an email</legend><div class="days">${DAYS.map((day) => `<label><input type="checkbox" name="day" value="${day}" ${draft.days.includes(day) ? "checked" : ""} />${day}</label>`).join("")}</div></fieldset>
        <fieldset><legend>Several emails on one day</legend>
          <label class="line"><input type="radio" name="repeat" value="sum" ${draft.repeat === "last" ? "" : "checked"} />Add them up</label>
          <label class="line"><input type="radio" name="repeat" value="last" ${draft.repeat === "last" ? "checked" : ""} />Only the last one counts</label>
        </fieldset>
      </details>
    </div>`;
    test();
  }

  let pause;
  form.onsubmit = (event) => event.preventDefault();
  form.oninput = ({ target }) => {
    if (target.name.startsWith("field-")) {
      const field = draft.fields[target.name.slice(6)];
      if (places.has(field.name)) {
        places.set(target.value, places.get(field.name));
        places.delete(field.name);
      }
      field.name = target.value;
    } else if (target.name === "day") draft.days = [...form.querySelectorAll("[name=day]:checked")].map(({ value }) => value);
    else draft[target.name] = target.value;
    clearTimeout(pause);
    pause = setTimeout(test, 350);
  };
  form.onchange = ({ target }) => target.name === "folder" && list();
  form.onclick = ({ target }) => {
    const { remove } = target.dataset;
    if (remove === undefined) return;
    const [field] = draft.fields.splice(remove, 1);
    places.delete(field.name);
    if (email) drawEmail();
    drawDraft();
  };
  choose.onclick = (event) => {
    const button = event.target.closest("[data-choose], [data-place]");
    if (!button) return;
    const work = button.dataset.choose ? open(button.dataset.choose) : pick(button);
    work.catch((error) => (said.textContent = error.message));
  };
  document.getElementById("cancel").onclick = () => start();
  document.getElementById("save").onclick = async () => {
    try {
      if (!draft.display_name.trim()) throw new Error("The process needs a name.");
      const saved = await ask("save", { key, process: clean() });
      view.process = saved.key;
      start();
    } catch (error) {
      said.textContent = error.message;
    }
  };
  if (old) {
    const button = document.getElementById("delete");
    button.onclick = async () => {
      if (button.dataset.sure) {
        await ask("delete", { key }).catch((error) => (said.textContent = error.message));
        view.process = null;
        return start();
      }
      button.dataset.sure = "yes";
      button.textContent = "Really delete";
    };
  }
  drawDraft();
  list();
}

// ---- Start

main.addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  const { process, email, move: by } = button.dataset;
  if (process) {
    view.process = process;
    showWeek();
  } else if ("add" in button.dataset) edit();
  else if ("change" in button.dataset) edit(view.process);
  else if (by) {
    view.day = move(view.day, Number(by));
    showWeek();
  } else if (email) {
    const week = await ask(`week?${new URLSearchParams(view)}`);
    const reading = week.days.flatMap((day) => day.readings).find(({ id }) => id === email);
    openEmail(email, reading?.values ?? {});
  }
});
letter.addEventListener("click", (event) => event.target === letter && letter.close());

async function start() {
  try {
    state = await ask("state");
  } catch (error) {
    return fail(main, error, start);
  }
  document.getElementById("source").textContent = state.demo ? "Demo with invented emails" : `Emails from ${state.source}`;
  view.day ||= state.today;
  if (!state.processes.some(({ key }) => key === view.process)) view.process = state.processes[0]?.key ?? null;
  if (view.process) showWeek();
  else edit();
}

view = { ...view, ...Object.fromEntries(new URLSearchParams(location.hash.slice(1))) };
start();
