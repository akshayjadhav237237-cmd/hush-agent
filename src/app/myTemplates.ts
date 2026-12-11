import type { Template } from './templates';

const KEY = 'hush.myTemplates';
const MAX = 30;

/** Templates the user saved in this browser (kept locally; nothing is sent anywhere). */
export function loadMyTemplates(): Template[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? '[]') as unknown;
    if (!Array.isArray(raw)) return [];
    return raw
      .filter((t): t is Template => !!t && typeof t.id === 'string' && typeof t.title === 'string' && typeof t.prompt === 'string')
      .slice(0, MAX);
  } catch {
    return [];
  }
}

function store(list: Template[]): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX)));
  } catch {
    /* storage may be blocked; the template just will not persist */
  }
}

export function saveMyTemplate(title: string, prompt: string): Template[] {
  const clean = title.trim().slice(0, 60);
  const text = prompt.trim();
  if (!clean || !text) return loadMyTemplates();
  const existing = loadMyTemplates().filter((t) => t.title.toLowerCase() !== clean.toLowerCase());
  const next = [{ id: `mine-${Date.now()}`, title: clean, blurb: 'Saved by you', prompt: text }, ...existing].slice(0, MAX);
  store(next);
  return next;
}

export function deleteMyTemplate(id: string): Template[] {
  const next = loadMyTemplates().filter((t) => t.id !== id);
  store(next);
  return next;
}
