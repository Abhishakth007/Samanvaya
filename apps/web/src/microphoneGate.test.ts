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

  it('discards buffered audio when the user mutes', () => {
    const gate = new MicrophoneGate();
    gate.process(sound(3000), false);
    gate.process(sound(3000), false);
    gate.reset();
    for (let i = 0; i < 5; i++) expect(pcm(gate.process(sound(0), false)).some(Boolean)).toBe(false);
  });

  it('closes after a word even with a continuous quiet hum underneath', () => {
    const gate = new MicrophoneGate();
    for (let i = 0; i < 5; i++) gate.process(sound(1800), false);
    for (let i = 0; i < 12; i++) gate.process(sound(130), false);
    expect(pcm(gate.process(sound(130), false)).some(Boolean)).toBe(false);
  });
});
