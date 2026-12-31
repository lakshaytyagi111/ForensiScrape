import { useState } from 'react'
import { copyToClipboard } from '../services/utils'
import { Button } from './ui/button'

export default function CopyButton({ value, label = 'Copy' }: { value: string; label?: string }) {
  const [shown, setShown] = useState(label)
  const copy = async () => {
    setShown((await copyToClipboard(value)) ? 'Copied' : 'Copying failed')
    setTimeout(() => setShown(label), 1500)
  }
  return <Button size="sm" variant="outline" className="shrink-0" onClick={copy}><span aria-live="polite">{shown}</span></Button>
}
