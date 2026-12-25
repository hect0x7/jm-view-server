/* ============================================================
   jm-view-server · 共享脚本
   主题切换 + toast + 复制地址 + 内联 SVG 图标
   所有页面复用此文件
   ============================================================ */

/* ---------- 内联 SVG 图标（本地，不依赖 FontAwesome CDN） ---------- */
const ICONS = {
  sidebarMark: `<svg viewBox="0 0 32 32" fill="currentColor" aria-hidden="true">
    <g class="brand-monogram">
      <circle cx="7" cy="7.5" r="2.5"/>
      <path d="M4.7 12h4.6v9.2c0 3.4-2.1 5.4-5.4 5.4H3v-4.1c1.1 0 1.7-.6 1.7-1.9z"/>
      <path d="M11.5 10.8c0-.7.6-1.2 1.3-1.1 2.9.5 5.5 1.6 7.3 3.2 1.8-1.6 4.4-2.7 7.3-3.2.7-.1 1.3.4 1.3 1.1v11c0 .6-.3 1.1-.9 1.2l-3.6 1.2v-8.4l-4.1 2.1-4.1-2.1v8.4L12.4 23a1.2 1.2 0 0 1-.9-1.2z"/>
      <path fill-opacity=".62" d="m17.4 18.6 2.7 1.3 2.7-1.3v5.2L20.1 25l-2.7-1.2z"/>
    </g>
    <g class="brand-panel" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round">
      <rect x="5.5" y="7" width="21" height="18" rx="3.5"/>
      <path stroke="none" fill="currentColor" fill-opacity=".48" d="M9 8h3v16H9a2.5 2.5 0 0 1-2.5-2.5v-11A2.5 2.5 0 0 1 9 8Z"/>
      <path d="M12 8v16"/>
      <path class="brand-arrow" d="m21 12-4 4 4 4"/>
    </g>
  </svg>`,
  shuffle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h2c5 0 8 12 13 12h3m-3-3 3 3-3 3M3 18h2c2 0 3.4-1.7 5-4m4-4c1.6-2.3 3-4 5-4h2m-3-3 3 3-3 3"/></svg>',
  dice: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><rect x="3" y="3" width="18" height="18" rx="4"/><path stroke-width="2.7" d="M7.5 7.5h.01M16.5 7.5h.01M12 12h.01M7.5 16.5h.01M16.5 16.5h.01"/></svg>',
  clapper: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="m3 10-1-5 17.8-3.3 1 5L3 10v9a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-9H3Zm3-5 4 3m3-4.5 4 3M9 15h6"/></svg>',
  favoriteImages: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8z"/></svg>',
  listChecks: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m3 7 2 2 4-4"/><path d="m3 17 2 2 4-4"/><path d="M13 7h8"/><path d="M13 12h8"/><path d="M13 17h8"/></svg>',
  folderBookmark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21 12 16.5 5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>',
  export: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7"/><circle cx="8" cy="10" r="1.2"/><path d="m3 17 4-4 4 4 3-3 5 5M14 10l7-7m-5 0h5v5"/></svg>',
  home: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m3 10 9-7 9 7v10H3zM9 20v-7h6v7"/></svg>',
  folderPlus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10H3zM9 13h6M12 10v6"/></svg>',
  folderOpen: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 13v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h4l2 2h3"/><path d="M16 4h5v5"/><path d="M14 11 21 4"/></svg>',
  bookmark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21 12 16.5 5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>',
  folder:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
  images:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.5-3.5L9 20"/></svg>',
  chat:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H8l-4 4V5a2 2 0 0 1 2-2h13a2 2 0 0 1 2 2z"/></svg>',
  upload:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M17 8l-5-5-5 5"/><path d="M12 3v12"/></svg>',
  book:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
  autoNext:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 4 15 12 5 20 5 4"/><line x1="19" y1="5" x2="19" y2="19"/></svg>',
  sun:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
  moon:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"/></svg>',
  logout:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5M21 12H9"/></svg>',
  network: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="2" width="6" height="6" rx="1"/><rect x="2" y="16" width="6" height="6" rx="1"/><rect x="16" y="16" width="6" height="6" rx="1"/><path d="M12 8v4M5 16v-2a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v2"/></svg>',
  star:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9 6.8 19.2l1-5.8L3.5 9.3l5.9-.9z"/></svg>',
  search:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg>',
  grid:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/></svg>',
  list:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/></svg>',
  up:      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m18 15-6-6-6 6"/></svg>',
  copy:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>',
  send:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/></svg>',
  arrowUp: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>',
  arrowLeft: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5A5.5 5.5 0 0 1 14.5 20H11"/></svg>',
  check:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
  alert:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>',
  lock:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>',
  eye:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2.1 12.35a1 1 0 0 1 0-.7C3.5 8.1 6.9 5.5 12 5.5s8.5 2.6 9.9 6.15a1 1 0 0 1 0 .7C20.5 15.9 17.1 18.5 12 18.5s-8.5-2.6-9.9-6.15Z"/><circle cx="12" cy="12" r="3"/></svg>',
  eyeOff:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9.9 5.2A10.4 10.4 0 0 1 12 5c5.1 0 8.5 2.6 9.9 6.15a1 1 0 0 1 0 .7 13.7 13.7 0 0 1-3.1 4.4M6.6 6.6A13.6 13.6 0 0 0 2.1 11.65a1 1 0 0 0 0 .7C3.5 15.9 6.9 18.5 12 18.5c1.6 0 3-.3 4.3-.8"/><path d="M10.6 10.6a2.5 2.5 0 0 0 3.5 3.5"/><path d="M3 3l18 18"/></svg>',
  chevronRight: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 18 6-6-6-6"/></svg>',
  sync:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 0 0-15.5-6.3L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 15.5 6.3L21 16"/><path d="M16 16h5v5"/></svg>',
  fullscreen:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3H5a2 2 0 0 0-2 2v3M21 8V5a2 2 0 0 0-2-2h-3M3 16v3a2 2 0 0 0 2 2h3M16 21h3a2 2 0 0 0 2-2v-3"/></svg>',
  x:       '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18M6 6l12 12"/></svg>',
  trash:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2m2 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M10 11v6M14 11v6"/></svg>',
  arrowDown:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12l7 7 7-7"/></svg>',
  download:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>',
  more:    '<svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/></svg>',
  file:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>',
  link:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.1.1l2-2a5 5 0 0 0-7.1-7.1l-1.1 1.1"/><path d="M14 11a5 5 0 0 0-7.1-.1l-2 2A5 5 0 0 0 12 20l1.1-1.1"/><path d="m15 3 6 0 0 6"/><path d="m21 3-7 7"/></svg>',
  // 图片适配模式图标（四角向内箭头，示意“适配到框内”）
  panelTop: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><line x1="3" y1="9" x2="21" y2="9"/></svg>',
  panelBottom: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><line x1="3" y1="15" x2="21" y2="15"/></svg>',
  panelLeft: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><line x1="9" y1="3" x2="9" y2="21"/></svg>',
  slider: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><line x1="3" y1="12" x2="21" y2="12"/><circle cx="12" cy="12" r="3"/></svg>',
  fit:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3H5a2 2 0 0 0-2 2v4M15 3h4a2 2 0 0 1 2 2v4M21 15v4a2 2 0 0 1-2 2h-4M3 15v4a2 2 0 0 0 2 2h4M8 8l3 3M16 8l-3 3M8 16l3-3M16 16l-3-3"/></svg>',
  // 护眼滤镜图标（灯泡/暖光）
  eyecare: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.6.6 1 1.3 1 2.1V16h6v-.4c0-.8.4-1.5 1-2.1A6 6 0 0 0 12 3z"/></svg>',
  // 调色板图标（外观设置入口）
  palette: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="13.5" cy="6.5" r="1.5"/><circle cx="17.5" cy="10.5" r="1.5"/><circle cx="8.5" cy="7.5" r="1.5"/><circle cx="6.5" cy="12.5" r="1.5"/><path d="M12 2a10 10 0 0 0 0 20 2.5 2.5 0 0 0 2.5-2.5c0-.6-.2-1.2-.6-1.6-.4-.5-.6-1-.6-1.6a2.5 2.5 0 0 1 2.5-2.5H18a4 4 0 0 0 4-4c0-4.5-4.5-8-10-8z"/></svg>',
  insertPage: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><line x1="12" y1="18" x2="12" y2="12"/><line x1="9" y1="15" x2="15" y2="15"/></svg>',
  plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>',
  columns: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M15 4v16"/></svg>',
  keyboard: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M6 13h.01M10 13h.01M14 13h.01M18 13h.01M7 16h10"/></svg>',
  database: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/></svg>',
  singlePage: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="3" width="12" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/></svg>',
  doublePage: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="M12 4v16M5 9h4M15 9h4M5 13h4M15 13h4"/></svg>',
  scrollPages: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 2h12v5H6zM6 17h12v5H6zM12 9v6m-3-3 3 3 3-3"/></svg>',
  reset: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10a9 9 0 1 1 2 8M3 4v6h6"/></svg>',
  history: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  settings: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.6V21h-4v-.1a1.7 1.7 0 0 0-1-1.6 1.7 1.7 0 0 0-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 0 0 .3-1.9A1.7 1.7 0 0 0 3 14H3v-4h.1a1.7 1.7 0 0 0 1.6-1 1.7 1.7 0 0 0-.3-1.9L4.2 7 7 4.2l.1.1A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.6V3h4v.1a1.7 1.7 0 0 0 1 1.6 1.7 1.7 0 0 0 1.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 0 0-.3 1.9 1.7 1.7 0 0 0 1.6 1h.1v4H21a1.7 1.7 0 0 0-1.6 1z"/></svg>',
  qrcode: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1.2"/><rect x="14" y="3" width="7" height="7" rx="1.2"/><rect x="3" y="14" width="7" height="7" rx="1.2"/><path d="M6.5 6.5h.01M17.5 6.5h.01M6.5 17.5h.01M14 14h3v3M21 14v.01M14 21h.01M17.5 21H21v-3.5M17 17.5h.5"/></svg>',
  info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>',
  power: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v8"/><path d="M6.6 6.6a8 8 0 1 0 10.8 0"/></svg>',
  externalLink: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
  globe: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M3.6 9h16.8M3.6 15h16.8"/><path d="M12 3a13.5 13.5 0 0 0 0 18M12 3a13.5 13.5 0 0 1 0 18"/></svg>',
  crop: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 2v14a2 2 0 0 0 2 2h14"/><path d="M18 22V8a2 2 0 0 0-2-2H2"/></svg>',
  remote: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="2.5" width="10" height="19" rx="3"/><circle cx="12" cy="8.5" r="1.5"/><path d="M10 14h4M10 17h4"/></svg>',
};
function icon(name) { return ICONS[name] || ''; }

/* 按文件名扩展名判断是否图片，用于选文件图标（图片→images，其它→file）。 */
var IMAGE_EXTS = ['jpg','jpeg','png','gif','webp','bmp','avif','jfif','tiff','svg'];
function isImageName(name) {
  var m = /\.([a-z0-9]+)$/i.exec(String(name || ''));
  return !!m && IMAGE_EXTS.indexOf(m[1].toLowerCase()) !== -1;
}
window.isImageName = isImageName;
window.icon = icon;

/* ---------- 浏览器偏好：统一 key、默认值与类型转换 ---------- */
var JMV_PREF_DEFS = {
  language: { key: 'jmv-lang', type: 'enum', values: ['zh', 'en'], fallback: 'zh' },
  theme: { key: 'jmv-theme', type: 'enum', values: ['light', 'dark'], fallback: '' },
  brand: { key: 'jmv-brand', type: 'string', fallback: '' },
  background: { key: 'jmv-bg', type: 'string', fallback: '' },
  backgroundOpacity: { key: 'jmv-bg-opacity', type: 'number', min: 0, max: 100, fallback: 0 },
  sidebarCollapsed: { key: 'jmv-sidebar-collapsed', type: 'bool', fallback: false },
  sidebarWidth: { key: 'jmv-sidebar-w', type: 'number', min: 180, max: 420, fallback: 244 },
  restoreLastDirectory: { key: 'jmv-restore-directory', type: 'bool', fallback: true },
  browserView: { key: 'jmv-view', type: 'enum', values: ['list', 'grid', 'column'], fallback: 'list' },
  browserOperations: { key: 'jmv-browser-operations', type: 'bool', fallback: true },
  confirmRecycle: { key: 'jmv-confirm-recycle', type: 'bool', fallback: false },
  readerMode: { key: 'jmv-reader-mode', type: 'enum', values: ['scroll', 'single', 'double', 'double_paged'], fallback: 'scroll' },
  readingDirection: { key: 'jmv-reading-direction', type: 'enum', values: ['ltr', 'rtl'], fallback: 'ltr' },
  doubleWidthScale: { key: 'jmv-double-width-scale', type: 'number', min: 50, max: 100, fallback: 98 },
  doublePagedScale: { key: 'jmv-double-paged-scale', type: 'number', min: 50, max: 100, fallback: 100 },
  autoTrimMargin: { key: 'jmv-auto-trim', type: 'bool', fallback: false },
  preloadCount: { key: 'jmv-preload-count', type: 'enum', values: ['auto', '2', '4', '6', '10', '20'], fallback: 'auto' },
  btPagerMode: { key: 'jmv-bt-pager-mode', type: 'bool', fallback: false },
  btPagerReverse: { key: 'jmv-bt-pager-reverse', type: 'bool', fallback: false },
  singleFit: { key: 'jmv-single-fit', type: 'enum', values: ['contain', 'custom'], fallback: 'contain' },
  imageSize: { key: 'jmv-img-custom-size', type: 'number', min: 300, max: 1600, fallback: 800 },
  scrollFit: { key: 'jmv-scroll-fit', type: 'enum', values: ['window', 'custom'], fallback: 'window' },
  scrollImageSize: { key: 'jmv-scroll-image-size', type: 'number', min: 300, max: 1600, fallback: 800 },
  eyeCare: { key: 'jmv-eyecare', type: 'bool', fallback: false },
  headerHidden: { key: 'jmv-head-hidden', type: 'bool', fallback: true },
  progressHidden: { key: 'jmv-prog-hidden', type: 'bool', fallback: false },
  autoNext: { key: 'jmv-auto-next', type: 'bool', fallback: false },
  chatNickname: { key: 'jm_chat_nickname', type: 'string', fallback: '' }
};

function normalizeNumberPreference(def, value) {
  var numberValue = parseInt(value, 10);
  if (isNaN(numberValue)) return def.fallback;
  return Math.max(def.min, Math.min(def.max, numberValue));
}

function parsePreference(def, raw) {
  if (raw == null || raw === '') return def.fallback;
  if (def.type === 'bool') return raw === '1' || raw === 'true';
  if (def.type === 'number') return normalizeNumberPreference(def, raw);
  if (def.type === 'enum') return def.values.indexOf(raw) >= 0 ? raw : def.fallback;
  return String(raw);
}

function serializePreference(def, value) {
  if (def.type === 'bool') return value ? '1' : '0';
  if (def.type === 'number') return String(normalizeNumberPreference(def, value));
  if (def.type === 'enum') return def.values.indexOf(value) >= 0 ? value : def.fallback;
  return String(value == null ? '' : value);
}

function formatDoubleWidthScale(value) {
  var percentage = parseInt(value, 10);
  if (isNaN(percentage)) percentage = 98;
  return Math.max(50, Math.min(100, percentage)) + '%';
}
window.formatDoubleWidthScale = formatDoubleWidthScale;

var JmvPrefs = {
  definitions: JMV_PREF_DEFS,
  get: function(name) {
    var def = JMV_PREF_DEFS[name];
    if (!def) return null;
    try { return parsePreference(def, localStorage.getItem(def.key)); }
    catch (e) { return def.fallback; }
  },
  set: function(name, value) {
    var def = JMV_PREF_DEFS[name];
    if (!def) return null;
    var serialized = serializePreference(def, value);
    try {
      if (serialized === '' && def.fallback === '') localStorage.removeItem(def.key);
      else localStorage.setItem(def.key, serialized);
    } catch (e) {}
    var parsed = parsePreference(def, serialized);
    window.dispatchEvent(new CustomEvent('jmv:preference-change', { detail: { name: name, value: parsed } }));
    return parsed;
  },
  remove: function(name) {
    var def = JMV_PREF_DEFS[name];
    if (!def) return;
    try { localStorage.removeItem(def.key); } catch (e) {}
    window.dispatchEvent(new CustomEvent('jmv:preference-change', { detail: { name: name, value: def.fallback } }));
  },
  resetPreferences: function() {
    Object.keys(JMV_PREF_DEFS).forEach(function(name) { JmvPrefs.remove(name); });
  },
  countPrefix: function(prefix) {
    var count = 0;
    try {
      for (var i = 0; i < localStorage.length; i++) {
        if ((localStorage.key(i) || '').indexOf(prefix) === 0) count++;
      }
    } catch (e) {}
    return count;
  },
  clearPrefix: function(prefix) {
    var keys = [];
    try {
      for (var i = 0; i < localStorage.length; i++) {
        var key = localStorage.key(i) || '';
        if (key.indexOf(prefix) === 0) keys.push(key);
      }
      keys.forEach(function(key) { localStorage.removeItem(key); });
    } catch (e) {}
    return keys.length;
  }
};
window.JmvPrefs = JmvPrefs;
// 旧版本两种模式共用宽度；首次升级复制到下拉设置，之后独立保存。
(function migrateScrollSizing() {
  try {
    if (localStorage.getItem('jmv-reader-sizing-version') === '1') return;
    var legacy = localStorage.getItem(JMV_PREF_DEFS.imageSize.key);
    if (legacy != null && localStorage.getItem(JMV_PREF_DEFS.scrollImageSize.key) == null) {
      JmvPrefs.set('scrollImageSize', legacy);
      if (localStorage.getItem(JMV_PREF_DEFS.scrollFit.key) == null) JmvPrefs.set('scrollFit', 'custom');
    }
    localStorage.setItem('jmv-reader-sizing-version', '1');
  } catch (e) {}
})();


window.JMV_READER_SHORTCUTS = [
  { keys: ['←'], label: '单页 / 下拉：上一页；双页：上一组（日漫模式为下一组）' },
  { keys: ['→'], label: '单页 / 下拉：下一页；双页：下一组（日漫模式为上一组）' },
  { keys: ['点击左右侧'], label: '单页：翻页；双页下拉 / 双页翻页：按阅读方向切换上 / 下一组' },
  { keys: ['滚轮 / 滑动'], label: '双页翻页：直接切换上一对 / 下一对跨页' },
  { keys: ['PageUp'], label: '单页 / 双页翻页：上一页/组；下拉：上一页；双页下拉：向上滚动' },
  { keys: ['PageDown', 'Space'], label: '单页 / 双页翻页：下一页/组；下拉：下一页；双页下拉：向下滚动' },
  { keys: ['Home', 'End'], label: '单页 / 双页翻页 / 下拉：第一 / 最后一页；双页下拉：页首 / 页尾' },
  { keys: ['G'], label: '跳转页码' },
  { keys: ['T', 'I'], label: '打开缩略图画板（拖拽调序 / 插页管理）' },
  { keys: ['B'], label: '打开漫画信息面板' },
  { keys: ['M'], label: '切换下拉 / 单页 / 双页下拉 / 双页翻页' },
  { keys: ['D'], label: '双页：切换从左向右(1 2) / 从右向左(2 1)' },
  { keys: ['F'], label: '切换全屏' },
  { keys: ['H'], label: '展开 / 固定阅读工具栏' },
  { keys: ['右键图片', '长按图片'], label: '打开图片操作面板（收藏 / 旋转 / 双页插页）' },
  { keys: ['?'], label: '快捷键帮助' },
  { keys: ['Esc'], label: '关闭当前浮层' }
];

function prefersReducedMotion() {
  return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
}
window.jmvPrefersReducedMotion = prefersReducedMotion;

function syncThemeToggleControls(theme) {
  var isDark = theme === 'dark';
  var tip = isDark ? '切换到浅色模式' : '切换到深色模式';
  if (window.JmvI18n && window.JmvI18n.getLang() === 'en') {
    tip = window.JmvI18n.t(tip);
  }
  document.querySelectorAll('.theme-toggle').forEach(function(toggle) {
    if (toggle.getAttribute('role') === 'switch' || toggle.tagName === 'BUTTON') {
      toggle.setAttribute('aria-checked', isDark ? 'true' : 'false');
      toggle.setAttribute('title', tip);
    }
    var knob = toggle.querySelector('.knob');
    if (knob) knob.innerHTML = isDark ? icon('moon') : icon('sun');
  });
  document.querySelectorAll('.sidebar-theme-ico').forEach(function(ico) {
    ico.innerHTML = isDark ? icon('moon') : icon('sun');
  });
  if (window.JmvI18n && typeof window.JmvI18n.mountQuickSwitchers === 'function') {
    window.JmvI18n.mountQuickSwitchers();
  }
}
window.syncThemeToggleControls = syncThemeToggleControls;

/* ---------- 主题：初始化 + 切换 + 记忆 + 跟随系统变化 ---------- */
(function initTheme() {
  var saved = null;
  try { saved = localStorage.getItem('jmv-theme'); } catch (e) {}
  var mql = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  var theme = (saved === 'dark' || saved === 'light') ? saved : ((mql && mql.matches) ? 'dark' : 'light');
  document.documentElement.setAttribute('data-theme', theme);
  if (mql) {
    var onSystemChange = function(e) {
      var explicit = null;
      try { explicit = localStorage.getItem('jmv-theme'); } catch (err) {}
      if (explicit === 'dark' || explicit === 'light') return;
      var next = e.matches ? 'dark' : 'light';
      document.documentElement.setAttribute('data-theme', next);
      syncThemeToggleControls(next);
    };
    if (mql.addEventListener) mql.addEventListener('change', onSystemChange);
    else if (mql.addListener) mql.addListener(onSystemChange);
  }
})();

function applyThemeToggle() {
  var cur = document.documentElement.getAttribute('data-theme');
  var next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  JmvPrefs.set('theme', next);
  syncThemeToggleControls(next);
}
function toggleTheme(control) {
  if (control && window.runSettingsUpdate) {
    return window.runSettingsUpdate(control, applyThemeToggle, { keepFocus: true });
  }
  return applyThemeToggle();
}
window.toggleTheme = toggleTheme;

/* ============================================================
   自定义外观：主题色 + 背景图 + 背景透明度
   全部记 localStorage，进入时恢复。applyAppearance() 幂等，
   在脚本加载时先跑一次（尽早应用，避免闪烁），renderShell 里再跑一次兜底。
   ============================================================ */
var APPEARANCE_DEFAULT_BRAND = '#5b5bd6';

/* #rrggbb → {r,g,b}。非法输入返回 null。 */
function hexToRgb(hex) {
  var m = /^#?([0-9a-f]{6})$/i.exec(String(hex || '').trim());
  if (!m) return null;
  var n = parseInt(m[1], 16);
  return { r: (n >> 16) & 255, g: (n >> 8) & 255, b: n & 255 };
}

/* 把颜色按比例往黑色靠（factor 0~1，0.14≈稍暗），用于 --brand-hover。 */
function darken(hex, factor) {
  var c = hexToRgb(hex); if (!c) return hex;
  var f = 1 - factor;
  var to = function (v) { return Math.max(0, Math.min(255, Math.round(v * f))); };
  return '#' + [to(c.r), to(c.g), to(c.b)].map(function (v) {
    return ('0' + v.toString(16)).slice(-2);
  }).join('');
}

/* 应用主题色：由单一 --brand 派生 hover/soft/ring 一整套变量。 */
function applyBrand(hex) {
  var root = document.documentElement;
  var c = hexToRgb(hex);
  if (!c) return;
  root.style.setProperty('--brand', hex);
  root.style.setProperty('--brand-hover', darken(hex, 0.14));
  root.style.setProperty('--brand-soft', 'rgba(' + c.r + ',' + c.g + ',' + c.b + ',0.12)');
  root.style.setProperty('--brand-ring', 'rgba(' + c.r + ',' + c.g + ',' + c.b + ',0.30)');
}

/* 清除自定义主题色，回落到 CSS 里定义的默认（含深/浅两套）。 */
function clearBrand() {
  var root = document.documentElement;
  ['--brand', '--brand-hover', '--brand-soft', '--brand-ring'].forEach(function (v) {
    root.style.removeProperty(v);
  });
}

/* 保证背景遮罩层存在（body 直挂一个固定定位的淡化层）。 */
function ensureBgMask() {
  var mask = document.getElementById('appBgMask');
  if (!mask) {
    mask = document.createElement('div');
    mask.id = 'appBgMask';
    document.body.appendChild(mask);
  }
  return mask;
}

/* 应用背景图 url（空则清除）。遮罩层随之显隐。 */
function applyBgImage(url) {
  var mask = ensureBgMask();
  if (url) {
    document.body.classList.add('has-bg');
    document.body.style.backgroundImage = "url('" + url + "')";
  } else {
    document.body.classList.remove('has-bg');
    document.body.style.backgroundImage = '';
    mask.style.opacity = '0';
  }
}

/* 应用背景遮罩透明度（0~100，越大背景越淡）。无背景图时无视觉效果。 */
function applyBgOpacity(pct) {
  var mask = ensureBgMask();
  var v = Math.max(0, Math.min(100, parseInt(pct, 10) || 0));
  mask.style.opacity = document.body.classList.contains('has-bg') ? (v / 100) : '0';
}

/* 从 localStorage 恢复并应用全部外观偏好。幂等。 */
function applyAppearance() {
  try {
    var brand = localStorage.getItem('jmv-brand');
    if (brand) applyBrand(brand);
    var bg = localStorage.getItem('jmv-bg');
    if (bg) applyBgImage(bg);
    var op = localStorage.getItem('jmv-bg-opacity');
    applyBgOpacity(op == null ? 0 : op);
  } catch (e) {}
}
window.applyAppearance = applyAppearance;
// 尽早应用（body 此时可能还没 ready，用 DOMContentLoaded 兜底）
if (document.body) applyAppearance();
else document.addEventListener('DOMContentLoaded', applyAppearance);

/* ---------- 外观设置面板（居中 modal，随深浅主题） ---------- */
var APPEARANCE_SWATCHES = ['#5b5bd6', '#e5484d', '#f5a623', '#12a150', '#0ea5e9', '#d6409f', '#8b5cf6', '#111827'];

function openAppearance() {
  var old = document.getElementById('appearanceModal');
  if (old) old.remove();
  var opener = document.activeElement;

  var curBrand = JmvPrefs.get('brand') || APPEARANCE_DEFAULT_BRAND;
  var curOpacity = JmvPrefs.get('backgroundOpacity') || 0;
  var hasBg = !!JmvPrefs.get('background');

  var overlay = document.createElement('div');
  overlay.id = 'appearanceModal';
  overlay.className = 'appearance-overlay';
  overlay.innerHTML =
    '<div class="appearance-modal" role="dialog" aria-modal="true" aria-labelledby="apTitle">' +
      '<div class="appearance-head">' +
        '<span class="appearance-title" id="apTitle">' + icon('palette') + '外观设置</span>' +
        '<button type="button" class="appearance-close" id="apClose" title="关闭" aria-label="关闭">' + icon('x') + '</button>' +
      '</div>' +
      '<div class="appearance-body">' +
        '<section class="appearance-sec">' +
          '<div class="appearance-sec-label">主题色</div>' +
          '<div class="appearance-swatches" id="apSwatches">' +
            APPEARANCE_SWATCHES.map(function (c) {
              return '<button type="button" class="appearance-swatch' + (c.toLowerCase() === curBrand.toLowerCase() ? ' active' : '') + '" data-color="' + c + '" style="background:' + c + '" title="' + c + '" aria-label="主题色 ' + c + '"></button>';
            }).join('') +
          '</div>' +
          '<div class="appearance-row">' +
            '<label class="appearance-color-pick">' +
              '<input type="color" id="apColor" value="' + curBrand + '">' +
              '<span>自定义取色</span>' +
            '</label>' +
            '<button type="button" class="btn btn-ghost btn-sm" id="apBrandReset">恢复默认</button>' +
          '</div>' +
        '</section>' +
        '<section class="appearance-sec">' +
          '<div class="appearance-sec-label">背景图</div>' +
          '<div class="appearance-row">' +
            '<button type="button" class="btn btn-primary btn-sm" id="apUpload">' + icon('upload') + '<span>上传背景图</span></button>' +
            '<button type="button" class="btn btn-ghost btn-sm" id="apClearBg"' + (hasBg ? '' : ' hidden') + '>清除背景</button>' +
          '</div>' +
          '<input type="file" id="apFile" accept="image/*" hidden>' +
        '</section>' +
        '<section class="appearance-sec" id="apOpacitySec"' + (hasBg ? '' : ' hidden') + '>' +
          '<div class="appearance-sec-label">背景淡化 <small id="apOpacityVal">' + curOpacity + '%</small></div>' +
          '<input type="range" id="apOpacity" class="appearance-range" min="0" max="100" value="' + curOpacity + '"' + (hasBg ? '' : ' disabled') + '>' +
          '<div class="appearance-hint">越高背景越淡、内容越清晰。</div>' +
        '</section>' +
      '</div>' +
    '</div>';
  document.body.appendChild(overlay);
  requestAnimationFrame(function () {
    requestAnimationFrame(function () { overlay.classList.add('open'); });
  });

  var closeBtn = overlay.querySelector('#apClose');
  closeBtn.focus({ preventScroll: true });

  var closing = false;
  function onKeydown(e) {
    if (e.key === 'Escape') { e.preventDefault(); close(); }
  }
  document.addEventListener('keydown', onKeydown);
  function close() {
    if (closing) return;
    closing = true;
    document.removeEventListener('keydown', onKeydown);
    overlay.classList.remove('open');
    var delay = prefersReducedMotion() ? 0 : 160;
    setTimeout(function () {
      overlay.remove();
      if (opener && opener.isConnected && opener.focus) opener.focus({ preventScroll: true });
    }, delay);
  }
  overlay.addEventListener('click', function (e) { if (e.target === overlay) close(); });
  closeBtn.addEventListener('click', close);

  var colorInput = overlay.querySelector('#apColor');
  var swatchesHost = overlay.querySelector('#apSwatches');
  function syncActiveSwatch(hex) {
    var target = String(hex || '').toLowerCase();
    swatchesHost.querySelectorAll('.appearance-swatch').forEach(function (btn) {
      btn.classList.toggle('active', String(btn.getAttribute('data-color') || '').toLowerCase() === target);
    });
  }
  function setBrand(hex) {
    applyBrand(hex);
    JmvPrefs.set('brand', hex);
    colorInput.value = hex;
    syncActiveSwatch(hex);
  }
  swatchesHost.addEventListener('click', function (e) {
    var btn = e.target.closest('.appearance-swatch');
    if (btn) setBrand(btn.getAttribute('data-color'));
  });
  colorInput.addEventListener('input', function () { setBrand(colorInput.value); });
  overlay.querySelector('#apBrandReset').addEventListener('click', function () {
    clearBrand();
    JmvPrefs.remove('brand');
    colorInput.value = APPEARANCE_DEFAULT_BRAND;
    syncActiveSwatch(APPEARANCE_DEFAULT_BRAND);
    toast('已恢复默认主题色', 'success');
  });

  var opacity = overlay.querySelector('#apOpacity');
  var opacitySec = overlay.querySelector('#apOpacitySec');
  var opacityVal = overlay.querySelector('#apOpacityVal');
  var clearBgBtn = overlay.querySelector('#apClearBg');
  var uploadBtn = overlay.querySelector('#apUpload');
  var uploadLabel = uploadBtn.querySelector('span');

  function syncBgControls(on) {
    clearBgBtn.hidden = !on;
    opacitySec.hidden = !on;
    opacity.disabled = !on;
  }

  opacity.addEventListener('input', function () {
    opacityVal.textContent = opacity.value + '%';
    applyBgOpacity(opacity.value);
    JmvPrefs.set('backgroundOpacity', opacity.value);
  });

  var fileInput = overlay.querySelector('#apFile');
  uploadBtn.addEventListener('click', function () { fileInput.click(); });
  fileInput.addEventListener('change', function () {
    var f = fileInput.files && fileInput.files[0];
    if (!f) return;
    if (f.type && f.type.indexOf('image/') !== 0) {
      toast('请选择图片文件', 'error');
      fileInput.value = '';
      return;
    }
    var fd = new FormData();
    fd.append('file', f);
    uploadBtn.disabled = true;
    uploadLabel.textContent = '上传中…';
    fetch('/api/upload_bg', { method: 'POST', body: fd })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (res) {
        if (res.ok && res.j && res.j.status === 'ok' && res.j.url) {
          var url = res.j.url;
          applyBgImage(url);
          JmvPrefs.set('background', url);
          syncBgControls(true);
          applyBgOpacity(opacity.value);
          toast('背景图已更新', 'success');
        } else {
          toast((res.j && res.j.error) || '上传失败：请选图片文件', 'error');
        }
      })
      .catch(function () { toast('上传失败，请重试', 'error'); })
      .finally(function () {
        uploadBtn.disabled = false;
        uploadLabel.textContent = '上传背景图';
        fileInput.value = '';
      });
  });

  clearBgBtn.addEventListener('click', function () {
    clearBgBtn.disabled = true;
    clearBgBtn.textContent = '清除中…';
    fetch('/api/background/clear', { method: 'POST' })
      .then(function (r) {
        if (!r.ok) throw new Error('clear failed');
        applyBgImage('');
        JmvPrefs.remove('background');
        syncBgControls(false);
        toast('已清除背景图', 'success');
      })
      .catch(function () {
        toast('清除背景图失败，请重试', 'error');
      })
      .finally(function () {
        clearBgBtn.disabled = false;
        clearBgBtn.textContent = '清除背景';
      });
  });
}
window.openAppearance = openAppearance;

/* ---------- 统一 Toast 通知（支持可选操作按钮与悬停暂停） ---------- */
function toast(msg, type, options) {
  var kind = type || 'default';
  var opts = (options && typeof options === 'object') ? options : {};
  var host = opts.host || document.getElementById('toastHost');
  if (!host) {
    host = document.createElement('div');
    host.id = 'toastHost';
    host.className = 'jmv-toast-host';
    host.setAttribute('aria-live', 'polite');
    host.setAttribute('aria-atomic', 'false');
    document.body.appendChild(host);
  }
  while (host.children.length >= 4) {
    host.firstElementChild.remove();
  }
  var el = document.createElement('div');
  el.className = 'jmv-toast';
  el.setAttribute('data-type', kind);
  el.setAttribute('role', kind === 'error' ? 'alert' : 'status');

  var ico = document.createElement('span');
  ico.className = 'jmv-toast-icon';
  ico.setAttribute('aria-hidden', 'true');
  ico.innerHTML = (kind === 'error' || kind === 'warning') ? icon('alert') : icon('check');
  el.appendChild(ico);

  var text = document.createElement('span');
  text.className = 'jmv-toast-msg';
  var rawMsg = String(msg == null ? '' : msg);
  text.textContent = (window.JmvI18n && window.JmvI18n.getLang() === 'en') ? window.JmvI18n.t(rawMsg) : rawMsg;
  el.appendChild(text);

  var dismissed = false;
  var timer = null;
  var duration = typeof opts.duration === 'number'
    ? opts.duration
    : (opts.actionLabel ? 5000 : (kind === 'error' ? 4200 : 2800));
  var remaining = duration;
  var startedAt = Date.now();

  function dismiss() {
    if (dismissed) return;
    dismissed = true;
    if (timer) { clearTimeout(timer); timer = null; }
    el.classList.remove('is-visible');
    el.classList.add('is-leaving');
    setTimeout(function () { el.remove(); }, prefersReducedMotion() ? 0 : 160);
  }

  function schedule() {
    if (dismissed || remaining <= 0) return;
    startedAt = Date.now();
    timer = setTimeout(dismiss, remaining);
  }
  function pause() {
    if (!timer) return;
    clearTimeout(timer);
    timer = null;
    remaining = Math.max(800, remaining - (Date.now() - startedAt));
  }

  if (opts.actionLabel && typeof opts.onAction === 'function') {
    var actionBtn = document.createElement('button');
    actionBtn.type = 'button';
    actionBtn.className = 'jmv-toast-action';
    actionBtn.textContent = (window.JmvI18n && window.JmvI18n.getLang() === 'en') ? window.JmvI18n.t(opts.actionLabel) : opts.actionLabel;
    actionBtn.addEventListener('click', function (e) {
      e.stopPropagation();
      dismiss();
      opts.onAction();
    });
    el.appendChild(actionBtn);
  }

  var closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'jmv-toast-close';
  closeBtn.setAttribute('aria-label', '关闭通知');
  closeBtn.innerHTML = icon('x');
  closeBtn.addEventListener('click', function (e) {
    e.stopPropagation();
    dismiss();
  });
  el.appendChild(closeBtn);

  el.addEventListener('mouseenter', pause);
  el.addEventListener('mouseleave', schedule);
  el.addEventListener('focusin', pause);
  el.addEventListener('focusout', schedule);
  el.addEventListener('click', function (e) {
    if (!e.target.closest('button')) dismiss();
  });

  host.appendChild(el);
  requestAnimationFrame(function () {
    requestAnimationFrame(function () {
      if (!dismissed) el.classList.add('is-visible');
    });
  });
  schedule();
  return dismiss;
}
window.toast = toast;

/* ---------- 统一站内确认 / 输入弹窗（原生 <dialog>.showModal 隔离背景与焦点） ---------- */
var JmvModal = (function () {
  function openBase(options) {
    var opts = options || {};
    var opener = (opts.opener && opts.opener.isConnected) ? opts.opener : document.activeElement;
    var overlay = document.createElement('dialog');
    overlay.className = 'jmv-dialog-overlay';
    var card = document.createElement('div');
    card.className = 'jmv-dialog-card' + (opts.danger ? ' is-danger' : '');

    var head = document.createElement('div');
    head.className = 'jmv-dialog-head';
    if (opts.icon) {
      var ico = document.createElement('div');
      ico.className = 'jmv-dialog-icon';
      ico.setAttribute('aria-hidden', 'true');
      ico.innerHTML = icon(opts.icon);
      head.appendChild(ico);
    }
    var titles = document.createElement('div');
    titles.style.minWidth = '0';
    var titleEl = document.createElement('h3');
    titleEl.className = 'jmv-dialog-title';
    titleEl.textContent = opts.title || '';
    titles.appendChild(titleEl);
    if (opts.description) {
      var descEl = document.createElement('p');
      descEl.className = 'jmv-dialog-desc';
      descEl.textContent = opts.description;
      titles.appendChild(descEl);
    }
    head.appendChild(titles);
    card.appendChild(head);

    if (opts.warning) {
      var warnEl = document.createElement('div');
      warnEl.className = 'jmv-dialog-warn';
      warnEl.textContent = opts.warning;
      card.appendChild(warnEl);
    }

    var inputEl = null;
    if (opts.input) {
      inputEl = document.createElement('input');
      inputEl.type = 'text';
      inputEl.name = 'dialog-input';
      inputEl.className = 'input';
      inputEl.value = opts.defaultValue || '';
      if (opts.placeholder) inputEl.placeholder = opts.placeholder;
      inputEl.setAttribute('aria-label', opts.inputLabel || opts.title || '输入内容');
      card.appendChild(inputEl);
    }

    var errorEl = document.createElement('div');
    errorEl.className = 'jmv-dialog-error';
    errorEl.hidden = true;
    card.appendChild(errorEl);

    var actions = document.createElement('div');
    actions.className = 'jmv-dialog-actions';
    var cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'btn btn-outline';
    cancelBtn.textContent = opts.cancelText || '取消';
    var confirmBtn = document.createElement('button');
    confirmBtn.type = 'button';
    confirmBtn.className = 'btn ' + (opts.danger ? 'btn-danger' : 'btn-primary');
    confirmBtn.textContent = opts.confirmText || '确定';
    actions.appendChild(cancelBtn);
    actions.appendChild(confirmBtn);
    card.appendChild(actions);

    overlay.appendChild(card);
    document.body.appendChild(overlay);
    if (typeof overlay.showModal === 'function') {
      overlay.showModal();
    }
    requestAnimationFrame(function () {
      requestAnimationFrame(function () { overlay.classList.add('open'); });
    });

    if (inputEl) {
      inputEl.focus({ preventScroll: true });
      var val = inputEl.value;
      if (opts.selectStem && val) {
        var dot = val.lastIndexOf('.');
        if (dot > 0) inputEl.setSelectionRange(0, dot);
        else inputEl.select();
      } else {
        inputEl.select();
      }
    } else {
      (opts.danger ? cancelBtn : confirmBtn).focus({ preventScroll: true });
    }

    return new Promise(function (resolve) {
      var closed = false;
      var busy = false;
      function restoreFocus() {
        var target = (opts.opener && opts.opener.isConnected) ? opts.opener : opener;
        if (target && target.isConnected && target.focus) {
          var rect = target.getBoundingClientRect ? target.getBoundingClientRect() : null;
          if (!rect || (rect.width > 0 && rect.height > 0)) target.focus({ preventScroll: true });
        }
      }
      function finish(result) {
        if (closed) return;
        closed = true;
        overlay.classList.remove('open');
        setTimeout(function () {
          if (typeof overlay.close === 'function' && overlay.open) {
            try { overlay.close(); } catch (err) {}
          }
          overlay.remove();
          restoreFocus();
          resolve(result);
        }, prefersReducedMotion() ? 0 : 160);
      }
      function setError(message) {
        if (message) {
          errorEl.textContent = message;
          errorEl.hidden = false;
        } else {
          errorEl.textContent = '';
          errorEl.hidden = true;
        }
      }
      function setBusy(on, label) {
        busy = on;
        cancelBtn.disabled = on;
        confirmBtn.disabled = on;
        if (inputEl) inputEl.disabled = on;
        confirmBtn.textContent = on ? (label || opts.busyText || '处理中…') : (opts.confirmText || '确定');
      }
      function submit() {
        if (busy || closed) return;
        setError('');
        var value = inputEl ? inputEl.value.trim() : true;
        if (inputEl && opts.validate) {
          var invalid = opts.validate(value);
          if (invalid) {
            setError(invalid);
            inputEl.focus({ preventScroll: true });
            return;
          }
        }
        if (typeof opts.onConfirm === 'function') {
          setBusy(true);
          Promise.resolve()
            .then(function () { return opts.onConfirm(value); })
            .then(function (ok) {
              if (ok === false) { setBusy(false); return; }
              finish(value);
            })
            .catch(function (err) {
              setBusy(false);
              setError((err && err.message) || '操作失败，请重试');
              if (inputEl) inputEl.focus({ preventScroll: true });
            });
          return;
        }
        finish(value);
      }
      overlay.addEventListener('cancel', function (e) {
        e.preventDefault();
        if (!busy) finish(inputEl ? null : false);
      });
      overlay.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' && inputEl && document.activeElement === inputEl && !e.isComposing && e.keyCode !== 229) {
          e.preventDefault();
          submit();
        }
      });
      cancelBtn.addEventListener('click', function () { if (!busy) finish(inputEl ? null : false); });
      confirmBtn.addEventListener('click', submit);
      overlay.addEventListener('click', function (e) {
        if (e.target === overlay && !busy) finish(inputEl ? null : false);
      });
    });
  }
  return {
    confirm: function (options) { return openBase(Object.assign({ icon: 'alert', input: false }, options)); },
    prompt: function (options) { return openBase(Object.assign({ icon: 'folder', input: true }, options)); }
  };
})();
window.JmvModal = JmvModal;

/* ---------- 在系统文件管理器中打开路径（文件列表 / 看本页共用） ---------- */
function openDir(file, reveal) {
  file = decodeURIComponent(file);
  var qs = (reveal === false) ? '?reveal=0' : '';
  fetch(`/open/${encodeURIComponent(file)}${qs}`)
    .then(function (resp) {
      return resp.json().catch(function () { return {}; }).then(function (data) {
        return { ok: resp.ok, data: data };
      });
    })
    .then(function (result) {
      if (result.ok && result.data && result.data.status === 'ok') {
        if (window.toast) toast('已在系统文件管理器中打开', 'success');
        return;
      }
      var msg = (result.data && result.data.error) || '无法打开该位置';
      if (window.toast) toast(msg, 'error');
    })
    .catch(function () {
      if (window.toast) toast('打开失败，请重试', 'error');
    });
}
window.openDir = openDir;

/* ---------- 首次使用引导：版本化、每个浏览器只自动展示一次 ---------- */
function showJmvOnboarding(force) {
  var key = 'jmv-onboarding-settings-v1';
  try { if (!force && localStorage.getItem(key) === '1') return; } catch (e) {}
  var old = document.getElementById('jmvOnboarding');
  if (old) old.remove();
  var opener = document.activeElement;
  var overlay = document.createElement('div');
  overlay.id = 'jmvOnboarding';
  overlay.className = 'onboarding-overlay';
  overlay.innerHTML = `
    <div class="onboarding-card" role="dialog" aria-modal="true" aria-labelledby="onboardingTitle">
      <button type="button" class="onboarding-close" data-action="start" title="关闭" aria-label="关闭">${icon('x')}</button>
      <div class="onboarding-kicker">快速上手</div>
      <h2 id="onboardingTitle">打开第一本漫画</h2>
      <div class="onboarding-steps">
        <div><span>01</span><b>挑一本</b><p>找到装有图片的文件夹，点「看本」。</p></div>
        <div><span>02</span><b>换个读法</b><p>向下滑动阅读。展开右侧工具栏，在「阅读方式」里选单页或双页。</p></div>
        <div><span>03</span><b>收藏喜欢的画面</b><p>长按图片，点「收藏图片」。回到文件浏览，从「收藏」里打开「收藏图片」。</p></div>
      </div>
      <div class="onboarding-actions">
        <button type="button" class="btn btn-outline" data-action="settings">去设置</button>
        <button type="button" class="btn btn-primary" data-action="start">开始使用</button>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  requestAnimationFrame(function() {
    requestAnimationFrame(function() { overlay.classList.add('show'); });
  });
  var firstButton = overlay.querySelector('.onboarding-actions [data-action="start"]');
  if (firstButton) firstButton.focus({ preventScroll: true });
  var closing = false;
  function complete(destination) {
    if (closing) return;
    closing = true;
    try { localStorage.setItem(key, '1'); } catch (e) {}
    overlay.classList.remove('show');
    setTimeout(function() {
      overlay.remove();
      if (destination) {
        window.location.href = destination;
      } else if (opener && opener.isConnected && opener.focus) {
        opener.focus({ preventScroll: true });
      }
    }, prefersReducedMotion() ? 0 : 160);
  }
  overlay.addEventListener('click', function(event) {
    if (event.target === overlay) { complete(''); return; }
    var action = event.target.closest('[data-action]');
    if (!action) return;
    complete(action.dataset.action === 'settings' ? '/settings' : '');
  });
  overlay.addEventListener('keydown', function(event) {
    if (event.key === 'Escape') complete('');
    if (event.key !== 'Tab') return;
    var closeButton = overlay.querySelector('.onboarding-close');
    if (event.shiftKey && document.activeElement === closeButton) {
      event.preventDefault();
      firstButton.focus();
    } else if (!event.shiftKey && document.activeElement === firstButton) {
      event.preventDefault();
      closeButton.focus();
    }
  });
}
window.showJmvOnboarding = showJmvOnboarding;

/* ---------- 通用剪贴板复制（支持 HTTP 局域网降级） ---------- */
function copyTextToClipboard(text) {
  var value = String(text == null ? '' : text);
  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function' && window.isSecureContext) {
    return navigator.clipboard.writeText(value).then(function () { return true; }).catch(function () {
      return fallbackCopyText(value);
    });
  }
  return Promise.resolve(fallbackCopyText(value));
}

function fallbackCopyText(value) {
  var area = document.createElement('textarea');
  area.value = value;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.top = '-9999px';
  area.style.left = '-9999px';
  document.body.appendChild(area);
  area.select();
  area.setSelectionRange(0, area.value.length);
  var ok = false;
  try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
  area.remove();
  return !!ok;
}
window.jmvCopyText = copyTextToClipboard;

/* ---------- 复制服务器地址（原位对勾反馈 + HTTP 降级复制） ---------- */
var _copyAddrTimer = null;
function copyAddr(text) {
  var t = text || window.location.origin;
  copyTextToClipboard(t).then(function (ok) {
    if (!ok) {
      toast('复制失败，请手动复制：' + t, 'error');
      return;
    }
    toast('服务器地址已复制', 'success');
    var copyIco = document.getElementById('copyIco');
    var pill = copyIco ? copyIco.closest('.addr-pill') : document.querySelector('.addr-pill');
    if (copyIco) copyIco.innerHTML = icon('check');
    if (pill) pill.classList.add('is-copied');
    if (_copyAddrTimer) clearTimeout(_copyAddrTimer);
    _copyAddrTimer = setTimeout(function () {
      if (copyIco) copyIco.innerHTML = icon('copy');
      if (pill) pill.classList.remove('is-copied');
      _copyAddrTimer = null;
    }, 1500);
  });
}
window.copyAddr = copyAddr;

/* ---------- 系统缩略图的有界重试 ---------- */
(function () {
  var attempts = new WeakMap();
  var timers = new Map();
  var resumeImages = new Set();
  var leaving = false;
  window.JmvRetrySystemThumbnail = function (img) {
    img.hidden = true;
    if (img.parentElement) img.parentElement.classList.add('thumbnail-failed');
    var source = img.getAttribute('src');
    if (!source || leaving || !img.isConnected) return;
    var state = attempts.get(img);
    if (!state) {
      state = { count: 0, timer: null, img: img };
      attempts.set(img, state);
      img.addEventListener('load', function () {
        if (state.timer !== null) {
          clearTimeout(state.timer);
          timers.delete(state.timer);
          state.timer = null;
        }
        img.hidden = false;
        if (img.parentElement) img.parentElement.classList.remove('thumbnail-failed');
      });
    }
    if (state.count >= 2 || state.timer !== null) return;
    state.count += 1;
    state.timer = setTimeout(function () {
      timers.delete(state.timer);
      state.timer = null;
      if (leaving || !img.isConnected || img.getAttribute('src') !== source ||
          !img.parentElement || !img.parentElement.getClientRects().length) return;
      img.removeAttribute('src');
      img.src = source;
    }, state.count * 1000);
    timers.set(state.timer, state);
  };
  window.addEventListener('pagehide', function () {
    leaving = true;
    timers.forEach(function (state, timer) {
      clearTimeout(timer);
      state.timer = null;
      state.count -= 1;
      resumeImages.add(state.img);
    });
    timers.clear();
  });
  window.addEventListener('pageshow', function () {
    leaving = false;
    resumeImages.forEach(function (img) {
      if (img.isConnected && img.parentElement && img.parentElement.getClientRects().length) {
        window.JmvRetrySystemThumbnail(img);
      }
    });
    resumeImages.clear();
  });
})();
