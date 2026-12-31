import { MantineProvider } from '@mantine/core';
import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';

import '../i18n';
import { SecretInput } from './SecretInput';

function Box() {
  const [v, setV] = useState('');
  return <SecretInput label="password" value={v} onChange={(e) => setV(e.currentTarget.value)} data-testid="pw" />;
}

describe('password box warnings', () => {
  it('warns when the keyboard types Arabic letters', () => {
    render(<MantineProvider><Box /></MantineProvider>);
    expect(screen.queryByTestId('keyboard-warning')).toBeNull();
    fireEvent.change(screen.getByTestId('pw'), { target: { value: 'شسيب' } });
    expect(screen.getByTestId('keyboard-warning')).toBeTruthy();
    fireEvent.change(screen.getByTestId('pw'), { target: { value: 'asdf' } });
    expect(screen.queryByTestId('keyboard-warning')).toBeNull();
  });

  it('warns when Caps Lock is on', () => {
    render(<MantineProvider><Box /></MantineProvider>);
    fireEvent.keyUp(screen.getByTestId('pw'), { key: 'A', modifierCapsLock: true });
    expect(screen.getByTestId('keyboard-warning')).toBeTruthy();
    fireEvent.keyUp(screen.getByTestId('pw'), { key: 'a', modifierCapsLock: false });
    expect(screen.queryByTestId('keyboard-warning')).toBeNull();
  });
});
