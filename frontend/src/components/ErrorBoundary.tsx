import { Component, type ReactNode } from 'react'
import ErrorPage from '../pages/ErrorPage'

/** Shows the error page instead of a blank one if a component crashes */
export default class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    return this.state.failed ? <ErrorPage error={500} /> : this.props.children
  }
}
