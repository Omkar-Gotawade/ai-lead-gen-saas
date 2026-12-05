import React, { useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate, Link } from 'react-router-dom';
import {
  Plus,
  Play,
  Pause,
  Trash2,
  Calendar,
  Mail,
  ArrowRight,
  Sparkles,
  Layers,
  X
} from 'lucide-react';
import { useCampaigns } from '../hooks/useCampaigns';
import { useToast } from '../context/ToastContext';
import { Alert, AlertDescription, Button, Input, Badge, EmptyState, ConfirmDialog } from '../components/ui';

function Campaigns() {
  const navigate = useNavigate();
  const toast = useToast();
  const {
    campaigns,
    loading,
    error,
    hasEmailProvider,
    setError,
    createNewCampaign,
    removeCampaign,
    toggleCampaignStatus,
  } = useCampaigns();

  const [newCampaign, setNewCampaign] = useState({ name: '', description: '' });
  const [isCreating, setIsCreating] = useState(false);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [pendingDelete, setPendingDelete] = useState(null);
  const [pendingPause, setPendingPause] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isPausing, setIsPausing] = useState(false);

  const handleCreateCampaign = async (e) => {
    e.preventDefault();
    if (!newCampaign.name.trim()) {
      setError('Campaign name is required');
      return;
    }
    if (isCreating) return;

    try {
      setIsCreating(true);
      setError(null);
      const campaign = await createNewCampaign(newCampaign);
      toast.success('Campaign created! Opening sequence editor...');
      navigate(`/campaigns/${campaign.id}`);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to create campaign');
    } finally {
      setIsCreating(false);
    }
  };

  const handleToggleStatus = async (campaign) => {
    if (campaign.status !== 'active') {
      navigate(`/campaigns/${campaign.id}`);
      return;
    }
    setPendingPause(campaign);
  };

  const handleConfirmPause = async () => {
    if (!pendingPause || isPausing) return;
    setIsPausing(true);
    try {
      await toggleCampaignStatus(pendingPause);
      toast.success('Campaign paused');
      setPendingPause(null);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to pause campaign');
    } finally {
      setIsPausing(false);
    }
  };

  const handleDeleteCampaign = async () => {
    if (!pendingDelete) return;
    setIsDeleting(true);
    try {
      await removeCampaign(pendingDelete.id);
      toast.success('Campaign deleted successfully');
      setPendingDelete(null);
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to delete campaign');
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8 animate-in fade-in duration-300">

      {/* ── Page Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-bold text-brand-600 uppercase tracking-wider">
              Outbound Sequences
            </span>
            <span className="w-1.5 h-1.5 rounded-full bg-brand-500" />
            <span className="text-xs text-ink-400 font-medium">Preflight before sending</span>
          </div>
          <h1 className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
            Campaign Automation
          </h1>
          <p className="text-sm text-ink-500 mt-1">
            Design multi-touch personalized cold outreach sequences with automated follow-ups.
          </p>
        </div>

        <button
          onClick={() => setShowCreateModal(true)}
          className="btn-primary-glow px-4 py-2.5 rounded-xl bg-brand-500 hover:bg-brand-600 active:scale-[0.98] text-white text-xs font-bold flex items-center gap-2 transition-all shadow-md self-start sm:self-auto"
        >
          <Plus className="w-4 h-4" />
          <span>New Campaign</span>
        </button>
      </div>

      {/* ── Error Banner ── */}
      {error && (
        <div className="p-4 rounded-2xl bg-red-500/10 border border-red-500/20 text-red-600 text-xs font-medium flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="text-red-700 font-bold hover:underline">
            Dismiss
          </button>
        </div>
      )}

      {/* ── Campaigns List ── */}
      {loading ? (
        <div className="glass-card rounded-3xl p-12 text-center text-ink-400">
          Loading outbound sequences...
        </div>
      ) : campaigns.length === 0 ? (
        <div className="glass-card rounded-3xl p-12 text-center">
          <EmptyState
            icon={Mail}
            title="No Campaigns Created Yet"
            description="Create a draft and explore the sequence editor now. Connect a mailbox and pass campaign preflight before sending."
            action={{
              label: 'Create First Campaign',
              onClick: () => setShowCreateModal(true)
            }}
          />
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-xs font-bold uppercase tracking-wider text-ink-500">
              All Campaigns ({campaigns.length})
            </h2>
            <span className="text-xs text-brand-600 font-semibold">Live Sequence Status</span>
          </div>

          <div className="grid grid-cols-1 gap-4">
            {campaigns.map((c) => {
              const isActive = c.status === 'active';
              return (
                <div
                  key={c.id}
                  className="glass-card rounded-3xl p-6 transition-all hover:border-brand-500/30 flex flex-col md:flex-row md:items-center justify-between gap-6 group"
                >
                  <div className="flex items-start gap-4 min-w-0">
                    <div className={`w-12 h-12 rounded-2xl flex items-center justify-center shrink-0 ${
                      isActive ? 'bg-emerald-500/10 text-emerald-600' : 'bg-surface-2 text-ink-400'
                    }`}>
                      <Mail className="w-6 h-6" />
                    </div>

                    <div className="min-w-0">
                      <div className="flex items-center gap-3">
                        <Link
                          to={`/campaigns/${c.id}`}
                          className="font-display font-bold text-ink-900 text-lg hover:text-brand-600 transition-colors truncate"
                        >
                          {c.name}
                        </Link>
                        <span className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider flex items-center gap-1.5 ${
                          isActive 
                            ? 'bg-emerald-500/10 text-emerald-600' 
                            : c.status === 'paused'
                            ? 'bg-amber-500/10 text-amber-600'
                            : 'bg-surface-2 text-ink-400'
                        }`}>
                          <span className={`w-1.5 h-1.5 rounded-full ${isActive ? 'bg-emerald-500' : c.status === 'paused' ? 'bg-amber-500' : 'bg-ink-400'}`} />
                          {c.status}
                        </span>
                      </div>

                      <p className="text-xs text-ink-400 mt-1 line-clamp-1">
                        {c.description || 'Multi-step outreach sequence with AI personalization.'}
                      </p>

                      <div className="flex flex-wrap items-center gap-4 mt-3 text-xs text-ink-400 font-medium">
                        <span className="flex items-center gap-1">
                          <Layers className="w-3.5 h-3.5 text-brand-600" />
                          <span>{c.steps_count || 0} Steps</span>
                        </span>
                        <span>•</span>
                        <span className="flex items-center gap-1">
                          <Calendar className="w-3.5 h-3.5 text-ink-400" />
                          <span>Created {new Date(c.created_at).toLocaleDateString()}</span>
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center gap-2 self-end md:self-center shrink-0">
                    <button
                      onClick={() => handleToggleStatus(c)}
                      className={`px-3.5 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 transition-all ${
                        isActive
                          ? 'bg-amber-500/10 text-amber-600 hover:bg-amber-500/20'
                          : 'bg-emerald-500/10 text-emerald-600 hover:bg-emerald-500/20'
                      }`}
                    >
                      {isActive ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                      <span>{isActive ? 'Pause' : 'Review & launch'}</span>
                    </button>

                    <Link
                      to={`/campaigns/${c.id}`}
                      className="px-4 py-2 rounded-xl text-xs font-bold bg-surface-0 hover:bg-surface-2 border border-border-subtle text-ink-800 flex items-center gap-1.5 transition-all shadow-sm"
                    >
                      <span>Edit Sequence</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </Link>

                    <button
                      onClick={() => setPendingDelete(c)}
                      className="p-2 rounded-xl text-ink-400 hover:text-red-600 hover:bg-red-500/10 transition-colors"
                      title="Delete Campaign"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* ── Create Campaign Modal (Portaled directly to document.body for instant popup without scrolling) ── */}
      {showCreateModal && createPortal(
        <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-black/65 backdrop-blur-md transition-opacity"
            onClick={() => setShowCreateModal(false)}
          />
          <div className="relative w-full max-w-lg overflow-hidden rounded-3xl glass-card bg-surface-0 border border-border-subtle shadow-2xl z-10 animate-in zoom-in-95 duration-150">
            <div className="flex justify-between items-center px-6 py-5 border-b border-border-subtle">
              <div className="flex items-center gap-2">
                <div className="w-8 h-8 rounded-xl bg-brand-500/10 text-brand-600 flex items-center justify-center">
                  <Sparkles className="w-4 h-4" />
                </div>
                <div>
                  <h2 className="text-base font-display font-bold text-ink-900">
                    Create New Campaign
                  </h2>
                  <p className="text-xs text-ink-400">Launch a multi-touch outreach sequence</p>
                </div>
              </div>
              <button
                onClick={() => setShowCreateModal(false)}
                className="text-ink-400 hover:text-ink-700 p-1.5 rounded-xl hover:bg-surface-2 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleCreateCampaign} className="p-6 space-y-4">
              <Input
                label="Campaign Title"
                placeholder="e.g. Q4 Enterprise SaaS Outreach"
                value={newCampaign.name}
                onChange={(e) => setNewCampaign({ ...newCampaign, name: e.target.value })}
                required
              />
              <Input
                label="Target ICP / Description (optional)"
                placeholder="Targeting VP of Engineering & CTOs at Series A-B startups"
                value={newCampaign.description}
                onChange={(e) => setNewCampaign({ ...newCampaign, description: e.target.value })}
              />

              {!hasEmailProvider && (
                <Alert variant="warning">
                  <AlertDescription>
                    You can build your campaign now. Preflight will require a mailbox before launch.
                    <Link to="/mailboxes" className="ml-1 font-semibold underline">Connect one later</Link>.
                  </AlertDescription>
                </Alert>
              )}

              <div className="flex gap-3 pt-4 border-t border-border-subtle">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="w-1/3 py-2.5 rounded-xl text-xs font-bold text-ink-700 bg-surface-1 hover:bg-surface-2 border border-border-subtle transition-all"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isCreating}
                  className="flex-1 py-2.5 rounded-xl text-xs font-bold text-white bg-brand-500 hover:bg-brand-600 btn-primary-glow transition-all disabled:opacity-50"
                >
                  {isCreating ? 'Creating Sequence...' : 'Create Sequence'}
                </button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}

      {/* Confirm Delete Dialog */}
      <ConfirmDialog
        isOpen={!!pendingDelete}
        onConfirm={handleDeleteCampaign}
        onCancel={() => setPendingDelete(null)}
        title="Delete Campaign"
        message={`Are you sure you want to delete "${pendingDelete?.name}"? All schedule steps and history will be permanently deleted.`}
        confirmLabel="Delete"
        variant="danger"
        loading={isDeleting}
      />
      <ConfirmDialog
        isOpen={Boolean(pendingPause)}
        onConfirm={handleConfirmPause}
        onCancel={() => setPendingPause(null)}
        title="Pause campaign?"
        message={`Pausing "${pendingPause?.name}" stops future sequence steps until you review and resume it.`}
        confirmLabel="Pause campaign"
        variant="primary"
        loading={isPausing}
      />
    </div>
  );
}

export default Campaigns;
