// Runs async tasks strictly one at a time, so manual and automatic syncs never overlap.

/** @returns {<T>(task: () => Promise<T>) => Promise<T>} */
export function createSerialQueue() {
  /** @type {Promise<unknown>} */
  let tail = Promise.resolve();
  return (task) => {
    const result = tail.then(task);
    tail = result.catch(() => {});
    return result;
  };
}
