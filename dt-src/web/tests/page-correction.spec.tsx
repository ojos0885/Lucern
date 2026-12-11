import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PageCorrectionPanel from '@/components/reading/PageCorrectionPanel';
import type { MaterialDetail } from '@/lib/reading-api';
import type { PageRepairTask } from '@/lib/page-repair-api';

const api = vi.hoisted(() => ({ context: vi.fn(), image: vi.fn(), get: vi.fn(), prepare: vi.fn(), change: vi.fn() }));
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock('@/lib/workspace-scope', () => ({ activeWorkspaceId: () => 'workspace-a' }));
vi.mock('@/lib/recovery-principal', () => ({ recoveryPrincipal: () => 'owner-a' }));
vi.mock('@/lib/page-repair-api', async () => ({ ...(await vi.importActual('@/lib/page-repair-api')), getPageRepairContext: api.context, pageRepairImage: api.image, getPageRepair: api.get, preparePageRepair: api.prepare, changePageRepair: api.change }));

const material = { material_id: 'a'.repeat(16), title: 'Probability', render_mode: 'pdf', unit_count: 424, revision: 1 } as MaterialDetail;
const view = { rotation: 0 as const, crop: [0, 0, 1, 1] as [number, number, number, number] };
const task: PageRepairTask = { id: 'b'.repeat(32), material_id: material.material_id, locator: 58, base_revision: 1,
  state: 'ready', text: 'Corrected P(A)', before_text: 'Original P(A)', engine: 'manual', view,
  index: { scope: 'reading_and_index', reused_vectors: 1200, embedded_nodes: 1 } };
const context = { revision: 1, text: 'Original P(A)', view, tasks: [], revisions: [] };
const props = { material, locator: 58, onClose: vi.fn(), onNavigate: vi.fn() };

beforeEach(() => {
  vi.clearAllMocks(); localStorage.clear();
  api.context.mockResolvedValue(context);
  api.image.mockResolvedValue(new Blob(['page'], { type: 'image/png' }));
  api.prepare.mockResolvedValue(task);
  api.change.mockResolvedValue({ ...task, state: 'applied', applied_revision: 2 });
  URL.createObjectURL = vi.fn(() => 'blob:page'); URL.revokeObjectURL = vi.fn();
});

describe('page correction', () => {
  it('prepares a reviewed candidate and waits for explicit confirmation', async () => {
    const applied = vi.fn();
    render(<PageCorrectionPanel {...props} onApplied={applied} />);
    const editor = await screen.findByLabelText('Text used for learning');
    await waitFor(() => expect(editor).toHaveValue('Original P(A)'));
    fireEvent.change(editor, { target: { value: 'Corrected P(A)' } });
    fireEvent.click(screen.getByRole('button', { name: 'Prepare correction' }));
    const confirm = await screen.findByRole('button', { name: 'Confirm and apply' });
    expect(api.change).not.toHaveBeenCalled();
    expect(api.prepare).toHaveBeenCalledWith(material.material_id, expect.objectContaining({ text: 'Corrected P(A)', base_revision: 1, locator: 58, engine: 'manual' }), 'workspace-a');
    api.context.mockResolvedValue({ ...context, revision: 2, text: 'Corrected P(A)', revisions: [1] });
    fireEvent.click(confirm);
    await waitFor(() => expect(applied).toHaveBeenCalledOnce());
    expect(api.change).toHaveBeenCalledWith(material.material_id, task.id, 'apply', 'workspace-a');
  });

  it('requires another candidate if text changes after review', async () => {
    api.context.mockResolvedValue({ ...context, tasks: [task] });
    render(<PageCorrectionPanel {...props} />);
    await screen.findByRole('button', { name: 'Confirm and apply' });
    fireEvent.change(screen.getByLabelText('Text used for learning'), { target: { value: 'Another edit' } });
    expect(screen.queryByRole('button', { name: 'Confirm and apply' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Prepare correction' })).toBeEnabled();
  });

  it('saves even the last keystroke on leaving and restores only this owner and revision', async () => {
    const mounted = render(<PageCorrectionPanel {...props} />);
    await waitFor(() => expect(screen.getByLabelText('Text used for learning')).toHaveValue('Original P(A)'));
    fireEvent.change(screen.getByLabelText('Text used for learning'), { target: { value: 'Unsent edit' } });
    mounted.unmount();
    const next = render(<PageCorrectionPanel {...props} />);
    await waitFor(() => expect(screen.getByLabelText('Text used for learning')).toHaveValue('Unsent edit'));
    next.unmount();
    api.context.mockResolvedValue({ ...context, revision: 2, text: 'Newer source' });
    render(<PageCorrectionPanel {...props} />);
    await waitFor(() => expect(screen.getByLabelText('Text used for learning')).toHaveValue('Newer source'));
  });

  it('does not apply or cancel a task merely because its panel closes', async () => {
    api.context.mockResolvedValue({ ...context, tasks: [{ ...task, state: 'embedding' }] });
    const mounted = render(<PageCorrectionPanel {...props} />);
    await screen.findByText('Updating vectors for this page');
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(props.onClose).toHaveBeenCalled();
    mounted.unmount();
    expect(api.change).not.toHaveBeenCalled();
  });

  it('cancellation removes the apply action and does not restart the worker', async () => {
    api.context.mockResolvedValue({ ...context, tasks: [task] });
    api.change.mockResolvedValue({ ...task, state: 'cancelled' });
    render(<PageCorrectionPanel {...props} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Cancel preparation' }));
    await screen.findByText('Preparation cancelled');
    expect(screen.queryByRole('button', { name: 'Confirm and apply' })).not.toBeInTheDocument();
    expect(api.prepare).not.toHaveBeenCalled();
  });

  it('shows fetch failures rather than a blank editable page', async () => {
    api.context.mockRejectedValue(new Error('offline'));
    render(<PageCorrectionPanel {...props} />);
    await screen.findByRole('alert');
    expect(screen.getByRole('button', { name: 'Prepare correction' })).toBeDisabled();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
  });

  it('keeps an interrupted candidate available for explicit resumption', async () => {
    api.context.mockResolvedValue({ ...context, tasks: [{ ...task, state: 'interrupted' }] });
    render(<PageCorrectionPanel {...props} />);
    await screen.findByRole('button', { name: 'Resume preparation' });
    expect(api.prepare).not.toHaveBeenCalled();
    expect(api.change).not.toHaveBeenCalled();
  });
});
