import { CircleHelp, Sun, Moon } from 'lucide-react'
import type { useAlerts } from '../hooks/useAlerts'
import { guideOf, titleOf } from '../services/routes'
import type { UserInfo } from '../services/types'
import { AlertBell } from './Alerts'
import AppLink from './AppLink'
import MenuDialog from './MenuDialog'
import SearchField from './SearchField'

type HeaderProps = {
  path: string
  user: UserInfo | null
  alerts: ReturnType<typeof useAlerts>
  onLoggedOut: () => void
  theme?: 'light' | 'dark'
  onToggleTheme?: () => void
}

export default function Header({
  path,
  user,
  alerts,
  onLoggedOut,
  theme,
  onToggleTheme,
}: HeaderProps) {
  return (
    <div className="border-b border-neutral-200 dark:border-neutral-800 bg-white/80 dark:bg-neutral-900/80 backdrop-blur-md sticky top-0 z-10">
      <div className="relative flex items-center justify-between h-12 px-4">

        {/* Left - Page context */}
        <div className="flex items-center gap-3">
          <MenuDialog path={path} user={user} alerts={alerts.alerts} onLoggedOut={onLoggedOut} />

          <span className="text-sm font-medium text-neutral-800 dark:text-neutral-100">
            {titleOf(path)}
          </span>
        </div>

        {/* Right - Actions */}
        <div className="flex items-center gap-1">
          <SearchField path={path} />
          <AlertBell {...alerts} />
          {onToggleTheme && (
            <button
              onClick={onToggleTheme}
              className="p-2 hover:bg-neutral-100 dark:hover:bg-neutral-800 rounded-md transition-colors"
              aria-label="Toggle theme"
            >
              {theme === 'dark' ? (
                <Sun className="w-4 h-4 text-neutral-600 dark:text-neutral-400" />
              ) : (
                <Moon className="w-4 h-4 text-neutral-600 dark:text-neutral-400" />
              )}
            </button>
          )}

          <AppLink
            href={guideOf(path)}
            className="p-2 hover:bg-neutral-100 dark:hover:bg-neutral-800 rounded-md transition-colors"
            aria-label="Help for this page"
          >
            <CircleHelp className="w-4 h-4 text-neutral-600 dark:text-neutral-400" />
          </AppLink>
        </div>
      </div>
    </div>
  )
}
