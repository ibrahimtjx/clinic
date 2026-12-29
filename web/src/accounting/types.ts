export type AccountType = 'asset' | 'liability' | 'equity' | 'revenue' | 'expense';
export const ACCOUNT_TYPES: AccountType[] = ['asset', 'liability', 'equity', 'revenue', 'expense'];

export interface Account {
  id: number;
  code: string;
  name_ar: string;
  name_en: string;
  type: AccountType;
  system_key: string | null;
  is_expense_category: boolean;
  is_active: boolean;
  version: number;
  debit: string;
  credit: string;
  balance: string;
}

export interface Overview {
  cash: string;
  card: string;
  bank: string;
  patient_ar: string;
  insurance_ar: string;
  patient_deposits: string;
  vat_payable: string;
  month_revenue: string;
  month_expenses: string;
  month_profit: string;
  lock_date: string | null;
}

export interface EntryLine {
  account_id: number;
  account_code: string;
  account_name_ar: string;
  account_name_en: string;
  debit: string;
  credit: string;
  memo: string;
}

export interface Entry {
  id: number;
  entry_no: string;
  entry_date: string;
  description: string;
  source: string;
  source_id: number | null;
  reverses_id: number | null;
  reversed_by_id: number | null;
  reversed_by_no: string | null;
  created_at: string;
  created_by_name: string | null;
  amount: string;
  lines: EntryLine[];
}

export interface Expense {
  id: number;
  expense_date: string;
  account_id: number;
  account_name_ar: string;
  account_name_en: string;
  paid_from_id: number;
  paid_from_name_ar: string;
  paid_from_name_en: string;
  supplier_name: string;
  supplier_vat_no: string;
  supplier_invoice_no: string;
  description: string;
  net: string;
  vat: string;
  total: string;
  entry_id: number | null;
  entry_no: string | null;
  cancelled_at: string | null;
  cancel_reason: string;
  created_by_name: string | null;
}

/** Accounts an expense can be paid from (the server checks the same list). */
export const PAID_FROM_KEYS = ['bank', 'cash', 'suppliers', 'capital'];
/** Sources whose entries can be reversed by hand (documents are corrected on the document). */
export const REVERSIBLE = ['manual', 'opening', 'transfer'];
