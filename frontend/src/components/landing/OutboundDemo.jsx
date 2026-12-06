import { useEffect, useRef, useState } from 'react'
import { ArrowDownRight, ArrowLeft, ArrowRight, Building2, Check, Crosshair, Mail, MessageSquare, Radar, Send } from 'lucide-react'
import { OutreachTrendChart } from '../OutreachTrend'

export const stages = [
  { name: 'Discover', icon: Radar, signal: 'Prospect found', value: 'Maya Chen', title: 'Find the right prospect', description: 'Start with a person who fits the audience you want to reach.', fields: [['Contact', 'Maya Chen'], ['Role', 'VP of Growth'], ['Company', 'Northstar Labs'], ['Segment', 'B2B software']] },
  { name: 'Research', icon: Building2, signal: 'Company research', value: 'Northstar Labs', title: 'Understand the business', description: 'Give your team useful context before anyone writes the first email.', fields: [['Company', 'Northstar Labs'], ['Market', 'Workflow automation'], ['Recent signal', 'Hiring its first sales development team'], ['Source', 'Company careers page · sample']] },
  { name: 'Qualify', icon: Crosshair, signal: 'Qualification', value: '92 / 100 fit', title: 'Prioritize a strong fit', description: 'Review the signals behind the score before moving the prospect into a campaign.', score: 92, fields: [['Role fit', 'Growth decision-maker'], ['Company fit', 'B2B software'], ['Timing signal', 'Building an outbound team']] },
  { name: 'Personalize', icon: Mail, signal: 'Email draft', value: 'Ready for review', title: 'Write a relevant introduction', description: 'Turn your research into an email your team can review and make its own.', message: { label: 'Draft · Step 1', subject: 'An idea for Northstar’s new outbound team', body: 'Hi Maya, I saw Northstar is building its first sales development team. Prosario brings prospect research, personalized sequences and replies into one workspace. Would it be useful to see how that could fit your new team?' } },
  { name: 'Launch', icon: Send, signal: 'Campaign activity', value: 'Introduction sent', title: 'Launch the sequence', description: 'See where the prospect is in the campaign and what happens next.', fields: [['Campaign', 'Growth team introductions'], ['Recipient', 'Maya Chen · Northstar Labs'], ['Step 1', 'Introduction sent'], ['Step 2', 'Follow-up scheduled in 3 days']] },
  { name: 'Track', icon: MessageSquare, signal: 'Reply received', value: 'Positive reply', title: 'Turn a reply into a conversation', description: 'See the response in context and follow up while the conversation is fresh.', message: { label: 'Reply · Maya Chen', subject: 'Re: An idea for Northstar’s new outbound team', body: 'Thanks for reaching out. We’re setting up our outbound process now, so the timing is good. Can you send over a couple of times next week?' } },
]

const showcaseTabs = ['Lead Discovery', 'Campaigns', 'Performance']

const sampleTrend = [[12, 1], [17, 2], [8, 1], [14, 2], [19, 3], [21, 3], [23, 3]].map(([sent, replies], index) => ({
  date: `2025-01-${String(index + 6).padStart(2, '0')}`,
  sent,
  replies,
}))

function StagePanel({ stage }) {
  const Icon = stage.icon
  return (
    <div className="pc-flow-panel" key={stage.name} aria-live="polite">
      <div className="pc-frame-top"><span><Icon size={16} aria-hidden="true" /> {stage.name}</span><span className="pc-sample">Sample data</span></div>
      <div className="pc-flow-body">
        <h3>{stage.title}</h3>
        <p>{stage.description}</p>
        {stage.score && (
          <div className="pc-score">
            <span>Qualification score</span><strong>{stage.score}<small> / 100</small></strong>
            <meter min="0" max="100" value={stage.score} aria-label="Qualification score" />
          </div>
        )}
        {stage.fields && <dl className="pc-detail-list">{stage.fields.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>}
        {stage.message && <article className="pc-email"><small>{stage.message.label}</small><h4>{stage.message.subject}</h4><p>{stage.message.body}</p></article>}
      </div>
    </div>
  )
}

export function OutboundWorkflow() {
  const [active, setActive] = useState(0)
  const track = useRef(null)

  useEffect(() => {
    const watch = window.matchMedia('(min-width: 960px) and (min-height: 760px) and (prefers-reduced-motion: no-preference)')
    function syncStage() {
      if (!watch.matches) return
      const { top, height } = track.current.getBoundingClientRect()
      const distance = height - track.current.firstElementChild.offsetHeight
      if (distance <= 0 || top > 100 || top < -distance) return
      setActive(Math.min(stages.length - 1, Math.floor(Math.max(0, 100 - top) / distance * stages.length)))
    }
    window.addEventListener('scroll', syncStage, { passive: true })
    window.addEventListener('resize', syncStage)
    syncStage()
    return () => {
      window.removeEventListener('scroll', syncStage)
      window.removeEventListener('resize', syncStage)
    }
  }, [])

  function selectStage(index) {
    setActive(index)
    const { top, height } = track.current.getBoundingClientRect()
    const distance = height - track.current.firstElementChild.offsetHeight
    if (distance > 0) window.scrollTo({ top: window.scrollY + top - 100 + distance * (index + 0.35) / stages.length, behavior: 'instant' })
  }

  return (
    <section id="workflow" className="pc-section pc-workflow" aria-labelledby="workflow-title">
      <div className="pc-wrap pc-scrolltrack" ref={track}>
        <div className="pc-sticky">
          <div className="pc-section-intro">
            <h2 id="workflow-title">One prospect. Six steps. <em>One conversation.</em></h2>
            <p>Follow a sample prospect from discovery to reply. Scroll through the workflow or select a stage.</p>
          </div>
          <div className="pc-flow-grid">
            <ol className="pc-steps" aria-label="Workflow stages">
              {stages.map((stage, index) => <li key={stage.name}>
                <button type="button" aria-current={active === index ? 'step' : undefined} onClick={() => selectStage(index)}>
                  <span>{String(index + 1).padStart(2, '0')}</span>{stage.name}<ArrowDownRight size={15} aria-hidden="true" />
                </button>
              </li>)}
            </ol>
            <StagePanel stage={stages[active]} />
          </div>
          <div className="pc-stage-controls">
            <span>{active + 1} / {stages.length}</span>
            <button type="button" aria-label="Previous stage" disabled={active === 0} onClick={() => selectStage(active - 1)}><ArrowLeft size={17} aria-hidden="true" /></button>
            <button type="button" aria-label="Next stage" disabled={active === stages.length - 1} onClick={() => selectStage(active + 1)}><ArrowRight size={17} aria-hidden="true" /></button>
          </div>
        </div>
      </div>
    </section>
  )
}

const sampleProspects = [
  ['Maya Chen', 'VP of Growth', 'Northstar Labs', '92'],
  ['Sam Rivera', 'Head of Revenue', 'Fieldwork Studio', '86'],
  ['Jamie Park', 'Founder', 'Relay Systems', '81'],
]

function DiscoveryView() {
  return (
    <>
      <div className="pc-view-heading"><h3>Growth leaders in B2B software</h3><span>3 sample matches</span></div>
      <div className="pc-table-scroll"><table className="pc-data-table"><thead><tr><th scope="col">Prospect</th><th scope="col">Role</th><th scope="col">Company</th><th scope="col">Fit score</th></tr></thead>
        <tbody>{sampleProspects.map(([name, role, company, score]) => <tr key={name}><th scope="row">{name}</th><td>{role}</td><td>{company}</td><td><strong>{score}</strong></td></tr>)}</tbody>
      </table></div>
    </>
  )
}

function CampaignView() {
  return (
    <>
      <div className="pc-view-heading"><h3>Growth team introductions</h3><span>Sample campaign</span></div>
      <dl className="pc-detail-list">
        <div><dt>Introduction</dt><dd><Check size={16} aria-hidden="true" /> Sent to Maya Chen</dd></div>
        <div><dt>Follow-up</dt><dd>Paused after reply</dd></div>
        <div><dt>Last reply</dt><dd>Positive · requested times</dd></div>
        <div><dt>Sending mailbox</dt><dd>Mailbox health 82 / 100</dd></div>
      </dl>
    </>
  )
}

export function ProductShowcase() {
  const [tab, setTab] = useState(0)
  const buttons = useRef([])

  function navigateTabs(event) {
    const last = showcaseTabs.length - 1
    const next = {
      ArrowRight: tab === last ? 0 : tab + 1,
      ArrowLeft: tab === 0 ? last : tab - 1,
      Home: 0,
      End: last,
    }[event.key]
    if (next === undefined) return
    event.preventDefault()
    setTab(next)
    buttons.current[next].focus()
  }

  return (
    <section id="platform" className="pc-section pc-showcase" aria-labelledby="platform-title">
      <div className="pc-wrap">
        <div className="pc-section-intro">
          <h2 id="platform-title">Your entire outbound workspace.</h2>
          <p>Find prospects, manage campaigns and see where conversations start.</p>
        </div>
        <div className="pc-showcase-frame">
          <div className="pc-frame-top"><span>Prosario Workspace</span><span className="pc-sample">Sample data</span></div>
          <div role="tablist" aria-label="Product showcase" className="pc-tabs" onKeyDown={navigateTabs}>
            {showcaseTabs.map((label, index) => (
              <button type="button" key={label} id={`pc-tab-${index}`} ref={element => { buttons.current[index] = element }} role="tab"
                aria-selected={index === tab} aria-controls={`pc-view-${index}`} tabIndex={index === tab ? 0 : -1} onClick={() => setTab(index)}>{label}</button>
            ))}
          </div>
          {showcaseTabs.map((label, index) => <div key={label} id={`pc-view-${index}`} role="tabpanel" aria-labelledby={`pc-tab-${index}`} tabIndex={0} hidden={index !== tab} className="pc-view">
            {index === 0 && <DiscoveryView />}
            {index === 1 && <CampaignView />}
            {index === 2 && <OutreachTrendChart days={sampleTrend} className="pc-performance" heading="h3" />}
          </div>)}
        </div>
      </div>
    </section>
  )
}
