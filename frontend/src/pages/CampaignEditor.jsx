import React, { useState, useEffect, useCallback } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  ArrowLeft,
  Plus,
  Edit2,
  Trash2,
  Clock,
  Bot,
  Sparkles,
  Info,
  CheckCircle,
  AlertCircle,
  Save,
  X,
  Users,
  ShieldCheck,
  Zap,
  Mail,
  Layers,
  ArrowRight,
  Copy,
  Check
} from 'lucide-react';
import {
  activateCampaign,
  getCampaign,
  getCampaignLeads,
  getCampaignPreflight,
  updateCampaign,
} from '../api/campaigns';
import { getSequenceSteps, createSequenceStep, updateSequenceStep, deleteSequenceStep } from '../api/sequenceSteps';

import { Button, Input, Select, ConfirmDialog, Badge, Alert, EmptyState, LoadingSpinner } from '../components/ui';
import { useToast } from '../context/ToastContext';

const AI_TONE_OPTIONS = [
  { value: 'professional', label: 'Professional & Authoritative' },
  { value: 'friendly', label: 'Warm & Consultative' },
  { value: 'casual', label: 'Direct & Casual' },
  { value: 'aggressive', label: 'High Urgency / Executive' },
];

const STEP_TEMPLATES = {
  1: {
    subject: "",
    body: "",
    delay: 0
  },
  2: {
    subject: "",
    body: `Hey {{first_name}},\n\nFollowing up on my previous note to see if you had a chance to review it.\n\nWould you be open to a brief 10-minute chat this week?\n\nBest regards,\n{{sender_name}}`,
    delay: 3
  },
  3: {
    subject: "",
    body: `Hey {{first_name}},\n\nI understand you're busy and this might not be top of mind right now.\n\nFeel free to reach back out whenever you're ready.\n\nBest,\n{{sender_name}}`,
    delay: 4
  },
  4: {
    subject: "",
    body: `Hi {{first_name}},\n\nReaching out one last time in case my previous note got buried.\n\nLet me know if you'd like to connect next week.\n\nBest,\n{{sender_name}}`,
    delay: 5
  }
};

const STEP_FORM_DEFAULT = {
  step_index: 1,
  subject_template: '',
  body_template: '',
  delay_days: 0,
  use_ai_generation: false,
  ai_tone: 'professional',
  ai_goal: 'schedule a discovery call',
  product_description: '',
};

const getDefaultForStep = (index) => {
  return STEP_TEMPLATES[index]?.body || '';
};

function CampaignEditor() {
  const { campaignId } = useParams();
  const navigate = useNavigate();
  const toast = useToast();

  const [campaign, setCampaign] = useState(null);
  const [steps, setSteps] = useState([]);
  const [enrolledLeads, setEnrolledLeads] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [editingStep, setEditingStep] = useState(null);
  const [stepForm, setStepForm] = useState(STEP_FORM_DEFAULT);
  const [deleteStepId, setDeleteStepId] = useState(null);
  const [copiedVar, setCopiedVar] = useState(null);
  const [preflight, setPreflight] = useState(null);
  const [preflightError, setPreflightError] = useState(null);
  const [showLaunchConfirm, setShowLaunchConfirm] = useState(false);
  const [isLaunching, setIsLaunching] = useState(false);

  const fetchCampaignData = useCallback(async () => {
    try {
      setLoading(true);
      const [campaignData, stepsData, leadsData, preflightResult] = await Promise.all([
        getCampaign(campaignId),
        getSequenceSteps(campaignId),
        getCampaignLeads(campaignId),
        getCampaignPreflight(campaignId)
          .then((data) => ({ data }))
          .catch((requestError) => ({ error: requestError })),
      ]);
      setCampaign(campaignData);
      if (preflightResult.error) {
        const detail = preflightResult.error.response?.data?.detail;
        setPreflight(null);
        setPreflightError(typeof detail === 'string' ? detail : 'Campaign readiness could not be checked. Try again.');
      } else {
        setPreflight(preflightResult.data);
        setPreflightError(null);
      }

      const sorted = stepsData.sort((a, b) => a.step_index - b.step_index);
      setSteps(sorted);
      setEnrolledLeads(leadsData);

      if (!editingStep) {
        const nextIndex = sorted.length + 1;
        setStepForm(prev => ({
          ...prev,
          step_index: nextIndex,
          body_template: prev.body_template || getDefaultForStep(nextIndex)
        }));
      }
      setError(null);
    } catch (loadError) {
      const detail = loadError.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : 'Could not load this campaign. Check your connection and retry.');
    } finally {
      setLoading(false);
    }
  }, [campaignId, editingStep]);

  useEffect(() => {
    fetchCampaignData();
  }, [fetchCampaignData]);

  const handleSaveStep = async (e) => {
    e.preventDefault();
    if (stepForm.step_index === 1 && (!stepForm.subject_template || !stepForm.subject_template.trim())) {
      toast.error('Subject template is required for Step 1');
      return;
    }
    if (stepForm.step_index === 1 && !stepForm.use_ai_generation && (!stepForm.body_template || !stepForm.body_template.trim())) {
      toast.error('Body template is required');
      return;
    }
    if (stepForm.step_index > 1 && (!stepForm.body_template || !stepForm.body_template.trim())) {
      toast.error('Body template is required for follow-up steps');
      return;
    }
    if (stepForm.step_index === 1 && stepForm.use_ai_generation && (!stepForm.product_description || !stepForm.product_description.trim())) {
      toast.error('Product description is required for AI generation');
      return;
    }

    try {
      if (editingStep) {
        await updateSequenceStep(editingStep.id, stepForm);
        toast.success('Step updated successfully');
      } else {
        await createSequenceStep({ ...stepForm, campaign_id: campaignId });
        toast.success('Step added to sequence');
      }
      setEditingStep(null);
      await fetchCampaignData();
    } catch (err) {
      const detail = err.response?.data?.detail;
      const errMsg = typeof detail === 'string' ? detail : (Array.isArray(detail) ? detail[0]?.msg : 'Failed to save step');
      toast.error(errMsg || 'Failed to save step');
    }
  };

  const handleEditStep = (step) => {
    setEditingStep(step);
    setStepForm({
      step_index: step.step_index,
      subject_template: step.subject_template || '',
      body_template: step.body_template || '',
      delay_days: step.delay_days || 0,
      use_ai_generation: step.use_ai_generation || false,
      ai_tone: step.ai_tone || 'professional',
      ai_goal: step.ai_goal || 'schedule a discovery call',
      product_description: step.product_description || '',
    });
  };

  const handleCancelEdit = () => {
    setEditingStep(null);
    const nextIndex = steps.length + 1;
    setStepForm({
      ...STEP_FORM_DEFAULT,
      step_index: nextIndex,
      body_template: getDefaultForStep(nextIndex),
    });
  };

  const handleConfirmDelete = async () => {
    if (!deleteStepId) return;
    try {
      await deleteSequenceStep(campaignId, deleteStepId);
      toast.success('Step removed');
      setDeleteStepId(null);
      await fetchCampaignData();
    } catch {
      toast.error('Failed to delete step');
    }
  };

  const handleLaunchCampaign = async () => {
    if (isLaunching) return;
    setIsLaunching(true);
    try {
      await activateCampaign(campaignId);
      toast.success('Campaign launched. Sending will follow your configured safety limits.');
      setShowLaunchConfirm(false);
      await fetchCampaignData();
    } catch (err) {
      const detail = err.response?.data?.detail;
      const message = typeof detail === 'string'
        ? detail
        : detail?.message || 'Campaign could not be launched. Review the preflight checks and try again.';
      toast.error(message);
      await fetchCampaignData();
    } finally {
      setIsLaunching(false);
    }
  };

  const copyVariable = (v) => {
    navigator.clipboard.writeText(v);
    setCopiedVar(v);
    toast.success(`Copied ${v} to clipboard`);
    setTimeout(() => setCopiedVar(null), 2000);
  };

  if (loading) {
    return (
      <div className="flex h-[50vh] items-center justify-center">
        <LoadingSpinner size="lg" text="Loading sequence architect..." />
      </div>
    );
  }

  if (error || !campaign) {
    return (
      <div className="p-8 max-w-xl mx-auto">
        <div className="glass-card rounded-3xl p-8 text-center space-y-4">
          <AlertCircle className="w-10 h-10 text-red-500 mx-auto" />
          <h2 className="text-lg font-bold text-ink-900">{error ? 'Campaign could not be loaded' : 'Campaign Not Found'}</h2>
          {error && <p className="text-sm text-ink-500">{error}</p>}
          <Button onClick={() => navigate('/campaigns')}>Back to Campaigns</Button>
        </div>
      </div>
    );
  }

  const variables = ['{{first_name}}', '{{last_name}}', '{{company}}', '{{title}}', '{{email}}', '{{phone}}'];

  return (
    <div className="p-6 md:p-8 max-w-7xl mx-auto space-y-8 animate-in fade-in duration-300">

      {/* ── Header & Breadcrumbs ── */}
      <div className="space-y-4">
        <button
          onClick={() => navigate('/campaigns')}
          className="text-xs font-semibold text-ink-500 hover:text-brand-600 flex items-center gap-1.5 transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Back to All Campaigns</span>
        </button>

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span className="text-xs font-bold text-brand-600 uppercase tracking-wider">
                Sequence Studio
              </span>
              <span className={`w-1.5 h-1.5 rounded-full ${
                campaign.status === 'active' ? 'bg-emerald-500 animate-pulse' : campaign.status === 'paused' ? 'bg-amber-500' : 'bg-ink-400'
              }`} />
              <span className="text-xs text-ink-400 font-medium capitalize">{campaign.status}</span>
            </div>
            <h1 className="text-3xl font-display font-extrabold text-ink-900 tracking-tight">
              {campaign.name}
            </h1>
            <p className="text-sm text-ink-500 mt-0.5">
              {campaign.description || 'Automated multi-step outbound flow.'}
            </p>
          </div>

          <div className="flex items-center gap-3">
            <span className="px-3 py-1.5 rounded-xl bg-surface-2 border border-border-subtle text-xs font-bold text-ink-700">
              {enrolledLeads.length} Enrolled Contacts
            </span>
          </div>
        </div>

        {/* Dynamic Variable Palette */}
        <div className="glass-card rounded-2xl p-4 flex flex-wrap items-center gap-2 text-xs">
          <span className="font-bold text-ink-600 flex items-center gap-1.5 mr-1">
            <Sparkles className="w-3.5 h-3.5 text-brand-600" /> Click to Copy Variable:
          </span>
          {variables.map((v) => (
            <button
              key={v}
              onClick={() => copyVariable(v)}
              className="px-2 py-1 rounded-lg bg-surface-2 hover:bg-brand-500/10 hover:text-brand-600 font-mono text-[11px] font-semibold text-ink-700 border border-border-subtle transition-all flex items-center gap-1"
            >
              {v}
              {copiedVar === v ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-2.5 h-2.5 opacity-40" />}
            </button>
          ))}
        </div>
      </div>

      <section className="glass-card rounded-3xl p-6 space-y-4" aria-labelledby="preflight-heading">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className={`w-10 h-10 rounded-xl flex items-center justify-center ${
              preflight?.ready ? 'bg-emerald-500/10 text-emerald-600' : 'bg-amber-500/10 text-amber-600'
            }`}>
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <h2 id="preflight-heading" className="text-sm font-bold text-ink-900">Review before sending</h2>
              <p className="text-xs text-ink-500 mt-1">
                Check your sequence, audience, mailbox, and recent sending risks before launch.
              </p>
            </div>
          </div>
          {campaign.status !== 'active' && (
            <Button
              onClick={() => setShowLaunchConfirm(true)}
              disabled={!preflight?.ready || Boolean(preflightError)}
              title={preflight?.ready ? 'Launch this campaign' : 'Resolve campaign preflight blockers before launch'}
              icon={<Zap className="w-4 h-4" />}
            >
              Review & Launch
            </Button>
          )}
        </div>

        {preflightError ? (
          <Alert variant="destructive">
            <AlertCircle className="w-4 h-4" />
            <AlertDescription>{preflightError}</AlertDescription>
          </Alert>
        ) : !preflight ? (
          <div className="flex items-center gap-2 text-sm text-ink-500" role="status">
            <LoadingSpinner size="sm" />
            Checking campaign readiness…
          </div>
        ) : (
          <>
            <div className={`rounded-2xl p-4 border ${
              preflight.ready
                ? 'bg-emerald-500/5 border-emerald-500/20'
                : 'bg-red-500/5 border-red-500/20'
            }`} aria-live="polite">
              <div className="flex items-center gap-2 text-sm font-bold text-ink-900">
                {preflight.ready
                  ? <CheckCircle className="w-4 h-4 text-emerald-600" />
                  : <AlertCircle className="w-4 h-4 text-red-600" />}
                {preflight.ready ? 'Ready to launch' : `${preflight.blocker_count} critical blocker${preflight.blocker_count === 1 ? '' : 's'} to resolve`}
                {preflight.warning_count > 0 && (
                  <span className="text-xs font-medium text-amber-600">
                    · {preflight.warning_count} advisory warning{preflight.warning_count === 1 ? '' : 's'}
                  </span>
                )}
              </div>
              <p className="text-xs text-ink-500 mt-1">
                {preflight.sendable_count} eligible of {preflight.enrolled_count} enrolled contacts. Preflight checks readiness; it cannot guarantee inbox placement.
              </p>
            </div>

            <ul className="space-y-2" aria-label="Campaign preflight findings">
              {preflight.findings.map((finding) => {
                const isBlocker = finding.severity === 'blocker';
                const isWarning = finding.severity === 'warning';
                const statusClass = isBlocker
                  ? 'text-red-600'
                  : isWarning
                    ? 'text-amber-600'
                    : 'text-emerald-600';
                const StatusIcon = isBlocker || isWarning ? AlertCircle : CheckCircle;
                return (
                  <li key={finding.check} className="flex items-start gap-3 rounded-xl bg-surface-1 px-4 py-3">
                    <StatusIcon className={`w-4 h-4 mt-0.5 shrink-0 ${statusClass}`} />
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-bold text-ink-800">{finding.title}</p>
                      <p className="text-xs text-ink-500 mt-0.5">{finding.message}</p>
                    </div>
                    {finding.action_path && finding.action_label && (
                      <Link
                        to={finding.action_path}
                        className="text-xs font-semibold text-brand-600 hover:underline shrink-0"
                      >
                        {finding.action_label}
                      </Link>
                    )}
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </section>

      {/* ── 2-Column Main Studio ── */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        
        {/* Left: Sequence Steps Timeline (6 Cols) */}
        <div className="lg:col-span-6 space-y-4">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-xs font-bold uppercase tracking-wider text-ink-500">
              Outbound Sequence Timeline ({steps.length} Steps)
            </h2>
            <span className="text-xs text-brand-600 font-semibold">Sequential Delivery</span>
          </div>

          {steps.length === 0 ? (
            <div className="glass-card rounded-3xl p-10 text-center">
              <EmptyState
                icon={Layers}
                title="No Sequence Steps Yet"
                description="Use the Step Editor on the right to compose your opening email."
              />
            </div>
          ) : (
            <div className="space-y-4 relative">
              {steps.map((step, idx) => {
                const isSelected = editingStep?.id === step.id;
                return (
                  <div
                    key={step.id}
                    className={`glass-card rounded-3xl p-5 relative overflow-hidden transition-all group ${
                      isSelected ? 'ring-2 ring-brand-500 shadow-md' : 'hover:border-brand-500/30'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-3 mb-3">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="px-2.5 py-1 rounded-xl bg-brand-500 text-white font-bold text-xs">
                          Step {step.step_index}
                        </span>
                        {step.delay_days > 0 ? (
                          <span className="text-xs text-ink-400 flex items-center gap-1 font-medium bg-surface-2 px-2 py-0.5 rounded-lg">
                            <Clock className="w-3 h-3 text-amber-500" />
                            Wait {step.delay_days} day{step.delay_days !== 1 ? 's' : ''}
                          </span>
                        ) : (
                          <span className="text-xs text-emerald-600 font-medium bg-emerald-500/10 px-2 py-0.5 rounded-lg">
                            Instant Dispatch
                          </span>
                        )}
                        {step.use_ai_generation && (
                          <span className="px-2 py-0.5 rounded-lg bg-purple-500/10 text-purple-600 text-xs font-bold flex items-center gap-1">
                            <Sparkles className="w-3 h-3" /> AI Personalized
                          </span>
                        )}
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          onClick={() => handleEditStep(step)}
                          className="p-1.5 rounded-xl hover:bg-surface-2 text-ink-600 hover:text-brand-600 transition-colors"
                          title="Edit Step"
                        >
                          <Edit2 className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={() => setDeleteStepId(step.id)}
                          className="p-1.5 rounded-xl hover:bg-red-500/10 text-ink-400 hover:text-red-600 transition-colors"
                          title="Delete Step"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    {step.step_index === 1 && (
                      <div className="mb-2">
                        <span className="text-[10px] font-bold text-ink-400 uppercase tracking-wider block">Subject</span>
                        <p className="text-xs font-bold text-ink-900 truncate">
                          {step.subject_template || '—'}
                        </p>
                      </div>
                    )}

                    <div>
                      <span className="text-[10px] font-bold text-ink-400 uppercase tracking-wider block mb-1">Body Preview</span>
                      <p className="text-xs text-ink-600 font-mono bg-surface-1 p-3 rounded-2xl border border-border-subtle line-clamp-3 leading-relaxed whitespace-pre-line">
                        {step.body_template || '(AI Dynamic Generation at Send Time)'}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Right: Step Inspector & Editor Studio (6 Cols) */}
        <div className="lg:col-span-6 space-y-4">
          <div className="flex items-center justify-between px-1">
            <h2 className="text-xs font-bold uppercase tracking-wider text-ink-500">
              {editingStep ? `Edit Step #${editingStep.step_index}` : 'Step Inspector & AI Studio'}
            </h2>
            {editingStep && (
              <button onClick={handleCancelEdit} className="text-xs text-red-500 font-semibold hover:underline">
                Cancel Edit
              </button>
            )}
          </div>

          <div className="glass-card rounded-3xl p-6">
            <form onSubmit={handleSaveStep} className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <Input
                  label="Step Order"
                  type="number"
                  min="1"
                  value={stepForm.step_index}
                  onChange={(e) => {
                    const newIndex = parseInt(e.target.value) || 1;
                    const tpl = STEP_TEMPLATES[newIndex] || STEP_TEMPLATES[4];
                    setStepForm((prev) => {
                      const isDefaultTemplate = !prev.body_template || Object.values(STEP_TEMPLATES).some(t => t.body === prev.body_template);
                      return {
                        ...prev,
                        step_index: newIndex,
                        delay_days: (!editingStep && prev.delay_days === 0 && newIndex > 1) ? (tpl?.delay || 3) : (newIndex === 1 ? 0 : prev.delay_days),
                        subject_template: newIndex === 1 ? (prev.subject_template || tpl?.subject || '') : '',
                        body_template: (!editingStep || isDefaultTemplate) ? (tpl?.body || '') : prev.body_template
                      };
                    });
                  }}
                  required
                />
                <Input
                  label="Wait Delay (Days)"
                  type="number"
                  min="0"
                  value={stepForm.delay_days}
                  onChange={(e) => setStepForm({ ...stepForm, delay_days: parseInt(e.target.value) || 0 })}
                  helperText={stepForm.step_index === 1 ? 'Sent immediately upon enrollment' : 'Days after previous step'}
                  required
                />
              </div>

              {stepForm.step_index === 1 && (
                <div className="p-4 rounded-2xl bg-purple-500/5 border border-purple-500/20 space-y-3">
                  <label className="flex items-center gap-2.5 cursor-pointer">
                    <input
                      type="checkbox"
                      className="w-4 h-4 text-purple-600 rounded"
                      checked={stepForm.use_ai_generation}
                      onChange={(e) => setStepForm({ ...stepForm, use_ai_generation: e.target.checked })}
                    />
                    <span className="text-xs font-bold text-ink-900">
                      Enable AI Dynamic Lead Personalization
                    </span>
                  </label>

                  {stepForm.use_ai_generation && (
                    <div className="space-y-3 pt-2 border-t border-purple-500/10">
                      <Select
                        label="AI Personality & Tone"
                        value={stepForm.ai_tone}
                        onChange={(e) => setStepForm({ ...stepForm, ai_tone: e.target.value })}
                        options={AI_TONE_OPTIONS}
                        required
                      />
                      <Input
                        label="Call to Action Goal"
                        placeholder="e.g. Schedule a 15-min discovery call"
                        value={stepForm.ai_goal}
                        onChange={(e) => setStepForm({ ...stepForm, ai_goal: e.target.value })}
                        required
                      />
                      <div>
                        <label className="block text-xs font-semibold text-ink-700 mb-1">
                          Product Value Proposition & Angles
                        </label>
                        <textarea
                          rows={3}
                          value={stepForm.product_description}
                          onChange={(e) => setStepForm({ ...stepForm, product_description: e.target.value })}
                          placeholder="What value do you offer? Mention key metrics, integrations, or benefits."
                          className="w-full px-3.5 py-2.5 bg-surface-1 border border-border-subtle rounded-2xl text-xs text-ink-900 focus:outline-none focus:border-brand-500 resize-none leading-relaxed"
                          required
                        />
                      </div>
                    </div>
                  )}
                </div>
              )}

              {stepForm.step_index === 1 && (
                <Input
                  label={stepForm.use_ai_generation ? 'Subject Template (Fallback)' : 'Subject Line'}
                  placeholder="Hi {{first_name}}, quick idea regarding {{company}}..."
                  value={stepForm.subject_template}
                  onChange={(e) => setStepForm({ ...stepForm, subject_template: e.target.value })}
                  required
                />
              )}

              <div>
                <label className="block text-xs font-semibold text-ink-700 mb-1">
                  {stepForm.step_index === 1 && stepForm.use_ai_generation ? 'Body Template (Fallback / Blueprint)' : 'Email Body Template'}
                </label>
                <textarea
                  rows={6}
                  value={stepForm.body_template}
                  onChange={(e) => setStepForm({ ...stepForm, body_template: e.target.value })}
                  placeholder={`Hi {{first_name}},\n\n[Write your custom pitch here or insert variables above]\n\nBest,\n{{sender_name}}`}
                  className="w-full px-3.5 py-2.5 bg-surface-1 border border-border-subtle rounded-2xl text-xs text-ink-900 font-mono focus:outline-none focus:border-brand-500 resize-none leading-relaxed"
                  required={stepForm.step_index > 1 || !stepForm.use_ai_generation}
                />
              </div>

              <div className="pt-3 border-t border-border-subtle flex gap-3">
                {editingStep && (
                  <button
                    type="button"
                    onClick={handleCancelEdit}
                    className="w-1/3 py-2.5 rounded-xl text-xs font-bold text-ink-700 bg-surface-1 hover:bg-surface-2 border border-border-subtle transition-all"
                  >
                    Cancel
                  </button>
                )}
                <button
                  type="submit"
                  className="flex-1 py-2.5 rounded-xl text-xs font-bold text-white bg-brand-500 hover:bg-brand-600 btn-primary-glow transition-all shadow-md"
                >
                  {editingStep ? 'Update Step' : 'Save Step to Sequence'}
                </button>
              </div>
            </form>
          </div>
        </div>

      </div>

      {/* ── Enrolled Leads Roster ── */}
      <div className="space-y-4 pt-4">
        <div className="flex items-center justify-between px-1">
          <h2 className="text-xs font-bold uppercase tracking-wider text-ink-500">
            Enrolled Audience Roster ({enrolledLeads.length})
          </h2>
          <Link to="/leads" className="text-xs text-brand-600 font-semibold hover:underline flex items-center gap-1">
            <span>Manage Contacts</span>
            <ArrowRight className="w-3 h-3" />
          </Link>
        </div>

        <div className="glass-card rounded-3xl overflow-hidden">
          {enrolledLeads.length === 0 ? (
            <div className="p-12 text-center">
              <EmptyState
                icon={Users}
                title="No Leads Enrolled In Sequence"
                description="Go to the Contact Database (Leads) to enroll prospects into this campaign."
                action={{
                  label: 'Browse Contacts',
                  onClick: () => navigate('/leads')
                }}
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border-subtle bg-surface-1 text-ink-400 uppercase font-bold text-[10px] tracking-wider">
                    <th className="px-6 py-3.5">Contact Lead</th>
                    <th className="px-6 py-3.5">Company & Role</th>
                    <th className="px-6 py-3.5">Delivery Status</th>
                    <th className="px-6 py-3.5">Current Step</th>
                    <th className="px-6 py-3.5 text-right">Last Dispatched</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {enrolledLeads.map((lead) => (
                    <tr key={lead.id} className="hover:bg-surface-1 transition-colors">
                      <td className="px-6 py-4 font-bold text-ink-900">
                        {lead.first_name} {lead.last_name}
                        <span className="block font-normal text-ink-400 font-mono text-[11px]">{lead.email}</span>
                      </td>
                      <td className="px-6 py-4 text-ink-700">
                        <span className="font-semibold">{lead.company || '—'}</span>
                        <span className="block text-ink-400 text-[11px]">{lead.title || '—'}</span>
                      </td>
                      <td className="px-6 py-4">
                        <span className="px-2.5 py-1 rounded-full bg-emerald-500/10 text-emerald-600 font-bold text-[10px] uppercase">
                          {lead.status?.replace('_', ' ') || 'Active'}
                        </span>
                      </td>
                      <td className="px-6 py-4 text-ink-700 font-medium">
                        Step {lead.last_step_index || 1}
                      </td>
                      <td className="px-6 py-4 text-right text-ink-400 font-mono">
                        {lead.last_sent_at ? new Date(lead.last_sent_at).toLocaleDateString() : 'Queued'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Confirm Delete Dialog */}
      <ConfirmDialog
        isOpen={!!deleteStepId}
        onCancel={() => setDeleteStepId(null)}
        onConfirm={handleConfirmDelete}
        title="Delete Step"
        message="Are you sure you want to remove this sequence step? Outbound queues will adjust automatically."
        confirmLabel="Delete Step"
        variant="danger"
      />
      <ConfirmDialog
        isOpen={showLaunchConfirm}
        onCancel={() => setShowLaunchConfirm(false)}
        onConfirm={handleLaunchCampaign}
        title="Launch this campaign?"
        message="Eligible enrolled contacts may receive the first email as soon as the campaign worker picks it up. Existing daily limits and safety checks still apply."
        confirmLabel="Launch campaign"
        variant="primary"
        loading={isLaunching}
      />
    </div>
  );
}

export default CampaignEditor;
