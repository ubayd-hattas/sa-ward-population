// Vercel Web Analytics (decision W23), served from this site's own address once it is deployed. In a
// local build the file does not exist, so nothing is counted.
export const ANALYTICS_SCRIPT = '/_vercel/insights/script.js'

// Runs before the script above. The ward a reader picks sits after the # in the address, so that
// part is cut off before anything is sent.
export const ANALYTICS_SETUP =
  'window.va=window.va||function(){(window.vaq=window.vaq||[]).push(arguments)};' +
  "window.va('beforeSend',function(e){return Object.assign({},e,{url:e.url.split('#')[0]})});"
