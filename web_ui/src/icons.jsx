import React from 'react'

// Small outline icons (24 x 24), drawn here so no icon package or internet is needed.
const D = {
  overview: 'M4 11l8-7 8 7v9H4zM10 20v-6h4v6',
  extract: 'M12 4v11M7 11l5 5 5-5M4 20h16',
  analysis: 'M4 20h16M7 20v-7M12 20V5M17 20v-10',
  tdsrules: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4',
  dashboards: 'M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z',
  scrutiny: 'M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5L20 20',
  viewer: 'M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6zM9 12l2 2 4-4',
  related: 'M9 5a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM3 20c0-4 3-6 6-6s6 2 6 6M16 5.5a3 3 0 0 1 0 5.500M18 14.500c2 .8 3 2.700 3 5.500',
  contra: 'M4 8h15M15 4l4 4-4 4M20 16H5M9 12l-4 4 4 4',
  opening: 'M5 4h10l4 4v12H5zM8.500 13.500l2.500 2.500 4.500-5',
  msme: 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2',
  clause44: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6',
  companies: 'M5 20V5h9v15M14 10h5v10M3 20h18M8 9h3M8 13h3',
  autosync: 'M5 11a7 7 0 0 1 12-4l2 2M19 5v4h-4M19 13a7 7 0 0 1-12 4l-2-2M5 19v-4h4',
  profile: 'M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM5 20c0-4 3-6 7-6s7 2 7 6',
  folder: 'M4 6h6l2 2h8v11H4z',
  open_folder: 'M14 4h6v6M20 4l-9 9M18 14v6H4V6h6',
  clear_cache: 'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13',
  check_update: 'M12 20V9M7 13l5-5 5 5M4 4h16',
  help: 'M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM9.7 9.6a2.4 2.4 0 1 1 3.6 2.1c-.9.5-1.3 1-1.3 1.8M12 16.3v.1',
  // Headings of the left panel
  Workflow: 'M4 4h6v5H4zM14 15h6v5h-6zM7 9v5a3 3 0 0 0 3 3h4M12 14.500l2.500 2.500-2.500 2.500',
  'Audit modules': 'M9 4h6v3H9zM9 5.500H5.500V21h13V5.500H15M8.500 14l2.500 2.500 4.500-5',
  Insights: 'M4 4v16h16M7.500 15l4-4.500 3 2.500 5-6.500M15.500 6.500h4v4',
  Settings: 'M12 6a6 6 0 1 0 0 12 6 6 0 0 0 0-12zM12 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM12 6V3M12 21v-3M6 12H3M21 12h-3M7.750 7.750L5.600 5.600M18.400 18.400l-2.150-2.150M16.250 7.750l2.150-2.150M5.600 18.400l2.150-2.150',
  filter: 'M4 5h16l-6.500 7.500V19l-3-1.500v-5z',
  expand: 'M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7',
  shrink: 'M20 10h-6V4M14 10l6.500-6.500M4 14h6v6M10 14l-6.500 6.500',
  menu: 'M4 6h16M4 12h16M4 18h16',
  down: 'M6 9l6 6 6-6',
}
export const Icon = ({ name, size = 17 }) => (
  <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={D[name]} /></svg>)

// The letter A with a tick. The same drawing is in index.html (window icon) and app.ico (tools/make_icon.py).
export const Logo = ({ size = 34 }) => (
  <svg className="logo" width={size} height={size} viewBox="0 0 64 64" fill="none" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect width="64" height="64" rx="15" fill="#12897F" /><path d="M15 50L32 13l17 37" stroke="#fff" strokeWidth="7" /><path d="M25 37l6 6 13-14" stroke="#FDBA4D" strokeWidth="6" /></svg>)
