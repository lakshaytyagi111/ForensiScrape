import { hasSpecialLetters } from '../services/chatRequests'

/** The whole address, as text. Never shortened and never a link: people compare it before they confirm */
export default function AddressToOpen({ url, host }: { url: string; host: string | null }) {
  return (
    <>
      <code data-testid="address" className="block break-all rounded-md bg-muted p-2 text-sm">{url}</code>
      {hasSpecialLetters(host) && (
        <p className="font-medium">The name of this site contains special letters, written here as “xn--”. In a browser it can look like the name of another site.</p>
      )}
    </>
  )
}
