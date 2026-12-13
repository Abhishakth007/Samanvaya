// The microphone worklet emits 40 ms of mono 16 kHz PCM16 per frame.
const silence = new ArrayBuffer(1280);

// Count active 10 ms windows. A single loud click must not open the gate
// just because it raises the average level of the entire frame.
function activeWindows(frame: ArrayBuffer, threshold: number) {
  const pcm = new DataView(frame);
  let active = 0, strong = 0;
  for (let start = 0; start < 1280; start += 320) {
    let sum = 0, power = 0;
    for (let offset = start; offset < start + 320; offset += 2) {
      const sample = pcm.getInt16(offset, true);
      sum += sample;
      power += sample * sample;
    }
    // Exclude constant microphone bias from the level estimate.
    const variance = power / 160 - (sum / 160) ** 2;
    if (variance >= threshold ** 2) active++;
    // Local playback cancellation needs a stronger signal than sending speech
    // to the server. A soft voice can still interrupt via server detection.
    if (variance >= 520 ** 2) strong++;
  }
  return { active, strong };
}

export class MicrophoneGate {
  private pending = [silence, silence];
  private last = 0;
  private hold = 0;
  private lastStrong = 0;
  private overlap = false;
  private armed = true;

  get interrupting() { return this.overlap; }

  reset() {
    this.pending.fill(silence);
    this.last = this.hold = this.lastStrong = 0;
    this.overlap = false;
    this.armed = true;
  }

  flush(): ArrayBuffer[] {
    // Only an already-open gate can release its remaining 80 ms of look-back.
    const frames = this.hold ? this.pending.slice() : [];
    this.reset();
    return frames;
  }

  process(frame: ArrayBuffer, speaking: boolean) {
    if (frame.byteLength !== silence.byteLength) {
      this.reset();
      return silence;
    }
    // Approximately -50 dBFS at rest, -42 while a reply is playing.
    // Only speech above the opening threshold can extend the hold. A quiet
    // fan must not keep the microphone open after the speaker falls silent.
    const level = speaking ? 260 : 104;
    const { active, strong } = activeWindows(frame, level);
    // One interruption per sustained sound. Continuous noise must not keep
    // extending the playback cutoff or cancel the next reply.
    if (!strong) this.armed = true;
    this.overlap = this.armed && speaking && this.lastStrong + strong >= 6;
    if (this.overlap) this.armed = false;
    this.lastStrong = speaking ? strong : 0;
    const previous = this.pending.shift()!;
    this.pending.push(frame);
    if (this.last + active >= 6 || (this.hold && active >= 2)) {
      this.hold = 8;
    } else if (this.hold) {
      this.hold--;
    }
    this.last = active;
    // Two frames of look-back preserve the onset while deciding whether
    // this is speech. Send silence at the original cadence between turns.
    return this.hold ? previous : silence;
  }
}
