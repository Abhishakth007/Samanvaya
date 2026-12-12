import { priceText } from './money';

export type Requirement = {
  request_id: string;
  requirement_version: number;
  profile_id: string;
  profile_version: number;
  product_query: string;
  quantity: string;
  unit: string;
  budget_minor: number | null;
  currency: string;
  deadline: string;
  destination: string;
  required_evidence: string[];
};
export type Brief = Omit<Requirement, 'request_id' | 'requirement_version'>;

export function budgetInput(minor: number, currency = 'INR') {
  return priceText(minor, currency);
}

export function amount(minor: number, currency: string) {
  const [whole, fraction = ''] = priceText(minor, currency).split('.');
  const places = Number(fraction) === 0 ? 0 : fraction.length;
  const formatter = new Intl.NumberFormat('en-IN', {
    style: 'currency', currency, minimumFractionDigits: places, maximumFractionDigits: places,
  });
  return formatter.formatToParts(Number(whole))
    .map(part => part.type === 'fraction' ? fraction : part.value).join('');
}

export function evidenceProblem(labels: string[]) {
  if (labels.length > 20) return 'Enter up to 20 required evidence names.';
  const index = labels.findIndex(label => Array.from(label).length > 160);
  if (index >= 0) return 'Shorten required evidence name ' + (index + 1) + ' to 160 characters or fewer.';
}

// A lost PATCH response is safe to resume only if the server has the exact
// submitted fields. Never retry the write against an unseen newer version.
export async function recoverEdit(previous: Requirement, submitted: Brief, read: () => Promise<Requirement>) {
  const current = await read();
  if (current.request_id !== previous.request_id || current.requirement_version < previous.requirement_version) {
    throw new Error('Could not verify the saved request. Please retry.');
  }
  if (current.requirement_version === previous.requirement_version) return { state: 'unchanged' } as const;
  const same = (Object.keys(submitted) as (keyof Brief)[]).every(key =>
    JSON.stringify(current[key]) === JSON.stringify(submitted[key]));
  return { state: same ? 'saved' : 'conflict', current } as const;
}
