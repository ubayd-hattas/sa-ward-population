/** A fraction as a percentage: 0.32 becomes "32.0%". */
export function percent(fraction: number, digits = 1): string {
  return `${(fraction * 100).toFixed(digits)}%`
}

export function decimal(value: number, digits = 3): string {
  return value.toFixed(digits)
}

/** A number with an explicit sign, for signed errors: +0.027, -0.135. */
export function signed(value: number, digits = 3): string {
  const text = value.toFixed(digits)
  return value > 0 ? `+${text}` : text
}

export function count(value: number): string {
  return Math.round(value).toLocaleString('en-ZA')
}

/**
 * The factor range of a log-scale interval half-width: exp(-w) to exp(w), as "0.52 to 1.92".
 * An estimate is multiplied by each end to get the interval.
 */
export function factorRange(widthLog: number | null): string {
  if (widthLog === null) return 'not applicable'
  return `${Math.exp(-widthLog).toFixed(2)} to ${Math.exp(widthLog).toFixed(2)}`
}

const METHOD_NAMES: Record<string, string> = {
  LightGBM: 'Model estimate (LightGBM, buildings only)',
  B0: 'B0: one pooled density',
  B0b: 'B0b: median ward population',
  B1: 'B1: one people-per-building ratio',
  B2_volume: 'B2: building volume line',
  B2_volume_built: 'B2: built-volume line',
}

const SHORT_NAMES: Record<string, string> = {
  LightGBM: 'Model',
  B2_volume: 'B2 volume',
  B2_volume_built: 'B2 built vol.',
}

export function methodName(code: string): string {
  return METHOD_NAMES[code] ?? code
}

export function shortMethodName(code: string): string {
  return SHORT_NAMES[code] ?? code
}

const NUMBER_WORDS = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']

/** Small whole numbers in words ("six"), larger ones as digits. */
export function numberWord(n: number): string {
  return NUMBER_WORDS[n] ?? String(n)
}

export function districtName(code: string): string {
  if (code === 'All') return 'All pilot wards'
  if (code === 'CPT') return 'CPT (Cape Town)'
  return code
}
