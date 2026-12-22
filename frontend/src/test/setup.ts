import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach } from 'vitest'

// jsdom has no layout. Charts need a size and an observer to render at all.
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }
Element.prototype.scrollIntoView = () => {}
window.scrollTo = () => {}
beforeEach(() => { localStorage.clear(); sessionStorage.clear() })
afterEach(cleanup)
