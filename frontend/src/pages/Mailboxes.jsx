import React, { useState, useEffect, useCallback } from 'react';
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
  Globe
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
import { useToast } from '../context/ToastContext';

export default function Mailboxes() {
  const toast = useToast();
  const [mailboxes, setMailboxes] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showModal, setShowModal] = useState(false);
  const [step, setStep] = useState(1); // 1 = Select Provider, 2 = Configure

  const [form, setForm] = useState({
    provider_type: 'smtp',
    preset: 'custom',
    smtp_host: '',
    smtp_port: 587,
    smtp_username: '',
    smtp_password: '',
    sendgrid_api_key: '',
    from_email: '',
    from_name: ''
  });

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [deleteDialog, setDeleteDialog] = useState({ isOpen: false, id: null });
  const [isDeleting, setIsDeleting] = useState(false);

  const fetchMailboxes = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.get('/api/email-provider/me');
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
    setStep(2);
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
        payload.smtp_password = form.smtp_password;
      } else {
        payload.sendgrid_api_key = form.sendgrid_api_key;
      }

      await api.post('/api/email-provider/connect', payload);
      toast.success('Mailbox connected successfully');
      setShowModal(false);
      resetForm();
      await fetchMailboxes();
    } catch (error) {
      const detail = error.response?.data?.detail;
      const msg = typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(e => e.msg || e).join(', ') : 'Failed to connect mailbox';
      toast.error(msg);
    } finally {
      setIsSubmitting(false);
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
    setForm({
      provider_type: 'smtp',
      preset: 'custom',
      smtp_host: '',
      smtp_port: 587,
      smtp_username: '',
      smtp_password: '',
      sendgrid_api_key: '',
      from_email: '',
      from_name: ''
    });
  };

  if (loading) {
    return (
      <div className="flex h-[50vh] items-center justify-center">
        <LoadingSpinner size="lg" />
      </div>
    );
  }

  return (
    <div className="space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-500">

      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-ink-900 tracking-tight" style={{ fontFamily: 'Syne, system-ui, sans-serif' }}>
            Connected Mailboxes
          </h2>
          <p className="text-sm mt-1 text-ink-500">
            Manage the email accounts used to send campaigns.
          </p>
        </div>
        <Button onClick={() => setShowModal(true)} icon={<Plus className="w-4 h-4" />}>
          Add Mailbox
        </Button>
      </div>

      {/* Grid */}
      {mailboxes.length === 0 ? (
        <EmptyState
          icon={Mail}
          title="No Mailboxes Connected"
          description="Connect an email account to start sending automated outbound campaigns."
          action={{
            label: 'Connect a Mailbox',
            onClick: () => setShowModal(true)
          }}
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {mailboxes.map((box) => (
            <Card key={box.id} className="overflow-hidden group transition-all duration-200">
              <div className="h-[2px]" style={{ background: 'linear-gradient(90deg, #10b981, #059669)' }} />
              <CardContent className="p-6">
                <div className="flex justify-between items-start mb-4">
                  <div className="flex items-center gap-3">
                    <div
                      className="w-10 h-10 rounded-full flex items-center justify-center bg-brand-50 text-brand-500"
                    >
                      <Mail className="w-5 h-5" strokeWidth={1.75} />
                    </div>
                    <div>
                      <h3 className="font-semibold text-ink-900 truncate max-w-[180px]">{box.from_email}</h3>
                      <p className="text-xs mt-0.5 text-ink-500">{box.from_name || 'No display name'}</p>
                    </div>
                  </div>
                  <Badge variant="success" dot>Healthy</Badge>
                </div>

                <div
                  className="space-y-3 mt-5 pt-4"
                  style={{ borderTop: '1px solid var(--border-subtle)' }}
                >
                  <div className="flex justify-between text-sm">
                    <span className="flex items-center gap-1.5 text-ink-500">
                      <Server className="w-3.5 h-3.5" strokeWidth={1.75} /> Provider
                    </span>
                    <span className="font-medium text-ink-700 capitalize">{box.provider_type}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="flex items-center gap-1.5 text-ink-500">
                      <ShieldCheck className="w-3.5 h-3.5" strokeWidth={1.75} /> Authentication
                    </span>
                    <span className="text-emerald-400 font-medium flex items-center gap-1">
                      <CheckCircle className="w-3.5 h-3.5" strokeWidth={2} /> Verified
                    </span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="flex items-center gap-1.5 text-ink-500">
                      <Activity className="w-3.5 h-3.5" strokeWidth={1.75} /> Daily Limit
                    </span>
                    <span className="font-medium text-ink-700">0 / 50</span>
                  </div>
                </div>
              </CardContent>
              <CardFooter
                className="p-4 flex justify-end gap-2"
                style={{ borderTop: '1px solid var(--border-subtle)', background: 'var(--surface-1)' }}
              >
                <Button variant="outline" size="sm" onClick={() => {
                  setStep(2);
                  setForm({
                    provider_type: box.provider_type,
                    preset: 'custom',
                    smtp_host: box.smtp_host || '',
                    smtp_port: box.smtp_port || 587,
                    smtp_username: box.smtp_username || '',
                    smtp_password: '',
                    sendgrid_api_key: '',
                    from_email: box.from_email || '',
                    from_name: box.from_name || ''
                  });
                  setShowModal(true);
                }} icon={<Settings2 className="w-4 h-4" />}>
                  Manage
                </Button>
                <Button
                  variant="destructive"
                  size="sm"
                  onClick={() => setDeleteDialog({ isOpen: true, id: box.id })}
                  icon={<Trash2 className="w-4 h-4" />}
                />
              </CardFooter>
            </Card>
          ))}
        </div>
      )}

      {/* Connect Mailbox Modal */}
      {showModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center">
          <div
            className="absolute inset-0 bg-black/65 backdrop-blur-sm"
            onClick={() => { setShowModal(false); resetForm(); }}
          />
          <div
            className="relative w-full max-w-lg mx-4 overflow-hidden rounded-2xl animate-scale-in bg-white border border-[var(--border-subtle)] shadow-card-lg"
          >
            {/* Modal header */}
            <div
              className="flex justify-between items-center p-5"
              style={{ borderBottom: '1px solid var(--border-subtle)' }}
            >
              <div>
                <h2 className="text-base font-semibold text-ink-900">
                  {step === 1 ? 'Select Email Provider' : 'Configure Mailbox'}
                </h2>
                {step === 2 && (
                  <p className="text-xs mt-0.5 text-ink-500">
                    Fill in your credentials below
                  </p>
                )}
              </div>
              <button
                onClick={() => { setShowModal(false); resetForm(); }}
                className="text-ink-900/30 hover:text-ink-700 p-1 rounded-lg transition-colors"
                aria-label="Close"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6">
              {step === 1 && (
                <div className="space-y-2.5">
                  <p className="text-sm mb-4 text-ink-600">
                    Choose your email provider to connect a sending mailbox.
                  </p>

                  {[
                    { id: 'google', name: 'Google Workspace', desc: 'Connect via App Passwords', icon: Globe },
                    { id: 'microsoft', name: 'Microsoft 365', desc: 'Connect via App Passwords', icon: Globe },
                    { id: 'zoho', name: 'Zoho Mail', desc: 'Connect via App Passwords', icon: Globe },
                    { id: 'custom', name: 'Custom SMTP', desc: 'Any other SMTP provider', icon: Server },
                    { id: 'sendgrid', name: 'SendGrid', desc: 'Connect via API Key', icon: Mail },
                  ].map((p) => (
                    <button
                      key={p.id}
                      onClick={() => handleProviderSelect(p.id)}
                      className="w-full flex items-center gap-4 p-4 rounded-xl text-left group transition-all duration-150 border border-[var(--border-subtle)] bg-[var(--surface-1)] hover:bg-brand-50 hover:border-brand-200"
                      
                      
                    >
                      <div
                        className="w-10 h-10 rounded-xl flex items-center justify-center transition-colors duration-150 bg-white border border-[var(--border-subtle)] text-ink-500 group-hover:text-brand-500"
                      >
                        <p.icon className="w-5 h-5" strokeWidth={1.75} />
                      </div>
                      <div>
                        <h4 className="font-medium text-ink-900 text-sm group-hover:text-brand-600">{p.name}</h4>
                        <p className="text-xs mt-0.5 text-ink-500">{p.desc}</p>
                      </div>
                    </button>
                  ))}
                </div>
              )}

              {step === 2 && (
                <form onSubmit={handleConnect} className="space-y-5">
                  <div className="grid grid-cols-2 gap-4">
                    <Input
                      label="From Name"
                      placeholder="e.g. John Doe"
                      value={form.from_name}
                      onChange={e => setForm({ ...form, from_name: e.target.value })}
                      required
                    />
                    <Input
                      label="From Email"
                      type="email"
                      placeholder="john@company.com"
                      value={form.from_email}
                      onChange={e => setForm({ ...form, from_email: e.target.value })}
                      required
                    />
                  </div>

                  {form.provider_type === 'smtp' && (
                    <>
                      <div className="grid grid-cols-3 gap-4">
                        <div className="col-span-2">
                          <Input
                            label="SMTP Host"
                            placeholder="smtp.example.com"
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

                      <div className="grid grid-cols-2 gap-4">
                        <Input
                          label="Username"
                          placeholder="Usually your email"
                          value={form.smtp_username}
                          onChange={e => setForm({ ...form, smtp_username: e.target.value })}
                          helperText="Leave blank to use From Email"
                        />
                        <PasswordInput
                          label="App Password"
                          placeholder="••••••••"
                          value={form.smtp_password}
                          onChange={e => setForm({ ...form, smtp_password: e.target.value })}
                          required
                        />
                      </div>

                      {['google', 'microsoft', 'zoho'].includes(form.preset) && (
                        <div
                          className="p-3 rounded-xl text-xs flex gap-2 bg-amber-50 border border-amber-200"
                        >
                          <AlertTriangle className="w-4 h-4 shrink-0 text-amber-500" strokeWidth={1.75} />
                          <p className="text-amber-800">
                            Use an <strong className="text-amber-700">App Password</strong> from your{' '}
                            {form.preset === 'google' ? 'Google Account' : 'provider'} security settings, not your regular login password.
                          </p>
                        </div>
                      )}
                    </>
                  )}

                  {form.provider_type === 'sendgrid' && (
                    <PasswordInput
                      label="SendGrid API Key"
                      placeholder="SG.xxxxxxxxxxxxx"
                      value={form.sendgrid_api_key}
                      onChange={e => setForm({ ...form, sendgrid_api_key: e.target.value })}
                      required
                    />
                  )}

                  <div
                    className="flex gap-3 pt-4 mt-4"
                    style={{ borderTop: '1px solid var(--border-subtle)' }}
                  >
                    <Button type="button" variant="outline" onClick={() => setStep(1)} className="w-full">
                      Back
                    </Button>
                    <Button type="submit" isLoading={isSubmitting} className="w-full">
                      Connect Mailbox
                    </Button>
                  </div>
                </form>
              )}
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        isOpen={deleteDialog.isOpen}
        onClose={() => setDeleteDialog({ isOpen: false, id: null })}
        onConfirm={handleDelete}
        title="Disconnect Mailbox"
        description="Are you sure you want to remove this mailbox? Active campaigns using it will be paused."
        confirmLabel="Disconnect"
        variant="destructive"
        isLoading={isDeleting}
      />
    </div>
  );
}
