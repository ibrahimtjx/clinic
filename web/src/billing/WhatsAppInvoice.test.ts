import { describe, expect, it } from 'vitest';

import ar from '../i18n/ar.json';
import en from '../i18n/en.json';
import { invoiceMessage } from './WhatsAppInvoice';

const inv = { invoice_no: 'INV-2026-000012', issued_at: '2026-12-02T09:30:00Z', total: '1150', vat: '150', buyer_name_ar: 'خالد العنزي', buyer_name_en: 'Khalid Alanazi' };
const clinic = { name_ar: 'فيرتيكا', name_en: 'Vertica' };

describe('invoiceMessage', () => {
  it('fills the Arabic message and says the invoice is below', () => {
    const text = invoiceMessage(inv, 'ar', clinic, ar.whatsapp.invoiceText);
    expect(text).toContain('خالد العنزي');
    expect(text).toContain('INV-2026-000012');
    expect(text).toContain('1150.00');
    expect(text).toContain('150.00');
    expect(text).toContain('فيرتيكا');
    expect(text).toContain('تجد الفاتورة أدناه');
  });
  it('uses the English name in English', () => {
    const text = invoiceMessage(inv, 'en', clinic, en.whatsapp.invoiceText);
    expect(text).toContain('Hello Khalid Alanazi');
    expect(text).toContain('Vertica');
    expect(text).toContain('Your invoice is below.');
  });
});
