import { expect, it } from 'vitest'
import { closestLayout } from './similarity'

const closest = (named: number | null, plain: number | null) =>
  closestLayout({ layout_similarity: named, plain_layout_similarity: plain })

it('is null only when neither layout could be compared', () => {
  expect(closest(null, null)).toBeNull()
  expect(closest(0, null)).toBe(0)
  expect(closest(null, 0)).toBe(0)
})

it('takes the closer of the two', () => {
  expect(closest(0.2, 0.9)).toBe(0.9)
  expect(closest(0.8, 0.1)).toBe(0.8)
  expect(closest(null, 0.7)).toBe(0.7)
})
