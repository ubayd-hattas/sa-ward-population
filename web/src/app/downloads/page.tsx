import type { Metadata } from 'next'
import { DownloadsView } from '@/components/DownloadsView'
import { loadManifest } from '@/lib/site'

export const metadata: Metadata = {
  title: 'Downloads: 2022 ward population model estimates, South Africa',
}

export default function DownloadsPage() {
  return <DownloadsView manifest={loadManifest()} />
}
