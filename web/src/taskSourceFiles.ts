// SPDX-License-Identifier: Elastic-2.0
export const taskDescriptionMaxBytes = 16 * 1024
const encoder = new TextEncoder()

export async function appendSourceFiles(description: string, files: readonly File[]): Promise<string> {
  const parts = description ? [description] : []
  let size = encoder.encode(description).length
  for (const file of files) {
    if (!/\.(txt|csv|tsv|md)$/i.test(file.name) || /[\p{Cc}\u202a-\u202e\u2066-\u2069]/u.test(file.name)) {
      throw new Error('Выберите текстовые файлы TXT, CSV, TSV или Markdown в UTF-8.')
    }
    const heading = '[' + file.name + ']\n'
    size += encoder.encode(heading).length + (parts.length ? 2 : 0)
    // A UTF-8 BOM in a source file is removed when it becomes editable text.
    if (size + file.size > taskDescriptionMaxBytes + 3) throw new Error('Описание задачи слишком большое: максимум 16 КиБ.')
    let body: string
    try {
      body = new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer())
    } catch {
      throw new Error('Не удалось прочитать текст. Проверьте кодировку UTF-8 и выберите файл снова.')
    }
    if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/u.test(body) || !body.trim()) {
      throw new Error('Выберите непустой текстовый файл без двоичных данных.')
    }
    size += encoder.encode(body).length
    if (size > taskDescriptionMaxBytes) throw new Error('Описание задачи слишком большое: максимум 16 КиБ.')
    parts.push(heading + body)
  }
  return parts.join('\n\n')
}
