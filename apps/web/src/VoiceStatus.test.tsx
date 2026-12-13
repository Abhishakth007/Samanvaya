import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Voice, { LiveStatus, SupplierVoice } from './Voice';

function status(changes: Partial<React.ComponentProps<typeof LiveStatus>> = {}) {
  return renderToStaticMarkup(<LiveStatus mode="voice" muted={false} speaking={false}
    checking={false} {...changes} />);
}

describe('Hands-free conversation', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('returns to listening after interruption and keeps ongoing checks visible', () => {
    expect(status()).toContain('Listening');
    const reply = status({ speaking: true, checking: true });
    expect(reply).toContain('Manager speaking');
    expect(reply).toContain('Mic on');
    expect(reply).not.toContain('Listening');
    const interrupted = status({ checking: true });
    expect(interrupted).toContain('Checking details');
    expect(interrupted).toContain('Mic on');
    expect(interrupted).not.toContain('speaking');
    expect(status()).not.toMatch(/Checking|speaking/);
  });

  it('distinguishes a muted mic from text chat during checks and replies', () => {
    for (const changes of [{}, { checking: true }, { speaking: true }]) {
      const muted = status({ muted: true, ...changes });
      expect(muted).toContain('Mic muted');
      expect(muted).not.toMatch(/Listening|Mic on/);
      const text = status({ mode: 'text', ...changes });
      expect(text).toContain('Mic off');
      expect(text).not.toMatch(/Listening|speaking|Mic on/);
    }
    expect(status({ muted: true, speaking: true })).toContain('Manager speaking');
    expect(status({ mode: 'text', checking: true })).toContain('Checking details');
  });

  it('links both desks to language guidance and keeps input above agent history', () => {
    vi.stubGlobal('window', { WebSocket: class {}, isSecureContext: true,
      AudioContext: class {}, AudioWorkletNode: class {} });
    const getUserMedia = vi.fn();
    vi.stubGlobal('navigator', { mediaDevices: { getUserMedia } });
    const props = { session: { uid: 'u', workspace_id: 'w', workspace_name: 'Demo', email: '',
      roles: ['buyer', 'supplier'], supplier_ids: ['s'], voice: true, extraction: false }, onActive: vi.fn() };
    for (const panel of [<Voice {...props} unit="kg" onApply={vi.fn()} onEvent={vi.fn()} />,
      <SupplierVoice {...props} onDraft={vi.fn()} />]) {
      const html = renderToStaticMarkup(panel);
      expect(html).toContain('role="status" aria-atomic="true"');
      expect(html).toContain('switch languages');
      const hint = html.match(/class="sv-hint" id="([^"]+)"/)?.[1];
      expect(hint).toBeTruthy();
      expect(html.split(`aria-describedby="${hint}"`)).toHaveLength(3);
      expect(html).toContain('Start voice');
      expect(html).toContain('Message the Manager');
      expect(html).toContain('dir="auto"');
      expect(html).toContain('Agent activity');
      expect(html.indexOf('Message the Manager')).toBeLessThan(html.indexOf('Agent activity'));
      expect(html).not.toMatch(/Checking details|Manager speaking|Listening|Mic on/);
    }
    expect(getUserMedia).not.toHaveBeenCalled();
  });
});
