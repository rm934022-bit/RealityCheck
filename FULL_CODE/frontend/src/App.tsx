import { lazy, Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { Layout } from "@/components/Layout";

const HomePage = lazy(() => import("@/pages/HomePage"));
const AssistantPage = lazy(() => import("@/pages/AssistantPage"));
const CataloguePage = lazy(() => import("@/pages/CataloguePage"));
const ProductDetailPage = lazy(() => import("@/pages/ProductDetailPage"));
const ComparePage = lazy(() => import("@/pages/ComparePage"));
const PoliciesPage = lazy(() => import("@/pages/PoliciesPage"));
const EvaluationPage = lazy(() => import("@/pages/EvaluationPage"));
const VerificationLabPage = lazy(() => import("@/pages/VerificationLabPage"));
const SystemStatusPage = lazy(() => import("@/pages/SystemStatusPage"));
const AdminLayout = lazy(() => import("@/pages/admin/AdminLayout"));
const AdminDashboardPage = lazy(() => import("@/pages/admin/AdminDashboardPage"));
const AdminFeedbackPage = lazy(() => import("@/pages/admin/AdminFeedbackPage"));
const AdminCataloguePage = lazy(() => import("@/pages/admin/AdminCataloguePage"));
const AdminProductFormPage = lazy(() => import("@/pages/admin/AdminProductFormPage"));
const AdminInventoryPage = lazy(() => import("@/pages/admin/AdminInventoryPage"));
const AdminAuditPage = lazy(() => import("@/pages/admin/AdminAuditPage"));
const AdminSettingsPage = lazy(() => import("@/pages/admin/AdminSettingsPage"));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function PageLoader() {
  return (
    <div className="mx-auto max-w-7xl px-4 py-16 text-sm text-[var(--text-secondary)]">
      Loading view…
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <MotionConfig reducedMotion="user">
        <BrowserRouter>
          <Suspense fallback={<PageLoader />}>
            <Routes>
              <Route element={<Layout />}>
                <Route path="/" element={<HomePage />} />
                <Route path="/assistant" element={<AssistantPage />} />
                <Route path="/catalogue" element={<CataloguePage />} />
                <Route path="/product/:id" element={<ProductDetailPage />} />
                <Route path="/compare" element={<ComparePage />} />
                <Route path="/policies" element={<PoliciesPage />} />
                <Route path="/evaluation" element={<EvaluationPage />} />
                <Route path="/verification" element={<VerificationLabPage />} />
                <Route path="/system" element={<SystemStatusPage />} />
                <Route path="/admin" element={<AdminLayout />}>
                  <Route index element={<AdminDashboardPage />} />
                  <Route path="feedback" element={<AdminFeedbackPage />} />
                  <Route path="catalogue" element={<AdminCataloguePage />} />
                  <Route path="products/new" element={<AdminProductFormPage />} />
                  <Route path="products/:id/edit" element={<AdminProductFormPage />} />
                  <Route path="inventory" element={<AdminInventoryPage />} />
                  <Route path="audit" element={<AdminAuditPage />} />
                  <Route path="settings" element={<AdminSettingsPage />} />
                </Route>
                <Route path="*" element={<HomePage />} />
              </Route>
            </Routes>
          </Suspense>
        </BrowserRouter>
      </MotionConfig>
    </QueryClientProvider>
  );
}
