import { createBrowserRouter } from 'react-router';

import { NotFoundPage, RouteErrorPage } from '../pages/ErrorPages';
import { HomePage } from '../pages/HomePage';
import { PlaceholderPage } from '../pages/PlaceholderPage';
import { AppLayout } from './AppLayout';
import { NAV_ITEMS } from './nav';

// Each screen loads when it is first opened, instead of the whole system up front: the app starts
// faster on older clinic PCs (the single bundle was 1.5 MB). The shell and home page load at once.
// After a server update a PC that still shows the old version asks for screen files that are gone:
// reload once to get the new version instead of showing an error.
const RELOADED = 'clinic.reloaded-for-update';
export async function loadScreen(load: () => Promise<React.ComponentType>) {
  try {
    const Component = await load();
    sessionStorage.removeItem(RELOADED);
    return Component;
  } catch (e) {
    if (!sessionStorage.getItem(RELOADED)) {
      sessionStorage.setItem(RELOADED, '1');
      window.location.reload();
      return new Promise<never>(() => {}); // the page is reloading
    }
    throw e;
  }
}
const page = (load: () => Promise<React.ComponentType>) => ({
  lazy: async () => ({ Component: await loadScreen(load) }),
});

export const routes = [
  // Print pages render without the app shell.
  {
    path: '/print/slip/:id',
    ...page(() => import('../print/PrintPages').then((m) => m.AppointmentSlip)),
  },
  {
    path: '/print/day',
    ...page(() => import('../print/PrintPages').then((m) => m.DaySchedule)),
  },
  {
    path: '/print/patient-appointments/:id',
    ...page(() =>
      import('../print/PrintPages').then((m) => m.PatientAppointmentsPrint),
    ),
  },
  {
    path: '/print/dental/:id',
    ...page(() => import('../print/DentalPrint').then((m) => m.DentalPrint)),
  },
  {
    path: '/print/billing/:kind/:id',
    ...page(() => import('../print/BillingPrint').then((m) => m.BillingPrint)),
  },
  {
    path: '/print/invoice/:id',
    ...page(() => import('../print/LedgerPrint').then((m) => m.InvoicePrint)),
  },
  {
    path: '/print/receipt/:id',
    ...page(() => import('../print/LedgerPrint').then((m) => m.ReceiptPrint)),
  },
  {
    path: '/print/credit-note/:id',
    ...page(() =>
      import('../print/LedgerPrint').then((m) => m.CreditNotePrint),
    ),
  },
  {
    path: '/print/closing/:id',
    ...page(() => import('../print/LedgerPrint').then((m) => m.ClosingPrint)),
  },
  {
    path: '/print/report/:key',
    ...page(() => import('../print/ReportPrint').then((m) => m.ReportPrint)),
  },
  {
    path: '/print/test/:kind',
    ...page(() => import('../print/PrintPages').then((m) => m.TestPrint)),
  },
  {
    path: '/print/prescription/:id',
    ...page(() =>
      import('../print/ClinicalPrint').then((m) => m.PrescriptionPrint),
    ),
  },
  {
    path: '/print/lab/:id',
    ...page(() => import('../print/ClinicalPrint').then((m) => m.LabPrint)),
  },
  {
    path: '/print/medical-report/:id',
    ...page(() =>
      import('../print/ClinicalPrint').then((m) => m.MedicalReportPrint),
    ),
  },
  {
    path: '/',
    element: <AppLayout />,
    errorElement: <RouteErrorPage />,
    children: [
      { index: true, element: <HomePage /> },
      {
        path: 'design',
        ...page(() => import('../pages/DesignPage').then((m) => m.DesignPage)),
      },
      {
        path: 'settings/:tab?',
        ...page(() =>
          import('../settings/SettingsPage').then((m) => m.SettingsPage),
        ),
      },
      {
        path: 'appointments',
        ...page(() =>
          import('../appointments/CalendarPage').then((m) => m.CalendarPage),
        ),
      },
      {
        path: 'queue',
        ...page(() => import('../queue/QueuePage').then((m) => m.QueuePage)),
      },
      {
        path: 'billing/:tab?',
        ...page(() =>
          import('../billing/BillingPage').then((m) => m.BillingPage),
        ),
      },
      {
        path: 'billing/invoice/:id',
        ...page(() =>
          import('../billing/InvoicePage').then((m) => m.InvoicePage),
        ),
      },
      {
        path: 'billing/:kind/:id',
        ...page(() =>
          import('../billing/DocumentEditor').then((m) => m.DocumentEditor),
        ),
      },
      {
        path: 'accounting/:tab?',
        ...page(() =>
          import('../accounting/AccountingPage').then((m) => m.AccountingPage),
        ),
      },
      {
        path: 'reports/:key?',
        ...page(() =>
          import('../reports/ReportsPage').then((m) => m.ReportsPage),
        ),
      },
      {
        path: 'patients',
        ...page(() =>
          import('../patients/PatientsPage').then((m) => m.PatientsPage),
        ),
      },
      {
        path: 'patients/:id/:tab?',
        ...page(() =>
          import('../patients/PatientProfilePage').then(
            (m) => m.PatientProfilePage,
          ),
        ),
      },
      ...NAV_ITEMS.filter((i) => i.milestone).map((item) => ({
        path: item.path.slice(1),
        element: <PlaceholderPage item={item} />,
      })),
      { path: '*', element: <NotFoundPage /> },
    ],
  },
];

export const router = createBrowserRouter(routes);
