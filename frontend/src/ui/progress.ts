// Remembers, in this browser only, which workflow steps were done for a report
// (export downloaded, re-audit run). Display only: nothing on the server depends on it.
type Step = 'exported' | 'reaudited'

const key = (reportId: string, step: Step) => `datalens-step:${reportId}:${step}`

export function markStep(reportId: string, step: Step) {
  try {
    localStorage.setItem(key(reportId, step), '1')
  } catch {
    /* storage blocked: the workflow strip just will not remember this */
  }
}

export function hasStep(reportId: string, step: Step): boolean {
  try {
    return localStorage.getItem(key(reportId, step)) === '1'
  } catch {
    return false
  }
}
