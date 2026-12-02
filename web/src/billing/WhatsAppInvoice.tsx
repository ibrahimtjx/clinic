import { Alert, Button, Group, Modal, SegmentedControl, Stack, Text, Tooltip } from '@mantine/core';
import { IconBrandWhatsapp, IconFileDownload } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { usePrefs } from '../app/preferences';
import { formatDate } from '../lib/format';
import { savePdf } from '../lib/print';
import { fillTemplate, openWhatsApp, waLink, waNumber } from '../lib/whatsapp';
import { useClinicInfo } from '../master/queries';
import { usePatient } from '../patients/queries';
import type { Invoice } from './ledgerTypes';

/** The message sent with an invoice; the PDF is attached by hand below it (owner, 2026-12-02). */
export function invoiceMessage(
  inv: Pick<Invoice, 'invoice_no' | 'issued_at' | 'total' | 'vat' | 'buyer_name_ar' | 'buyer_name_en'>,
  language: 'ar' | 'en',
  clinic: { name_ar: string; name_en: string } | undefined,
  template: string,
): string {
  const ar = language === 'ar';
  return fillTemplate(template, {
    patient: ar ? inv.buyer_name_ar : inv.buyer_name_en || inv.buyer_name_ar,
    no: inv.invoice_no,
    date: formatDate(inv.issued_at, language, 'latn'),
    total: Number(inv.total).toFixed(2),
    vat: Number(inv.vat).toFixed(2),
    clinic: clinic ? (ar ? clinic.name_ar || clinic.name_en : clinic.name_en || clinic.name_ar) : '',
  });
}

/** "Send by WhatsApp": save the invoice PDF, then open the patient's chat with the message ready. */
export function WhatsAppInvoiceButton({ invoice }: { invoice: Invoice }) {
  const { t, i18n } = useTranslation();
  const { lang } = usePrefs();
  const patient = usePatient(invoice.patient_id);
  const clinic = useClinicInfo();
  const [open, setOpen] = useState(false);
  const [language, setLanguage] = useState<'ar' | 'en'>(lang === 'en' ? 'en' : 'ar');
  const number = waNumber(patient.data?.mobile);
  const button = (
    <Button variant="light" color="green" leftSection={<IconBrandWhatsapp size={16} />} disabled={!number} onClick={() => setOpen(true)} data-testid="wa-invoice">
      {t('whatsapp.sendInvoice')}
    </Button>
  );
  const text = invoiceMessage(invoice, language, clinic.data, i18n.getFixedT(language)('whatsapp.invoiceText'));
  return (
    <>
      {number ? (
        button
      ) : (
        <Tooltip label={t('whatsapp.noMobile')}>
          <span>{button}</span>
        </Tooltip>
      )}
      <Modal opened={open} onClose={() => setOpen(false)} title={t('whatsapp.sendInvoice')}>
        <Stack>
          <SegmentedControl
            value={language}
            onChange={(v) => setLanguage(v as 'ar' | 'en')}
            data={[
              { value: 'ar', label: 'العربية' },
              { value: 'en', label: 'English' },
            ]}
          />
          <Alert variant="light" color="neutral">
            <Text size="sm" style={{ whiteSpace: 'pre-wrap' }} dir={language === 'ar' ? 'rtl' : 'ltr'} data-testid="wa-invoice-text">
              {text}
            </Text>
          </Alert>
          <Text size="xs" c="dimmed">
            {t('whatsapp.invoiceHow')}
          </Text>
          <Group grow>
            <Button variant="default" leftSection={<IconFileDownload size={16} />} onClick={() => void savePdf(`/print/invoice/${invoice.id}`, invoice.invoice_no)} data-testid="wa-invoice-pdf">
              {t('whatsapp.savePdf')}
            </Button>
            <Button color="green" leftSection={<IconBrandWhatsapp size={16} />} onClick={() => number && void openWhatsApp(waLink(number, text))} data-testid="wa-invoice-open">
              {t('whatsapp.openChat')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
