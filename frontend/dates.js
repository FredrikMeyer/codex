// Date helpers shared by the tabs: today's date and normalising a date input value.

/** @returns {string} Today's date as YYYY-MM-DD. */
export function todayIso() {
  return typeof Temporal !== 'undefined'
    ? Temporal.Now.plainDateISO().toString()
    : new Date().toISOString().slice(0, 10);
}

/** @param {string} value @returns {string} */
export function formatDate(value) {
  return Temporal.PlainDate.from(value).toString();
}
