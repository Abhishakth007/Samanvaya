export type SpeechDraft = {
  product: string;
  quantity: string;
  unit: string;
  destination: string;
  deadline: string;
};

const unitNames: Record<string, string> = {
  piece: 'piece', pieces: 'piece', pcs: 'piece', units: 'piece', unit: 'piece',
  kilograms: 'kg', kilogram: 'kg', kilos: 'kg', grams: 'g', gram: 'g',
  litres: 'litre', litre: 'litre', liters: 'litre', liter: 'litre',
  metres: 'm', meters: 'm', metre: 'm', meter: 'm',
  rolls: 'roll', boxes: 'box', cartons: 'carton', pairs: 'pair',
};
const symbols = new Set(['kg', 'g', 'mg', 'Mg', 'mL', 'ml', 'L', 'l', 't', 'm', 'cm', 'mm']);
const countUnits = new Set(['piece', 'roll', 'box', 'carton', 'pair']);
const smallNumbers = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'];
const prefix = /^(?:please\s+)?(?:(?:i|we)\s+(?:need|want|require|would like|am looking for|are looking for)|(?:i|we)['’]d like|find(?: me)?|source|order|supply|send me)\s+/i;

function leadingOrder(product: string) {
  const digits = product.match(/^(\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s+(.+)$/);
  if (digits) return { quantity: digits[1].replaceAll(',', '') + (digits[2] ?? ''), rest: digits[3] };
  const words = product.match(/^(\w+)\s+(hundred|thousand)\s+(.+)$/i);
  if (!words) return;
  const count = smallNumbers.indexOf(words[1].toLowerCase());
  // Do not partially parse a longer spoken number like "five thousand and ten".
  if (count < 1 || /^(?:and|one|two|three|four|five|six|seven|eight|nine|ten|\w+teen|\w+ty|hundred|thousand)\b/i.test(words[3])) return;
  return { quantity: String(count * (words[2].toLowerCase() === 'hundred' ? 100 : 1000)), rest: words[3] };
}

// Parse only a leading order quantity and explicit delivery clauses. Keep
// model numbers, percentages, grades and dimensions in their original order.
export function speechDraft(transcript: string): SpeechDraft {
  const original = transcript.trim();
  const draft = { product: original, quantity: '', unit: '', destination: '', deadline: '' };
  let product = original.replace(prefix, '').replace(/^(?:to order|to buy|to source)\s+/i, '');
  const date = product.match(/\s+(?:needed\s+)?by\s+(\d{4}-\d{2}-\d{2})[.!?]?$/i);
  if (date && !isNaN(Date.parse(date[1])) && new Date(date[1]).toISOString().startsWith(date[1])) {
    draft.deadline = date[1];
    product = product.slice(0, date.index).trimEnd();
  }
  const delivery = product.match(/,?\s+(?:delivered|shipped|sent|deliver|ship|delivery)\s+(?:to|in|at)\s+(.+)$/i)
    ?? product.match(/,?\s+to\s+([A-Z][a-z]+(?: [A-Z][a-z]+)*[.!?]?)$/);
  if (delivery) {
    draft.destination = delivery[1].replace(/[.!?]$/, '').trim();
    product = product.slice(0, delivery.index);
  }
  const order = leadingOrder(product);
  if (order) {
    const { quantity, rest } = order;
    const [word, ...tail] = rest.split(/\s+/);
    const name = word.toLowerCase();
    const unit = symbols.has(word) ? word : Object.hasOwn(unitNames, name) ? unitNames[name] : '';
    const start = /^of$/i.test(tail[0]) ? 1 : 0;
    const measurement = /^(?:mm|cm|m|metres?|meters?|millimet(?:re|er)s?|centimet(?:re|er)s?|inches?|ft|feet|inch|gsm|percent|x|ply|gauge|carat|volts?|[km]?[wv]|°[cf])\b/i;
    const specification = /^(?:[×%°]|x\s*\d|to\s+\d|stainless\b|grade\b\s+(?:steel|alumini?um)\b)/i.test(rest)
      || measurement.test(rest) || (unit && /^(?:bags?|packs?|boxes?|bottles?|sheets?|rolls?)\b/i.test(tail[0]));
    if (unit && tail.length > start && (start || countUnits.has(unit) || !specification)) {
      draft.unit = unit;
      draft.quantity = quantity;
      product = tail.slice(start).join(' ');
    } else if (!unit && !specification && (prefix.test(original) || draft.destination || draft.deadline)) {
      draft.quantity = quantity;
      product = rest;
    }
  }
  if (product !== original) draft.product = product.replace(/[.!?]$/, '').trim() || original;
  return draft;
}
