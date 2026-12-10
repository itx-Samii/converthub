import {api, byId, el, formatBytes, readPreference, safeLink, theme, writePreference} from './ui.js';
import {preparePreview, releasePreview, resultPreview} from './previews.js';

const path = location.pathname.replace(/\/$/, '') || '/';
const slug = path.startsWith('/tools/') ? path.slice('/tools/'.length) : 'convert';
let tools = [];
let current;
let category = '';
let files = [];
let combined = null;
let combinedOutput = '';
let selectedSettings = {};
let maxUpload = 0;
let busy = false;
let searchTerm = '';
let poll;
let accountUser = null;

const active = job => job && ['queued', 'running'].includes(job.status);
const completed = job => job?.status === 'succeeded' && safeLink(job.download_url);
const jobs = () => current?.multiple ? [combined].filter(Boolean) : files.map(file => file.job).filter(Boolean);
const successful = () => jobs().filter(completed);
const shortCategory = {PDF:'PDF',Image:'IMG',Video:'VID',Audio:'AUD',Document:'DOC',Spreadsheet:'SHT',Presentation:'SLD',Archive:'ZIP',eBook:'BOOK',Data:'DATA',OCR:'OCR'};

function notice(message, isError = false) {
  byId('activity').replaceChildren(message ? el('p', {class: isError ? 'error' : ''}, message) : '');
}

function card(tool, compact = false) {
  return el('a', {class:'tool-card', href:'/tools/' + encodeURIComponent(tool.id), 'data-category':tool.category.toLowerCase()},
    el('span', {class:'tool-icon', 'aria-hidden':'true'}, shortCategory[tool.category] || 'FILE'),
    el('span', {}, el('strong', {}, tool.title), compact ? null : el('small', {}, tool.description)),
    el('span', {class:'tool-arrow', 'aria-hidden':'true'}, '↗'));
}

function renderDirectory() {
  const available = tools.filter(tool => tool.id !== 'convert' && tool.id !== current?.id);
  const categories = [...new Set(available.map(tool => tool.category))];
  if (slug !== 'convert') {
    categories.sort((first,second) => Number(second === current?.category) - Number(first === current?.category));
  }
  function chooseCategory(next) {
    category = next;
    renderDirectory();
    byId('filters').querySelector('[aria-pressed="true"]')?.focus();
  }
  byId('filters').replaceChildren(...['', ...categories].map(name =>
    el('button', {type:'button', class:'filter', 'aria-pressed':String(category === name), onclick:() => chooseCategory(name)}, name || 'All tools')));
  const text = searchTerm.trim().toLowerCase();
  const matches = available.filter(tool => (!category || tool.category === category) &&
    [tool.title,tool.description,tool.category,...tool.inputs,...tool.outputs].join(' ').toLowerCase().includes(text));
  const pick = ['merge-pdf','compress-pdf','image-converter','image-convert','pdf-to-image','pdf-to-jpg','images-to-pdf','video-converter','audio-converter','data-convert'];
  const ranked = [...matches].sort((a,b) => Number(pick.includes(b.id)) - Number(pick.includes(a.id)));
  const favoriteIds = readPreference('favorites', []);
  const preferred = ranked.filter(tool => favoriteIds.includes(tool.id));
  const overview = !category && !text && matches.length > 6 && slug === 'convert';
  const popular = overview ? (preferred.length ? preferred : ranked).slice(0,3) : [];
  byId('popular-title').textContent = preferred.length ? 'Favorite tools' : 'Popular tools';
  byId('popular-title').hidden = !popular.length;
  byId('popular-grid').replaceChildren(...popular.map(tool => card(tool,true)));
  byId('all-tools-title').hidden = !popular.length;
  const grouped = !text && !category && matches.length > 0;
  byId('tool-grid').replaceChildren(...(grouped ? categories.flatMap(name => [
    el('h3', {class:'category-heading'}, name),
    ...matches.filter(tool => tool.category === name).map(tool => card(tool))
  ]) : matches.map(tool => card(tool))));
  byId('catalog-status').textContent = matches.length ? '' :
    (text || category ? 'No tools match your search.' : 'No dedicated tools are available.');
}

function initTool(configuration) {
  tools = configuration.tools;
  maxUpload = configuration.max_upload_bytes;
  current = tools.find(tool => tool.id === slug);
  if (!current && slug === 'convert') {
    current = tools.find(tool => tool.id === 'universal');
  }
  const retention = configuration.retention_seconds;
  if (Number.isFinite(retention)) {
    const duration = retention % 3600 === 0 ? retention / 3600 + ' hour' + (retention === 3600 ? '' : 's') : retention % 60 === 0 ? retention / 60 + ' minutes' : retention + ' seconds';
    byId('retention-info').textContent = 'Uploads and results expire after ' + duration + '. Use Delete all files to remove them sooner.';
  }
  if (maxUpload) byId('max-size').textContent = 'Up to ' + formatBytes(maxUpload) + ' per file';
  if (slug !== 'convert') {
    byId('tool-back').hidden = false;
    byId('directory-title').textContent = 'Related file tools';
  }
  if (!current) {
    byId('page-title').textContent = 'Tool unavailable';
    byId('page-intro').textContent = 'Browse the directory for available tools.';
    byId('converter').hidden = true;
    renderDirectory();
    return;
  }
  if (slug !== 'convert') {
    byId('page-title').textContent = current.title;
    byId('page-intro').textContent = current.description;
    byId('converter-label').textContent = current.category + ' tool';
    byId('file-hint').textContent = 'Accepted formats: ' + current.inputs.map(format => format.toUpperCase()).join(', ');
    byId('file-input').accept = current.inputs.map(format => '.' + format).join(',');
    byId('tool-instructions').hidden = false;
    byId('instructions-copy').textContent = current.instructions || 'Choose your files, review the output and settings, then start the conversion.';
    byId('limitations-copy').textContent = current.limitations || '';
    const recent = [current.id, ...readPreference('recent', []).filter(id => id !== current.id)].slice(0,12);
    writePreference('recent', recent);
    api('/api/account').then(result => {
      accountUser = result.user;
      if (accountUser) api('/api/account/preferences', 'PATCH', {recent}).catch(() => {});
    }).catch(() => {});
    const favorite = el('button', {class:'secondary', type:'button', id:'favorite-tool'}, '');
    const update = () => {
      const selected = readPreference('favorites', []).includes(current.id);
      favorite.textContent = selected ? 'Remove from favorites' : 'Save to favorites';
      favorite.setAttribute('aria-pressed', String(selected));
    };
    favorite.addEventListener('click', () => {
      const stored = readPreference('favorites', []);
      const favorites = stored.includes(current.id) ? stored.filter(id => id !== current.id) : [current.id, ...stored];
      writePreference('favorites', favorites);
      if (accountUser) api('/api/account/preferences', 'PATCH', {favorites}).catch(() => {});
      update();
    });
    update();
    byId('tool-instructions').append(favorite);
  }
  combinedOutput = current.outputs[0] || '';
  for (const setting of current.settings || []) {
    if (setting.default != null) selectedSettings[setting.name] = setting.default;
  }
  if (slug !== 'convert' && current.category.toLowerCase() === 'data') mountTextInput();
  byId('choose').disabled = false;
  renderDirectory();
}

function mountTextInput() {
  const text = el('textarea', {rows:4, maxlength:200000, required:true});
  const format = el('select', {}, ...current.inputs.map(value => el('option', {value}, value.toUpperCase())));
  const form = el('form', {},
    el('label', {class:'control'}, 'Text format', format),
    el('label', {class:'control'}, 'Source text', text),
    el('button', {class:'secondary', type:'submit'}, 'Add text to queue'));
  form.addEventListener('submit', async event => {
    event.preventDefault();
    await addFiles([new File([text.value], 'pasted.' + format.value, {type:'text/plain'})]);
  });
  const container = el('details', {class:'text-input'}, el('summary', {}, 'Paste text instead'), form);
  byId('dropzone').after(container);
}

async function addFiles(sources) {
  if (!current || busy) return;
  busy = true;
  const errors = [];
  renderQueue();
  for (const source of sources) {
    if (files.length >= 20) {
      errors.push('The queue can hold up to 20 files.');
      break;
    }
    if (maxUpload && source.size > maxUpload) {
      errors.push(source.name + ' exceeds the upload size limit.');
      continue;
    }
    notice('Validating ' + source.name + '…');
    try {
      const body = new FormData();
      body.append('file', source);
      const uploaded = await api('/api/files', 'POST', body);
      const allowed = slug === 'convert' ? uploaded.outputs : current.inputs.includes(uploaded.format) ? current.outputs : [];
      if (!allowed?.length) {
        await api('/api/files/' + uploaded.id,'DELETE');
        throw new Error('No compatible output is available for this input.');
      }
      files.push({...uploaded, allowed, output:allowed[0], preview:preparePreview(source,uploaded.format), job:null});
    } catch (error) {
      errors.push(source.name + ' — ' + error.message);
    }
  }
  busy = false;
  notice(errors.join(' '), errors.length > 0);
  renderQueue();
}

function setBusy(value) {
  busy = value;
  renderQueue();
}

function optionList(values) {
  return values.map(value => el('option', {value}, value.toUpperCase()));
}

function jobResult(job, assign, prefix = '') {
  if (!job) return null;
  const container = el('div', {class:'file-result', role:'status'});
  if (active(job)) {
    container.append(el('span', {class:'spinner','aria-hidden':'true'}), job.status === 'running' ? 'Processing' : 'Queued',
      el('button', {type:'button', class:'secondary', 'aria-label':'Cancel ' + prefix, onclick:() => jobCommand(job, 'cancel', assign)}, 'Cancel'));
  } else if (completed(job)) {
    container.append('Ready',
      el('a', {class:'secondary', href:safeLink(job.download_url), download:job.filename || ''}, 'Download'),
      el('button', {type:'button', class:'secondary', 'aria-label':'Delete result ' + prefix, onclick:() => jobCommand(job, 'delete', assign)}, 'Delete result'));
    const preview = resultPreview(job);
    if (preview) container.append(preview);
  } else if (job.status === 'failed' || job.status === 'cancelled') {
    container.append(el('span', {class:job.status === 'failed' ? 'error' : ''}, job.error || (job.status === 'failed' ? 'Conversion failed.' : 'Conversion cancelled.')),
      el('button', {type:'button', class:'secondary', 'aria-label':'Retry ' + prefix, onclick:() => jobCommand(job, 'retry', assign)}, 'Retry'),
      el('button', {type:'button', class:'secondary', 'aria-label':'Reset ' + prefix, onclick:() => jobCommand(job, 'delete', assign)}, 'Reset'));
  }
  return container;
}

function renderFile(file, index) {
  const up = el('button', {id:'up-' + index, type:'button', class:'icon-button', disabled:index === 0 || busy || !!combined,
    'aria-label':'Move ' + file.name + ' up', onclick:() => moveFile(index, -1)}, '↑');
  const down = el('button', {id:'down-' + index, type:'button', class:'icon-button', disabled:index === files.length - 1 || busy || !!combined,
    'aria-label':'Move ' + file.name + ' down', onclick:() => moveFile(index, 1)}, '↓');
  const remove = el('button', {type:'button', class:'icon-button', disabled:busy || !!combined,
    'aria-label':'Delete ' + file.name, onclick:() => removeFile(file)}, '×');
  const format = el('select', {'aria-label':'Output format for ' + file.name, disabled:!!file.job || busy,
    onchange:event => { file.output = event.target.value; }}, ...optionList(file.allowed));
  format.value = file.output;
  return el('li', {class:'file-row'},
    file.preview.thumbnail ? el('img', {src:file.preview.thumbnail, alt:''}) : el('span', {class:'file-symbol','aria-hidden':'true'}, file.format),
    el('div', {}, el('strong', {class:'file-name'}, file.name),
      el('span', {class:'file-info'}, file.format.toUpperCase()), el('span', {class:'file-info'}, ' / ' + formatBytes(file.size))),
    el('div', {class:'file-actions'}, current.multiple ? null : format, up, down, remove),
    file.preview.panel || null,
    !current.multiple ? el('div', {id:'result-' + file.id, class:'file-result-slot'}, jobResult(file.job, result => { file.job = result; }, file.name)) : null);
}

function moveFile(index, distance) {
  const destination = index + distance;
  [files[index], files[destination]] = [files[destination], files[index]];
  renderQueue();
  const preferred = byId((distance < 0 ? 'up-' : 'down-') + destination);
  const alternate = byId((distance < 0 ? 'down-' : 'up-') + destination);
  (preferred?.disabled ? alternate : preferred)?.focus();
}

function settingsField(setting) {
  const update = event => {
    const target = event.target;
    selectedSettings[setting.name] = setting.type === 'checkbox' ? target.checked :
      setting.type === 'number' && target.value !== '' ? target.valueAsNumber : target.value;
  };
  const values = {id:'setting-' + setting.name, oninput:update, onchange:update, required:setting.required};
  const control = setting.type === 'select' ?
    el('select', values, ...(setting.options || []).map(value => el('option', {value}, value))) :
    el('input', {...values, type:setting.type, min:setting.min, max:setting.max, step:setting.step, placeholder:setting.placeholder, maxlength:setting.type === 'number' || setting.type === 'checkbox' ? null : 1000, autocomplete:setting.type === 'password' ? 'new-password' : null});
  if (setting.type === 'checkbox') control.checked = selectedSettings[setting.name] === true;
  else if (selectedSettings[setting.name] != null) control.value = selectedSettings[setting.name];
  return el('label', {class:'control'}, setting.label, control);
}

function renderQueue() {
  byId('queue-form').hidden = !files.length;
  byId('choose').disabled = !current || busy || !!combined;
  byId('clear').disabled = busy;
  if (!files.length) return;
  byId('queue-title').textContent = files.length === 1 ? '1 file' : files.length + ' files';
  byId('file-list').replaceChildren(...files.map(renderFile));
  const controls = byId('job-controls');
  const open = controls.querySelector('details')?.open;
  controls.replaceChildren();
  if (current.multiple && current.outputs.length > 1) {
    const select = el('select', {disabled:!!combined || busy, onchange:event => { combinedOutput = event.target.value; }}, ...optionList(current.outputs));
    select.value = combinedOutput;
    controls.append(el('label', {class:'control'}, 'Output format', select));
  }
  if (files.length > 1 && !current.multiple) {
    const unstarted = files.filter(file => !file.job);
    const common = unstarted[0]?.allowed.filter(format => unstarted.every(file => file.allowed.includes(format))) || [];
    if (common.length) {
      const select = el('select', {disabled:busy, onchange:event => {
        if (!event.target.value) return;
        unstarted.forEach(file => { file.output = event.target.value; });
        renderQueue();
        byId('all-format')?.focus();
      }, id:'all-format'}, el('option', {value:''}, 'Choose a format'), ...optionList(common));
      controls.append(el('label', {class:'control'}, 'Apply output to all unstarted files', select));
    }
  }
  if (current.settings?.length) {
    const details = el('details', {}, el('summary', {}, 'Conversion settings'),
      el('div', {class:'settings-fields'}, ...current.settings.map(settingsField)));
    details.open = open ?? current.settings.some(setting => setting.required);
    controls.append(details);
  }
  if (current.multiple) {
    const result = jobResult(combined, job => { combined = job; }, current.title);
    controls.append(el('div', {id:'combined-result'}, result));
  }
  byId('convert-action').disabled = busy || (current.multiple ? !!combined : !files.some(file => !file.job));
  byId('convert-action').textContent = slug === 'convert' ? 'Convert files' : current.title;
  updateDownloadButton();
}

function updateDownloadButton() {
  byId('download-all').hidden = successful().length < 2;
  byId('download-all').disabled = busy;
}

async function removeFile(file) {
  setBusy(true);
  try {
    if (file.job) {
      await api('/api/jobs/' + file.job.id, 'DELETE');
      file.job = null;
    }
    await api('/api/files/' + file.id,'DELETE');
    releasePreview(file.preview);
    files = files.filter(other => other !== file);
    notice('');
  } catch (error) { notice(error.message, true); }
  setBusy(false);
}

async function clearQueue() {
  setBusy(true);
  const problems = [];
  if (combined) {
    try {
      await api('/api/jobs/' + combined.id, 'DELETE');
      combined = null;
    } catch (error) { problems.push(error.message); }
  }
  if (!combined) {
    const remaining = [];
    for (const file of files) {
      try {
        if (file.job) {
          await api('/api/jobs/' + file.job.id, 'DELETE');
          file.job = null;
        }
        await api('/api/files/' + file.id,'DELETE');
        releasePreview(file.preview);
      } catch (error) {
        remaining.push(file);
        problems.push(error.message);
      }
    }
    files = remaining;
  }
  notice(problems.join(' '), !!problems.length);
  setBusy(false);
}

async function createJob(fileIds, output) {
  const settings = Object.fromEntries(Object.entries(selectedSettings).filter(([,value]) => value !== ''));
  return api('/api/jobs', 'POST', {tool:current.id,file_ids:fileIds,output,settings});
}

async function submitQueue(event) {
  event.preventDefault();
  if (busy) return;
  setBusy(true);
  const errors = [];
  if (current.multiple) {
    try { combined = await createJob(files.map(file => file.id), combinedOutput); }
    catch (error) { errors.push(error.message); }
  } else {
    for (const file of files.filter(entry => !entry.job)) {
      try { file.job = await createJob([file.id],file.output); }
      catch (error) { errors.push(file.name + ' — ' + error.message); }
    }
  }
  notice(errors.join(' '), !!errors.length);
  setBusy(false);
  startPolling();
}

async function jobCommand(job, action, assign) {
  if (busy) return;
  setBusy(true);
  try {
    const url = '/api/jobs/' + job.id;
    if (action === 'delete') {
      await api(url, 'DELETE');
      assign(null);
    } else {
      assign(await api(url + '/' + action, 'POST'));
    }
    notice('');
  } catch (error) { notice(error.message, true); }
  setBusy(false);
  startPolling();
}

function startPolling() {
  if (poll || !jobs().some(active)) return;
  poll = setTimeout(refreshJobs, 800);
}

async function refreshJobs() {
  poll = null;
  if (busy) {
    startPolling();
    return;
  }
  const entries = current.multiple ? [{job:combined, name:current.title, slot:'combined-result', set:job => {combined = job;}}] :
    files.map(file => ({job:file.job, name:file.name, slot:'result-' + file.id, set:job => {file.job = job;}}));
  function updateStatus(entry, result) {
    const before = entry.job;
    entry.set(result);
    if (before.status === result.status && before.error === result.error) return;
    const slot = byId(entry.slot);
    const hadFocus = slot?.contains(document.activeElement);
    slot?.replaceChildren(jobResult(result, entry.set, entry.name));
    if (hadFocus) slot.querySelector('a, button')?.focus();
    updateDownloadButton();
  }
  await Promise.all(entries.filter(entry => active(entry.job)).map(async entry => {
    const {job} = entry;
    try {
      const updated = await api('/api/jobs/' + job.id);
      if (busy || !jobs().some(item => item === job)) return;
      updateStatus(entry, updated);
    } catch (error) {
      if (busy) return;
      if (error.status === 404 || error.status === 410) {
        if (jobs().some(item => item === job)) updateStatus(entry, {...job,status:'failed',error:'This job is no longer available.'});
      } else notice(error.message, true);
    }
  }));
  startPolling();
}

async function downloadAll() {
  setBusy(true);
  try {
    const blob = await api('/api/downloads', 'POST', {job_ids:successful().map(job => job.id)}, true);
    const url = URL.createObjectURL(blob);
    const link = el('a', {href:url,download:'converthub.zip', hidden:true});
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  } catch (error) { notice(error.message, true); }
  setBusy(false);
}

async function init() {
  theme(readPreference('theme', 'light'));
  document.querySelector('.theme').addEventListener('click', () => {
    const mode = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    theme(mode);
    if (accountUser) api('/api/account/preferences', 'PATCH', {theme:mode}).catch(() => {});
  });
  if (path.startsWith('/account') || path === '/admin') {
    byId('workspace').hidden = true;
    byId('account-page').hidden = false;
    const {mountAccount} = await import('./account.js');
    await mountAccount(path);
    return;
  }
  const input = byId('file-input');
  const drop = byId('dropzone');
  byId('choose').disabled = true;
  byId('choose').addEventListener('click', () => input.click());
  input.addEventListener('change', () => {
    const selected = [...input.files];
    input.value = '';
    addFiles(selected);
  });
  drop.addEventListener('dragover', event => {
    event.preventDefault();
    if (!busy && current && !combined) drop.classList.add('dragging');
  });
  drop.addEventListener('dragleave', event => {
    if (!drop.contains(event.relatedTarget)) drop.classList.remove('dragging');
  });
  drop.addEventListener('drop', event => {
    event.preventDefault();
    drop.classList.remove('dragging');
    if (!combined) addFiles([...event.dataTransfer.files]);
  });
  window.addEventListener('dragover', event => {
    if (event.dataTransfer.types.includes('Files')) event.preventDefault();
  });
  window.addEventListener('drop', event => {
    if (event.dataTransfer.types.includes('Files')) event.preventDefault();
  });
  byId('search').addEventListener('input', event => {
    searchTerm = event.target.value;
    if (tools.length) renderDirectory();
  });
  byId('queue-form').addEventListener('submit', submitQueue);
  byId('clear').addEventListener('click', clearQueue);
  byId('download-all').addEventListener('click', downloadAll);
  try {
    await api('/api/session');
    initTool(await api('/api/catalog'));
  }
  catch (error) {
    byId('catalog-status').textContent = error.message;
    notice(error.message, true);
  }
}
init().catch(error => {
  const target = byId('workspace').hidden ? byId('account-page') : byId('activity');
  target.append(el('p', {class:'error', role:'alert'}, error.message));
});
