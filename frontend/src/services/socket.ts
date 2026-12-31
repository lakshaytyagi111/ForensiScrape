import { io, Socket } from 'socket.io-client'

export type JobUpdate = { id: string; status: string; message: string }

/**
 * Live progress for one job. Only a faster path: useScrapeJob also polls, so
 * nothing breaks if the socket never connects. Returns a cleanup function.
 */
export function watchJob(jobId: string, onUpdate: (update: JobUpdate) => void) {
  const socket: Socket = io({ transports: ['websocket'], withCredentials: true })
  socket.on('connect', () => socket.emit('join_job', jobId)) // runs again after a reconnect
  socket.on('job_update', (update: JobUpdate) => {
    if (update.id === jobId) onUpdate(update)
  })
  return () => {
    socket.disconnect()
  }
}
