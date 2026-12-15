import { useEffect, useMemo, useState } from 'react'
import { CheckCircle2, Plus, Sparkles, Trash2 } from 'lucide-react'
import api from '../../api'
import { createSequenceStep, deleteSequenceStep, updateSequenceStep } from '../../api/sequenceSteps'
import { errorText } from '../../api/onboarding'
import Button from '../ui/Button'
import Input from '../ui/Input'
import ConfirmDialog from '../ui/ConfirmDialog'

function renderPreview(template, lead, senderName = 'Your Name') {
  if (!template) return ''
  const vars = {
    first_name: lead?.first_name || 'Alex',
    last_name: lead?.last_name || 'Morgan',
    company: lead?.company || 'Acme Corp',
    title: lead?.job_title || lead?.title || 'VP of Operations',
    email: lead?.email || 'alex@acme.example',
    phone: lead?.phone || '',
    sender_name: senderName,
  }
  return template.replace(/\{\{\s*(\w+)\s*\}\}/g, (_, key) => vars[key] ?? `{{${key}}}`)
}

export default function StudioSequenceStep({
  guided,
  form,
  leads,
  steps,
  onStepsChanged,
  onNext,
  onBack,
}) {
  const [selectedLeadId, setSelectedLeadId] = useState(leads[0]?.id || '')
  const [editingStepId, setEditingStepId] = useState(steps[0]?.id || null)
  const [subjectTemplate, setSubjectTemplate] = useState(steps[0]?.subject_template || 'Quick note for {{company}}')
  const [bodyTemplate, setBodyTemplate] = useState(steps[0]?.body_template || '')
  const [delayDays, setDelayDays] = useState(steps[0]?.delay_days ?? 0)
  const [useAi, setUseAi] = useState(Boolean(steps[0]?.use_ai_generation))
  const [aiTone, setAiTone] = useState(steps[0]?.ai_tone || 'professional')
  const [aiGoal, setAiGoal] = useState(steps[0]?.ai_goal || form.objective || 'schedule a meeting')
  const [saving, setSaving] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [deleteStepId, setDeleteStepId] = useState(null)
  const [statusMsg, setStatusMsg] = useState('')
  const [stepError, setStepError] = useState('')

  useEffect(() => {
    if (steps.length > 0 && !editingStepId && !bodyTemplate) {
      const first = steps[0]
      setEditingStepId(first.id)
      setSubjectTemplate(first.subject_template || '')
      setBodyTemplate(first.body_template || '')
      setDelayDays(first.delay_days ?? 0)
      setUseAi(Boolean(first.use_ai_generation))
      setAiTone(first.ai_tone || 'professional')
      setAiGoal(first.ai_goal || form.objective || 'schedule a meeting')
    }
  }, [steps, editingStepId, bodyTemplate, form.objective])

  const activeLead = useMemo(
    () => leads.find((l) => l.id === selectedLeadId) || leads[0] || null,
    [leads, selectedLeadId]
  )

  const selectStepForEdit = (step) => {
    setEditingStepId(step.id)
    setSubjectTemplate(step.subject_template || '')
    setBodyTemplate(step.body_template || '')
    setDelayDays(step.delay_days ?? 0)
    setUseAi(Boolean(step.use_ai_generation))
    setAiTone(step.ai_tone || 'professional')
    setAiGoal(step.ai_goal || form.objective || 'schedule a meeting')
    setStatusMsg('')
    setStepError('')
  }

  const startNewFollowUp = () => {
    setEditingStepId(null)
    setSubjectTemplate('Re: {{company}}')
    setBodyTemplate('Hi {{first_name}},\n\nWanted to follow up briefly on my previous note regarding {{company}}.\n\nBest,\n{{sender_name}}')
    setDelayDays(3)
    setUseAi(false)
    setStatusMsg('')
    setStepError('')
  }

  const handleGenerateDraft = async () => {
    if (!activeLead) {
      setStepError('Add or select at least one lead first, or edit the template manually.')
      return
    }
    setGenerating(true)
    setStepError('')
    setStatusMsg('')
    try {
      const res = await api.post('/api/generate-email', {
        lead_id: activeLead.id,
        tone: aiTone,
        goal: aiGoal,
        product_description: form.offering || undefined,
      })
      setSubjectTemplate(res.data?.subject || subjectTemplate)
      setBodyTemplate(res.data?.body || bodyTemplate)
      setStatusMsg('AI draft generated into the editor. Click Save Step to persist it.')
    } catch (err) {
      setStepError(`${errorText(err, 'AI generation failed.')} Using deterministic fallback template so your work is preserved.`)
      if (!bodyTemplate.trim()) {
        setSubjectTemplate(`Quick idea for {{company}}`)
        setBodyTemplate(
          `Hi {{first_name}},\n\nI noticed your work at {{company}} and wanted to share how ${form.offering || 'our solution'} helps teams like yours.\n\nWould you be open to a brief chat?\n\nBest,\n{{sender_name}}`
        )
      }
    } finally {
      setGenerating(false)
    }
  }

  const handleSaveStep = async (event) => {
    event.preventDefault()
    if (!guided?.campaign_id) return
    setSaving(true)
    setStepError('')
    setStatusMsg('')
    try {
      if (editingStepId) {
        const existing = steps.find((s) => s.id === editingStepId)
        await updateSequenceStep(editingStepId, {
          step_index: existing?.step_index || 1,
          delay_days: Number(delayDays) || 0,
          subject_template: subjectTemplate,
          body_template: bodyTemplate,
          stop_on_reply: true,
          use_ai_generation: useAi,
          ai_tone: aiTone,
          ai_goal: aiGoal,
          product_description: form.offering || undefined,
        })
        setStatusMsg('Sequence step updated in database.')
      } else {
        const nextIndex = (steps[steps.length - 1]?.step_index || steps.length) + 1
        const created = await createSequenceStep({
          campaign_id: guided.campaign_id,
          step_index: nextIndex,
          delay_days: Math.max(0, Number(delayDays) || 0),
          subject_template: subjectTemplate,
          body_template: bodyTemplate,
          stop_on_reply: true,
          use_ai_generation: false,
          ai_tone: aiTone,
          ai_goal: aiGoal,
          product_description: form.offering || undefined,
        })
        setEditingStepId(created.id)
        setStatusMsg(`Follow-up step ${nextIndex} saved to database.`)
      }
      await onStepsChanged?.()
    } catch (err) {
      setStepError(errorText(err, 'Could not save sequence step.'))
    } finally {
      setSaving(false)
    }
  }

  const handleConfirmDelete = async () => {
    if (!deleteStepId) return
    try {
      await deleteSequenceStep(deleteStepId)
      setDeleteStepId(null)
      const remaining = steps.filter((s) => s.id !== deleteStepId)
      if (remaining[0]) selectStepForEdit(remaining[0])
      else startNewFollowUp()
      await onStepsChanged?.()
    } catch (err) {
      setStepError(errorText(err, 'Could not delete sequence step.'))
    }
  }

  return (
    <section className="glass-card rounded-3xl border border-border-subtle p-6 space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-display font-bold text-ink-900">Step 4: Email &amp; Sequence Setup</h2>
          <p className="text-xs text-ink-500 mt-0.5">
            Steps save directly to <code>sequence_steps</code> with <strong>stop on reply</strong> enabled. No emails are sent until Step 6 Launch.
          </p>
        </div>
        <Button type="button" size="sm" variant="secondary" onClick={startNewFollowUp}>
          <Plus className="w-3.5 h-3.5 mr-1" /> Add Follow-up Step
        </Button>
      </div>

      {statusMsg && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{statusMsg}</span>
        </div>
      )}

      {stepError && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700 font-medium">
          {stepError}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Saved Steps List */}
        <div className="lg:col-span-4 space-y-2">
          <div className="text-xs font-bold uppercase tracking-wider text-ink-500">Saved Sequence ({steps.length})</div>
          {steps.map((step) => (
            <div
              key={step.id}
              className={`rounded-2xl border p-3 text-xs space-y-1.5 cursor-pointer transition-all ${
                editingStepId === step.id
                  ? 'border-brand-500 bg-brand-50/40'
                  : 'border-border-subtle bg-surface-0 hover:border-brand-300'
              }`}
              onClick={() => selectStepForEdit(step)}
            >
              <div className="flex items-center justify-between">
                <span className="font-bold text-ink-900">
                  Step {step.step_index} · {step.step_index === 1 ? 'Day 0' : `+${step.delay_days}d`}
                </span>
                {steps.length > 1 && (
                  <button
                    type="button"
                    aria-label={`Delete step ${step.step_index}`}
                    onClick={(e) => { e.stopPropagation(); setDeleteStepId(step.id) }}
                    className="text-ink-400 hover:text-red-600 p-1"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
              <div className="text-ink-600 truncate">{step.subject_template || '(No subject)'}</div>
            </div>
          ))}
        </div>

        {/* Step Editor + Live Preview */}
        <form onSubmit={handleSaveStep} className="lg:col-span-8 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-surface-1 border border-border-subtle p-3">
            <div className="flex items-center gap-2 text-xs">
              <span className="font-semibold text-ink-700">Sample prospect:</span>
              <select
                value={activeLead?.id || ''}
                onChange={(e) => setSelectedLeadId(e.target.value)}
                aria-label="Sample prospect for AI generation and preview"
                className="rounded-lg border border-border-subtle bg-surface-0 px-2.5 py-1.5 text-xs text-ink-800"
              >
                {leads.length === 0 && <option value="">Sample Lead (fallback)</option>}
                {leads.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.full_name || l.email} ({l.company || 'No company'})
                  </option>
                ))}
              </select>
            </div>
            <Button type="button" size="sm" variant="secondary" onClick={handleGenerateDraft} loading={generating}>
              <Sparkles className="w-3.5 h-3.5 mr-1" /> Generate AI Draft
            </Button>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Input
              label="Delay (days after previous step)"
              type="number"
              min="0"
              value={delayDays}
              onChange={(e) => setDelayDays(Number(e.target.value))}
            />
            <Input
              label="Tone"
              value={aiTone}
              onChange={(e) => setAiTone(e.target.value)}
            />
            <Input
              label="Goal"
              value={aiGoal}
              onChange={(e) => setAiGoal(e.target.value)}
            />
          </div>

          <Input
            label="Subject template"
            value={subjectTemplate}
            onChange={(e) => setSubjectTemplate(e.target.value)}
            required
          />

          <label className="block text-xs font-medium text-ink-600">
            Body template (supports <code>{'{{first_name}}'}</code>, <code>{'{{company}}'}</code>, <code>{'{{title}}'}</code>, <code>{'{{sender_name}}'}</code>)
            <textarea
              className="mt-1.5 min-h-36 w-full rounded-lg border border-ink-200 bg-surface px-3 py-2 text-sm text-ink-900"
              value={bodyTemplate}
              onChange={(e) => setBodyTemplate(e.target.value)}
              required
            />
          </label>

          <div className="rounded-2xl bg-surface-1 border border-border-subtle p-4 space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-ink-400">Personalization Preview</div>
            <div className="text-xs font-bold text-ink-900">Subject: {renderPreview(subjectTemplate, activeLead)}</div>
            <pre className="whitespace-pre-wrap text-xs text-ink-700 font-sans">{renderPreview(bodyTemplate, activeLead)}</pre>
          </div>

          <div className="flex justify-end">
            <Button type="submit" loading={saving}>
              {editingStepId ? 'Save Step Changes' : 'Create Follow-up Step'}
            </Button>
          </div>
        </form>
      </div>

      <div className="flex items-center justify-between pt-4 border-t border-border-subtle">
        <Button type="button" variant="secondary" onClick={onBack}>Back</Button>
        <Button type="button" onClick={onNext} disabled={steps.length === 0}>Continue to Preflight</Button>
      </div>

      <ConfirmDialog
        isOpen={!!deleteStepId}
        onCancel={() => setDeleteStepId(null)}
        onConfirm={handleConfirmDelete}
        title="Delete Sequence Step"
        message="Are you sure you want to remove this follow-up step from the campaign?"
        confirmLabel="Delete Step"
        variant="danger"
      />
    </section>
  )
}
