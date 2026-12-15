import type { Metadata } from 'next'
import { OverviewView } from '@/components/OverviewView'
import { loadManifest, loadWards } from '@/lib/site'

export const metadata: Metadata = {
  title: '2022 ward population model estimates for South Africa: overview',
}

export default function OverviewPage() {
  return <OverviewView manifest={loadManifest()} wards={loadWards()} />
}
