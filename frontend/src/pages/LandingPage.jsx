import { ArrowDown, ArrowRight, Crosshair, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import ThemeToggle from '../components/ui/ThemeToggle'
import { OutboundWorkflow, ProductShowcase, stages } from '../components/landing/OutboundDemo'
import './ProsarioLanding.css'

const positions = [[15, 24], [82, 19], [12, 66], [86, 63], [32, 89], [72, 87]]
const faqs = [
  ['What does Prosario help my team do?', 'Prosario brings lead discovery, prospect research, campaign sequencing and reply tracking into one workspace.'],
  ['Can I see how a prospect moves through Prosario?', 'Yes. The walkthrough follows Maya Chen from discovery through to her reply. It uses sample data.'],
  ['Can I monitor sending health?', 'Yes. The workspace includes mailbox health and deliverability tools alongside campaign activity.'],
  ['How do I start?', 'Create an account to get started with a free trial.'],
]

function IntelligenceNetwork() {
  function move(event) {
    if (event.pointerType !== 'mouse' || !window.matchMedia('(prefers-reduced-motion: no-preference)').matches) return
    const { left, top, width, height } = event.currentTarget.getBoundingClientRect()
    event.currentTarget.style.setProperty('--pc-tilt-y', ((event.clientX - left) / width - .5) * 10 + 'deg')
    event.currentTarget.style.setProperty('--pc-tilt-x', ((event.clientY - top) / height - .5) * -8 + 'deg')
  }

  function reset({ currentTarget }) {
    currentTarget.style.removeProperty('--pc-tilt-x')
    currentTarget.style.removeProperty('--pc-tilt-y')
  }

  return (
    <figure className="pc-network" aria-label="Prosario intelligence network with six connected workflow signals" onPointerMove={move} onPointerLeave={reset}>
      <div className="pc-map">
        <div className="pc-orbit pc-orbit-outer" aria-hidden="true" />
        <div className="pc-orbit pc-orbit-inner" aria-hidden="true" />
        {stages.map(({ name, signal, value, icon: Icon }, index) => {
          const [x, y] = positions[index]
          const dx = x - 50
          const dy = (y - 50) * .5
          return (
            <div className="pc-node-group" key={name} style={{
              '--node-x': x + '%', '--node-y': y + '%',
              '--beam-width': Math.hypot(dx, dy) + '%', '--beam-angle': Math.atan2(dy, dx) + 'rad',
              '--node-delay': index * -.62 + 's',
            }}>
              <span className="pc-beam" aria-hidden="true" />
              <div className="pc-node">
                <span className="pc-node-icon"><Icon size={16} aria-hidden="true" /></span>
                <div><small>{signal}</small><strong>{value}</strong></div>
              </div>
            </div>
          )
        })}
        <div className="pc-core">
          <div className="pc-core-rim"><div className="pc-core-face"><Crosshair size={42} strokeWidth={1.25} aria-hidden="true" /></div></div>
          <span>Prosario intelligence</span>
        </div>
      </div>
      <figcaption><span className="pc-sample">Sample data</span></figcaption>
    </figure>
  )
}

export default function LandingPage() {
  return (
    <div className="prosario-command">
      <a href="#pc-main" className="skip-link">Skip to content</a>
      <header className="pc-header">
        <div className="pc-wrap pc-nav">
          <Link to="/" className="pc-logo"><Crosshair size={24} aria-hidden="true" /> Prosario</Link>
          <nav aria-label="Landing page">
            <a href="#workflow">Workflow</a><a href="#platform">Platform</a><a href="#faq">FAQ</a>
          </nav>
          <div className="pc-header-actions">
            <ThemeToggle />
            <Link to="/login">Log in</Link>
            <Link to="/signup" className="pc-cta pc-nav-cta">Start Free Trial <ArrowRight size={15} aria-hidden="true" /></Link>
          </div>
        </div>
      </header>

      <main id="pc-main">
        <section className="pc-hero" aria-labelledby="pc-heading">
          <div className="pc-wrap pc-hero-copy">
            <h1 id="pc-heading">Don't chase leads.<br /><em>Let intelligence find them.</em></h1>
            <p>Discover the right prospects, understand their businesses, launch personalized campaigns and turn outbound outreach into meaningful conversations.</p>
            <div className="pc-buttons">
              <Link to="/signup" className="pc-cta">Start Free Trial <ArrowRight size={17} aria-hidden="true" /></Link>
              <a href="#platform" className="pc-secondary">Explore the Platform <ArrowDown size={17} aria-hidden="true" /></a>
            </div>
          </div>
          <IntelligenceNetwork />
        </section>

        <OutboundWorkflow />
        <ProductShowcase />

        <section id="faq" className="pc-section pc-faq" aria-labelledby="pc-faq-title">
          <div className="pc-wrap pc-faq-grid">
            <h2 id="pc-faq-title">Questions about Prosario?</h2>
            <div>{faqs.map(([question, answer]) => <details key={question}><summary>{question}<Plus size={18} aria-hidden="true" /></summary><p>{answer}</p></details>)}</div>
          </div>
        </section>

        <section className="pc-section pc-final" aria-labelledby="pc-final-title">
          <div className="pc-wrap">
            <h2 id="pc-final-title">Start more conversations.</h2>
            <p>Find your next prospect and bring the full outbound workflow into one place.</p>
            <Link to="/signup" className="pc-cta">Start Free Trial <ArrowRight size={17} aria-hidden="true" /></Link>
          </div>
        </section>
      </main>
      <footer className="pc-footer">
        <div className="pc-wrap">
          <Link to="/" className="pc-logo"><Crosshair size={20} aria-hidden="true" /> Prosario</Link>
          <nav aria-label="Footer"><a href="#workflow">Workflow</a><a href="#platform">Platform</a><Link to="/login">Log in</Link></nav>
          <span>© {new Date().getFullYear()} Prosario</span>
        </div>
      </footer>
    </div>
  )
}
