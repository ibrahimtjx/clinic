import { afterEach, describe, expect, it, vi } from 'vitest';

import { loadScreen } from './router';

describe('loading a screen after a server update', () => {
  const reload = vi.fn();
  afterEach(() => {
    sessionStorage.clear();
    reload.mockReset();
  });
  Object.defineProperty(window, 'location', { value: { ...window.location, reload }, writable: true });

  it('reloads once when the screen file is gone, then shows the error', async () => {
    const gone = () => Promise.reject(new TypeError('Failed to fetch dynamically imported module'));
    void loadScreen(gone); // never settles: the page reloads
    await new Promise((r) => setTimeout(r, 0));
    expect(reload).toHaveBeenCalledTimes(1);
    await expect(loadScreen(gone)).rejects.toThrow('Failed to fetch');
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('loads normally and forgets an earlier reload', async () => {
    sessionStorage.setItem('clinic.reloaded-for-update', '1');
    const Screen = () => null;
    expect(await loadScreen(() => Promise.resolve(Screen))).toBe(Screen);
    expect(sessionStorage.getItem('clinic.reloaded-for-update')).toBeNull();
  });
});
