import { Component, type ReactNode } from "react";

/** Renders ``fallback`` when a child throws, so one bad chart cannot blank the page. */
export default class ErrorBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(error: unknown) { console.warn("component failed", error); }
  render() { return this.state.failed ? this.props.fallback : this.props.children; }
}
