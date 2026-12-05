/**
 * @param {number} year
 * @returns {Date} Easter Sunday at UTC midnight (anonymous Gregorian algorithm)
 */
function easterSunday(year) {
  const a = year % 19;
  const b = Math.floor(year / 100);
  const c = year % 100;
  const d = Math.floor(b / 4);
  const e = b % 4;
  const f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4);
  const k = c % 4;
  const l = (32 + 2 * e + 2 * i - h - k) % 7;
  const m = Math.floor((a + 11 * h + 22 * l) / 451);
  const month = Math.floor((h + l - 7 * m + 114) / 31);
  const day = ((h + l - 7 * m + 114) % 31) + 1;
  return new Date(Date.UTC(year, month - 1, day));
}

/**
 * @param {Date} date
 * @param {number} days
 * @returns {string} YYYY-MM-DD
 */
function isoDatePlusDays(date, days) {
  return new Date(date.getTime() + days * 86_400_000).toISOString().slice(0, 10);
}

/**
 * Official Norwegian public holidays. 24 and 31 December are not included.
 *
 * @param {number} year
 * @returns {Map<string, string>} date (YYYY-MM-DD) to holiday name
 */
export function norwegianHolidays(year) {
  const easter = easterSunday(year);
  return new Map([
    [`${year}-01-01`, 'New Year\'s Day'],
    [isoDatePlusDays(easter, -3), 'Maundy Thursday'],
    [isoDatePlusDays(easter, -2), 'Good Friday'],
    [isoDatePlusDays(easter, 0), 'Easter Sunday'],
    [isoDatePlusDays(easter, 1), 'Easter Monday'],
    [`${year}-05-01`, 'Labour Day'],
    [`${year}-05-17`, 'Constitution Day'],
    [isoDatePlusDays(easter, 39), 'Ascension Day'],
    [isoDatePlusDays(easter, 49), 'Whit Sunday'],
    [isoDatePlusDays(easter, 50), 'Whit Monday'],
    [`${year}-12-25`, 'Christmas Day'],
    [`${year}-12-26`, 'Boxing Day']
  ]);
}
