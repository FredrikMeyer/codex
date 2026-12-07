// Decides what the user should be told about the backend's health. Pure: no DOM, no I/O.

/**
 * @param {BackendStatus | null} status
 * @returns {BackendWarning | null}
 */
export function backendWarning(status) {
  if (!status || status.ok || status.problems.length === 0) return null;
  const messages = status.problems.map((problem) => problem.message);
  const label = messages.length === 1
    ? `Server problem: ${messages[0]}`
    : `${messages.length} server problems`;
  return { label, messages };
}
