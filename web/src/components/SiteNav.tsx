'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'

export const NAV_LINKS = [
  { href: '/', label: 'Overview' },
  { href: '/map/', label: 'Map' },
  { href: '/wards/', label: 'Find a ward' },
  { href: '/municipalities/', label: 'Municipalities' },
  { href: '/downloads/', label: 'Downloads' },
  { href: '/method/', label: 'Method and limits' },
  { href: '/about/', label: 'About' },
]

export function SiteNav() {
  const pathname = usePathname()
  return (
    <nav aria-label="Main" className="mt-2">
      <ul className="flex flex-wrap gap-x-5 gap-y-0">
        {NAV_LINKS.map((link) => {
          const current = pathname === link.href
          return (
            <li key={link.href}>
              <Link
                href={link.href}
                aria-current={current ? 'page' : undefined}
                className={`inline-flex min-h-[44px] min-w-[44px] items-center justify-center text-small underline-offset-4 hover:underline ${
                  current ? 'font-semibold underline' : ''
                }`}
              >
                {link.label}
              </Link>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
