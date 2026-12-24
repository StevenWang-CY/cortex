// The page works without this. It adds the clock beside the highlighter, and
// lets the parts that look like Cortex behave like it.

const clock = document.getElementById("clock");
const parts = [...document.querySelectorAll(".at")];
const minutes = parts.map((part) => {
  const [hour, minute] = part.dataset.time.split(":").map(Number);
  return hour * 60 + minute;
});
let held = false;
let due = false;

function tellTime() {
  due = false;
  if (held) return;
  const now = innerHeight * 0.46;
  const tops = parts.map((part) => part.getBoundingClientRect().top);
  const next = tops.findIndex((top) => top > now);
  let time;
  if (next === 0) time = minutes[0];
  else if (next === -1) time = minutes.at(-1);
  else {
    const share = (now - tops[next - 1]) / (tops[next] - tops[next - 1]);
    time = Math.floor(minutes[next - 1] + share * (minutes[next] - minutes[next - 1]));
  }
  const text = `${Math.floor(time / 60)}:${String(time % 60).padStart(2, "0")}`;
  if (clock.textContent !== text) clock.textContent = text;
}

function soon() {
  if (due) return;
  due = true;
  requestAnimationFrame(tellTime);
}

addEventListener("scroll", soon, { passive: true });
addEventListener("resize", soon, { passive: true });
soon();

// -- the suggestion ---------------------------------------------------------

const slip = document.querySelector(".paper-slip");
const phases = JSON.parse(document.getElementById("phases").textContent);
/** Somebody pressed a button that is gone now. The next one takes its place. */
let pressed = false;

function show(phase) {
  const view = phases[phase];
  slip.querySelector(".title").textContent = view.title;
  slip.querySelector(".under").textContent = view.text;
  slip.querySelectorAll(".stops > li").forEach((stop, index) => {
    const step = view.steps[index];
    stop.className = step.state === "done" ? "there" : step.state;
    stop.querySelector("strong").textContent = step.text;
    stop.querySelector("span").textContent = step.where;
  });
  const bar = slip.querySelector(".bar");
  bar.replaceChildren();
  if (view.main) bar.append(button(view.main.label, view.main.marked ? "press marked" : "press main", next[phase]));
  if (view.note) bar.append(Object.assign(document.createElement("span"), { className: "under", textContent: view.note }));
  if (phase === "undone") bar.append(button("Once more", "press", () => show("proposed")));
  if (pressed && bar.querySelector("button")) {
    bar.querySelector("button").focus({ preventScroll: true });
    pressed = false;
  }
}

function button(text, kind, does) {
  const made = Object.assign(document.createElement("button"), { type: "button", className: kind, textContent: text });
  made.addEventListener("click", () => {
    pressed = true;
    does();
  });
  return made;
}

const later = (phase, milliseconds) => setTimeout(() => show(phase), milliseconds);
const next = {
  proposed() { show("working"); later("done", 700); },
  done() { show("taking back"); later("undone", 700); },
};
show("proposed");

// -- the two recordings -----------------------------------------------------

const lid = document.getElementById("lid");
lid.addEventListener("click", ({ target }) => {
  const choice = target.dataset?.show;
  if (!choice) return;
  for (const press of lid.querySelectorAll("[data-show]")) press.setAttribute("aria-pressed", String(press === target));
  for (const plate of lid.querySelectorAll("[data-plate]")) plate.classList.toggle("away", plate.dataset.plate !== choice);
});

// -- pause ------------------------------------------------------------------

const hold = document.getElementById("hold");
hold.addEventListener("click", () => {
  held = !held;
  document.body.classList.toggle("is-held", held);
  hold.textContent = held ? "Resume" : "Pause";
  document.getElementById("held").textContent = held ? `Paused on both Macs since ${clock.textContent}.` : "";
  soon();
});
