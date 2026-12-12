// Runs async tasks strictly one at a time, so manual and automatic syncs never overlap.

/**
 * @template T
 * @param {() => Promise<T>} task
 * @param {number} timeoutMs
 * @returns {Promise<T>} The task's result; rejects if it has not settled within the timeout.
 */
function withTimeout(task, timeoutMs) {
  if (!Number.isFinite(timeoutMs)) return task();
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`Sync task timed out after ${timeoutMs} ms`)), timeoutMs);
  });
  return Promise.race([task(), timeout]).finally(() => clearTimeout(timer));
}

/**
 * @param {number} [timeoutMs] A task that has not settled by then is given up on, so one stalled request cannot block every later run.
 * @returns {<T>(task: () => Promise<T>) => Promise<T>}
 */
export function createSerialQueue(timeoutMs = Infinity) {
  /** @type {Promise<unknown>} */
  let tail = Promise.resolve();
  return (task) => {
    const result = tail.then(() => withTimeout(task, timeoutMs));
    tail = result.catch(() => {});
    return result;
  };
}
