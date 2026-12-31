import AppLink from './AppLink'

export default function Footer() {
  return (
    <footer className="mt-12 flex flex-wrap justify-center gap-x-6 gap-y-2 border-t pt-6 text-sm text-muted-foreground">
      <AppLink className="hover:underline" href="/dashboard">Home</AppLink>
      <AppLink className="hover:underline" href="/docs">Docs</AppLink>
      <AppLink className="hover:underline" href="/policy">Acceptable use policy</AppLink>
      <AppLink className="hover:underline" href="/privacy">Privacy</AppLink>
    </footer>
  )
}
