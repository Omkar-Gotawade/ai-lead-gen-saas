import React, { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import {
  Mail,
  Plus,
  X,
  Server,
  ShieldCheck,
  CheckCircle,
  AlertTriangle,
  Activity,
  Settings2,
  Trash2,
  Globe,
  Sparkles,
  Zap,
  Clock,
  ArrowRight,
  CheckCircle2,
  HelpCircle,
  RefreshCw
} from 'lucide-react';
import {
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardContent,
  CardFooter,
  Button,
  Input,
  PasswordInput,
  Badge,
  EmptyState,
  LoadingSpinner,
  ConfirmDialog
} from '../components/ui';
import api from '../api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';

export default function Mailboxes() {
  const { user } = useAuth();
  const toast = useToast();
  const [mailboxes, setMailboxes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const [step, setStep] = useState(1); // 1 = Select Provider, 2 = Configure

  const [form, setForm] = useState({
    provider_type: 'smtp',
    preset: 'custom',
    smtp_host: '',
    smtp_port: 587,
    smtp_username: '',
    smtp_password: '',
    sendgrid_api_key: '',
    sendgrid_webhook_public_key: '',
    from_email: '',
    from_name: ''
  });

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [testingId, setTestingId] = useState(null);
  const [testStatusById, setTestStatusById] = useState({});
  const [deleteDialog, setDeleteDialog] = useState({ isOpen: false, id: null });
  const [isDeleting, setIsDeleting] = useState(false);
  const [healthSummary, setHealthSummary] = useState(null);

  const fetchMailboxes = useCallback(async () => {
    try {
      setLoading(true);
      const [res, healthRes] = await Promise.all([
        api.get('/api/email-provider/me'),
        api.get('/api/deliverability/health').catch(() => ({ data: null })),
      ]);
      setHealthSummary(healthRes.data || null);
      if (res.data) {
        setMailboxes([res.data]);
      } else {
        setMailboxes([]);
      }
    } catch (err) {
      console.error(err);
      toast.error('Failed to load mailboxes');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchMailboxes(); }, [fetchMailboxes]);

  const handleProviderSelect = (preset) => {
    let updates = { preset, provider_type: 'smtp' };

    if (preset === 'google') {
      updates = { ...updates, smtp_host: 'smtp.gmail.com', smtp_port: 587 };
    } else if (preset === 'microsoft') {
      updates = { ...updates, smtp_host: 'smtp.office365.com', smtp_port: 587 };
    } else if (preset === 'zoho') {
      updates = { ...updates, smtp_host: 'smtp.zoho.com', smtp_port: 587 };
    } else if (preset === 'sendgrid') {
      updates = { ...updates, provider_type: 'sendgrid' };
    } else {
      updates = { ...updates, smtp_host: '', smtp_port: 587 };
    }

    setForm(prev => ({ ...prev, ...updates }));
    setIsEditing(false);
    setStep(2);
    setShowModal(true);
  };

  const handleConnect = async (e) => {
    e.preventDefault();
    setIsSubmitting(true);
    try {
      const payload = {
        provider_type: form.provider_type,
        from_email: form.from_email,
        from_name: form.from_name
      };

      if (form.provider_type === 'smtp') {
        payload.smtp_host = form.smtp_host;
        payload.smtp_port = parseInt(form.smtp_port, 10);
        payload.smtp_username = form.smtp_username || form.from_email;
        if (form.smtp_password) {
          payload.smtp_password = form.smtp_password;
        }
      } else {
        if (form.sendgrid_api_key) {
          payload.sendgrid_api_key = form.sendgrid_api_key;
        }
        payload.sendgrid_webhook_public_key = form.sendgrid_webhook_public_key;
      }

      const res = await api.post('/api/email-provider/connect', payload);
      if (res.data?.id) {
        setTestStatusById(prev => {
          const next = { ...prev };
          delete next[res.data.id];
          return next;
        });
      }
      toast.success('Mailbox settings saved. Send a test email to verify SMTP delivery.');
      setShowModal(false);
      resetForm();
      await fetchMailboxes();
    } catch (error) {
      const detail = error.response?.data?.detail;
      const msg = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(e => e.msg || e).join(', ') : 'Failed to save mailbox settings';
      toast.error(msg);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSendTestEmail = async (box) => {
    const targetEmail = user?.email || box.from_email;
    if (!targetEmail) {
      toast.error('No recipient email available for test.');
      return;
    }
    setTestingId(box.id);
    try {
      await api.post('/api/email-provider/test', {
        to_email: targetEmail,
        subject: 'Prosario SMTP Connection Test',
        body: 'This is a test email from Prosario to verify your mailbox connection.',
      });
      setTestStatusById(prev => ({
        ...prev,
        [box.id]: {
          verified: true,
          message: `Test email accepted for delivery to ${targetEmail}.`,
        },
      }));
      toast.success(`Test email sent to ${targetEmail}. Mailbox verified.`);
    } catch (error) {
      const detail = error.response?.data?.detail || 'SMTP test failed.';
      setTestStatusById(prev => ({
        ...prev,
        [box.id]: {
          verified: false,
          message: detail,
        },
      }));
      toast.error(detail);
    } finally {
      setTestingId(null);
    }
  };

  const handleDelete = async () => {
    setIsDeleting(true);
    try {
      await api.delete('/api/email-provider/me');
      toast.success('Mailbox disconnected');
      setMailboxes([]);
      setDeleteDialog({ isOpen: false, id: null });
    } catch {
      toast.error('Failed to disconnect mailbox');
    } finally {
      setIsDeleting(false);
    }
  };

  const resetForm = () => {
    setStep(1);
    setIsEditing(false);
    setForm({
      provider_type: 'smtp',
      preset: 'custom',
      smtp_host: '',
      smtp_port: 587,
      smtp_username: '',
      smtp_password: '',
      sendgrid_api_key: '',
      sendgrid_webhook_public_key: '',
      from_email: '',
      from_name: ''
    });
  };

  if (loading) {
    return (
      <div className="flex h-[50vh] items-center justify-center">
        <LoadingSpinner size="lg" text="Loading sending infrastructure..." />
      </div>
    );
  }

  const activeCount = mailboxes.length;
  const totalDailyLimit = activeCount * 50;

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8">

      {/* ── Page Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-bold text-brand-600 uppercase tracking-wider">
              Outbound Infrastructure
            </span>
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
            <span className="text-xs text-ink-400 font-medium">Rotation Ready</span>
          </div>
          <h1 className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
            Mailbox Management
          </h1>
          <p className="text-sm text-ink-500 mt-1">
            Configure sending accounts, distribute outbound volume, and maintain 99%+ deliverability.
          </p>
        </div>

        <button
          onClick={() => { resetForm(); setShowModal(true); }}
          className="btn-primary-glow px-4 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 active:scale-[0.98] text-white text-xs font-bold flex items-center gap-2 transition-all shrink-0 self-start sm:self-auto shadow-md"
        >
          <Plus className="w-4 h-4" />
          <span>Connect Mailbox</span>
        </button>
      </div>

      {/* ── Infrastructure KPI Stats ── */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 md:gap-5">
        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Connected Accounts</span>
            <Server className="w-4 h-4 text-brand-600" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {activeCount} {activeCount === 1 ? 'Mailbox' : 'Mailboxes'}
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              {activeCount > 0 ? 'Auto-rotation load balanced' : 'No accounts connected'}
            </p>
          </div>
        </div>

        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Daily Send Capacity</span>
            <Activity className="w-4 h-4 text-brand-600" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {totalDailyLimit} / day
            </div>
            <p className="text-xs text-emerald-600 mt-1 font-medium flex items-center gap-1">
              <CheckCircle className="w-3 h-3" /> Safe sending ceiling
            </p>
          </div>
        </div>

        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Daily Quota</span>
            <Clock className="w-4 h-4 text-brand-600" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {healthSummary?.daily_limit
                ? <>{healthSummary.daily_limit.sent} <span className="text-sm font-medium text-ink-400">/ {healthSummary.daily_limit.limit}</span></>
                : '—'}
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              {healthSummary?.daily_limit ? 'Emails sent today vs daily limit' : 'Connect a mailbox to view daily quota'}
            </p>
          </div>
        </div>

        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Deliverability Score</span>
            <ShieldCheck className="w-4 h-4 text-emerald-600" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-emerald-600 tracking-tight">
              {healthSummary?.score != null ? `${healthSummary.score} / 100` : 'Not checked'}
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              {healthSummary?.score != null ? 'From Deliverability health check' : 'Run DNS check in Deliverability'}
            </p>
          </div>
        </div>
      </div>

      {/* ── Main Layout: Mailboxes List & Side Sentinel ── */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">

        {/* Left: Mailbox Cards (8 Cols) */}
        <div className="lg:col-span-8 space-y-5">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-xs font-bold uppercase tracking-wider text-ink-500">
              Active Sending Accounts ({mailboxes.length})
            </h2>
            <span className="text-xs text-ink-500 font-semibold">
              {mailboxes.length > 0 ? 'Configured' : 'Not configured'}
            </span>
          </div>

          {mailboxes.length === 0 ? (
            <div className="glass-card rounded-3xl p-12 text-center">
              <EmptyState
                icon={Mail}
                title="Connect a mailbox when you are ready to send"
                description="You can build campaigns and review prospects before connecting a mailbox. Sending stays blocked until a mailbox is connected and readiness checks pass."
                action={{
                  label: 'Connect Sending Mailbox',
                  onClick: () => setShowModal(true)
                }}
              />
            </div>
          ) : (
            <div className="space-y-4">
              {mailboxes.map((box) => {
                const domain = box.from_email?.split('@')[1] || 'domain.com';
                const providerLabel = box.provider_type === 'smtp'
                  ? (box.smtp_host?.includes('gmail') ? 'Google Workspace' : box.smtp_host?.includes('office365') ? 'Microsoft 365' : 'Custom SMTP')
                  : 'SendGrid API';
                const testStatus = testStatusById[box.id];
                const isVerified = testStatus?.verified === true;
                const isTesting = testingId === box.id;

                return (
                  <div
                    key={box.id}
                    className="glass-card rounded-3xl p-6 relative overflow-hidden transition-all hover:border-brand-500/30 group"
                  >
                    {/* Top Accent Line */}
                    <div className={`absolute top-0 left-0 right-0 h-[2px] bg-gradient-to-r ${isVerified ? 'from-emerald-400 to-emerald-600' : 'from-amber-400 to-amber-500'}`} />

                    {/* Account Header */}
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-border-subtle">
                      <div className="flex items-center gap-3.5">
                        <div className="w-12 h-12 rounded-2xl bg-brand-500/10 text-brand-600 flex items-center justify-center shrink-0">
                          <Mail className="w-6 h-6" />
                        </div>
                        <div>
                          <div className="flex items-center gap-2">
                            <h3 className="font-display font-bold text-ink-900 text-base">
                              {box.from_email}
                            </h3>
                            {isVerified ? (
                              <span className="px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-600 text-[10px] font-bold uppercase tracking-wider flex items-center gap-1">
                                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                                Verified
                              </span>
                            ) : (
                              <span className="px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-600 text-[10px] font-bold uppercase tracking-wider flex items-center gap-1">
                                <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />
                                Configured
                              </span>
                            )}
                          </div>
                          <p className="text-xs text-ink-400 mt-0.5">
                            Sender Name: <strong className="text-ink-700">{box.from_name || 'Prosario Outbound'}</strong> · Domain: <strong className="text-ink-700">{domain}</strong>
                          </p>
                        </div>
                      </div>

                      <div className="flex items-center gap-2 self-end sm:self-auto">
                        <button
                          type="button"
                          disabled={isTesting}
                          onClick={() => handleSendTestEmail(box)}
                          className="px-3.5 py-2 rounded-xl text-xs font-semibold text-brand-600 bg-brand-500/10 hover:bg-brand-500/20 border border-brand-500/25 flex items-center gap-1.5 transition-all disabled:opacity-50"
                        >
                          <RefreshCw className={`w-3.5 h-3.5 ${isTesting ? 'animate-spin' : ''}`} />
                          <span>{isTesting ? 'Testing...' : 'Send Test Email'}</span>
                        </button>
                        <button
                          onClick={() => {
                            setIsEditing(true);
                            setStep(2);
                            setForm({
                              provider_type: box.provider_type,
                              preset: 'custom',
                              smtp_host: box.smtp_host || '',
                              smtp_port: box.smtp_port || 587,
                              smtp_username: box.smtp_username || box.from_email || '',
                              smtp_password: '',
                              sendgrid_api_key: '',
                              sendgrid_webhook_public_key: '',
                              from_email: box.from_email || '',
                              from_name: box.from_name || ''
                            });
                            setShowModal(true);
                          }}
                          className="px-3.5 py-2 rounded-xl text-xs font-semibold text-ink-700 bg-surface-1 hover:bg-surface-2 border border-border-subtle flex items-center gap-1.5 transition-all"
                        >
                          <Settings2 className="w-3.5 h-3.5" />
                          <span>Configure</span>
                        </button>
                        <button
                          onClick={() => setDeleteDialog({ isOpen: true, id: box.id })}
                          className="p-2 rounded-xl text-red-500 hover:text-red-600 hover:bg-red-500/10 border border-border-subtle transition-colors"
                          title="Disconnect mailbox"
                          aria-label="Disconnect mailbox"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </div>

                    {/* Account Specs & Health Grid */}
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-5">

                      {/* Provider Info */}
                      <div className="p-3.5 rounded-2xl bg-surface-1 border border-border-subtle">
                        <span className="text-[10px] font-bold text-ink-400 uppercase tracking-wider block mb-1">
                          Infrastructure Provider
                        </span>
                        <div className="font-bold text-ink-900 text-xs flex items-center gap-1.5">
                          <Server className="w-3.5 h-3.5 text-brand-600" />
                          {providerLabel}
                        </div>
                        <p className="text-[11px] text-ink-400 mt-0.5 font-mono truncate">
                          {box.smtp_host || 'api.sendgrid.com'}
                        </p>
                      </div>

                      {/* DNS Security Verification */}
                      <div className="p-3.5 rounded-2xl bg-surface-1 border border-border-subtle">
                        <span className="text-[10px] font-bold text-ink-400 uppercase tracking-wider block mb-1">
                          DNS Authentication
                        </span>
                        <div className="font-bold text-ink-800 text-xs flex items-center gap-1.5">
                          <ShieldCheck className="w-3.5 h-3.5 text-brand-500" />
                          <Link to="/deliverability" className="hover:underline text-brand-600">
                            Check SPF, DKIM & DMARC
                          </Link>
                        </div>
                        <p className="text-[11px] text-ink-400 mt-0.5">
                          Live DNS verification in Deliverability
                        </p>
                      </div>

                      {/* Daily Send Limit */}
                      <div className="p-3.5 rounded-2xl bg-surface-1 border border-border-subtle">
                        <span className="text-[10px] font-bold text-ink-400 uppercase tracking-wider block mb-1">
                          Daily Send Quota
                        </span>
                        <div className="font-bold text-ink-900 text-xs flex items-center justify-between">
                          <span>
                            {healthSummary?.daily_limit
                              ? `${healthSummary.daily_limit.sent} / ${healthSummary.daily_limit.limit} sent today`
                              : 'Quota unavailable'}
                          </span>
                        </div>
                        {healthSummary?.daily_limit && (
                          <div className="w-full bg-surface-3 rounded-full h-1.5 mt-2 overflow-hidden">
                            <div
                              className="bg-emerald-500 h-full rounded-full"
                              style={{
                                width: `${Math.min(100, Math.round((healthSummary.daily_limit.sent / Math.max(1, healthSummary.daily_limit.limit)) * 100))}%`,
                              }}
                            />
                          </div>
                        )}
                      </div>

                    </div>

                    {testStatus && (
                      <div
                        className={`mt-4 p-3 rounded-2xl border text-xs flex items-start gap-2 ${
                          testStatus.verified
                            ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-700 dark:text-emerald-300'
                            : 'bg-rose-500/10 border-rose-500/25 text-rose-700 dark:text-rose-300'
                        }`}
                      >
                        {testStatus.verified ? (
                          <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
                        ) : (
                          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                        )}
                        <span>{testStatus.message}</span>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Deliverability Best Practices & Presets (4 Cols) */}
        <div className="lg:col-span-4 space-y-6">

          {/* Multi-Mailbox Rotation Card */}
          <div className="glass-card rounded-3xl p-6 space-y-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-2xl bg-brand-500/10 text-brand-600 flex items-center justify-center shrink-0">
                <Zap className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-display font-bold text-ink-900 text-sm">
                  Auto-Rotation Engine
                </h3>
                <p className="text-xs text-ink-400">Load balancing & spam avoidance</p>
              </div>
            </div>

            <p className="text-xs text-ink-500 leading-relaxed">
              Prosario automatically distributes outbound emails across all connected mailboxes, ensuring no single mailbox exceeds 50 sends/day.
            </p>

            <div className="space-y-2 pt-2 border-t border-border-subtle text-xs">
              <div className="flex items-center gap-2 text-ink-600">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                <span>Zero domain reputation degradation</span>
              </div>
              <div className="flex items-center gap-2 text-ink-600">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                <span>Automatic 30-180s randomized intervals</span>
              </div>
              <div className="flex items-center gap-2 text-ink-600">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                <span>Spam complaint automatic isolation</span>
              </div>
            </div>
          </div>

          {/* Quick Connect Provider Presets */}
          <div className="glass-card rounded-3xl p-6 space-y-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-ink-500">
              Add Another Sending Provider
            </h3>

            <div className="space-y-2.5">
              {[
                { id: 'google', name: 'Google Workspace', desc: 'OAuth & App Passwords', icon: Globe },
                { id: 'microsoft', name: 'Microsoft 365 / Outlook', desc: 'Exchange SMTP', icon: Globe },
                { id: 'zoho', name: 'Zoho Mail', desc: 'Custom domain mailboxes', icon: Globe },
                { id: 'custom', name: 'Custom SMTP Server', desc: 'Self-hosted or Mailgun', icon: Server },
              ].map((prov) => (
                <button
                  key={prov.id}
                  onClick={() => handleProviderSelect(prov.id)}
                  className="w-full flex items-center justify-between p-3 rounded-2xl bg-surface-1 hover:bg-surface-2 border border-border-subtle group transition-all text-left"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-xl bg-surface-2 text-brand-600 flex items-center justify-center shrink-0 group-hover:bg-brand-500 group-hover:text-white transition-colors">
                      <prov.icon className="w-4 h-4" />
                    </div>
                    <div>
                      <p className="text-xs font-bold text-ink-900 group-hover:text-brand-600 transition-colors">
                        {prov.name}
                      </p>
                      <p className="text-[10px] text-ink-400">{prov.desc}</p>
                    </div>
                  </div>
                  <ArrowRight className="w-3.5 h-3.5 text-ink-300 group-hover:text-brand-600 group-hover:translate-x-1 transition-all" />
                </button>
              ))}
            </div>
          </div>

        </div>

      </div>

      {/* ── Connect Mailbox Modal ── */}
      {showModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Connect sending mailbox"
          onKeyDown={(e) => { if (e.key === 'Escape') { setShowModal(false); resetForm(); } }}
        >
          <div
            className="fixed inset-0 bg-black/65 backdrop-blur-md transition-opacity"
            onClick={() => { setShowModal(false); resetForm(); }}
          />
          <div
            className="relative w-full max-w-lg overflow-hidden rounded-3xl glass-card bg-surface-0 border border-border-subtle shadow-2xl z-10"
          >
            {/* Modal Header */}
            <div className="flex justify-between items-center px-6 py-5 border-b border-border-subtle">
              <div>
                <h2 className="text-base font-display font-bold text-ink-900">
                  {step === 1 ? 'Select Email Provider' : 'Configure Mailbox Credentials'}
                </h2>
                <p className="text-xs text-ink-400 mt-0.5">
                  {step === 1 ? 'Choose the provider for your sending domain' : 'Enter your SMTP connection details'}
                </p>
              </div>
              <button
                onClick={() => { setShowModal(false); resetForm(); }}
                className="text-ink-400 hover:text-ink-700 p-1.5 rounded-xl hover:bg-surface-2 transition-colors"
                aria-label="Close"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6">
              {step === 1 && (
                <div className="space-y-3">
                  {[
                    { id: 'google', name: 'Google Workspace', desc: 'Recommended · Connect via App Password', icon: Globe },
                    { id: 'microsoft', name: 'Microsoft 365', desc: 'Connect via Exchange SMTP', icon: Globe },
                    { id: 'zoho', name: 'Zoho Mail', desc: 'Connect via Zoho SMTP', icon: Globe },
                    { id: 'custom', name: 'Custom SMTP', desc: 'Any standard mail server', icon: Server },
                    { id: 'sendgrid', name: 'SendGrid', desc: 'Connect via API Key', icon: Mail },
                  ].map((p) => (
                    <button
                      key={p.id}
                      onClick={() => handleProviderSelect(p.id)}
                      className="w-full flex items-center gap-4 p-4 rounded-2xl text-left group transition-all bg-surface-1 hover:bg-surface-2 border border-border-subtle"
                    >
                      <div className="w-10 h-10 rounded-xl flex items-center justify-center bg-surface-2 text-brand-600 group-hover:bg-brand-500 group-hover:text-white transition-colors shrink-0">
                        <p.icon className="w-5 h-5" strokeWidth={1.75} />
                      </div>
                      <div className="flex-1">
                        <h4 className="font-bold text-ink-900 text-sm group-hover:text-brand-600 transition-colors">
                          {p.name}
                        </h4>
                        <p className="text-xs text-ink-400 mt-0.5">{p.desc}</p>
                      </div>
                      <ArrowRight className="w-4 h-4 text-ink-300 group-hover:text-brand-600 group-hover:translate-x-1 transition-all shrink-0" />
                    </button>
                  ))}
                </div>
              )}

              {step === 2 && (
                <form onSubmit={handleConnect} className="space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <Input
                      label="From Name"
                      placeholder="e.g. Omkar Gotawade"
                      value={form.from_name}
                      onChange={e => setForm({ ...form, from_name: e.target.value })}
                      required
                    />
                    <Input
                      label="From Email"
                      type="email"
                      placeholder="omkar@tryprosario.com"
                      value={form.from_email}
                      onChange={e => setForm({ ...form, from_email: e.target.value })}
                      required
                    />
                  </div>

                  {form.provider_type === 'smtp' && (
                    <>
                      <div className="grid grid-cols-3 gap-3">
                        <div className="col-span-2">
                          <Input
                            label="SMTP Host"
                            placeholder="smtp.gmail.com"
                            value={form.smtp_host}
                            onChange={e => setForm({ ...form, smtp_host: e.target.value })}
                            required
                          />
                        </div>
                        <div>
                          <Input
                            label="Port"
                            type="number"
                            value={form.smtp_port}
                            onChange={e => setForm({ ...form, smtp_port: e.target.value })}
                            required
                          />
                        </div>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <Input
                          label="Username"
                          placeholder="Usually your email"
                          value={form.smtp_username}
                          onChange={e => setForm({ ...form, smtp_username: e.target.value })}
                          helperText="Leave blank to use From Email"
                        />
                        <PasswordInput
                          label="App Password"
                          placeholder={isEditing ? 'Leave blank to keep current password' : 'Enter your App Password'}
                          value={form.smtp_password}
                          onChange={e => setForm({ ...form, smtp_password: e.target.value })}
                          helperText={isEditing ? 'Password saved securely. Leave blank to keep your current password.' : undefined}
                          required={!isEditing}
                        />
                      </div>

                      {['google', 'microsoft', 'zoho'].includes(form.preset) && (
                        <div className="p-3.5 rounded-2xl text-xs flex gap-2.5 bg-amber-500/10 border border-amber-500/20 text-amber-700 dark:text-amber-300">
                          <AlertTriangle className="w-4 h-4 shrink-0 text-amber-500 mt-0.5" />
                          <p className="leading-relaxed">
                            Use an <strong>App Password</strong> generated from your provider's security settings, rather than your personal password.
                          </p>
                        </div>
                      )}
                    </>
                  )}

                  {form.provider_type === 'sendgrid' && (
                    <>
                      <PasswordInput
                        label="SendGrid API Key"
                        placeholder="SG.xxxxxxxxxxxxx"
                        value={form.sendgrid_api_key}
                        onChange={e => setForm({ ...form, sendgrid_api_key: e.target.value })}
                        helperText="Stored encrypted; never share this key in feedback or support messages."
                        required
                      />
                      <Input
                        label="SendGrid Event Webhook Public Key"
                        placeholder="Paste the ECDSA public key from SendGrid"
                        value={form.sendgrid_webhook_public_key}
                        onChange={e => setForm({ ...form, sendgrid_webhook_public_key: e.target.value })}
                        helperText="Optional. Required to verify signed webhook events and process delivery or unsubscribe updates."
                      />
                    </>
                  )}

                  <div className="flex gap-3 pt-4 border-t border-border-subtle">
                    <button
                      type="button"
                      onClick={() => setStep(1)}
                      className="w-1/3 py-2.5 rounded-xl text-xs font-bold text-ink-700 bg-surface-1 hover:bg-surface-2 border border-border-subtle transition-all"
                    >
                      Back
                    </button>
                    <button
                      type="submit"
                      disabled={isSubmitting}
                      className="flex-1 py-2.5 rounded-xl text-xs font-bold text-white bg-brand-500 hover:bg-brand-600 btn-primary-glow transition-all disabled:opacity-50"
                    >
                      {isSubmitting ? 'Saving...' : isEditing ? 'Save Changes' : 'Connect Mailbox'}
                    </button>
                  </div>
                </form>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Disconnect Confirmation Dialog */}
      <ConfirmDialog
        isOpen={deleteDialog.isOpen}
        onCancel={() => setDeleteDialog({ isOpen: false, id: null })}
        onConfirm={handleDelete}
        title="Disconnect Mailbox"
        message="Are you sure you want to remove this mailbox? Active campaigns using this address will be paused."
        confirmLabel="Disconnect"
        variant="danger"
        loading={isDeleting}
      />
    </div>
  );
}
