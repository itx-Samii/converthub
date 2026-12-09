import {api, byId, el, formatBytes, readPreference, safeLink, theme, writePreference} from './ui.js';

const account = () => byId('account-page');

function heading(title, description = '') {
  const status = el('p', {role:'status'});
  account().replaceChildren(el('h1', {}, title), description ? el('p', {}, description) : null, status);
  return (message, isError = false) => {
    status.textContent = message;
    status.className = isError ? 'error' : '';
  };
}

function field(label, name, options = {}) {
  return el('label', {class:'control'}, label, el('input', {name, required:true, ...options}));
}

function form(button, fields, run, message) {
  const submit = el('button', {class:'primary', type:'submit'}, button);
  return el('form', {onsubmit:async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.target));
    submit.disabled = true;
    message('');
    try { await run(data, event.target); }
    catch (error) { message(error.message, true); }
    finally { submit.disabled = false; }
  }}, ...fields, submit);
}

function section(title, ...children) {
  return el('section', {}, el('h2', {}, title), ...children);
}

const email = () => field('Email address','email',{type:'email', autocomplete:'email', maxlength:254});
const password = (mode = 'current-password', minimum = null) =>
  field('Password','password',{type:'password', autocomplete:mode, minlength:minimum, maxlength:128});

async function authenticate(action, data, message) {
  await api('/api/account/' + action,'POST',data);
  await mountAccount('/account');
  if (action === 'register') {
    account().querySelector('[role=status]').textContent = 'Account created.';
  }
}

function signIn(data) {
  const message = heading('Your account', 'Sign in to view your conversion history and preferences.');
  account().append(
    el('div', {class:'account-panels'},
      section('Sign in',
        form('Sign in',[email(),password()], values => authenticate('login',values,message),message),
        data.mail_available ? el('a',{href:'/account?view=request-reset'},'Forgot password?') : null),
      section('Create an account',
        form('Create account',[email(),password('new-password',12)], values => authenticate('register',values,message),message))));
}

function accountAction(view, token, data) {
  if (view === 'verify') {
    const message = heading('Verify your email');
    account().append(form('Verify email', [field('Verification token','token',{value:token, autocomplete:'off'})], async values => {
      await api('/api/account/verify','POST',values);
      message('Email verified. You can return to your account.');
    }, message), el('a',{href:'/account'},'Return to account'));
  } else if (view === 'reset') {
    const message = heading('Reset your password');
    account().append(form('Reset password', [
      field('Reset token','token',{value:token, autocomplete:'off'}),
      password('new-password',12)
    ], async values => {
      await api('/api/account/reset','POST',values);
      message('Password updated. You can sign in on the account page.');
    }, message), el('a',{href:'/account'},'Return to account'));
  } else if (view === 'request-reset' && data.mail_available) {
    const message = heading('Reset your password', 'Request a link by email.');
    account().append(form('Send reset link',[email()], async values => {
      await api('/api/account/request-reset','POST',values);
      message('If there is an account for that email, a reset link has been requested.');
    },message), el('a',{href:'/account'},'Return to sign in'));
  } else signIn(data);
}

function table(headers, rows) {
  return el('div',{class:'table-wrap'},el('table',{},
    el('thead',{},el('tr',{},...headers.map(name => el('th',{scope:'col'},name)))),
    el('tbody',{},...rows.map(row => el('tr',{},...row.map(value => el('td',{},value ?? '')))))));
}

function toolLinks(ids, tools, fallback) {
  const links = ids.map(id => tools.find(item => item.id === id)).filter(Boolean).map(tool =>
    el('li', {}, el('a', {href:'/tools/' + encodeURIComponent(tool.id)}, tool.title)));
  return links.length ? el('ul', {class:'account-links'}, ...links) : el('p', {}, fallback);
}

function jobHistory(jobs, titleById, message) {
  if (!jobs.length) return el('p',{},'Your conversion history is empty.');
  const formatter = new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'short'});
  return table(['File','Tool','Status','Created','Actions'],jobs.map(job => {
    const url = safeLink(job.download_url);
    const remove = el('button',{type:'button', class:'link-button danger', onclick:async () => {
      remove.disabled = true;
      try {
        await api('/api/jobs/' + job.id,'DELETE');
        await mountAccount('/account');
      } catch (error) {
        message(error.message,true);
        remove.disabled = false;
      }
    }},'Delete job');
    return [
      job.name || job.filename || 'Conversion',
      titleById.get(job.tool) || job.tool,
      job.status,
      Number.isFinite(job.created) ? formatter.format(new Date(job.created * 1000)) : '',
      el('div',{class:'account-actions'},url ? el('a',{href:url, download:job.filename || ''},'Download') : null,remove)
    ];
  }));
}

async function dashboard(data) {
  const {user} = data;
  const message = heading('Your account',user.email);
  const logout = el('button',{class:'secondary',type:'button',onclick:async () => {
    logout.disabled = true;
    try {
      await api('/api/account/logout','POST');
      await mountAccount('/account');
    } catch (error) {
      message(error.message,true);
      logout.disabled = false;
    }
  }},'Sign out');
  account().append(el('div',{class:'account-actions'},logout,user.admin ? el('a',{class:'secondary',href:'/admin'},'Administration') : null));
  if (!user.verified && data.mail_available) {
    const resend = el('button',{class:'secondary',type:'button',onclick:async () => {
      resend.disabled = true;
      try {
        await api('/api/account/resend-verification','POST');
        message('Verification email requested.');
      } catch (error) { message(error.message,true); }
      finally { resend.disabled = false; }
    }},'Send verification email');
    account().append(section('Email verification',el('p',{},'Your email is awaiting verification.'),resend));
  }
  const results = await Promise.allSettled([api('/api/catalog'),api('/api/jobs')]);
  const tools = results[0].value?.tools || [];
  const jobs = results[1].value?.jobs || [];
  const titles = new Map(tools.map(tool => [tool.id,tool.title]));
  const favorite = [...new Set([...readPreference('favorites',[]),...(user.preferences?.favorites || [])])];
  const recent = [...new Set([...readPreference('recent',[]),...(user.preferences?.recent || [])])].slice(0,12);
  writePreference('favorites',favorite);
  writePreference('recent',recent);
  const themeSelect = el('select',{name:'theme'},el('option',{value:'light'},'Light'),el('option',{value:'dark'},'Dark'));
  themeSelect.value = user.preferences?.theme || readPreference('theme','light');
  account().append(
    section('Conversion history',results[1].status === 'rejected' ?
      el('p',{class:'error'},results[1].reason.message) : jobHistory(jobs,titles,message)),
    el('div',{class:'account-panels'},
      section('Favorite tools',toolLinks(favorite,tools,'Save a tool from its page to find it here.')),
      section('Recent tools',toolLinks(recent,tools,'Tools you open will appear here.'))),
    section('Preferences',form('Save preferences',[el('label',{class:'control'},'Color theme',themeSelect)], async values => {
      await api('/api/account/preferences','PATCH',{...values,favorites:favorite,recent});
      theme(values.theme);
      message('Preferences saved.');
    },message)),
    section('Delete account',el('p',{},'Enter your password to permanently delete your account and its files.'),
      form('Delete account',[
        password(),
        el('label',{class:'control'},el('span',{},'I want to permanently delete my account.'),el('input',{type:'checkbox',required:true}))
      ],async values => {
        await api('/api/account','DELETE',values);
        await mountAccount('/account');
      },message)));
}

function termList(obj) {
  return el('dl',{},...Object.entries(obj).flatMap(([label,value]) => [
    el('dt',{},label.replaceAll('_',' ')),
    el('dd',{},Array.isArray(value) ? value.join(', ') : typeof value === 'object' ? JSON.stringify(value) : String(value))
  ]));
}

async function admin() {
  const message = heading('Administration','Conversion operations and service limits.');
  let snapshot;
  try { snapshot = await api('/api/admin'); }
  catch (error) {
    message(error.message,true);
    account().append(el('a',{href:'/account'},'Return to account'));
    return;
  }
  account().append(
    el('a',{href:'/account'},'Return to account'),
    section('System health',termList({
      status:snapshot.health || 'Unknown',
      storage:formatBytes(snapshot.storage_bytes || 0),
      'active workers':snapshot.workers?.length ?? 'Unknown',
      'busy workers':snapshot.workers?.filter(worker => worker.busy).length ?? 'Unknown'
    })),
    section('Jobs',termList(snapshot.jobs || {})),
    section('Tool usage',snapshot.tools?.length ?
      table(['Tool','Conversions'],snapshot.tools.map(tool => [tool.tool,String(tool.count)])) : el('p',{},'No tool usage recorded.')),
    section('Error monitoring',snapshot.failed_tools?.length ?
      table(['Tool','Failed jobs'],snapshot.failed_tools.map(tool => [tool.tool,String(tool.count)])) : el('p',{},'No failed jobs recorded.')));
  if (snapshot.users?.length) {
    const rows = snapshot.users.map(user => {
      const toggle = el('button',{type:'button',class:'secondary',disabled:user.admin,onclick:async () => {
        toggle.disabled = true;
        try {
          await api('/api/admin/users/' + user.id,'PATCH',{disabled:!user.disabled});
          await admin();
        } catch (error) {
          message(error.message,true);
          toggle.disabled = false;
        }
      }},user.disabled ? 'Enable' : 'Disable');
      return [user.email,user.verified?'Yes':'No',user.admin?'Administrator':'User',user.disabled?'Disabled':'Enabled',toggle];
    });
    account().append(section('Users',table(['Email','Verified','Role','Status','Action'],rows)));
  }
  const limits = snapshot.limits || {};
  const numeric = (label,name) => field(label,name,{type:'number',min:1,step:1,value:limits[name],required:false});
  const disabled = Array.isArray(limits.disabled_tools) ? limits.disabled_tools.join(', ') : '';
  account().append(section('Service settings',form('Save service settings',[
    numeric('Upload limit in bytes','upload_bytes'),
    numeric('File retention in seconds','retention_seconds'),
    numeric('Requests per minute','rate_limit'),
    field('Disabled tool IDs, comma-separated','disabled_tools',{value:disabled,required:false})
  ],async values => {
    const body = {disabled_tools:values.disabled_tools.split(',').map(id => id.trim()).filter(Boolean)};
    for (const key of ['upload_bytes','retention_seconds','rate_limit']) {
      if (values[key]) body[key] = Number(values[key]);
    }
    await api('/api/admin/settings','PATCH',body);
    message('Service settings saved.');
  },message)));
}

export async function mountAccount(path) {
  if (path === '/admin') return admin();
  const params = new URLSearchParams(location.search);
  const fragment = new URLSearchParams(location.hash.slice(1));
  const view = fragment.has('verify') ? 'verify' : fragment.has('reset') ? 'reset' : params.get('view') || path.split('/')[2];
  const token = fragment.get(view) || params.get('token') || '';
  if (fragment.has('verify') || fragment.has('reset') || params.has('token')) {
    history.replaceState(null,'','/account');
  }
  const snapshot = await api('/api/account');
  if (view) accountAction(view,token,snapshot);
  else if (snapshot.user) await dashboard(snapshot);
  else signIn(snapshot);
}
