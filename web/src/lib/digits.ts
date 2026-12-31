const AR = '٠١٢٣٤٥٦٧٨٩';
const FA = '۰۱۲۳۴۵۶۷۸۹';

/** Arabic-Indic and Persian digits (from an Arabic keyboard) as 0-9; everything else unchanged. */
export function toLatinDigits(s: string): string {
  return s.replace(/[٠-٩۰-۹]/g, (d) => String(AR.indexOf(d) >= 0 ? AR.indexOf(d) : FA.indexOf(d)));
}

/** Only the digits, whichever keyboard typed them (a PIN or ID number typed as ١٢٣٤ used to vanish). */
export function onlyDigits(s: string, max?: number): string {
  const d = toLatinDigits(s).replace(/[^0-9]/g, '');
  return max === undefined ? d : d.slice(0, max);
}
