/** The phone status-bar colours for the light and dark looks (the page backgrounds in packages/ui/src/styles.css). */
export const BAR = { light: "#eef1f8", dark: "#050914" };

/** Adds the status-bar colour tag before the page paints, from the light/dark the theme script just chose. It isn't in the
    layout's metadata on purpose: Next would write one per phone setting, and the light/dark picked in the CRM can differ
    from the phone's. PwaRoot keeps it in step when the person switches. */
export const themeColorScript = `(function(){try{var m=document.createElement('meta');m.name='theme-color';m.content=document.documentElement.classList.contains('dark')?'${BAR.dark}':'${BAR.light}';document.head.appendChild(m)}catch(e){}})()`;
