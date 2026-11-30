const paths = {
  Overview: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  Opportunities: 'M3 8h18v12H3z M8 8V5h8v3 M3 12q9 5 18 0 M12 13v3',
  Projects: 'M3 6h6l2 2h10v12H3z',
  Resumes: 'M5 3h9l5 5v13H5z M14 3v6h5 M8 13h8 M8 17h6',
  Calendar: 'M3 6h18v15H3z M3 10h18 M7 3v5 M17 3v5 M7 14h3 M14 14h3',
  Applications: 'M4 4h16v16H4z M8 9h8 M8 14l2 2 4-5',
  Email: 'M3 5h18v14H3z M3 6l9 7 9-7',
  Profile: 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M4 21v-2a8 8 0 0 1 16 0v2',
  Activity: 'M2 12h5l3-8 4 16 3-8h5',
  Refresh: 'M20 10a8 8 0 1 0 0 6 M20 4v6h-6',
  Spark: 'M12 3l2.3 6.7L21 12l-6.7 2.3L12 21l-2.3-6.7L3 12l6.7-2.3z',
  Close: 'M6 6l12 12 M18 6L6 18',
  Check: 'M4 12l5 5L20 6',
}
export function Icon({name}:{name:keyof typeof paths}) {
  return <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]}/></svg>
}
export const pages=['Overview','Opportunities','Projects','Resumes','Applications','Calendar','Email','Profile','Activity'] as const
