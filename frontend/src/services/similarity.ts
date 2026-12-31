type Layouts = { layout_similarity: number | null; plain_layout_similarity: number | null }

/** With class names or without, whichever is closer. null: neither could be compared */
export const closestLayout = (site: Layouts) =>
  site.layout_similarity === null && site.plain_layout_similarity === null
    ? null
    : Math.max(site.layout_similarity ?? 0, site.plain_layout_similarity ?? 0)
