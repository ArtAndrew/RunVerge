// SPDX-License-Identifier: Elastic-2.0
import {useState} from 'react'
import {t} from './i18n'
import CopyText from './CopyText'
import {calculateOffer, type OfferInputs} from './offerCalculation'

const empty:OfferInputs = {quantity:'', unitPrice:'', currency:'', freight:'', ceiling:'', budgetCurrency:'', rate:''}

export default function OfferCalculationPanel({suppliers,comment}:{
  suppliers:string[]; comment?:{reason:string; append:(note:string)=>void}
}) {
  const [selected,setSelected]=useState(0)
  const [manualSupplier,setManualSupplier]=useState('')
  const [entries,setEntries]=useState<Record<number,OfferInputs>>({})
  const fields=entries[selected] ?? empty
  const result=calculateOffer(fields)
  const lines:string[]=[]
  if (result) {
    const {currency,budgetCurrency}=result
    lines.push(fields.quantity+' × '+fields.unitPrice+' '+currency+' = '+result.subtotal+' '+currency)
    if (result.delivered===undefined) {
      lines.push(t('Уточните стоимость доставки у поставщика.'))
    } else {
      lines.push(result.subtotal+' + '+fields.freight+' = '+result.delivered+' '+currency)
    }
    if (result.missingRate) {
      lines.push(t('Запросите у закупщика курс {from} к {to}.',{from:currency,to:budgetCurrency}))
    } else if (result.converted!==undefined) {
      lines.push((result.delivered ?? result.subtotal)+' '+currency+' × '+fields.rate+' = '+result.converted+' '+budgetCurrency)
    }
    if (result.margin!==undefined) {
      const exceeded=result.margin.startsWith('-')
      const amount=(exceeded ? result.margin.slice(1) : result.margin)+' '+budgetCurrency
      const label=exceeded ? 'Превышение лимита' : result.delivered===undefined ? 'Остаток на доставку' : 'Остаток лимита'
      lines.push(t(label)+' — '+amount+' ('+t('Лимит закупки')+' '+fields.ceiling+' '+budgetCurrency+')')
    }
  }

  function field(key:keyof OfferInputs,label:string,isCurrency=false) {
    return <label className="field">{label}
      <input type="text" inputMode={isCurrency ? 'text' : 'decimal'} autoComplete="off" spellCheck={false}
        maxLength={isCurrency ? 3 : 24} placeholder={isCurrency ? 'EUR' : undefined} value={fields[key]}
        onChange={event=>{
          const value=isCurrency ? event.target.value.toUpperCase() : event.target.value
          setEntries(current=>({...current,[selected]:{...(current[selected] ?? empty),[key]:value}}))
        }}/>
    </label>
  }
  const note=[suppliers[selected] || manualSupplier,...lines].filter(Boolean).join('\n')
  const included=Boolean(comment?.reason.includes(note))
  return <details className="offer-calculation">
    <summary>{t('Проверить расчёт по исходным ценам')}</summary>
    <p>{t('Введите числа из предложения без разделителей тысяч. Для дробной части используйте точку. Если доставка включена, введите 0. Неизвестную стоимость оставьте пустой.')}</p>
    {suppliers.length>0 && <label className="field">{t('Поставщик')}
      <select value={selected} onChange={event=>setSelected(Number(event.target.value))}>
        {suppliers.map((name,index)=><option key={index} value={index}>{name}</option>)}
        <option value={suppliers.length}>{t('Другой поставщик')}</option>
      </select>
    </label>}
    {selected===suppliers.length && <label className="field">{t('Название поставщика')}
      <input type="text" value={manualSupplier} onChange={event=>setManualSupplier(event.target.value)}/>
    </label>}
    <div className="offer-calculation-fields">
      {field('quantity',t('Количество'))}
      {field('unitPrice',t('Цена за единицу'))}
      {field('currency',t('Валюта цены'),true)}
      {field('freight',t('Доставка за весь заказ'))}
      {field('ceiling',t('Лимит закупки'))}
      {field('budgetCurrency',t('Валюта лимита'),true)}
      {/^[A-Z]{3}$/.test(fields.currency) && /^[A-Z]{3}$/.test(fields.budgetCurrency) && fields.currency!==fields.budgetCurrency &&
        field('rate',t('Курс за 1 {from}, в {to}',{from:fields.currency,to:fields.budgetCurrency}))}
    </div>
    {!result && <p className="muted">{t('Для расчёта нужны количество, цена и трёхбуквенный код валюты. Если указан лимит, добавьте его валюту.')}</p>}
    {result && <><ul>{lines.map(line=><li key={line}>{line}</li>)}</ul>
      {comment ? <button type="button" className="button button-small button-secondary" disabled={included}
        onClick={()=>comment.append(note)}>{t(included ? 'Добавлено в замечание' : 'Добавить в замечание')}</button>
      : <CopyText text={note} label={t('Скопировать расчёт')}/>}
    </>}
  </details>
}
