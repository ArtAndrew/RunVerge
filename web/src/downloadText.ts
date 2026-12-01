// SPDX-License-Identifier: Elastic-2.0
export function downloadText(filename: string, content: string, mediaType = 'text/plain') {
  const url = URL.createObjectURL(new Blob([content], {type: mediaType + ';charset=utf-8'}))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
