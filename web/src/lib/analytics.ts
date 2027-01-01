// Vercel Web Analytics (decision W23), served from this site's own address once it is deployed. In a
// local build the file does not exist, so nothing is counted.
export const ANALYTICS_SCRIPT = '/_vercel/insights/script.js'

// Runs before the script above. The ward a reader picks sits after the # in the address, or in its
// ward= parameter, so both are cut off before anything is sent.
export const ANALYTICS_SETUP =
  'window.va=window.va||function(){(window.vaq=window.vaq||[]).push(arguments)};' +
  "window.va('beforeSend',function(e){var u=new URL(e.url);u.hash='';u.searchParams.delete('ward');" +
  'return Object.assign({},e,{url:u.toString()})});'
