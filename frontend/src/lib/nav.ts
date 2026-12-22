import {
  Activity, Bot, Building2, CloudMoon, Database, FileText, FlaskConical, LayoutDashboard, LineChart, type LucideIcon, Settings, ShieldCheck, ShoppingCart, SlidersHorizontal, TrendingUp, Users, Wallet,
} from 'lucide-react'
import type { Area } from './types'

export interface NavItem { path: string; title: string; icon: LucideIcon; areas: Area[]; section: string; filters?: boolean }
export const NAV: NavItem[] = [
  { path: '/app', title: 'Executive Overview', icon: LayoutDashboard, areas: ['overview'], section: 'Performance', filters: true },
  { path: '/app/orders', title: 'Orders Analytics', icon: ShoppingCart, areas: ['overview'], section: 'Performance', filters: true },
  { path: '/app/night-vs-day', title: 'Night vs Day', icon: CloudMoon, areas: ['overview'], section: 'Performance', filters: true },
  { path: '/app/unit-economics', title: 'Unit Economics', icon: Wallet, areas: ['finance'], section: 'Performance', filters: true },
  { path: '/app/cities', title: 'City Performance', icon: Building2, areas: ['overview'], section: 'Performance', filters: true },
  { path: '/app/experiment', title: 'Experimentation Studio', icon: FlaskConical, areas: ['experiment'], section: 'Decisions' },
  { path: '/app/customers', title: 'Customer Intelligence', icon: Users, areas: ['customers'], section: 'Decisions' },
  { path: '/app/forecast', title: 'Demand Forecasting', icon: TrendingUp, areas: ['forecast'], section: 'Decisions' },
  { path: '/app/scenarios', title: 'Scenario Simulator', icon: SlidersHorizontal, areas: ['finance'], section: 'Decisions' },
  { path: '/app/assistant', title: 'AI Data Assistant', icon: Bot, areas: ['assistant'], section: 'Decisions' },
  { path: '/app/reports', title: 'Reports and CFO Memo', icon: FileText, areas: ['reports'], section: 'Decisions' },
  { path: '/app/data-quality', title: 'Data Quality Center', icon: ShieldCheck, areas: ['data'], section: 'Data' },
  { path: '/app/sql', title: 'SQL Explorer', icon: Database, areas: ['data'], section: 'Data' },
  { path: '/app/pipeline', title: 'Pipeline Monitoring', icon: Activity, areas: ['data'], section: 'Data' },
  { path: '/app/settings', title: 'Settings', icon: Settings, areas: [], section: 'Account' },
]
export const BrandIcon = LineChart
export const HOME = '/app'
