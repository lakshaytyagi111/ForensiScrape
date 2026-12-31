/** Names of the agents as shown to people */
export const NAMES: Record<string, string> = {
  triage: 'Triage',
  forum_mapper: 'Forum mapper',
  linking: 'Linking analyst',
  investigator: 'Investigator',
}

export const isActive = (turn?: { status: string }) => turn?.status === 'queued' || turn?.status === 'running'
