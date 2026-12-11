/** The run queue: ideas waiting their turn. Kept in this browser so a reload does not lose them. */
const KEY = 'hush.queue';
export const MAX_QUEUE = 20;
export const MAX_IDEA_CHARS = 4000;

export function loadQueue(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? '[]') as unknown;
    if (!Array.isArray(raw)) return [];
    return raw.filter((x): x is string => typeof x === 'string' && x.trim() !== '').slice(0, MAX_QUEUE);
  } catch {
    return [];
  }
}

export function saveQueue(list: string[]): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX_QUEUE)));
  } catch {
    /* storage may be blocked; the queue just will not survive a reload */
  }
}

/** Returns the new queue, or the same one when the idea is empty, a duplicate of the last item, or the queue is full. */
export function enqueue(list: string[], idea: string): string[] {
  const text = idea.trim().slice(0, MAX_IDEA_CHARS);
  if (!text || list.length >= MAX_QUEUE || list[list.length - 1] === text) return list;
  return [...list, text];
}
