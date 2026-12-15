import type { Metadata } from 'next'
import { MunicipalitiesView } from '@/components/MunicipalitiesView'
import { loadManifest, loadMunicipalities } from '@/lib/site'

export const metadata: Metadata = {
  title: 'Municipalities: 2022 ward population model estimates, South Africa',
}

export default function MunicipalitiesPage() {
  const manifest = loadManifest()
  return <MunicipalitiesView manifest={manifest} rows={loadMunicipalities(manifest)} />
}
