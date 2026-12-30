import { render, screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';

import { useOnChange } from './useOnChange';

function Form({ record }: { record: string }) {
  const [value, setValue] = useState(`start ${record}`);
  useOnChange(record, () => setValue(`start ${record}`));
  return <output data-testid="v">{value}</output>;
}

describe('useOnChange', () => {
  it('resets in the same render the new record is shown, not after', () => {
    const { rerender } = render(<Form record="a" />);
    expect(screen.getByTestId('v').textContent).toBe('start a');
    rerender(<Form record="b" />);
    expect(screen.getByTestId('v').textContent).toBe('start b');
    rerender(<Form record="b" />);
    expect(screen.getByTestId('v').textContent).toBe('start b');
  });
});
