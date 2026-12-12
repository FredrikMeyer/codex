export const backendUrl = window.backendUrl || (window.location.hostname === 'localhost'
  ? 'http://localhost:5001'
  : 'https://asthma.fredrikmeyer.net');

export const storageKey = 'asthma-usage-entries';
export const lastTypeKey = 'asthma-last-medicine-type';
export const tokenKey = 'asthma-auth-token';
export const RITALIN_KEY = 'ritalin-usage-entries';
export const ASTHMA_SYNCED_IDS_KEY = 'asthma-synced-ids';
export const RITALIN_SYNCED_IDS_KEY = 'ritalin-synced-ids';
export const WORK_KEY = 'work-entries';
export const WORK_SYNCED_IDS_KEY = 'work-synced-ids';
export const ASTHMA_PENDING_DELETES_KEY = 'asthma-pending-deletes';
export const RITALIN_PENDING_DELETES_KEY = 'ritalin-pending-deletes';
export const WORK_PENDING_DELETES_KEY = 'work-pending-deletes';
