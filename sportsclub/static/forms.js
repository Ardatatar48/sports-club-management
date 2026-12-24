// Checks forms in the browser before they are sent. The server repeats every
// check, so the system stays safe when JavaScript is off.

function messageFor(input) {
  const label = input.labels[0].firstChild.textContent.trim();
  const validity = input.validity;

  if (validity.badInput) return `${label} is not valid.`;
  if (input.required && !input.value.trim()) return `${label} is required.`;
  if (input.minLength > 0 && input.value && input.value.length < input.minLength) {
    return `${label} must have at least ${input.minLength} characters.`;
  }
  if (validity.typeMismatch) return "Enter an email address like name@example.com.";
  if (validity.rangeUnderflow) return `${label} must be ${input.min} or more.`;
  if (validity.rangeOverflow) return `${label} cannot be in the future.`;
  if (validity.stepMismatch) return `${label} can have at most two decimals.`;

  if (input.type === "tel") {
    const digits = input.value.replace(/\D/g, "").length;
    if (/[^0-9 ()+-]/.test(input.value) || digits < 7 || digits > 15) {
      return "Enter a phone number with 7 to 15 digits.";
    }
  }
  if (input.dataset.after) {
    const earlier = input.form.elements[input.dataset.after];
    if (earlier.value && input.value <= earlier.value) {
      return "End time must be after the start time.";
    }
  }
  return "";
}

function check(input) {
  const message = messageFor(input);
  const box = document.getElementById(`${input.id}-error`);
  box.textContent = message;
  box.hidden = !message;
  if (message) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
  return !message;
}

for (const form of document.querySelectorAll("form[data-validate]")) {
  form.noValidate = true;
  const inputs = [...form.querySelectorAll("input:not([type=hidden]), select")];
  const busy = form.querySelector("[data-busy]");

  form.addEventListener("submit", (event) => {
    const wrong = inputs.filter((input) => !check(input));
    if (wrong.length) {
      event.preventDefault();
      wrong[0].focus();
    } else if (busy) {
      busy.textContent = busy.dataset.busy;
    }
  });
  // Once a field is marked wrong, clear the message as soon as it is fixed.
  form.addEventListener("input", (event) => {
    if (event.target.getAttribute("aria-invalid")) check(event.target);
  });
}

for (const form of document.querySelectorAll("form[data-confirm]")) {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
}

// "Get a tip from AI": puts a draft in the advice box. The trainer still saves it.
for (const button of document.querySelectorAll("[data-tip-url]")) {
  const box = button.form.elements.advice;
  const note = button.parentElement.querySelector("[role=status]");
  button.parentElement.hidden = false;

  button.addEventListener("click", async () => {
    if (box.value.trim() && !window.confirm("Replace the text in the box with a new tip?")) return;
    button.disabled = true;
    note.textContent = "Qwen is writing. The first tip can take a minute or two.";
    try {
      const response = await fetch(button.dataset.tipUrl, { method: "POST" });
      const answer = await response.json();
      if (answer.tip) box.value = answer.tip;
      note.textContent = answer.error || "This is a draft. Read it and correct it before you save.";
    } catch {
      note.textContent = "No tip arrived. You can write the advice yourself.";
    }
    button.disabled = false;
  });
}
