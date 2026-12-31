import { Alert, Anchor, Badge, Button, Card, Group, Modal, NumberInput, Radio, Select, SimpleGrid, Skeleton, Stack, Switch, Table, Text, TextInput, Tooltip } from '@mantine/core';
import { DateInput } from '@mantine/dates';
import { notifications } from '@mantine/notifications';
import { IconCalculator, IconCheck, IconDownload, IconPlus, IconRefresh, IconUsers } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import dayjs from 'dayjs';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { usePrefs } from '../app/preferences';
import { useAuth } from '../auth/AuthProvider';
import { EmptyState } from '../components/EmptyState';
import { api, apiDownload } from '../lib/api';
import { errorMessage } from '../lib/errors';
import { formatDate, formatMoney, parseTypedDate } from '../lib/format';
import { toCents } from '../lib/money';
import { nameOf, useDoctors } from '../master/queries';
import { onlyDigits } from '../lib/digits';

export interface Employee {
  id: number;
  name_ar: string;
  name_en: string;
  national_id: string;
  nationality: string;
  job_title: string;
  doctor_id: number | null;
  doctor_name_ar: string | null;
  join_date: string;
  end_date: string | null;
  monthly_salary: string;
  gosi_wage: string;
  gosi_scheme: 'old' | 'new' | 'none';
  commission_materials: 'clinic' | 'shared' | 'doctor';
  bank_name: string;
  iban: string;
  is_active: boolean;
  version: number;
  eosb_today: string;
}

interface RunLine {
  id: number;
  employee_id: number;
  name_ar: string;
  name_en: string;
  doctor_id: number | null;
  commission_materials: string;
  salary: string;
  collected: string;
  materials: string;
  commission_calc: string;
  carry_in: string;
  commission: string;
  carry_out: string;
  adjustment: string;
  adjustment_note: string;
  gosi_employee: string;
  gosi_employer: string;
  eosb_accrual: string;
  net_pay: string;
}

interface Run {
  id: number;
  year: number;
  month: number;
  status: 'draft' | 'approved' | 'paid';
  version: number;
  approved_at: string | null;
  paid_on: string | null;
  total_net: string;
  total_cost: string;
  lines: RunLine[];
}

interface CommissionRow {
  when: string;
  invoice_id: number;
  invoice_no: string;
  patient: string;
  draft_line_id: number | null;
  description: string;
  collected: string;
  rate: string;
  materials: string;
  material_cost: string;
  material_overridden: boolean;
}

const STATUS_COLOR = { draft: 'neutral', approved: 'blue', paid: 'green' } as const;

function useRefresh() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ['payroll'] });
    void qc.invalidateQueries({ queryKey: ['accounting'] });
  };
}

// ---------------------------------------------------------------- employees
export function EmployeesTab() {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ['payroll', 'employees'], queryFn: () => api<Employee[]>('/payroll/employees') });
  const [editing, setEditing] = useState<Employee | 'new' | null>(null);
  const fm = (v: string) => formatMoney(v, lang, digits);
  if (q.isPending) return <Skeleton height={240} />;
  if (q.isError) return <Alert color="red">{errorMessage(t, q.error, lang)}</Alert>;
  return (
    <Stack>
      {can('accounting.edit') && (
        <Group>
          <Button leftSection={<IconPlus size={16} />} onClick={() => setEditing('new')} data-testid="add-employee">
            {t('payroll.newEmployee')}
          </Button>
        </Group>
      )}
      {!q.data.length ? (
        <Card>
          <EmptyState icon={IconUsers} title={t('payroll.noEmployees')} hint={t('payroll.noEmployeesHint')} />
        </Card>
      ) : (
        <Card padding={0}>
          <Table.ScrollContainer minWidth={820}>
            <Table highlightOnHover data-testid="employees">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('payroll.name')}</Table.Th>
                  <Table.Th>{t('payroll.jobTitle')}</Table.Th>
                  <Table.Th>{t('payroll.joinDate')}</Table.Th>
                  <Table.Th ta="end">{t('payroll.salary')}</Table.Th>
                  <Table.Th>{t('payroll.commission')}</Table.Th>
                  <Table.Th ta="end">{t('payroll.eosbToday')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {q.data.map((e) => (
                  <Table.Tr key={e.id} c={e.is_active ? undefined : 'dimmed'} style={{ cursor: can('accounting.edit') ? 'pointer' : undefined }} onClick={() => can('accounting.edit') && setEditing(e)}>
                    <Table.Td>
                      {lang === 'en' ? e.name_en || e.name_ar : e.name_ar}{' '}
                      {e.nationality === 'SA' && (
                        <Badge size="xs" variant="light">
                          {t('payroll.saudi')}
                        </Badge>
                      )}
                    </Table.Td>
                    <Table.Td>{e.job_title || e.doctor_name_ar || '—'}</Table.Td>
                    <Table.Td>{formatDate(e.join_date, lang, digits)}</Table.Td>
                    <Table.Td ta="end">{fm(e.monthly_salary)}</Table.Td>
                    <Table.Td>{e.doctor_id ? t(`payroll.materials.${e.commission_materials}`) : '—'}</Table.Td>
                    <Table.Td ta="end">{fm(e.eosb_today)}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        </Card>
      )}
      {editing && <EmployeeModal employee={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
    </Stack>
  );
}

function EmployeeModal({ employee, onClose }: { employee: Employee | null; onClose: () => void }) {
  const { t } = useTranslation();
  const { lang } = usePrefs();
  const refresh = useRefresh();
  const doctors = useDoctors({ includeInactive: true });
  // A doctor has one employee record: offer only doctors without one (and this record's own).
  const employees = useQuery({ queryKey: ['payroll', 'employees'], queryFn: () => api<Employee[]>('/payroll/employees') });
  const taken = new Set((employees.data ?? []).filter((e) => e.id !== employee?.id && e.doctor_id).map((e) => e.doctor_id));
  const [f, setF] = useState({
    name_ar: employee?.name_ar ?? '',
    name_en: employee?.name_en ?? '',
    national_id: employee?.national_id ?? '',
    nationality: employee?.nationality ?? 'SA',
    job_title: employee?.job_title ?? '',
    doctor_id: employee?.doctor_id ? String(employee.doctor_id) : null,
    join_date: employee?.join_date ?? dayjs().format('YYYY-MM-DD'),
    end_date: employee?.end_date ?? null,
    monthly_salary: employee?.monthly_salary ?? '',
    gosi_wage: employee?.gosi_wage ?? '',
    gosi_scheme: employee?.gosi_scheme ?? 'new',
    commission_materials: employee?.commission_materials ?? 'clinic',
    bank_name: employee?.bank_name ?? '',
    iban: employee?.iban ?? '',
    is_active: employee?.is_active ?? true,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const set = (patch: Partial<typeof f>) => setF((x) => ({ ...x, ...patch }));
  const ibanOk = !f.iban || /^SA\d{22}$/.test(f.iban);
  const idOk = !f.national_id || /^\d{10}$/.test(f.national_id);
  const valid = f.name_ar.trim() && Number(f.monthly_salary) >= 0 && f.monthly_salary !== '' && ibanOk && idOk;
  const save = async () => {
    setBusy(true);
    setError(null);
    const body = { ...f, doctor_id: f.doctor_id ? Number(f.doctor_id) : null, gosi_wage: f.gosi_wage === '' ? null : f.gosi_wage, nationality: f.nationality.toUpperCase() };
    try {
      if (employee) await api(`/payroll/employees/${employee.id}`, { method: 'PUT', body: { ...body, version: employee.version } });
      else await api('/payroll/employees', { method: 'POST', body });
      refresh();
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened onClose={onClose} title={employee ? employee.name_ar : t('payroll.newEmployee')} size="lg" closeOnClickOutside={false}>
      <Stack data-testid="employee-form">
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <TextInput label={t('accounting.nameAr')} value={f.name_ar} onChange={(e) => set({ name_ar: e.currentTarget.value })} required data-testid="emp-name" />
          <TextInput label={t('accounting.nameEn')} value={f.name_en} onChange={(e) => set({ name_en: e.currentTarget.value })} />
          <TextInput label={t('payroll.nationalId')} value={f.national_id} onChange={(e) => set({ national_id: onlyDigits(e.currentTarget.value, 10) })} error={idOk ? undefined : t('patients.errors.nationalId')} dir="ltr" />
          <TextInput label={t('payroll.nationality')} description={t('payroll.nationalityHint')} value={f.nationality} onChange={(e) => set({ nationality: e.currentTarget.value.toUpperCase().slice(0, 2) })} dir="ltr" />
          <TextInput label={t('payroll.jobTitle')} value={f.job_title} onChange={(e) => set({ job_title: e.currentTarget.value })} />
          <Select label={t('payroll.doctor')} description={t('payroll.doctorHint')} data={(doctors.data ?? []).filter((d) => !taken.has(d.id)).map((d) => ({ value: String(d.id), label: nameOf(d, lang) }))} value={f.doctor_id} onChange={(v) => set({ doctor_id: v })} clearable searchable data-testid="emp-doctor" />
          <DateInput label={t('payroll.joinDate')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={dayjs(f.join_date).toDate()} onChange={(d) => d && set({ join_date: dayjs(d).format('YYYY-MM-DD') })} required />
          <DateInput label={t('payroll.endDate')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={f.end_date ? dayjs(f.end_date).toDate() : null} onChange={(d) => set({ end_date: d ? dayjs(d).format('YYYY-MM-DD') : null })} clearable />
          <NumberInput label={t('payroll.salary')} description={t('payroll.salaryHint')} value={f.monthly_salary} onChange={(v) => set({ monthly_salary: String(v) })} min={0} decimalScale={2} hideControls dir="ltr" required data-testid="emp-salary" />
          <NumberInput label={t('payroll.gosiWage')} description={t('payroll.gosiWageHint')} value={f.gosi_wage} onChange={(v) => set({ gosi_wage: String(v) })} min={0} decimalScale={2} hideControls dir="ltr" placeholder={f.monthly_salary} />
          <Select
            label={t('payroll.gosiScheme')}
            data={(['new', 'old', 'none'] as const).map((x) => ({ value: x, label: t(`payroll.schemes.${x}`) }))}
            value={f.gosi_scheme}
            onChange={(v) => v && set({ gosi_scheme: v as typeof f.gosi_scheme })}
          />
          <TextInput label={t('payroll.bank')} value={f.bank_name} onChange={(e) => set({ bank_name: e.currentTarget.value })} />
          <TextInput label="IBAN" value={f.iban} onChange={(e) => set({ iban: e.currentTarget.value.toUpperCase().replace(/\s/g, '').slice(0, 24) })} error={ibanOk ? undefined : t('payroll.ibanBad')} dir="ltr" placeholder="SA0000000000000000000000" />
        </SimpleGrid>
        {f.doctor_id && (
          <Radio.Group label={t('payroll.materialsLabel')} description={t('payroll.materialsHint')} value={f.commission_materials} onChange={(v) => set({ commission_materials: v as typeof f.commission_materials })} data-testid="emp-materials">
            <Stack gap={6} mt="xs">
              {(['clinic', 'shared', 'doctor'] as const).map((m) => (
                <Radio key={m} value={m} label={t(`payroll.materials.${m}`)} description={t(`payroll.materialsExample.${m}`)} data-testid={`materials-${m}`} />
              ))}
            </Stack>
          </Radio.Group>
        )}
        {employee && <Switch label={t('accounting.active')} checked={f.is_active} onChange={(e) => set({ is_active: e.currentTarget.checked })} />}
        {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void save()} disabled={!valid} loading={busy} data-testid="save-employee">
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

// ---------------------------------------------------------------- payroll
export function PayrollTab() {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const { can } = useAuth();
  const refresh = useRefresh();
  const runs = useQuery({ queryKey: ['payroll', 'runs'], queryFn: () => api<Run[]>('/payroll/runs') });
  const [shown, setShown] = useState<number | null>(null);
  const [month, setMonth] = useState(dayjs().format('YYYY-MM'));
  const [error, setError] = useState<unknown>(null);
  const [settings, setSettings] = useState(false);
  const months = Array.from({ length: 13 }, (_, i) => dayjs().subtract(i - 1, 'month'));
  const create = async () => {
    setError(null);
    try {
      const [y, m] = month.split('-').map(Number);
      const r = await api<Run>('/payroll/runs', { method: 'POST', body: { year: y, month: m } });
      refresh();
      setShown(r.id);
    } catch (e) {
      setError(e);
    }
  };
  if (shown !== null) return <RunView id={shown} onBack={() => setShown(null)} />;
  return (
    <Stack>
      {can('accounting.edit') && (
        <Group align="flex-end">
          <Select label={t('payroll.month')} data={months.map((d) => ({ value: d.format('YYYY-MM'), label: d.format('MM/YYYY') }))} value={month} onChange={(v) => v && setMonth(v)} w={160} data-testid="run-month" />
          <Button leftSection={<IconCalculator size={16} />} onClick={() => void create()} data-testid="create-run">
            {t('payroll.prepare')}
          </Button>
          <Button variant="subtle" onClick={() => setSettings(true)}>
            {t('payroll.gosiRates')}
          </Button>
        </Group>
      )}
      {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
      {runs.isPending ? (
        <Skeleton height={160} />
      ) : !runs.data?.length ? (
        <Card>
          <EmptyState icon={IconCalculator} title={t('payroll.noRuns')} hint={t('payroll.noRunsHint')} />
        </Card>
      ) : (
        <Card padding={0}>
          <Table highlightOnHover data-testid="runs">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('payroll.month')}</Table.Th>
                <Table.Th>{t('sample.status')}</Table.Th>
                <Table.Th ta="end">{t('payroll.totalNet')}</Table.Th>
                <Table.Th ta="end">{t('payroll.totalCost')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {runs.data.map((r) => (
                <Table.Tr key={r.id} style={{ cursor: 'pointer' }} onClick={() => setShown(r.id)}>
                  <Table.Td dir="ltr" ta="start">
                    {String(r.month).padStart(2, '0')}/{r.year}
                  </Table.Td>
                  <Table.Td>
                    <Badge color={STATUS_COLOR[r.status]}>{t(`payroll.status.${r.status}`)}</Badge>
                  </Table.Td>
                  <Table.Td ta="end">{formatMoney(r.total_net, lang, digits)}</Table.Td>
                  <Table.Td ta="end">{formatMoney(r.total_cost, lang, digits)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Card>
      )}
      {settings && <GosiModal onClose={() => setSettings(false)} />}
    </Stack>
  );
}

function RunView({ id, onBack }: { id: number; onBack: () => void }) {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const { can } = useAuth();
  const refresh = useRefresh();
  const q = useQuery({ queryKey: ['payroll', 'run', id], queryFn: () => api<Run>(`/payroll/runs/${id}`) });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [adjusting, setAdjusting] = useState<RunLine | null>(null);
  const [commission, setCommission] = useState<RunLine | null>(null);
  const [paying, setPaying] = useState(false);
  const fm = (v: string) => formatMoney(v, lang, digits);
  if (q.isPending) return <Skeleton height={300} />;
  if (q.isError) return <Alert color="red">{errorMessage(t, q.error, lang)}</Alert>;
  const r = q.data;
  const draft = r.status === 'draft';
  const act = async (name: string, path: string, body?: unknown) => {
    setBusy(name);
    setError(null);
    try {
      await api(`/payroll/runs/${id}${path}`, { method: 'POST', body });
      refresh();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };
  const total = (k: keyof RunLine) => r.lines.reduce((s, x) => s + toCents(String(x[k])), 0) / 100;
  return (
    <Stack data-testid="run-view">
      <Group justify="space-between">
        <Group>
          <Anchor onClick={onBack}>{t('payroll.allMonths')}</Anchor>
          <Text fw={600} dir="ltr">
            {String(r.month).padStart(2, '0')}/{r.year}
          </Text>
          <Badge color={STATUS_COLOR[r.status]} data-testid="run-status">
            {t(`payroll.status.${r.status}`)}
          </Badge>
        </Group>
        <Group gap="xs">
          <Button variant="default" leftSection={<IconDownload size={16} />} onClick={() => void apiDownload(`/payroll/runs/${id}/mudad`, undefined, `mudad-${r.year}-${r.month}.csv`)} data-testid="mudad">
            {t('payroll.mudad')}
          </Button>
          {can('accounting.edit') && draft && (
            <>
              <Button variant="light" leftSection={<IconRefresh size={16} />} loading={busy === 'recalc'} onClick={() => void act('recalc', '/recalculate')}>
                {t('payroll.recalculate')}
              </Button>
              <Button leftSection={<IconCheck size={16} />} loading={busy === 'approve'} onClick={() => void act('approve', '/approve')} data-testid="approve-run">
                {t('payroll.approve')}
              </Button>
            </>
          )}
          {can('accounting.edit') && r.status === 'approved' && (
            <>
              <Button variant="light" color="orange" loading={busy === 'reopen'} onClick={() => void act('reopen', '/reopen', { reason: t('payroll.reopenReason') })}>
                {t('payroll.reopen')}
              </Button>
              <Button onClick={() => setPaying(true)} data-testid="pay-run">
                {t('payroll.markPaid')}
              </Button>
            </>
          )}
        </Group>
      </Group>
      {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
      <Card padding={0}>
        <Table.ScrollContainer minWidth={1100}>
          <Table data-testid="run-lines">
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('payroll.name')}</Table.Th>
                <Table.Th ta="end">{t('payroll.salary')}</Table.Th>
                <Table.Th ta="end">{t('payroll.commission')}</Table.Th>
                <Table.Th ta="end">{t('payroll.adjustment')}</Table.Th>
                <Table.Th ta="end">{t('payroll.gosiEmployee')}</Table.Th>
                <Table.Th ta="end">{t('payroll.netPay')}</Table.Th>
                <Table.Th ta="end">{t('payroll.gosiEmployer')}</Table.Th>
                <Table.Th ta="end">{t('payroll.eosb')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {r.lines.map((x) => (
                <Table.Tr key={x.id}>
                  <Table.Td>{lang === 'en' ? x.name_en || x.name_ar : x.name_ar}</Table.Td>
                  <Table.Td ta="end">{fm(x.salary)}</Table.Td>
                  <Table.Td ta="end">
                    {x.doctor_id ? (
                      <Tooltip label={toCents(x.carry_out) < 0 ? t('payroll.carried', { amount: fm(x.carry_out) }) : t('payroll.details')}>
                        <Anchor onClick={() => setCommission(x)} data-testid={`commission-${x.employee_id}`}>
                          {fm(x.commission)}
                          {toCents(x.carry_out) < 0 && ' *'}
                        </Anchor>
                      </Tooltip>
                    ) : (
                      '—'
                    )}
                  </Table.Td>
                  <Table.Td ta="end">
                    {draft && can('accounting.edit') ? (
                      <Anchor onClick={() => setAdjusting(x)} data-testid={`adjust-${x.employee_id}`}>
                        {toCents(x.adjustment) ? fm(x.adjustment) : t('payroll.add')}
                      </Anchor>
                    ) : toCents(x.adjustment) ? (
                      <Tooltip label={x.adjustment_note}>
                        <span>{fm(x.adjustment)}</span>
                      </Tooltip>
                    ) : (
                      '—'
                    )}
                  </Table.Td>
                  <Table.Td ta="end">{fm(x.gosi_employee)}</Table.Td>
                  <Table.Td ta="end" fw={600}>
                    {fm(x.net_pay)}
                  </Table.Td>
                  <Table.Td ta="end" c="dimmed">
                    {fm(x.gosi_employer)}
                  </Table.Td>
                  <Table.Td ta="end" c="dimmed">
                    {fm(x.eosb_accrual)}
                  </Table.Td>
                </Table.Tr>
              ))}
              <Table.Tr fw={600}>
                <Table.Td>{t('payroll.total')}</Table.Td>
                {(['salary', 'commission', 'adjustment', 'gosi_employee', 'net_pay', 'gosi_employer', 'eosb_accrual'] as const).map((k) => (
                  <Table.Td key={k} ta="end">
                    {fm(total(k).toFixed(2))}
                  </Table.Td>
                ))}
              </Table.Tr>
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Card>
      <Text size="xs" c="dimmed">
        {t('payroll.runHint')}
        {r.paid_on && ` ${t('payroll.paidOn', { date: formatDate(r.paid_on, lang, digits) })}`}
      </Text>
      {adjusting && <AdjustModal runId={id} line={adjusting} onClose={() => setAdjusting(null)} />}
      {commission && <CommissionModal line={commission} year={r.year} month={r.month} editable={draft && can('accounting.edit')} onClose={() => setCommission(null)} />}
      {paying && (
        <PayModal
          onClose={() => setPaying(false)}
          onPay={async (d) => {
            await act('pay', '/pay', { paid_on: d });
            setPaying(false);
          }}
        />
      )}
    </Stack>
  );
}

function AdjustModal({ runId, line, onClose }: { runId: number; line: RunLine; onClose: () => void }) {
  const { t } = useTranslation();
  const { lang } = usePrefs();
  const refresh = useRefresh();
  const [amount, setAmount] = useState<string>(toCents(line.adjustment) ? line.adjustment : '');
  const [note, setNote] = useState(line.adjustment_note);
  const [error, setError] = useState<unknown>(null);
  return (
    <Modal opened onClose={onClose} title={`${t('payroll.adjustment')} · ${line.name_ar}`}>
      <Stack>
        <Text size="sm" c="dimmed">
          {t('payroll.adjustHint')}
        </Text>
        <NumberInput label={t('accounting.amount')} value={amount} onChange={(v) => setAmount(String(v))} decimalScale={2} hideControls dir="ltr" data-testid="adjust-amount" />
        <TextInput label={t('accounting.memo')} value={note} onChange={(e) => setNote(e.currentTarget.value)} data-testid="adjust-note" />
        {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button
            onClick={async () => {
              try {
                await api(`/payroll/runs/${runId}/lines/${line.id}`, { method: 'PUT', body: { adjustment: amount || '0', adjustment_note: note } });
                refresh();
                onClose();
              } catch (e) {
                setError(e);
              }
            }}
            data-testid="save-adjust"
          >
            {t('common.save')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

function CommissionModal({ line, year, month, editable, onClose }: { line: RunLine; year: number; month: number; editable: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const { lang, digits } = usePrefs();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ['payroll', 'commission', line.employee_id, year, month],
    queryFn: () => api<{ mode: string; collected: string; materials: string; commission: string; rows: CommissionRow[] }>('/payroll/commission', { query: { employee_id: line.employee_id, year, month } }),
  });
  const [cost, setCost] = useState<Record<number, string>>({});
  const fm = (v: string) => formatMoney(v, lang, digits);
  const saveCost = async (lineId: number) => {
    const v = cost[lineId];
    await api(`/payroll/material-cost/${lineId}`, { method: 'PUT', body: { material_cost: v === '' ? null : v } });
    notifications.show({ color: 'green', message: t('payroll.costSaved') });
    void qc.invalidateQueries({ queryKey: ['payroll', 'commission'] });
  };
  return (
    <Modal opened onClose={onClose} title={`${t('payroll.commission')} · ${line.name_ar}`} size="xl">
      {q.isPending ? (
        <Skeleton height={200} />
      ) : q.isError ? (
        <Alert color="red">{errorMessage(t, q.error, lang)}</Alert>
      ) : (
        <Stack data-testid="commission-detail">
          <Group gap="lg">
            <Badge variant="light">{t(`payroll.materials.${q.data.mode}`)}</Badge>
            <Text size="sm">
              {t('payroll.collected')}: <b>{fm(q.data.collected)}</b>
            </Text>
            <Text size="sm">
              {t('payroll.materialsTotal')}: <b>{fm(q.data.materials)}</b>
            </Text>
            <Text size="sm">
              {t('payroll.commission')}: <b data-testid="commission-total">{fm(q.data.commission)}</b>
            </Text>
          </Group>
          {toCents(line.carry_in) < 0 && <Alert color="orange">{t('payroll.carryIn', { amount: fm(line.carry_in) })}</Alert>}
          <Table.ScrollContainer minWidth={760}>
            <Table>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('ledger.invoice')}</Table.Th>
                  <Table.Th>{t('appointments.patient')}</Table.Th>
                  <Table.Th>{t('ledger.service')}</Table.Th>
                  <Table.Th ta="end">{t('payroll.collected')}</Table.Th>
                  <Table.Th ta="end">%</Table.Th>
                  <Table.Th ta="end">{t('payroll.materialsCost')}</Table.Th>
                  <Table.Th ta="end">{t('payroll.materialsShare')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {q.data.rows.map((x, i) => (
                  <Table.Tr key={i}>
                    <Table.Td dir="ltr">{x.invoice_no}</Table.Td>
                    <Table.Td>{x.patient}</Table.Td>
                    <Table.Td>{x.description}</Table.Td>
                    <Table.Td ta="end">{fm(x.collected)}</Table.Td>
                    <Table.Td ta="end">{Number(x.rate)}</Table.Td>
                    <Table.Td ta="end" w={170}>
                      {editable && x.draft_line_id ? (
                        <Group gap={4} wrap="nowrap" justify="flex-end">
                          <NumberInput size="xs" w={100} value={cost[x.draft_line_id] ?? x.material_cost} onChange={(v) => setCost((c) => ({ ...c, [x.draft_line_id!]: String(v) }))} min={0} decimalScale={2} hideControls dir="ltr" data-testid={`material-${i}`} />
                          {cost[x.draft_line_id] !== undefined && (
                            <Button size="compact-xs" onClick={() => void saveCost(x.draft_line_id!)} data-testid={`save-material-${i}`}>
                              {t('common.save')}
                            </Button>
                          )}
                        </Group>
                      ) : (
                        <>
                          {fm(x.material_cost)} {x.material_overridden && '✎'}
                        </>
                      )}
                    </Table.Td>
                    <Table.Td ta="end">{fm(x.materials)}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
          <Text size="xs" c="dimmed">
            {t('payroll.commissionHint')}
          </Text>
        </Stack>
      )}
    </Modal>
  );
}

function PayModal({ onClose, onPay }: { onClose: () => void; onPay: (d: string) => Promise<void> }) {
  const { t } = useTranslation();
  const [d, setD] = useState(dayjs().format('YYYY-MM-DD'));
  return (
    <Modal opened onClose={onClose} title={t('payroll.markPaid')}>
      <Stack>
        <Text size="sm" c="dimmed">
          {t('payroll.payHint')}
        </Text>
        <DateInput label={t('payroll.paidDate')} valueFormat="DD/MM/YYYY" dateParser={parseTypedDate} value={dayjs(d).toDate()} onChange={(x) => x && setD(dayjs(x).format('YYYY-MM-DD'))} />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={() => void onPay(d)} data-testid="confirm-pay">
            {t('payroll.markPaid')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

type Gosi = Record<'gosi_old_employee' | 'gosi_old_employer' | 'gosi_new_employee' | 'gosi_new_employer' | 'gosi_non_saudi_employer' | 'gosi_wage_cap', string>;

function GosiModal({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const { lang } = usePrefs();
  const q = useQuery({ queryKey: ['payroll', 'settings'], queryFn: () => api<Gosi>('/payroll/settings') });
  const [v, setV] = useState<Gosi | null>(null);
  const [error, setError] = useState<unknown>(null);
  const cur = v ?? q.data;
  const keys = ['gosi_new_employee', 'gosi_new_employer', 'gosi_old_employee', 'gosi_old_employer', 'gosi_non_saudi_employer', 'gosi_wage_cap'] as const;
  return (
    <Modal opened onClose={onClose} title={t('payroll.gosiRates')}>
      {!cur ? (
        <Skeleton height={200} />
      ) : (
        <Stack>
          <Text size="sm" c="dimmed">
            {t('payroll.gosiHint')}
          </Text>
          <SimpleGrid cols={2}>
            {keys.map((k) => (
              <NumberInput key={k} label={t(`payroll.gosi.${k}`)} value={cur[k]} onChange={(x) => setV({ ...cur, [k]: String(x) })} min={0} decimalScale={2} hideControls dir="ltr" />
            ))}
          </SimpleGrid>
          {error !== null && <Alert color="red">{errorMessage(t, error, lang)}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>
              {t('common.cancel')}
            </Button>
            <Button
              onClick={async () => {
                try {
                  await api('/payroll/settings', { method: 'PUT', body: cur });
                  onClose();
                } catch (e) {
                  setError(e);
                }
              }}
            >
              {t('common.save')}
            </Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
