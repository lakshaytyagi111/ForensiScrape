import { useRef, useState } from 'react'
import type { ComponentProps } from 'react'
import { Check, Copy } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { copyToClipboard } from '../services/utils'
import AppLink from './AppLink'

type Node = { type: string; value?: string; children?: Node[] }

/** Puts values where the text says {{name}}. Done after reading the Markdown, so a value can never become a link or a format */
function fill(node: Node, values: Record<string, string>) {
  if (node.type === 'text') node.value = node.value?.replace(/{{(\w+)}}/g, (all, name) => (Object.hasOwn(values, name) ? values[name] : all))
  node.children?.forEach(child => fill(child, values))
}

function Code({ children }: ComponentProps<'pre'>) {
  const box = useRef<HTMLPreElement>(null)
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    if (await copyToClipboard(box.current?.innerText.trim() ?? '')) {
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    }
  }
  return (
    <div className="relative">
      <pre ref={box}>{children}</pre>
      <button onClick={copy} aria-label={copied ? 'Copied' : 'Copy'} className="absolute right-2 top-2 rounded-md bg-background p-1.5 text-muted-foreground hover:text-foreground">
        {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
      </button>
    </div>
  )
}

/** Shows our own texts from docs/ and legal/. `resolve` turns a link to another .md file into its address in the app. */
export default function Markdown({ text, resolve, values = {} }: { text: string; resolve?: (href: string) => string; values?: Record<string, string> }) {
  return (
    <article className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, () => (tree: Node) => fill(tree, values)]}
        components={{
          a: ({ href = '', children }) => href.endsWith('.md') && resolve
            ? <AppLink href={resolve(href)}>{children}</AppLink>
            : <a href={href} target="_blank" rel="noreferrer">{children}</a>,
          pre: Code,
          table: ({ children }) => <div className="overflow-x-auto"><table>{children}</table></div>,
        }}
      >
        {text}
      </ReactMarkdown>
    </article>
  )
}
