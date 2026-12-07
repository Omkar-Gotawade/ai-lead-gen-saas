import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  CheckCircle,
  Circle,
  Loader2,
  Mail,
  Search,
  ShieldCheck,
  Sparkles,
  Users,
} from 'lucide-react';
import { createCampaign, getCampaigns, getCampaignPreflight } from '../api/campaigns';
import api from '../api';
import { createSequenceStep } from '../api/sequenceSteps';
import { useToast } from '../context/ToastContext';
import { Alert, AlertDescription, Button, ConfirmDialog, Input, LoadingSpinner } from '../components/ui';
import { onboardingAPI } from '../api/onboarding';

const errorMessage = (error, fallback) => {
  const detail = error.response?.data?.detail;
  return typeof detail === 'string' ? detail : fallback;
};

export default function GettingStarted() {
  const navigate = useNavigate();
  const toast = useToast();
  const [campaigns, setCampaigns] = useState([]);
  const [leads, setLeads] = useState([]);
  const [leadCount, setLeadCount] = useState(0);
  const [mailboxConnected, setMailboxConnected] = useState(false);
  const [preflight, setPreflight] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [isCreatingCampaign, setIsCreatingCampaign] = useState(false);
  const [campaignName, setCampaignName] = useState('My first campaign');
  const [offer, setOffer] = useState('');
  const [targetAudience, setTargetAudience] = useState('');
  const [showAiConfirm, setShowAiConfirm] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatedEmail, setGeneratedEmail] = useState(null);
  const [generatedFor, setGeneratedFor] = useState(null);

  const refreshWorkspace = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const [campaignResult, leadsResult, mailboxResult] = await Promise.allSettled([
        getCampaigns(),
        api.get('/leads', { params: { page: 1, page_size: 20 } }),
        api.get('/api/email-provider/me'),
      ]);
      if (campaignResult.status === 'rejected' && leadsResult.status === 'rejected') {
        throw campaignResult.reason;
      }
      const campaignResponse = campaignResult.status === 'fulfilled' ? campaignResult.value : [];
      const leadPayload = leadsResult.status === 'fulfilled' ? leadsResult.value.data : { leads: [], total: 0 };
      setCampaigns(campaignResponse);
      setLeads(leadPayload.leads || []);
      setLeadCount(leadPayload.total || 0);
      setMailboxConnected(mailboxResult.status === 'fulfilled' && Boolean(mailboxResult.value.data));

      const latestCampaign = campaignResponse[0];
      if (latestCampaign) {
        try {
          setPreflight(await getCampaignPreflight(latestCampaign.id));
        } catch (preflightError) {
          setPreflight(null);
          setError(errorMessage(preflightError, 'Campaign readiness could not be checked. Open the campaign editor to retry.'));
        }
      } else {
        setPreflight(null);
      }
    } catch (loadError) {
      setError(errorMessage(loadError, 'Could not load your setup progress. Please retry.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshWorkspace();
  }, [refreshWorkspace]);

  useEffect(() => {
    onboardingAPI.state().then(({ data }) => {
      if (data?.enabled && data?.status === 'not_started') {
        onboardingAPI.updateState({ action: 'start' }).catch(() => {})
      }
    }).catch(() => {})
  }, []);

  const latestCampaign = campaigns[0] || null;
  const researchedLead = useMemo(
    () => leads.find((lead) => lead.research_notes) || null,
    [leads],
  );
  const steps = [
    {
      id: 'campaign',
      title: 'Create your first campaign',
      description: 'Describe your offer and ideal audience. We will create an editable starter sequence.',
      complete: campaigns.length > 0,
      icon: Mail,
    },
    {
      id: 'prospects',
      title: 'Find relevant prospects',
      description: 'Search for companies and contacts. Discovery uses your configured services and saves the leads you choose.',
      complete: leadCount > 0,
      icon: Search,
    },
    {
      id: 'outreach',
      title: 'Prepare your outreach',
      description: 'Research a saved prospect and draft a personalized email. Nothing is sent from this step.',
      complete: Boolean(researchedLead || generatedEmail),
      icon: Sparkles,
    },
    {
      id: 'review',
      title: 'Review before sending',
      description: 'Check campaign quality, contact eligibility, mailbox setup, and known sending risks.',
      complete: Boolean(preflight?.ready),
      icon: ShieldCheck,
    },
    {
      id: 'launch',
      title: 'Launch and monitor',
      description: 'Launch only after mailbox setup and passing preflight, then monitor campaign status and deliverability.',
      complete: campaigns.some((campaign) => campaign.status === 'active'),
      icon: Users,
    },
  ];

  const handleCreateStarterCampaign = async (event) => {
    event.preventDefault();
    if (isCreatingCampaign || !campaignName.trim()) return;

    const description = [
      offer.trim() ? `Offer: ${offer.trim()}` : '',
      targetAudience.trim() ? `Target audience: ${targetAudience.trim()}` : '',
    ].filter(Boolean).join('\n');

    setIsCreatingCampaign(true);
    setError(null);
    let createdCampaign;
    try {
      createdCampaign = await createCampaign({
        name: campaignName.trim(),
        description: description || 'Starter campaign. Add your offer and target audience before sending.',
      });
      await createSequenceStep({
        campaign_id: createdCampaign.id,
        step_index: 1,
        delay_days: 0,
        subject_template: 'A quick idea for {{company}}',
        body_template: [
          'Hi {{first_name}},',
          '',
          offer.trim()
            ? `I am reaching out because ${offer.trim()} may be relevant to {{company}}.`
            : 'I am reaching out because I think there may be a useful fit for {{company}}.',
          '',
          'Would you be open to a short conversation?',
          '',
          'Best,',
          '{{sender_name}}',
        ].join('\n'),
        use_ai_generation: false,
      });
      toast.success('Starter campaign created. Customize the sequence before sending.');
      await refreshWorkspace();
    } catch (createError) {
      if (createdCampaign) {
        setCampaigns((current) => [createdCampaign, ...current]);
        toast.error('The campaign was created, but its starter step could not be saved. Open the editor to finish setup.');
        navigate(`/campaigns/${createdCampaign.id}`);
      } else {
        setError(errorMessage(createError, 'Could not create the starter campaign. Try again.'));
      }
    } finally {
      setIsCreatingCampaign(false);
    }
  };

  const handleGenerateOutreach = async () => {
    if (isGenerating) return;
    const lead = leads[0];
    if (!lead) {
      navigate('/discover-leads');
      return;
    }
    setIsGenerating(true);
    setError(null);
    setGeneratedEmail(null);
    try {
      const response = await api.post('/api/generate-email', {
        lead_id: lead.id,
        tone: 'professional',
        goal: 'start a relevant conversation',
        product_description: offer.trim() || latestCampaign?.description || 'our product or service',
      });
      setGeneratedEmail(response.data);
      setGeneratedFor(lead);
      toast.success('Personalized draft is ready. Review it before using it.');
      await refreshWorkspace();
    } catch (generationError) {
      setError(errorMessage(generationError, 'Could not research this prospect or generate a draft. Check your AI configuration and retry.'));
    } finally {
      setIsGenerating(false);
      setShowAiConfirm(false);
    }
  };

  if (loading) {
    return (
      <div className="flex h-[50vh] items-center justify-center">
        <LoadingSpinner size="lg" text="Preparing your Prosario workspace…" />
      </div>
    );
  }

  return (
    <div className="p-6 md:p-8 max-w-5xl mx-auto space-y-8 animate-in fade-in duration-300">
      <header className="space-y-2">
        <span className="text-xs font-bold uppercase tracking-wider text-brand-600">Tutorial for new accounts</span>
        <h1 className="text-3xl font-display font-extrabold text-ink-900">Create your first campaign and leads</h1>
        <p className="text-sm text-ink-500 max-w-2xl">
          Follow the highlighted step. First, save a campaign with your offer and audience. Then find prospects and keep the ones you want.
          You can look around the rest of Prosario at any time. Email is not sent from this tutorial.
        </p>
        <div className="flex flex-wrap gap-2 pt-1">
          <Link to="/onboarding" className="text-xs font-semibold text-brand-600 hover:underline">Add your business profile</Link>
          <Link to="/demo" className="text-xs font-semibold text-ink-500 hover:underline">See a sample campaign</Link>
        </div>
      </header>

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-4">
        {steps.map((step, index) => {
          const Icon = step.icon;
          const isCurrent = !step.complete && steps.slice(0, index).every((previous) => previous.complete);
          return (
            <section key={step.id} className={`glass-card rounded-3xl p-5 md:p-6 border ${
              isCurrent ? 'border-brand-500/40 shadow-md' : 'border-border-subtle'
            }`}>
              <div className="flex items-start gap-4">
                <div className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${
                  step.complete ? 'bg-emerald-500/10 text-emerald-600' : 'bg-surface-2 text-ink-500'
                }`}>
                  {step.complete ? <CheckCircle className="w-5 h-5" /> : <Icon className="w-5 h-5" />}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] font-bold uppercase tracking-wider text-ink-400">Step {index + 1}</span>
                    {step.complete && <span className="text-[10px] font-bold uppercase text-emerald-600">Complete</span>}
                    {isCurrent && <span className="text-[10px] font-bold uppercase text-brand-600">Up next</span>}
                  </div>
                  <h2 className="text-base font-bold text-ink-900 mt-1">{step.title}</h2>
                  <p className="text-sm text-ink-500 mt-1">{step.description}</p>

                  {step.id === 'campaign' && !latestCampaign && (
                    <form onSubmit={handleCreateStarterCampaign} className="mt-4 grid md:grid-cols-2 gap-3">
                      <Input
                        label="Campaign name"
                        value={campaignName}
                        onChange={(event) => setCampaignName(event.target.value)}
                        maxLength={120}
                        required
                      />
                      <Input
                        label="Your offer (optional)"
                        value={offer}
                        onChange={(event) => setOffer(event.target.value)}
                        placeholder="What value do you offer?"
                      />
                      <Input
                        label="Target audience (optional)"
                        value={targetAudience}
                        onChange={(event) => setTargetAudience(event.target.value)}
                        placeholder="Who should this campaign reach?"
                      />
                      <div className="flex items-end">
                        <Button type="submit" loading={isCreatingCampaign} fullWidth icon={<ArrowRight className="w-4 h-4" />}>
                          Create starter campaign
                        </Button>
                      </div>
                    </form>
                  )}

                  {step.id === 'campaign' && latestCampaign && (
                    <Link to={`/campaigns/${latestCampaign.id}`} className="inline-flex items-center gap-1 mt-3 text-xs font-bold text-brand-600 hover:underline">
                      Continue editing “{latestCampaign.name}” <ArrowRight className="w-3.5 h-3.5" />
                    </Link>
                  )}

                  {step.id === 'prospects' && (
                    <div className="mt-3 flex flex-wrap items-center gap-3">
                      <Button onClick={() => navigate('/discover-leads')} icon={<Search className="w-4 h-4" />}>
                        Find prospects
                      </Button>
                      <span className="text-xs text-ink-400">{leadCount} saved prospect{leadCount === 1 ? '' : 's'}</span>
                      {leadCount > 0 && (
                        <Link to="/leads" className="text-xs font-bold text-brand-600 hover:underline">
                          Review and enroll contacts
                        </Link>
                      )}
                    </div>
                  )}

                  {step.id === 'outreach' && (
                    <div className="mt-3 space-y-3">
                      {leads.length > 0 ? (
                        <>
                          <Button
                            onClick={() => researchedLead ? navigate('/leads') : setShowAiConfirm(true)}
                            disabled={isGenerating}
                            icon={isGenerating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
                          >
                            {isGenerating ? 'Researching and drafting…' : researchedLead ? 'Review researched prospects' : 'Research & draft an email'}
                          </Button>
                          {isGenerating && (
                            <p className="text-xs text-ink-500" role="status">
                              Researching saved prospect and preparing a personalized draft. This can take a little while; no email is being sent.
                            </p>
                          )}
                        </>
                      ) : (
                        <Button variant="outline" onClick={() => navigate('/discover-leads')}>Find prospects first</Button>
                      )}
                      {generatedEmail && (
                        <div className="rounded-2xl bg-surface-1 border border-border-subtle p-4 space-y-2" role="status">
                          <p className="text-xs font-bold text-ink-800">
                            Draft for {generatedFor?.first_name || 'prospect'} {generatedFor?.last_name || ''}
                          </p>
                          <p className="text-xs font-semibold text-ink-700">{generatedEmail.subject}</p>
                          <p className="text-xs text-ink-500 whitespace-pre-line">{generatedEmail.body}</p>
                          {generatedEmail.research_status && (
                            <p className="text-[11px] text-ink-400">Research status: {generatedEmail.research_status}</p>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  {step.id === 'review' && (
                    <div className="mt-3 space-y-2">
                      {preflight && (
                        <p className={`text-xs font-semibold ${preflight.ready ? 'text-emerald-600' : 'text-amber-600'}`}>
                          {preflight.ready
                            ? 'Latest campaign passes critical readiness checks.'
                            : `${preflight.blocker_count} blocker${preflight.blocker_count === 1 ? '' : 's'} must be fixed before launch.`}
                        </p>
                      )}
                      {latestCampaign ? (
                        <Link to={`/campaigns/${latestCampaign.id}`} className="inline-flex items-center gap-1 text-xs font-bold text-brand-600 hover:underline">
                          Open Campaign Preflight <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                      ) : (
                        <p className="text-xs text-ink-400">Create a campaign to run its preflight checks.</p>
                      )}
                    </div>
                  )}

                  {step.id === 'launch' && (
                    <div className="mt-3 flex flex-wrap items-center gap-3">
                      <span className="text-xs text-ink-500">
                        {mailboxConnected ? 'Mailbox connected' : 'Connect a mailbox when you are ready to send.'}
                      </span>
                      <Link to={latestCampaign ? `/campaigns/${latestCampaign.id}` : '/mailboxes'} className="inline-flex items-center gap-1 text-xs font-bold text-brand-600 hover:underline">
                        {latestCampaign ? 'Review campaign status' : 'Explore mailbox setup'} <ArrowRight className="w-3.5 h-3.5" />
                      </Link>
                    </div>
                  )}
                </div>
              </div>
            </section>
          );
        })}
      </div>

      {latestCampaign && !preflight?.ready && (
        <div className="flex items-start gap-3 rounded-2xl border border-amber-500/20 bg-amber-500/5 p-4">
          <Circle className="w-4 h-4 mt-0.5 text-amber-600 shrink-0" />
          <div className="text-xs text-ink-600">
            <strong className="text-ink-800">Sending is not ready yet.</strong> Connect a mailbox and resolve critical preflight findings in the campaign editor. Discovery and draft generation do not send email.
          </div>
        </div>
      )}

      <div className="flex justify-end">
        <Button variant="outline" onClick={refreshWorkspace} disabled={loading}>
          Refresh setup progress
        </Button>
      </div>

      <ConfirmDialog
        isOpen={showAiConfirm}
        onCancel={() => setShowAiConfirm(false)}
        onConfirm={handleGenerateOutreach}
        title="Research this prospect and draft an email?"
        message="This uses your configured AI/research integrations and may consume service credits. Research notes are saved to the prospect. No email will be sent."
        confirmLabel="Continue"
        variant="primary"
        loading={isGenerating}
      />
    </div>
  );
}
