import { generateId, replaceEntry } from './tracker.js';
import { saveEntries, saveRitalinEntries } from './storage.js';
import { toast } from './ui.js';
import { deleteEventsFromCloud, deleteRitalinEventsFromCloud } from './syncService.js';

/** @param {'asthma' | 'ritalin'} medicine */
function getDoseEditControls(medicine) {
  return {
    dialog: /** @type {HTMLDialogElement} */ (document.getElementById(`${medicine}-edit-dialog`)),
    date: /** @type {HTMLInputElement} */ (document.getElementById(`edit-${medicine}-date`)),
    time: /** @type {HTMLInputElement} */ (document.getElementById(`edit-${medicine}-time`)),
    count: /** @type {HTMLInputElement} */ (document.getElementById(`edit-${medicine}-count`)),
    save: /** @type {HTMLButtonElement} */ (document.getElementById(`edit-${medicine}-save`)),
    cancel: /** @type {HTMLButtonElement} */ (document.getElementById(`edit-${medicine}-cancel`))
  };
}

/**
 * @template {UsageEvent | RitalinEvent} T
 * @param {ReturnType<typeof getDoseEditControls>} controls
 * @param {object} handlers
 * @param {() => T | null} handlers.getEditingEntry
 * @param {() => T[]} handlers.getEntries
 * @param {(entries: T[]) => void} handlers.setEntries
 * @param {(entries: T[]) => void} handlers.persistEntries
 * @param {(ids: string[]) => Promise<void>} handlers.deleteFromCloud
 * @param {(entries: T[]) => void} handlers.onSaved
 * @param {(entry: T) => T} [handlers.applyExtraFields]
 */
function bindDoseEditDialog(controls, handlers) {
  const { dialog, date, time, count, save, cancel } = controls;
  const {
    getEditingEntry, getEntries, setEntries, persistEntries, deleteFromCloud, onSaved,
    applyExtraFields = (entry) => entry
  } = handlers;

  save.addEventListener('click', () => {
    const entry = getEditingEntry();
    if (!entry || !count.reportValidity()) return;

    const newCount = count.valueAsNumber;
    const entries = getEntries();
    let newEntries;
    if (newCount === 0) {
      newEntries = entries.filter((item) => item.id !== entry.id);
    } else {
      if (!date.reportValidity() || !time.reportValidity()) return;
      const newDate = date.value;
      const newTime = time.value || '12:00';
      const updated = applyExtraFields({
        ...entry,
        id: generateId(),
        date: newDate,
        timestamp: Temporal.PlainDateTime.from(`${newDate}T${newTime}:00`)
          .toZonedDateTime(Temporal.Now.timeZoneId())
          .toInstant()
          .toString(),
        count: newCount
      });
      newEntries = replaceEntry(entries, entry.id, updated);
    }

    setEntries(newEntries);
    persistEntries(newEntries);
    deleteFromCloud([entry.id]);
    onSaved(newEntries);
    dialog.close();
    toast(newCount === 0 ? 'Entry removed' : 'Entry updated');
  });

  cancel.addEventListener('click', () => dialog.close());
}

/**
 * @param {ReturnType<typeof getDoseEditControls>} controls
 * @param {UsageEvent | RitalinEvent} entry
 */
function openDoseEditDialog({ dialog, date, time, count }, entry) {
  const localTime = Temporal.Instant.from(entry.timestamp)
    .toZonedDateTimeISO(Temporal.Now.timeZoneId())
    .toPlainTime();
  date.value = entry.date;
  time.value = localTime.toString().slice(0, 5);
  count.value = String(entry.count);
  dialog.showModal();
}

const asthmaControls = getDoseEditControls('asthma');
const editAsthmaPreventiveBtn = /** @type {HTMLButtonElement} */ (document.getElementById('edit-asthma-preventive'));
const editAsthmaTypeButtons = /** @type {NodeListOf<HTMLButtonElement>} */ (document.querySelectorAll('.edit-asthma-type'));

/** @type {UsageEvent | null} */
let editingAsthmaEntry = null;
let editingAsthmaPreventive = false;
/** @type {MedicineType} */
let editingAsthmaType = 'ventoline';

/**
 * @param {() => UsageEvent[]} getEntries
 * @param {(entries: UsageEvent[]) => void} setEntries
 * @param {(entries: UsageEvent[]) => void} onSaved
 */
export function initAsthmaEditDialog(getEntries, setEntries, onSaved) {
  editAsthmaTypeButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      editingAsthmaType = /** @type {MedicineType} */ (btn.dataset['type'] || 'ventoline');
      editAsthmaTypeButtons.forEach((b) => b.classList.toggle('active', b === btn));
    });
  });

  editAsthmaPreventiveBtn.addEventListener('click', () => {
    editingAsthmaPreventive = !editingAsthmaPreventive;
    editAsthmaPreventiveBtn.classList.toggle('active', editingAsthmaPreventive);
  });

  bindDoseEditDialog(asthmaControls, {
    getEditingEntry: () => editingAsthmaEntry,
    getEntries,
    setEntries,
    persistEntries: saveEntries,
    deleteFromCloud: deleteEventsFromCloud,
    onSaved,
    applyExtraFields: (entry) => ({
      ...entry,
      type: editingAsthmaType,
      preventive: editingAsthmaPreventive
    })
  });
}

/** @param {UsageEvent} entry */
export function openAsthmaEditDialog(entry) {
  editingAsthmaEntry = entry;
  editingAsthmaPreventive = entry.preventive;
  editingAsthmaType = entry.type;
  editAsthmaTypeButtons.forEach((btn) => btn.classList.toggle('active', btn.dataset['type'] === editingAsthmaType));
  editAsthmaPreventiveBtn.classList.toggle('active', editingAsthmaPreventive);
  openDoseEditDialog(asthmaControls, entry);
}

const ritalinControls = getDoseEditControls('ritalin');

/** @type {RitalinEvent | null} */
let editingRitalinEntry = null;

/**
 * @param {() => RitalinEvent[]} getEntries
 * @param {(entries: RitalinEvent[]) => void} setEntries
 * @param {(entries: RitalinEvent[]) => void} onSaved
 */
export function initRitalinEditDialog(getEntries, setEntries, onSaved) {
  bindDoseEditDialog(ritalinControls, {
    getEditingEntry: () => editingRitalinEntry,
    getEntries,
    setEntries,
    persistEntries: saveRitalinEntries,
    deleteFromCloud: deleteRitalinEventsFromCloud,
    onSaved
  });
}

/** @param {RitalinEvent} entry */
export function openRitalinEditDialog(entry) {
  editingRitalinEntry = entry;
  openDoseEditDialog(ritalinControls, entry);
}
