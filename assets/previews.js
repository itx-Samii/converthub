import {el, formatBytes, safeLink} from './ui.js';

const rasterFormats = new Set(['png','jpg','jpeg','gif','webp','avif','bmp']);
const textFormats = new Set(['txt','json','xml','csv','tsv','yaml','yml','md','markdown','html','htm','rtf','fb2','base64','b64','svg']);
const audioFormats = new Set(['wav','mp3','aac','flac','ogg','oga','m4a','opus','aif','aiff','wma']);
const videoFormats = new Set(['mp4','m4v','mov','avi','mkv','webm','mpeg','mpg','flv','wmv','3gp']);
const resultTools = new Set(['archive-contents','preview-pdf','preview-sheet','preview-slides']);
const maxText = 8192;
const maxListing = 120;

function details(label, fill) {
  const body = el('div', {class:'preview-body'});
  const panel = el('details',{class:'file-preview'},el('summary',{},label),body);
  let loaded = false;
  panel.addEventListener('toggle', async () => {
    if (!panel.open || loaded) return;
    loaded = true;
    body.replaceChildren(el('p',{role:'status'},'Loading preview…'));
    try { body.replaceChildren(await fill()); }
    catch (error) {
      body.replaceChildren(el('p',{role:'status',class:'error'},error.message));
      loaded = false;
    }
  });
  return panel;
}

export function preparePreview(source, format) {
  if (rasterFormats.has(format)) {
    return {thumbnail:URL.createObjectURL(source)};
  }
  if (textFormats.has(format)) {
    return {panel:details('Preview source text', async () => {
      const bytes = await source.slice(0,maxText).arrayBuffer();
      const header = new Uint8Array(bytes,0,Math.min(bytes.byteLength,2));
      const encoding = header[0] === 0xff && header[1] === 0xfe ? 'utf-16le' :
        header[0] === 0xfe && header[1] === 0xff ? 'utf-16be' : 'utf-8';
      const text = new TextDecoder(encoding).decode(bytes);
      return el('div',{},el('pre',{},text),source.size > maxText ?
        el('p',{},'Showing the first ' + formatBytes(maxText) + ' of this file.') : null);
    })};
  }
  const kind = audioFormats.has(format) ? 'audio' : videoFormats.has(format) ? 'video' : null;
  if (!kind) return {};
  const mediaUrl = URL.createObjectURL(source);
  return {mediaUrl,panel:details('Preview source ' + kind, async () => {
    const warning = el('p',{role:'status'},'');
    const media = el(kind,{controls:'',preload:'none',src:mediaUrl,'aria-label':'Preview of ' + source.name,
      onerror:() => { warning.textContent = 'Your browser cannot play this format. You can still convert it.'; }});
    return el('div',{},media,warning);
  })};
}

export function releasePreview(preview) {
  if (preview.thumbnail) URL.revokeObjectURL(preview.thumbnail);
  if (preview.mediaUrl) URL.revokeObjectURL(preview.mediaUrl);
}

async function readPreview(url, maxBytes) {
  const response = await fetch(url,{credentials:'same-origin',redirect:'error'});
  if (!response.ok || !response.body) throw new Error('This preview is no longer available.');
  const reader = response.body.getReader();
  const chunks = [];
  let count = 0;
  while (true) {
    const {value,done} = await reader.read();
    if (done) return new Blob(chunks);
    count += value.byteLength;
    if (count > maxBytes) {
      await reader.cancel();
      throw new Error('This result is too large to preview. Use Download to open the complete file.');
    }
    chunks.push(value);
  }
}

function table(headers, rows) {
  return el('div',{class:'table-wrap'},el('table',{},
    el('thead',{},el('tr',{},...headers.map(value => el('th',{scope:'col'},value)))),
    el('tbody',{},...rows.map(row => el('tr',{},...row.map(value => el('td',{dir:'auto'},value)))))));
}

function displayArchive(result) {
  if (!Array.isArray(result)) throw new Error('The archive report has an unexpected format.');
  const rows = result.slice(0,maxListing).map(item => [
    typeof item?.name === 'string' ? item.name.slice(0,500) : '',
    Number.isSafeInteger(item?.size) && item.size >= 0 ? formatBytes(item.size) : 'Unknown'
  ]);
  return result.length ? el('div',{},table(['File','Size'],rows),
    result.length > maxListing ? el('p',{},'Showing the first ' + maxListing + ' entries. Download the report for the complete list.') : null) :
    el('p',{},'This archive has no entries to display.');
}

function displaySheet(result) {
  if (!Array.isArray(result?.columns) || !Array.isArray(result?.rows)) throw new Error('The sheet preview has an unexpected format.');
  const columns = result.columns.slice(0,12).map(item => String(item ?? '').slice(0,300));
  const rows = result.rows.slice(0,12).filter(Array.isArray).map(row =>
    columns.map((_,index) => String(row[index] ?? '').slice(0,300)));
  return el('div',{},el('p',{},'Sheet ' + String(result.sheet ?? '')),
    table(columns,rows),result.truncated ? el('p',{},'This preview shows part of the sheet.') : null);
}

function displaySlides(result) {
  if (!Array.isArray(result?.slides)) throw new Error('The slide preview has an unexpected format.');
  return el('div',{},...result.slides.slice(0,4).map(slide => el('div',{class:'slide-preview'},
    el('strong',{},'Slide ' + String(slide.number)),
    el('pre',{},typeof slide.text === 'string' && slide.text ? slide.text.slice(0,2500) : 'No readable text on this slide.'))),
  result.truncated ? el('p',{},'This preview shows the first few slides.') : null);
}

function dataURL(blob) {
  return new Promise((resolve,reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('The page preview could not be displayed.'));
    reader.readAsDataURL(blob);
  });
}

export function resultPreview(job) {
  const source = safeLink(job.download_url);
  if (!source || !resultTools.has(job.tool)) return null;
  return details(job.tool === 'archive-contents' ? 'Preview archive contents' : 'View result preview', async () => {
    if (job.tool === 'preview-pdf') {
      const bytes = await readPreview(source,3 * 1024 * 1024);
      const image = new Blob([bytes],{type:'image/png'});
      return el('img',{class:'pdf-preview',alt:'First PDF page',src:await dataURL(image)});
    }
    const bytes = await readPreview(source,1024 * 1024);
    const result = JSON.parse(await bytes.text());
    if (job.tool === 'archive-contents') return displayArchive(result);
    return job.tool === 'preview-sheet' ? displaySheet(result) : displaySlides(result);
  });
}
