// SPDX-License-Identifier: Elastic-2.0
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {calculateOffer} from '../src/offerCalculation.ts'
import {offerSourceLines, offerQuoteEvidence} from '../src/offerEvidence.ts'

const offer = {quantity:'24', unitPrice:'8', currency:'EUR', freight:'12', ceiling:'220', budgetCurrency:'EUR', rate:''}

test('review compares the delivered price to the purchase ceiling only with known freight and FX', () => {
  const delivered = calculateOffer(offer)
  assert.equal(delivered.subtotal,'192')
  assert.equal(delivered.delivered,'204')
  assert.equal(delivered.margin,'16')
  const foreign = {...offer,unitPrice:'7',currency:'USD',freight:''}
  const unknown = calculateOffer(foreign)
  assert.equal(unknown.subtotal,'168')
  assert.equal(unknown.delivered,undefined)
  assert.equal(unknown.missingRate,true)
  assert.equal(unknown.margin,undefined)
  const pricedGoods = calculateOffer({...foreign,rate:'1.1'})
  assert.equal(pricedGoods.converted,'184.8')
  assert.equal(pricedGoods.margin,'35.2') // still available for freight at this rate
  assert.equal(calculateOffer({...foreign,rate:'1.1',freight:'40'}).margin,'-8.8')
  assert.equal(calculateOffer({...offer,quantity:'3',unitPrice:'0.1',freight:'0'}).delivered,'0.3')
  for (const change of [{unitPrice:'4,567'}, {quantity:'0'}, {freight:'-1'}, {budgetCurrency:''}]) {
    assert.equal(calculateOffer({...offer,...change}),null)
  }
  assert.equal(calculateOffer({...foreign,rate:'0'}),null)
})

test('a citation identifies a single matching line in its named file or label', () => {
  const lines=offerSourceLines('Compare both.\n\n[larch.txt]\n[L1] Larch Tools sells seals.\nShips in 5 days.\n\n[kestrel.csv]\n[K1] Kestrel Supply sells seals.\nShips in 5 days.')
  const check=text=>offerQuoteEvidence(text,'Larch Tools',lines)
  assert.equal(check('“Ships in 5 days.”').status,'ambiguous')
  const named=check('[larch.txt] “Ships in 5 days.”')
  assert.equal(named.status,'cited')
  assert.equal(named.match.number,5)
  assert.equal(named.match.file,'larch.txt')
  assert.equal(check('L1: “Larch Tools sells seals.”').status,'cited')
  assert.equal(check('[kestrel.csv] “Larch Tools sells seals.”').status,'wrongCitation')
  assert.equal(check('“Ships in 3 days.”').status,'absent')
  assert.equal(check('“[larch.txt]”').status,'absent')
})
