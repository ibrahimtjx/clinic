/** The shortcut key's name: ⌘ on a Mac (where 'mod' shortcuts use Command), Ctrl elsewhere. */
export const MOD = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent) ? '⌘' : 'Ctrl';
