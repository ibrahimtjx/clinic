import { ActionIcon, Alert, Anchor, Badge, Button, Card, Checkbox, Group, Modal, NumberInput, Select, SimpleGrid, Skeleton, Stack, Switch, Table, Tabs, Text, TextInput, Textarea, Title, Tooltip } from '@mantine/core';
import { DateInput } from '@mantine/dates';
import { notifications } from '@mantine/notifications';
import { IconArrowBackUp, IconArrowsExchange, IconBook2, IconCalculator, IconChartPie, IconId, IconLock, IconPlus, IconReceipt, IconReportMoney, IconTrash, IconWallet } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import dayjs from 'dayjs';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams } from 'react-router';

import { usePrefs } from '../app/preferences';
import { useAuth } from '../auth/AuthProvider';
import { EmptyState } from '../components/EmptyState';
import { api } from '../lib/api';
import { errorMessage } from '../lib/errors';
import { formatDate, formatMoney, parseTypedDate } from '../lib/format';
import { fromCents, toCents } from '../lib/money';
import { useCatalog } from '../reports/ReportsPage';
import { EmployeesTab, PayrollTab } from './PayrollTabs';
import { ACCOUNT_TYPES, PAID_FROM_KEYS, REVERSIBLE, type Account, type AccountType, type Entry, type Expense, type Overview } from './types';

const TABS = ['overview', 'journal', 'expenses', 'payroll', 'employees', 'accounts', 'reports', 'settings'] as const;
const today = () => dayjs().format('YYYY-MM-DD');

const useAccounts = () => useQuery({ queryKey: ['accounting', 'accounts'], queryFn: () => api<Account[]>('/accounting/accounts') });
const accountLabel = (a: Pick<Account, 'code' | 'name_ar' | 'name_en'>, lang: string) => `${a.code} · ${lang === 'en' ? a.name_en || a.name_ar : a.name_ar}`;

function useRefresh() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: ['accounting'] });
}

/** Accounting (owner, 2026-12-02): the clinic's books, for admin, the manager and the accountant. */
export function AccountingPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { tab } = useParams();
  const { can } = useAuth();
  const current = TABS.includes(tab as never) ? (tab as string) : 'overview';
  if (!can('accounting.view')) return <Alert color="red" data-testid="forbidden">{t('errors.forbidden')}</Alert>;
  const icons = { overview: IconChartPie, journal: IconBook2, expenses: IconReceipt, payroll: IconCalculator, employees: IconId, accounts: IconWallet, reports: IconReportMoney, settings: IconLock };
  return (
    <Stack>
      <Title order={1}>{t('nav.accounting')}</Title>
      <Tabs value={current} onChange={(v) => v && navigate(`/accounting/${v}`, { replace: true })} keepMounted={false}>
        <Tabs.List>
          {TABS.map((k) => {
            const I = icons[k];
            return (
              <Tabs.Tab key={k} value={k} leftSection={<I size={16} />} data-testid={`acc-tab-${k}`}>
                {t(`accounting.tabs.${k}`)}
              </Tabs.Tab>
            );
          })}
        </Tabs.List>
        <Tabs.Panel value="overview" pt="md">
          <OverviewTab />
        </Tabs.Panel>
        <Tabs.Panel value="journal" pt="md">
          <JournalTab />
        </Tabs.Panel>
        <Tabs.Panel value="expenses" pt="md">
          <ExpensesTab />
        </Tabs.Panel>
        <Tabs.Panel value="payroll" pt="md">
          <PayrollTab />
        </Tabs.Panel>
        <Tabs.Panel value="employees" pt="md">
          <EmployeesTab />
        </Tabs.Panel>
        <Tabs.Panel value="accounts" pt="md">
          <AccountsTab />
        </Tabs.Panel>
        <Tabs.Panel value="reports" pt="md">
          <ReportsTab />
        </Tabs.Panel>
        <Tabs.Panel value="settings" pt="md">
          <SettingsTab />
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}

// ---------------------------------------------------------------- overview
function Figure({ label, value, testid, color }: { label: string; value: string; testid: string; color?: string }) {
  const { lang, digits } = usePrefs();
  return (
    <Card withBorder padding="sm">
      <Text size="xs" c="dimmed">
        {label}
      </Text>
      <Title order={4} c={color} data-testid={testid}>
        {formatMoney(value, lang, digits)}
      </Title>
    </Card>
  );
}

function OverviewTab() {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ['accounting', 'overview'], queryFn: () => api<Overview>('/accounting/overview') });
  const [open, setOpen] = useState<'expense' | 'transfer' | 'entry' | null>(null);
  if (q.isPending) return <Skeleton height={240} />;
  if (q.isError) return <Alert color="red">{errorMessage(t, q.error, lang)}</Alert>;
  const o = q.data;
  return (
    <Stack>
      {can('accounting.edit') && (
        <Group>
          <Button leftSection={<IconPlus size={16} />} onClick={() => setOpen('expense')} data-testid="new-expense">
            {t('accounting.newExpense')}
          </Button>
          <Button variant="light" leftSection={<IconArrowsExchange size={16} />} onClick={() => setOpen('transfer')} data-testid="new-transfer">
            {t('accounting.transfer')}
          </Button>
          <Button variant="default" leftSection={<IconBook2 size={16} />} onClick={() => setOpen('entry')} data-testid="new-entry">
            {t('accounting.newEntry')}
          </Button>
        </Group>
      )}
      <Text fw={600}>{t('accounting.moneyNow')}</Text>
      <SimpleGrid cols={{ base: 2, sm: 3, lg: 4 }}>
        <Figure label={t('accounting.cash')} value={o.cash} testid="ov-cash" />
        <Figure label={t('accounting.card')} value={o.card} testid="ov-card" />
        <Figure label={t('accounting.bank')} value={o.bank} testid="ov-bank" />
        <Figure label={t('accounting.vatPayable')} value={o.vat_payable} testid="ov-vat" />
        <Figure label={t('accounting.patientAr')} value={o.patient_ar} testid="ov-ar" />
        <Figure label={t('accounting.insuranceAr')} value={o.insurance_ar} testid="ov-ins" />
        <Figure label={t('accounting.deposits')} value={o.patient_deposits} testid="ov-dep" />
      </SimpleGrid>
      <Text fw={600}>{t('accounting.thisMonth')}</Text>
      <SimpleGrid cols={{ base: 1, sm: 3 }}>
        <Figure label={t('accounting.revenue')} value={o.month_revenue} testid="ov-rev" />
        <Figure label={t('accounting.expensesTotal')} value={o.month_expenses} testid="ov-exp" />
        <Figure label={t('accounting.profit')} value={o.month_profit} testid="ov-profit" color={toCents(o.month_profit) < 0 ? 'red' : 'green'} />
      </SimpleGrid>
      <Text size="xs" c="dimmed">
        {t('accounting.overviewHint')}
        {o.lock_date && ` ${t('accounting.lockedUntil', { date: formatDate(o.lock_date, lang, digits) })}`}
      </Text>
      {open === 'expense' && <ExpenseModal onClose={() => setOpen(null)} />}
      {open === 'transfer' && <TransferModal onClose={() => setOpen(null)} />}
      {open === 'entry' && <EntryModal onClose={() => setOpen(null)} />}
    </Stack>
  );
}

// ---------------------------------------------------------------- journal
function JournalTab() {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const { can } = useAuth();
  const [from, setFrom] = useState(dayjs().startOf('month').format('YYYY-MM-DD'));
  const [to, setTo] = useState(today());
  const [search, setSearch] = useState('');
  const [source, setSource] = useState<string | null>(null);
  const [shown, setShown] = useState<number | null>(null);
  const [open, setOpen] = useState<'transfer' | 'entry' | null>(null);
  const q = useQuery({
    queryKey: ['accounting', 'entries', from, to, search, source],
    queryFn: () => api<Entry[]>('/accounting/entries', { query: { date_from: from, date_to: to, q: search || undefined, source: source || undefined } }),
  });
  const sources = ['invoice', 'credit_note', 'receipt', 'expense', 'transfer', 'manual', 'opening', 'payroll'];
  return (
    <Stack>
      <Group align="flex-end">
        <DateInput label={t('accounting.from')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={dayjs(from).toDate()} onChange={(d) => d && setFrom(dayjs(d).format('YYYY-MM-DD'))} w={150} />
        <DateInput label={t('accounting.to')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={dayjs(to).toDate()} onChange={(d) => d && setTo(dayjs(d).format('YYYY-MM-DD'))} w={150} />
        <Select label={t('accounting.source')} data={sources.map((s) => ({ value: s, label: t(`accounting.sources.${s}`) }))} value={source} onChange={setSource} clearable placeholder={t('reports.all')} w={170} />
        <TextInput label={t('common.search')} value={search} onChange={(e) => setSearch(e.currentTarget.value)} w={200} data-testid="journal-search" />
        {can('accounting.edit') && (
          <>
            <Button variant="light" leftSection={<IconArrowsExchange size={16} />} onClick={() => setOpen('transfer')}>
              {t('accounting.transfer')}
            </Button>
            <Button variant="default" leftSection={<IconPlus size={16} />} onClick={() => setOpen('entry')}>
              {t('accounting.newEntry')}
            </Button>
          </>
        )}
      </Group>
      {q.isPending ? (
        <Skeleton height={200} />
      ) : q.isError ? (
        <Alert color="red">{errorMessage(t, q.error, lang)}</Alert>
      ) : !q.data.length ? (
        <Card>
          <EmptyState icon={IconBook2} title={t('accounting.noEntries')} hint="" />
        </Card>
      ) : (
        <Card padding={0}>
          <Table.ScrollContainer minWidth={760}>
            <Table highlightOnHover data-testid="journal">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('sample.date')}</Table.Th>
                  <Table.Th>{t('accounting.entryNo')}</Table.Th>
                  <Table.Th>{t('accounting.description')}</Table.Th>
                  <Table.Th>{t('accounting.source')}</Table.Th>
                  <Table.Th ta="end">{t('accounting.amount')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {q.data.map((e) => (
                  <Table.Tr key={e.id} style={{ cursor: 'pointer' }} onClick={() => setShown(e.id)}>
                    <Table.Td>{formatDate(e.entry_date, lang, digits)}</Table.Td>
                    <Table.Td dir="ltr">{e.entry_no}</Table.Td>
                    <Table.Td>
                      {e.description}{' '}
                      {e.reversed_by_no && (
                        <Badge size="xs" color="orange">
                          {t('accounting.reversed')}
                        </Badge>
                      )}
                    </Table.Td>
                    <Table.Td>
                      <Badge variant="light">{t(`accounting.sources.${e.source}`)}</Badge>
                    </Table.Td>
                    <Table.Td ta="end">{formatMoney(e.amount, lang, digits)}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Card>
      )}
      {shown !== null && <EntryView id={shown} onClose={() => setShown(null)} />}
      {open === 'transfer' && <TransferModal onClose={() => setOpen(null)} />}
      {open === 'entry' && <EntryModal onClose={() => setOpen(null)} />}
    </Stack>
  );
}

function EntryView({ id, onClose }: { id: number; onClose: () => void }) {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const { can } = useAuth();
  const refresh = useRefresh();
  const q = useQuery({ queryKey: ['accounting', 'entry', id], queryFn: () => api<Entry>(`/accounting/entries/${id}`) });
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const e = q.data;
  const reverse = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/accounting/entries/${id}/reverse`, { method: 'POST', body: { reason } });
      refresh();
      notifications.show({ color: 'green', message: t('accounting.reversedDone') });
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened onClose={onClose} title={e ? `${t('accounting.entry')} ${e.entry_no}` : t('accounting.entry')} size="xl">
      {!e ? (
        <Skeleton height={160} />
      ) : (
        <Stack data-testid="entry-view">
          <Group gap="xs">
            <Text size="sm">{formatDate(e.entry_date, lang, digits)}</Text>
            <Badge variant="light">{t(`accounting.sources.${e.source}`)}</Badge>
            {e.created_by_name && (
              <Text size="xs" c="dimmed">
                {e.created_by_name}
              </Text>
            )}
          </Group>
          <Text>{e.description}</Text>
          <Table>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('accounting.account')}</Table.Th>
                <Table.Th>{t('accounting.memo')}</Table.Th>
                <Table.Th ta="end">{t('accounting.debit')}</Table.Th>
                <Table.Th ta="end">{t('accounting.credit')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {e.lines.map((l, i) => (
                <Table.Tr key={i}>
                  <Table.Td>{accountLabel({ code: l.account_code, name_ar: l.account_name_ar, name_en: l.account_name_en }, lang)}</Table.Td>
                  <Table.Td fz="sm">{l.memo}</Table.Td>
                  <Table.Td ta="end">{toCents(l.debit) ? formatMoney(l.debit, lang, digits) : ''}</Table.Td>
                  <Table.Td ta="end">{toCents(l.credit) ? formatMoney(l.credit, lang, digits) : ''}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
          {e.reversed_by_no && <Alert color="orange">{t('accounting.reversedBy', { no: e.reversed_by_no })}</Alert>}
          {!REVERSIBLE.includes(e.source) && <Text size="xs" c="dimmed">{t('accounting.fromDocument')}</Text>}
          {can('accounting.edit') && REVERSIBLE.includes(e.source) && !e.reverses_id && !e.reversed_by_id && (
            <Group align="flex-end">
              <TextInput label={t('ledger.reason')} value={reason} onChange={(ev) => setReason(ev.currentTarget.value)} style={{ flex: 1 }} data-testid="reverse-reason" />
              <Button color="red" variant="light" leftSection={<IconArrowBackUp size={16} />} disabled={reason.trim().length < 3} loading={busy} onClick={() => void reverse()} data-testid="reverse-entry">
                {t('accounting.reverse')}
              </Button>
            </Group>
          )}
          {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
        </Stack>
      )}
    </Modal>
  );
}

interface DraftLine {
  key: number;
  account_id: string | null;
  debit: string;
  credit: string;
  memo: string;
}

function EntryModal({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const refresh = useRefresh();
  const accounts = useAccounts();
  const [date, setDate] = useState(today());
  const [description, setDescription] = useState('');
  const [opening, setOpening] = useState(false);
  const [lines, setLines] = useState<DraftLine[]>([
    { key: 1, account_id: null, debit: '', credit: '', memo: '' },
    { key: 2, account_id: null, debit: '', credit: '', memo: '' },
  ]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const options = (accounts.data ?? []).filter((a) => a.is_active).map((a) => ({ value: String(a.id), label: accountLabel(a, lang) }));
  const set = (key: number, patch: Partial<DraftLine>) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  const debit = lines.reduce((s, l) => s + toCents(l.debit || '0'), 0);
  const credit = lines.reduce((s, l) => s + toCents(l.credit || '0'), 0);
  const valid = description.trim().length >= 3 && debit > 0 && debit === credit && lines.every((l) => !(toCents(l.debit || '0') || toCents(l.credit || '0')) || l.account_id);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api('/accounting/entries', {
        method: 'POST',
        body: {
          entry_date: date,
          description,
          opening,
          lines: lines.filter((l) => l.account_id && (toCents(l.debit || '0') || toCents(l.credit || '0'))).map((l) => ({ account_id: Number(l.account_id), debit: l.debit || '0', credit: l.credit || '0', memo: l.memo })),
        },
      });
      refresh();
      notifications.show({ color: 'green', message: t('accounting.entrySaved') });
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened onClose={onClose} title={t('accounting.newEntry')} size="xl" closeOnClickOutside={false}>
      <Stack>
        <Group align="flex-end">
          <DateInput label={t('sample.date')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={dayjs(date).toDate()} onChange={(d) => d && setDate(dayjs(d).format('YYYY-MM-DD'))} w={150} />
          <TextInput label={t('accounting.description')} value={description} onChange={(e) => setDescription(e.currentTarget.value)} style={{ flex: 1 }} data-testid="entry-description" />
        </Group>
        <Checkbox label={t('accounting.openingBalances')} checked={opening} onChange={(e) => setOpening(e.currentTarget.checked)} />
        <Table>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>{t('accounting.account')}</Table.Th>
              <Table.Th w={130}>{t('accounting.debit')}</Table.Th>
              <Table.Th w={130}>{t('accounting.credit')}</Table.Th>
              <Table.Th>{t('accounting.memo')}</Table.Th>
              <Table.Th w={40} />
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {lines.map((l, i) => (
              <Table.Tr key={l.key}>
                <Table.Td>
                  <Select size="xs" data={options} value={l.account_id} onChange={(v) => set(l.key, { account_id: v })} searchable data-testid={`entry-account-${i}`} />
                </Table.Td>
                <Table.Td>
                  <NumberInput size="xs" value={l.debit} onChange={(v) => set(l.key, { debit: String(v), credit: '' })} min={0} decimalScale={2} hideControls dir="ltr" data-testid={`entry-debit-${i}`} />
                </Table.Td>
                <Table.Td>
                  <NumberInput size="xs" value={l.credit} onChange={(v) => set(l.key, { credit: String(v), debit: '' })} min={0} decimalScale={2} hideControls dir="ltr" data-testid={`entry-credit-${i}`} />
                </Table.Td>
                <Table.Td>
                  <TextInput size="xs" value={l.memo} onChange={(e) => set(l.key, { memo: e.currentTarget.value })} />
                </Table.Td>
                <Table.Td>
                  {lines.length > 2 && (
                    <ActionIcon variant="subtle" color="red" onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))} aria-label={t('common.delete')}>
                      <IconTrash size={14} />
                    </ActionIcon>
                  )}
                </Table.Td>
              </Table.Tr>
            ))}
            <Table.Tr>
              <Table.Td>
                <Button size="xs" variant="subtle" leftSection={<IconPlus size={14} />} onClick={() => setLines((ls) => [...ls, { key: Date.now(), account_id: null, debit: '', credit: '', memo: '' }])}>
                  {t('accounting.addLine')}
                </Button>
              </Table.Td>
              <Table.Td fw={600}>{formatMoney(fromCents(debit), lang, digits)}</Table.Td>
              <Table.Td fw={600}>{formatMoney(fromCents(credit), lang, digits)}</Table.Td>
              <Table.Td colSpan={2}>
                {debit !== credit && (
                  <Text size="sm" c="red" data-testid="entry-difference">
                    {t('accounting.difference', { amount: formatMoney(fromCents(Math.abs(debit - credit)), lang, digits) })}
                  </Text>
                )}
              </Table.Td>
            </Table.Tr>
          </Table.Tbody>
        </Table>
        {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void save()} disabled={!valid} loading={busy} data-testid="save-entry">
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function TransferModal({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const { lang } = usePrefs();
  const refresh = useRefresh();
  const accounts = useAccounts();
  const byKey = (k: string) => accounts.data?.find((a) => a.system_key === k);
  const [date, setDate] = useState(today());
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const [amount, setAmount] = useState<string>('');
  const [memo, setMemo] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const options = (accounts.data ?? []).filter((a) => a.is_active && a.type !== 'revenue' && a.type !== 'expense').map((a) => ({ value: String(a.id), label: accountLabel(a, lang) }));
  const src = from ?? (byKey('cash') ? String(byKey('cash')!.id) : null);
  const dst = to ?? (byKey('bank') ? String(byKey('bank')!.id) : null);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api('/accounting/transfers', { method: 'POST', body: { entry_date: date, from_account_id: Number(src), to_account_id: Number(dst), amount, memo } });
      refresh();
      notifications.show({ color: 'green', message: t('accounting.entrySaved') });
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened onClose={onClose} title={t('accounting.transfer')}>
      <Stack>
        <Text size="sm" c="dimmed">
          {t('accounting.transferHint')}
        </Text>
        <DateInput label={t('sample.date')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={dayjs(date).toDate()} onChange={(d) => d && setDate(dayjs(d).format('YYYY-MM-DD'))} />
        <Select label={t('accounting.from')} data={options} value={src} onChange={setFrom} searchable data-testid="transfer-from" />
        <Select label={t('accounting.to')} data={options} value={dst} onChange={setTo} searchable data-testid="transfer-to" />
        <NumberInput label={t('accounting.amount')} value={amount} onChange={(v) => setAmount(String(v))} min={0} decimalScale={2} hideControls dir="ltr" data-testid="transfer-amount" />
        <TextInput label={t('accounting.memo')} value={memo} onChange={(e) => setMemo(e.currentTarget.value)} />
        {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void save()} disabled={!src || !dst || src === dst || !(Number(amount) > 0)} loading={busy} data-testid="save-transfer">
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// ---------------------------------------------------------------- expenses
function ExpensesTab() {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const { can } = useAuth();
  const refresh = useRefresh();
  const [from, setFrom] = useState(dayjs().startOf('month').format('YYYY-MM-DD'));
  const [to, setTo] = useState(today());
  const [adding, setAdding] = useState(false);
  const [cancelling, setCancelling] = useState<Expense | null>(null);
  const q = useQuery({ queryKey: ['accounting', 'expenses', from, to], queryFn: () => api<Expense[]>('/accounting/expenses', { query: { date_from: from, date_to: to } }) });
  const live = (q.data ?? []).filter((x) => !x.cancelled_at);
  const total = live.reduce((s, x) => s + toCents(x.total), 0);
  return (
    <Stack>
      <Group align="flex-end">
        <DateInput label={t('accounting.from')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={dayjs(from).toDate()} onChange={(d) => d && setFrom(dayjs(d).format('YYYY-MM-DD'))} w={150} />
        <DateInput label={t('accounting.to')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={dayjs(to).toDate()} onChange={(d) => d && setTo(dayjs(d).format('YYYY-MM-DD'))} w={150} />
        {can('accounting.edit') && (
          <Button leftSection={<IconPlus size={16} />} onClick={() => setAdding(true)} data-testid="add-expense">
            {t('accounting.newExpense')}
          </Button>
        )}
        <Text ms="auto" fw={600} data-testid="expenses-total">
          {t('accounting.periodTotal', { amount: formatMoney(fromCents(total), lang, digits) })}
        </Text>
      </Group>
      {q.isPending ? (
        <Skeleton height={200} />
      ) : q.isError ? (
        <Alert color="red">{errorMessage(t, q.error, lang)}</Alert>
      ) : !q.data.length ? (
        <Card>
          <EmptyState icon={IconReceipt} title={t('accounting.noExpenses')} hint={t('accounting.noExpensesHint')} />
        </Card>
      ) : (
        <Card padding={0}>
          <Table.ScrollContainer minWidth={900}>
            <Table data-testid="expenses">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('sample.date')}</Table.Th>
                  <Table.Th>{t('accounting.category')}</Table.Th>
                  <Table.Th>{t('accounting.supplier')}</Table.Th>
                  <Table.Th>{t('accounting.supplierInvoice')}</Table.Th>
                  <Table.Th>{t('accounting.paidFrom')}</Table.Th>
                  <Table.Th ta="end">{t('accounting.net')}</Table.Th>
                  <Table.Th ta="end">{t('accounting.vat')}</Table.Th>
                  <Table.Th ta="end">{t('accounting.total')}</Table.Th>
                  <Table.Th />
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {q.data.map((x) => (
                  <Table.Tr key={x.id} c={x.cancelled_at ? 'dimmed' : undefined} td={x.cancelled_at ? 'line-through' : undefined}>
                    <Table.Td>{formatDate(x.expense_date, lang, digits)}</Table.Td>
                    <Table.Td>{lang === 'en' ? x.account_name_en || x.account_name_ar : x.account_name_ar}</Table.Td>
                    <Table.Td>
                      {x.supplier_name}
                      {x.description && (
                        <Text size="xs" c="dimmed">
                          {x.description}
                        </Text>
                      )}
                    </Table.Td>
                    <Table.Td dir="ltr">{x.supplier_invoice_no}</Table.Td>
                    <Table.Td>{lang === 'en' ? x.paid_from_name_en || x.paid_from_name_ar : x.paid_from_name_ar}</Table.Td>
                    <Table.Td ta="end">{formatMoney(x.net, lang, digits)}</Table.Td>
                    <Table.Td ta="end">{formatMoney(x.vat, lang, digits)}</Table.Td>
                    <Table.Td ta="end" fw={600}>
                      {formatMoney(x.total, lang, digits)}
                    </Table.Td>
                    <Table.Td>
                      {x.cancelled_at ? (
                        <Tooltip label={x.cancel_reason}>
                          <Badge color="red" variant="light">
                            {t('accounting.cancelled')}
                          </Badge>
                        </Tooltip>
                      ) : (
                        can('accounting.edit') && (
                          <ActionIcon variant="subtle" color="red" onClick={() => setCancelling(x)} aria-label={t('accounting.cancelExpense')} data-testid={`cancel-expense-${x.id}`}>
                            <IconTrash size={16} />
                          </ActionIcon>
                        )
                      )}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Card>
      )}
      {adding && <ExpenseModal onClose={() => setAdding(false)} />}
      {cancelling && (
        <ReasonModal
          title={t('accounting.cancelExpense')}
          onClose={() => setCancelling(null)}
          onSubmit={async (reason) => {
            await api(`/accounting/expenses/${cancelling.id}/cancel`, { method: 'POST', body: { reason } });
            refresh();
          }}
        />
      )}
    </Stack>
  );
}

function ReasonModal({ title, onClose, onSubmit }: { title: string; onClose: () => void; onSubmit: (reason: string) => Promise<void> }) {
  const { t } = useTranslation();
  const { lang } = usePrefs();
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <Modal opened onClose={onClose} title={title}>
      <Stack>
        <Textarea label={t('ledger.reason')} value={reason} onChange={(e) => setReason(e.currentTarget.value)} data-testid="cancel-reason" />
        {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.close')}
          </Button>
          <Button
            color="red"
            disabled={reason.trim().length < 3}
            loading={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await onSubmit(reason);
                onClose();
              } catch (e) {
                setError(e);
              } finally {
                setBusy(false);
              }
            }}
            data-testid="confirm-cancel"
          >
            {t('accounting.confirm')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function ExpenseModal({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const refresh = useRefresh();
  const accounts = useAccounts();
  const [form, setForm] = useState({ date: today(), account_id: null as string | null, paid_from_id: null as string | null, supplier: '', vatNo: '', invoiceNo: '', description: '', net: '', vat: '' });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const set = (patch: Partial<typeof form>) => setForm((f) => ({ ...f, ...patch }));
  const list = accounts.data ?? [];
  const categories = list.filter((a) => a.is_active && a.is_expense_category).map((a) => ({ value: String(a.id), label: accountLabel(a, lang) }));
  const others = list.filter((a) => a.is_active && !a.is_expense_category && (a.type === 'expense' || a.type === 'asset') && !a.system_key).map((a) => ({ value: String(a.id), label: accountLabel(a, lang) }));
  const payFrom = list.filter((a) => a.system_key && PAID_FROM_KEYS.includes(a.system_key)).map((a) => ({ value: String(a.id), label: accountLabel(a, lang) }));
  const bank = list.find((a) => a.system_key === 'bank');
  const paidFrom = form.paid_from_id ?? (bank ? String(bank.id) : null);
  const total = toCents(form.net || '0') + toCents(form.vat || '0');
  const vatNoOk = !toCents(form.vat || '0') || /^\d{15}$/.test(form.vatNo);
  const valid = !!form.account_id && !!paidFrom && total > 0 && vatNoOk;
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api('/accounting/expenses', {
        method: 'POST',
        body: {
          expense_date: form.date,
          account_id: Number(form.account_id),
          paid_from_id: Number(paidFrom),
          supplier_name: form.supplier,
          supplier_vat_no: form.vatNo,
          supplier_invoice_no: form.invoiceNo,
          description: form.description,
          net: form.net || '0',
          vat: form.vat || '0',
        },
      });
      refresh();
      notifications.show({ color: 'green', message: t('accounting.expenseSaved') });
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened onClose={onClose} title={t('accounting.newExpense')} size="lg" closeOnClickOutside={false}>
      <Stack data-testid="expense-form">
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <DateInput label={t('sample.date')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={dayjs(form.date).toDate()} onChange={(d) => d && set({ date: dayjs(d).format('YYYY-MM-DD') })} required />
          <Select
            label={t('accounting.category')}
            data={[
              { group: t('accounting.categories'), items: categories },
              { group: t('accounting.otherAccounts'), items: others },
            ]}
            value={form.account_id}
            onChange={(v) => set({ account_id: v })}
            searchable
            required
            data-testid="expense-category"
          />
          <TextInput label={t('accounting.supplier')} value={form.supplier} onChange={(e) => set({ supplier: e.currentTarget.value })} data-testid="expense-supplier" />
          <TextInput label={t('accounting.supplierInvoice')} value={form.invoiceNo} onChange={(e) => set({ invoiceNo: e.currentTarget.value })} />
          <NumberInput label={t('accounting.netAmount')} value={form.net} onChange={(v) => set({ net: String(v) })} min={0} decimalScale={2} hideControls dir="ltr" required data-testid="expense-net" />
          <Group align="flex-end" gap="xs" wrap="nowrap">
            <NumberInput label={t('accounting.vat')} value={form.vat} onChange={(v) => set({ vat: String(v) })} min={0} decimalScale={2} hideControls dir="ltr" style={{ flex: 1 }} data-testid="expense-vat" />
            <Button variant="default" size="sm" onClick={() => set({ vat: fromCents(Math.round(toCents(form.net || '0') * 0.15)) })} data-testid="expense-vat-15">
              15%
            </Button>
          </Group>
          <TextInput label={t('accounting.supplierVatNo')} value={form.vatNo} onChange={(e) => set({ vatNo: e.currentTarget.value.replace(/\D/g, '').slice(0, 15) })} error={vatNoOk ? undefined : t('accounting.vatNoNeeded')} dir="ltr" data-testid="expense-vat-no" />
          <Select label={t('accounting.paidFrom')} data={payFrom} value={paidFrom} onChange={(v) => set({ paid_from_id: v })} required />
        </SimpleGrid>
        <Textarea label={t('accounting.description')} value={form.description} onChange={(e) => set({ description: e.currentTarget.value })} />
        <Text fw={600}>{t('accounting.totalWithVat', { amount: formatMoney(fromCents(total), lang, digits) })}</Text>
        {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void save()} disabled={!valid} loading={busy} data-testid="save-expense">
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// ---------------------------------------------------------------- chart of accounts
function AccountsTab() {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const { can } = useAuth();
  const q = useAccounts();
  const [editing, setEditing] = useState<Account | 'new' | null>(null);
  if (q.isPending) return <Skeleton height={300} />;
  if (q.isError) return <Alert color="red">{errorMessage(t, q.error, lang)}</Alert>;
  return (
    <Stack>
      {can('accounting.edit') && (
        <Group>
          <Button leftSection={<IconPlus size={16} />} onClick={() => setEditing('new')} data-testid="add-account">
            {t('accounting.newAccount')}
          </Button>
        </Group>
      )}
      {ACCOUNT_TYPES.map((type) => (
        <Card key={type} padding={0}>
          <Text fw={600} p="sm">
            {t(`accounting.types.${type}`)}
          </Text>
          <Table highlightOnHover data-testid={`accounts-${type}`}>
            <Table.Tbody>
              {q.data
                .filter((a) => a.type === type)
                .map((a) => (
                  <Table.Tr key={a.id} c={a.is_active ? undefined : 'dimmed'} style={{ cursor: can('accounting.edit') ? 'pointer' : undefined }} onClick={() => can('accounting.edit') && setEditing(a)}>
                    <Table.Td w={90} dir="ltr">
                      {a.code}
                    </Table.Td>
                    <Table.Td>
                      {lang === 'en' ? a.name_en || a.name_ar : a.name_ar}{' '}
                      {a.is_expense_category && (
                        <Badge size="xs" variant="light">
                          {t('accounting.expenseCategory')}
                        </Badge>
                      )}
                      {!a.is_active && (
                        <Badge size="xs" color="gray">
                          {t('accounting.inactive')}
                        </Badge>
                      )}
                    </Table.Td>
                    <Table.Td ta="end" w={160}>
                      <Anchor component={Link} to={`/reports/general_ledger?account_id=${a.id}&date_from=${dayjs().startOf('year').format('YYYY-MM-DD')}&date_to=${today()}`} onClick={(e) => e.stopPropagation()}>
                        {formatMoney(a.balance, lang, digits)}
                      </Anchor>
                    </Table.Td>
                  </Table.Tr>
                ))}
            </Table.Tbody>
          </Table>
        </Card>
      ))}
      {editing && <AccountModal account={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
    </Stack>
  );
}

function AccountModal({ account, onClose }: { account: Account | null; onClose: () => void }) {
  const { t } = useTranslation();
  const { lang } = usePrefs();
  const refresh = useRefresh();
  const [form, setForm] = useState({ code: account?.code ?? '', name_ar: account?.name_ar ?? '', name_en: account?.name_en ?? '', type: (account?.type ?? 'expense') as AccountType, is_expense_category: account?.is_expense_category ?? true, is_active: account?.is_active ?? true });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const set = (patch: Partial<typeof form>) => setForm((f) => ({ ...f, ...patch }));
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      if (account) await api(`/accounting/accounts/${account.id}`, { method: 'PUT', body: { version: account.version, name_ar: form.name_ar, name_en: form.name_en, is_expense_category: form.is_expense_category, is_active: form.is_active } });
      else await api('/accounting/accounts', { method: 'POST', body: { code: form.code, name_ar: form.name_ar, name_en: form.name_en, type: form.type, is_expense_category: form.is_expense_category } });
      refresh();
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened onClose={onClose} title={account ? `${account.code} · ${account.name_ar}` : t('accounting.newAccount')}>
      <Stack>
        {!account && (
          <>
            <TextInput label={t('accounting.code')} value={form.code} onChange={(e) => set({ code: e.currentTarget.value.replace(/\D/g, '') })} dir="ltr" required data-testid="account-code" />
            <Select label={t('accounting.type')} data={ACCOUNT_TYPES.map((x) => ({ value: x, label: t(`accounting.types.${x}`) }))} value={form.type} onChange={(v) => v && set({ type: v as AccountType })} />
          </>
        )}
        <TextInput label={t('accounting.nameAr')} value={form.name_ar} onChange={(e) => set({ name_ar: e.currentTarget.value })} required data-testid="account-name" />
        <TextInput label={t('accounting.nameEn')} value={form.name_en} onChange={(e) => set({ name_en: e.currentTarget.value })} />
        {(form.type === 'expense' || form.type === 'asset') && <Switch label={t('accounting.showInExpenses')} checked={form.is_expense_category} onChange={(e) => set({ is_expense_category: e.currentTarget.checked })} />}
        {account && !account.system_key && <Switch label={t('accounting.active')} checked={form.is_active} onChange={(e) => set({ is_active: e.currentTarget.checked })} />}
        {account?.system_key && <Text size="xs" c="dimmed">{t('accounting.systemAccount')}</Text>}
        {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void save()} disabled={!form.name_ar.trim() || (!account && form.code.length < 3)} loading={busy} data-testid="save-account">
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// ---------------------------------------------------------------- reports, settings
function ReportsTab() {
  const { lang } = usePrefs();
  const q = useCatalog();
  const items = (q.data ?? []).filter((r) => r.group === 'accounting');
  if (q.isPending) return <Skeleton height={200} />;
  return (
    <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
      {items.map((r) => (
        <Card key={r.key} component={Link} to={`/reports/${r.key}`} withBorder style={{ textDecoration: 'none' }} data-testid={`acc-report-${r.key}`}>
          <Group gap="xs" mb={4}>
            <IconReportMoney size={18} />
            <Text fw={600}>{lang === 'ar' ? r.title_ar : r.title_en}</Text>
          </Group>
          <Text size="sm" c="dimmed">
            {lang === 'ar' ? r.description_ar : r.description_en}
          </Text>
        </Card>
      ))}
    </SimpleGrid>
  );
}

function SettingsTab() {
  const { t } = useTranslation();
  const { lang } = usePrefs();
  const { can } = useAuth();
  const refresh = useRefresh();
  const q = useQuery({ queryKey: ['accounting', 'settings'], queryFn: () => api<{ lock_date: string | null }>('/accounting/settings') });
  const [value, setValue] = useState<string | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (q.isPending) return <Skeleton height={120} />;
  const lock = value === undefined ? q.data?.lock_date ?? null : value;
  return (
    <Card maw={520}>
      <Stack>
        <Text fw={600}>{t('accounting.lockTitle')}</Text>
        <Text size="sm" c="dimmed">
          {t('accounting.lockHint')}
        </Text>
        <DateInput label={t('accounting.lockDate')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={lock ? dayjs(lock).toDate() : null} onChange={(d) => setValue(d ? dayjs(d).format('YYYY-MM-DD') : null)} clearable disabled={!can('accounting.edit')} data-testid="lock-date" />
        {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
        {can('accounting.edit') && (
          <Group justify="flex-end">
            <Button
              loading={busy}
              onClick={async () => {
                setBusy(true);
                setError(null);
                try {
                  await api('/accounting/settings', { method: 'PUT', body: { lock_date: lock } });
                  refresh();
                  notifications.show({ color: 'green', message: t('common.saved') });
                } catch (e) {
                  setError(e);
                } finally {
                  setBusy(false);
                }
              }}
              data-testid="save-lock"
            >
              {t('common.save')}
            </Button>
          </Group>
        )}
      </Stack>
    </Card>
  );
}
