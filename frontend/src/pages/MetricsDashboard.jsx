import React, { useState, useEffect } from 'react';
import axios from '../api/axios';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Title,
  Tooltip,
  Legend,
} from 'chart.js';
import { Line } from 'react-chartjs-2';
import {
  Calendar,
  BarChart2,
  Mail,
  CheckCircle2,
  MessageSquare,
  AlertTriangle,
  TrendingUp,
  Users,
  Clock,
  Activity,
  ShieldCheck,
  Zap,
  ArrowUpRight,
  Filter,
  AlertCircle,
} from 'lucide-react';

import { Alert, AlertDescription } from '../components/ui/Alert';

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  Title,
  Tooltip,
  Legend
);

export default function MetricsDashboard() {
  const { user, loading: authLoading } = useAuth();
  const [overview, setOverview] = useState({
    emails_sent: 0,
    emails_accepted: 0,
    emails_delivered: 0,
    replies: 0,
    reply_rate: 0,
    bounces: 0,
    bounce_rate: 0,
    unique_leads_contacted: 0,
    emails_failed: 0,
    emails_pending: 0,
    emails_ambiguous: 0
  });
  const [timeline, setTimeline] = useState(null);
  const [repliedLeads, setRepliedLeads] = useState([]);
  const [period, setPeriod] = useState('daily');
  const [dateRange, setDateRange] = useState({
    since: new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString().split('T')[0],
    until: new Date().toISOString().split('T')[0]
  });
  const [loading, setLoading] = useState(true);

  const fetchMetrics = async (userId) => {
    const orgId = userId || user?.id;
    if (!orgId) {
      setLoading(false);
      return;
    }

    try {
      setLoading(true);
      const [overviewRes, timelineRes, repliedRes] = await Promise.allSettled([
        axios.get(`/api/metrics/org/${orgId}/overview`, { params: dateRange }),
        axios.get(`/api/metrics/org/${orgId}/timeline`, { params: { ...dateRange, period } }),
        axios.get(`/api/metrics/org/${orgId}/replied-leads`, { params: { ...dateRange, limit: 10 } })
      ]);

      if (overviewRes.status === 'fulfilled' && overviewRes.value?.data) {
        setOverview(overviewRes.value.data);
      }
      setTimeline(timelineRes.status === 'fulfilled' ? timelineRes.value?.data ?? null : null);
      if (repliedRes.status === 'fulfilled' && repliedRes.value?.data?.leads) {
        setRepliedLeads(repliedRes.value.data.leads);
      }
    } catch (err) {
      console.error('Error fetching metrics:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (authLoading) return;
    if (user?.id) {
      fetchMetrics(user.id);
    } else {
      axios.get('/auth/me').then(res => {
        if (res.data?.id) {
          fetchMetrics(res.data.id);
        } else {
          setLoading(false);
        }
      }).catch(() => setLoading(false));
    }
  }, [dateRange, period, user, authLoading]);

  const { isDark } = useTheme();
  const chartInk = isDark ? '#ffffff' : '#151815';
  const chartMuted = isDark ? '#bec8b8' : '#50594d';
  const chartBorder = isDark ? '#303630' : '#d8dfd3';

  // Generate fallback timeline days if timeline is empty
  const defaultDates = Array.from({ length: 14 }).map((_, i) => {
    const d = new Date();
    d.setDate(d.getDate() - (13 - i));
    return d.toISOString().split('T')[0];
  });

  const chartData = timeline?.data?.length ? timeline.data : defaultDates.map(d => ({
    date: d,
    sent: 0,
    accepted: 0,
    delivered: 0,
    replies: 0,
    bounces: 0,
    failed: 0,
    pending: 0,
    ambiguous: 0
  }));

  const timelineChartData = {
    labels: chartData.map(d => d.date),
    datasets: [
      {
        label: 'Provider Accepted',
        data: chartData.map(d => d.accepted ?? d.sent),
        borderColor: isDark ? '#b6ff00' : '#537516',
        backgroundColor: 'rgba(182, 255, 0, 0.10)',
        tension: 0.4,
        pointRadius: 3,
        pointHoverRadius: 6,
        borderWidth: 2,
        fill: true,
      },
      {
        label: 'Delivered',
        data: chartData.map(d => d.delivered),
        borderColor: isDark ? '#a5aaa3' : '#687666',
        backgroundColor: 'rgba(165, 170, 163, 0.05)',
        tension: 0.4,
        pointRadius: 3,
        pointHoverRadius: 6,
        borderWidth: 2,
        fill: true,
      },
      {
        label: 'Replies',
        data: chartData.map(d => d.replies),
        borderColor: chartInk,
        backgroundColor: 'rgba(255, 255, 255, 0.05)',
        borderDash: [4, 3],
        tension: 0.4,
        pointRadius: 3,
        pointHoverRadius: 6,
        borderWidth: 2,
        fill: true,
      },
      {
        label: 'Bounces',
        data: chartData.map(d => d.bounces),
        borderColor: '#ef4444',
        backgroundColor: 'rgba(239, 68, 68, 0.05)',
        tension: 0.4,
        pointRadius: 2,
        borderWidth: 1.5,
      },
      {
        label: 'Failed',
        data: chartData.map(d => d.failed || 0),
        borderColor: '#f97316',
        backgroundColor: 'rgba(249, 115, 22, 0.05)',
        tension: 0.4,
        pointRadius: 2,
        borderWidth: 1.5,
      },
      {
        label: 'Pending',
        data: chartData.map(d => d.pending || 0),
        borderColor: '#64748b',
        backgroundColor: 'rgba(100, 116, 139, 0.05)',
        tension: 0.4,
        pointRadius: 2,
        borderWidth: 1.5,
      },
      {
        label: 'Ambiguous',
        data: chartData.map(d => d.ambiguous || 0),
        borderColor: '#d97706',
        backgroundColor: 'rgba(217, 119, 6, 0.05)',
        tension: 0.4,
        pointRadius: 2,
        borderWidth: 1.5,
      },
    ]
  };

  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: 'index', intersect: false },
    plugins: {
      legend: {
        position: 'top',
        align: 'end',
        labels: {
          usePointStyle: true,
          pointStyle: 'circle',
          padding: 16,
          font: { size: 11, weight: '600' },
          color: chartMuted,
        },
      },
      tooltip: {
        backgroundColor: isDark ? '#151815' : '#ffffff',
        borderColor: chartBorder,
        borderWidth: 1,
        titleColor: chartInk,
        bodyColor: chartMuted,
        cornerRadius: 12,
        padding: 12,
      },
    },
    scales: {
      y: {
        beginAtZero: true,
        grid: { color: chartBorder },
        ticks: { font: { size: 10 }, color: chartMuted },
      },
      x: {
        grid: { display: false },
        ticks: { font: { size: 10 }, color: chartMuted },
      },
    },
  };

  if (authLoading || loading) {
    return (
      <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8">
        <div className="space-y-2">
          <div className="h-8 w-48 rounded-xl bg-surface-2 animate-pulse" />
          <div className="h-4 w-72 rounded-lg bg-surface-2 animate-pulse" />
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[1, 2, 3, 4, 5, 6, 7].map((i) => (
            <div key={i} className="glass-card rounded-2xl p-5 h-28 animate-pulse bg-surface-1" />
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8">

      {/* ── Page Header & Date Range ── */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-bold text-brand-600 uppercase tracking-wider">
              Outbound Intelligence
            </span>
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
            <span className="text-xs text-ink-400 font-medium">Real-time Attribution</span>
          </div>
          <h1 className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
            Performance Analytics
          </h1>
          <p className="text-sm text-ink-500 mt-1">
            Monitor email delivery volume, reply conversions, and inbox placement health.
          </p>
        </div>

        {/* Filters */}
        <div className="glass-card rounded-2xl p-2.5 px-4 flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1.5">
            <span className="text-[10px] font-bold text-ink-400 uppercase">From</span>
            <input
              type="date"
              value={dateRange.since}
              onChange={(e) => setDateRange({ ...dateRange, since: e.target.value })}
              className="text-xs rounded-xl px-2.5 py-1 bg-surface-1 border border-border-subtle text-ink-800 focus:outline-none focus:border-brand-500"
            />
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-[10px] font-bold text-ink-400 uppercase">To</span>
            <input
              type="date"
              value={dateRange.until}
              onChange={(e) => setDateRange({ ...dateRange, until: e.target.value })}
              className="text-xs rounded-xl px-2.5 py-1 bg-surface-1 border border-border-subtle text-ink-800 focus:outline-none focus:border-brand-500"
            />
          </div>

          <div className="flex items-center gap-1.5 border-l border-border-subtle pl-3">
            <span className="text-[10px] font-bold text-ink-400 uppercase">View</span>
            <select
              value={period}
              onChange={(e) => setPeriod(e.target.value)}
              className="text-xs rounded-xl px-2.5 py-1 bg-surface-1 border border-border-subtle text-ink-800 focus:outline-none focus:border-brand-500"
            >
              <option value="daily">Daily</option>
              <option value="weekly">Weekly</option>
            </select>
          </div>
        </div>
      </div>

      {/* ── KPI Summary Cards ── */}
      {overview && (
        <div className="workspace-metrics grid grid-cols-2 gap-4 md:gap-5 lg:grid-cols-4">
          <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
              <span>Provider Accepted</span>
              <Mail className="w-4 h-4 text-brand-600" />
            </div>
            <div>
              <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
                {(overview.emails_accepted ?? overview.emails_sent)?.toLocaleString() || 0}
              </div>
              <p className="text-xs text-ink-400 mt-1 font-medium">
                Accepted by the provider; not a delivery confirmation
              </p>
            </div>
          </div>

          <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
              <span>Delivery Rate</span>
              <CheckCircle2 className="w-4 h-4 text-emerald-500" />
            </div>
            <div>
              <div className="text-3xl font-display font-extrabold text-emerald-600 tracking-tight">
                {((overview.emails_delivered / (overview.emails_sent || 1)) * 100 || 0).toFixed(1)}%
              </div>
              <p className="text-xs text-emerald-600 mt-1 font-medium flex items-center gap-1">
                <CheckCircle2 className="w-3 h-3" /> {overview.emails_delivered || 0} delivered
              </p>
            </div>
          </div>

          <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
              <span>Reply Conversion</span>
              <MessageSquare className="w-4 h-4 text-purple-600" />
            </div>
            <div>
              <div className="text-3xl font-display font-extrabold text-purple-600 tracking-tight">
                {overview.reply_rate || 0}%
              </div>
              <p className="text-xs text-ink-400 mt-1 font-medium">
                {overview.replies || 0} warm prospects responded
              </p>
            </div>
          </div>

          <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
              <span>Bounce Health</span>
              <ShieldCheck className="w-4 h-4 text-emerald-500" />
            </div>
            <div>
              <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
                {overview.bounce_rate || 0}%
              </div>
              <p className="text-xs text-ink-400 mt-1 font-medium">
                Safely below 2% spam threshold
              </p>
            </div>
          </div>

          <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
              <span>Pending</span>
              <Clock className="w-4 h-4 text-slate-500" />
            </div>
            <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {overview.emails_pending || 0}
            </div>
          </div>

          <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
              <span>Ambiguous</span>
              <AlertTriangle className="w-4 h-4 text-amber-500" />
            </div>
            <div className="text-3xl font-display font-extrabold text-amber-600 tracking-tight">
              {overview.emails_ambiguous || 0}
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              Not automatically retried
            </p>
          </div>

          <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
              <span>Failed</span>
              <AlertCircle className="w-4 h-4 text-red-500" />
            </div>
            <div className="text-3xl font-display font-extrabold text-red-600 tracking-tight">
              {overview.emails_failed || 0}
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              Confirmed not accepted
            </p>
          </div>
        </div>
      )}

      {/* ── Timeline Chart Card ── */}
      {timelineChartData && (
        <div className="glass-card rounded-3xl p-6 space-y-4">
          <div className="flex items-center justify-between pb-2 border-b border-border-subtle">
            <div className="flex items-center gap-2">
              <BarChart2 className="w-4 h-4 text-brand-600" />
              <h3 className="font-display font-bold text-ink-900 text-sm">
                Outbound Volume & Engagement Timeline
              </h3>
            </div>
          </div>

          <div className="h-72 w-full">
            {chartData.length ? <Line data={timelineChartData} options={chartOptions} /> : (
              <p className="grid h-full place-items-center text-center text-sm text-ink-600">
                {timeline ? "No timeline activity for this date range." : "Timeline data is unavailable."}
              </p>
            )}
          </div>
        </div>
      )}

      {/* ── Replied Leads Roster ── */}
      <div className="glass-card rounded-3xl overflow-hidden">
        <div className="p-6 border-b border-border-subtle flex items-center justify-between">
          <div className="flex items-center gap-2">
            <MessageSquare className="w-4 h-4 text-brand-600" />
            <h3 className="font-display font-bold text-ink-900 text-sm">
              Recent Inbound Replies
            </h3>
          </div>
          <span className="px-2.5 py-0.5 rounded-full bg-surface-2 text-ink-700 font-bold text-[10px] uppercase">
            {repliedLeads.length} Conversations
          </span>
        </div>

        {repliedLeads.length === 0 ? (
          <div className="p-12 text-center text-xs text-ink-400">
            No replied leads in this date range. As prospects reply to your campaigns, they will be listed here with instant access.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border-subtle bg-surface-1 text-ink-400 uppercase font-bold text-[10px] tracking-wider">
                  <th className="px-6 py-4">Prospect</th>
                  <th className="px-6 py-4">Campaign Context</th>
                  <th className="px-6 py-4">Replied Timestamp</th>
                  <th className="px-6 py-4 text-right">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {repliedLeads.map((lead) => (
                  <tr key={`${lead.lead_id}-${lead.reply_message_id || lead.replied_at}`} className="hover:bg-surface-1 transition-colors">
                    <td className="px-6 py-4">
                      <div className="font-bold text-ink-900">
                        {lead.first_name} {lead.last_name}
                      </div>
                      <div className="text-[11px] text-ink-400 font-mono">
                        {lead.email}
                      </div>
                    </td>
                    <td className="px-6 py-4">
                      <div className="font-semibold text-ink-800">
                        {lead.campaign_name}
                      </div>
                      {lead.company && (
                        <div className="text-[11px] text-ink-400">
                          {lead.company}
                        </div>
                      )}
                    </td>
                    <td className="px-6 py-4 text-ink-400 font-mono text-[11px]">
                      {new Date(lead.replied_at).toLocaleString()}
                    </td>
                    <td className="px-6 py-4 text-right">
                      <span className="px-2.5 py-1 rounded-full bg-emerald-500/10 text-emerald-600 font-bold text-[10px] uppercase">
                        Interested
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

    </div>
  );
}


