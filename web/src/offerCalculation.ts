// SPDX-License-Identifier: Elastic-2.0
// Purchase values are entered by the reviewer. Nothing here changes the agent's draft or its execution budget.
export interface OfferInputs {
  quantity:string; unitPrice:string; currency:string; freight:string
  ceiling:string; budgetCurrency:string; rate:string
}

type Decimal = {units:bigint; places:number}

function decimal(text:string): Decimal | undefined {
  const match = /^(\d{1,15})(?:\.(\d{1,8}))?$/u.exec(text.trim())
  if (!match) return undefined
  const fraction = match[2] ?? ''
  return {units:BigInt(match[1]+fraction), places:fraction.length}
}

function multiply(a:Decimal,b:Decimal):Decimal {
  return {units:a.units*b.units, places:a.places+b.places}
}

function add(a:Decimal,b:Decimal):Decimal {
  const places=Math.max(a.places,b.places)
  return {units:a.units * 10n**BigInt(places-a.places) + b.units * 10n**BigInt(places-b.places), places}
}

function amount(decimal:Decimal):string {
  const negative=decimal.units<0n
  const digits=(negative ? -decimal.units : decimal.units).toString().padStart(decimal.places+1,'0')
  const fraction=decimal.places ? digits.slice(-decimal.places).replace(/0+$/u,'') : ''
  const integer=digits.slice(0,digits.length-decimal.places)
  return (negative ? '-' : '') + integer + (fraction ? '.'+fraction : '')
}

export function calculateOffer(input:OfferInputs) {
  const quantity=decimal(input.quantity), price=decimal(input.unitPrice)
  const currency=input.currency.trim().toUpperCase(), budgetCurrency=input.budgetCurrency.trim().toUpperCase()
  if (!quantity || quantity.units===0n || !price || !/^[A-Z]{3}$/u.test(currency)) return null
  const freight=input.freight ? decimal(input.freight) : undefined
  const ceiling=input.ceiling ? decimal(input.ceiling) : undefined
  if ((input.freight && !freight) || (input.ceiling && !ceiling) || (budgetCurrency && !/^[A-Z]{3}$/u.test(budgetCurrency))) return null
  if (ceiling && !budgetCurrency) return null
  const needsRate=Boolean(budgetCurrency && currency!==budgetCurrency)
  const rate=needsRate ? decimal(input.rate) : {units:1n, places:0}
  if (needsRate && input.rate && (!rate || rate.units===0n)) return null
  const subtotal=multiply(quantity,price)
  const delivered=freight && add(subtotal,freight)
  const known=rate && multiply(delivered ?? subtotal,rate)
  const margin=ceiling && known && add(ceiling,{units:-known.units,places:known.places})
  return {currency,budgetCurrency,subtotal:amount(subtotal),delivered:delivered && amount(delivered),
    converted:needsRate && known ? amount(known) : undefined, missingRate:needsRate && !rate,
    margin:margin && amount(margin)}
}
