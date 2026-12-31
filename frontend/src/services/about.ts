import api from './api'

/** What everybody may know about this installation. An empty text was not entered yet */
export type About = {
  registration_open: boolean
  operator_name: string
  operator_contact: string
  abuse_contact: string
  purpose: string
}

export const getAbout = async (): Promise<About> => (await api.get('/api/about')).data
