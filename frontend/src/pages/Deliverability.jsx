import React, { useState, useEffect, useCallback } from 'react';
import {
  Shield,
  AlertTriangle,
  CheckCircle,
  XCircle,
  RefreshCw,
  TrendingUp,
  AlertOctagon,
  Info,
  Globe,
  Mail,
  Activity,
  Server
} from 'lucide-react';
import api from '../api';

import { Card, CardHeader, CardTitle, CardContent, CardDescription, CardFooter, Button, Badge, LoadingSpinner, EmptyState } from '../components/ui';
import { useToast } from '../context/ToastContext';

/* ─── SVG Arc Gauge ──────────────────────────────────────────── */
function ScoreGauge({ score }) {
  const R = 52;
  const C = 2 * Math.PI * R;
  const arc = C * 0.75;
  const filled = arc * (score / 100);
  
  const colorClass = score >= 80 ? 'gauge-fill-good' : score >= 60 ? 'gauge-fill-warning' : 'gauge-fill-danger';
  const labelColor = score >= 80 ? '#10b981' : score >= 60 ? '#f59e0b' : '#ef4444';

  return (
    <div className="relative flex items-center justify-center" style={{ width: 160, height: 160 }}>
      <svg width="160" height="160" viewBox="0 0 120 120">
        <circle
          className="gauge-track"
          cx="60" cy="60" r={R}
          strokeDasharray={`${arc} ${C - arc}`}
          strokeDashoffset={C * 0.125}
          transform="rotate(135 60 60)"
        />
        <circle
          className={`gauge-fill ${colorClass}`}
          cx="60" cy="60" r={R}
          strokeDasharray={`${filled} ${C - filled}`}
          strokeDashoffset={C * 0.125}
          transform="rotate(135 60 60)"
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-4xl font-bold tabular-nums stat-number" style={{ color: labelColor }}>{score}</span>
        <span className="text-xs mt-0.5 text-ink-500">/ 100</span>
      </div>
    </div>
  );
}

function StatusIcon({ status }) {
  if (status === 'pass' || status === 'valid') return <CheckCircle className="w-5 h-5 text-emerald-500 shrink-0" />;
  if (status === 'warning') return <AlertTriangle className="w-5 h-5 text-amber-500 shrink-0" />;
  if (status === 'fail' || status === 'missing' || status === 'invalid') return <XCircle className="w-5 h-5 text-red-500 shrink-0" />;
  return <Info className="w-5 h-5 text-ink-400 shrink-0" />;
}

const mapDnsRecord = (record, type) => {
  if (!record) return { status: 'unknown', record_value: null };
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
  
  const [loading, setLoading] = useState(true);
  const [verifyingDns, setVerifyingDns] = useState(false);
  const [fixing, setFixing] = useState(false);

  const fetchData = useCallback(async () => {
    try {
      setLoading(true);
      // Fetch mailbox context
      const mbRes = await api.get('/api/email-provider/me');
      if (mbRes.data) {
        setMailbox(mbRes.data);
      }
      
      // Fetch health score
      const healthRes = await api.get('/api/deliverability/health');
      setHealthScore(healthRes.data);
    } catch (err) {
      console.error(err);
      toast.error('Failed to load deliverability data');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetchData(); }, [fetchData]);

  const verifyDomain = async () => {
    if (!mailbox?.from_email) return;
    const domain = mailbox.from_email.split('@')[1];
    
    setVerifyingDns(true);
    try {
      const res = await api.post('/api/deliverability/check-dns', { domain });
      setDnsResults(res.data);
      toast.success('Domain verification complete');
    } catch (err) {
      toast.error('Failed to verify domain');
    } finally {
      setVerifyingDns(false);
    }
  };

  const handleSafetyDiagnostics = async () => {
    setFixing(true);
    try {
      const res = await api.post('/api/deliverability/safety-diagnostics');
      const hasIssues = res.data.risky_behaviors?.length > 0;
      toast[hasIssues ? 'warning' : 'success'](
        hasIssues ? `Diagnostics complete — ${res.data.risky_behaviors.length} issue(s) found` : 'Diagnostics complete — no issues found'
      );
    } catch {
      toast.error('Diagnostics failed');
    } finally {
      setFixing(false);
    }
  };

  if (loading) {
    return (
      <div className="flex h-[50vh] items-center justify-center">
        <LoadingSpinner size="lg" />
      </div>
    );
  }

  if (!mailbox) {
    return (
      <div className="max-w-4xl mx-auto py-12">
        <EmptyState
          icon={Mail}
          title="No Mailbox Connected"
          description="You need to connect an email provider before monitoring deliverability."
          action={{
            label: "Go to Mailboxes",
            onClick: () => window.location.href = '/mailboxes'
          }}
        />
      </div>
    );
  }

  const pct = Math.min(100, (healthScore?.daily_limit?.sent / healthScore?.daily_limit?.limit) * 100) || 0;
  const domain = mailbox.from_email.split('@')[1];

  return (
    <div className="p-6 space-y-6 max-w-[1400px] mx-auto animate-in fade-in slide-in-from-bottom-4 duration-500">
      
      {/* Header Context */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 bg-surface p-5 rounded-xl border border-ink-200 shadow-sm">
        <div className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-full bg-brand-100 text-brand-600 flex items-center justify-center shrink-0">
            <Globe className="w-6 h-6" />
          </div>
          <div>
            <h1 className="text-xl font-bold text-ink-900 tracking-tight">{domain}</h1>
            <p className="text-sm text-ink-500 flex items-center gap-2">
              <Mail className="w-3.5 h-3.5" /> {mailbox.from_email}
              <span className="text-ink-300">•</span>
              <Server className="w-3.5 h-3.5" /> <span className="capitalize">{mailbox.provider_type}</span>
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" onClick={verifyDomain} isLoading={verifyingDns} icon={<Shield className="w-4 h-4" />}>
            Verify Domain
          </Button>
          <Button variant="outline" onClick={fetchData} icon={<RefreshCw className="w-4 h-4" />}>
            Refresh
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* ── Health Score Card ── */}
        <Card className="lg:col-span-1 border-brand-200 shadow-sm relative overflow-hidden">
          <div className="absolute top-0 inset-x-0 h-1 bg-gradient-to-r from-brand-400 to-emerald-400" />
          <CardHeader>
            <CardTitle>Health Score</CardTitle>
            <CardDescription>Overall mailbox sending reputation</CardDescription>
          </CardHeader>

          <CardContent className="flex flex-col items-center py-2 gap-4">
            <ScoreGauge score={healthScore?.score || 0} />
            <div className="-mt-2">
              <Badge variant={healthScore?.score >= 80 ? 'success' : healthScore?.score >= 60 ? 'warning' : 'destructive'}>
                {healthScore?.status?.toUpperCase() || 'UNKNOWN'}
              </Badge>
            </div>

            {/* Daily limit bar */}
            <div className="w-full mt-4 p-4 bg-ink-50 rounded-xl space-y-2">
              <div className="flex justify-between text-sm">
                <span className="text-ink-600 font-medium">Daily Send Volume</span>
                <span className="font-semibold text-ink-900">
                  {healthScore?.daily_limit?.sent || 0} / {healthScore?.daily_limit?.limit || 0}
                </span>
              </div>
              <div className="w-full rounded-full h-2 bg-ink-200">
                <div
                  className="h-2 rounded-full transition-all duration-700 bg-brand-500"
                  style={{ width: `${pct}%` }}
                />
              </div>
              <p className="text-xs text-ink-500 text-center pt-1">
                Warmup Day {healthScore?.checks?.warmup?.message?.match(/\d+/)?.[0] || 1} — Next limit: {healthScore?.daily_limit?.next_limit}
              </p>
            </div>
          </CardContent>

          <CardFooter>
            <Button className="w-full" onClick={handleSafetyDiagnostics} isLoading={fixing} variant="outline" icon={<Activity className="w-4 h-4" />}>
              Run Pre-flight Diagnostics
            </Button>
          </CardFooter>
        </Card>

        <div className="lg:col-span-2 space-y-6">
          
          {/* DNS Authentication Status */}
          {dnsResults && (
            <Card className="border-ink-200 shadow-sm">
              <CardHeader className="bg-surface border-b border-ink-100 pb-4">
                <CardTitle className="text-ink-900 flex items-center gap-2">
                  <Shield className="w-5 h-5 text-emerald-500" /> Domain Authentication
                </CardTitle>
                <CardDescription className="text-ink-500">DNS records verification for {domain}</CardDescription>
              </CardHeader>
              <CardContent className="p-0">
                <div className="divide-y divide-ink-100">
                  {[
                    { key: 'SPF', data: mapDnsRecord(dnsResults.spf, 'SPF'), desc: 'Sender Policy Framework' },
                    { key: 'DKIM', data: mapDnsRecord(dnsResults.dkim, 'DKIM'), desc: 'DomainKeys Identified Mail' },
                    { key: 'DMARC', data: mapDnsRecord(dnsResults.dmarc, 'DMARC'), desc: 'Domain-based Message Authentication' },
                    { key: 'MX', data: mapDnsRecord(dnsResults.mx, 'MX'), desc: 'Mail Exchange Records' }
                  ].map(({ key, data, desc }) => (
                    <div key={key} className="p-4 hover:bg-ink-50/50 transition-colors flex items-center justify-between">
                      <div className="flex gap-4 items-center">
                        <StatusIcon status={data.status} />
                        <div>
                          <div className="flex items-center gap-2">
                            <h4 className="font-semibold text-ink-900">{key}</h4>
                            <Badge variant={data.status === 'valid' ? 'success' : 'destructive'} className="text-[10px] px-1.5 py-0">
                              {data.status.toUpperCase()}
                            </Badge>
                          </div>
                          <p className="text-xs text-ink-500">{desc}</p>
                        </div>
                      </div>
                      {data.status === 'missing' && data.record_value && (
                         <div className="text-xs bg-ink-100 p-2 rounded max-w-xs overflow-auto font-mono text-ink-600">
                           {data.record_value}
                         </div>
                      )}
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}

          {/* System Metrics */}
          <Card>
            <CardHeader>
              <CardTitle>Delivery Metrics</CardTitle>
              <CardDescription>Live performance tracking based on sending history</CardDescription>
            </CardHeader>
            <CardContent className="p-0">
              <div className="divide-y divide-ink-100">
                {healthScore?.checks && Object.entries(healthScore.checks).filter(([k]) => k !== 'warmup').map(([key, check]) => (
                  <div key={key} className="p-4 hover:bg-ink-50/50 transition-colors flex items-start justify-between gap-4">
                    <div className="flex gap-3 items-start flex-1">
                      <StatusIcon status={check.status} />
                      <div>
                        <h4 className="text-sm font-medium capitalize text-ink-900 mb-0.5">
                          {key.replace(/_/g, ' ')}
                        </h4>
                        <p className="text-sm text-ink-600">{check.message}</p>
                      </div>
                    </div>
                    {check.implemented === false && (
                      <Badge variant="secondary" className="shrink-0 text-xs font-normal">
                        Not Configured
                      </Badge>
                    )}
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>

          {/* Recommendations */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <TrendingUp className="w-4 h-4 text-brand-600" />
                Actionable Recommendations
              </CardTitle>
            </CardHeader>
            <CardContent>
              {healthScore?.warnings?.length > 0 && (
                <div className="mb-5 p-4 rounded-xl bg-red-50 border border-red-100 text-red-800">
                  <h5 className="text-sm font-semibold mb-2 flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4" /> Critical Warnings
                  </h5>
                  <ul className="space-y-2 text-sm pl-6 list-disc">
                    {healthScore.warnings.map((w, i) => (
                      <li key={i}>{w.replace('🚨 CRITICAL: ', '').replace('⚠️ ', '')}</li>
                    ))}
                  </ul>
                </div>
              )}
              <ul className="space-y-3">
                {healthScore?.recommendations?.map((rec, i) => (
                  <li key={i} className="flex gap-3 text-sm text-ink-700">
                    <Info className="w-4 h-4 shrink-0 mt-0.5 text-brand-500" />
                    {rec.replace('URGENT: ', '')}
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
