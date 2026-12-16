import { parseHours } from './workHours.js';
import { toast } from './ui.js';

const dialog = /** @type {HTMLDialogElement} */ (document.getElementById('work-dialog'));
const titleEl = /** @type {HTMLElement} */ (document.getElementById('work-dialog-title'));
const hoursInput = /** @type {HTMLInputElement} */ (document.getElementById('work-hours-input'));
const form = /** @type {HTMLFormElement} */ (document.getElementById('work-form'));
const vacationBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-vacation'));
const sickBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-sick'));
const clearBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-clear'));
const cancelBtn = /** @type {HTMLButtonElement} */ (document.getElementById('work-cancel'));

/** @type {((date: string, decision: DayDecision) => void) | undefined} */
let _onDecision;
/** @type {string | null} */
let editingDate = null;

/**
 * @param {DayDecision} decision
 * @returns {void}
 */
function decide(decision) {
  if (editingDate === null || !_onDecision) return;
  _onDecision(editingDate, decision);
  dialog.close();
}

/**
 * @param {(date: string, decision: DayDecision) => void} onDecision
 * @returns {void}
 */
export function initWorkDialog(onDecision) {
  _onDecision = onDecision;

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const hours = parseHours(hoursInput.value);
    if (hours === null) {
      toast('Enter hours between 0 and 24, e.g. 7.5');
      return;
    }
    decide({ kind: 'worked', hours });
  });
  vacationBtn.addEventListener('click', () => decide({ kind: 'vacation' }));
  sickBtn.addEventListener('click', () => decide({ kind: 'sick' }));
  clearBtn.addEventListener('click', () => decide({ kind: 'clear' }));
  cancelBtn.addEventListener('click', () => dialog.close());
}

/**
 * @param {DayRow} day
 * @param {string} [note]
 * @returns {void}
 */
export function openWorkDialog(day, note = '') {
  const info = /** @type {HTMLElement} */ (document.getElementById('work-note'));
  info.textContent = note;
  info.hidden = !note;
  editingDate = day.date;
  titleEl.textContent = day.date;
  hoursInput.value = day.entry?.kind === 'worked' ? String(day.entry.hours) : '';
  const canMarkDayOff = day.calendar === 'workday';
  vacationBtn.disabled = !canMarkDayOff;
  sickBtn.disabled = !canMarkDayOff;
  dialog.showModal();
}
