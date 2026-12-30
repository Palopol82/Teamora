// Tiny GIF89a encoder (no dependencies): fixed 252-colour palette with ordered dithering, LZW compression, identical
// frames are merged into one longer frame so a pause costs nothing.

const R = 6, G = 7, B = 6;                         // palette levels: 6 x 7 x 6 = 252 colours
const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];

const palette = (() => {
  const p = new Uint8Array(768);
  for (let r = 0; r < R; r++) for (let g = 0; g < G; g++) for (let b = 0; b < B; b++) {
    const i = (r * G * B + g * B + b) * 3;
    p[i] = Math.round((r * 255) / (R - 1)); p[i + 1] = Math.round((g * 255) / (G - 1)); p[i + 2] = Math.round((b * 255) / (B - 1));
  }
  return p;
})();

/** RGBA pixels -> palette indices. */
export function quantize(data: Uint8ClampedArray, w: number, h: number): Uint8Array {
  const out = new Uint8Array(w * h), sr = 255 / (R - 1), sg = 255 / (G - 1), sb = 255 / (B - 1);
  let o = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++, o++) {
    const t = BAYER[(y & 3) * 4 + (x & 3)] / 16 - 0.5, i = o * 4;
    const r = Math.max(0, Math.min(R - 1, Math.round((data[i] + t * sr) / sr)));
    const g = Math.max(0, Math.min(G - 1, Math.round((data[i + 1] + t * sg) / sg)));
    const b = Math.max(0, Math.min(B - 1, Math.round((data[i + 2] + t * sb) / sb)));
    out[o] = r * G * B + g * B + b;
  }
  return out;
}

function lzw(px: Uint8Array): number[] {
  const CLEAR = 256, EOI = 257, out: number[] = [];
  let cur = 0, nbits = 0, size = 9, next = 258;
  const dict = new Map<number, number>();
  const emit = (code: number) => {
    cur |= code << nbits; nbits += size;
    while (nbits >= 8) { out.push(cur & 255); cur >>>= 8; nbits -= 8; }
  };
  emit(CLEAR);
  let prefix = px[0];
  for (let i = 1; i < px.length; i++) {
    const k = px[i], key = prefix * 256 + k, hit = dict.get(key);
    if (hit !== undefined) { prefix = hit; continue; }
    emit(prefix);
    if (next < 4096) { dict.set(key, next++); if (next > (1 << size) && size < 12) size++; }
    else { emit(CLEAR); dict.clear(); size = 9; next = 258; }
    prefix = k;
  }
  emit(prefix); emit(EOI);
  if (nbits > 0) out.push(cur & 255);
  return out;
}

export class GifWriter {
  private parts: Uint8Array[] = [];
  private prev: { px: Uint8Array; ts: number } | null = null;
  frames = 0; bytes = 0;
  constructor(private w: number, private h: number) {
    const head = [0x47, 0x49, 0x46, 0x38, 0x39, 0x61, w & 255, w >> 8, h & 255, h >> 8, 0xf7, 0, 0];
    this.push(new Uint8Array(head)); this.push(palette);
    this.push(new Uint8Array([0x21, 0xff, 0x0b, ...Array.from('NETSCAPE2.0', c => c.charCodeAt(0)), 3, 1, 0, 0, 0]));   // loop forever
  }
  private push(b: Uint8Array) { this.parts.push(b); this.bytes += b.length; }
  private write(px: Uint8Array, cs: number) {
    cs = Math.max(2, Math.min(65535, cs));
    this.push(new Uint8Array([0x21, 0xf9, 4, 0x04, cs & 255, cs >> 8, 0, 0]));
    this.push(new Uint8Array([0x2c, 0, 0, 0, 0, this.w & 255, this.w >> 8, this.h & 255, this.h >> 8, 0, 8]));
    const data = lzw(px), blocks: number[] = [];
    for (let i = 0; i < data.length; i += 255) { const n = Math.min(255, data.length - i); blocks.push(n); for (let j = 0; j < n; j++) blocks.push(data[i + j]); }
    blocks.push(0);
    this.push(new Uint8Array(blocks));
    this.frames++;
  }
  /** Add a frame taken at time `ts` (ms). The previous frame lasts until now. */
  addFrame(px: Uint8Array, ts: number) {
    if (this.prev) {
      if (this.prev.px.length === px.length && this.prev.px.every((v, i) => v === px[i])) return;   // same picture: it just lasts longer
      this.write(this.prev.px, Math.round((ts - this.prev.ts) / 10));
    }
    this.prev = { px, ts };
  }
  finish(ts: number): Blob {
    if (this.prev) this.write(this.prev.px, Math.round((ts - this.prev.ts) / 10));
    this.prev = null;
    this.push(new Uint8Array([0x3b]));
    return new Blob(this.parts as BlobPart[], { type: 'image/gif' });
  }
}
