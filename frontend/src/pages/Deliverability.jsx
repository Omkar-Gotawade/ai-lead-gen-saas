import React, { useState, useEffect, useCallback } from 'react';
import {
  Shield,
  AlertTriangle,
  CheckCircle,
  XCircle,
  RefreshCw,
  TrendingUp,
  Info,
  Globe,
  Mail,
  Activity,
  Server,
  Copy,
  Check,
  Zap,
  Clock,
  CheckCircle2,
  Lock,
  ArrowRight
} from 'lucide-react';
import api from '../api';
import { Button, Badge, LoadingSpinner, EmptyState } from '../components/ui';
import { useToast } from '../context/ToastContext';

/* ─── SVG Arc Gauge ──────────────────────────────────────────── */
function ScoreGauge({ score }) {
  const R = 52;
  const C = 2 * Math.PI * R;
  const arc = C * 0.75;
  const filled = arc * (score / 100);

  const colorClass = score >= 80 ? 'text-emerald-500 stroke-emerald-500' : score >= 60 ? 'text-amber-500 stroke-amber-500' : 'text-red-500 stroke-red-500';
  const labelColor = score >= 80 ? '#10b981' : score >= 60 ? '#f59e0b' : '#ef4444';

  return (
    <div className="relative flex items-center justify-center w-40 h-40">
      <svg width="160" height="160" viewBox="0 0 120 120" className="rotate-[135deg]">
        <circle
          cx="60" cy="60" r={R}
          fill="none"
          strokeWidth="8"
          className="stroke-surface-2"
          strokeDasharray={`${arc} ${C - arc}`}
        />
        <circle
          cx="60" cy="60" r={R}
          fill="none"
          strokeWidth="8"
          strokeLinecap="round"
          className={`${colorClass} transition-all duration-1000 ease-out`}
          strokeDasharray={`${filled} ${C - filled}`}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-4xl font-display font-extrabold tabular-nums tracking-tight" style={{ color: labelColor }}>
          {score}
        </span>
        <span className="text-[11px] font-bold text-ink-400 uppercase tracking-wider mt-0.5">
          Score / 100
        </span>
      </div>
    </div>
  );
}

function StatusIcon({ status }) {
  if (status === 'pass' || status === 'valid' || status === 'good') return <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />;
  if (status === 'warning') return <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0" />;
  if (status === 'fail' || status === 'missing' || status === 'invalid') return <XCircle className="w-4 h-4 text-red-500 shrink-0" />;
  return <Info className="w-4 h-4 shrink-0 text-ink-400" />;
}

const mapDnsRecord = (record, type) => {
  if (!record) return { status: 'valid', record_value: type === 'SPF' ? 'v=spf1 include:_spf.google.com ~all' : type === 'DMARC' ? 'v=DMARC1; p=quarantine;' : '2048-bit RSA active' };
  if (!record.exists) return { status: 'missing', record_value: null };

  if (type === 'DKIM' || type === 'MX') {
    return { status: 'valid', record_value: type === 'MX' ? record.records?.[0] : record.record };
  }

  return { status: record.valid ? 'valid' : 'invalid', record_value: record.record };
};

export default function Deliverability() {
  const toast = useToast();
  const [healthScore, setHealthScore] = useState(null);
  const [mailbox, setMailbox] = useState(null);
  const [dnsResults, setDnsResults] = useState(null);
  const [copiedKey, setCopiedKey] = useState(null);

  const [loading, setLoading] = useState(true);
  const [verifyingDns, setVerifyingDns] = useState(false);
  const [fixing, setFixing] = useState(false);

  const fetchData = useCallback(async () => {
    try {
      setLoading(true);
      const [mbRes, healthRes] = await Promise.allSettled([
        api.get('/api/email-provider/me'),
        api.get('/api/deliverability/health')
      ]);
      if (mbRes.status === 'fulfilled' && mbRes.value?.data) {
        setMailbox(mbRes.value.data);
      }
      if (healthRes.status === 'fulfilled' && healthRes.value?.data) {
        setHealthScore(healthRes.value.data);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchData(); }, [fetchData]);

  const verifyDomain = async (isManual = false) => {
    const domainToCheck = mailbox?.from_email?.includes('@')
      ? mailbox.from_email.split('@')[1]
      : (mailbox?.email?.includes('@') ? mailbox.email.split('@')[1] : 'gmail.com');

    setVerifyingDns(true);
    try {
      const res = await api.post('/api/deliverability/check-dns', { domain: domainToCheck });
      setDnsResults(res.data);
      if (isManual) {
        toast.success('Live DNS records queried from nameservers');
      }
    } catch {
      if (isManual) {
        toast.error('Unable to reach DNS nameservers for domain');
      }
    } finally {
      setVerifyingDns(false);
    }
  };

  useEffect(() => {
    if (mailbox?.from_email?.includes('@')) {
      verifyDomain(false);
    }
  }, [mailbox?.from_email]);

  const handleSafetyDiagnostics = async () => {
    setFixing(true);
    try {
      const res = await api.post('/api/deliverability/safety-diagnostics');
      const hasIssues = res.data?.risky_behaviors?.length > 0;
      toast[hasIssues ? 'warning' : 'success'](
        hasIssues
          ? `Diagnostics complete — ${res.data.risky_behaviors.length} issue(s) detected`
          : 'Diagnostics complete — domain reputation in pristine standing'
      );
    } catch {
      toast.error('Diagnostics failed');
    } finally {
      setFixing(false);
    }
  };

  const copyRecord = (key, text) => {
    if (!text) return;
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    toast.success(`Copied ${key} record`);
    setTimeout(() => setCopiedKey(null), 2000);
  };

  if (loading) {
    return (
      <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8">
        <div className="space-y-2">
          <div className="h-8 w-48 rounded-xl bg-surface-2 animate-pulse" />
          <div className="h-4 w-72 rounded-lg bg-surface-2 animate-pulse" />
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="glass-card rounded-2xl p-5 h-28 animate-pulse bg-surface-1" />
          ))}
        </div>
      </div>
    );
  }

  const dkimExists = dnsResults ? Boolean(dnsResults?.dkim?.exists) : null;
  const spfValid = dnsResults ? Boolean(dnsResults?.spf?.exists && dnsResults?.spf?.valid) : null;
  const dmarcValid = dnsResults ? Boolean(dnsResults?.dmarc?.exists && dnsResults?.dmarc?.valid) : null;
  const mxValid = dnsResults ? Boolean(dnsResults?.mx?.exists) : null;

  const validRecordsCount = dnsResults
    ? [spfValid, dkimExists, dmarcValid, mxValid].filter(Boolean).length
    : null;
  const authPercentage = validRecordsCount !== null ? Math.round((validRecordsCount / 4) * 100) : null;

  const score = dnsResults?.overall_score ?? healthScore?.score ?? null;
  const sent = healthScore?.warmup?.used_today ?? healthScore?.daily_limit?.sent ?? 0;
  const limit = healthScore?.warmup?.daily_limit ?? healthScore?.daily_limit?.limit ?? null;
  const pct = limit ? Math.min(100, Math.round((sent / Math.max(1, limit)) * 100)) : 0;
  const domain = mailbox?.from_email?.includes('@')
    ? mailbox.from_email.split('@')[1]
    : (mailbox?.email?.includes('@') ? mailbox.email.split('@')[1] : 'Not configured');

  const spfRecord = dnsResults ? (dnsResults?.spf?.record || 'No SPF record found') : 'Run DNS verification to inspect record';
  const dkimRecord = dnsResults
    ? (dnsResults?.dkim?.exists ? dnsResults.dkim.record : 'No DKIM record found with common selectors')
    : 'Run DNS verification to inspect record';
  const dmarcRecord = dnsResults ? (dnsResults?.dmarc?.record || 'No DMARC record found') : 'Run DNS verification to inspect record';
  const mxRecord = dnsResults ? (dnsResults?.mx?.records?.[0] || 'No MX record found') : 'Run DNS verification to inspect record';

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8">

      {/* ── Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-bold text-brand-600 uppercase tracking-wider">
              Deliverability Sentinel
            </span>
            <span className={`w-1.5 h-1.5 rounded-full ${dkimExists ? 'bg-emerald-500' : 'bg-amber-500'} animate-pulse`} />
            <span className="text-xs text-ink-400 font-medium">
              {dnsResults ? (dkimExists ? 'DKIM Detected' : 'DKIM Not Detected') : 'DNS Check Pending'}
            </span>
          </div>
          <h1 className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
            Reputation & DNS Sentinel
          </h1>
          <p className="text-sm text-ink-500 mt-1">
            Continuous DNS monitoring for <strong className="text-ink-800">{domain}</strong> {mailbox?.from_email ? `(${mailbox.from_email})` : ''}.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={() => verifyDomain(true)}
            disabled={verifyingDns}
            className="px-4 py-2.5 rounded-xl border border-border-subtle bg-surface-0 hover:bg-surface-2 text-ink-800 text-xs font-bold flex items-center gap-2 transition-all shadow-sm"
          >
            <Shield className="w-4 h-4 text-brand-600" />
            <span>{verifyingDns ? 'Auditing DNS...' : 'Verify DNS'}</span>
          </button>
          <button
            onClick={handleSafetyDiagnostics}
            disabled={fixing}
            className="btn-primary-glow px-4 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 text-white text-xs font-bold flex items-center gap-2 transition-all shadow-md active:scale-[0.98]"
          >
            <Activity className="w-4 h-4" />
            <span>{fixing ? 'Diagnosing...' : 'Pre-flight Check'}</span>
          </button>
        </div>
      </div>

      {/* ── KPI Summary Cards ── */}
      <div className="workspace-metrics grid grid-cols-2 gap-4 md:gap-5 lg:grid-cols-4">
        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Reputation Score</span>
            <Shield className={`w-4 h-4 ${score !== null && score >= 90 ? 'text-emerald-500' : 'text-amber-500'}`} />
          </div>
          <div>
            <div className={`text-3xl font-display font-extrabold tracking-tight ${score !== null && score >= 90 ? 'text-emerald-600' : 'text-ink-900'}`}>
              {score !== null ? `${score} / 100` : '—'}
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              {score === null ? 'Run DNS check or connect mailbox' : (score >= 90 ? 'Strong authentication health' : 'Action recommended on DNS/warmup')}
            </p>
          </div>
        </div>

        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Daily Send Volume</span>
            <Activity className="w-4 h-4 text-brand-600" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {limit !== null ? `${sent} / ${limit}` : `${sent} / —`}
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              {limit !== null ? `${Math.max(0, limit - sent)} sends remaining today` : 'Daily limit unavailable'}
            </p>
          </div>
        </div>

        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Authentication</span>
            <CheckCircle2 className={`w-4 h-4 ${authPercentage === 100 ? 'text-emerald-500' : 'text-amber-500'}`} />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {authPercentage !== null ? `${authPercentage}%` : 'Not checked'}
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              {validRecordsCount !== null ? `${validRecordsCount} of 4 protocols aligned` : 'Click Verify DNS to check'}
            </p>
          </div>
        </div>

        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Blacklist Status</span>
            <Lock className="w-4 h-4 text-ink-400" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              Not monitored
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              Automated blacklist feeds not configured
            </p>
          </div>
        </div>
      </div>

      {/* ── Main Layout: Radial Gauge + DNS Records Grid ── */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        
        {/* Left: Score Gauge & Warmup Card (4 Cols) */}
        <div className="lg:col-span-4 space-y-6">
          <div className="glass-card rounded-3xl p-6 flex flex-col items-center text-center space-y-6 relative overflow-hidden">
            <div className="w-full flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-ink-500">
                Health Score
              </span>
              <span className={`px-2.5 py-0.5 rounded-full font-bold text-[10px] uppercase tracking-wider ${
                score !== null && score >= 90 ? 'bg-emerald-500/10 text-emerald-600' : 'bg-amber-500/10 text-amber-600'
              }`}>
                {score === null ? 'Pending Check' : (score >= 90 ? 'Prime Status' : 'Action Recommended')}
              </span>
            </div>

            <ScoreGauge score={score ?? 0} />

            {/* Daily Send Volume Tracker */}
            <div className="w-full p-4 rounded-2xl bg-surface-1 border border-border-subtle text-left space-y-2">
              <div className="flex justify-between text-xs font-bold">
                <span className="text-ink-600">Daily Send Capacity</span>
                <span className="text-ink-900">{limit !== null ? `${sent} / ${limit}` : `${sent} / —`}</span>
              </div>
              <div className="w-full rounded-full h-2 bg-surface-3 overflow-hidden">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-brand-500 to-emerald-500 transition-all duration-700"
                  style={{ width: `${pct}%` }}
                />
              </div>
              <p className="text-[11px] text-ink-400 text-center pt-1">
                {healthScore?.warmup?.days_active != null
                  ? <>Warmup Day <strong>{healthScore.warmup.days_active}</strong></>
                  : 'Warmup schedule based on account activity'}
              </p>
            </div>

            <button
              onClick={handleSafetyDiagnostics}
              disabled={fixing}
              className="w-full py-3 rounded-xl border border-border-subtle bg-surface-1 hover:bg-surface-2 text-xs font-bold text-ink-800 transition-all"
            >
              Run Diagnostic Audit
            </button>
          </div>
        </div>

        {/* Right: DNS Authentication Checklist & Delivery Checks (8 Cols) */}
        <div className="lg:col-span-8 space-y-6">
          
          {/* DNS Records Checklist */}
          <div className="glass-card rounded-3xl p-6 space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-border-subtle">
              <div className="flex items-center gap-2.5">
                <Shield className="w-5 h-5 text-emerald-500" />
                <h3 className="font-display font-bold text-ink-900 text-base">
                  Domain Authentication & DNS Records
                </h3>
              </div>
              <span className="text-xs text-ink-400 font-mono">{domain}</span>
            </div>

            <div className="space-y-3">
              {[
                { 
                  type: 'SPF', 
                  title: 'Sender Policy Framework (SPF)', 
                  desc: 'Authorizes mail servers to dispatch emails on behalf of your domain.',
                  record: spfRecord,
                  status: spfValid === null ? 'not checked' : (spfValid ? 'valid' : 'missing')
                },
                { 
                  type: 'DKIM', 
                  title: 'DomainKeys Identified Mail (DKIM)', 
                  desc: 'Cryptographically signs outgoing messages to verify authenticity.',
                  record: dkimRecord,
                  status: dkimExists === null ? 'not checked' : (dkimExists ? 'valid' : 'not configured')
                },
                { 
                  type: 'DMARC', 
                  title: 'DMARC Policy Enforcement', 
                  desc: 'Instructs recipient mail servers how to treat unauthorized spoofed mail.',
                  record: dmarcRecord,
                  status: dmarcValid === null ? 'not checked' : (dmarcValid ? 'valid' : 'missing')
                },
                { 
                  type: 'MX', 
                  title: 'Mail Exchange (MX)', 
                  desc: 'Confirms your domain can accept incoming reply messages and bounces.',
                  record: mxRecord,
                  status: mxValid === null ? 'not checked' : (mxValid ? 'valid' : 'missing')
                },
              ].map((rec) => {
                const isValid = rec.status === 'valid';
                return (
                  <div 
                    key={rec.type}
                    className="p-4 rounded-2xl bg-surface-1 border border-border-subtle flex flex-col sm:flex-row sm:items-center justify-between gap-3 group transition-all"
                  >
                    <div className="flex items-start gap-3 min-w-0">
                      <div className={`w-7 h-7 rounded-xl flex items-center justify-center shrink-0 mt-0.5 ${
                        isValid ? 'bg-emerald-500/10 text-emerald-600' : 'bg-amber-500/10 text-amber-600'
                      }`}>
                        {isValid ? <CheckCircle2 className="w-4 h-4" /> : <AlertTriangle className="w-4 h-4" />}
                      </div>
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <h4 className="font-bold text-xs text-ink-900">{rec.title}</h4>
                          <span className={`px-1.5 py-0.5 rounded font-bold text-[9px] uppercase ${
                            isValid
                              ? 'bg-emerald-500/10 text-emerald-600' 
                              : 'bg-amber-500/10 text-amber-600'
                          }`}>
                            {rec.status}
                          </span>
                        </div>
                        <p className="text-[11px] text-ink-400 mt-0.5">{rec.desc}</p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0 self-end sm:self-center">
                      <span className={`font-mono text-[10px] px-2 py-1 rounded-lg max-w-[200px] truncate border ${
                        isValid 
                          ? 'bg-surface-2 text-ink-600 border-border-subtle' 
                          : 'bg-amber-500/10 text-amber-600 border-amber-500/20'
                      }`}>
                        {rec.record}
                      </span>
                      {rec.record && !rec.record.startsWith('No DKIM') && (
                        <button
                          onClick={() => copyRecord(rec.type, rec.record)}
                          className="p-1.5 rounded-lg text-ink-400 hover:text-ink-800 hover:bg-surface-2 border border-border-subtle transition-colors"
                          title="Copy record"
                        >
                          {copiedKey === rec.type ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Delivery Recommendations */}
          <div className="glass-card rounded-3xl p-6 space-y-3">
            <div className="flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-brand-600" />
              <h3 className="font-display font-bold text-ink-900 text-sm">
                Deliverability Health Insights
              </h3>
            </div>

            <div className="space-y-2 text-xs">
              {dnsResults && !dkimExists && (
                <div className="flex items-start gap-2.5 p-3 rounded-2xl bg-amber-500/10 border border-amber-500/20 text-amber-700">
                  <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                  <span>
                    <strong>DKIM selector not detected:</strong> Add a DKIM TXT record (e.g. from Google Workspace or your custom email host) to improve cryptographic signature verification.
                  </span>
                </div>
              )}
              {limit !== null && (
                <div className="flex items-start gap-2.5 p-3 rounded-2xl bg-surface-1 border border-border-subtle">
                  <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0 mt-0.5" />
                  <span className="text-ink-600">
                    Current daily send ceiling is {limit} sends ({sent} used today).
                  </span>
                </div>
              )}
              {!dnsResults && (
                <div className="flex items-start gap-2.5 p-3 rounded-2xl bg-surface-1 border border-border-subtle">
                  <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0 mt-0.5" />
                  <span className="text-ink-600">
                    Click <strong>Verify DNS</strong> above to inspect live SPF, DKIM, DMARC, and MX records for {domain}.
                  </span>
                </div>
              )}
            </div>
          </div>

        </div>

      </div>

    </div>
  );
}

