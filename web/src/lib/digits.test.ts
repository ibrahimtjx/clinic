import { describe, expect, it } from 'vitest';

import { onlyDigits, toLatinDigits } from './digits';

describe('digits from any keyboard', () => {
  it('keeps Arabic and Persian digits as 0-9', () => {
    expect(onlyDigits('١٢٣٤')).toBe('1234');
    expect(onlyDigits('۵۶۷۸')).toBe('5678');
    expect(onlyDigits('12-٣4 x', 3)).toBe('123');
    expect(toLatinDigits('050 ١٢٣')).toBe('050 123');
  });
});
