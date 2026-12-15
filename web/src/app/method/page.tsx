import type { Metadata } from 'next'
import { MethodView } from '@/components/MethodView'
import { loadManifest } from '@/lib/site'

export const metadata: Metadata = {
  title: 'Method and limits: 2022 ward population model estimates, South Africa',
}

export default function MethodPage() {
  return <MethodView municipal={loadManifest().municipal_published} />
}
