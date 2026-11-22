(()=>{const key='ldi-theme';let mode=localStorage.getItem(key)||'dark';const apply=()=>{document.documentElement.dataset.theme=mode;const b=document.getElementById('theme-toggle');if(b){b.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'+(mode==='dark'?'<circle cx="12" cy="12" r="3.5"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42"/>':'<path d="M20.5 14.2A8.6 8.6 0 0 1 9.8 3.5a8.6 8.6 0 1 0 10.7 10.7Z"/>')+'</svg>';const label=mode==='dark'?'Helles Design aktivieren':'Dunkles Design aktivieren';b.setAttribute('aria-label',label);b.title=label;b.setAttribute('aria-pressed',String(mode==='dark'))}};apply();document.addEventListener('DOMContentLoaded',()=>{const b=document.createElement('button');b.id='theme-toggle';b.type='button';b.onclick=()=>{mode=mode==='dark'?'light':'dark';localStorage.setItem(key,mode);apply()};const header=document.querySelector('header');const title=header?.querySelector(':scope > div');if(title){title.classList.add('app-title-row');(title.querySelector('.title-actions')||title).append(b)}else{(header||document.body).append(b)}apply()})})();

// Ein gemeinsames, tastaturbedienbares Menü für schmale Ansichten.
document.addEventListener('DOMContentLoaded',()=>{
 const header=document.querySelector('.app-header'),button=document.getElementById('navigation-toggle'),nav=document.getElementById('global-navigation');
 if(!header||!button||!nav)return;
 const setOpen=open=>{header.dataset.navOpen=String(open);button.setAttribute('aria-expanded',String(open));};
 header.classList.add('navigation-ready');setOpen(false);
 button.addEventListener('click',()=>setOpen(button.getAttribute('aria-expanded')!=='true'));
 header.addEventListener('keydown',event=>{if(event.key==='Escape'&&header.dataset.navOpen==='true'){setOpen(false);button.focus();}});
 nav.addEventListener('click',event=>{if(event.target.closest('a'))setOpen(false);});
 document.addEventListener('click',event=>{if(!header.contains(event.target))setOpen(false);});
});
