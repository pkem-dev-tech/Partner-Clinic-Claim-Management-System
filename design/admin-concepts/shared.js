/* Shared sample data, secondary pages and behaviour for the three System Admin concepts. Mock-up only: nothing here touches the real app. */
const USERS = [
 {u:'officer',e:'claims@example.com',r:'Claims Officer',c:'',s:'Active',l:'Today 09:44',d:[3,4,2,3,5,0,0,4,3,4,2,3,0,3]},
 {u:'finance',e:'finance@example.com',r:'Finance',c:'',s:'Active',l:'Today 09:44',d:[1,2,1,1,2,0,0,1,1,2,1,1,0,1]},
 {u:'admin',e:'admin@example.com',r:'System Admin',c:'',s:'Active',l:'Today 09:53',d:[0,1,0,0,1,0,0,1,0,0,1,0,0,2]},
 {u:'sunrise',e:'sunrise@example.com',r:'Clinic',c:'Sunrise Polyclinic',s:'Active',l:'Today 09:44',d:[2,3,3,2,4,1,0,3,2,4,3,2,1,2]},
 {u:'riverside',e:'riverside@example.com',r:'Clinic',c:'Riverside International Clinic',s:'Locked',l:'Yesterday 16:20',d:[2,1,2,2,1,1,0,2,2,1,2,1,1,0]},
 {u:'angkor',e:'angkor@example.com',r:'Clinic',c:'Angkor Family Hospital',s:'Active',l:'2 days ago',d:[1,2,1,2,2,0,0,1,2,2,1,1,0,0]},
 {u:'mekong',e:'mekong@example.com',r:'Clinic',c:'Mekong Care Medical Center',s:'Switched off',l:'12 days ago',d:[1,1,0,0,0,0,0,0,0,0,0,0,0,0]}];
const DAYS = ['14','15','16','17','18','19','20','21','22','23','24','25','26','27'].map(x=>x+' Dec');
const SIGNINS = DAYS.map((_,i)=>USERS.reduce((a,u)=>a+u.d[i],0));
const FAILED = [0,1,0,0,2,0,0,1,0,0,1,0,0,6];
const TASKS = [
 {id:'lock',t:'riverside is locked',d:'5 wrong passwords at 09:31. Unlocks by itself at 09:41.',b:'Unlock account',done:'riverside unlocked'},
 {id:'pw',t:'angkor asks for a new password',d:'Requested 08:52. Call the clinic to verify before you approve.',b:'Approve request',done:'Request approved'},
 {id:'mail',t:'1 e-mail was not delivered',d:'Welcome message to mekong@example.com.',b:'Send again',done:'E-mail sent again'},
 {id:'bak',t:'Last backup is 3 days old',d:'Backups include the database and uploaded files.',b:'Back up now',done:'Backup created'}];
const AUDIT = [['09:53','admin','Signed in','127.0.0.1'],['09:44','finance','Signed in','127.0.0.1'],['09:44','officer','Signed in','127.0.0.1'],['09:31','riverside','Account locked after 5 wrong passwords','127.0.0.1'],['08:52','angkor','Asked for a password reset','127.0.0.1'],['Yesterday','admin','Switched off mekong','127.0.0.1']];
const cls = s => s==='Active'||s==='Sent'||s==='Yes'||s==='Complete'?'ok':s==='Locked'||s==='Failed'?'bad':s==='Waiting'?'warn':'off';
const pill = s => `<span class="pill ${cls(s)}">${s}</span>`;
const btn = (t,done,k='') => `<button class="btn ${k}" data-toast="${done||t}">${t}</button>`;
const tbl = (h,rows) => `<div class="tw"><table><thead><tr>${h.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.map(r=>`<tr>${r.map(x=>`<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const head = (t,d,a='') => `<div class="ph"><div><h1>${t}</h1><p>${d}</p></div><div class="acts">${a}</div></div>`;
const fld = (l,v) => `<label>${l}<input value="${v}"></label>`;
/* One measure per chart, one hue, tooltip on each bar */
function bars(v,name,c){const m=Math.max(...v);return `<div class="bars ${c||''}" role="img" aria-label="${name}, last 14 days, ${v.reduce((a,b)=>a+b)} in total">${v.map((n,i)=>`<i data-tip="${DAYS[i]}: ${n} ${name.toLowerCase()}"><b style="height:${n?Math.max(6,n/m*100):0}%"></b></i>`).join('')}</div><div class="axis"><span>${DAYS[0]}</span><span>${DAYS[13]}</span></div>`}
const taskList = () => TASKS.map(t=>`<li data-task="${t.id}"><div><strong>${t.t}</strong><p>${t.d}</p></div><button class="btn" data-done="${t.id}" data-toast="${t.done}">${t.b}</button></li>`).join('');

const PAGES = {
 clinics:['Clinic access',()=>head('Clinic access','Logins for each panel clinic. The Claims Officer manages clinic details and bank accounts.')+
  tbl(['Clinic','City','Logins','Last sign-in','Access',''],USERS.filter(u=>u.c).map((u,i)=>[`<strong>${u.c}</strong>`,['Phnom Penh','Phnom Penh','Siem Reap','Kampong Cham'][i],1,u.l,pill(u.s),btn('Add login','Add login opens here')]))],
 requests:['Password requests',()=>head('Password requests','Verify the person by phone before you approve. Requests expire after 48 hours.')+
  tbl(['Account','Clinic','Asked','Status',''],[['<strong>angkor</strong>','Angkor Family Hospital','Today 08:52',pill('Waiting'),btn('Approve','Request approved','pri')+' '+btn('Reject','Request rejected')]])],
 security:['Security',()=>head('Security','Failed sign-ins, locked accounts and the sign-in rules.')+
  `<div class="two"><section class="panel"><h2>Failed sign-ins</h2>${bars(FAILED,'Failed sign-ins','bad')}</section><section class="panel form"><h2>Sign-in rules</h2>${fld('Wrong passwords before lock',5)}${fld('Lock time in minutes',10)}${fld('Minimum password length',8)}${btn('Save rules','Rules saved','pri')}</section></div>`+
  tbl(['Locked account','Reason','Unlocks at',''],[['<strong>riverside</strong>','5 wrong passwords','09:41',btn('Unlock account','riverside unlocked')]])],
 audit:['Audit trail',()=>head('Audit trail','Who did what, and when. Patient names are hidden from the System Admin.',btn('Download CSV','CSV downloaded'))+
  `<div class="filters"><input data-filter="#au" placeholder="Search user or action" aria-label="Search audit trail"></div><div id="au">${tbl(['Time','User','Action','IP address'],AUDIT.map(a=>[a[0],`<strong>${a[1]}</strong>`,a[2],a[3]]))}</div>`],
 news:['Announcements',()=>head('Announcements','Show a message to chosen roles after they sign in.')+
  `<div class="two"><section class="panel form"><h2>New announcement</h2><label>Message<textarea rows="4">The system will be offline on Sunday from 20:00 to 21:00.</textarea></label><label>Show to<select><option>Everyone</option><option>Clinics</option><option>Claims Officers</option><option>Finance</option></select></label>${fld('Show until','2026-12-31')}${btn('Publish','Announcement published','pri')}</section><section class="panel"><h2>Showing now</h2><p>Office closed on 1 January. Claims sent that day are received on 2 January.</p><p class="mut">Shown to clinics until 2 January</p>${btn('Stop showing','Announcement stopped')}</section></div>`],
 mail:['E-mail',()=>head('E-mail','Messages the system sent, and any that failed.')+
  tbl(['To','Subject','Time','Status',''],[['mekong@example.com','Your PCCMS account','Yesterday 15:02',pill('Failed'),btn('Send again','E-mail sent again')],['angkor@example.com','Password reset request received','Today 08:52',pill('Sent'),'']])],
 backup:['Backup and health',()=>head('Backup and health','Backups stay on the server because they contain medical data.',btn('Back up now','Backup created','pri'))+
  `<div class="two"><section class="panel"><h2>System</h2><dl><dt>Database</dt><dd>${pill('Active')} 352 KB</dd><dt>Insurer member data</dt><dd>${pill('Active')} Simulated</dd><dt>Uploaded files</dt><dd>0 files</dd><dt>E-mail server</dt><dd>${pill('Not set up')}</dd></dl></section><section class="panel"><h2>Backups</h2>${tbl(['Created','Size','Status'],[['24 Dec 18:00','351 KB',pill('Complete')],['17 Dec 18:00','340 KB',pill('Complete')]])}</section></div>`],
 roles:['Roles and access',()=>head('Roles and access','What each role can do. These rules are fixed in the system.')+
  tbl(['Task','Clinic','Claims Officer','Finance','System Admin'],[['Create claims','Yes','–','–','–'],['Review claims','–','Yes','–','–'],['Record payments','–','–','Yes','–'],['See medical details','Own clinic','Yes','–','–'],['Manage clinics','–','Yes','–','–'],['Manage accounts','–','–','–','Yes'],['Change system settings','–','–','–','Yes']].map(r=>r.map((x,i)=>i&&x==='Yes'?pill(x):x)))],
 settings:['Company settings',()=>head('Company settings','Shown on printed slips and the sign-in page.')+
  `<section class="panel form narrow">${fld('Company name','People &amp; Partners Insurance PLC')}${fld('Hotline','+855 23 000 000')}${fld('Address','Head Office, Phnom Penh, Kingdom of Cambodia')}${btn('Save settings','Settings saved','pri')}</section>`]
};
const userTable = () => tbl(['User','Role','Clinic','Last sign-in','Status',''],USERS.map(u=>[`<strong>${u.u}</strong><br><span class="mut">${u.e}</span>`,u.r,u.c||'–',u.l,pill(u.s),btn('Edit','Edit form opens here')+' '+btn('Reset password','Temporary password created')]));
const userFilters = target => `<div class="filters"><input data-filter="${target}" placeholder="Search name, e-mail, role or clinic" aria-label="Search users"></div>`;

function start(own){                                   // own = {home:[title,fn], users:[title,fn]}
  const all={...own,...PAGES}, view=document.getElementById('view');
  const go=()=>{const k=all[location.hash.slice(1)]?location.hash.slice(1):'home';view.innerHTML=all[k][1]();
    document.querySelectorAll('[data-nav] a').forEach(a=>a.hash==='#'+k?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
    document.title=all[k][0]+' - System Admin concept';window.scrollTo(0,0);if(own.after)own.after(k)};
  addEventListener('hashchange',go);go();
  const toast=document.createElement('div');toast.id='toast';toast.setAttribute('role','status');document.body.append(toast);
  const tip=document.createElement('div');tip.id='tip';document.body.append(tip);let h;
  document.addEventListener('click',e=>{const b=e.target.closest('[data-toast]');
    if(b){toast.textContent=b.dataset.toast+' (demo)';toast.className='on';clearTimeout(h);h=setTimeout(()=>toast.className='',2200)}
    if(b&&b.dataset.done){const i=TASKS.findIndex(t=>t.id===b.dataset.done);if(i>=0)TASKS.splice(i,1);go()}
    if(e.target.closest('[data-theme-toggle]')){const r=document.documentElement;r.dataset.theme=r.dataset.theme==='dark'?'light':'dark'}});
  document.addEventListener('input',e=>{const f=e.target.dataset.filter;if(f)document.querySelectorAll(f+' tbody tr,'+f+' [data-row]').forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(e.target.value.toLowerCase()))});
  document.addEventListener('mouseover',e=>{const t=e.target.closest('[data-tip]');tip.className=t?'on':'';if(t){tip.textContent=t.dataset.tip;const r=t.getBoundingClientRect();tip.style.left=Math.min(innerWidth-190,Math.max(8,r.left-40))+'px';tip.style.top=r.top-36+'px'}});
}
