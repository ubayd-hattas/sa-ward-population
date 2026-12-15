export const PROVINCES: { code: string; name: string }[] = [
  { code: 'WC', name: 'Western Cape' },
  { code: 'EC', name: 'Eastern Cape' },
  { code: 'NC', name: 'Northern Cape' },
  { code: 'FS', name: 'Free State' },
  { code: 'KZN', name: 'KwaZulu-Natal' },
  { code: 'NW', name: 'North West' },
  { code: 'GT', name: 'Gauteng' },
  { code: 'MP', name: 'Mpumalanga' },
  { code: 'LIM', name: 'Limpopo' },
]

export function provinceName(code: string): string {
  return PROVINCES.find((p) => p.code === code)?.name ?? code
}
