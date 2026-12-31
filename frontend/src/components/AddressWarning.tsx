/** Shown above scraped addresses. They can be copied, but never opened from here: that would not go through Tor */
export default function AddressWarning() {
  return (
    <p className="text-sm text-muted-foreground">
      Open addresses only in Tor Browser. A normal browser shows your own address to the site.
    </p>
  )
}
