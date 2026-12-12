// Convert the decimal text directly to minor units to avoid floating-point rounding.
function digits(currency: string) {
  return new Intl.NumberFormat('en', { style: 'currency', currency }).resolvedOptions().maximumFractionDigits ?? 2;
}
export function priceText(minor: number, currency: string) {
  const n = digits(currency);
  const s = String(minor).padStart(n + 1, '0');
  return n ? s.slice(0, -n) + '.' + s.slice(-n) : s;
}
export function minorUnits(price: string, currency: string) {
  if (!/^[A-Z]{3}$/.test(currency)) throw Error('Use a three-letter currency code.');
  const scale = digits(currency);
  const [whole, fraction = ''] = price.split('.');
  const amount = Number(whole + fraction.padEnd(scale, '0'));
  if (!/^\d+(\.\d+)?$/.test(price) || fraction.length > scale || !Number.isSafeInteger(amount))
    throw Error('Enter a valid price with up to ' + scale + ' decimal places for ' + currency + '.');
  return amount;
}
