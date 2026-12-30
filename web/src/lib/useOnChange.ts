import { useState } from 'react';

/**
 * Runs `onChange` while rendering when `key` changes (e.g. a drawer opened for another record).
 * A form reset in an effect runs only after the drawer is on screen, so it could wipe what was
 * already typed in that moment (seen in the e2e runs); here the reset happens before anything shows.
 * `onChange` may only set this component's own state.
 */
export function useOnChange(key: unknown, onChange: () => void): void {
  const [seen, setSeen] = useState(key);
  if (!Object.is(seen, key)) {
    setSeen(key);
    onChange();
  }
}
