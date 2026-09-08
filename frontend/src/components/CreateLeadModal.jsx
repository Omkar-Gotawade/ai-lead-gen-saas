import { useState } from 'react'

const CreateLeadModal = ({ isOpen, onClose, onSubmit }) => {
  const [formData, setFormData] = useState({
    first_name: '',
    last_name: '',
    email: '',
    company: '',
    linkedin_url: '',
    job_title: '',
    seniority: '',
    company_size: '',
  })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleChange = (e) => {
    setFormData({
      ...formData,
      [e.target.name]: e.target.value,
    })
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setLoading(true)

    try {
      await onSubmit(formData)
      setFormData({
        first_name: '',
        last_name: '',
        email: '',
        company: '',
        linkedin_url: '',
        job_title: '',
        seniority: '',
        company_size: '',
      })
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  if (!isOpen) return null

  return (
    <div className="fixed z-10 inset-0 overflow-y-auto">
      <div className="flex items-end justify-center min-h-screen pt-4 px-4 pb-20 text-center sm:block sm:p-0">
        <div className="fixed inset-0 bg-black/40 backdrop-blur-sm transition-opacity" onClick={onClose}></div>

        <span className="hidden sm:inline-block sm:align-middle sm:h-screen">&#8203;</span>

        <div className="inline-block align-bottom bg-surface-0 border border-border-subtle rounded-lg px-4 pt-5 pb-4 text-left overflow-hidden shadow-xl transform transition-all sm:my-8 sm:align-middle sm:max-w-lg sm:w-full sm:p-6">
          <div>
            <h3 className="text-lg leading-6 font-medium text-ink-900 mb-4">
              Create New Lead
            </h3>
            {error && (
              <div className="mb-4 rounded-md bg-danger-light border border-danger-light p-4">
                <div className="text-sm text-danger-dark">{error}</div>
              </div>
            )}
            <form onSubmit={handleSubmit}>
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-ink-900">
                    First Name
                  </label>
                  <input
                    type="text"
                    name="first_name"
                    required
                    className="mt-1 block w-full border border-border-subtle rounded-md shadow-sm py-2 px-3 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm bg-surface-0 text-ink-900"
                    value={formData.first_name}
                    onChange={handleChange}
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-ink-900">
                    Last Name
                  </label>
                  <input
                    type="text"
                    name="last_name"
                    required
                    className="mt-1 block w-full border border-border-subtle rounded-md shadow-sm py-2 px-3 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm bg-surface-0 text-ink-900"
                    value={formData.last_name}
                    onChange={handleChange}
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-ink-900">
                    Email
                  </label>
                  <input
                    type="email"
                    name="email"
                    required
                    className="mt-1 block w-full border border-border-subtle rounded-md shadow-sm py-2 px-3 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm bg-surface-0 text-ink-900"
                    value={formData.email}
                    onChange={handleChange}
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-ink-900">
                    Company
                  </label>
                  <input
                    type="text"
                    name="company"
                    className="mt-1 block w-full border border-border-subtle rounded-md shadow-sm py-2 px-3 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm bg-surface-0 text-ink-900"
                    value={formData.company}
                    onChange={handleChange}
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-ink-900">
                    LinkedIn URL (optional)
                  </label>
                  <input
                    type="url"
                    name="linkedin_url"
                    placeholder="https://linkedin.com/in/username"
                    className="mt-1 block w-full border border-border-subtle rounded-md shadow-sm py-2 px-3 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm bg-surface-0 text-ink-900"
                    value={formData.linkedin_url}
                    onChange={handleChange}
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-ink-900">
                    Job Title (optional)
                  </label>
                  <input
                    type="text"
                    name="job_title"
                    placeholder="e.g., Senior Marketing Manager"
                    className="mt-1 block w-full border border-border-subtle rounded-md shadow-sm py-2 px-3 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm bg-surface-0 text-ink-900"
                    value={formData.job_title}
                    onChange={handleChange}
                  />
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-ink-900">
                      Seniority (optional)
                    </label>
                    <select
                      name="seniority"
                      className="mt-1 block w-full border border-border-subtle rounded-md shadow-sm py-2 px-3 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm bg-surface-0 text-ink-900"
                      value={formData.seniority}
                      onChange={handleChange}
                    >
                      <option value="">Select...</option>
                      <option value="Entry">Entry</option>
                      <option value="Mid">Mid</option>
                      <option value="Senior">Senior</option>
                      <option value="Manager">Manager</option>
                      <option value="Director">Director</option>
                      <option value="VP">VP</option>
                      <option value="C-Level">C-Level</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-ink-900">
                      Company Size (optional)
                    </label>
                    <select
                      name="company_size"
                      className="mt-1 block w-full border border-border-subtle rounded-md shadow-sm py-2 px-3 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500 sm:text-sm bg-surface-0 text-ink-900"
                      value={formData.company_size}
                      onChange={handleChange}
                    >
                      <option value="">Select...</option>
                      <option value="1-10">1-10</option>
                      <option value="11-50">11-50</option>
                      <option value="51-200">51-200</option>
                      <option value="201-500">201-500</option>
                      <option value="501-1000">501-1000</option>
                      <option value="1001-5000">1001-5000</option>
                      <option value="5000+">5000+</option>
                    </select>
                  </div>
                </div>
              </div>
              <div className="mt-5 sm:mt-6 sm:grid sm:grid-cols-2 sm:gap-3 sm:grid-flow-row-dense">
                <button
                  type="submit"
                  disabled={loading}
                  className="w-full inline-flex justify-center rounded-md border border-transparent shadow-sm px-4 py-2 bg-indigo-600 text-base font-medium text-white hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 sm:col-start-2 sm:text-sm disabled:opacity-50"
                >
                  {loading ? 'Creating...' : 'Create'}
                </button>
                <button
                  type="button"
                  onClick={onClose}
                  className="mt-3 w-full inline-flex justify-center rounded-md border border-border-subtle shadow-sm px-4 py-2 bg-surface-0 text-base font-medium text-ink-700 hover:bg-surface-1 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 sm:mt-0 sm:col-start-1 sm:text-sm"
                >
                  Cancel
                </button>
              </div>
            </form>
          </div>
        </div>
      </div>
    </div>
  )
}

export default CreateLeadModal
