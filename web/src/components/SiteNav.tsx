'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'

const LINKS = [
  { href: '/', label: 'Results' },
  { href: '/method/', label: 'Method and limits' },
  { href: '/about/', label: 'About' },
]

export function SiteNav() {
  const pathname = usePathname()
  return (
    <nav aria-label="Main" className="mt-2">
      <ul className="flex flex-wrap gap-x-6 gap-y-1">
        {LINKS.map((link) => {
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
