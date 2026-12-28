// Times come from the PC as ISO strings with its own offset, so its wall clock can be read off the text itself.
const pad = n => String(n).padStart(2, '0');

/** How far the clock of this device is behind the PC's, in ms. They can differ by minutes. */
export const clockOffset = (pcTime, receivedAt) => Date.parse(pcTime) - receivedAt;
export const clockTime = iso => iso.slice(11, 19);
export const dayAndTime = (iso, today) => iso.slice(0, 10) === today ? `今天 ${iso.slice(11, 16)}` : `${Number(iso.slice(5, 7))}月${Number(iso.slice(8, 10))}日 ${iso.slice(11, 16)}`;

/** 2:05 or 1:02:05, counting up. */
export function elapsed(startedAt, now) {
  const s = Math.max(0, Math.floor((now - Date.parse(startedAt)) / 1000)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  return h > 0 ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`;
}
export function lasting(seconds) {
  if (seconds < 60) return `${seconds} 秒`;
  const m = Math.floor(seconds / 60);
  return m < 60 ? seconds % 60 ? `${m} 分 ${seconds % 60} 秒` : `${m} 分` : `${Math.floor(m / 60)} 小时 ${m % 60} 分`;
}
