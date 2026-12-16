/** Medicine type for asthma events. */
type MedicineType = 'spray' | 'ventoline';

/** A single asthma medicine usage event. */
interface UsageEvent {
  id: string;
  date: string;
  timestamp: string;
  type: MedicineType;
  count: number;
  preventive: boolean;
  received_at?: string;
}

/** A single Ritalin usage event. */
interface RitalinEvent {
  id: string;
  date: string;
  timestamp: string;
  count: number;
  received_at?: string;
}

/** What a day's work-hours event records. */
type WorkKind = 'worked' | 'vacation' | 'sick';

/** One day's work-hours entry: hours worked, or a whole day off. */
interface WorkEvent {
  id: string;
  date: string;
  timestamp: string;
  kind: WorkKind;
  hours: number;
  received_at?: string;
}

/** What the user chose for one day in the work-hours dialog. */
type DayDecision =
  | { kind: 'worked'; hours: number }
  | { kind: 'vacation' }
  | { kind: 'sick' }
  | { kind: 'clear' };

/** How the calendar treats a day, before any entry is logged. */
type CalendarKind = 'workday' | 'weekend' | 'holiday';

/** One day of a month view. */
interface DayRow {
  date: string;
  weekday: number;
  calendar: CalendarKind;
  holidayName: string | null;
  entry: WorkEvent | null;
  isToday: boolean;
}

/** A month of work hours with its running balance against the target. */
interface MonthSummary {
  days: DayRow[];
  totalHours: number;
  targetHours: number;
  balance: number | null;
}

/** Aggregated asthma doses for one calendar day. */
interface DailyAsthmaAggregation {
  date: string;
  preventive: number;
  rescue: number;
}

/** Aggregated Ritalin doses for one calendar day. */
interface DailyRitalinAggregation {
  date: string;
  count: number;
}

/** Aggregated asthma doses for one calendar month. */
interface MonthlyAggregation {
  month: string;
  label: string;
  preventive: number;
  rescue: number;
  total: number;
}

/** Rescue-dose summary comparing this week to last week. */
interface WeeklySummary {
  thisWeek: number;
  lastWeek: number;
  delta: number;
}

/** Rescue-dose total for a single calendar week. */
interface WeekEntry {
  weekStart: string;
  rescueDoses: number;
  aboveGinaThreshold: boolean;
}

/** Result returned by reconcile. */
interface ReconcileResult<T> {
  entries: T[];
  added: number;
  removed: number;
}

/** Result returned by upload API calls. */
interface UploadResult {
  successCount: number;
  errorCount: number;
}

/** One thing the backend reports as wrong, from GET /status. */
interface BackendProblem {
  code: string;
  message: string;
}

/** The backend's health report from GET /status. */
interface BackendStatus {
  ok: boolean;
  problems: BackendProblem[];
}

/** What the warning triangle shows when the backend reports problems. */
interface BackendWarning {
  label: string;
  messages: string[];
}

interface ReminderPreferences {
  zone: string;
  resume: string | null;
  work: string;
  at: string;
  monthEnd: boolean;
  preventive: string | null;
  ritalin: string | null;
  report: boolean;
  backup: boolean;
}

interface DeviceStatus {
  enabled: boolean;
  preferences?: ReminderPreferences;
  nextCheck?: string | null;
}
