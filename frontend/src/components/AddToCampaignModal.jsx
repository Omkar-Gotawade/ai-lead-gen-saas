import { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { getCampaigns, enqueueLeadsToCampaign } from '../api/campaigns';
import { useToast } from '../context/ToastContext';

function AddToCampaignModal({ isOpen, onClose, selectedLeadIds, onSuccess }) {
  const toast = useToast();
  const [campaigns, setCampaigns] = useState([]);
  const [selectedCampaignId, setSelectedCampaignId] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (isOpen) {
      fetchCampaigns();
    }
  }, [isOpen]);

  const fetchCampaigns = async () => {
    try {
      const data = await getCampaigns();
      // Filter to only show active or draft campaigns
      const availableCampaigns = data.filter(c => ['active', 'draft'].includes((c.status || '').toLowerCase()));
      setCampaigns(availableCampaigns);
    } catch (err) {
      console.error('Error fetching campaigns:', err);
      setError('Failed to load campaigns');
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!selectedCampaignId) {
      toast.warning('Please select a campaign');
      return;
    }

    if (selectedLeadIds.length === 0) {
      toast.warning('No leads selected');
      return;
    }

    try {
      setLoading(true);
      setError(null);
      
      const result = await enqueueLeadsToCampaign(selectedCampaignId, selectedLeadIds);
      
      toast.success(`Successfully added ${result.enqueued_count} lead(s) to campaign.${result.skipped_count > 0 ? ` ${result.skipped_count} already enrolled.` : ''}`);
      
      setSelectedCampaignId('');
      onSuccess();
      onClose();
    } catch (err) {
      console.error('Error adding leads to campaign:', err);
      setError(err.response?.data?.detail || 'Failed to add leads to campaign');
    } finally {
      setLoading(false);
    }
  };

  if (!isOpen) return null;

  return createPortal(
    <div
      className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[1000] p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="add-to-campaign-title"
      onKeyDown={(e) => { if (e.key === 'Escape') onClose(); }}
    >
      <div className="bg-surface-0 rounded-lg shadow-xl max-w-md w-full border border-border-subtle">
        <div className="px-6 py-4 border-b border-border-subtle">
          <div className="flex items-center justify-between">
            <h2 id="add-to-campaign-title" className="text-xl font-semibold text-ink-900">
              Add to Campaign
            </h2>
            <button
              onClick={onClose}
              className="text-ink-500 hover:text-ink-700 transition-colors"
            >
              <svg className="w-6 h-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="p-6">
          {error && (
            <div className="mb-4 bg-danger-light border border-danger-light text-danger-dark px-4 py-3 rounded">
              {error}
            </div>
          )}

          <div className="mb-4">
            <p className="text-sm text-ink-600 mb-4">
              Selected leads: <strong>{selectedLeadIds.length}</strong>
            </p>

            <label className="block text-sm font-medium text-ink-700 mb-2">
              Select Campaign
            </label>
            
            {campaigns.length === 0 ? (
              <div className="bg-warning-light border border-warning-light text-warning-dark px-4 py-3 rounded">
                <p className="text-sm">No campaigns available. Create a campaign first.</p>
              </div>
            ) : (
              <select
                value={selectedCampaignId}
                onChange={(e) => setSelectedCampaignId(e.target.value)}
                className="w-full px-3 py-2 border border-border-muted rounded-md focus:outline-none focus:ring-2 focus:ring-brand-500 text-ink-900 bg-canvas transition-colors"
                required
              >
                <option value="">Choose a campaign...</option>
                {campaigns.map((campaign) => (
                  <option key={campaign.id} value={campaign.id}>
                    {campaign.name} ({campaign.status})
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="flex justify-end gap-3">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 border border-border-muted text-ink-700 rounded-md hover:bg-surface-2 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading || campaigns.length === 0}
              className="px-4 py-2 bg-brand-500 text-white rounded-md hover:bg-brand-600 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
            >
              {loading ? 'Adding...' : 'Add to Campaign'}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
}

export default AddToCampaignModal;
