import { describe, expect, it } from 'vitest';
import { speechDraft } from './buyerSpeech';

describe('Speech suggestions for buyer review', () => {
  it('separates the spoken order from the product', () => {
    expect(speechDraft('I need 5,000 cotton bags delivered to Mumbai.')).toEqual({
      product: 'cotton bags', quantity: '5000', unit: '', destination: 'Mumbai', deadline: '',
    });
  });
  it('preserves every grade and measurement and separates an explicit ISO deadline', () => {
    expect(speechDraft('Please find 25 pieces of grade 304 tube, diameter 10 mm, length 5 m shipped to New Delhi by 2030-01-04.'))
      .toEqual({ product: 'grade 304 tube, diameter 10 mm, length 5 m', quantity: '25',
        unit: 'piece', destination: 'New Delhi', deadline: '2030-01-04' });
  });
  it.each([
    ['I need 1,25,000.50 kg of rice flour', '125000.50', 'kg', 'rice flour'],
    ['We need 3 rolls of 80% cotton 20% polyester', '3', 'roll', '80% cotton 20% polyester'],
    ['I want 25 grade A cotton bags', '25', '', 'grade A cotton bags'],
    ['I need 3 Mg of alloy', '3', 'Mg', 'alloy'],
    ['I need 2 mg of powder', '2', 'mg', 'powder'],
    ['We need 5 m of steel cable', '5', 'm', 'steel cable'],
    ['I need 500 10 mm diameter tubes', '500', '', '10 mm diameter tubes'],
    ['I need five thousand cotton bags delivered to Mumbai.', '5000', '', 'cotton bags'],
    ['We need three hundred pieces of grade A steel', '300', 'piece', 'grade A steel'],
  ])('retains precision and unit case for %s', (text, quantity, unit, product) => {
    expect(speechDraft(text)).toMatchObject({ quantity, unit, product });
  });
  it.each([
    '10 mm diameter tube', '10 x 20 cm plates', '304 stainless steel tube', '5 kg bags of rice',
    '80% cotton 20% polyester', '80 percent cotton', '300 GSM fabric', 'grade 5 bolts',
    'M10 screws', 'storage at -20 °C', '1.5 mm steel cable', '2 × 4 wood panels',
    '10 millimetre tubes', 'five thousand and ten bags', 'USB-C to HDMI adapters',
  ])('keeps ambiguous leading values in %s', product => {
    expect(speechDraft('I need ' + product + ' delivered to Mumbai.'))
      .toMatchObject({ product, quantity: '', unit: '', destination: 'Mumbai' });
  });
  it('keeps short names and spoken punctuation editable', () => {
    expect(speechDraft('Steel cable.').product).toBe('Steel cable.');
  });
});
