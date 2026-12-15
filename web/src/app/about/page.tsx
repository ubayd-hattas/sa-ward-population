import type { Metadata } from 'next'
import { AboutView } from '@/components/AboutView'
import { loadManifest } from '@/lib/site'

export const metadata: Metadata = {
  title: 'About: 2022 ward population model estimates, South Africa',
}

export default function AboutPage() {
  return <AboutView manifest={loadManifest()} />
}
