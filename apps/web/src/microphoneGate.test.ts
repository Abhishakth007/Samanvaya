import { describe, expect, it } from 'vitest';
import { MicrophoneGate } from './microphoneGate';

function sound(level: number, samples = 640) {
  const frame = new Int16Array(640);
  for (let i = 0; i < samples; i++) frame[i] = level * Math.sin(i * Math.PI / 40);
  return frame.buffer;
}

const pcm = (buffer: ArrayBuffer) => Array.from(new Int16Array(buffer));

describe('microphone gate', () => {
  it('silences faint room noise, a DC offset and brief clicks without skipping frames', () => {
    const gate = new MicrophoneGate();
    for (const input of [
      sound(90), sound(80), sound(90), sound(20000, 35), sound(0), sound(9000),
      new Int16Array(640).fill(2500).buffer, sound(0), sound(0), sound(0),
    ]) expect(pcm(gate.process(input, false)).some(Boolean)).toBe(false);
  });

  it('keeps the first syllable, a soft ending, and the pause before the next word', () => {
    const gate = new MicrophoneGate();
    const leading = sound(75), loud = sound(2400), tail = sound(80);
    const source = [leading, loud, loud, tail, sound(0), loud, loud, tail];
    const emitted = [...source, sound(0), sound(0)].map(frame => gate.process(frame, false));
    expect(emitted.slice(2).map(pcm)).toEqual(source.map(pcm));
  });

  it('rejects quiet playback bleed but lets a real interruption through', () => {
    const gate = new MicrophoneGate();
    for (let i = 0; i < 15; i++) expect(pcm(gate.process(sound(250), true)).some(Boolean)).toBe(false);
    const words = sound(2400);
    gate.process(words, true);
    gate.process(words, true);
    expect(pcm(gate.process(words, true))).toEqual(pcm(words));
  });

  it('requires fresh sustained overlap, independent of pre-roll and the open gate', () => {
    const gate = new MicrophoneGate();
    const frame = (level: number, playing = true) => {
      gate.process(sound(level), playing);
      return gate.interrupting;
    };
    expect(frame(1800, false)).toBe(false);
    expect(frame(1800)).toBe(false);
    expect(frame(0)).toBe(false);
    // Audible enough for server detection, too quiet to cancel locally.
    for (let i = 0; i < 10; i++) expect(frame(460)).toBe(false);
    expect(frame(1800)).toBe(false);
    expect(frame(1800)).toBe(true);
    expect(frame(0)).toBe(false);
    expect(frame(1800)).toBe(false);
    gate.reset();
    expect(frame(1800)).toBe(false);
    gate.process(new ArrayBuffer(2), true);
    expect(frame(1800)).toBe(false);
  });

  it('ignores a click split across adjacent microphone frames', () => {
    const gate = new MicrophoneGate();
    const click = sound(25000, 80);
    const end = new Int16Array(640);
    end.set(new Int16Array(click).subarray(0, 80), 560);
    for (const frame of [end.buffer, click, sound(80), sound(80)]) {
      expect(pcm(gate.process(frame, true)).some(Boolean)).toBe(false);
      expect(gate.interrupting).toBe(false);
    }
  });

  it('discards buffered audio when the user mutes', () => {
    const gate = new MicrophoneGate();
    gate.process(sound(3000), false);
    gate.process(sound(3000), false);
    gate.reset();
    expect(gate.flush()).toEqual([]);
    for (let i = 0; i < 5; i++) expect(pcm(gate.process(sound(0), false)).some(Boolean)).toBe(false);
  });

  it('drains an open gate once in order, including a quiet word ending', () => {
    const gate = new MicrophoneGate();
    const lastWord = sound(1800), ending = sound(80);
    gate.process(sound(1400), false);
    gate.process(lastWord, false);
    gate.process(ending, false);
    expect(gate.flush().map(pcm)).toEqual([pcm(lastWord), pcm(ending)]);
    expect(gate.flush()).toEqual([]);
    expect(gate.interrupting).toBe(false);
    expect(pcm(gate.process(sound(2600), false)).some(Boolean)).toBe(false);
  });

  it('never opens a closed gate to flush background sound or an isolated click', () => {
    const gate = new MicrophoneGate();
    for (const frame of [sound(90), sound(90), sound(20000, 35), sound(2200)]) {
      gate.process(frame, false);
    }
    expect(gate.flush()).toEqual([]);
    gate.process(sound(250), true);
    gate.process(sound(250), true);
    expect(gate.flush()).toEqual([]);
  });

  it('rearms local interruption only after a break in the strong sound', () => {
    const gate = new MicrophoneGate();
    const overlap = (level: number) => {
      gate.process(sound(level), true);
      return gate.interrupting;
    };
    expect([overlap(1800), overlap(1800)]).toEqual([false, true]);
    for (let i = 0; i < 20; i++) expect(overlap(1800)).toBe(false);
    expect([overlap(80), overlap(1800), overlap(1800)]).toEqual([false, false, true]);
  });

  it('closes after a word even with a continuous quiet hum underneath', () => {
    const gate = new MicrophoneGate();
    for (let i = 0; i < 5; i++) gate.process(sound(1800), false);
    for (let i = 0; i < 12; i++) gate.process(sound(130), false);
    expect(pcm(gate.process(sound(130), false)).some(Boolean)).toBe(false);
  });
});
