import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom'
import { lazy, Suspense } from 'react'
import { AuthProvider, useAuth } from './context/AuthContext'
import { ToastProvider } from './context/ToastContext'
import { ThemeProvider } from './context/ThemeContext'
import ProtectedRoute from './components/ProtectedRoute'
import ErrorBoundary from './components/ErrorBoundary'
import LoadingSpinner from './components/ui/LoadingSpinner'
import Layout from './components/Layout'

/* ─── Lazy-loaded pages for code splitting ──────────────────── */
const Login            = lazy(() => import('./pages/Login'))
const Signup           = lazy(() => import('./pages/Signup'))
const RequestAccess    = lazy(() => import('./pages/RequestAccess'))
const AcceptInvite     = lazy(() => import('./pages/AcceptInvite'))
const VerifyEmail      = lazy(() => import('./pages/VerifyEmail'))
const AdminConsole     = lazy(() => import('./pages/AdminConsole'))
const LandingPage      = lazy(() => import('./pages/LandingPage'))
const Dashboard        = lazy(() => import('./pages/Dashboard'))
const Leads            = lazy(() => import('./pages/Leads'))
const Campaigns        = lazy(() => import('./pages/Campaigns'))
const CampaignEditor   = lazy(() => import('./pages/CampaignEditor'))
const MetricsDashboard = lazy(() => import('./pages/MetricsDashboard'))
const WebhooksDebug    = lazy(() => import('./pages/WebhooksDebug'))
const Deliverability   = lazy(() => import('./pages/Deliverability'))
const DiscoverLeadsPage = lazy(() => import('./pages/DiscoverLeadsPage'))
const Settings         = lazy(() => import('./pages/Settings'))
const Mailboxes        = lazy(() => import('./pages/Mailboxes'))
const Pricing          = lazy(() => import('./pages/Pricing'))
const UsageDashboard   = lazy(() => import('./pages/UsageDashboard'))
const GettingStarted = lazy(() => import('./pages/GettingStarted'))
const Welcome = lazy(() => import('./pages/Welcome'))
const OnboardingWizard = lazy(() => import('./pages/OnboardingWizard'))
const GuidedCampaign = lazy(() => import('./pages/GuidedCampaign'))
const DemoCampaign = lazy(() => import('./pages/DemoCampaign'))

/* ─── Inline page-load fallback ────────────────────────────── */
const PageFallback = () => (
  <div className="flex items-center justify-center h-full min-h-[400px]">
    <LoadingSpinner size="md" text="Loading…" />
  </div>
)

// Redirect authenticated users away from public routes
const AuthRoute = ({ children }) => {
  const { user, loading } = useAuth()
  if (loading) return <PageFallback />
  if (user) return <Navigate to="/dashboard" replace />
  return children
}

const AdminRoute = ({ children }) => {
  const { user, loading } = useAuth()
  if (loading) return <PageFallback />
  if (!user) return <Navigate to="/login" replace />
  if (user.role !== 'admin') return <Navigate to="/dashboard" replace />
  return children
}

function App() {
  return (
    <ErrorBoundary>
      <ThemeProvider>
        <AuthProvider>
          <ToastProvider>
            <Router>
              <Suspense fallback={<PageFallback />}>
                <Routes>
                  <Route path="/"              element={<AuthRoute><LandingPage /></AuthRoute>} />
                  <Route path="/login"         element={<AuthRoute><Login /></AuthRoute>} />
                  <Route path="/signup"        element={<AuthRoute><Signup /></AuthRoute>} />
                  <Route path="/request-access" element={<AuthRoute><RequestAccess /></AuthRoute>} />
                  <Route path="/accept-invite" element={<AuthRoute><AcceptInvite /></AuthRoute>} />
                  <Route path="/verify-email"  element={<VerifyEmail />} />

                  {/* Internal App */}
                  <Route
                    path="/*"
                    element={
                      <ProtectedRoute>
                        <Layout />
                      </ProtectedRoute>
                    }
                  >
                    <Route path="dashboard"          element={<Dashboard />} />
                    <Route path="welcome"            element={<Welcome />} />
                    <Route path="onboarding"         element={<OnboardingWizard />} />
                    <Route path="getting-started"    element={<GettingStarted />} />
                    <Route path="demo"               element={<DemoCampaign />} />
                    <Route path="leads"              element={<Leads />} />
                    <Route path="discover-leads"     element={<DiscoverLeadsPage />} />
                    <Route path="campaigns"          element={<Campaigns />} />
                    <Route path="campaigns/guided"   element={<GuidedCampaign />} />
                    <Route path="campaigns/guided/:guidedId" element={<GuidedCampaign />} />
                    <Route path="campaigns/:campaignId" element={<CampaignEditor />} />
                    <Route path="metrics"            element={<MetricsDashboard />} />
                    <Route path="webhooks"           element={<WebhooksDebug />} />
                    <Route path="deliverability"     element={<Deliverability />} />
                    <Route path="mailboxes"          element={<Mailboxes />} />
                    <Route path="pricing"            element={<Pricing />} />
                    <Route path="usage"              element={<UsageDashboard />} />
                    <Route path="settings"           element={<Settings />} />
                    <Route
                      path="admin"
                      element={
                        <AdminRoute>
                          <AdminConsole />
                        </AdminRoute>
                      }
                    />

                    {/* Default authenticated route → Dashboard */}
                    <Route path="*" element={<Navigate to="/dashboard" replace />} />
                  </Route>
                </Routes>
              </Suspense>
            </Router>
          </ToastProvider>
        </AuthProvider>
      </ThemeProvider>
    </ErrorBoundary>
  )
}

export default App
