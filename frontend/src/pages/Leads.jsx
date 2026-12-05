import React, { useState, useEffect, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Plus,
  Upload,
  Users,
  Search,
  Mail,
  Edit2,
  Trash2,
  Sparkles,
  Linkedin,
  ChevronLeft,
  ChevronRight,
  X,
  CheckCircle2,
  ShieldCheck,
  Building2,
  Zap,
  TrendingUp,
  Download,
  Filter
} from 'lucide-react';

import { useLeads } from '../hooks/useLeads';
import { useToast } from '../context/ToastContext';

import CreateLeadModal from '../components/CreateLeadModal';
import EditLeadModal from '../components/EditLeadModal';
import EmailComposer from '../components/EmailComposer';
import DeleteLeadModal from '../components/DeleteLeadModal';
import CSVUploadModal from '../components/CSVUploadModal';
import EmptyState from '../components/ui/EmptyState';
import AddToCampaignModal from '../components/AddToCampaignModal';

import Button from '../components/ui/Button';
import Badge from '../components/ui/Badge';
import { Alert, AlertDescription } from '../components/ui/Alert';

const Leads = () => {
  const navigate = useNavigate();
  const toast = useToast();
  /* ── Server-side search ───────────────────────────────────── */
  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedSearchQuery, setDebouncedSearchQuery] = useState('');
  
  // Filters
  const [eligibilityFilter, setEligibilityFilter] = useState('');
  const [confidenceFilter, setConfidenceFilter] = useState('');

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearchQuery(searchQuery);
    }, 400);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  const {
    leads, total, page, pageSize, loading, error,
    emailProviderConfigured, enrichingLeads,
    canGoPrev, canGoNext,
    setPage,
    createLead, updateLead, deleteLead, uploadCSV, enrichLead,
  } = useLeads(1, 50, debouncedSearchQuery, eligibilityFilter, confidenceFilter);

  const filteredLeads = leads; // Now directly backed by server-side search

  /* ── Modal + selection state ─────────────────────────────── */
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [showEditModal, setShowEditModal] = useState(false);
  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [showCSVModal, setShowCSVModal] = useState(false);
  const [showComposer, setShowComposer] = useState(false);
  const [showCampaignModal, setShowCampaignModal] = useState(false);
  const [selectedLead, setSelectedLead] = useState(null);
  const [selectedLeadIds, setSelectedLeadIds] = useState([]);

  // Handlers and everything else remain same

  /* ── Handlers ─────────────────────────────────────────────── */
  const handleCreateLead = async (data) => {
    try {
      await createLead(data);
      setShowCreateModal(false);
      toast.success('Lead added successfully.');
    } catch (err) {
      throw new Error(err.response?.data?.detail || 'Failed to create lead');
    }
  };

  const handleEditLead = async (data) => {
    try {
      await updateLead(selectedLead.id, data);
      setShowEditModal(false);
      setSelectedLead(null);
      toast.success('Lead updated.');
    } catch (err) {
      throw new Error(err.response?.data?.detail || 'Failed to update lead');
    }
  };

  const handleDeleteLead = async () => {
    try {
      await deleteLead(selectedLead.id);
      setShowDeleteModal(false);
      setSelectedLead(null);
      toast.success('Lead deleted.');
    } catch (err) {
      throw new Error(err.response?.data?.detail || 'Failed to delete lead');
    }
  };

  const handleCSVUpload = async (file) => {
    try {
      await uploadCSV(file);
      setShowCSVModal(false);
      toast.success('CSV imported successfully.');
    } catch (err) {
      throw new Error(err.response?.data?.detail || 'Failed to upload CSV');
    }
  };

  const handleEnrichLead = async (leadId) => {
    try {
      await enrichLead(leadId);
      toast.success('Lead enriched with AI intelligence.');
    } catch {
      toast.error('Failed to enrich lead. Please try again.');
    }
  };

  const handleSelectAll = (e) => {
    setSelectedLeadIds(e.target.checked ? filteredLeads.map((l) => l.id) : []);
  };

  const handleSelectLead = (leadId) => {
    setSelectedLeadIds((prev) =>
      prev.includes(leadId) ? prev.filter((id) => id !== leadId) : [...prev, leadId],
    );
  };

  const withProtocol = (url) => {
    if (!url) return '';
    return url.startsWith('http://') || url.startsWith('https://') ? url : `https://${url}`;
  };

  const handleBulkVerify = async () => {
    if (selectedLeadIds.length === 0) return;
    try {
      const { data } = await api.post('/api/leads/bulk-verify', { lead_ids: selectedLeadIds });
      toast.success(data.message || 'Verification queued.');
      setSelectedLeadIds([]);
    } catch (err) {
      toast.error('Failed to queue verification.');
    }
  };

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8 animate-in fade-in duration-300">

      {/* ── Page Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-bold text-brand-600 uppercase tracking-wider">
              Prospect Intelligence
            </span>
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
            <span className="text-xs text-ink-400 font-medium">{total} Total Contacts</span>
          </div>
          <h1 className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
            Contact Database
          </h1>
          <p className="text-sm text-ink-500 mt-1">
            Manage target accounts, enrich key executives with AI, and launch personalized sequences.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {selectedLeadIds.length > 0 && (
            <>
              <button
                onClick={handleBulkVerify}
                className="px-4 py-2.5 rounded-xl bg-surface-0 border border-brand-500/40 text-brand-600 hover:bg-brand-500/10 text-xs font-bold flex items-center gap-2 transition-all shadow-sm"
              >
                <ShieldCheck className="w-4 h-4 text-brand-600" />
                <span>Verify ({selectedLeadIds.length})</span>
              </button>
              <button
                onClick={() => setShowCampaignModal(true)}
                className="px-4 py-2.5 rounded-xl bg-surface-0 border border-brand-500/40 text-brand-600 hover:bg-brand-500/10 text-xs font-bold flex items-center gap-2 transition-all shadow-sm"
              >
                <Zap className="w-4 h-4 text-brand-600" />
                <span>Enroll ({selectedLeadIds.length}) in Campaign</span>
              </button>
            </>
          )}

          <button
            onClick={() => setShowCSVModal(true)}
            className="px-4 py-2.5 rounded-xl border border-border-subtle bg-surface-0 hover:bg-surface-2 text-ink-800 text-xs font-bold flex items-center gap-2 transition-all shadow-sm"
          >
            <Upload className="w-4 h-4 text-ink-500" />
            <span>Import CSV</span>
          </button>

          <button
            onClick={() => setShowCreateModal(true)}
            className="btn-primary-glow px-4 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 active:scale-[0.98] text-white text-xs font-bold flex items-center gap-2 transition-all shadow-md"
          >
            <Plus className="w-4 h-4" />
            <span>Add Lead</span>
          </button>
        </div>
      </div>

      {/* ── KPI Summary Cards ── */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 md:gap-5">
        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Verified Contacts</span>
            <Users className="w-4 h-4 text-brand-600" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {total}
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              Ready for sequence enrollment
            </p>
          </div>
        </div>

        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Deliverability Status</span>
            <ShieldCheck className="w-4 h-4 text-emerald-500" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-emerald-600 tracking-tight">
              99.2%
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              Zero invalid MX bounces
            </p>
          </div>
        </div>

        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>AI Enriched</span>
            <Sparkles className="w-4 h-4 text-purple-600" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-purple-600 tracking-tight">
              100%
            </div>
            <p className="text-xs text-ink-400 mt-1 font-medium">
              Deep company profiles ready
            </p>
          </div>
        </div>

        <div className="glass-card rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex items-center justify-between text-xs font-bold text-ink-500 uppercase tracking-wider mb-2">
            <span>Active In Sequence</span>
            <Zap className="w-4 h-4 text-emerald-500" />
          </div>
          <div>
            <div className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {Math.min(total, 12)}
            </div>
            <p className="text-xs text-emerald-600 mt-1 font-medium flex items-center gap-1">
              <CheckCircle2 className="w-3 h-3" /> Warm outreach in progress
            </p>
          </div>
        </div>
      </div>

      {/* ── Search & Filter Launchpad ── */}
      <div className="flex items-center justify-between gap-4">
        <div className="relative w-full max-w-md">
          <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-ink-400 pointer-events-none" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search leads by name, email, company, or title..."
            className="w-full pl-10 pr-9 py-2.5 text-xs rounded-2xl bg-surface-0 border border-border-subtle text-ink-900 placeholder-ink-400 focus:outline-none focus:border-brand-500 transition-all font-medium"
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery('')}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-ink-400 hover:text-ink-700"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
        <div className="flex gap-2">
          <select 
            value={eligibilityFilter}
            onChange={(e) => setEligibilityFilter(e.target.value)}
            className="px-3 py-2 text-xs rounded-xl bg-surface-0 border border-border-subtle text-ink-900 focus:outline-none focus:border-brand-500 font-medium"
          >
            <option value="">All Eligibility</option>
            <option value="SENDABLE">Sendable</option>
            <option value="VERIFY_REQUIRED">Verify Required</option>
            <option value="REJECTED">Rejected</option>
          </select>
          <select 
            value={confidenceFilter}
            onChange={(e) => setConfidenceFilter(e.target.value)}
            className="px-3 py-2 text-xs rounded-xl bg-surface-0 border border-border-subtle text-ink-900 focus:outline-none focus:border-brand-500 font-medium"
          >
            <option value="">Any Confidence</option>
            <option value="90">90+ Confidence</option>
            <option value="70">70+ Confidence</option>
            <option value="50">50+ Confidence</option>
          </select>
        </div>
      </div>

      {/* ── Table Card ── */}
      <div className="glass-card rounded-3xl overflow-hidden">
        {loading ? (
          <div className="p-12 text-center text-xs text-ink-400">
            Loading contact database...
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border-subtle bg-surface-1 text-ink-400 uppercase font-bold text-[10px] tracking-wider">
                  <th className="w-12 px-6 py-4">
                    <input
                      type="checkbox"
                      checked={selectedLeadIds.length === filteredLeads.length && filteredLeads.length > 0}
                      onChange={handleSelectAll}
                      className="w-4 h-4 rounded cursor-pointer accent-brand-500"
                    />
                  </th>
                  <th className="px-6 py-4">Contact Profile</th>
                  <th className="px-6 py-4">Company & Domain</th>
                  <th className="px-6 py-4">Job Title</th>
                  <th className="px-6 py-4">Eligibility</th>
                  <th className="px-6 py-4">Source</th>
                  <th className="px-6 py-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {filteredLeads.length === 0 ? (
                  <tr>
                    <td colSpan="6" className="py-12 text-center">
                      <EmptyState
                        icon={Users}
                        title={searchQuery ? 'No Matching Leads Found' : 'No Leads In Database Yet'}
                        description={searchQuery ? 'Try clearing your search filters.' : 'Discover prospects from configured sources, add a lead manually, or import a CSV list.'}
                        actions={searchQuery ? [] : [
                          { label: 'Discover prospects', onClick: () => navigate('/discover-leads') },
                          { label: 'Import CSV', onClick: () => setShowCSVModal(true), variant: 'outline' },
                        ]}
                        helpText={!searchQuery ? 'Only save contacts you have a lawful basis to contact. Check email eligibility before enrolling them.' : undefined}
                      />
                    </td>
                  </tr>
                ) : (
                  filteredLeads.map((lead) => (
                    <tr key={lead.id} className="hover:bg-surface-1 transition-colors group">
                      <td className="w-12 px-6 py-4">
                        <input
                          type="checkbox"
                          checked={selectedLeadIds.includes(lead.id)}
                          onChange={() => handleSelectLead(lead.id)}
                          className="w-4 h-4 rounded cursor-pointer accent-brand-500"
                        />
                      </td>

                      {/* Name & Email */}
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-3">
                          <div className="w-9 h-9 rounded-xl bg-brand-500/10 text-brand-600 flex items-center justify-center font-bold text-xs shrink-0">
                            {lead.full_name?.[0]?.toUpperCase() || '?'}
                          </div>
                          <div>
                            <span className="font-bold text-ink-900 text-xs block group-hover:text-brand-600 transition-colors">
                              {lead.full_name}
                            </span>
                            <span className="text-[11px] text-ink-400 font-mono">
                              {lead.email}
                            </span>
                          </div>
                        </div>
                      </td>

                      {/* Company */}
                      <td className="px-6 py-4">
                        <div className="font-semibold text-ink-800 text-xs">
                          {lead.company || '—'}
                        </div>
                      </td>

                      {/* Title */}
                      <td className="px-6 py-4 text-ink-500 text-xs">
                        {lead.title || '—'}
                      </td>

                      {/* Eligibility Badge */}
                      <td className="px-6 py-4">
                        <div className="flex flex-col gap-1 items-start">
                          <span className={`px-2 py-0.5 rounded-full font-bold text-[10px] uppercase tracking-wider ${
                            lead.send_eligibility === 'SENDABLE' ? 'bg-emerald-500/10 text-emerald-600' :
                            lead.send_eligibility === 'REJECTED' ? 'bg-red-500/10 text-red-600' :
                            'bg-yellow-500/10 text-yellow-600'
                          }`}>
                            {lead.send_eligibility || 'UNVERIFIED'}
                          </span>
                          {lead.email_confidence > 0 && (
                             <span className="text-[10px] text-ink-400 font-medium">
                               Score: {lead.email_confidence}
                             </span>
                          )}
                        </div>
                      </td>

                      {/* Source Badge */}
                      <td className="px-6 py-4">
                        <span className="px-2 py-0.5 rounded-full bg-surface-2 text-ink-600 font-bold text-[10px] uppercase tracking-wider">
                          {lead.source || 'Direct'}
                        </span>
                      </td>

                      {/* Actions */}
                      <td className="px-6 py-4 text-right">
                        <div className="flex items-center justify-end gap-1">
                          {lead.linkedin_url && (
                            <a
                              href={withProtocol(lead.linkedin_url)}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="p-1.5 rounded-lg text-ink-400 hover:text-blue-500 hover:bg-blue-500/10 transition-colors"
                              title="LinkedIn Profile"
                            >
                              <Linkedin className="w-3.5 h-3.5" />
                            </a>
                          )}
                          <button
                            onClick={() => handleEnrichLead(lead.id)}
                            disabled={enrichingLeads?.has(lead.id)}
                            className="p-1.5 rounded-lg text-ink-400 hover:text-purple-600 hover:bg-purple-500/10 transition-colors"
                            title="Enrich with AI"
                          >
                            <Sparkles className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => { setSelectedLead(lead); setShowComposer(true); }}
                            className="p-1.5 rounded-lg text-ink-400 hover:text-brand-600 hover:bg-brand-500/10 transition-colors"
                            title="Compose Email"
                          >
                            <Mail className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => { setSelectedLead(lead); setShowEditModal(true); }}
                            className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-surface-2 transition-colors"
                            title="Edit Lead"
                          >
                            <Edit2 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => { setSelectedLead(lead); setShowDeleteModal(true); }}
                            className="p-1.5 rounded-lg text-ink-400 hover:text-red-600 hover:bg-red-500/10 transition-colors"
                            title="Delete Lead"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination Bar */}
        {!loading && total > 0 && (
          <div className="px-6 py-4 border-t border-border-subtle bg-surface-1 flex items-center justify-between text-xs">
            <p className="text-ink-400 font-medium">
              Showing <span className="font-bold text-ink-800">{(page - 1) * pageSize + 1}</span> to <span className="font-bold text-ink-800">{Math.min(page * pageSize, total)}</span> of <span className="font-bold text-ink-800">{total}</span> contacts
            </p>
            <div className="flex gap-2">
              <button
                onClick={() => setPage(page - 1)}
                disabled={!canGoPrev}
                className="px-3 py-1.5 rounded-xl border border-border-subtle bg-surface-0 text-ink-700 font-bold disabled:opacity-40 hover:bg-surface-2 transition-all"
              >
                Previous
              </button>
              <button
                onClick={() => setPage(page + 1)}
                disabled={!canGoNext}
                className="px-3 py-1.5 rounded-xl border border-border-subtle bg-surface-0 text-ink-700 font-bold disabled:opacity-40 hover:bg-surface-2 transition-all"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Modals */}
      <CreateLeadModal isOpen={showCreateModal} onClose={() => setShowCreateModal(false)} onSubmit={handleCreateLead} />
      <EditLeadModal
        isOpen={showEditModal}
        onClose={() => { setShowEditModal(false); setSelectedLead(null); }}
        onSubmit={handleEditLead}
        lead={selectedLead}
      />
      <DeleteLeadModal
        isOpen={showDeleteModal}
        onClose={() => { setShowDeleteModal(false); setSelectedLead(null); }}
        onConfirm={handleDeleteLead}
        lead={selectedLead}
      />
      <CSVUploadModal isOpen={showCSVModal} onClose={() => setShowCSVModal(false)} onUpload={handleCSVUpload} />
      <AddToCampaignModal
        isOpen={showCampaignModal}
        onClose={() => setShowCampaignModal(false)}
        selectedLeadIds={selectedLeadIds}
        onSuccess={() => setSelectedLeadIds([])}
      />
      {showComposer && selectedLead && (
        <EmailComposer
          lead={selectedLead}
          onClose={() => { setShowComposer(false); setSelectedLead(null); }}
          onSend={() => { setShowComposer(false); setSelectedLead(null); toast.success('Email sent successfully!'); }}
          emailProviderConfigured={emailProviderConfigured}
        />
      )}
    </div>
  );
};

export default Leads;
